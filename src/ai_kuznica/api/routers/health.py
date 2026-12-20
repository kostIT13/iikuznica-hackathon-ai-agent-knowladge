from typing import Literal

import httpx
from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from ai_kuznica.retrieval.adapters.embeddings.warmup import StartupEncoder, WarmupStatus

DependencyStatus = Literal["ok", "unavailable", "disabled"]


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    postgres: DependencyStatus
    qdrant: DependencyStatus
    embeddings: WarmupStatus | Literal["disabled"]


def create_health_router(
    engine: Engine, qdrant_url: str, encoder: StartupEncoder | None = None
) -> APIRouter:
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/ready", responses={503: {"model": Readiness}})
    def ready(response: Response) -> Readiness:
        postgres: DependencyStatus = "ok"
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            postgres = "unavailable"

        qdrant: DependencyStatus = "disabled" if encoder is None else "ok"
        if encoder is not None:
            try:
                httpx.get(f"{qdrant_url.rstrip('/')}/readyz", timeout=2).raise_for_status()
            except httpx.HTTPError:
                qdrant = "unavailable"

        embeddings = encoder.status if encoder is not None else "disabled"
        available = postgres == "ok" and qdrant != "unavailable" and embeddings in {"ready", "disabled"}
        if not available:
            response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return Readiness(
            status="ready" if available else "unavailable",
            postgres=postgres,
            qdrant=qdrant,
            embeddings=embeddings,
        )

    return router
