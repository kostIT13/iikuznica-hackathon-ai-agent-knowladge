from pathlib import Path
from zipfile import ZipFile

import pytest

from ai_kuznica.documents.adapters.filesystem.sources import source_fingerprint
from ai_kuznica.documents.adapters.postgres.publication import _chunk_rows
from ai_kuznica.documents.domain.chunks import PublishedCitation, page_chunk_id
from ai_kuznica.ingestion.manifest.prepare import prepare_manifest
from ai_kuznica.ingestion.parsers.docling import (
    MAX_SOURCE_BYTES,
    MAX_SOURCE_PAGES,
    ParsedPage,
    parse_docling,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "ingestion"


def test_fixture_corpus_contains_docx_text_pdf_and_image_only_scan() -> None:
    with ZipFile(FIXTURES / "documents/sample-policy.docx") as document:
        xml = document.read("word/document.xml").decode("utf-8")
    text_pdf = (FIXTURES / "documents/sample-text.pdf").read_bytes()
    scan_pdf = (FIXTURES / "documents/sample-scan.pdf").read_bytes()

    assert "Пункт 1. Проверка проекта" in xml
    assert "Срок" in xml
    assert b"(SYNTHETIC POLICY - PAGE ONE)" in text_pdf
    assert b"/Subtype /Image" in scan_pdf
    assert b"BT " not in scan_pdf


class FakeDocument:
    pages = {3: object(), 1: object(), 2: object()}

    def export_to_markdown(self, *, page_no: int | None = None) -> str:
        return {1: " First page ", 2: "  ", 3: "Third page"}.get(page_no, "Full export")


class FakeResult:
    status = "success"
    document = FakeDocument()


class FakeConverter:
    def __init__(self, status: str = "success") -> None:
        self.status = status
        self.call = None

    def convert(self, source: Path, *, max_num_pages: int, max_file_size: int):
        self.call = (source, max_num_pages, max_file_size)
        result = FakeResult()
        result.status = self.status
        return result


@pytest.mark.parametrize("suffix", [".docx", ".pdf"])
def test_parser_passes_limits_and_returns_nonempty_pages_in_source_order(
    tmp_path: Path, suffix: str
) -> None:
    source = tmp_path / f"sample{suffix}"
    source.write_bytes(b"synthetic source")
    converter = FakeConverter()

    pages = parse_docling(source, converter)

    assert pages == (ParsedPage(1, "First page"), ParsedPage(3, "Third page"))
    assert converter.call == (source, MAX_SOURCE_PAGES, MAX_SOURCE_BYTES)


def test_parser_rejects_partial_docling_conversion(tmp_path: Path) -> None:
    source = tmp_path / "sample.pdf"
    source.write_bytes(b"synthetic source")

    with pytest.raises(ValueError, match="conversion was incomplete: partial_success"):
        parse_docling(source, FakeConverter("partial_success"))


def test_parser_rejects_unsupported_or_oversized_input(tmp_path: Path) -> None:
    unsupported = tmp_path / "sample.txt"
    unsupported.write_bytes(b"source")
    with pytest.raises(ValueError, match="Unsupported document format"):
        parse_docling(unsupported, FakeConverter())

    oversized = tmp_path / "oversized.pdf"
    with oversized.open("wb") as source:
        source.truncate(MAX_SOURCE_BYTES + 1)
    with pytest.raises(ValueError, match="25 MB"):
        parse_docling(oversized, FakeConverter())


def test_multiformat_manifest_preserves_page_locators_and_original_fingerprints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = (ParsedPage(2, "Синтетический текст страницы 2"),)
    monkeypatch.setattr(
        "ai_kuznica.ingestion.manifest.prepare.parse_docling", lambda _path: pages
    )

    documents, processes = prepare_manifest(FIXTURES / "manifest.yaml", FIXTURES)

    assert processes == []
    for document in documents:
        version = document.versions[0]
        section = version.sections[0]
        assert section.number is None
        assert section.page == 2
        assert version.source_sha256 == source_fingerprint(
            (FIXTURES / version.source_path).read_bytes(),
            FIXTURES / version.source_path,
        )
        citation = PublishedCitation(
            version.id, None, page_chunk_id(version.id, 2), page=2
        )
        row = _chunk_rows(document, version, [citation])[0]
        assert row["page"] == 2
        assert row["section"] is None
