from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

IssueReason = Literal["insufficient_evidence", "conflicting_sources"]
ISSUE_REASONS = ("insufficient_evidence", "conflicting_sources")


@dataclass(frozen=True)
class QualityIssue:
    id: UUID
    run_id: UUID
    conversation_id: UUID
    question: str
    reason: IssueReason
    created_at: datetime
