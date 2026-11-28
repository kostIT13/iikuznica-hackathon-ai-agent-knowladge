import re
from contextlib import nullcontext
from datetime import date
from typing import Literal
from uuid import UUID

import httpx
from sqlalchemy import Connection, Engine

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.retrieval.application.results import SearchResult
from ai_kuznica.retrieval.domain.models import Embedding, EmbeddingUnavailable
from ai_kuznica.retrieval.ports.encoder import Encoder
from ai_kuznica.retrieval.ports.vector_index import VectorIndex

NUMBER = re.compile(r"\b([а-яёa-z]{1,5})\s*[-–‑]\s*([0-9]+)\b", re.IGNORECASE)
SECTION = re.compile(
    r"\b(?:пункт(?:е|а|ом)?|п\.)\s*([0-9]+(?:\.[0-9]+)*)", re.IGNORECASE
)


def _ranked_citations(
    ids: list[UUID],
    authorized: dict[UUID, Citation],
    as_of: date,
    limit: int,
) -> list[Citation]:
    evidence = []
    seen_locators = set()
    for chunk_id in ids:
        citation = authorized.get(chunk_id)
        if citation is None or citation.effective_from > as_of:
            continue
        if citation.effective_to is not None and as_of >= citation.effective_to:
            continue
        locator = (
            (citation.version_id, citation.section)
            if citation.section is not None
            else (citation.version_id, citation.page, citation.chunk_id)
        )
        if locator in seen_locators:
            continue
        seen_locators.add(locator)
        evidence.append(citation)
        if len(evidence) == limit:
            break
    return evidence


class DocumentSearch:
    def __init__(
        self,
        engine: Engine,
        registry: DocumentRegistry,
        hybrid: tuple[Encoder, VectorIndex] | None = None,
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
        return SearchResult("hybrid", _ranked_citations(ids, authorized, as_of, limit))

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
        mode: Literal["exact", "lexical", "hybrid"] = "exact"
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

        if self._hybrid is None and not exact and versions:
            with (
                nullcontext(connection)
                if connection is not None
                else self._engine.connect()
            ) as db:
                ranked = self._registry.search_lexical(
                    db, profile, versions, text, 20
                )
            if ranked:
                mode = "lexical"

        ids = list(dict.fromkeys([*exact, *ranked]))
        if not ids:
            return SearchResult(mode, [])
        with (
            nullcontext(connection)
            if connection is not None
            else self._engine.connect()
        ) as db:
            authorized = self._registry.get_citations(db, ids, profile)
        return SearchResult(mode, _ranked_citations(ids, authorized, as_of, limit))
