import logging
import re
import time
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ai_kuznica.observability.metrics import observe_http_request
from ai_kuznica.observability.request_context import (
    request_id_context,
    trace_id_context,
)
from ai_kuznica.observability.trace import trace_identifier

logger = logging.getLogger("ai_kuznica.http")
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestObservabilityMiddleware:
    """Add a validated correlation ID and emit access logs without user data."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", ()))
        supplied_id = headers.get(b"x-request-id", b"").decode("ascii", "ignore")
        request_id = supplied_id if _SAFE_REQUEST_ID.fullmatch(supplied_id) else str(uuid4())
        token = request_id_context.set(request_id)
        trace_token = trace_id_context.set(trace_identifier(request_id))
        started = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_headers = list(message.get("headers", []))
                response_headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": response_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            elapsed = time.perf_counter() - started
            self._log(scope, request_id, status_code, elapsed, exc_info=True)
            self._observe(scope, status_code, elapsed)
            raise
        else:
            elapsed = time.perf_counter() - started
            self._log(scope, request_id, status_code, elapsed)
            self._observe(scope, status_code, elapsed)
        finally:
            request_id_context.reset(token)
            trace_id_context.reset(trace_token)

    @staticmethod
    def _log(
        scope: Scope,
        request_id: str,
        status_code: int,
        elapsed: float,
        *,
        exc_info: bool = False,
    ) -> None:
        route = scope.get("route")
        route_template = getattr(route, "path", "unmatched")
        logger.info(
            "http.request.completed",
            extra={
                "request_id": request_id,
                "trace_id": trace_identifier(request_id),
                "method": scope.get("method", ""),
                "route": route_template,
                "status_code": status_code,
                "duration_ms": round(elapsed * 1000, 2),
            },
            exc_info=exc_info,
        )

    @staticmethod
    def _observe(scope: Scope, status_code: int, elapsed: float) -> None:
        route = scope.get("route")
        route_template = getattr(route, "path", "unmatched")
        if route_template != "/metrics":
            observe_http_request(
                scope.get("method", ""), route_template, status_code, elapsed
            )
