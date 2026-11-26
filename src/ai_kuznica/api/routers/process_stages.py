"""Specialist review API for process-stage extraction candidates."""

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
from ai_kuznica.processes.adapters.postgres.stage_graph import (
    ProcessGraphRepository,
)
from ai_kuznica.processes.extraction.application.review_stages import (
    ProcessStageReview,
    StageCandidateNotFound,
    StageCandidateStale,
    StageSourceUnavailable,
    decide_process_stage_candidate,
)
from ai_kuznica.processes.extraction.domain.stage_candidates import (
    ProcessStageCandidate,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import ProcessStageDrafts
from ai_kuznica.processes.extraction.ports.stage_candidates import (
    ProcessStageCandidateStore,
)


class ProcessStageCandidateResponse(BaseModel):
    candidate_id: UUID
    version_id: str
    document_id: str | None
    document_title: str | None
    source_sha256: str
    prompt_version: str
    schema_version: int
    model: str
    drafts: ProcessStageDrafts
    reviewed_drafts: ProcessStageDrafts | None
    parse_issues: list[dict[str, object]]
    decision_note: str | None
    decided_at: datetime | None
    decided_by: str | None
    created_at: datetime
    state: Literal["pending", "approved", "rejected"]
    graph_published: bool


class ProcessStageCandidateReport(BaseModel):
    candidates: list[ProcessStageCandidateResponse]
    has_more: bool


class ProcessStageReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    reviewed_drafts: ProcessStageDrafts | None = None
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        cleaned = value.strip() if value else None
        return cleaned or None

    @model_validator(mode="after")
    def validate_decision_payload(self) -> "ProcessStageReviewRequest":
        if self.decision == "approve" and self.reviewed_drafts is None:
            raise ValueError("approval requires reviewed drafts")
        if self.decision == "reject" and self.reviewed_drafts is not None:
            raise ValueError("rejection cannot include reviewed drafts")
        if (
            self.decision == "approve"
            and self.reviewed_drafts is not None
            and not self.reviewed_drafts.stages
        ):
            raise ValueError("approval requires at least one process stage")
        return self


class ProcessStageDecisionResponse(BaseModel):
    candidate_id: UUID
    state: Literal["approved", "rejected"]
    decided_at: datetime
    decided_by: str
    decision_note: str | None
    reviewed_drafts: ProcessStageDrafts | None


class ProcessGraphPublicationResponse(BaseModel):
    graph_id: UUID
    version_id: str
    stages: int
    published_at: datetime


def create_process_stages_router(
    repository: ProcessStageCandidateStore,
    graph_repository: ProcessGraphRepository,
    sessions: PrincipalResolver | None,
    files_root: Path,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["process-stage-review"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {
        status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 422, 503)
    }

    @router.get("/process-stage-candidates", responses=errors)
    def list_candidates(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        state: Annotated[
            Literal["pending", "approved", "rejected"], Query()
        ] = "pending",
    ) -> ProcessStageCandidateReport:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            candidates = repository.for_specialist(offset, limit, state)
        except SQLAlchemyError:
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Очередь проверки временно недоступна."
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return ProcessStageCandidateReport(
            candidates=[_candidate_response(item) for item in candidates[:limit]],
            has_more=len(candidates) > limit,
        )

    @router.put("/process-stage-candidates/{candidate_id}/decision", responses=errors)
    def decide(
        candidate_id: UUID,
        request: ProcessStageReviewRequest,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> ProcessStageDecisionResponse:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            result = decide_process_stage_candidate(
                ProcessStageReview(
                    candidate_id=candidate_id,
                    decision=request.decision,
                    reviewer_id=principal.session_id,
                    reviewed_drafts=request.reviewed_drafts,
                    note=request.note,
                ),
                repository,
                files_root,
            )
        except StageCandidateNotFound:
            raise not_found() from None
        except StageCandidateStale:
            raise ApiError(
                409,
                "CANDIDATE_STALE",
                "Источник изменился или кандидат уже обработан.",
            ) from None
        except StageSourceUnavailable:
            raise ApiError(
                503,
                "SOURCE_PROCESSING_UNAVAILABLE",
                "Не удалось проверить оригинал документа.",
            ) from None
        except ValueError:
            raise ApiError(
                422,
                "INVALID_EVIDENCE",
                "Цитаты reviewed draft должны совпадать с указанными пунктами источника.",
            ) from None
        except SQLAlchemyError:
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Решение эксперта временно не сохранено.",
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return ProcessStageDecisionResponse(
            candidate_id=result.candidate_id,
            state=result.state,
            decided_at=result.decided_at,
            decided_by=result.decided_by,
            decision_note=result.decision_note,
            reviewed_drafts=result.reviewed_drafts,
        )

    @router.post(
        "/process-stage-candidates/{candidate_id}/publish",
        responses=errors,
    )
    def publish(
        candidate_id: UUID,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> ProcessGraphPublicationResponse:
        if principal.profile is not Profile.SPECIALIST:
            raise forbidden()
        try:
            result = graph_repository.publish_candidate(
                candidate_id, principal.session_id
            )
        except ValueError:
            raise ApiError(
                422,
                "PROCESS_EVIDENCE_INVALID",
                "Для публикации не удалось подтвердить локаторы этапов в источнике.",
            ) from None
        except SQLAlchemyError:
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Не удалось опубликовать граф процесса.",
            ) from None
        if result is None:
            raise ApiError(
                409,
                "PROCESS_NOT_PUBLISHABLE",
                "Нужны подтверждённый черновик, активная редакция, владелец источника и доступ специалиста.",
            )
        response.headers["Cache-Control"] = "no-store"
        return ProcessGraphPublicationResponse(
            graph_id=result.graph_id,
            version_id=result.version_id,
            stages=result.stages,
            published_at=result.published_at,
        )

    return router


def _candidate_response(
    item: ProcessStageCandidate,
) -> ProcessStageCandidateResponse:
    return ProcessStageCandidateResponse(
        candidate_id=item.id,
        version_id=item.version_id,
        document_id=item.document_id,
        document_title=item.document_title,
        source_sha256=item.source_sha256,
        prompt_version=item.prompt_version,
        schema_version=item.schema_version,
        model=item.model,
        drafts=item.drafts,
        reviewed_drafts=item.reviewed_drafts,
        parse_issues=[issue.__dict__ for issue in item.parse_issues],
        decision_note=item.decision_note,
        decided_at=item.decided_at,
        decided_by=item.decided_by,
        created_at=item.created_at,
        state=item.state,
        graph_published=item.graph_published,
    )
