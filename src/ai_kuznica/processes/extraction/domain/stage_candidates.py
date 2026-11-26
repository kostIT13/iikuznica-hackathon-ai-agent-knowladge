"""Persistable, unapproved process-stage extraction candidate."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ai_kuznica.processes.extraction.domain.stage_drafts import ProcessStageDrafts
from ai_kuznica.processes.extraction.domain.stages import ProcessParagraphIssue


@dataclass(frozen=True)
class ProcessStageCandidate:
    id: UUID
    version_id: str
    source_sha256: str
    prompt_version: str
    schema_version: int
    model: str
    drafts: ProcessStageDrafts
    parse_issues: tuple[ProcessParagraphIssue, ...]
    created_at: datetime
