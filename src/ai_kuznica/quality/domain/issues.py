import re
from dataclasses import dataclass
from datetime import date, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID

from ai_kuznica.access.domain.models import Profile

IssueReason = Literal["insufficient_evidence", "conflicting_sources"]
ISSUE_REASONS = ("insufficient_evidence", "conflicting_sources")


def question_key(question: str) -> str:
    normalized = " ".join(re.sub(r"[^\w]+", " ", question.casefold()).split())
    return sha256(normalized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class QualityIssue:
    id: UUID
    run_id: UUID
    conversation_id: UUID
    question: str
    reason: IssueReason
    created_at: datetime
    source_chunk_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class VerifiedAnswer:
    id: UUID
    issue_id: UUID
    revision_number: int
    question: str
    answer: str
    citation_ids: tuple[UUID, ...]
    profiles: tuple[Profile, ...]
    published_at: datetime
    review_due: date
    retired_at: datetime | None = None


@dataclass(frozen=True)
class VerifiedAnswerDraft:
    issue_id: UUID
    answer: str
    citation_ids: tuple[UUID, ...]
    profiles: tuple[Profile, ...]
    reviewer_id: str
