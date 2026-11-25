from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.filesystem.sources import (
    MAX_SOURCE_BYTES,
    read_source,
    source_fingerprint,
)
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.domain.models import (
    Citation,
    DocumentSource,
    DocumentVersion,
    EditionConflict,
)

SOURCE_TYPES = {
    ".md": "text/plain",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@dataclass(frozen=True)
class VerifiedSourceFile:
    path: Path
    media_type: str
    inline_content: bytes | None = None


class DocumentCatalog:
    def __init__(self, registry: DocumentRegistry, source_root: Path) -> None:
        self._registry = registry
        self._source_root = source_root.resolve()

    def edition_conflicts(
        self, profile: Profile, offset: int, limit: int
    ) -> list[EditionConflict]:
        return self._registry.list_edition_conflicts(profile, offset, limit)

    def citation(self, chunk_id: UUID, profile: Profile) -> Citation | None:
        return self._registry.get_citation(chunk_id, profile)

    def versions(
        self, document_id: str, profile: Profile, section: str | None
    ) -> list[DocumentVersion]:
        return self._registry.list_versions(document_id, profile, section)

    def source_file(
        self, document_id: str, version_id: str, profile: Profile
    ) -> VerifiedSourceFile | None:
        source: DocumentSource | None = self._registry.get_source(
            document_id, version_id, profile
        )
        if source is None or Path(source.path).anchor:
            return None
        try:
            path = (self._source_root / source.path).resolve()
        except (OSError, RuntimeError, ValueError):
            return None
        media_type = SOURCE_TYPES.get(path.suffix.lower())
        if (
            not path.is_relative_to(self._source_root)
            or media_type is None
            or not path.is_file()
        ):
            return None
        try:
            if path.stat().st_size > MAX_SOURCE_BYTES:
                return None
        except OSError:
            return None

        content = None
        if source.sha256 is not None:
            try:
                content = read_source(path)
            except (OSError, ValueError):
                return None
            if source_fingerprint(content, path) != source.sha256:
                return None
        inline_content = content if path.suffix.lower() == ".md" else None
        return VerifiedSourceFile(path, media_type, inline_content)
