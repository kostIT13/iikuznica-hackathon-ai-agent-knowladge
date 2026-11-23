from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import Connection, Engine, func, select

from ai_kuznica.access.sessions import Principal
from ai_kuznica.agent.schema import runs
from ai_kuznica.agent.signatory_input import (
    amount_from_question,
    clarification_amount,
    question_entity,
)
from ai_kuznica.documents.registry import Citation, DocumentRegistry
from ai_kuznica.processes.signatory import Decision, DecisionStatus, resolve_signatory


class ChatError(Exception):
    def __init__(
        self,
        code: Literal[
            "NOT_FOUND",
            "IDEMPOTENCY_CONFLICT",
            "STALE_CLARIFICATION",
            "INVALID_REQUEST",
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
    status: DecisionStatus
    legal_entity: str | None = None
    amount: Decimal | None = None
    role: str | None = None
    citation_ids: list[UUID]
    clarification_id: UUID | None = None


@dataclass(frozen=True)
class CompletedRun:
    result: RunResult
    citations: tuple[Citation, ...]
    replayed: bool = False


class Chat:
    def __init__(self, engine: Engine, registry: DocumentRegistry) -> None:
        self._engine = engine
        self._registry = registry

    def submit(
        self,
        owner: Principal,
        client_message_id: UUID,
        conversation_id: UUID | None,
        message: Question | ClarificationAnswer,
        today: date,
    ) -> CompletedRun:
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
            if conversation_id is not None:
                data = connection.scalar(
                    select(runs.c.result)
                    .where(
                        runs.c.owner == owner.session_id,
                        runs.c.conversation_id == conversation_id,
                    )
                    .order_by(runs.c.created_at.desc(), runs.c.id.desc())
                    .limit(1)
                )
                if data is None:
                    raise ChatError("NOT_FOUND")
                previous = RunResult.model_validate(data)
            if isinstance(message, Question):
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
                amount = clarification_amount(message.value)
                if amount is None:
                    raise ChatError("INVALID_REQUEST")

            decision = Decision("insufficient_evidence")
            if entity is not None:
                decision = resolve_signatory(
                    connection,
                    self._registry,
                    owner.profile,
                    "agency",
                    entity,
                    on_date,
                    amount,
                )
            result = RunResult(
                run_id=uuid4(),
                conversation_id=conversation_id or uuid4(),
                as_of=on_date,
                status=decision.status,
                legal_entity=entity,
                amount=amount,
                role=decision.role,
                citation_ids=[item.chunk_id for item in decision.citations],
                clarification_id=uuid4()
                if decision.status == "needs_clarification"
                else None,
            )
            connection.execute(
                runs.insert().values(
                    id=result.run_id,
                    owner=owner.session_id,
                    client_message_id=client_message_id,
                    conversation_id=result.conversation_id,
                    request_hash=request_hash,
                    result=result.model_dump(mode="json"),
                )
            )
            return CompletedRun(result, decision.citations)

    def get(self, owner: Principal, run_id: UUID) -> CompletedRun:
        with self._engine.connect() as connection:
            data = connection.scalar(
                select(runs.c.result).where(
                    runs.c.id == run_id,
                    runs.c.owner == owner.session_id,
                )
            )
            if data is None:
                raise ChatError("NOT_FOUND")
            return self._restore(connection, owner, data)

    def _restore(
        self, connection: Connection, owner: Principal, data: dict
    ) -> CompletedRun:
        result = RunResult.model_validate(data)
        citations = self._registry.get_citations(
            connection, result.citation_ids, owner.profile
        )
        if len(citations) != len(result.citation_ids):
            raise ChatError("NOT_FOUND")
        return CompletedRun(
            result, tuple(citations[key] for key in result.citation_ids), replayed=True
        )
