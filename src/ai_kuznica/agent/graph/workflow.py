import re
from collections.abc import Callable
from typing import Literal
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.agent.generation.answer import AnswerGenerator, VerifiedClaim
from ai_kuznica.agent.graph.state import (
    Stage,
    State,
    WorkflowContext,
    WorkflowInput,
    WorkflowResult,
)
from ai_kuznica.agent.routing.deterministic import classify_intent
from ai_kuznica.agent.routing.intent import CONFIDENCE_THRESHOLD, IntentRouter
from ai_kuznica.agent.runs.domain import CancellationToken
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.observability.trace import invoke_with_safe_trace
from ai_kuznica.processes.application.signatory import resolve_signatory
from ai_kuznica.processes.application.stages import resolve_process_stage
from ai_kuznica.processes.ports.signatory import SignatoryRuleStore
from ai_kuznica.processes.ports.stages import ProcessStageStore
from ai_kuznica.retrieval.application.search import DocumentSearch

QUERY_PREAMBLE = re.compile(
    r"^(?:что сказано|что написано|найди(?:те)?|покажи(?:те)?)\s+(?:в\s+)?",
    re.IGNORECASE,
)


def _retry_query(query: str) -> str:
    return " ".join(QUERY_PREAMBLE.sub("", query).strip().rstrip("?!").split())


def _after_lookup(state: State) -> Literal["retry", "finish"]:
    if state["result"].status in ("answered", "needs_clarification"):
        return "finish"
    query = state["query"]
    if not state["result"].citations and _retry_query(query) not in ("", query):
        return "retry"
    return "finish"


class ChatWorkflow:
    def __init__(
        self,
        registry: DocumentRegistry,
        search: DocumentSearch,
        generator: AnswerGenerator | None = None,
        intent_router: IntentRouter | None = None,
        signatory_rule_store: SignatoryRuleStore | None = None,
        process_stage_store: ProcessStageStore | None = None,
    ) -> None:
        self._registry = registry
        self._search = search
        self._generator = generator
        self._intent_router = intent_router
        self._signatory_rule_store = signatory_rule_store
        self._process_stage_store = process_stage_store
        graph = StateGraph(State, context_schema=WorkflowContext)
        graph.add_node("route", self._observed("agent.route", self._route))
        graph.add_node("signatory", self._observed("agent.signatory", self._signatory))
        graph.add_node("edition", self._observed("agent.edition", self._edition))
        graph.add_node("stage", self._observed("agent.stage", self._stage))
        graph.add_node("passages", self._observed("retrieval.search", self._lookup))
        graph.add_node("retry", self._observed("retrieval.retry", self._retry))
        graph.add_node("generate", self._observed("agent.generate", self._generate))
        graph.add_edge(START, "route")
        graph.add_conditional_edges(
            "route",
            lambda state: state["intent"],
            {name: name for name in ("signatory", "edition", "stage", "passages")},
        )
        for name in ("stage", "passages"):
            graph.add_conditional_edges(
                name, _after_lookup, {"retry": "retry", "finish": "generate"}
            )
        graph.add_edge("retry", "generate")
        for name in ("signatory", "edition", "generate"):
            graph.add_edge(name, END)
        self._graph = graph.compile()

    def _route(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        self._emit_stage(runtime, "routing")
        question = state["question"]
        intent = classify_intent(
            question.text, has_legal_entity=question.entity is not None
        )
        if intent == "passages" and self._intent_router is not None:
            # The owner-scoped session lock remains held, but release the
            # PostgreSQL transaction while waiting on the external LLM API.
            runtime.context.connection.commit()
            if runtime.context.cancellation_token is None:
                decision = self._intent_router.route(question.text)
            else:
                decision = self._intent_router.route(
                    question.text,
                    cancellation_token=runtime.context.cancellation_token,
                )
            self._emit_stage(runtime, "routing")
            if decision is not None and decision.confidence >= CONFIDENCE_THRESHOLD:
                # The deterministic signatory resolver requires a verified entity.
                if decision.intent != "signatory" or question.entity is not None:
                    intent = decision.intent
        return {
            "intent": intent,
            "query": question.text,
            "stages": ("routing",),
        }

    def run(
        self,
        question: WorkflowInput,
        connection: Connection,
        profile: Profile,
        on_stage: Callable[[Stage], None] | None = None,
        cancellation_token: CancellationToken | None = None,
        on_answer_delta: Callable[[VerifiedClaim], None] | None = None,
    ) -> tuple[WorkflowResult, tuple[Stage, ...]]:
        # Graph nodes execute linearly, with no concurrent use of this transaction.
        # Keep LangGraph's automatic LangSmith export disabled: this app records
        # sanitized observations to the explicitly configured self-hosted Langfuse.
        with tracing_context(enabled=False):
            state = invoke_with_safe_trace(
                lambda: self._graph.invoke(
                    {"question": question},
                    context=WorkflowContext(
                        connection,
                        profile,
                        on_stage,
                        cancellation_token,
                        on_answer_delta,
                    ),
                )
            )
        return state["result"], state["stages"]

    @staticmethod
    def _observed(
        name: str,
        operation: Callable[[State, Runtime[WorkflowContext]], State],
    ) -> Callable[[State, Runtime[WorkflowContext]], State]:
        def invoke(state: State, runtime: Runtime[WorkflowContext]) -> State:
            return invoke_with_safe_trace(
                lambda: operation(state, runtime), name=name, as_type="span"
            )

        return invoke

    @staticmethod
    def _emit_stage(runtime: Runtime[WorkflowContext], stage: Stage) -> None:
        if runtime.context.cancellation_token is not None:
            runtime.context.cancellation_token.checkpoint()
        if runtime.context.on_stage is not None:
            runtime.context.on_stage(stage)

    def _signatory(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        self._emit_stage(runtime, "checking_versions")
        question = state["question"]
        if question.entity is None or self._signatory_rule_store is None:
            return {"result": WorkflowResult("insufficient_evidence")}
        decision = resolve_signatory(
            runtime.context.connection,
            self._registry,
            self._signatory_rule_store,
            runtime.context.profile,
            "agency",
            question.entity,
            question.as_of,
            question.amount,
        )
        self._emit_stage(runtime, "checking_versions")
        return {
            "result": WorkflowResult(
                decision.status,
                decision.citations,
                decision.role,
                decision_trace=decision.trace,
            ),
            "stages": (*state["stages"], "checking_versions"),
        }

    def _edition(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        # Only firm matches for the named document can establish its edition.
        self._emit_stage(runtime, "retrieving")
        found = self._search.search(
            state["query"],
            runtime.context.profile,
            state["question"].as_of,
            20,
            exact_only=True,
            connection=runtime.context.connection,
        )
        self._emit_stage(runtime, "checking_versions")
        by_document: dict[str, dict[str, Citation]] = {}
        for citation in found.citations:
            by_document.setdefault(citation.document_id, {}).setdefault(
                citation.version_id, citation
            )
        conflicts = next(
            (
                tuple(editions.values())
                for editions in by_document.values()
                if len(editions) > 1
            ),
            (),
        )
        result = (
            WorkflowResult("conflicting_sources", conflicts)
            if conflicts
            else self._matches(found.citations)
        )
        return {"result": result, "stages": (*state["stages"], "checking_versions")}

    def _lookup(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        self._emit_stage(runtime, "retrieving")
        found = self._search.search(
            state["query"],
            runtime.context.profile,
            state["question"].as_of,
            8,
            prefer_exact=state["intent"] == "stage",
            connection=runtime.context.connection,
        )
        self._emit_stage(runtime, "checking_versions")
        return {
            "result": self._matches(found.citations),
            "stages": (*state["stages"], "retrieving"),
        }

    def _stage(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        if self._process_stage_store is not None:
            question = state["question"]
            stages = self._process_stage_store.visible_stages(
                runtime.context.connection,
                runtime.context.profile,
                question.as_of,
                question.process_scope,
            )
            resolution = resolve_process_stage(
                state["query"], stages, process_scope=question.process_scope
            )
            if resolution is not None and resolution.status == "needs_clarification":
                self._emit_stage(runtime, "checking_versions")
                return {
                    "result": WorkflowResult(
                        "needs_clarification",
                        clarification_field="process_scope",
                        clarification_question=resolution.clarification_question,
                        suggested_values=resolution.suggested_values,
                    ),
                    "stages": (*state["stages"], "checking_versions"),
                }
            if resolution is not None and resolution.status == "answered":
                self._emit_stage(runtime, "checking_versions")
                citations = self._registry.get_citations(
                    runtime.context.connection,
                    list(resolution.citations),
                    runtime.context.profile,
                )
                ordered = tuple(
                    citations[chunk_id]
                    for chunk_id in resolution.citations
                    if chunk_id in citations
                )
                if len(ordered) == len(resolution.citations) and ordered:
                    return {
                        "result": WorkflowResult(
                            "answered",
                            citations=ordered,
                            summary=resolution.summary,
                            answer_mode="template",
                        ),
                        "stages": (*state["stages"], "checking_versions"),
                    }
        return self._lookup(state, runtime)

    def _retry(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        return self._lookup({**state, "query": _retry_query(state["query"])}, runtime)

    def _generate(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        result = state["result"]
        if self._generator is None or result.status != "search_only":
            return {}

        question = state["question"]
        ids = [citation.chunk_id for citation in result.citations]

        def visible() -> dict[UUID, Citation]:
            citations = self._registry.get_citations(
                runtime.context.connection, ids, runtime.context.profile
            )
            return {
                key: citation
                for key, citation in citations.items()
                if citation.effective_from <= question.as_of
                and (
                    citation.effective_to is None
                    or question.as_of < citation.effective_to
                )
            }

        before = visible()
        # Limit the context sent to the provider while keeping complete excerpts.
        context = tuple(
            before[key]
            for key in ids
            if key in before and len(before[key].excerpt) <= 2000
        )[:4]
        if not context:
            return {
                "result": self._matches([before[key] for key in ids if key in before])
            }
        self._emit_stage(runtime, "generating")
        # Do not keep a PostgreSQL transaction open while waiting for provider I/O.
        runtime.context.connection.commit()
        if runtime.context.cancellation_token is None:
            draft = self._generator.generate(question.text, question.as_of, context)
        else:
            draft = self._generator.generate(
                question.text,
                question.as_of,
                context,
                cancellation_token=runtime.context.cancellation_token,
            )
        self._emit_stage(runtime, "generating")
        after = visible()
        if draft is None or any(
            after.get(citation.chunk_id) != citation for citation in context
        ):
            grounded = self._matches([after[key] for key in ids if key in after])
        else:
            if runtime.context.on_answer_delta is not None:
                for claim in draft.claims:
                    if runtime.context.cancellation_token is not None:
                        runtime.context.cancellation_token.checkpoint()
                    runtime.context.on_answer_delta(claim)
            grounded = WorkflowResult(
                "answered",
                citations=tuple(after[key] for key in draft.citation_ids),
                summary=draft.summary,
                generation_source_ids=tuple(citation.chunk_id for citation in context),
                answer_mode="api",
            )
        return {"result": grounded, "stages": (*state["stages"], "generating")}

    @staticmethod
    def _matches(citations: list[Citation]) -> WorkflowResult:
        return (
            WorkflowResult("search_only", tuple(citations))
            if citations
            else WorkflowResult("insufficient_evidence")
        )
