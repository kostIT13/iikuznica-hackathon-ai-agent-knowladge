from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Engine,
    MetaData,
    String,
    Table,
    delete,
    func,
    select,
)

metadata = MetaData()
sessions = Table(
    "demo_sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("profile", String(16), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "profile IN ('employee', 'specialist')", name="ck_demo_sessions_profile"
    ),
)
SESSION_LIFETIME = timedelta(hours=8)


class Profile(StrEnum):
    EMPLOYEE = "employee"
    SPECIALIST = "specialist"


@dataclass(frozen=True)
class Principal:
    session_id: str
    profile: Profile


@dataclass(frozen=True)
class DemoCodes:
    employee: str = field(repr=False)
    specialist: str = field(repr=False)

    def __post_init__(self) -> None:
        if not self.employee or not self.specialist or self.employee == self.specialist:
            raise ValueError("Configure two distinct, nonempty demo access codes")

    def identify(self, code: str) -> Profile | None:
        candidate = code.encode()
        if compare_digest(candidate, self.employee.encode()):
            return Profile.EMPLOYEE
        if compare_digest(candidate, self.specialist.encode()):
            return Profile.SPECIALIST
        return None


class DemoSessions:
    def __init__(self, engine: Engine, codes: DemoCodes) -> None:
        self._engine = engine
        self._codes = codes

    def start(
        self, code: str, previous_token: str | None
    ) -> tuple[str, Profile] | None:
        profile = self._codes.identify(code)
        if profile is None:
            return None

        token = token_urlsafe(32)
        with self._engine.begin() as connection:
            connection.execute(
                delete(sessions).where(sessions.c.expires_at <= func.now())
            )
            if previous_token:
                connection.execute(
                    delete(sessions).where(
                        sessions.c.token_hash == _digest(previous_token)
                    )
                )
            connection.execute(
                sessions.insert().values(
                    token_hash=_digest(token),
                    profile=profile.value,
                    expires_at=datetime.now(UTC) + SESSION_LIFETIME,
                )
            )
        return token, profile

    def principal_for(self, token: str | None) -> Principal | None:
        if not token or len(token) != 43:
            return None
        session_id = _digest(token)
        with self._engine.connect() as connection:
            profile = connection.scalar(
                select(sessions.c.profile).where(
                    sessions.c.token_hash == session_id,
                    sessions.c.expires_at > func.now(),
                )
            )
        return Principal(session_id, Profile(profile)) if profile is not None else None


def _digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()
