from datetime import datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse, forbidden, not_found
from ai_kuznica.api.schemas.citations import CitationResponse, render_citation
from ai_kuznica.quality.adapters.postgres.issues import PostgresQualityIssueStore
from ai_kuznica.quality.application.answers import QualityAnswers
from ai_kuznica.quality.domain.issues import IssueReason, VerifiedAnswerDraft
from ai_kuznica.retrieval.application.search import DocumentSearch
from ai_kuznica.retrieval.domain.models import EmbeddingUnavailable


class QualityIssueResponse(BaseModel):
    id: UUID
    run_id: UUID
    conversation_id: UUID
    question: str
    reason: IssueReason
    created_at: datetime
    source_chunk_ids: list[UUID]


class QualityIssueReport(BaseModel):
    issues: list[QualityIssueResponse]
    has_more: bool


class EvidenceReport(BaseModel):
    citations: list[CitationResponse]


class PublishQualityAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=5, max_length=5000)
    citation_ids: list[UUID] = Field(min_length=1, max_length=8)
    profiles: list[Profile] = Field(min_length=1, max_length=2)

    @field_validator("answer")
    @classmethod
    def normalize_answer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("answer cannot be blank")
        return cleaned

    @field_validator("citation_ids", "profiles")
    @classmethod
    def require_unique(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("values must be unique")
        return value


class PublishedQualityAnswer(BaseModel):
    issue_id: UUID
    answer: str
    citation_ids: list[UUID]
    profiles: list[Profile]
    published_at: datetime


def create_quality_router(
    store: PostgresQualityIssueStore,
    answers: QualityAnswers,
    search: DocumentSearch,
    sessions: PrincipalResolver | None,
    timezone: ZoneInfo,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["quality"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {
        status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 422, 503)
    }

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
                    source_chunk_ids=list(item.source_chunk_ids),
                )
                for item in items[:limit]
            ],
            has_more=len(items) > limit,
        )

    @router.get("/quality/evidence", responses=errors)
    def find_evidence(
        query: Annotated[str, Query(min_length=3, max_length=500)],
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> EvidenceReport:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        today = datetime.now(timezone).date()
        try:
            found = search.search(query, Profile.SPECIALIST, today, 8)
        except (SQLAlchemyError, EmbeddingUnavailable, httpx.HTTPError):
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Поиск оснований временно недоступен."
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return EvidenceReport(
            citations=[render_citation(item, today) for item in found.citations]
        )

    @router.put("/quality/issues/{issue_id}/publish", responses=errors)
    def publish_answer(
        issue_id: UUID,
        request: PublishQualityAnswer,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> PublishedQualityAnswer:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            published = answers.publish(
                VerifiedAnswerDraft(
                    issue_id=issue_id,
                    answer=request.answer,
                    citation_ids=tuple(request.citation_ids),
                    profiles=tuple(request.profiles),
                    reviewer_id=principal.session_id,
                ),
                datetime.now(timezone).date(),
            )
        except LookupError:
            raise not_found() from None
        except ValueError as error:
            raise ApiError(409, "QUALITY_ISSUE_STALE", str(error)) from None
        except SQLAlchemyError:
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Не удалось опубликовать ответ."
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return PublishedQualityAnswer(
            issue_id=published.issue_id,
            answer=published.answer,
            citation_ids=list(published.citation_ids),
            profiles=list(published.profiles),
            published_at=published.published_at,
        )

    return router
