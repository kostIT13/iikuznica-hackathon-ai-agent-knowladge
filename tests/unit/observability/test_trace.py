import asyncio
from unittest.mock import Mock, patch

import pytest

from ai_kuznica.observability.request_context import trace_id_context
from ai_kuznica.observability.trace import (
    await_with_safe_trace,
    invoke_with_safe_trace,
    trace_identifier,
)


class ObservationContext:
    def __init__(self, observation) -> None:
        self.observation = observation

    def __enter__(self):
        return self.observation

    def __exit__(self, *_args):
        self.observation.end()
        return False


def test_tracing_is_disabled_without_explicit_configuration(monkeypatch) -> None:
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "false")
    with patch("ai_kuznica.observability.trace.get_client") as get_client:
        assert invoke_with_safe_trace(lambda: "ok") == "ok"
    get_client.assert_not_called()


def test_trace_uses_hashed_correlation_id_and_never_records_io(monkeypatch) -> None:
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "public-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://langfuse.test")
    observation = Mock()
    client = Mock()
    client.start_as_current_observation.return_value = ObservationContext(observation)
    token = trace_id_context.set(trace_identifier("request-id-with-sensitive-looking-value"))

    try:
        with patch("ai_kuznica.observability.trace.get_client", return_value=client):
            assert invoke_with_safe_trace(lambda: {"answer": "private answer"}) == {
                "answer": "private answer"
            }
    finally:
        trace_id_context.reset(token)

    kwargs = client.start_as_current_observation.call_args.kwargs
    assert kwargs["name"] == "agent.run"
    assert kwargs["trace_context"]["trace_id"] == trace_identifier(
        "request-id-with-sensitive-looking-value"
    )
    assert "input" not in kwargs
    assert "output" not in kwargs
    assert observation.update.call_args.kwargs["metadata"]["outcome"] == "completed"
    observation.end.assert_called_once()


def test_trace_records_only_exception_type_and_preserves_exception(monkeypatch) -> None:
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "public-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://langfuse.test")
    observation = Mock()
    client = Mock()
    client.start_as_current_observation.return_value = ObservationContext(observation)
    token = trace_id_context.set(None)

    try:
        with patch("ai_kuznica.observability.trace.get_client", return_value=client):
            with pytest.raises(ValueError, match="private exception message"):
                invoke_with_safe_trace(
                    lambda: (_ for _ in ()).throw(
                        ValueError("private exception message")
                    )
                )
    finally:
        trace_id_context.reset(token)

    observation.update.assert_called_once_with(
        level="ERROR",
        status_message="ValueError",
        metadata={"component": "agent.run", "outcome": "error"},
    )
    observation.end.assert_called_once()


def test_async_trace_does_not_capture_provider_payload(monkeypatch) -> None:
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "public-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://langfuse.test")
    observation = Mock()
    client = Mock()
    client.start_as_current_observation.return_value = ObservationContext(observation)

    async def call_provider():
        return {"answer": "private provider output"}

    with patch("ai_kuznica.observability.trace.get_client", return_value=client):
        result = asyncio.run(
            await_with_safe_trace(call_provider, name="llm.answer_generation")
        )

    assert result == {"answer": "private provider output"}
    kwargs = client.start_as_current_observation.call_args.kwargs
    assert kwargs["name"] == "llm.answer_generation"
    assert "input" not in kwargs
    assert "output" not in kwargs
