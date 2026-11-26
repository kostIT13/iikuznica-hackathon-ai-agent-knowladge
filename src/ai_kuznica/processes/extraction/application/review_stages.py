"""Validate and persist expert review without publishing process rules."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from ai_kuznica.metadata.application.sources import (
    PublishedSourceError,
    load_verified_pages,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import (
    ProcessStageDrafts,
    validate_stage_evidence,
)
from ai_kuznica.processes.extraction.domain.stages import parse_process_paragraphs
from ai_kuznica.processes.extraction.ports.stage_candidates import (
    ProcessStageCandidateStore,
    StageDecision,
)


class StageCandidateNotFound(Exception):
    pass


class StageCandidateStale(Exception):
    pass


class StageSourceUnavailable(Exception):
    pass


@dataclass(frozen=True)
class ProcessStageReview:
    candidate_id: UUID
    decision: Literal["approve", "reject"]
    reviewer_id: str
    reviewed_drafts: ProcessStageDrafts | None
    note: str | None


def decide_process_stage_candidate(
    review: ProcessStageReview,
    repository: ProcessStageCandidateStore,
    files_root,
) -> StageDecision:
    context = repository.reviewable_for_specialist(review.candidate_id)
    if context is None:
        raise StageCandidateNotFound
    candidate = context.candidate
    if context.current_source_sha256 != candidate.source_sha256:
        raise StageCandidateStale

    decision = "approved" if review.decision == "approve" else "rejected"
    reviewed = review.reviewed_drafts if decision == "approved" else None
    if reviewed is not None:
        try:
            pages = load_verified_pages(
                context.source_path, candidate.source_sha256, files_root
            )
        except PublishedSourceError as error:
            raise StageCandidateStale from error
        except (OSError, ValueError):
            raise StageSourceUnavailable from None
        parsed = parse_process_paragraphs(
            candidate.version_id,
            pages,
            has_page_numbers=context.source_path.lower().endswith(".pdf"),
        )
        validate_stage_evidence(reviewed, parsed.paragraphs)

    result = repository.record_decision(
        review.candidate_id,
        candidate.source_sha256,
        review.reviewer_id,
        decision,
        reviewed,
        review.note,
    )
    if result is None:
        raise StageCandidateStale
    return result
