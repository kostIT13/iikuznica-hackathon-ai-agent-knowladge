from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai_kuznica.api.routers.metrics import create_metrics_router
from ai_kuznica.observability.metrics import render_metrics
from ai_kuznica.observability.middleware import RequestObservabilityMiddleware


def test_metrics_expose_route_template_without_request_values() -> None:
    app = FastAPI()
    app.add_middleware(RequestObservabilityMiddleware)
    app.include_router(create_metrics_router())

    @app.get("/documents/{document_id}")
    def document(document_id: str) -> dict[str, str]:
        return {"document_id": document_id}

    client = TestClient(app)
    response = client.get("/documents/private-doc-42?query=confidential-text")
    metrics = client.get("/metrics")

    assert response.status_code == 200
    assert metrics.status_code == 200
    assert metrics.headers["content-type"].startswith("text/plain; version=")
    assert metrics.headers["cache-control"] == "no-store"
    assert 'route="/documents/{document_id}"' in metrics.text
    assert 'method="GET"' in metrics.text
    assert 'status_class="2xx"' in metrics.text
    assert "private-doc-42" not in metrics.text
    assert "confidential-text" not in metrics.text
    assert "/metrics" not in metrics.text


def test_unbounded_http_methods_are_normalized() -> None:
    app = FastAPI()
    app.add_middleware(RequestObservabilityMiddleware)

    @app.api_route("/ping", methods=["GET", "PROPFIND"])
    def ping() -> dict[str, bool]:
        return {"ok": True}

    response = TestClient(app).request("PROPFIND", "/ping")
    metrics, _ = render_metrics()
    assert response.status_code == 200
    assert b'method="OTHER",route="/ping",status_class="2xx"' in metrics
