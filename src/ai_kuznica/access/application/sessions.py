from ai_kuznica.access.application.identity import IdentityAccess
from ai_kuznica.access.domain.models import (
    DemoCodes,
    FederatedIdentity,
    GroupRoleMapping,
    Principal,
    Profile,
)
from ai_kuznica.access.ports.sessions import SessionStore


class DemoSessions:
    def __init__(self, codes: DemoCodes, store: SessionStore) -> None:
        self._codes = codes
        self._store = store
        self._identity_access = IdentityAccess(store)

    def start(
        self, code: str, previous_token: str | None
    ) -> tuple[str, Profile] | None:
        profile = self._codes.identify(code)
        if profile is None:
            return None
        identity = FederatedIdentity(
            issuer="demo",
            subject=profile.value,
            email=None,
            display_name=None,
            groups=frozenset({f"demo:{profile.value}"}),
        )
        return self._identity_access.start(identity, profile, previous_token)

    def start_federated(
        self,
        identity: FederatedIdentity,
        role_mapping: GroupRoleMapping,
        previous_token: str | None = None,
    ) -> tuple[str, Profile] | None:
        return self._identity_access.start_from_groups(
            identity, role_mapping, previous_token
        )

    def start_identity(
        self,
        identity: FederatedIdentity,
        profile: Profile,
        previous_token: str | None = None,
    ) -> tuple[str, Profile]:
        return self._identity_access.start(identity, profile, previous_token)

    def principal_for(self, token: str | None) -> Principal | None:
        return self._identity_access.principal_for(token)

    def revoke(self, session_id: str) -> None:
        self._identity_access.revoke_session(session_id)

    def sync_identity(
        self, identity: FederatedIdentity, role_mapping: GroupRoleMapping
    ) -> Profile | None:
        return self._identity_access.sync_groups(identity, role_mapping)

    def revoke_identity(self, issuer: str, subject: str) -> None:
        self._identity_access.revoke_identity(issuer, subject)
