from typing import Literal, Protocol
from uuid import UUID

from ai_kuznica.retrieval.domain.models import Embedding


class VectorIndex(Protocol):
    def upsert(self, entries: list[tuple[UUID, str, Embedding]]) -> None: ...

    def delete(self, chunk_ids: list[UUID]) -> None: ...

    def query(
        self, embedding: Embedding, versions: list[str], limit: int
    ) -> list[UUID]: ...

    def query_channel(
        self,
        embedding: Embedding,
        versions: list[str],
        limit: int,
        channel: Literal["dense", "sparse"],
    ) -> list[UUID]: ...
