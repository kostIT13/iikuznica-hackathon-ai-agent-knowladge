import asyncio

from fastmcp.server.auth import AccessToken, TokenVerifier

from ai_kuznica.access.ports.sessions import PrincipalResolver


class DemoSessionTokenVerifier(TokenVerifier):
    """Verify MCP bearer tokens against the same revocable demo sessions as HTTP."""

    def __init__(self, sessions: PrincipalResolver) -> None:
        super().__init__(required_scopes=[])
        self._sessions = sessions

    async def verify_token(self, token: str) -> AccessToken | None:
        principal = await asyncio.to_thread(self._sessions.principal_for, token)
        if principal is None:
            return None
        return AccessToken(
            token=token,
            client_id=principal.session_id,
            subject=principal.profile.value,
            scopes=[principal.profile.value],
        )
