from pathlib import Path

from ai_kuznica.documents.adapters.filesystem.sources import (
    read_markdown,
    read_source,
    source_fingerprint,
)
from ai_kuznica.ingestion.parsers.docling import ParsedPage, parse_docling
from ai_kuznica.metadata.adapters.postgres.repository import (
    MetadataCandidate,
    MetadataCandidateRepository,
)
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
    root = files_root.resolve()
    path = (root / source.source_path).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Published source path is outside the document root")

    raw = read_markdown(path) if path.suffix.lower() == ".md" else read_source(path)
    if source_fingerprint(raw, path) != source.source_sha256:
        raise ValueError("Published source fingerprint no longer matches the file")
    if path.suffix.lower() == ".md":
        try:
            text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            raise ValueError("Published Markdown source is not valid UTF-8") from None
        pages = (ParsedPage(1, text),)
    else:
        pages = parse_docling(path)
    if source_fingerprint(read_source(path), path) != source.source_sha256:
        raise ValueError("Published source changed while it was being parsed")

    extraction = await extract_metadata(pages, llm_settings)
    return repository.create_pending(version_id, source.source_sha256, extraction)
