from datetime import date
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.api.errors import register_api_errors
from ai_kuznica.api.routers.contract_review import create_contract_review_router
from ai_kuznica.contract_review.domain.source import ContractClause, ExtractedContract
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.retrieval.application.results import SearchResult


class ReviewSessions:
    def principal_for(self, token: str | None) -> Principal | None:
        profiles = {
            "employee-token": Profile.EMPLOYEE,
            "specialist-token": Profile.SPECIALIST,
        }
        profile = profiles.get(token or "")
        return (
            Principal(session_id=f"test-{token}", profile=profile) if profile else None
        )


class ScopedRuleSearch:
    def __init__(self) -> None:
        self.calls = []
        self.citation = Citation(
            chunk_id=uuid4(),
            document_id="synthetic-policy",
            document_title="Синтетический регламент Р-TEST",
            document_number="Р-TEST",
            version_id="policy-test-v1",
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 12, 1),
            section="3.1",
            page=None,
            excerpt="3.1. Агент передает отчет в течение 5 календарных дней.",
        )

    def search(self, text, profile, as_of, limit):
        self.calls.append((text, profile, as_of, limit))
        visible = (
            profile is Profile.SPECIALIST
            and self.citation.effective_from <= as_of
            and (
                self.citation.effective_to is None or as_of < self.citation.effective_to
            )
        )
        return SearchResult("exact", [self.citation] if visible else [])


@pytest.fixture
def contract_review_api(monkeypatch: pytest.MonkeyPatch):
    from ai_kuznica.api.routers import contract_review as router_module

    search = ScopedRuleSearch()
    contract = ExtractedContract(
        source_sha256="c" * 64,
        file_type="pdf",
        has_reliable_page_numbers=True,
        clauses=[
            ContractClause(
                source_id="contract:fixture:1",
                locator="стр. 2, фрагмент 1",
                text="Агент передает отчет в течение 5 календарных дней.",
            )
        ],
    )
    monkeypatch.setattr(
        router_module, "extract_contract_upload", lambda *args: contract
    )
    app = FastAPI()
    register_api_errors(app)
    app.include_router(
        create_contract_review_router(ReviewSessions(), search, ZoneInfo("UTC"))
    )
    with TestClient(app) as client:
        yield client, search
