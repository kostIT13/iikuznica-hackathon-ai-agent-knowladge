from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from sqlalchemy import create_engine

from ai_kuznica.access.sessions import DemoCodes, DemoSessions
from ai_kuznica.agent.chat import Chat
from ai_kuznica.api.chat import create_chat_router
from ai_kuznica.api.demo import create_demo_router
from ai_kuznica.api.documents import create_documents_router
from ai_kuznica.api.errors import register_api_errors
from ai_kuznica.api.health import create_health_router
from ai_kuznica.config import Settings
from ai_kuznica.documents.registry import DocumentRegistry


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
    register_api_errors(app)
    app.include_router(create_health_router(engine, settings.qdrant_url))
    sessions = None
    if settings.demo_employee_code or settings.demo_specialist_code:
        codes = DemoCodes(settings.demo_employee_code, settings.demo_specialist_code)
        sessions = DemoSessions(engine, codes)
        app.include_router(create_demo_router(sessions))
    registry = DocumentRegistry(engine)
    timezone = ZoneInfo(settings.organization_timezone)
    app.include_router(
        create_documents_router(
            registry,
            sessions,
            settings.document_files_root,
            timezone,
        )
    )
    app.include_router(create_chat_router(Chat(engine, registry), sessions, timezone))
    return app


app = create_app()
