from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import create_engine

from ai_kuznica.api.health import create_health_router
from ai_kuznica.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 2})

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="ИИ Кузница", lifespan=lifespan)
    app.include_router(create_health_router(engine, settings.qdrant_url))
    return app


app = create_app()
