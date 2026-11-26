from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import Connection, Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.agent.graph.state import RunStatus, Stage, WorkflowInput, WorkflowResult
from ai_kuznica.agent.graph.workflow import ChatWorkflow
from ai_kuznica.agent.persistence.schema import failures, runs
from ai_kuznica.agent.routing.signatory_input import (
    amount_from_question,
    clarification_amount,
    question_entity,
)
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.feedback.contracts import Vote
from ai_kuznica.processes.domain.signatory import RuleStep
from ai_kuznica.quality.application.answers import QualityAnswers
from ai_kuznica.quality.application.capture import CaptureQualityIssue
from ai_kuznica.retrieval.domain.models import EmbeddingUnavailable


class ChatError(Exception):
    def __init__(
        self,
        code: Literal[
            "NOT_FOUND",
            "IDEMPOTENCY_CONFLICT",
            "STALE_CLARIFICATION",
            "INVALID_REQUEST",
            "SERVICE_UNAVAILABLE",
        ],
    ) -> None:
        self.code = code
        super().__init__(code)


class Question(BaseModel):
    text: str
    as_of: date | None = None


class ClarificationAnswer(BaseModel):
    clarification_id: UUID
    value: str


class RunResult(BaseModel):
    run_id: UUID
    conversation_id: UUID
    as_of: date
    status: RunStatus
    legal_entity: str | None = None
    amount: Decimal | None = None
    role: str | None = None
    summary: str | None = None
    generation_source_ids: list[UUID] = Field(default_factory=list)
    decision_trace: list[RuleStep] = Field(default_factory=list)
    citation_ids: list[UUID]
    clarification_id: UUID | None = None
    clarification_field: str | None = None
    clarification_question: str | None = None
    suggested_values: list[str] = Field(default_factory=list)
    answer_mode: Literal["api", "template"] | None = None
    escalated_for_review: bool = False


@dataclass(frozen=True)
class CompletedRun:
    result: RunResult
    citations: tuple[Citation, ...]
    stages: tuple[Stage, ...] = ()


class Chat:
    def __init__(
        self,
        engine: Engine,
        registry: DocumentRegistry,
        workflow: ChatWorkflow,
        quality_issues: CaptureQualityIssue | None = None,
        quality_answers: QualityAnswers | None = None,
    ) -> None:
        self._engine = engine
        self._registry = registry
        self._workflow = workflow
        self._quality_issues = quality_issues
        self._quality_answers = quality_answers

    def submit(
        self,
        owner: Principal,
        client_message_id: UUID,
        conversation_id: UUID | None,
        message: Question | ClarificationAnswer,
        today: date,
    ) -> CompletedRun:
        run = self._submit(owner, client_message_id, conversation_id, message, today)
        if run is None:
            raise ChatError("SERVICE_UNAVAILABLE")
        return run

    def _submit(
        self,
        owner: Principal,
        client_message_id: UUID,
        conversation_id: UUID | None,
        message: Question | ClarificationAnswer,
        today: date,
    ) -> CompletedRun | None:
        request_hash = sha256(
            f"{conversation_id}:{message.model_dump_json()}".encode()
        ).hexdigest()
        with self._engine.begin() as connection:
            # Serialize writes in a single demo session, including clarification consumption.
            connection.execute(
                select(
                    func.pg_advisory_xact_lock(
                        1179347280, func.hashtext(owner.session_id)
                    )
                )
            )
            existing = connection.execute(
                select(runs.c.request_hash, runs.c.result).where(
                    runs.c.owner == owner.session_id,
                    runs.c.client_message_id == client_message_id,
                )
            ).one_or_none()
            if existing is not None:
                if request_hash != existing.request_hash:
                    raise ChatError("IDEMPOTENCY_CONFLICT")
                return self._restore(connection, owner, existing.result)

            previous = None
            question = None
            process_scope = None
            if conversation_id is not None:
                saved = connection.execute(
                    select(runs.c.result, runs.c.question)
                    .where(
                        runs.c.owner == owner.session_id,
                        runs.c.conversation_id == conversation_id,
                    )
                    .order_by(runs.c.created_at.desc(), runs.c.id.desc())
                    .limit(1)
                ).one_or_none()
                if saved is None:
                    raise ChatError("NOT_FOUND")
                previous = RunResult.model_validate(saved.result)
                question = saved.question
            if isinstance(message, Question):
                question = message.text
                on_date = message.as_of or today
                entity = question_entity(message.text)
                amount = amount_from_question(message.text) if entity else None
            else:
                if (
                    previous is None
                    or previous.clarification_id != message.clarification_id
                ):
                    raise ChatError("STALE_CLARIFICATION")
                on_date, entity = previous.as_of, previous.legal_entity
                if previous.clarification_field == "amount":
                    amount = clarification_amount(message.value)
                    if amount is None:
                        raise ChatError("INVALID_REQUEST")
                else:
                    amount = previous.amount
                    process_scope = message.value

            text = message.text if isinstance(message, Question) else question or ""
            try:
                verified = (
                    self._quality_answers.find(
                        text, owner.profile, on_date, connection=connection
                    )
                    if self._quality_answers is not None
                    and isinstance(message, Question)
                    else None
                )
                if verified is not None:
                    answer, citations = verified
                    decision = WorkflowResult(
                        "answered",
                        citations=citations,
                        summary=answer.answer,
                        answer_mode="template",
                    )
                    stages = ("routing", "retrieving", "checking_versions")
                else:
                    decision, stages = self._workflow.run(
                        WorkflowInput(text, on_date, entity, amount, process_scope),
                        connection,
                        owner.profile,
                    )
            except (EmbeddingUnavailable, httpx.HTTPError):
                entry = insert(failures).values(
                    owner=owner.session_id,
                    client_message_id=client_message_id,
                    question=question,
                )
                connection.execute(
                    entry.on_conflict_do_update(
                        index_elements=[failures.c.owner, failures.c.client_message_id],
                        set_={
                            "question": entry.excluded.question,
                            "created_at": func.clock_timestamp(),
                        },
                    )
                )
                return None
            result = RunResult(
                run_id=uuid4(),
                conversation_id=conversation_id or uuid4(),
                as_of=on_date,
                status=decision.status,
                legal_entity=entity,
                amount=amount,
                role=decision.role,
                summary=decision.summary,
                generation_source_ids=list(decision.generation_source_ids),
                decision_trace=list(decision.decision_trace),
                citation_ids=[item.chunk_id for item in decision.citations],
                clarification_id=uuid4()
                if decision.status == "needs_clarification"
                else None,
                clarification_field=(
                    decision.clarification_field or "amount"
                    if decision.status == "needs_clarification"
                    else None
                ),
                clarification_question=decision.clarification_question,
                suggested_values=list(decision.suggested_values),
                answer_mode=decision.answer_mode,
            )
            connection.execute(
                runs.insert().values(
                    id=result.run_id,
                    owner=owner.session_id,
                    client_message_id=client_message_id,
                    conversation_id=result.conversation_id,
                    request_hash=request_hash,
                    result=result.model_dump(mode="json"),
                    question=question,
                )
            )
            if self._quality_issues is not None:
                result.escalated_for_review = self._quality_issues.after_run(
                    connection,
                    owner=owner.session_id,
                    result=result,
                    question=question,
                )
                if result.escalated_for_review:
                    connection.execute(
                        update(runs)
                        .where(runs.c.id == result.run_id)
                        .values(result=result.model_dump(mode="json"))
                    )
            connection.execute(
                delete(failures).where(
                    failures.c.owner == owner.session_id,
                    failures.c.client_message_id == client_message_id,
                )
            )
            return CompletedRun(result, decision.citations, stages=stages)

    def get(self, owner: Principal, run_id: UUID) -> CompletedRun:
        with self._engine.connect() as connection:
            return self._get(connection, owner, run_id)

    def rate(self, owner: Principal, run_id: UUID, vote: Vote) -> None:
        with self._engine.begin() as connection:
            self._get(connection, owner, run_id)
            connection.execute(
                update(runs)
                .where(runs.c.id == run_id, runs.c.owner == owner.session_id)
                .values(vote=vote)
            )

    def _get(
        self, connection: Connection, owner: Principal, run_id: UUID
    ) -> CompletedRun:
        data = connection.scalar(
            select(runs.c.result).where(
                runs.c.id == run_id, runs.c.owner == owner.session_id
            )
        )
        if data is None:
            raise ChatError("NOT_FOUND")
        return self._restore(connection, owner, data)

    def _restore(
        self, connection: Connection, owner: Principal, data: dict
    ) -> CompletedRun:
        result = RunResult.model_validate(data)
        required = list(
            dict.fromkeys(
                [
                    *result.citation_ids,
                    *result.generation_source_ids,
                    *(step.chunk_id for step in result.decision_trace),
                ]
            )
        )
        citations = self._registry.get_citations(connection, required, owner.profile)
        if len(citations) != len(required) or any(
            citation.effective_from > result.as_of
            or (
                citation.effective_to is not None
                and result.as_of >= citation.effective_to
            )
            for citation in citations.values()
        ):
            raise ChatError("NOT_FOUND")
        return CompletedRun(
            result, tuple(citations[key] for key in result.citation_ids)
        )
