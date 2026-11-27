from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from threading import Event, Lock, Thread
from typing import Callable, Literal
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import Connection, Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.agent.composite.decompose import decompose_question
from ai_kuznica.agent.generation.answer import VerifiedClaim
from ai_kuznica.agent.graph.state import RunStatus, Stage, WorkflowInput, WorkflowResult
from ai_kuznica.agent.graph.workflow import ChatWorkflow
from ai_kuznica.agent.persistence.schema import failures, runs
from ai_kuznica.agent.routing.signatory_input import INTENT as SIGNATORY_INTENT
from ai_kuznica.agent.routing.signatory_input import (
    amount_from_question,
    clarification_amount,
    question_entity,
)
from ai_kuznica.agent.runs.application.lifecycle import (
    RunIdempotencyConflict,
    RunLifecycle,
)
from ai_kuznica.agent.runs.domain import (
    CancellationToken,
    RunCancelled,
    RunState,
    StartedRun,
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
            "RUN_IN_PROGRESS",
            "RUN_FAILED",
            "RUN_CANCELLED",
        ],
        run_id: UUID | None = None,
    ) -> None:
        self.code = code
        self.run_id = run_id
        super().__init__(code)


class Question(BaseModel):
    text: str
    as_of: date | None = None


class ClarificationAnswer(BaseModel):
    clarification_id: UUID
    value: str


class SubResult(BaseModel):
    question: str
    status: RunStatus
    summary: str | None = None
    role: str | None = None
    citation_ids: list[UUID] = Field(default_factory=list)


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
    sub_results: list[SubResult] = Field(default_factory=list)


@dataclass(frozen=True)
class CompletedRun:
    result: RunResult
    citations: tuple[Citation, ...]
    stages: tuple[Stage, ...] = ()


@dataclass(frozen=True)
class RunSnapshot:
    run_id: UUID
    conversation_id: UUID
    status: RunState
    result: CompletedRun | None = None
    error_code: str | None = None


@contextmanager
def _session_lock(connection: Connection, owner: str) -> Iterator[None]:
    """Serialize one demo owner's turns without holding a DB transaction over LLM I/O."""
    key = 1179347280
    connection.execute(select(func.pg_advisory_lock(key, func.hashtext(owner))))
    connection.commit()
    try:
        yield
    except BaseException:
        if connection.in_transaction():
            connection.rollback()
        raise
    else:
        if connection.in_transaction():
            connection.commit()
    finally:
        if connection.in_transaction():
            connection.rollback()
        connection.execute(select(func.pg_advisory_unlock(key, func.hashtext(owner))))
        connection.commit()


class Chat:
    def __init__(
        self,
        engine: Engine,
        registry: DocumentRegistry,
        workflow: ChatWorkflow,
        quality_issues: CaptureQualityIssue | None = None,
        quality_answers: QualityAnswers | None = None,
        run_lifecycle: RunLifecycle | None = None,
    ) -> None:
        self._engine = engine
        self._registry = registry
        self._workflow = workflow
        self._quality_issues = quality_issues
        self._quality_answers = quality_answers
        if run_lifecycle is None:
            raise ValueError("run_lifecycle service must be provided")
        self._run_lifecycle = run_lifecycle
        self._run_tokens: dict[tuple[str, UUID], CancellationToken] = {}
        self._run_tokens_lock = Lock()

    def submit(
        self,
        owner: Principal,
        client_message_id: UUID,
        conversation_id: UUID | None,
        message: Question | ClarificationAnswer,
        today: date,
        on_stage: Callable[[Stage], None] | None = None,
        on_answer_delta: Callable[[VerifiedClaim], None] | None = None,
    ) -> CompletedRun:
        started = self.prepare(owner, client_message_id, conversation_id, message)
        return self.execute(
            owner,
            client_message_id,
            message,
            today,
            started,
            on_stage,
            on_answer_delta,
        )

    def prepare(
        self,
        owner: Principal,
        client_message_id: UUID,
        conversation_id: UUID | None,
        message: Question | ClarificationAnswer,
    ) -> StartedRun:
        request_hash = sha256(
            f"{conversation_id}:{message.model_dump_json()}".encode()
        ).hexdigest()
        conversation_id = conversation_id or uuid4()
        try:
            started = self._run_lifecycle.start(
                owner=owner.session_id,
                client_message_id=client_message_id,
                conversation_id=conversation_id,
                request_hash=request_hash,
                question=message.text if isinstance(message, Question) else None,
            )
        except RunIdempotencyConflict:
            raise ChatError("IDEMPOTENCY_CONFLICT") from None
        if started.created:
            with self._run_tokens_lock:
                self._run_tokens[(owner.session_id, started.record.run_id)] = (
                    CancellationToken()
                )
        return started

    def execute(
        self,
        owner: Principal,
        client_message_id: UUID,
        message: Question | ClarificationAnswer,
        today: date,
        started: StartedRun,
        on_stage: Callable[[Stage], None] | None = None,
        on_answer_delta: Callable[[VerifiedClaim], None] | None = None,
    ) -> CompletedRun:
        record = started.record
        if not started.created:
            if record.status is RunState.COMPLETED and record.result is not None:
                with self._engine.connect() as connection:
                    return self._restore(connection, owner, record.result)
            if record.status is RunState.RUNNING:
                raise ChatError("RUN_IN_PROGRESS", record.run_id)
            if record.status is RunState.CANCELLED:
                raise ChatError("RUN_CANCELLED", record.run_id)
            if record.error_code in {
                "NOT_FOUND",
                "IDEMPOTENCY_CONFLICT",
                "STALE_CLARIFICATION",
                "INVALID_REQUEST",
                "SERVICE_UNAVAILABLE",
            }:
                raise ChatError(record.error_code, record.run_id)
            raise ChatError("RUN_FAILED", record.run_id)

        token = self._token_for(owner.session_id, record.run_id)
        if token is None:
            token = CancellationToken()
            with self._run_tokens_lock:
                self._run_tokens[(owner.session_id, record.run_id)] = token
        stop_watcher = Event()
        watcher = Thread(
            target=self._watch_cancellation,
            args=(owner.session_id, record.run_id, token, stop_watcher),
            name="chat-run-cancel-watch",
            daemon=True,
        )
        watcher.start()
        try:
            run = self._submit(
                owner,
                client_message_id,
                record.conversation_id,
                message,
                today,
                record.run_id,
                on_stage,
                on_answer_delta,
                token,
            )
            if run is None:
                self._run_lifecycle.fail(
                    owner.session_id, record.run_id, "SERVICE_UNAVAILABLE"
                )
                raise ChatError("SERVICE_UNAVAILABLE")
            final = self._run_lifecycle.complete(
                owner.session_id,
                record.run_id,
                run.result.model_dump(mode="json"),
            )
            if final is not None and final.status is RunState.CANCELLED:
                raise ChatError("RUN_CANCELLED", record.run_id)
            return run
        except ChatError as error:
            self._run_lifecycle.fail(owner.session_id, record.run_id, error.code)
            raise
        except RunCancelled:
            self._run_lifecycle.cancel(owner.session_id, record.run_id)
            raise ChatError("RUN_CANCELLED", record.run_id) from None
        except Exception:
            self._run_lifecycle.fail(owner.session_id, record.run_id, "INTERNAL_ERROR")
            raise
        finally:
            stop_watcher.set()
            watcher.join(timeout=1)
            with self._run_tokens_lock:
                self._run_tokens.pop((owner.session_id, record.run_id), None)

    def _submit(
        self,
        owner: Principal,
        client_message_id: UUID,
        conversation_id: UUID | None,
        message: Question | ClarificationAnswer,
        today: date,
        run_id: UUID,
        on_stage: Callable[[Stage], None] | None,
        on_answer_delta: Callable[[VerifiedClaim], None] | None,
        cancellation_token: CancellationToken,
    ) -> CompletedRun | None:
        def report_stage(stage: Stage) -> None:
            self._report_stage(
                owner.session_id, run_id, cancellation_token, stage, on_stage
            )

        with (
            self._engine.connect() as connection,
            _session_lock(connection, owner.session_id),
        ):
            self._check_cancellation(owner.session_id, run_id, cancellation_token)
            previous = None
            question = None
            process_scope = None
            if conversation_id is not None:
                saved = connection.execute(
                    select(runs.c.result, runs.c.question)
                    .where(
                        runs.c.owner == owner.session_id,
                        runs.c.conversation_id == conversation_id,
                        runs.c.id != run_id,
                        runs.c.status == RunState.COMPLETED.value,
                        runs.c.result.is_not(None),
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
                verified = None
                if self._quality_answers is not None and isinstance(message, Question):
                    report_stage("routing")
                    report_stage("retrieving")
                    verified = self._quality_answers.find(
                        text, owner.profile, on_date, connection=connection
                    )
                    if verified is not None:
                        report_stage("checking_versions")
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
                    parts = decompose_question(text)
                    if len(parts) == 1:
                        decision, stages = self._workflow.run(
                            WorkflowInput(text, on_date, entity, amount, process_scope),
                            connection,
                            owner.profile,
                            report_stage,
                            cancellation_token,
                            on_answer_delta,
                        )
                        sub_results = []
                    else:
                        outcomes = []
                        all_stages: list[Stage] = []
                        for part in parts:
                            part_entity = question_entity(part)
                            if (
                                part_entity is None
                                and entity
                                and SIGNATORY_INTENT.search(part)
                            ):
                                part_entity = entity
                            part_amount = amount if part_entity else None
                            search_text = part
                            if entity and not part_entity:
                                context = f"Контекст: агентский договор, {entity}"
                                if amount is not None:
                                    context += f", сумма {amount} рублей"
                                search_text = f"{part}. {context}"
                            part_decision, part_stages = self._workflow.run(
                                WorkflowInput(
                                    search_text,
                                    on_date,
                                    part_entity,
                                    part_amount,
                                    process_scope,
                                ),
                                connection,
                                owner.profile,
                                report_stage,
                                cancellation_token,
                                None,
                            )
                            outcomes.append((part, part_decision))
                            all_stages.extend(part_stages)
                        decision = self._combine_parts(outcomes)
                        stages = tuple(dict.fromkeys(all_stages))
                        sub_results = [
                            SubResult(
                                question=part,
                                status=part_result.status,
                                summary=part_result.summary,
                                role=part_result.role,
                                citation_ids=[
                                    citation.chunk_id
                                    for citation in part_result.citations
                                ],
                            )
                            for part, part_result in outcomes
                        ]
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
                run_id=run_id,
                conversation_id=conversation_id,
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
                sub_results=sub_results if verified is None else [],
            )
            self._check_cancellation(owner.session_id, run_id, cancellation_token)
            completed = connection.execute(
                update(runs)
                .where(
                    runs.c.id == run_id,
                    runs.c.owner == owner.session_id,
                    runs.c.status == RunState.RUNNING.value,
                )
                .values(
                    result=result.model_dump(mode="json"),
                    question=question,
                    status=RunState.COMPLETED.value,
                    finished_at=func.clock_timestamp(),
                )
            )
            if completed.rowcount != 1:
                raise ChatError("RUN_CANCELLED", run_id)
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
            return CompletedRun(
                result,
                tuple(
                    {
                        citation.chunk_id: citation for citation in decision.citations
                    }.values()
                ),
                stages=stages,
            )

    @staticmethod
    def _combine_parts(
        outcomes: list[tuple[str, WorkflowResult]],
    ) -> WorkflowResult:
        answered = [item for _, item in outcomes if item.status == "answered"]
        citations = tuple(
            {
                citation.chunk_id: citation
                for _, item in outcomes
                for citation in item.citations
            }.values()
        )
        if answered:
            summaries = []
            for index, (question, item) in enumerate(outcomes, start=1):
                label = f"Часть {index}: {question}"
                if item.status == "answered":
                    summaries.append(
                        f"{label}\n{item.summary or f'Договор подписывает {item.role}.'}"
                    )
                elif item.status == "needs_clarification":
                    summaries.append(
                        f"{label}\nНужно уточнение: {item.clarification_question or 'недостаточно данных.'}"
                    )
                else:
                    summaries.append(f"{label}\nНедостаточно подтверждённых оснований.")
            return WorkflowResult(
                "answered",
                citations=citations,
                summary="\n\n".join(summaries),
                answer_mode="template",
            )
        # Keep the strongest unresolved status while preserving each part's own status.
        for status in ("needs_clarification", "conflicting_sources", "search_only"):
            match = next((item for _, item in outcomes if item.status == status), None)
            if match:
                return match.model_copy(update={"citations": citations})
        return WorkflowResult("insufficient_evidence", citations=citations)

    def get(self, owner: Principal, run_id: UUID) -> RunSnapshot:
        record = self._run_lifecycle.get(owner.session_id, run_id)
        if record is None:
            raise ChatError("NOT_FOUND")
        result = None
        if record.status is RunState.COMPLETED and record.result is not None:
            with self._engine.connect() as connection:
                result = self._restore(connection, owner, record.result)
        return RunSnapshot(
            run_id=record.run_id,
            conversation_id=record.conversation_id,
            status=record.status,
            result=result,
            error_code=record.error_code,
        )

    def cancel(self, owner: Principal, run_id: UUID) -> RunSnapshot:
        record = self._run_lifecycle.cancel(owner.session_id, run_id)
        if record is None:
            raise ChatError("NOT_FOUND")
        if record.status is RunState.CANCELLED:
            token = self._token_for(owner.session_id, run_id)
            if token is not None:
                token.cancel()
        return RunSnapshot(
            run_id=record.run_id,
            conversation_id=record.conversation_id,
            status=record.status,
            error_code=record.error_code,
        )

    def _token_for(self, owner: str, run_id: UUID) -> CancellationToken | None:
        with self._run_tokens_lock:
            return self._run_tokens.get((owner, run_id))

    def _watch_cancellation(
        self, owner: str, run_id: UUID, token: CancellationToken, stop: Event
    ) -> None:
        while not stop.wait(0.2):
            try:
                record = self._run_lifecycle.get(owner, run_id)
            except Exception:
                continue
            if record is None or record.status is RunState.CANCELLED:
                token.cancel()
                return
            if record.status is not RunState.RUNNING:
                return

    def _check_cancellation(
        self, owner: str, run_id: UUID, token: CancellationToken
    ) -> None:
        token.checkpoint()
        record = self._run_lifecycle.get(owner, run_id)
        if record is None or record.status is RunState.CANCELLED:
            token.cancel()
            token.checkpoint()

    def _report_stage(
        self,
        owner: str,
        run_id: UUID,
        token: CancellationToken,
        stage: Stage,
        callback: Callable[[Stage], None] | None,
    ) -> None:
        self._check_cancellation(owner, run_id, token)
        if callback is not None:
            callback(stage)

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
                    *(
                        chunk_id
                        for part in result.sub_results
                        for chunk_id in part.citation_ids
                    ),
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
        display_ids = list(
            dict.fromkeys(
                [
                    *result.citation_ids,
                    *(
                        chunk_id
                        for part in result.sub_results
                        for chunk_id in part.citation_ids
                    ),
                ]
            )
        )
        return CompletedRun(result, tuple(citations[key] for key in display_ids))
