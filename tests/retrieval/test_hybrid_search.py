import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, delete

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.publication import publish_documents
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.adapters.postgres.schema import document_acl, documents
from ai_kuznica.documents.domain.chunks import (
    PreparedDocument,
    PreparedVersion,
    Section,
)
from ai_kuznica.ingestion.indexing.publication import (
    embed_publication,
    index_publication,
)
from ai_kuznica.retrieval.adapters.embeddings.warmup import StartupEncoder
from ai_kuznica.retrieval.adapters.qdrant.index import QdrantIndex
from ai_kuznica.retrieval.application.search import DocumentSearch
from ai_kuznica.retrieval.domain.models import Embedding, EmbeddingUnavailable


class TestEncoder:
    __test__ = False

    def encode(self, texts: list[str]) -> list[Embedding]:
        return [
            Embedding([1.0, 0.0], {42: 1.0})
            if "подпис" in text or "визирует" in text
            else Embedding([0.0, 1.0], {11: 1.0})
            for text in texts
        ]


def test_search_filters_both_branches_and_rechecks_current_grants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    qdrant_url = os.getenv("TEST_QDRANT_URL")
    if not database_url or not qdrant_url:
        pytest.skip("TEST_DATABASE_URL and TEST_QDRANT_URL are required")
    engine = create_engine(database_url)
    registry = DocumentRegistry(engine)
    namespace = uuid4().hex
    index = QdrantIndex(qdrant_url, namespace)
    search = DocumentSearch(engine, registry, (TestEncoder(), index))
    exact_search = DocumentSearch(engine, registry)
    scope = frozenset({Profile.EMPLOYEE, Profile.SPECIALIST})
    on_date = date(2026, 11, 15)

    def bundle(suffix, number, text, profiles, ends=None):
        key = f"{namespace}-{suffix}"
        return PreparedDocument(
            key,
            f"Документ {suffix}",
            number,
            profiles,
            (
                PreparedVersion(
                    key + "-version",
                    date(2026, 9, 1),
                    ends,
                    None,
                    f"{suffix}.md",
                    sha256(text.encode()).hexdigest(),
                    (Section("4.2", text),),
                ),
            ),
        )

    visible = bundle("base", "Р-92354", "Договор подписывает директор.", scope)
    restricted = bundle(
        "exception",
        "П-83764",
        "Договор подписывает финансовый директор.",
        frozenset({Profile.SPECIALIST}),
    )
    unrelated = bundle("other", "Р-75713", "Зарегистрируйте заявку.", scope)
    archived = bundle(
        "old", "Р-75519", "Подписывает архивный участник.", scope, date(2026, 10, 1)
    )
    prepared = [visible, restricted, unrelated, archived]
    try:
        with engine.begin() as connection:
            publish_documents(connection, prepared)
            index_publication(
                prepared, embed_publication(prepared, TestEncoder()), index
            )

        interrupted = bundle(
            "pending", "Р-66449", "Договор подписывает новый директор.", scope
        )
        with (
            pytest.raises(ValueError, match="publication interrupted"),
            engine.begin() as connection,
        ):
            publish_documents(connection, [interrupted])
            index_publication(
                [interrupted], embed_publication([interrupted], TestEncoder()), index
            )
            raise ValueError("publication interrupted")

        exact = exact_search.search(
            "По пункту 4.2 Р–92354", Profile.EMPLOYEE, on_date, 10
        )
        assert exact.mode == "exact" and [
            item.document_id for item in exact.citations
        ] == [visible.id]
        preferred = search.search(
            "Кто подписывает по Р-92354?",
            Profile.EMPLOYEE,
            on_date,
            10,
            prefer_exact=True,
        )
        assert preferred.mode == "exact" and preferred.citations == exact.citations
        pending_encoder = Mock(spec=TestEncoder)
        warming = DocumentSearch(
            engine, registry, (StartupEncoder(pending_encoder), index)
        )
        with ThreadPoolExecutor(max_workers=3) as workers:
            calls = [
                workers.submit(warming.search, "Р-92354", Profile.EMPLOYEE, on_date, 10)
                for _ in range(3)
            ]
            assert all(call.result() == exact for call in calls)
        with pytest.raises(EmbeddingUnavailable):
            warming.search("Кто визирует договор?", Profile.EMPLOYEE, on_date, 10)
        pending_encoder.encode.assert_not_called()
        matches = search.search(
            "Кто визирует договор?", Profile.EMPLOYEE, on_date, 10, prefer_exact=True
        )
        assert matches.mode == "hybrid"
        assert matches.citations[0].document_id == visible.id
        assert {item.document_id for item in matches.citations}.isdisjoint(
            {restricted.id, archived.id, interrupted.id}
        )
        assert (
            search.search("Приказ П-83764", Profile.SPECIALIST, on_date, 1)
            .citations[0]
            .document_id
            == restricted.id
        )

        original_query = index.query

        def revoke_after_query(embedding, versions, limit):
            candidates = original_query(embedding, versions, limit)
            assert matches.citations[0].chunk_id in candidates
            with engine.begin() as connection:
                connection.execute(
                    delete(document_acl).where(document_acl.c.document_id == visible.id)
                )
            return candidates

        monkeypatch.setattr(index, "query", revoke_after_query)

        assert visible.id not in {
            item.document_id
            for item in search.search(
                "Кто визирует договор?", Profile.EMPLOYEE, on_date, 10
            ).citations
        }
    finally:
        with engine.begin() as connection:
            connection.execute(
                delete(documents).where(
                    documents.c.id.in_([item.id for item in prepared])
                )
            )
        engine.dispose()
        httpx.delete(
            f"{qdrant_url.rstrip('/')}/collections/kuznica-bge-v1-{sha256(namespace.encode()).hexdigest()[:16]}",
            timeout=5,
        )
