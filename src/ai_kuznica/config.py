import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql+psycopg://kuznica:kuznica@127.0.0.1:5432/kuznica"
    qdrant_url: str = "http://127.0.0.1:6333"
    embedding_model: str | None = None
    document_files_root: Path = Path("fixtures/demo")
    organization_timezone: str = "Asia/Novosibirsk"
    demo_employee_code: str = field(default="", repr=False)
    demo_specialist_code: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            qdrant_url=os.getenv("QDRANT_URL", cls.qdrant_url),
            embedding_model=os.getenv("BGE_M3_MODEL") or None,
            document_files_root=Path(
                os.getenv("DOCUMENT_FILES_ROOT", str(cls.document_files_root))
            ),
            organization_timezone=os.getenv(
                "ORGANIZATION_TIMEZONE", cls.organization_timezone
            ),
            demo_employee_code=os.getenv("DEMO_EMPLOYEE_CODE", ""),
            demo_specialist_code=os.getenv("DEMO_SPECIALIST_CODE", ""),
        )
