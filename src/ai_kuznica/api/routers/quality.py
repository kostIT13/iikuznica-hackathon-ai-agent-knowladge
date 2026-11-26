from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse, forbidden
from ai_kuznica.quality.adapters.postgres.issues import PostgresQualityIssueStore
from ai_kuznica.quality.domain.issues import IssueReason


class QualityIssueResponse(BaseModel):
    id: UUID
    run_id: UUID
    conversation_id: UUID
    question: str
    reason: IssueReason
    created_at: datetime


class QualityIssueReport(BaseModel):
    issues: list[QualityIssueResponse]
    has_more: bool


def create_quality_router(
    store: PostgresQualityIssueStore, sessions: PrincipalResolver | None
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["quality"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {status: {"model": ErrorResponse} for status in (401, 403, 503)}

    @router.get("/quality/issues", responses=errors)
    def list_issues(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> QualityIssueReport:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            items = store.list_open(offset, limit)
        except SQLAlchemyError:
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Очередь вопросов временно недоступна."
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return QualityIssueReport(
            issues=[
                QualityIssueResponse(
                    id=item.id,
                    run_id=item.run_id,
                    conversation_id=item.conversation_id,
                    question=item.question,
                    reason=item.reason,
                    created_at=item.created_at,
                )
                for item in items[:limit]
            ],
            has_more=len(items) > limit,
        )

    return router
