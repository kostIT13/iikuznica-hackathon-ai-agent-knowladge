from typing import Literal

import httpx
from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

DependencyStatus = Literal["ok", "unavailable"]


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    postgres: DependencyStatus
    qdrant: DependencyStatus


def create_health_router(engine: Engine, qdrant_url: str) -> APIRouter:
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

        qdrant: DependencyStatus = "ok"
        try:
            httpx.get(f"{qdrant_url.rstrip('/')}/readyz", timeout=2).raise_for_status()
        except httpx.HTTPError:
            qdrant = "unavailable"

        if postgres == qdrant == "ok":
            return Readiness(status="ready", postgres=postgres, qdrant=qdrant)

        response.status_code = 503
        return Readiness(status="unavailable", postgres=postgres, qdrant=qdrant)

    return router
