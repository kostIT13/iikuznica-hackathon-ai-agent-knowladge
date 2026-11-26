from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Connection, Engine, select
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
                issues.c.created_at,
            )
            .where(issues.c.state == "open")
            .order_by(issues.c.created_at, issues.c.id)
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            return [
                QualityIssue(**row) for row in connection.execute(statement).mappings()
            ]
