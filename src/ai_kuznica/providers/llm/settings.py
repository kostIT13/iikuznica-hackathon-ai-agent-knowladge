import math
import os
from dataclasses import dataclass, field
from typing import Literal, cast

import httpx

REQUIRED_SETTINGS = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")
FALLBACK_SETTINGS = (
    "LLM_FALLBACK_BASE_URL",
    "LLM_FALLBACK_MODEL",
    "LLM_FALLBACK_API_KEY",
)


@dataclass(frozen=True)
class LlmProvider:
    base_url: httpx.URL
    model: str
    api_key: str = field(repr=False)


@dataclass(frozen=True)
class LlmSettings:
    base_url: httpx.URL
    model: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 8.0
    claim_review_enabled: bool = False
    claim_review_timeout_seconds: float = 8.0
    intent_routing_enabled: bool = False
    metadata_enable_thinking: bool | None = None
    metadata_thinking_parameter: Literal["enable_thinking", "chat_template_kwargs"] = (
        "enable_thinking"
    )
    fallback: LlmProvider | None = None

    @classmethod
    def optional_from_env(cls) -> "LlmSettings | None":
        fallback_configured = any(
            os.getenv(name, "").strip() for name in FALLBACK_SETTINGS
        )
        if fallback_configured or all(
            os.getenv(name, "").strip() for name in REQUIRED_SETTINGS
        ):
            return cls.from_env()
        return None

    @classmethod
    def from_env(cls) -> "LlmSettings":
        values = {name: os.getenv(name, "").strip() for name in REQUIRED_SETTINGS}
        missing = [name for name in REQUIRED_SETTINGS if not values[name]]
        if missing:
            raise ValueError(f"Set these environment variables: {', '.join(missing)}")

        primary = LlmProvider(
            _provider_url("LLM_BASE_URL", values["LLM_BASE_URL"]),
            values["LLM_MODEL"],
            values["LLM_API_KEY"],
        )
        fallback_values = {
            name: os.getenv(name, "").strip() for name in FALLBACK_SETTINGS
        }
        configured_fallback = any(fallback_values.values())
        if configured_fallback and not all(fallback_values.values()):
            raise ValueError(
                "Set all fallback provider variables: " + ", ".join(FALLBACK_SETTINGS)
            )
        fallback = (
            LlmProvider(
                _provider_url(
                    "LLM_FALLBACK_BASE_URL", fallback_values["LLM_FALLBACK_BASE_URL"]
                ),
                fallback_values["LLM_FALLBACK_MODEL"],
                fallback_values["LLM_FALLBACK_API_KEY"],
            )
            if configured_fallback
            else None
        )

        timeout = _positive_float("LLM_TIMEOUT_SECONDS", 8)
        review_timeout = _positive_float("LLM_CLAIM_REVIEW_TIMEOUT_SECONDS", 8)
        review_enabled = _boolean("LLM_CLAIM_REVIEW_ENABLED")
        intent_routing_enabled = _boolean("LLM_INTENT_ROUTING_ENABLED")
        return cls(
            primary.base_url,
            primary.model,
            primary.api_key,
            timeout,
            review_enabled,
            review_timeout,
            intent_routing_enabled,
            _optional_boolean("LLM_METADATA_ENABLE_THINKING"),
            _metadata_thinking_parameter(),
            fallback,
        )


def _provider_url(name: str, value: str) -> httpx.URL:
    try:
        base_url = httpx.URL(value)
    except httpx.InvalidURL:
        raise ValueError(f"{name} is invalid") from None
    if (
        base_url.scheme != "https"
        or not base_url.host
        or base_url.userinfo
        or base_url.query
        or base_url.fragment
    ):
        raise ValueError(f"{name} must be an HTTPS API base URL without credentials")
    return base_url


def _positive_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        raise ValueError(f"{name} must be a positive number") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number")
    return value


def _boolean(name: str) -> bool:
    return _parse_boolean(name, os.getenv(name, "false"))


def _optional_boolean(name: str) -> bool | None:
    value = os.getenv(name)
    if value is None or not value.strip():
        return None
    return _parse_boolean(name, value)


def _metadata_thinking_parameter() -> Literal[
    "enable_thinking", "chat_template_kwargs"
]:
    value = os.getenv("LLM_METADATA_THINKING_PARAMETER", "enable_thinking").strip()
    if value not in {"enable_thinking", "chat_template_kwargs"}:
        raise ValueError(
            "LLM_METADATA_THINKING_PARAMETER must be enable_thinking or chat_template_kwargs"
        )
    return cast(Literal["enable_thinking", "chat_template_kwargs"], value)


def _parse_boolean(name: str, value: str) -> bool:
    value = value.strip().lower()
    if value not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
        raise ValueError(f"{name} must be a boolean")
    return value in {"true", "1", "yes", "on"}
