from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)

REGISTRY = CollectorRegistry()
HTTP_REQUESTS = Counter(
    "kuznica_http_requests_total",
    "Completed HTTP requests",
    ("method", "route", "status_class"),
    registry=REGISTRY,
)
HTTP_REQUEST_DURATION = Histogram(
    "kuznica_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ("method", "route", "status_class"),
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
    registry=REGISTRY,
)

_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


def observe_http_request(method: str, route: str, status_code: int, duration: float) -> None:
    safe_method = method if method in _ALLOWED_METHODS else "OTHER"
    status_class = f"{status_code // 100}xx"
    labels = (safe_method, route, status_class)
    HTTP_REQUESTS.labels(*labels).inc()
    HTTP_REQUEST_DURATION.labels(*labels).observe(duration)


def render_metrics() -> tuple[bytes, str]:
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
