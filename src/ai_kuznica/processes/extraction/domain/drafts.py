"""Strict, unapproved output contract for signing-matrix extraction."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

if TYPE_CHECKING:
    from ai_kuznica.processes.extraction.domain.tables import TableRowSource

T = TypeVar("T")
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class RowEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version_id: str = Field(min_length=1, max_length=100)
    page: int = Field(ge=1)
    table_number: int = Field(ge=1)
    row_number: int = Field(ge=1)
    header_quote: str = Field(min_length=1)
    row_quote: str = Field(min_length=1)


class ProposedValue(BaseModel, Generic[T]):
    model_config = ConfigDict(extra="forbid", strict=True)

    value: T | None
    confidence: float = Field(ge=0, le=1)
    evidence: RowEvidence | None

    @model_validator(mode="after")
    def validate_evidence_shape(self) -> "ProposedValue[T]":
        if self.value is None:
            if self.evidence is not None or self.confidence != 0:
                raise ValueError(
                    "missing values require zero confidence and no evidence"
                )
        elif self.evidence is None:
            raise ValueError("proposed values require source-row evidence")
        return self


class SigningRuleDraft(BaseModel):
    """A proposal for review; it is never an active signing rule."""

    model_config = ConfigDict(extra="forbid", strict=True)

    contract_type: ProposedValue[str]
    legal_entity: ProposedValue[str]
    currency: ProposedValue[Currency]
    role: ProposedValue[str]
    min_amount_inclusive: ProposedValue[Decimal]
    max_amount_inclusive: ProposedValue[Decimal]
    exception: ProposedValue[str]
    ambiguities: list[str]

    @model_validator(mode="after")
    def validate_amount_range(self) -> "SigningRuleDraft":
        minimum = self.min_amount_inclusive.value
        maximum = self.max_amount_inclusive.value
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("minimum amount exceeds maximum amount")
        return self


class UnmappedTableRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    evidence: RowEvidence
    reason: str = Field(min_length=1, max_length=1000)


class SigningMatrixDrafts(BaseModel):
    """Structured proposals and rows the extractor could not classify."""

    model_config = ConfigDict(extra="forbid", strict=True)

    rules: list[SigningRuleDraft]
    unmapped_rows: list[UnmappedTableRow]


def validate_source_evidence(
    drafts: SigningMatrixDrafts, source_rows: tuple["TableRowSource", ...]
) -> SigningMatrixDrafts:
    """Reject citations that do not exactly identify a parsed source row."""
    known = {
        (
            row.version_id,
            row.page,
            row.table_number,
            row.row_number,
            row.header_quote,
            row.row_quote,
        )
        for row in source_rows
    }

    def check(evidence: RowEvidence | None) -> None:
        if evidence is None:
            return
        identity = (
            evidence.version_id,
            evidence.page,
            evidence.table_number,
            evidence.row_number,
            evidence.header_quote,
            evidence.row_quote,
        )
        if identity not in known:
            raise ValueError(
                "signatory draft evidence does not match a source table row"
            )

    for rule in drafts.rules:
        for name in SigningRuleDraft.model_fields:
            value = getattr(rule, name)
            if isinstance(value, ProposedValue):
                check(value.evidence)
    for row in drafts.unmapped_rows:
        check(row.evidence)
    return drafts
