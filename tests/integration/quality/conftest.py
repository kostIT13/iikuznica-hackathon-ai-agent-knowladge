import os
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, create_engine, delete, insert

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.quality.adapters.postgres.answers import PostgresVerifiedAnswerStore
from ai_kuznica.quality.adapters.postgres.schema import issues, metadata


class SyntheticCitationRegistry:
    def __init__(self, citation: Citation) -> None:
        self.citation = citation
        self.visible_profiles = {Profile.EMPLOYEE, Profile.SPECIALIST}

    def get_citations(self, _connection, chunk_ids: list[UUID], profile: Profile):
        if profile not in self.visible_profiles:
            return {}
        return {
            self.citation.chunk_id: self.citation
        } if self.citation.chunk_id in chunk_ids else {}


@dataclass
class QualityHarness:
    engine: Engine
    store: PostgresVerifiedAnswerStore
    issue_id: UUID
    run_id: UUID
    citation: Citation
    registry: SyntheticCitationRegistry


@pytest.fixture
def quality_harness() -> QualityHarness:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is needed for quality PostgreSQL integration")

    engine = create_engine(database_url)
    metadata.create_all(engine)
    issue_id, run_id = uuid4(), uuid4()
    citation = Citation(
        chunk_id=uuid4(),
        document_id="synthetic-policy",
        document_title="Synthetic policy",
        document_number="TEST-01",
        version_id="synthetic-policy-v1",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        section="1.1",
        page=None,
        excerpt="Синтетическое основание для integration-тестов.",
    )
    registry = SyntheticCitationRegistry(citation)
    with engine.begin() as connection:
        connection.execute(
            insert(issues).values(
                id=issue_id,
                run_id=run_id,
                conversation_id=uuid4(),
                owner="synthetic-owner",
                question="Кто согласует тестовый документ?",
                reason="insufficient_evidence",
                source_chunk_ids=[],
            )
        )

    yield QualityHarness(
        engine,
        PostgresVerifiedAnswerStore(registry),
        issue_id,
        run_id,
        citation,
        registry,
    )

    with engine.begin() as connection:
        connection.execute(delete(issues).where(issues.c.id == issue_id))
    engine.dispose()
