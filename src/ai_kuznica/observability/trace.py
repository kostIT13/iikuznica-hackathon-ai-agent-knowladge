import hashlib
import os
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import TypeVar

from langfuse import get_client

from ai_kuznica.observability.request_context import trace_id_context

T = TypeVar("T")


def tracing_is_configured() -> bool:
    enabled = os.getenv("LANGFUSE_TRACING_ENABLED", "false").strip().lower()
    return (
        enabled in {"true", "1", "yes", "on"}
        and bool(os.getenv("LANGFUSE_PUBLIC_KEY", "").strip())
        and bool(os.getenv("LANGFUSE_SECRET_KEY", "").strip())
        and bool(os.getenv("LANGFUSE_BASE_URL", "").strip())
    )


def trace_identifier(request_id: str) -> str:
    """Return a stable, non-reversible W3C trace ID for local correlation."""
    return hashlib.sha256(request_id.encode("utf-8")).hexdigest()[:32]


def invoke_with_safe_trace(
    operation: Callable[[], T], *, name: str = "agent.run", as_type: str = "agent"
) -> T:
    """Trace a named operation without recording payloads or exception messages."""
    if not tracing_is_configured():
        return operation()

    try:
        client = get_client()
    except Exception:
        # Observability must not make a user request fail.
        return operation()

    trace_id = trace_id_context.get()
    trace_context = None
    if trace_id:
        trace_context = {
            "trace_id": trace_id,
            "parent_span_id": hashlib.sha256(f"parent:{trace_id}".encode())
            .hexdigest()[:16],
        }
    try:
        observation_context = client.start_as_current_observation(
            name=name,
            as_type=as_type,
            trace_context=trace_context,
            metadata={"component": name},
        )
    except Exception:
        return operation()

    return _execute_observed(operation, observation_context, component=name)


def _execute_observed(
    operation: Callable[[], T], observation_context: object, *, component: str
) -> T:
    error: tuple[Exception, TracebackType | None] | None = None
    try:
        observation = observation_context.__enter__()  # type: ignore[attr-defined]
    except Exception:
        return operation()

    try:
        try:
            result = operation()
        except Exception as exception:
            error = (exception, exception.__traceback__)
            _update_safely(
                observation,
                level="ERROR",
                status_message=type(exception).__name__,
                metadata={"component": component, "outcome": "error"},
            )
        else:
            _update_safely(
                observation,
                metadata={"component": component, "outcome": "completed"},
            )
    finally:
        try:
            observation_context.__exit__(None, None, None)  # type: ignore[attr-defined]
        except Exception:
            pass

    if error is not None:
        exception, traceback = error
        raise exception.with_traceback(traceback)
    return result


async def await_with_safe_trace(
    operation: Callable[[], Awaitable[T]], *, name: str, as_type: str = "generation"
) -> T:
    """Async counterpart to ``invoke_with_safe_trace`` with content capture disabled."""
    if not tracing_is_configured():
        return await operation()
    try:
        client = get_client()
        observation_context = client.start_as_current_observation(
            name=name,
            as_type=as_type,
            metadata={"component": name},
        )
    except Exception:
        return await operation()

    try:
        observation = observation_context.__enter__()
    except Exception:
        return await operation()

    error: tuple[Exception, TracebackType | None] | None = None
    try:
        try:
            result = await operation()
        except Exception as exception:
            error = (exception, exception.__traceback__)
            _update_safely(
                observation,
                level="ERROR",
                status_message=type(exception).__name__,
                metadata={"component": name, "outcome": "error"},
            )
        else:
            _update_safely(
                observation, metadata={"component": name, "outcome": "completed"}
            )
    finally:
        try:
            observation_context.__exit__(None, None, None)
        except Exception:
            pass

    if error is not None:
        exception, traceback = error
        raise exception.with_traceback(traceback)
    return result


def _update_safely(observation: object, **fields: object) -> None:
    try:
        observation.update(**fields)  # type: ignore[attr-defined]
    except Exception:
        pass
