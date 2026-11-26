from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.access.application.sessions import DemoSessions
from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse, forbidden
from ai_kuznica.metadata.adapters.postgres.repository import (
    MetadataCandidateRepository,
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
    created_at: datetime


class MetadataCandidateReport(BaseModel):
    candidates: list[MetadataCandidateResponse]
    has_more: bool


def create_metadata_router(
    repository: MetadataCandidateRepository, sessions: DemoSessions | None
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["metadata"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {status: {"model": ErrorResponse} for status in (401, 403, 422, 503)}

    @router.get("/metadata-candidates", responses=errors)
    def list_pending(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> MetadataCandidateReport:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            matches = repository.pending_for_specialist(offset, limit)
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
                    created_at=item.created_at,
                )
                for item in matches[:limit]
            ],
            has_more=len(matches) > limit,
        )

    return router
