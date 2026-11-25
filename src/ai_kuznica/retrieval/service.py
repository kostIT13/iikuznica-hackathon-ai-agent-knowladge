import re
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date
from typing import Literal

import httpx
from sqlalchemy import Connection, Engine

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.publication import PreparedDocument, PublishedCitation
from ai_kuznica.documents.registry import Citation, DocumentRegistry
from ai_kuznica.retrieval.embeddings import Embedding, EmbeddingUnavailable, Encoder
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

    def search_embedded(
        self,
        profile: Profile,
        as_of: date,
        limit: int,
        embedding: Embedding,
        channel: Literal["dense", "sparse", "rrf"],
    ) -> SearchResult:
        """Search one vector channel with the same date and ACL filters as production."""
        if self._hybrid is None:
            raise ValueError("Vector search requires an encoder and Qdrant index")
        _, index = self._hybrid
        with self._engine.connect() as connection:
            versions = self._registry.search_scope(connection, profile, as_of)
            if channel in ("dense", "sparse"):
                ids = index.query_channel(embedding, versions, limit, channel)
            else:
                ids = index.query(embedding, versions, limit)
            authorized = (
                self._registry.get_citations(connection, ids, profile) if ids else {}
            )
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
        return SearchResult("hybrid", evidence[:limit])

    def search(
        self,
        text: str,
        profile: Profile,
        as_of: date,
        limit: int,
        *,
        exact_only: bool = False,
        prefer_exact: bool = False,
        connection: Connection | None = None,
    ) -> SearchResult:
        numbers = list(
            dict.fromkeys(
                prefix.lower() + number for prefix, number in NUMBER.findall(text)
            )
        )
        section = SECTION.search(text)
        with (
            nullcontext(connection)
            if connection is not None
            else self._engine.connect()
        ) as db:
            versions = self._registry.search_scope(db, profile, as_of)
            exact = (
                self._registry.find_exact(
                    db,
                    profile,
                    versions,
                    numbers,
                    section[1] if section else None,
                    limit,
                    one_per_version=exact_only,
                )
                if numbers and versions
                else []
            )
        mode: Literal["exact", "hybrid"] = "exact"
        ranked = []
        if (
            self._hybrid
            and versions
            and not exact_only
            and not (prefer_exact and exact)
        ):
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
        with (
            nullcontext(connection)
            if connection is not None
            else self._engine.connect()
        ) as db:
            authorized = self._registry.get_citations(db, ids, profile)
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


def embed_publication(
    documents: list[PreparedDocument], encoder: Encoder
) -> dict[tuple[str, str], Embedding]:
    sections = [
        ((version.id, section.number), section.excerpt)
        for document in documents
        for version in document.versions
        for section in version.sections
    ]
    vectors = {}
    for start in range(0, len(sections), 32):
        batch = sections[start : start + 32]
        encoded = encoder.encode([text for _, text in batch])
        vectors.update(
            (key, embedding) for (key, _), embedding in zip(batch, encoded, strict=True)
        )
    return vectors


def index_publication(
    citations: list[PublishedCitation],
    vectors: dict[tuple[str, str], Embedding],
    index: QdrantIndex,
) -> None:
    for start in range(0, len(citations), 32):
        batch = citations[start : start + 32]
        index.upsert(
            [
                (item.chunk_id, item.version_id, vectors[item.version_id, item.section])
                for item in batch
            ]
        )
