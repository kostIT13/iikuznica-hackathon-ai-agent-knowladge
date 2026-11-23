from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import Engine, select

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)


@dataclass(frozen=True)
class Citation:
    chunk_id: UUID
    document_id: str
    document_title: str
    document_number: str | None
    version_id: str
    effective_from: date
    effective_to: date | None
    section: str | None
    page: int | None
    excerpt: str


@dataclass(frozen=True)
class DocumentSource:
    path: str
    sha256: str | None


class DocumentRegistry:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_citation(self, chunk_id: UUID, profile: Profile) -> Citation | None:
        query = (
            self._authorized_versions(
                profile,
                chunks.c.id.label("chunk_id"),
                documents.c.id.label("document_id"),
                documents.c.title.label("document_title"),
                documents.c.number.label("document_number"),
                document_versions.c.id.label("version_id"),
                document_versions.c.effective_from,
                document_versions.c.effective_to,
                chunks.c.section,
                chunks.c.page,
                chunks.c.excerpt,
            )
            .join(chunks, chunks.c.version_id == document_versions.c.id)
            .where(chunks.c.id == chunk_id)
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).mappings().one_or_none()
        return Citation(**row) if row is not None else None

    def get_source(
        self, document_id: str, version_id: str, profile: Profile
    ) -> DocumentSource | None:
        query = self._authorized_versions(
            profile, document_versions.c.source_path, document_versions.c.source_sha256
        ).where(
            document_versions.c.document_id == document_id,
            document_versions.c.id == version_id,
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        return DocumentSource(row.source_path, row.source_sha256) if row else None

    def _authorized_versions(self, profile: Profile, *columns):
        visible = document_versions.join(documents).join(
            document_acl, document_acl.c.document_id == documents.c.id
        )
        return (
            select(*columns)
            .select_from(visible)
            .where(
                document_versions.c.published.is_(True),
                document_acl.c.profile == profile.value,
            )
        )
