from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

Vote = Literal["up", "down"]
JournalReason = Literal[
    "insufficient_evidence", "conflicting_sources", "search_only", "technical_error"
]
JOURNAL_REASONS = (
    "insufficient_evidence",
    "conflicting_sources",
    "search_only",
    "technical_error",
)


@dataclass(frozen=True)
class JournalEntry:
    message_id: UUID
    question: str | None
    created_at: datetime
    status: JournalReason


@dataclass(frozen=True)
class FeedbackReport:
    status_counts: dict[str, int]
    votes: dict[Vote, int]
    entries: list[JournalEntry]
    has_more: bool
