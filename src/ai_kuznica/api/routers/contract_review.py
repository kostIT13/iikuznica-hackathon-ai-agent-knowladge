"""Temporary, local-only contract upload and text-extraction endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse
from ai_kuznica.contract_review.adapters.docling import extract_contract_upload
from ai_kuznica.contract_review.domain.source import ExtractedContract
from ai_kuznica.documents.adapters.filesystem.sources import MAX_SOURCE_BYTES


class ContractExtractionResponse(BaseModel):
    extraction: ExtractedContract


def create_contract_review_router(
    sessions: PrincipalResolver | None,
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
        del (
            principal
        )  # Authentication is required; uploads are deliberately not persisted.
        content_type = request.headers.get("content-type")
        suffix = {
            "application/pdf": ".pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
            "application/octet-stream": "",
        }.get((content_type or "").split(";", 1)[0].strip().lower())
        if not suffix:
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
        try:
            extraction = await run_in_threadpool(
                extract_contract_upload,
                f"upload{suffix}",
                content_type,
                bytes(payload),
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
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return ContractExtractionResponse(extraction=extraction)

    return router
