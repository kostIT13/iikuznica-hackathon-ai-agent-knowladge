"""Persistence contract for unapproved process-stage drafts."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from ai_kuznica.processes.extraction.domain.stage_candidates import (
    ProcessStageCandidate,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import ProcessStageDrafts
from ai_kuznica.processes.extraction.domain.stages import ProcessParagraphIssue


@dataclass(frozen=True)
class ProcessStageSource:
    version_id: str
    source_path: str
    source_sha256: str


@dataclass(frozen=True)
class StageReviewContext:
    candidate: ProcessStageCandidate
    source_path: str
    current_source_sha256: str | None


@dataclass(frozen=True)
class StageDecision:
    candidate_id: UUID
    state: str
    decided_at: datetime
    decided_by: str
    decision_note: str | None
    reviewed_drafts: ProcessStageDrafts | None


class ProcessStageCandidateStore(Protocol):
    def source_for_extraction(self, version_id: str) -> ProcessStageSource | None: ...

    def create_pending(
        self,
        version_id: str,
        source_sha256: str,
        model: str,
        drafts: ProcessStageDrafts,
        parse_issues: tuple[ProcessParagraphIssue, ...],
    ) -> ProcessStageCandidate: ...

    def for_specialist(
        self, offset: int, limit: int, state: str
    ) -> list[ProcessStageCandidate]: ...

    def reviewable_for_specialist(
        self, candidate_id: UUID
    ) -> StageReviewContext | None: ...

    def record_decision(
        self,
        candidate_id: UUID,
        source_sha256: str,
        reviewer_id: str,
        decision: str,
        reviewed_drafts: ProcessStageDrafts | None,
        note: str | None,
    ) -> StageDecision | None: ...
