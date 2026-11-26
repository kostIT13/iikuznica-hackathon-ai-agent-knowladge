"""Published, source-linked process stage records."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True)
class ProcessStageRecord:
    id: UUID
    graph_id: UUID
    document_id: str
    document_title: str
    version_id: str
    effective_from: date
    effective_to: date | None
    section: str
    part: int
    page: int | None
    stage_name: str
    process_scope: str | None
    facts: dict
    evidence_chunk_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class StageResolution:
    status: str
    summary: str | None = None
    citations: tuple[UUID, ...] = ()
    clarification_question: str | None = None
    suggested_values: tuple[str, ...] = ()
