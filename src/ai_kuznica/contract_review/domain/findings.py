"""Strict finding and evidence contracts for contract review."""

import re
import unicodedata
from datetime import date
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FindingStatus(StrEnum):
    COMPLIANT = "compliant"
    DEVIATION = "deviation"
    NOT_VERIFIABLE = "not_verifiable"


class AssessmentBasis(StrEnum):
    CONSISTENT = "consistent"
    CONTRADICTS = "contradicts"
    AMBIGUOUS = "ambiguous"
    MISSING_EVIDENCE = "missing_evidence"


class ContractEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: str = Field(min_length=1, max_length=100)
    locator: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1, max_length=6000)


class PolicyEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version_id: str = Field(min_length=1, max_length=100)
    chunk_id: UUID
    locator: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1, max_length=6000)


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    finding_id: UUID
    requirement: str = Field(min_length=1, max_length=1000)
    status: FindingStatus
    basis: AssessmentBasis
    explanation: str = Field(min_length=1, max_length=2000)
    contract_evidence: list[ContractEvidence] = Field(max_length=4)
    policy_evidence: list[PolicyEvidence] = Field(max_length=4)
    limitation: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_basis_and_evidence(self) -> "Finding":
        expected = {
            FindingStatus.COMPLIANT: AssessmentBasis.CONSISTENT,
            FindingStatus.DEVIATION: AssessmentBasis.CONTRADICTS,
        }
        if self.status in expected:
            if self.basis != expected[self.status]:
                raise ValueError("status and assessment basis are inconsistent")
            if not self.contract_evidence or not self.policy_evidence:
                raise ValueError(
                    "a conclusive finding requires contract and policy evidence"
                )
            if self.limitation:
                raise ValueError("conclusive findings cannot carry a limitation")
        elif self.basis not in (
            AssessmentBasis.AMBIGUOUS,
            AssessmentBasis.MISSING_EVIDENCE,
        ):
            raise ValueError("not_verifiable requires an ambiguity or missing evidence")
        elif not self.limitation:
            raise ValueError("not_verifiable requires a limitation")
        return self


class ReviewReport(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    review_id: UUID
    as_of: date
    contract_name: str = Field(min_length=1, max_length=250)
    findings: list[Finding] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def finding_ids_are_unique(self) -> "ReviewReport":
        ids = [finding.finding_id for finding in self.findings]
        if len(ids) != len(set(ids)):
            raise ValueError("finding IDs must be unique within a report")
        return self


def validate_report_evidence(
    report: ReviewReport,
    *,
    contract_sources: dict[str, str],
    policy_sources: dict[UUID, str],
) -> ReviewReport:
    """Require every quoted passage to be present in its identified source."""
    for finding in report.findings:
        for evidence in finding.contract_evidence:
            source = contract_sources.get(evidence.source_id)
            if source is None or not _quote_is_present(evidence.quote, source):
                raise ValueError("contract evidence does not match its source")
        for evidence in finding.policy_evidence:
            source = policy_sources.get(evidence.chunk_id)
            if source is None or not _quote_is_present(evidence.quote, source):
                raise ValueError("policy evidence does not match its source")
    return report


def _quote_is_present(quote: str, source: str) -> bool:
    def normalize(value: str) -> str:
        value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
        return " ".join(re.sub(r"[^\w]+", " ", value).split())

    normalized_quote = normalize(quote)
    return bool(normalized_quote) and normalized_quote in normalize(source)
