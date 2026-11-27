from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.status import HTTP_204_NO_CONTENT

from ai_kuznica.access.application.sessions import SESSION_LIFETIME, DemoSessions
from ai_kuznica.access.domain.models import Profile
from ai_kuznica.api.dependencies import COOKIE_NAME
from ai_kuznica.api.errors import ErrorResponse, auth_required


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=250)


class SessionResponse(BaseModel):
    profile: Profile


class McpSessionResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int = int(SESSION_LIFETIME.total_seconds())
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

    @router.post("/mcp-session", response_model=McpSessionResponse)
    def create_mcp_session(
        body: SessionRequest, response: Response
    ) -> McpSessionResponse:
        session = sessions.start(body.code, None)
        if session is None:
            raise auth_required()
        token, profile = session
        response.headers["Cache-Control"] = "no-store"
        return McpSessionResponse(access_token=token, profile=profile)

    @router.post("/logout", status_code=HTTP_204_NO_CONTENT)
    def sign_out(request: Request, response: Response) -> Response:
        token = request.cookies.get(COOKIE_NAME)
        authorization = request.headers.get("authorization")
        if authorization is not None:
            scheme, separator, bearer_token = authorization.partition(" ")
            token = (
                bearer_token.strip()
                if scheme.casefold() == "bearer" and separator
                else None
            )
        session = sessions.principal_for(token)
        if session is not None:
            sessions.revoke(session.session_id)
        response.delete_cookie(
            COOKIE_NAME, path="/api/v1", httponly=True, samesite="strict"
        )
        response.headers["Cache-Control"] = "no-store"
        response.status_code = HTTP_204_NO_CONTENT
        return response

    return router
