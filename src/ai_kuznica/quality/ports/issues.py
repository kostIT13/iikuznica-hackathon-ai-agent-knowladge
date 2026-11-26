from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from sqlalchemy import Connection

from ai_kuznica.quality.domain.issues import IssueReason, QualityIssue


class QualityIssueStore(Protocol):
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
    ) -> None: ...

    def list_open(self, offset: int, limit: int) -> Sequence[QualityIssue]: ...

    def dismiss(self, issue_id: UUID, reviewer_id: str, reason: str) -> None: ...
