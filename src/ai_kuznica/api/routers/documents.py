from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ErrorResponse, not_found
from ai_kuznica.api.schemas.citations import (
    CitationResponse,
    PageLocator,
    SectionLocator,
    locator,
    render_citation,
    version_status,
)
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.application.catalog import SOURCE_TYPES, DocumentCatalog
from ai_kuznica.documents.domain.models import ConflictingEdition, EditionConflict

ERROR_RESPONSES = {status: {"model": ErrorResponse} for status in (401, 404, 422, 503)}
VersionStatus = Literal["current", "archived", "future"]


class VersionResponse(BaseModel):
    version_id: str
    version_status: VersionStatus
    effective_from: date
    effective_to: date | None
    document_type: str | None
    document_number: str | None
    document_status: str | None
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


def _source_url(document_id: str, version_id: str) -> str:
    return f"/api/v1/documents/{document_id}/versions/{version_id}/file"


def _render_conflict(conflict: EditionConflict) -> ConflictResponse:
    def render_version(item: ConflictingEdition) -> ConflictVersion:
        preview = item.preview
        return ConflictVersion(
            version_id=item.version_id,
            effective_from=item.effective_from,
            effective_to=item.effective_to,
            source_url=_source_url(conflict.document_id, item.version_id),
            preview=ConflictExcerpt(
                locator=locator(preview.section, preview.page), excerpt=preview.excerpt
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
    sessions: PrincipalResolver | None,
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
                version_status=version_status(
                    item.effective_from, item.effective_to, today
                ),
                effective_from=item.effective_from,
                effective_to=item.effective_to,
                document_type=item.document_type,
                document_number=item.document_number,
                document_status=item.document_status,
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
        if source.inline_content is not None:
            return Response(
                source.inline_content, media_type=source.media_type, headers=headers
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
