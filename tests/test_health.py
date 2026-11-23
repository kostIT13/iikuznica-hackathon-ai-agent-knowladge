import asyncio
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from ai_kuznica.api.health import create_health_router
from ai_kuznica.bootstrap import create_app


def get_health(app: FastAPI, path: str) -> httpx.Response:
    async def request() -> httpx.Response:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                return await client.get(path)

    return asyncio.run(request())


def test_liveness_does_not_need_external_services() -> None:
    response = get_health(create_app(), "/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_checks_both_services(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = MagicMock(spec=Engine)
    get = MagicMock()
    monkeypatch.setattr(httpx, "get", get)
    app = FastAPI()
    app.include_router(create_health_router(engine, "http://qdrant:6333/"))

    response = get_health(app, "/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "postgres": "ok", "qdrant": "ok"}
    connection = engine.connect.return_value.__enter__.return_value
    assert str(connection.execute.call_args.args[0]) == "SELECT 1"
    get.assert_called_once_with("http://qdrant:6333/readyz", timeout=2)
    get.return_value.raise_for_status.assert_called_once()


def test_readiness_reports_unavailable_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = MagicMock(spec=Engine)
    engine.connect.side_effect = OperationalError(
        None, None, OSError("private db detail")
    )
    monkeypatch.setattr(
        httpx, "get", MagicMock(side_effect=httpx.ConnectError("network detail"))
    )
    app = FastAPI()
    app.include_router(create_health_router(engine, "http://qdrant:6333"))

    response = get_health(app, "/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "postgres": "unavailable",
        "qdrant": "unavailable",
    }
