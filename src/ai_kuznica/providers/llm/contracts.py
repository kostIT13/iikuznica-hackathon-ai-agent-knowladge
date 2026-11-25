from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

ErrorKind = Literal[
    "timeout", "unavailable", "http_error", "refusal", "invalid_response"
]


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


class TokenUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True)
class StructuredCompletion[T: BaseModel]:
    output: T
    model: str
    elapsed_ms: float
    usage: TokenUsage | None
