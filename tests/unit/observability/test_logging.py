import json
import logging

from ai_kuznica.observability.logging import JsonLogFormatter


def test_json_formatter_includes_only_approved_fields() -> None:
    record = logging.LogRecord(
        "ai_kuznica.http",
        logging.INFO,
        __file__,
        12,
        "http.request.completed",
        (),
        None,
    )
    record.request_id = "request-123"
    record.method = "POST"
    record.route = "/api/v1/chat/stream"
    record.status_code = 200
    record.duration_ms = 14.2
    record.body = "sensitive contract content"

    payload = json.loads(JsonLogFormatter().format(record))

    assert payload["event"] == "http.request.completed"
    assert payload["request_id"] == "request-123"
    assert "body" not in payload
    assert "sensitive contract content" not in json.dumps(payload)
