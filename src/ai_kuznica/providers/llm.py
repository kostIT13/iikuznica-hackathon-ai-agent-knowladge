import asyncio
import math
import os
from dataclasses import dataclass, field
from time import perf_counter
from typing import Literal

import httpx
from pydantic import BaseModel, ValidationError

ErrorKind = Literal[
    "timeout", "unavailable", "http_error", "refusal", "invalid_response"
]
REQUIRED_SETTINGS = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")


class LlmError(RuntimeError):
    def __init__(
        self,
        kind: ErrorKind,
        status_code: int | None = None,
        failure_stage: str | None = None,
    ) -> None:
        self.kind = kind
        self.status_code = status_code
        self.failure_stage = failure_stage
        super().__init__(kind)


@dataclass(frozen=True)
class LlmSettings:
    base_url: httpx.URL
    model: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 8.0
    claim_review_enabled: bool = False
    claim_review_timeout_seconds: float = 8.0
    intent_routing_enabled: bool = False

    @classmethod
    def optional_from_env(cls) -> "LlmSettings | None":
        if all(os.getenv(name, "").strip() for name in REQUIRED_SETTINGS):
            return cls.from_env()
        return None

    @classmethod
    def from_env(cls) -> "LlmSettings":
        names = REQUIRED_SETTINGS
        values = {name: os.getenv(name, "").strip() for name in names}
        missing = [name for name in names if not values[name]]
        if missing:
            raise ValueError(f"Set these environment variables: {', '.join(missing)}")

        try:
            base_url = httpx.URL(values["LLM_BASE_URL"])
        except httpx.InvalidURL:
            raise ValueError("LLM_BASE_URL is invalid") from None
        if (
            base_url.scheme != "https"
            or not base_url.host
            or base_url.userinfo
            or base_url.query
            or base_url.fragment
        ):
            raise ValueError(
                "LLM_BASE_URL must be an HTTPS API base URL without credentials"
            )

        try:
            timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "8"))
        except ValueError:
            raise ValueError("LLM_TIMEOUT_SECONDS must be a positive number") from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be a positive number")

        review_value = os.getenv("LLM_CLAIM_REVIEW_ENABLED", "false").strip().lower()
        if review_value not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError("LLM_CLAIM_REVIEW_ENABLED must be a boolean")
        review_enabled = review_value in {"true", "1", "yes", "on"}

        routing_value = os.getenv("LLM_INTENT_ROUTING_ENABLED", "false").strip().lower()
        if routing_value not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
            raise ValueError("LLM_INTENT_ROUTING_ENABLED must be a boolean")
        intent_routing_enabled = routing_value in {"true", "1", "yes", "on"}

        try:
            review_timeout = float(os.getenv("LLM_CLAIM_REVIEW_TIMEOUT_SECONDS", "8"))
        except ValueError:
            raise ValueError(
                "LLM_CLAIM_REVIEW_TIMEOUT_SECONDS must be a positive number"
            ) from None
        if not math.isfinite(review_timeout) or review_timeout <= 0:
            raise ValueError(
                "LLM_CLAIM_REVIEW_TIMEOUT_SECONDS must be a positive number"
            )

        return cls(
            base_url,
            values["LLM_MODEL"],
            values["LLM_API_KEY"],
            timeout,
            review_enabled,
            review_timeout,
            intent_routing_enabled,
        )


class TokenUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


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


@dataclass(frozen=True)
class StructuredCompletion[T: BaseModel]:
    output: T
    model: str
    elapsed_ms: float
    usage: TokenUsage | None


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
    ) -> StructuredCompletion[T]:
        base_url = self._settings.base_url
        endpoint = base_url.copy_with(
            path=f"{base_url.path.rstrip('/')}/chat/completions"
        )
        started = perf_counter()
        try:
            async with asyncio.timeout(self._settings.timeout_seconds):
                response = await self._http.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {self._settings.api_key}"},
                    json={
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
                    },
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
