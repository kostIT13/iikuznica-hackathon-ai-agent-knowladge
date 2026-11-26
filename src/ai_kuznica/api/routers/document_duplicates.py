"""Specialist endpoints for reviewing exact-content document matches."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse, forbidden
from ai_kuznica.documents.adapters.postgres.duplicates import (
    DuplicateCandidateRepository,
)
from ai_kuznica.documents.domain.models import DuplicateCandidate


class DuplicateDocumentRef(BaseModel):
    document_id: str
    title: str
    version_id: str
    effective_from: date
    effective_to: date | None
    owner_id: str | None
    source_system: str | None
    external_id: str | None
    access_profiles: list[str]


class DuplicateCandidateResponse(BaseModel):
    candidate_id: UUID
    source_sha256: str
    detected_at: datetime
    state: Literal["pending", "same_content", "keep_separate"]
    left: DuplicateDocumentRef
    right: DuplicateDocumentRef
    decided_at: datetime | None
    decided_by: str | None
    decision_note: str | None


class DuplicateCandidateReport(BaseModel):
    candidates: list[DuplicateCandidateResponse]
    has_more: bool


class DuplicateDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["same_content", "keep_separate"]
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        return cleaned or None


class DuplicateDecisionResponse(BaseModel):
    candidate_id: UUID
    state: Literal["same_content", "keep_separate"]
    decided_at: datetime
    decided_by: str
    decision_note: str | None


def create_document_duplicates_router(
    repository: DuplicateCandidateRepository,
    sessions: PrincipalResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["document-duplicates"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {
        status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 422, 503)
    }

    @router.get("/document-duplicate-candidates", responses=errors)
    def list_candidates(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        state: Annotated[
            Literal["pending", "same_content", "keep_separate"], Query()
        ] = "pending",
    ) -> DuplicateCandidateReport:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            candidates = repository.list(offset, limit, state)
        except SQLAlchemyError:
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Очередь совпадений временно недоступна."
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return DuplicateCandidateReport(
            candidates=[_render(item) for item in candidates[:limit]],
            has_more=len(candidates) > limit,
        )

    @router.put(
        "/document-duplicate-candidates/{candidate_id}/decision", responses=errors
    )
    def decide(
        candidate_id: UUID,
        request: DuplicateDecisionRequest,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> DuplicateDecisionResponse:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            updated = repository.decide(
                candidate_id,
                request.decision,
                principal.session_id,
                request.note,
            )
        except SQLAlchemyError:
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Решение по совпадению не сохранено."
            ) from None
        if updated is None:
            raise ApiError(
                409,
                "CANDIDATE_STALE",
                "Совпадение не найдено или уже проверено.",
            )
        response.headers["Cache-Control"] = "no-store"
        return DuplicateDecisionResponse(
            candidate_id=updated.candidate_id,
            state=updated.state,
            decided_at=updated.decided_at,
            decided_by=updated.decided_by,
            decision_note=updated.decision_note,
        )

    return router


def _render(candidate: DuplicateCandidate) -> DuplicateCandidateResponse:
    return DuplicateCandidateResponse(
        candidate_id=candidate.id,
        source_sha256=candidate.source_sha256,
        detected_at=candidate.detected_at,
        state=candidate.state,
        left=DuplicateDocumentRef(
            document_id=candidate.left_document_id,
            title=candidate.left_title,
            version_id=candidate.left_version_id,
            effective_from=candidate.left_effective_from,
            effective_to=candidate.left_effective_to,
            owner_id=candidate.left_owner_id,
            source_system=candidate.left_source_system,
            external_id=candidate.left_external_id,
            access_profiles=list(candidate.left_profiles),
        ),
        right=DuplicateDocumentRef(
            document_id=candidate.right_document_id,
            title=candidate.right_title,
            version_id=candidate.right_version_id,
            effective_from=candidate.right_effective_from,
            effective_to=candidate.right_effective_to,
            owner_id=candidate.right_owner_id,
            source_system=candidate.right_source_system,
            external_id=candidate.right_external_id,
            access_profiles=list(candidate.right_profiles),
        ),
        decided_at=candidate.decided_at,
        decided_by=candidate.decided_by,
        decision_note=candidate.decision_note,
    )
