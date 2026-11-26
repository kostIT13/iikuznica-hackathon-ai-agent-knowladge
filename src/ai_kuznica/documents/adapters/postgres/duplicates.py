"""Persistence and specialist review for exact-content duplicate candidates."""

from uuid import UUID

from sqlalchemy import Engine, func, select, update

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.schema import (
    document_acl,
    document_duplicate_candidates,
    document_versions,
    documents,
)
from ai_kuznica.documents.domain.models import (
    DuplicateCandidate,
    DuplicateReviewDecision,
)


class DuplicateCandidateRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list(self, offset: int, limit: int, state: str) -> list[DuplicateCandidate]:
        left_version = document_versions.alias("left_version")
        right_version = document_versions.alias("right_version")
        left_document = documents.alias("left_document")
        right_document = documents.alias("right_document")
        left_acl = document_acl.alias("left_acl")
        right_acl = document_acl.alias("right_acl")
        left_profiles = (
            select(func.array_agg(left_acl.c.profile))
            .where(left_acl.c.document_id == left_document.c.id)
            .scalar_subquery()
        )
        right_profiles = (
            select(func.array_agg(right_acl.c.profile))
            .where(right_acl.c.document_id == right_document.c.id)
            .scalar_subquery()
        )
        query = (
            select(
                document_duplicate_candidates,
                left_version.c.id.label("left_version"),
                left_document.c.id.label("left_document_id"),
                left_document.c.title.label("left_title"),
                left_version.c.effective_from.label("left_effective_from"),
                left_version.c.effective_to.label("left_effective_to"),
                left_document.c.owner_id.label("left_owner_id"),
                left_document.c.source_system.label("left_source_system"),
                left_document.c.external_id.label("left_external_id"),
                left_profiles.label("left_profiles"),
                right_version.c.id.label("right_version"),
                right_document.c.id.label("right_document_id"),
                right_document.c.title.label("right_title"),
                right_version.c.effective_from.label("right_effective_from"),
                right_version.c.effective_to.label("right_effective_to"),
                right_document.c.owner_id.label("right_owner_id"),
                right_document.c.source_system.label("right_source_system"),
                right_document.c.external_id.label("right_external_id"),
                right_profiles.label("right_profiles"),
            )
            .join(
                left_version,
                left_version.c.id == document_duplicate_candidates.c.left_version_id,
            )
            .join(left_document, left_document.c.id == left_version.c.document_id)
            .join(
                right_version,
                right_version.c.id == document_duplicate_candidates.c.right_version_id,
            )
            .join(right_document, right_document.c.id == right_version.c.document_id)
            .where(document_duplicate_candidates.c.state == state)
            .where(
                select(document_acl.c.document_id)
                .where(
                    document_acl.c.document_id == left_document.c.id,
                    document_acl.c.profile == Profile.SPECIALIST.value,
                )
                .exists(),
                select(document_acl.c.document_id)
                .where(
                    document_acl.c.document_id == right_document.c.id,
                    document_acl.c.profile == Profile.SPECIALIST.value,
                )
                .exists(),
            )
            .order_by(
                document_duplicate_candidates.c.detected_at,
                document_duplicate_candidates.c.id,
            )
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            return [
                DuplicateCandidate(
                    id=row.id,
                    source_sha256=row.source_sha256,
                    detected_at=row.detected_at,
                    state=row.state,
                    left_version_id=row.left_version,
                    left_document_id=row.left_document_id,
                    left_title=row.left_title,
                    left_effective_from=row.left_effective_from,
                    left_effective_to=row.left_effective_to,
                    left_owner_id=row.left_owner_id,
                    left_source_system=row.left_source_system,
                    left_external_id=row.left_external_id,
                    left_profiles=tuple(row.left_profiles or ()),
                    right_version_id=row.right_version,
                    right_document_id=row.right_document_id,
                    right_title=row.right_title,
                    right_effective_from=row.right_effective_from,
                    right_effective_to=row.right_effective_to,
                    right_owner_id=row.right_owner_id,
                    right_source_system=row.right_source_system,
                    right_external_id=row.right_external_id,
                    right_profiles=tuple(row.right_profiles or ()),
                    decided_at=row.decided_at,
                    decided_by=row.decided_by,
                    decision_note=row.decision_note,
                )
                for row in connection.execute(query).mappings()
            ]

    def decide(
        self,
        candidate_id: UUID,
        decision: str,
        reviewer_id: str,
        note: str | None,
    ) -> DuplicateReviewDecision | None:
        left_version = document_versions.alias("decision_left_version")
        right_version = document_versions.alias("decision_right_version")
        left_access = (
            select(document_acl.c.document_id)
            .select_from(
                left_version.join(
                    document_acl,
                    document_acl.c.document_id == left_version.c.document_id,
                )
            )
            .where(
                left_version.c.id == document_duplicate_candidates.c.left_version_id,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
            .exists()
        )
        right_access = (
            select(document_acl.c.document_id)
            .select_from(
                right_version.join(
                    document_acl,
                    document_acl.c.document_id == right_version.c.document_id,
                )
            )
            .where(
                right_version.c.id == document_duplicate_candidates.c.right_version_id,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
            .exists()
        )
        with self._engine.begin() as connection:
            updated = connection.execute(
                update(document_duplicate_candidates)
                .where(
                    document_duplicate_candidates.c.id == candidate_id,
                    document_duplicate_candidates.c.state == "pending",
                    left_access,
                    right_access,
                )
                .values(
                    state=decision,
                    decided_at=func.clock_timestamp(),
                    decided_by=reviewer_id,
                    decision_note=note,
                )
                .returning(
                    document_duplicate_candidates.c.id,
                    document_duplicate_candidates.c.state,
                    document_duplicate_candidates.c.decided_at,
                    document_duplicate_candidates.c.decided_by,
                    document_duplicate_candidates.c.decision_note,
                )
            ).one_or_none()
        if updated is None:
            return None
        return DuplicateReviewDecision(
            candidate_id=updated.id,
            state=updated.state,
            decided_at=updated.decided_at,
            decided_by=updated.decided_by,
            decision_note=updated.decision_note,
        )
