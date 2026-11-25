import asyncio
from threading import Event
from time import monotonic, sleep
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from ai_kuznica.api.routers.health import create_health_router
from ai_kuznica.bootstrap import create_app
from ai_kuznica.config import Settings
from ai_kuznica.retrieval.adapters.embeddings.bge_m3 import BgeM3Encoder
from ai_kuznica.retrieval.domain.models import Embedding, EmbeddingUnavailable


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
    response = get_health(create_app(Settings()), "/health/live")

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
    assert response.json() == {
        "status": "ready",
        "postgres": "ok",
        "qdrant": "ok",
        "embeddings": "disabled",
    }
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
        "embeddings": "disabled",
    }


@pytest.mark.parametrize("fail", [False, True])
def test_hybrid_readiness_tracks_background_warmup(monkeypatch, fail) -> None:
    entered = Event()
    release = Event()

    def encode(_texts):
        entered.set()
        assert release.wait(5)
        if fail:
            raise EmbeddingUnavailable("private model path")
        return [Embedding([1.0], {1: 1.0})]

    probe = MagicMock(side_effect=encode)
    monkeypatch.setattr(BgeM3Encoder, "encode", probe)
    monkeypatch.setattr(httpx, "get", MagicMock())
    monkeypatch.setattr("ai_kuznica.bootstrap.create_engine", MagicMock())
    with TestClient(create_app(Settings(embedding_model="model"))) as client:
        try:
            assert entered.wait(5)
            warming = client.get("/health/ready")
            assert warming.status_code == 503
            assert warming.json()["embeddings"] == "warming_up"
            assert warming.headers["cache-control"] == "no-store"
            assert client.get("/health/live").status_code == 200
        finally:
            release.set()
        deadline = monotonic() + 5
        while monotonic() < deadline:
            response = client.get("/health/ready")
            if response.json()["embeddings"] != "warming_up":
                break
            sleep(0.01)
        assert response.status_code == (503 if fail else 200)
        assert response.json()["embeddings"] == ("unavailable" if fail else "ready")
        assert "private model path" not in response.text
        probe.assert_called_once()
