from pathlib import Path

from ai_kuznica.metadata.adapters.postgres.repository import (
    MetadataCandidate,
    MetadataCandidateRepository,
)
from ai_kuznica.metadata.application.sources import load_verified_pages
from ai_kuznica.metadata.extraction.service import extract_metadata
from ai_kuznica.providers.llm.settings import LlmSettings


async def propose_metadata(
    version_id: str,
    repository: MetadataCandidateRepository,
    files_root: Path,
    llm_settings: LlmSettings,
) -> MetadataCandidate:
    source = repository.source_for_extraction(version_id)
    if source is None:
        raise ValueError("Published version or original fingerprint not found")
    pages = load_verified_pages(source.source_path, source.source_sha256, files_root)
    extraction = await extract_metadata(pages, llm_settings)
    return repository.create_pending(version_id, source.source_sha256, extraction)
