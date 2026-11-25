from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ai_kuznica.access.application.sessions import DemoSessions
from ai_kuznica.access.domain.models import Principal
from ai_kuznica.api.demo import require_principal
from ai_kuznica.api.errors import ErrorResponse, not_found
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.application.catalog import SOURCE_TYPES, DocumentCatalog
from ai_kuznica.documents.domain.models import (
    Citation,
    ConflictingEdition,
    EditionConflict,
)

ERROR_RESPONSES = {status: {"model": ErrorResponse} for status in (401, 404, 422, 503)}
VersionStatus = Literal["current", "archived", "future"]


class SectionLocator(BaseModel):
    kind: Literal["section"] = "section"
    section: str = Field(min_length=1, max_length=200)
    subsection: str | None = Field(default=None, max_length=500)
    table_rows: str | None = Field(default=None, max_length=100)


class PageLocator(BaseModel):
    kind: Literal["page"] = "page"
    page: int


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


class VersionResponse(BaseModel):
    version_id: str
    version_status: VersionStatus
    effective_from: date
    effective_to: date | None
    preview_chunk_id: UUID | None
    source_url: str
    media_type: str | None


class ConflictExcerpt(BaseModel):
    locator: SectionLocator | PageLocator
    excerpt: str


class ConflictVersion(BaseModel):
    version_id: str
    effective_from: date
    effective_to: date | None
    source_url: str
    preview: ConflictExcerpt | None


class ConflictResponse(BaseModel):
    document_id: str
    title: str
    number: str | None
    overlap_from: date
    overlap_to: date | None
    versions: tuple[ConflictVersion, ConflictVersion]


class ConflictReport(BaseModel):
    conflicts: list[ConflictResponse]
    has_more: bool


def _version_status(start: date, end: date | None, today: date) -> VersionStatus:
    if today < start:
        return "future"
    if end is not None and today >= end:
        return "archived"
    return "current"


def _source_url(document_id: str, version_id: str) -> str:
    return f"/api/v1/documents/{document_id}/versions/{version_id}/file"


def _locator(
    section: str | None,
    page: int | None,
    subsection: str | None = None,
    table_rows: str | None = None,
) -> SectionLocator | PageLocator:
    if page is not None:
        return PageLocator(kind="page", page=page)
    assert section is not None  # Enforced by the registry schema.
    child_locator = {}
    if subsection is not None:
        child_locator["subsection"] = subsection
    if table_rows is not None:
        child_locator["table_rows"] = table_rows
    return SectionLocator(
        kind="section",
        section=section,
        **child_locator,
    )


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
        version_status=_version_status(
            citation.effective_from, citation.effective_to, today
        ),
        effective_from=citation.effective_from,
        effective_to=citation.effective_to,
        locator=_locator(
            citation.section, citation.page, citation.subsection, citation.table_rows
        ),
        excerpt=citation.excerpt,
        source_url=_source_url(citation.document_id, citation.version_id),
        **number,
        **parent,
    )


def _render_conflict(conflict: EditionConflict) -> ConflictResponse:
    def render_version(item: ConflictingEdition) -> ConflictVersion:
        preview = item.preview
        return ConflictVersion(
            version_id=item.version_id,
            effective_from=item.effective_from,
            effective_to=item.effective_to,
            source_url=_source_url(conflict.document_id, item.version_id),
            preview=ConflictExcerpt(
                locator=_locator(preview.section, preview.page), excerpt=preview.excerpt
            )
            if preview
            else None,
        )

    first, second = conflict.versions
    return ConflictResponse(
        document_id=conflict.document_id,
        title=conflict.title,
        number=conflict.number,
        overlap_from=conflict.overlap_from,
        overlap_to=conflict.overlap_to,
        versions=(render_version(first), render_version(second)),
    )


def create_documents_router(
    registry: DocumentRegistry,
    sessions: DemoSessions | None,
    source_root: Path,
    timezone: ZoneInfo,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["documents"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    catalog = DocumentCatalog(registry, source_root)

    @router.get("/documents/edition-conflicts", responses=ERROR_RESPONSES)
    def edition_conflicts(
        principal: AuthenticatedPrincipal,
        response: Response,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> ConflictReport:
        matches = catalog.edition_conflicts(principal.profile, offset, limit + 1)
        response.headers["Cache-Control"] = "no-store"
        return ConflictReport(
            conflicts=[_render_conflict(item) for item in matches[:limit]],
            has_more=len(matches) > limit,
        )

    @router.get(
        "/citations/{chunk_id}",
        responses=ERROR_RESPONSES,
        response_model_exclude_unset=True,
    )
    def get_citation(
        chunk_id: UUID, principal: AuthenticatedPrincipal, response: Response
    ) -> CitationResponse:
        citation = catalog.citation(chunk_id, principal.profile)
        if citation is None:
            raise not_found()
        response.headers["Cache-Control"] = "no-store"
        return render_citation(citation, datetime.now(timezone).date())

    @router.get("/documents/{document_id}/versions", responses=ERROR_RESPONSES)
    def version_history(
        document_id: str,
        principal: AuthenticatedPrincipal,
        response: Response,
        section: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ) -> list[VersionResponse]:
        versions = catalog.versions(document_id, principal.profile, section)
        if not versions:
            raise not_found()
        today = datetime.now(timezone).date()
        response.headers["Cache-Control"] = "no-store"
        return [
            VersionResponse(
                version_id=item.version_id,
                version_status=_version_status(
                    item.effective_from, item.effective_to, today
                ),
                effective_from=item.effective_from,
                effective_to=item.effective_to,
                preview_chunk_id=item.preview_chunk_id,
                source_url=_source_url(document_id, item.version_id),
                media_type=SOURCE_TYPES.get(Path(item.source_path).suffix.lower()),
            )
            for item in versions
        ]

    @router.get(
        "/documents/{document_id}/versions/{version_id}/file",
        response_class=FileResponse,
        responses=ERROR_RESPONSES,
    )
    def get_file(
        document_id: str, version_id: str, principal: AuthenticatedPrincipal
    ) -> Response:
        source = catalog.source_file(document_id, version_id, principal.profile)
        if source is None:
            raise not_found()

        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if source.markdown_content is not None:
            return Response(
                source.markdown_content, media_type=source.media_type, headers=headers
            )

        return FileResponse(
            source.path,
            media_type=source.media_type,
            filename=source.path.name,
            content_disposition_type="attachment"
            if source.path.suffix.lower() == ".docx"
            else "inline",
            headers=headers,
        )

    return router
