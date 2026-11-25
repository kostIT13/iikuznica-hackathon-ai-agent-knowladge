"""Public contracts for the configured OpenAI-compatible LLM provider."""

from ai_kuznica.providers.llm.client import LlmClient, open_llm_client
from ai_kuznica.providers.llm.contracts import (
    ErrorKind,
    LlmError,
    StructuredCompletion,
    TokenUsage,
)
from ai_kuznica.providers.llm.settings import LlmSettings

__all__ = [
    "ErrorKind",
    "LlmClient",
    "LlmError",
    "LlmSettings",
    "StructuredCompletion",
    "TokenUsage",
    "open_llm_client",
]
