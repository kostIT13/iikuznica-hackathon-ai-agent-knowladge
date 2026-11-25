import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context
from sqlalchemy import Connection

from ai_kuznica.access.sessions import Profile
from ai_kuznica.agent.generation import AnswerGenerator
from ai_kuznica.agent.routing import (
    CONFIDENCE_THRESHOLD,
    IntentRouter,
    RoutedIntent,
)
from ai_kuznica.agent.signatory_input import INTENT
from ai_kuznica.documents.registry import Citation, DocumentRegistry
from ai_kuznica.processes.signatory import DecisionStatus, RuleStep, resolve_signatory
from ai_kuznica.retrieval.application.search import DocumentSearch

Stage = Literal["routing", "retrieving", "checking_versions", "generating"]
RunStatus = DecisionStatus | Literal["search_only"]
Intent = RoutedIntent
EDITION = re.compile(
    r"\b(?:какая|какой|какое|действующ\w*|актуальн\w*)\b.*"
    r"\b(?:редакц\w*|регламент\w*|приказ\w*)\b"
    r"|\b(?:редакц\w*|регламент\w*|приказ\w*)\b.*\bдейству\w*\b",
    re.IGNORECASE,
)
STAGE_QUERY = re.compile(
    r"\b(?:ответствен\w*|отвеча\w*|вед[её]т)\b.*\bэтап\w*\b|\bэтап\w*\b.*\bответствен\w*\b",
    re.IGNORECASE,
)
QUERY_PREAMBLE = re.compile(
    r"^(?:что сказано|что написано|найди(?:те)?|покажи(?:те)?)\s+(?:в\s+)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class WorkflowInput:
    text: str
    as_of: date
    entity: str | None
    amount: Decimal | None


@dataclass(frozen=True)
class WorkflowContext:
    connection: Connection
    profile: Profile


@dataclass(frozen=True)
class WorkflowResult:
    status: RunStatus
    citations: tuple[Citation, ...] = ()
    role: str | None = None
    summary: str | None = None
    generation_source_ids: tuple[UUID, ...] = ()
    decision_trace: tuple[RuleStep, ...] = ()


class State(TypedDict, total=False):
    question: WorkflowInput
    intent: Intent
    query: str
    stages: tuple[Stage, ...]
    result: WorkflowResult


def _deterministic_intent(question: WorkflowInput) -> Intent:
    intent: Intent = "passages"
    if question.entity is not None or INTENT.search(question.text):
        intent = "signatory"
    elif EDITION.search(question.text):
        intent = "edition"
    elif STAGE_QUERY.search(question.text):
        intent = "stage"
    return intent


def _retry_query(query: str) -> str:
    return " ".join(QUERY_PREAMBLE.sub("", query).strip().rstrip("?!").split())


def _after_lookup(state: State) -> Literal["retry", "finish"]:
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
    ) -> None:
        self._registry = registry
        self._search = search
        self._generator = generator
        self._intent_router = intent_router
        graph = StateGraph(State, context_schema=WorkflowContext)
        graph.add_node("route", self._route)
        graph.add_node("signatory", self._signatory)
        graph.add_node("edition", self._edition)
        graph.add_node("stage", self._lookup)
        graph.add_node("passages", self._lookup)
        graph.add_node("retry", self._retry)
        graph.add_node("generate", self._generate)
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

    def _route(self, state: State) -> State:
        question = state["question"]
        intent = _deterministic_intent(question)
        if intent == "passages" and self._intent_router is not None:
            decision = self._intent_router.route(question.text)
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
        self, question: WorkflowInput, connection: Connection, profile: Profile
    ) -> tuple[WorkflowResult, tuple[Stage, ...]]:
        # Graph nodes execute linearly, with no concurrent use of this transaction.
        with tracing_context(enabled=False):
            state = self._graph.invoke(
                {"question": question}, context=WorkflowContext(connection, profile)
            )
        return state["result"], state["stages"]

    def _signatory(self, state: State, runtime: Runtime[WorkflowContext]) -> State:
        question = state["question"]
        if question.entity is None:
            return {"result": WorkflowResult("insufficient_evidence")}
        decision = resolve_signatory(
            runtime.context.connection,
            self._registry,
            runtime.context.profile,
            "agency",
            question.entity,
            question.as_of,
            question.amount,
        )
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
        found = self._search.search(
            state["query"],
            runtime.context.profile,
            state["question"].as_of,
            20,
            exact_only=True,
            connection=runtime.context.connection,
        )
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
        found = self._search.search(
            state["query"],
            runtime.context.profile,
            state["question"].as_of,
            8,
            prefer_exact=state["intent"] == "stage",
            connection=runtime.context.connection,
        )
        return {
            "result": self._matches(found.citations),
            "stages": (*state["stages"], "retrieving"),
        }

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
        draft = self._generator.generate(question.text, question.as_of, context)
        after = visible()
        if draft is None or any(
            after.get(citation.chunk_id) != citation for citation in context
        ):
            grounded = self._matches([after[key] for key in ids if key in after])
        else:
            grounded = WorkflowResult(
                "answered",
                citations=tuple(after[key] for key in draft.citation_ids),
                summary=draft.summary,
                generation_source_ids=tuple(citation.chunk_id for citation in context),
            )
        return {"result": grounded, "stages": (*state["stages"], "generating")}

    @staticmethod
    def _matches(citations: list[Citation]) -> WorkflowResult:
        return (
            WorkflowResult("search_only", tuple(citations))
            if citations
            else WorkflowResult("insufficient_evidence")
        )
