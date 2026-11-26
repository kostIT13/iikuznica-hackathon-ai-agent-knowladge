from dataclasses import dataclass
from datetime import date, datetime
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
class DuplicateCandidate:
    id: UUID
    source_sha256: str
    detected_at: datetime
    state: str
    left_version_id: str
    left_document_id: str
    left_title: str
    left_effective_from: date
    left_effective_to: date | None
    left_owner_id: str | None
    left_source_system: str | None
    left_external_id: str | None
    left_profiles: tuple[str, ...]
    right_version_id: str
    right_document_id: str
    right_title: str
    right_effective_from: date
    right_effective_to: date | None
    right_owner_id: str | None
    right_source_system: str | None
    right_external_id: str | None
    right_profiles: tuple[str, ...]
    decided_at: datetime | None = None
    decided_by: str | None = None
    decision_note: str | None = None


@dataclass(frozen=True)
class DuplicateReviewDecision:
    candidate_id: UUID
    state: str
    decided_at: datetime
    decided_by: str
    decision_note: str | None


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
