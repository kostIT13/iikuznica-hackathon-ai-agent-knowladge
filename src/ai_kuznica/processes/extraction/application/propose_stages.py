"""Create a source-verified, unapproved process-stage draft batch."""

from pathlib import Path

import httpx

from ai_kuznica.metadata.application.sources import load_verified_pages
from ai_kuznica.processes.extraction.application.extract_stages import (
    extract_process_stages,
)
from ai_kuznica.processes.extraction.domain.stage_candidates import (
    ProcessStageCandidate,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import ProcessStageDrafts
from ai_kuznica.processes.extraction.domain.stages import parse_process_paragraphs
from ai_kuznica.processes.extraction.ports.stage_candidates import (
    ProcessStageCandidateStore,
)
from ai_kuznica.providers.llm.settings import LlmSettings


async def propose_process_stages(
    version_id: str,
    candidate_store: ProcessStageCandidateStore,
    files_root: Path,
    llm_settings: LlmSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ProcessStageCandidate:
    source = candidate_store.source_for_extraction(version_id)
    if source is None:
        raise ValueError("Published specialist-accessible version was not found")
    pages = load_verified_pages(source.source_path, source.source_sha256, files_root)
    parsed = parse_process_paragraphs(
        version_id,
        pages,
        has_page_numbers=Path(source.source_path).suffix.lower() == ".pdf",
    )
    if not parsed.paragraphs:
        return candidate_store.create_pending(
            version_id,
            source.source_sha256,
            "parser/no-numbered-sections",
            ProcessStageDrafts(stages=[], unmapped_paragraphs=[]),
            parsed.issues,
        )
    extraction = await extract_process_stages(
        parsed.paragraphs, llm_settings, transport=transport
    )
    return candidate_store.create_pending(
        version_id,
        source.source_sha256,
        extraction.model,
        extraction.drafts,
        parsed.issues,
    )
