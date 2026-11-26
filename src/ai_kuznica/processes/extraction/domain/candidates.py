"""Persistable, immutable signing-matrix candidate batch."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ai_kuznica.processes.extraction.domain.drafts import SigningMatrixDrafts
from ai_kuznica.processes.extraction.domain.tables import TableParseIssue


@dataclass(frozen=True)
class SigningMatrixCandidate:
    id: UUID
    version_id: str
    source_sha256: str
    prompt_version: str
    schema_version: int
    model: str
    draft: SigningMatrixDrafts
    parse_issues: tuple[TableParseIssue, ...]
    created_at: datetime
