from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe

from ai_kuznica.access.domain.models import DemoCodes, Principal, Profile
from ai_kuznica.access.ports.sessions import SessionStore

SESSION_LIFETIME = timedelta(hours=8)


class DemoSessions:
    def __init__(self, codes: DemoCodes, store: SessionStore) -> None:
        self._codes = codes
        self._store = store

    def start(
        self, code: str, previous_token: str | None
    ) -> tuple[str, Profile] | None:
        profile = self._codes.identify(code)
        if profile is None:
            return None
        token = token_urlsafe(32)
        self._store.create_session(
            _digest(token),
            profile,
            datetime.now(UTC) + SESSION_LIFETIME,
            _digest(previous_token) if previous_token else None,
        )
        return token, profile

    def principal_for(self, token: str | None) -> Principal | None:
        if not token or len(token) != 43:
            return None
        session_id = _digest(token)
        profile = self._store.active_profile(session_id)
        if profile is None:
            return None
        return Principal(
            session_id=session_id,
            profile=profile,
            subject_id=f"demo:{profile.value}",
            groups=frozenset({f"demo:{profile.value}"}),
        )

    def revoke(self, session_id: str) -> None:
        self._store.revoke_session(session_id)


def _digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()
