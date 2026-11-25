from typing import Protocol

from ai_kuznica.retrieval.domain.models import Embedding


class Encoder(Protocol):
    def encode(self, texts: list[str]) -> list[Embedding]: ...
