from datetime import datetime

from sqlalchemy import Engine, delete, func, select

from ai_kuznica.access.adapters.postgres.schema import sessions
from ai_kuznica.access.domain.models import Profile


class PostgresSessionStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create_session(
        self,
        token_hash: str,
        profile: Profile,
        expires_at: datetime,
        previous_token_hash: str | None,
    ) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(sessions).where(sessions.c.expires_at <= func.now())
            )
            if previous_token_hash:
                connection.execute(
                    delete(sessions).where(sessions.c.token_hash == previous_token_hash)
                )
            connection.execute(
                sessions.insert().values(
                    token_hash=token_hash,
                    profile=profile.value,
                    expires_at=expires_at,
                )
            )

    def active_profile(self, token_hash: str) -> Profile | None:
        with self._engine.connect() as connection:
            profile = connection.scalar(
                select(sessions.c.profile).where(
                    sessions.c.token_hash == token_hash,
                    sessions.c.expires_at > func.now(),
                )
            )
        return Profile(profile) if profile is not None else None

    def revoke_session(self, token_hash: str) -> None:
        with self._engine.begin() as connection:
            connection.execute(
                delete(sessions).where(sessions.c.token_hash == token_hash)
            )
