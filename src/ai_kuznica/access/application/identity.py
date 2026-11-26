"""Provider-neutral identity to session lifecycle and group policy."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from ai_kuznica.access.domain.models import (
    FederatedIdentity,
    GroupRoleMapping,
    Principal,
    Profile,
)
from ai_kuznica.access.ports.sessions import SessionStore

SESSION_LIFETIME = timedelta(hours=8)


class IdentityAccess:
    def __init__(self, store: SessionStore) -> None:
        self._store = store

    def start(
        self,
        identity: FederatedIdentity,
        profile: Profile,
        previous_token: str | None = None,
    ) -> tuple[str, Profile]:
        token = token_urlsafe(32)
        self._store.create_session(
            _digest(token),
            profile,
            datetime.now(UTC) + SESSION_LIFETIME,
            _digest(previous_token) if previous_token else None,
            identity,
        )
        return token, profile

    def start_from_groups(
        self,
        identity: FederatedIdentity,
        role_mapping: GroupRoleMapping,
        previous_token: str | None = None,
    ) -> tuple[str, Profile] | None:
        profile = role_mapping.profile_for(identity.groups)
        if profile is None:
            self._store.revoke_identity(identity.issuer, identity.subject)
            return None
        return self.start(identity, profile, previous_token)

    def sync_groups(
        self, identity: FederatedIdentity, role_mapping: GroupRoleMapping
    ) -> Profile | None:
        profile = role_mapping.profile_for(identity.groups)
        if profile is None:
            self._store.revoke_identity(identity.issuer, identity.subject)
        else:
            self._store.sync_identity(identity, profile)
        return profile

    def principal_for(self, token: str | None) -> Principal | None:
        if not token or len(token) != 43:
            return None
        session_id = _digest(token)
        identity = self._store.active_identity(session_id)
        if identity is None:
            return None
        return Principal(
            session_id=session_id,
            profile=identity.profile,
            subject_id=identity.subject,
            issuer=identity.issuer,
            groups=identity.groups,
        )

    def revoke_session(self, session_id: str) -> None:
        self._store.revoke_session(session_id)

    def revoke_identity(self, issuer: str, subject: str) -> None:
        self._store.revoke_identity(issuer, subject)


def _digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()
