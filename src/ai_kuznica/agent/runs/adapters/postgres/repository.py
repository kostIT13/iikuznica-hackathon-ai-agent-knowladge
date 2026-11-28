from typing import Any
from uuid import UUID

from sqlalchemy import Engine, func, null, select, update
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.agent.persistence.schema import runs
from ai_kuznica.agent.runs.domain import RunRecord, RunState, StartedRun


class PostgresRunRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def start(
        self,
        *,
        run_id: UUID,
        owner: str,
        client_message_id: UUID,
        conversation_id: UUID,
        request_hash: str,
        question: str | None,
    ) -> StartedRun:
        statement = (
            insert(runs)
            .values(
                id=run_id,
                owner=owner,
                client_message_id=client_message_id,
                conversation_id=conversation_id,
                request_hash=request_hash,
                question=question,
                status=RunState.RUNNING.value,
                result=null(),
                started_at=func.clock_timestamp(),
                finished_at=None,
            )
            .on_conflict_do_nothing(
                index_elements=[runs.c.owner, runs.c.client_message_id]
            )
            .returning(*runs.c)
        )
        with self._engine.begin() as connection:
            row = connection.execute(statement).mappings().one_or_none()
            created = row is not None
            if row is None:
                row = (
                    connection.execute(
                        select(runs).where(
                            runs.c.owner == owner,
                            runs.c.client_message_id == client_message_id,
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
        if row is None:
            raise RuntimeError("idempotent run row disappeared")
        return StartedRun(self._record(row), created)

    def get(self, owner: str, run_id: UUID) -> RunRecord | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    select(runs).where(runs.c.owner == owner, runs.c.id == run_id)
                )
                .mappings()
                .one_or_none()
            )
        return self._record(row) if row is not None else None

    def finish(
        self,
        owner: str,
        run_id: UUID,
        status: RunState,
        *,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
    ) -> RunRecord | None:
        if status is RunState.RUNNING:
            raise ValueError("running is not a terminal state")
        statement = (
            update(runs)
            .where(
                runs.c.owner == owner,
                runs.c.id == run_id,
                runs.c.status == RunState.RUNNING.value,
            )
            .values(
                status=status.value,
                result=null() if result is None else result,
                error_code=error_code,
                finished_at=func.clock_timestamp(),
            )
            .returning(*runs.c)
        )
        with self._engine.begin() as connection:
            row = connection.execute(statement).mappings().one_or_none()
            if row is None:
                row = (
                    connection.execute(
                        select(runs).where(runs.c.owner == owner, runs.c.id == run_id)
                    )
                    .mappings()
                    .one_or_none()
                )
        return self._record(row) if row is not None else None

    @staticmethod
    def _record(row) -> RunRecord:
        return RunRecord(
            run_id=row["id"],
            owner=row["owner"],
            client_message_id=row["client_message_id"],
            conversation_id=row["conversation_id"],
            request_hash=row["request_hash"],
            status=RunState(row["status"]),
            result=row["result"],
            error_code=row["error_code"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
        )
