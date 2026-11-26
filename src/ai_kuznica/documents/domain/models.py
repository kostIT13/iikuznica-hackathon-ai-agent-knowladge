from dataclasses import dataclass
from datetime import date
from uuid import UUID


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
    subsection: str | None = None
    table_rows: str | None = None
    parent_excerpt: str | None = None
    part: int | None = None


@dataclass(frozen=True)
class DocumentSource:
    path: str
    sha256: str | None


@dataclass(frozen=True)
class DocumentVersion:
    version_id: str
    effective_from: date
    effective_to: date | None
    document_type: str | None
    document_number: str | None
    document_status: str | None
    source_path: str
    preview_chunk_id: UUID | None


@dataclass(frozen=True)
class EditionExcerpt:
    section: str | None
    page: int | None
    excerpt: str


@dataclass(frozen=True)
class ConflictingEdition:
    version_id: str
    effective_from: date
    effective_to: date | None
    preview: EditionExcerpt | None


@dataclass(frozen=True)
class EditionConflict:
    document_id: str
    title: str
    number: str | None
    overlap_from: date
    overlap_to: date | None
    versions: tuple[ConflictingEdition, ConflictingEdition]
