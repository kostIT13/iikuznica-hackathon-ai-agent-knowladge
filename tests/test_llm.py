import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from ai_kuznica.providers.llm import LlmClient, LlmError, LlmSettings


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str


def request_answer(handler: httpx.MockTransport, timeout_seconds: float = 1):
    async def request():
        settings = LlmSettings(
            httpx.URL("https://provider.example/v1"),
            "demo-model",
            "test-key",
            timeout_seconds,
        )
        async with httpx.AsyncClient(transport=handler) as http:
            return await LlmClient(http, settings).complete(
                instructions="Check a synthetic rule",
                user_input="demo",
                output_type=Answer,
            )

    return asyncio.run(request())


def test_requests_strict_schema_and_parses_usage() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://provider.example/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "demo-model"
        assert payload["messages"][1] == {"role": "user", "content": "demo"}
        schema = payload["response_format"]["json_schema"]
        assert schema["strict"] is True
        assert schema["schema"]["required"] == ["role"]
        return httpx.Response(
            200,
            json={
                "model": "demo-model-1",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"role":"директор"}'},
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 4},
            },
        )

    result = request_answer(httpx.MockTransport(respond))
    assert result.output.role == "директор"
    assert result.model == "demo-model-1"
    assert result.usage is not None and result.usage.completion_tokens == 4
    assert result.elapsed_ms >= 0


@pytest.mark.parametrize(
    ("finish_reason", "message", "expected"),
    [
        ("stop", {"content": '{"role":123}'}, "invalid_response"),
        ("length", {"content": '{"role":"director"}'}, "invalid_response"),
        ("stop", {"refusal": "private provider output"}, "refusal"),
    ],
)
def test_rejects_invalid_output(finish_reason, message, expected) -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            json={
                "model": "demo",
                "choices": [{"finish_reason": finish_reason, "message": message}],
            },
        )
    )
    with pytest.raises(LlmError, match=f"^{expected}$"):
        request_answer(transport)


def test_reports_http_status_without_exposing_provider_body() -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(429, text="private provider error")
    )
    with pytest.raises(LlmError, match="^http_error$") as error:
        request_answer(transport)
    assert error.value.status_code == 429


def test_enforces_total_timeout() -> None:
    async def respond(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200)

    with pytest.raises(LlmError, match="^timeout$"):
        request_answer(httpx.MockTransport(respond), timeout_seconds=0.01)
