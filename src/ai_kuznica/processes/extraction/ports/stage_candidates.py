"""Persistence contract for unapproved process-stage drafts."""

from dataclasses import dataclass
from typing import Protocol

from ai_kuznica.processes.extraction.domain.stage_candidates import (
    ProcessStageCandidate,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import ProcessStageDrafts
from ai_kuznica.processes.extraction.domain.stages import ProcessParagraphIssue


@dataclass(frozen=True)
class ProcessStageSource:
    version_id: str
    source_path: str
    source_sha256: str


class ProcessStageCandidateStore(Protocol):
    def source_for_extraction(self, version_id: str) -> ProcessStageSource | None: ...

    def create_pending(
        self,
        version_id: str,
        source_sha256: str,
        model: str,
        drafts: ProcessStageDrafts,
        parse_issues: tuple[ProcessParagraphIssue, ...],
    ) -> ProcessStageCandidate: ...
