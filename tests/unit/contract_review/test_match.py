from datetime import date
from uuid import uuid4

import pytest

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.contract_review.application.match import review_contract
from ai_kuznica.contract_review.domain.source import ContractClause, ExtractedContract
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.retrieval.application.results import SearchResult

pytestmark = pytest.mark.unit


class FakeSearch:
    def __init__(self, excerpt: str | None, section: str = "3.1") -> None:
        self.excerpt = excerpt
        self.section = section

    def search(self, text, profile, as_of, limit):
        if self.excerpt is None:
            return SearchResult("exact", [])
        return SearchResult(
            "exact",
            [
                Citation(
                    chunk_id=uuid4(),
                    document_id="policy",
                    document_title="Синтетический регламент",
                    document_number="Р-TEST",
                    version_id="policy-test-v1",
                    effective_from=date(2026, 1, 1),
                    effective_to=None,
                    section=self.section,
                    page=None,
                    excerpt=self.excerpt,
                )
            ],
        )


def synthetic_contract(text: str) -> ExtractedContract:
    return ExtractedContract(
        source_sha256="a" * 64,
        file_type="docx",
        has_reliable_page_numbers=False,
        clauses=[
            ContractClause(source_id="contract:fixture:1", locator="п. 4.2", text=text)
        ],
    )


def test_exact_same_clause_is_compliant_with_both_citations():
    report = review_contract(
        synthetic_contract("Агент передает отчет в течение 5 календарных дней."),
        FakeSearch("3.1. Агент передает отчет в течение 5 календарных дней."),
        Profile.EMPLOYEE,
        date(2026, 11, 26),
    )

    finding = report.findings[0]
    assert finding.status.value == "compliant"
    assert finding.contract_evidence[0].locator == "п. 4.2"
    assert finding.policy_evidence[0].locator == "п. 3.1"


def test_matching_text_with_different_numbers_is_a_deviation():
    report = review_contract(
        synthetic_contract("Агент передает отчет в течение 10 календарных дней."),
        FakeSearch("3.1. Агент передает отчет в течение 5 календарных дней."),
        Profile.EMPLOYEE,
        date(2026, 11, 26),
    )

    finding = report.findings[0]
    assert finding.status.value == "deviation"
    assert finding.basis.value == "contradicts"
    assert finding.contract_evidence and finding.policy_evidence


def test_no_rule_candidate_is_not_verifiable_not_a_deviation():
    report = review_contract(
        synthetic_contract("Агент сохраняет документы заказчика."),
        FakeSearch(None),
        Profile.EMPLOYEE,
        date(2026, 11, 26),
    )

    finding = report.findings[0]
    assert finding.status.value == "not_verifiable"
    assert finding.basis.value == "missing_evidence"
    assert finding.policy_evidence == []


def test_related_but_nonmatching_rule_stays_ambiguous():
    report = review_contract(
        synthetic_contract("Агент направляет отчёт через личный кабинет."),
        FakeSearch("Заказчик проверяет документы в течение пяти дней."),
        Profile.EMPLOYEE,
        date(2026, 11, 26),
    )

    finding = report.findings[0]
    assert finding.status.value == "not_verifiable"
    assert finding.basis.value == "ambiguous"
    assert finding.policy_evidence
    assert "не доказывает нарушение" in (finding.limitation or "")
