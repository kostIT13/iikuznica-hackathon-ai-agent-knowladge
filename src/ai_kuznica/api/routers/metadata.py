from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse, forbidden, not_found
from ai_kuznica.metadata.adapters.postgres.repository import (
    MetadataCandidateRepository,
)
from ai_kuznica.metadata.application.review import (
    CandidateNotFound,
    CandidateStale,
    MetadataReview,
    ReviewSourceUnavailable,
    decide_candidate,
)
from ai_kuznica.metadata.domain.candidates import DocumentMetadataDraft


class MetadataCandidateResponse(BaseModel):
    candidate_id: UUID
    version_id: str
    document_id: str | None
    document_title: str | None
    document_number: str | None
    source_sha256: str
    prompt_version: str
    schema_version: int
    model: str
    draft: DocumentMetadataDraft
    reviewed_draft: DocumentMetadataDraft | None
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime
    state: Literal["pending", "approved"]


class MetadataCandidateReport(BaseModel):
    candidates: list[MetadataCandidateResponse]
    has_more: bool


class MetadataReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    reviewed_draft: DocumentMetadataDraft | None = None
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        return cleaned or None

    @model_validator(mode="after")
    def require_reviewed_draft_for_approval(self) -> "MetadataReviewRequest":
        if self.decision == "approve" and self.reviewed_draft is None:
            raise ValueError("approval requires a reviewed draft")
        if self.decision == "reject" and self.reviewed_draft is not None:
            raise ValueError("rejection cannot include an approved draft")
        return self


class MetadataReviewResponse(BaseModel):
    candidate_id: UUID
    state: Literal["approved", "rejected"]
    decided_at: datetime
    decision_note: str | None
    reviewed_draft: DocumentMetadataDraft | None


class MetadataApplicationResponse(BaseModel):
    application_id: UUID
    candidate_id: UUID
    version_id: str
    source_sha256: str
    before_values: dict[str, object]
    applied_values: dict[str, object]
    applied_at: datetime


def create_metadata_router(
    repository: MetadataCandidateRepository,
    sessions: PrincipalResolver | None,
    files_root: Path,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["metadata"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {
        status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 422, 503)
    }

    @router.get("/metadata-candidates", responses=errors)
    def list_pending(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        state: Annotated[Literal["pending", "approved"], Query()] = "pending",
    ) -> MetadataCandidateReport:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            matches = repository.for_specialist(offset, limit, state)
        except SQLAlchemyError:
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Список кандидатов временно недоступен.",
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return MetadataCandidateReport(
            candidates=[
                MetadataCandidateResponse(
                    candidate_id=item.id,
                    version_id=item.version_id,
                    document_id=item.document_id,
                    document_title=item.document_title,
                    document_number=item.document_number,
                    source_sha256=item.source_sha256,
                    prompt_version=item.prompt_version,
                    schema_version=item.schema_version,
                    model=item.model,
                    draft=item.draft,
                    reviewed_draft=item.reviewed_draft,
                    decision_note=item.decision_note,
                    decided_at=item.decided_at,
                    created_at=item.created_at,
                    state=item.state,
                )
                for item in matches[:limit]
            ],
            has_more=len(matches) > limit,
        )

    @router.put(
        "/metadata-candidates/{candidate_id}/decision",
        responses=errors,
    )
    def decide(
        candidate_id: UUID,
        request: MetadataReviewRequest,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> MetadataReviewResponse:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            result = decide_candidate(
                MetadataReview(
                    candidate_id=candidate_id,
                    decision=request.decision,
                    reviewer_id=principal.session_id,
                    reviewed_draft=request.reviewed_draft,
                    note=request.note,
                ),
                repository,
                files_root,
            )
        except CandidateNotFound:
            raise not_found() from None
        except CandidateStale:
            raise ApiError(
                409,
                "CANDIDATE_STALE",
                "Источник изменился или кандидат уже обработан.",
            ) from None
        except ReviewSourceUnavailable:
            raise ApiError(
                503,
                "SOURCE_PROCESSING_UNAVAILABLE",
                "Не удалось проверить оригинал документа.",
            ) from None
        except ValueError:
            raise ApiError(
                422,
                "INVALID_EVIDENCE",
                "Цитаты черновика должны совпадать с указанными страницами оригинала.",
            ) from None
        except SQLAlchemyError:
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Решение эксперта временно не сохранено.",
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return MetadataReviewResponse(
            candidate_id=result.id,
            state=result.state,
            decided_at=result.decided_at,
            decision_note=result.decision_note,
            reviewed_draft=result.reviewed_draft,
        )

    @router.post(
        "/metadata-candidates/{candidate_id}/apply",
        responses=errors,
    )
    def apply_approved(
        candidate_id: UUID,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> MetadataApplicationResponse:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            application = repository.apply_approved(candidate_id, principal.session_id)
        except ValueError as error:
            raise ApiError(
                422,
                "METADATA_NOT_APPLICABLE",
                str(error),
            ) from None
        except SQLAlchemyError:
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Не удалось применить утверждённые метаданные.",
            ) from None
        if application is None:
            raise not_found()
        response.headers["Cache-Control"] = "no-store"
        return MetadataApplicationResponse(
            application_id=application.id,
            candidate_id=application.candidate_id,
            version_id=application.version_id,
            source_sha256=application.source_sha256,
            before_values=application.before_values,
            applied_values=application.applied_values,
            applied_at=application.applied_at,
        )

    return router
