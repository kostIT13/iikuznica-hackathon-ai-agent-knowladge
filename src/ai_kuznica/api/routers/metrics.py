from fastapi import APIRouter, Response

from ai_kuznica.observability.metrics import render_metrics


def create_metrics_router() -> APIRouter:
    router = APIRouter(tags=["observability"])

    @router.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        body, content_type = render_metrics()
        return Response(
            body,
            headers={
                "Content-Type": content_type,
                "Cache-Control": "no-store",
            },
        )

    return router
