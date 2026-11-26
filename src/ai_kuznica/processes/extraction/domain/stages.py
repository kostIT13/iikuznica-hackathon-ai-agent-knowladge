"""Numbered process paragraphs with immutable source provenance."""

from dataclasses import dataclass

from ai_kuznica.ingestion.normalization.numbered_sections import (
    extract_numbered_sections,
)
from ai_kuznica.ingestion.parsers.docling import ParsedPage


@dataclass(frozen=True)
class ProcessStageParagraph:
    version_id: str
    section: str
    part: int
    page: int | None
    title: str
    text: str


@dataclass(frozen=True)
class ProcessParagraphIssue:
    page: int | None
    code: str
    detail: str


@dataclass(frozen=True)
class ParsedProcessParagraphs:
    paragraphs: tuple[ProcessStageParagraph, ...]
    issues: tuple[ProcessParagraphIssue, ...]


def parse_process_paragraphs(
    version_id: str, pages: tuple[ParsedPage, ...], *, has_page_numbers: bool
) -> ParsedProcessParagraphs:
    if not version_id.strip() or not pages:
        raise ValueError("version ID and source pages are required")
    paragraphs = []
    issues = []
    for page in pages:
        extracted = extract_numbered_sections(page.text)
        for section in extracted:
            if len(section.text) > 6000:
                issues.append(
                    ProcessParagraphIssue(
                        page.number if has_page_numbers else None,
                        "paragraph_exceeds_limit",
                        f"Section {section.number} is longer than 6000 characters",
                    )
                )
                continue
            paragraphs.append(
                ProcessStageParagraph(
                    version_id,
                    section.number,
                    section.part,
                    page.number if has_page_numbers else None,
                    section.title,
                    section.text,
                )
            )
    if not paragraphs:
        issues.append(
            ProcessParagraphIssue(
                None, "no_numbered_paragraphs", "No numbered process paragraphs found"
            )
        )
    return ParsedProcessParagraphs(tuple(paragraphs), tuple(issues))
