from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ai_kuznica.access.application.sessions import SESSION_LIFETIME, DemoSessions
from ai_kuznica.access.domain.models import Profile
from ai_kuznica.api.dependencies import COOKIE_NAME
from ai_kuznica.api.errors import ErrorResponse, auth_required


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=250)


class SessionResponse(BaseModel):
    profile: Profile


def create_demo_router(sessions: DemoSessions) -> APIRouter:
    router = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @router.post("/session", responses={401: {"model": ErrorResponse}})
    def sign_in(
        body: SessionRequest, request: Request, response: Response
    ) -> SessionResponse:
        session = sessions.start(body.code, request.cookies.get(COOKIE_NAME))
        if session is None:
            raise auth_required()

        token, profile = session
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=int(SESSION_LIFETIME.total_seconds()),
            path="/api/v1",
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="strict",
        )
        return SessionResponse(profile=profile)

    return router
