from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ApiError, ErrorResponse
from ai_kuznica.api.schemas.citations import CitationResponse, render_citation
from ai_kuznica.retrieval.application.search import DocumentSearch
from ai_kuznica.retrieval.domain.models import EmbeddingUnavailable


class SearchResponse(BaseModel):
    mode: Literal["exact", "lexical", "hybrid"]
    as_of: date
    citations: list[CitationResponse]


def create_search_router(
    search: DocumentSearch, sessions: PrincipalResolver | None, timezone: ZoneInfo
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["search"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]

    @router.get(
        "/search",
        response_model_exclude_unset=True,
        responses={code: {"model": ErrorResponse} for code in (401, 422, 503)},
    )
    def find(
        principal: AuthenticatedPrincipal,
        response: Response,
        q: Annotated[str, Query(min_length=1, max_length=4000)],
        as_of: date | None = None,
        limit: Annotated[int, Query(ge=1, le=20)] = 10,
    ) -> SearchResponse:
        if not q.strip():
            raise ApiError(422, "INVALID_REQUEST", "Введите поисковый запрос.")
        today = datetime.now(timezone).date()
        selected_date = as_of or today
        try:
            result = search.search(q.strip(), principal.profile, selected_date, limit)
        except (httpx.HTTPError, EmbeddingUnavailable):
            raise ApiError(
                503, "SERVICE_UNAVAILABLE", "Поиск временно недоступен."
            ) from None
        response.headers["Cache-Control"] = "no-store"
        return SearchResponse(
            mode=result.mode,
            as_of=selected_date,
            citations=[render_citation(item, today) for item in result.citations],
        )

    return router
