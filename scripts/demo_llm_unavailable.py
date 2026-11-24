"""Local Chat Completions stub for rehearsing an unavailable provider."""

from fastapi import FastAPI, Response

app = FastAPI()


@app.post("/v1/chat/completions")
def unavailable() -> Response:
    return Response(status_code=503)
