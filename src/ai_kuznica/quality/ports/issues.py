from collections.abc import Sequence
from datetime import datetime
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
    ) -> None: ...

    def list_open(self, offset: int, limit: int) -> Sequence[QualityIssue]: ...


class QualityIssueClock(Protocol):
    def now(self) -> datetime: ...
