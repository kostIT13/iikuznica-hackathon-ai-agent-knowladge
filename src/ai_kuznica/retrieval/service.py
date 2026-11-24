import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

import httpx
from sqlalchemy import Connection, Engine

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.publication import PublishedCitation, read_index_excerpts
from ai_kuznica.documents.registry import Citation, DocumentRegistry
from ai_kuznica.retrieval.embeddings import EmbeddingUnavailable, Encoder
from ai_kuznica.retrieval.qdrant import QdrantIndex

NUMBER = re.compile(r"\b([а-яёa-z]{1,5})\s*[-–‑]\s*([0-9]+)\b", re.IGNORECASE)
SECTION = re.compile(
    r"\b(?:пункт(?:е|а|ом)?|п\.)\s*([0-9]+(?:\.[0-9]+)*)", re.IGNORECASE
)


@dataclass(frozen=True)
class SearchResult:
    mode: Literal["exact", "hybrid"]
    citations: list[Citation]


class DocumentSearch:
    def __init__(
        self,
        engine: Engine,
        registry: DocumentRegistry,
        hybrid: tuple[Encoder, QdrantIndex] | None = None,
    ) -> None:
        self._engine = engine
        self._registry = registry
        self._hybrid = hybrid

    def search(
        self, text: str, profile: Profile, as_of: date, limit: int
    ) -> SearchResult:
        numbers = list(
            dict.fromkeys(
                prefix.lower() + number for prefix, number in NUMBER.findall(text)
            )
        )
        section = SECTION.search(text)
        with self._engine.connect() as connection:
            versions = self._registry.search_scope(connection, profile, as_of)
            exact = (
                self._registry.find_exact(
                    connection,
                    profile,
                    versions,
                    numbers,
                    section[1] if section else None,
                    limit,
                )
                if numbers and versions
                else []
            )
        mode: Literal["exact", "hybrid"] = "exact"
        ranked = []
        if self._hybrid and versions:
            encoder, index = self._hybrid
            try:
                ranked = index.query(encoder.encode([text])[0], versions, 20)
                mode = "hybrid"
            except (httpx.HTTPError, EmbeddingUnavailable):
                if not exact:
                    raise

        ids = list(dict.fromkeys([*exact, *ranked]))
        if not ids:
            return SearchResult(mode, [])
        with self._engine.connect() as connection:
            authorized = self._registry.get_citations(connection, ids, profile)
        evidence = [
            authorized[chunk_id]
            for chunk_id in ids
            if chunk_id in authorized
            and authorized[chunk_id].effective_from <= as_of
            and (
                authorized[chunk_id].effective_to is None
                or as_of < authorized[chunk_id].effective_to
            )
        ]
        return SearchResult(mode, evidence[:limit])


def index_publication(
    connection: Connection,
    citations: list[PublishedCitation],
    encoder: Encoder,
    index: QdrantIndex,
) -> None:
    for start in range(0, len(citations), 32):
        batch = citations[start : start + 32]
        excerpts = read_index_excerpts(connection, [item.chunk_id for item in batch])
        embeddings = encoder.encode([excerpts[item.chunk_id] for item in batch])
        index.upsert(
            [
                (item.chunk_id, item.version_id, embedding)
                for item, embedding in zip(batch, embeddings, strict=True)
            ]
        )
