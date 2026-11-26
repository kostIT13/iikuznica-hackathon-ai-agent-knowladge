from datetime import date
from typing import Annotated, Literal, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

T = TypeVar("T")
DocumentStatus = Literal["draft", "active", "archived", "cancelled"]


def _parse_iso_date(value: object) -> object:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("date must use YYYY-MM-DD format")
        return parsed
    return value


IsoDate = Annotated[date, BeforeValidator(_parse_iso_date)]


class FieldCandidate[T](BaseModel):
    """One unapproved value with source evidence from the original document."""

    model_config = ConfigDict(extra="forbid", strict=True)

    value: T | None
    confidence: float = Field(ge=0, le=1)
    evidence_quote: str | None
    page: int | None = Field(ge=1)

    @model_validator(mode="after")
    def validate_evidence_shape(self) -> "FieldCandidate[T]":
        has_evidence = self.evidence_quote is not None and self.page is not None
        if self.value is None:
            if self.evidence_quote is not None or self.page is not None:
                raise ValueError("missing values cannot have evidence")
            if self.confidence != 0:
                raise ValueError("missing values must have zero confidence")
        elif not has_evidence or not self.evidence_quote.strip():
            raise ValueError("proposed values require a quote and page locator")
        return self


class DocumentMetadataDraft(BaseModel):
    """LLM output contract; these fields are proposals, never publication data."""

    model_config = ConfigDict(extra="forbid", strict=True)

    document_type: FieldCandidate[str]
    document_number: FieldCandidate[str]
    effective_from: FieldCandidate[IsoDate]
    effective_to: FieldCandidate[IsoDate]
    status: FieldCandidate[DocumentStatus]
    replaces: FieldCandidate[str]


def validate_evidence_pages(
    draft: DocumentMetadataDraft, pages: tuple[tuple[int, str], ...]
) -> DocumentMetadataDraft:
    """Reject page/quote combinations not present in the parsed source text."""
    page_text = {number: _normalize(text) for number, text in pages}
    for field_name in DocumentMetadataDraft.model_fields:
        candidate = getattr(draft, field_name)
        if candidate.value is None:
            continue
        source_text = page_text.get(candidate.page)
        if (
            source_text is None
            or _normalize(candidate.evidence_quote or "") not in source_text
        ):
            raise ValueError(
                f"metadata evidence does not match source page: {field_name}"
            )
    return draft


def _normalize(value: str) -> str:
    return " ".join(value.split()).casefold()
