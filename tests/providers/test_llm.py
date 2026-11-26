import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from ai_kuznica.providers.llm import LlmClient, LlmError, LlmSettings


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str


def request_answer(
    handler: httpx.MockTransport,
    timeout_seconds: float = 1,
    enable_thinking: bool | None = None,
    thinking_parameter: str = "enable_thinking",
):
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
                enable_thinking=enable_thinking,
                thinking_parameter=thinking_parameter,
            )

    return asyncio.run(request())


def test_requests_strict_schema_and_parses_usage() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://provider.example/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "demo-model"
        assert "enable_thinking" not in payload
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


def test_optional_claim_review_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_CLAIM_REVIEW_ENABLED", "true")
    monkeypatch.setenv("LLM_CLAIM_REVIEW_TIMEOUT_SECONDS", "1.5")

    settings = LlmSettings.from_env()
    assert settings.claim_review_enabled
    assert settings.claim_review_timeout_seconds == 1.5


def test_claim_review_is_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.delenv("LLM_CLAIM_REVIEW_ENABLED", raising=False)
    monkeypatch.delenv("LLM_CLAIM_REVIEW_TIMEOUT_SECONDS", raising=False)

    settings = LlmSettings.from_env()
    assert not settings.claim_review_enabled
    assert settings.claim_review_timeout_seconds == 8.0
    assert not settings.intent_routing_enabled


def test_intent_routing_can_be_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_INTENT_ROUTING_ENABLED", "yes")

    assert LlmSettings.from_env().intent_routing_enabled


def test_claim_review_setting_rejects_invalid_boolean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_CLAIM_REVIEW_ENABLED", "sometimes")

    with pytest.raises(ValueError, match="LLM_CLAIM_REVIEW_ENABLED must be a boolean"):
        LlmSettings.from_env()


def test_metadata_thinking_setting_is_optional_and_can_disable_thinking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_METADATA_ENABLE_THINKING", "false")

    settings = LlmSettings.from_env()
    assert settings.metadata_enable_thinking is False


def test_metadata_thinking_setting_rejects_invalid_boolean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_METADATA_ENABLE_THINKING", "sometimes")

    with pytest.raises(
        ValueError, match="LLM_METADATA_ENABLE_THINKING must be a boolean"
    ):
        LlmSettings.from_env()


def test_metadata_thinking_parameter_supports_chat_template_kwargs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_METADATA_THINKING_PARAMETER", "chat_template_kwargs")

    assert LlmSettings.from_env().metadata_thinking_parameter == "chat_template_kwargs"


def test_metadata_thinking_parameter_rejects_unknown_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_METADATA_THINKING_PARAMETER", "unknown")

    with pytest.raises(ValueError, match="LLM_METADATA_THINKING_PARAMETER must be"):
        LlmSettings.from_env()


def test_client_adds_explicit_thinking_setting_only_when_requested() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["enable_thinking"] is False
        return httpx.Response(
            200,
            json={
                "model": "demo-model",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"role":"director"}'},
                    }
                ],
            },
        )

    assert request_answer(httpx.MockTransport(respond), enable_thinking=False).output.role == "director"


def test_client_supports_chat_template_thinking_option() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["chat_template_kwargs"] == {"enable_thinking": False}
        assert "enable_thinking" not in payload
        return httpx.Response(
            200,
            json={
                "model": "demo-model",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"role":"director"}'},
                    }
                ],
            },
        )

    result = request_answer(
        httpx.MockTransport(respond),
        enable_thinking=False,
        thinking_parameter="chat_template_kwargs",
    )
    assert result.output.role == "director"


def test_intent_routing_setting_rejects_invalid_boolean(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("LLM_MODEL", "demo-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_INTENT_ROUTING_ENABLED", "sometimes")

    with pytest.raises(
        ValueError, match="LLM_INTENT_ROUTING_ENABLED must be a boolean"
    ):
        LlmSettings.from_env()
