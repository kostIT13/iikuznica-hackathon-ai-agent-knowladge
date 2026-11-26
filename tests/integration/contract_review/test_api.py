from datetime import date

import pytest

from ai_kuznica.access.domain.models import Profile


@pytest.mark.integration
def test_analyze_returns_grounded_report_and_uses_profile_date_and_no_store(
    contract_review_api,
):
    client, search = contract_review_api
    response = client.post(
        "/api/v1/contract-review/analyze",
        content=b"%PDF-1.7 synthetic contract",
        headers={
            "Authorization": "Bearer specialist-token",
            "Content-Type": "application/pdf",
            "X-Review-As-Of": "2026-11-27",
        },
    )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "as_of=2026-11-27" not in str(response.request.url)
    assert response.json()["findings"][0]["status"] == "compliant"
    assert (
        response.json()["findings"][0]["contract_evidence"][0]["locator"]
        == "стр. 2, фрагмент 1"
    )
    assert (
        response.json()["findings"][0]["policy_evidence"][0]["version_id"]
        == "policy-test-v1"
    )
    assert search.calls == [
        (
            "Агент передает отчет в течение 5 календарных дней.",
            Profile.SPECIALIST,
            date(2026, 11, 27),
            4,
        )
    ]


@pytest.mark.integration
def test_analyze_does_not_leak_rule_outside_acl_or_effective_date(contract_review_api):
    client, _ = contract_review_api
    headers = {
        "Content-Type": "application/pdf",
        "X-Review-As-Of": "2026-11-27",
    }
    employee = client.post(
        "/api/v1/contract-review/analyze",
        content=b"%PDF-1.7 synthetic contract",
        headers={**headers, "Authorization": "Bearer employee-token"},
    )
    expired_rule = client.post(
        "/api/v1/contract-review/analyze",
        content=b"%PDF-1.7 synthetic contract",
        headers={
            **headers,
            "Authorization": "Bearer specialist-token",
            "X-Review-As-Of": "2026-12-01",
        },
    )

    for response in (employee, expired_rule):
        finding = response.json()["findings"][0]
        assert response.status_code == 200
        assert finding["status"] == "not_verifiable"
        assert finding["policy_evidence"] == []
        assert "Р-TEST" not in response.text


@pytest.mark.integration
def test_analyze_requires_an_authenticated_session(contract_review_api):
    client, _ = contract_review_api
    response = client.post(
        "/api/v1/contract-review/analyze",
        content=b"%PDF-1.7 synthetic contract",
        headers={
            "Content-Type": "application/pdf",
            "X-Review-As-Of": "2026-11-27",
        },
    )

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"
