import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Literal

import httpx
from pydantic import BaseModel, ValidationError

from ai_kuznica.providers.llm.contracts import (
    LlmError,
    StructuredCompletion,
    TokenUsage,
)
from ai_kuznica.providers.llm.settings import LlmSettings


class _Message(BaseModel):
    content: str | None = None
    refusal: str | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str


class _Completion(BaseModel):
    model: str
    choices: list[_Choice]
    usage: TokenUsage | None = None


class LlmClient:
    """Call a Chat Completions API with strict JSON Schema output."""

    def __init__(self, http: httpx.AsyncClient, settings: LlmSettings) -> None:
        self._http = http
        self._settings = settings

    async def complete[T: BaseModel](
        self,
        *,
        instructions: str,
        user_input: str,
        output_type: type[T],
        max_completion_tokens: int = 600,
        enable_thinking: bool | None = None,
        thinking_parameter: Literal[
            "enable_thinking", "chat_template_kwargs"
        ] = "enable_thinking",
    ) -> StructuredCompletion[T]:
        base_url = self._settings.base_url
        endpoint = base_url.copy_with(
            path=f"{base_url.path.rstrip('/')}/chat/completions"
        )
        started = perf_counter()
        payload = {
            "model": self._settings.model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": user_input},
            ],
            "max_completion_tokens": max_completion_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": output_type.__name__,
                    "strict": True,
                    "schema": output_type.model_json_schema(),
                },
            },
        }
        if enable_thinking is not None:
            if thinking_parameter == "chat_template_kwargs":
                payload["chat_template_kwargs"] = {
                    "enable_thinking": enable_thinking
                }
            else:
                payload["enable_thinking"] = enable_thinking
        try:
            async with asyncio.timeout(self._settings.timeout_seconds):
                response = await self._http.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {self._settings.api_key}"},
                    json=payload,
                    timeout=self._settings.timeout_seconds,
                    follow_redirects=False,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise LlmError("timeout") from None
        except httpx.RequestError:
            raise LlmError("unavailable") from None

        if not response.is_success:
            raise LlmError("http_error", response.status_code)

        try:
            completion = _Completion.model_validate_json(response.content)
        except ValidationError:
            raise LlmError(
                "invalid_response", failure_stage="completion_envelope"
            ) from None
        try:
            choice = completion.choices[0]
        except IndexError:
            raise LlmError("invalid_response", failure_stage="missing_choice") from None
        if choice.message.refusal:
            raise LlmError("refusal", failure_stage="provider_refusal")
        if choice.finish_reason != "stop":
            stage = (
                "finish_reason_length"
                if choice.finish_reason == "length"
                else "finish_reason_other"
            )
            raise LlmError("invalid_response", failure_stage=stage)
        if choice.message.content is None:
            raise LlmError("invalid_response", failure_stage="missing_content")
        try:
            output = output_type.model_validate_json(
                choice.message.content, strict=True
            )
        except ValidationError:
            raise LlmError("invalid_response", failure_stage="output_schema") from None

        return StructuredCompletion(
            output=output,
            model=completion.model,
            elapsed_ms=(perf_counter() - started) * 1000,
            usage=completion.usage,
        )


@asynccontextmanager
async def open_llm_client(
    settings: LlmSettings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[LlmClient]:
    """Own one HTTP connection pool for a structured LLM request sequence."""
    async with httpx.AsyncClient(transport=transport) as http:
        yield LlmClient(http, settings)
