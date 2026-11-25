from dataclasses import dataclass


class EmbeddingUnavailable(RuntimeError):
    """Raised when the configured embedding model cannot serve requests."""


@dataclass(frozen=True)
class Embedding:
    dense: list[float]
    sparse: dict[int, float]
