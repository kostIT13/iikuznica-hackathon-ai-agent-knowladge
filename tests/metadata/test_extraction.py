import json

import pytest

from ai_kuznica.ingestion.parsers.docling import ParsedPage
from ai_kuznica.metadata.domain.candidates import (
    DocumentMetadataDraft,
    FieldCandidate,
    validate_evidence_pages,
)
from ai_kuznica.metadata.extraction.service import (
    MAX_METADATA_PAGES,
    MAX_METADATA_TEXT_CHARS,
    serialize_extraction_input,
)


def _draft() -> dict:
    return {
        "document_type": _field("Приказ", "Приказ", 1),
        "document_number": _field("7", "Приказ № 7", 1),
        "effective_from": _field("2026-01-01", "вступает в силу с 01.01.2026", 1),
        "effective_to": _empty(),
        "status": _empty(),
        "replaces": _field("Приказ № 3", "взамен приказа № 3", 2),
    }


def _field(value: str, quote: str, page: int) -> dict:
    return {
        "value": value,
        "confidence": 0.91,
        "evidence_quote": quote,
        "page": page,
    }


def _empty() -> dict:
    return {"value": None, "confidence": 0, "evidence_quote": None, "page": None}


def test_metadata_evidence_must_match_the_named_page() -> None:
    draft = DocumentMetadataDraft.model_validate_json(json.dumps(_draft()))

    validate_evidence_pages(
        draft,
        (
            (1, "Приказ № 7. Вступает в силу с 01.01.2026."),
            (2, "Признать утратившим силу. Взамен приказа № 3."),
        ),
    )

    with pytest.raises(ValueError, match="does not match source page: document_number"):
        validate_evidence_pages(draft, ((1, "Приказ № 8."), (2, "Взамен приказа № 3.")))


def test_missing_value_cannot_claim_confidence_or_evidence() -> None:
    with pytest.raises(ValueError, match="zero confidence"):
        FieldCandidate[str](value=None, confidence=0.5, evidence_quote=None, page=None)
    with pytest.raises(ValueError, match="require a quote and page"):
        FieldCandidate[str](value="№ 7", confidence=0.9, evidence_quote=None, page=None)


def test_output_schema_marks_nullable_evidence_fields_as_required() -> None:
    schema = DocumentMetadataDraft.model_json_schema()
    for candidate_schema in schema["$defs"].values():
        assert set(candidate_schema["required"]) == {
            "value",
            "confidence",
            "evidence_quote",
            "page",
        }


def test_extraction_input_keeps_page_locators_and_utf8_text() -> None:
    pages = (
        ParsedPage(1, "Приказ № 7. Вступает в силу с 01.01.2026."),
        ParsedPage(2, "Признать утратившим силу. Взамен приказа № 3."),
    )

    assert json.loads(serialize_extraction_input(pages)) == {
        "pages": [
            {"page": 1, "text": "Приказ № 7. Вступает в силу с 01.01.2026."},
            {"page": 2, "text": "Признать утратившим силу. Взамен приказа № 3."},
        ]
    }


@pytest.mark.parametrize(
    ("pages", "message"),
    [
        ((), "accepts 1-40 pages"),
        (
            tuple(ParsedPage(i + 1, "x") for i in range(MAX_METADATA_PAGES + 1)),
            "accepts 1-40 pages",
        ),
        ((ParsedPage(1, "x" * (MAX_METADATA_TEXT_CHARS + 1)),), "exceeds"),
    ],
)
def test_extraction_enforces_document_size_and_page_limits(pages, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        serialize_extraction_input(pages)
