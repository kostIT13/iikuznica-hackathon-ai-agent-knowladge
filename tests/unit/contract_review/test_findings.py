import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from ai_kuznica.contract_review.domain.findings import (
    Finding,
    ReviewReport,
    validate_report_evidence,
)

FIXTURE = (
    Path(__file__).parents[2] / "fixtures" / "contract_review" / "synthetic-review.json"
)
pytestmark = pytest.mark.unit


def test_synthetic_report_covers_conclusive_and_unverifiable_findings():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report = ReviewReport.model_validate_json(json.dumps(data["review"]))
    policy_sources = {UUID(key): value for key, value in data["policy_sources"].items()}

    validated = validate_report_evidence(
        report,
        contract_sources=data["contract_sources"],
        policy_sources=policy_sources,
    )

    assert [item.status.value for item in validated.findings] == [
        "compliant",
        "deviation",
        "not_verifiable",
    ]


def test_conclusive_finding_requires_both_sides_of_evidence():
    with pytest.raises(ValidationError, match="contract and policy evidence"):
        Finding.model_validate_json(
            json.dumps(
                {
                    "finding_id": "2ca7ab25-25e6-4cef-9f8e-762af24c39ba",
                    "requirement": "Срок предоставления отчёта.",
                    "status": "compliant",
                    "basis": "consistent",
                    "explanation": "Совпадает.",
                    "contract_evidence": [],
                    "policy_evidence": [],
                }
            )
        )


def test_evidence_quote_must_be_present_in_its_source():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report = ReviewReport.model_validate_json(json.dumps(data["review"]))
    policy_sources = {UUID(key): value for key, value in data["policy_sources"].items()}

    with pytest.raises(ValueError, match="contract evidence does not match"):
        validate_report_evidence(
            report,
            contract_sources={"contract-test:clause-4": "другой текст"},
            policy_sources=policy_sources,
        )
