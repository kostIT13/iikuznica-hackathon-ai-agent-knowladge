from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.agent.application.chat import Chat
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ErrorResponse
from ai_kuznica.feedback.application.journal import FeedbackJournal
from ai_kuznica.feedback.contracts import FeedbackReport, Vote


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vote: Vote


def create_feedback_router(
    chat: Chat, journal: FeedbackJournal, sessions: PrincipalResolver | None
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["feedback"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {status: {"model": ErrorResponse} for status in (401, 404, 422, 503)}

    @router.put("/runs/{run_id}/feedback", responses=errors)
    def rate(
        run_id: UUID,
        rating: Rating,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> Rating:
        chat.rate(principal, run_id, rating.vote)
        response.headers["Cache-Control"] = "no-store"
        return rating

    @router.get("/feedback/report", responses=errors)
    def report(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> FeedbackReport:
        response.headers["Cache-Control"] = "no-store"
        return journal.report(principal, offset, limit)

    return router
