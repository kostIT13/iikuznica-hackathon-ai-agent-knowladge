"""Source-bound proposal use case; proposals never publish active rules."""

from pathlib import Path

import httpx

from ai_kuznica.metadata.application.sources import load_verified_pages
from ai_kuznica.processes.extraction.adapters.markdown.tables import (
    parse_markdown_tables,
)
from ai_kuznica.processes.extraction.application.extract import (
    extract_signing_matrix,
)
from ai_kuznica.processes.extraction.domain.candidates import SigningMatrixCandidate
from ai_kuznica.processes.extraction.ports.candidates import (
    SigningMatrixCandidateStore,
)
from ai_kuznica.providers.llm.settings import LlmSettings


async def propose_signatory_matrix(
    version_id: str,
    candidate_store: SigningMatrixCandidateStore,
    files_root: Path,
    llm_settings: LlmSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SigningMatrixCandidate:
    source = candidate_store.source_for_extraction(version_id)
    if source is None:
        raise ValueError("Published specialist-accessible version was not found")
    pages = load_verified_pages(source.source_path, source.source_sha256, files_root)
    table_page = parse_markdown_tables(version_id, pages)
    if not table_page.rows:
        issue_summary = "; ".join(issue.code for issue in table_page.issues)
        detail = f"; parse issues: {issue_summary}" if issue_summary else ""
        raise ValueError(f"No valid Markdown table rows found in source{detail}")
    extraction = await extract_signing_matrix(
        table_page.rows, llm_settings, transport=transport
    )
    return candidate_store.create_pending(
        version_id,
        source.source_sha256,
        extraction.model,
        extraction.drafts,
        table_page.issues,
    )
