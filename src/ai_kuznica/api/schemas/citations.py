from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from ai_kuznica.documents.domain.models import Citation

VersionStatus = Literal["current", "archived", "future"]


class SectionLocator(BaseModel):
    kind: Literal["section"] = "section"
    section: str = Field(min_length=1, max_length=200)
    part: int | None = Field(default=None, ge=1)
    subsection: str | None = Field(default=None, max_length=500)
    table_rows: str | None = Field(default=None, max_length=100)


class PageLocator(BaseModel):
    kind: Literal["page"] = "page"
    page: int
    section: str | None = Field(default=None, max_length=200)
    part: int | None = Field(default=None, ge=1)


class CitationResponse(BaseModel):
    chunk_id: UUID
    version_id: str
    document_title: str
    document_number: str | None = None
    version_status: VersionStatus
    effective_from: date
    effective_to: date | None
    locator: SectionLocator | PageLocator
    excerpt: str
    parent_excerpt: str | None = Field(default=None, min_length=1, max_length=6000)
    source_url: str


def version_status(start: date, end: date | None, today: date) -> VersionStatus:
    if today < start:
        return "future"
    if end is not None and today >= end:
        return "archived"
    return "current"


def locator(
    section: str | None,
    page: int | None,
    subsection: str | None = None,
    table_rows: str | None = None,
    part: int | None = None,
) -> SectionLocator | PageLocator:
    if page is not None:
        return PageLocator(kind="page", page=page, section=section, part=part)
    assert section is not None  # Enforced by the registry schema.
    child_locator = {}
    if subsection is not None:
        child_locator["subsection"] = subsection
    if part is not None:
        child_locator["part"] = part
    if table_rows is not None:
        child_locator["table_rows"] = table_rows
    return SectionLocator(kind="section", section=section, **child_locator)


def render_citation(citation: Citation, today: date) -> CitationResponse:
    number = (
        {"document_number": citation.document_number}
        if citation.document_number
        else {}
    )
    parent = (
        {"parent_excerpt": citation.parent_excerpt}
        if citation.parent_excerpt is not None
        else {}
    )
    return CitationResponse(
        chunk_id=citation.chunk_id,
        version_id=citation.version_id,
        document_title=citation.document_title,
        version_status=version_status(
            citation.effective_from, citation.effective_to, today
        ),
        effective_from=citation.effective_from,
        effective_to=citation.effective_to,
        locator=locator(
            citation.section,
            citation.page,
            citation.subsection,
            citation.table_rows,
            citation.part,
        ),
        excerpt=citation.excerpt,
        source_url=f"/api/v1/documents/{citation.document_id}/versions/{citation.version_id}/file",
        **number,
        **parent,
    )
