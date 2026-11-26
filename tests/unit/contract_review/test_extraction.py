import hashlib
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from ai_kuznica.contract_review.adapters.docling import (
    DOCX_MIME,
    PDF_MIME,
    extract_contract_upload,
)

pytestmark = pytest.mark.unit


class FakeDocument:
    def __init__(self, pages: dict[int, str]) -> None:
        self.pages = {number: object() for number in pages}
        self._pages = pages

    def export_to_markdown(self, *, page_no: int | None = None) -> str:
        return self._pages.get(page_no, "")


class FakeResult:
    status = "success"

    def __init__(self, pages: dict[int, str]) -> None:
        self.document = FakeDocument(pages)


class FakeConverter:
    def __init__(self, pages: dict[int, str]) -> None:
        self.pages = pages
        self.path: Path | None = None

    def convert(self, source: Path, *, max_num_pages: int, max_file_size: int):
        self.path = source
        assert max_num_pages == 200
        assert max_file_size == 25 * 1024 * 1024
        return FakeResult(self.pages)


def docx_package() -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
    return buffer.getvalue()


def test_docx_extraction_keeps_numbered_locators_and_deletes_temp_file():
    converter = FakeConverter(
        {1: "1. Общие условия\nТекст первого пункта.\n2. Сроки\nСрок равен пяти дням."}
    )
    payload = docx_package()

    extracted = extract_contract_upload(
        "draft.docx", DOCX_MIME, payload, converter=converter
    )

    assert extracted.file_type == "docx"
    assert extracted.has_reliable_page_numbers is False
    assert extracted.source_sha256 == hashlib.sha256(payload).hexdigest()
    assert [item.locator for item in extracted.clauses] == ["п. 1", "п. 2"]
    assert "Срок равен пяти дням" in extracted.clauses[1].text
    assert converter.path is not None and not converter.path.exists()


def test_pdf_extraction_keeps_physical_page_locator():
    converter = FakeConverter({7: "1. Сроки\nСрок равен пяти дням."})

    extracted = extract_contract_upload(
        "draft.pdf", PDF_MIME, b"%PDF-1.7 synthetic fixture", converter=converter
    )

    assert extracted.has_reliable_page_numbers is True
    assert extracted.clauses[0].locator.startswith("стр. 7")


@pytest.mark.parametrize(
    ("filename", "content_type", "payload", "message"),
    [
        ("draft.docx", PDF_MIME, docx_package(), "media type"),
        ("draft.pdf", PDF_MIME, b"not a PDF", "PDF header"),
        ("draft.docx", DOCX_MIME, b"not a ZIP", "DOCX package"),
        ("draft.txt", "text/plain", b"text", "Only DOCX and PDF"),
    ],
)
def test_upload_format_and_container_are_validated(
    filename: str, content_type: str, payload: bytes, message: str
):
    with pytest.raises(ValueError, match=message):
        extract_contract_upload(
            filename, content_type, payload, converter=FakeConverter({})
        )
