"""Temporary, local-only upload, extraction, and conservative review endpoints."""

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse
from ai_kuznica.contract_review.adapters.docling import extract_contract_upload
from ai_kuznica.contract_review.application.match import review_contract
from ai_kuznica.contract_review.domain.findings import ReviewReport
from ai_kuznica.contract_review.domain.source import ExtractedContract
from ai_kuznica.documents.adapters.filesystem.sources import MAX_SOURCE_BYTES
from ai_kuznica.retrieval.application.search import DocumentSearch
from ai_kuznica.retrieval.domain.models import EmbeddingUnavailable


class ContractExtractionResponse(BaseModel):
    extraction: ExtractedContract


def create_contract_review_router(
    sessions: PrincipalResolver | None,
    search: DocumentSearch,
    timezone: ZoneInfo,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/contract-review", tags=["contract-review"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {code: {"model": ErrorResponse} for code in (401, 422, 503)}

    @router.post(
        "/extract", response_model=ContractExtractionResponse, responses=errors
    )
    async def extract(
        request: Request,
        principal: AuthenticatedPrincipal,
        response: Response,
    ) -> ContractExtractionResponse:
        del principal  # Authenticated preview; uploads are not persisted.
        suffix, content_type, payload = await _read_upload(request)
        extraction = await _extract_or_error(suffix, content_type, payload)
        _set_private_headers(response)
        return ContractExtractionResponse(extraction=extraction)

    @router.post("/analyze", response_model=ReviewReport, responses=errors)
    async def analyze(
        request: Request,
        principal: AuthenticatedPrincipal,
        response: Response,
        as_of: Annotated[date | None, Header(alias="X-Review-As-Of")] = None,
    ) -> ReviewReport:
        suffix, content_type, payload = await _read_upload(request)
        extraction = await _extract_or_error(suffix, content_type, payload)
        try:
            report = await run_in_threadpool(
                review_contract,
                extraction,
                search,
                principal.profile,
                as_of or datetime.now(timezone).date(),
            )
        except ValueError as error:
            message = str(error)
            if message.startswith("A review is limited"):
                raise ApiError(422, "INVALID_REQUEST", message) from None
            raise ApiError(
                422,
                "INVALID_REQUEST",
                "Не удалось подготовить проект договора для проверки.",
            ) from None
        except (httpx.HTTPError, EmbeddingUnavailable):
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Поиск опубликованных правил временно недоступен.",
            ) from None
        _set_private_headers(response)
        return report

    return router


async def _read_upload(request: Request) -> tuple[str, str, bytes]:
    content_type = request.headers.get("content-type", "")
    mime = content_type.split(";", 1)[0].strip().lower()
    suffix = {
        "application/pdf": ".pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    }.get(mime)
    if suffix is None:
        raise ApiError(
            422,
            "INVALID_REQUEST",
            "Передайте файл напрямую с типом application/pdf или DOCX MIME.",
        )
    payload = bytearray()
    async for chunk in request.stream():
        payload.extend(chunk)
        if len(payload) > MAX_SOURCE_BYTES:
            raise ApiError(
                422, "INVALID_REQUEST", "Размер файла не должен превышать 25 МБ."
            )
    return suffix, mime, bytes(payload)


async def _extract_or_error(
    suffix: str, content_type: str, payload: bytes
) -> ExtractedContract:
    try:
        return await run_in_threadpool(
            extract_contract_upload,
            f"upload{suffix}",
            content_type,
            payload,
        )
    except ValueError as error:
        if "requires the 'document-parsing' optional dependencies" in str(error):
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Локальный модуль разбора DOCX/PDF не установлен.",
            ) from None
        raise ApiError(
            422,
            "INVALID_REQUEST",
            "Файл не удалось безопасно прочитать. Проверьте формат и содержимое.",
        ) from None


def _set_private_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
