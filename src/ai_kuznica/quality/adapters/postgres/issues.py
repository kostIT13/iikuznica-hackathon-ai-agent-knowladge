from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Connection, Engine, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.quality.adapters.postgres.schema import issues
from ai_kuznica.quality.domain.issues import IssueReason, QualityIssue


class PostgresQualityIssueStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(
        self,
        connection: Connection,
        *,
        issue_id: UUID,
        run_id: UUID,
        conversation_id: UUID,
        owner: str,
        question: str,
        reason: IssueReason,
        source_chunk_ids: tuple[UUID, ...],
    ) -> None:
        connection.execute(
            insert(issues)
            .values(
                id=issue_id,
                run_id=run_id,
                conversation_id=conversation_id,
                owner=owner,
                question=question,
                reason=reason,
                source_chunk_ids=[str(item) for item in source_chunk_ids],
            )
            .on_conflict_do_nothing(index_elements=[issues.c.run_id])
        )

    def list_open(self, offset: int, limit: int) -> Sequence[QualityIssue]:
        statement = (
            select(
                issues.c.id,
                issues.c.run_id,
                issues.c.conversation_id,
                issues.c.question,
                issues.c.reason,
                issues.c.source_chunk_ids,
                issues.c.created_at,
            )
            .where(issues.c.state == "open")
            .order_by(issues.c.created_at, issues.c.id)
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            return [
                QualityIssue(
                    **{
                        **row,
                        "source_chunk_ids": tuple(
                            UUID(value) for value in row["source_chunk_ids"]
                        ),
                    }
                )
                for row in connection.execute(statement).mappings()
            ]

    def dismiss(self, issue_id: UUID, reviewer_id: str, reason: str) -> None:
        with self._engine.begin() as connection:
            issue = connection.execute(
                select(issues.c.state).where(issues.c.id == issue_id).with_for_update()
            ).scalar_one_or_none()
            if issue is None:
                raise LookupError("Quality issue not found")
            if issue != "open":
                raise ValueError("Quality issue is no longer open")
            connection.execute(
                update(issues).where(issues.c.id == issue_id).values(
                    state="dismissed", closed_at=func.clock_timestamp(),
                    closed_by=reviewer_id, closure_reason=reason.strip(),
                )
            )
