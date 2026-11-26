from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from ai_kuznica.metadata.adapters.postgres.repository import (
    MetadataCandidateRepository,
    MetadataDecision,
)
from ai_kuznica.metadata.application.sources import (
    PublishedSourceError,
    load_verified_pages,
)
from ai_kuznica.metadata.domain.candidates import (
    DocumentMetadataDraft,
    validate_evidence_pages,
)


class CandidateNotFound(Exception):
    pass


class CandidateStale(Exception):
    pass


class ReviewSourceUnavailable(Exception):
    pass


@dataclass(frozen=True)
class MetadataReview:
    candidate_id: UUID
    decision: Literal["approve", "reject"]
    reviewer_id: str
    reviewed_draft: DocumentMetadataDraft | None
    note: str | None


def decide_candidate(
    review: MetadataReview,
    repository: MetadataCandidateRepository,
    files_root,
) -> MetadataDecision:
    candidate = repository.reviewable_for_specialist(review.candidate_id)
    if candidate is None:
        raise CandidateNotFound
    if candidate.current_source_sha256 != candidate.source_sha256:
        raise CandidateStale

    state = "approved" if review.decision == "approve" else "rejected"
    draft = review.reviewed_draft if state == "approved" else None
    if draft is not None:
        try:
            pages = load_verified_pages(
                candidate.source_path, candidate.source_sha256, files_root
            )
        except PublishedSourceError as error:
            raise CandidateStale from error
        except (OSError, ValueError):
            raise ReviewSourceUnavailable from None
        validate_evidence_pages(
            draft, tuple((page.number, page.text) for page in pages)
        )

    result = repository.record_decision(
        review.candidate_id,
        candidate.source_sha256,
        review.reviewer_id,
        state,
        draft,
        review.note,
    )
    if result is None:
        raise CandidateStale
    return result
