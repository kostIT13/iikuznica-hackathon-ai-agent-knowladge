from collections.abc import Callable
from typing import Annotated

from fastapi import Cookie, Header

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.errors import auth_required

COOKIE_NAME = "kuznica_session"


def require_principal(
    sessions: PrincipalResolver | None,
) -> Callable[..., Principal]:
    def dependency(
        token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
        authorization: Annotated[str | None, Header()] = None,
    ) -> Principal:
        if authorization is not None:
            scheme, separator, bearer_token = authorization.partition(" ")
            if (
                scheme.casefold() != "bearer"
                or not separator
                or not bearer_token.strip()
            ):
                raise auth_required()
            token = bearer_token.strip()
        principal = sessions.principal_for(token) if sessions else None
        if principal is None:
            raise auth_required()
        return principal

    return dependency
