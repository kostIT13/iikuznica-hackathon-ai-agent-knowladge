"""Candidate persistence contract."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from ai_kuznica.processes.extraction.domain.candidates import SigningMatrixCandidate
from ai_kuznica.processes.extraction.domain.drafts import SigningMatrixDrafts
from ai_kuznica.processes.extraction.domain.tables import TableParseIssue


@dataclass(frozen=True)
class SigningMatrixSource:
    version_id: str
    source_path: str
    source_sha256: str


class SigningMatrixCandidateStore(Protocol):
    def source_for_extraction(self, version_id: str) -> SigningMatrixSource | None: ...

    def create_pending(
        self,
        version_id: str,
        source_sha256: str,
        model: str,
        drafts: SigningMatrixDrafts,
        parse_issues: tuple[TableParseIssue, ...],
    ) -> SigningMatrixCandidate: ...

    def get_for_specialist(
        self, candidate_id: UUID
    ) -> SigningMatrixCandidate | None: ...
