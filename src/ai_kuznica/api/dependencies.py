from collections.abc import Callable
from typing import Annotated

from fastapi import Cookie

from ai_kuznica.access.application.sessions import DemoSessions
from ai_kuznica.access.domain.models import Principal
from ai_kuznica.api.errors import auth_required

COOKIE_NAME = "kuznica_session"


def require_principal(sessions: DemoSessions | None) -> Callable[..., Principal]:
    def dependency(
        token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
    ) -> Principal:
        principal = sessions.principal_for(token) if sessions else None
        if principal is None:
            raise auth_required()
        return principal

    return dependency
