from datetime import datetime
from uuid import uuid4

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.adapters.postgres.schema import identities, sessions
from ai_kuznica.access.domain.models import (
    FederatedIdentity,
    Profile,
    SessionIdentity,
)


class PostgresSessionStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create_session(
        self,
        token_hash: str,
        profile: Profile,
        expires_at: datetime,
        previous_token_hash: str | None,
        identity: FederatedIdentity,
    ) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(sessions).where(sessions.c.expires_at <= func.now())
            )
            if previous_token_hash:
                connection.execute(
                    delete(sessions).where(sessions.c.token_hash == previous_token_hash)
                )
            identity_id = _upsert_identity(connection, identity, profile)
            connection.execute(
                sessions.insert().values(
                    token_hash=token_hash,
                    profile=profile.value,
                    expires_at=expires_at,
                    identity_id=identity_id,
                )
            )

    def sync_identity(self, identity: FederatedIdentity, profile: Profile) -> None:
        with self._engine.begin() as connection:
            _upsert_identity(connection, identity, profile)

    def active_identity(self, token_hash: str) -> SessionIdentity | None:
        query = (
            select(
                sessions.c.profile.label("session_profile"),
                sessions.c.identity_id,
                identities.c.issuer,
                identities.c.subject,
                identities.c.profile.label("identity_profile"),
                identities.c.groups,
                identities.c.active,
            )
            .select_from(
                sessions.outerjoin(
                    identities, sessions.c.identity_id == identities.c.id
                )
            )
            .where(
                sessions.c.token_hash == token_hash,
                sessions.c.expires_at > func.now(),
            )
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        if row is None or (row.identity_id is not None and not row.active):
            return None
        if row.identity_id is None:
            profile = Profile(row.session_profile)
            return SessionIdentity(
                issuer="demo",
                subject=profile.value,
                profile=profile,
                groups=frozenset({f"demo:{profile.value}"}),
            )
        return SessionIdentity(
            issuer=row.issuer,
            subject=row.subject,
            profile=Profile(row.identity_profile),
            groups=frozenset(row.groups),
        )

    def revoke_session(self, token_hash: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(sessions).where(sessions.c.token_hash == token_hash)
            )

    def revoke_identity(self, issuer: str, subject: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                update(identities)
                .where(
                    identities.c.issuer == issuer,
                    identities.c.subject == subject,
                )
                .values(active=False)
            )


def _upsert_identity(connection, identity: FederatedIdentity, profile: Profile):
    statement = insert(identities).values(
        id=uuid4(),
        issuer=identity.issuer,
        subject=identity.subject,
        groups=sorted(identity.groups),
        profile=profile.value,
        active=True,
        last_authenticated_at=func.clock_timestamp(),
    )
    statement = statement.on_conflict_do_update(
        index_elements=[identities.c.issuer, identities.c.subject],
        set_={
            "groups": statement.excluded.groups,
            "profile": statement.excluded.profile,
            "active": True,
            "last_authenticated_at": func.clock_timestamp(),
        },
    ).returning(identities.c.id)
    return connection.scalar(statement)
