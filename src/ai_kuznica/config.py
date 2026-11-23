import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql+psycopg://kuznica:kuznica@127.0.0.1:5432/kuznica"
    qdrant_url: str = "http://127.0.0.1:6333"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            qdrant_url=os.getenv("QDRANT_URL", cls.qdrant_url),
        )
