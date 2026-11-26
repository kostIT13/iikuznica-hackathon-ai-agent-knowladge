from datetime import datetime
from typing import Protocol

from ai_kuznica.access.domain.models import (
    FederatedIdentity,
    Principal,
    Profile,
    SessionIdentity,
)


class PrincipalResolver(Protocol):
    def principal_for(self, token: str | None) -> Principal | None: ...


class SessionStore(Protocol):
    def create_session(
        self,
        token_hash: str,
        profile: Profile,
        expires_at: datetime,
        previous_token_hash: str | None,
        identity: FederatedIdentity,
    ) -> None: ...

    def sync_identity(self, identity: FederatedIdentity, profile: Profile) -> None: ...

    def active_identity(self, token_hash: str) -> SessionIdentity | None: ...

    def revoke_session(self, token_hash: str) -> None: ...

    def revoke_identity(self, issuer: str, subject: str) -> None: ...
