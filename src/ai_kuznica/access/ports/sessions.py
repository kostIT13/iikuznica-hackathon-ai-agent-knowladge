from datetime import datetime
from typing import Protocol

from ai_kuznica.access.domain.models import Principal, Profile


class PrincipalResolver(Protocol):
    def principal_for(self, token: str | None) -> Principal | None: ...


class SessionStore(Protocol):
    def create_session(
        self,
        token_hash: str,
        profile: Profile,
        expires_at: datetime,
        previous_token_hash: str | None,
    ) -> None: ...

    def active_profile(self, token_hash: str) -> Profile | None: ...

    def revoke_session(self, token_hash: str) -> None: ...
