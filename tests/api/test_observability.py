from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from ai_kuznica.observability.middleware import RequestObservabilityMiddleware
from ai_kuznica.observability.request_context import request_id_context
from ai_kuznica.observability.trace import trace_identifier


def create_test_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestObservabilityMiddleware)

    @app.get("/items/{item_id}")
    def item(item_id: str, request: Request) -> dict[str, str]:
        return {
            "item_id": item_id,
            "request_id": request_id_context.get() or "",
        }

    return app


def test_request_id_is_propagated_in_context_and_response() -> None:
    with patch("ai_kuznica.observability.middleware.logger.info") as log_info:
        response = TestClient(create_test_app()).get(
            "/items/private-document-id?query=private-search-text",
            headers={"X-Request-ID": "trace-123"},
        )

    assert response.headers["x-request-id"] == "trace-123"
    assert response.json()["request_id"] == "trace-123"
    fields = log_info.call_args.kwargs["extra"]
    assert fields["route"] == "/items/{item_id}"
    assert fields["trace_id"] == trace_identifier("trace-123")
    assert fields["duration_ms"] >= 0
    assert "private-document-id" not in fields["route"]
    assert "private-search-text" not in str(fields)


def test_invalid_request_id_is_replaced() -> None:
    response = TestClient(create_test_app()).get(
        "/items/1", headers={"X-Request-ID": "bad id\r\n"}
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"] != "bad id\r\n"
    assert len(response.headers["x-request-id"]) == 36
