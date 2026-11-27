from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastmcp import Context

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver


def principal_for_context(ctx: Context, sessions: PrincipalResolver) -> Principal:
    request_context = ctx.request_context
    request = request_context.request if request_context is not None else None
    authenticated_user = request.user if request is not None else None
    access_token = getattr(authenticated_user, "access_token", None)
    token = access_token.token if access_token is not None else None
    principal = sessions.principal_for(token)
    if principal is None:
        raise PermissionError("A valid demo bearer session is required.")
    return principal


def local_today(timezone: ZoneInfo) -> date:
    return datetime.now(timezone).date()
