"""Docling adapter for page-aware DOCX and PDF text extraction."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ai_kuznica.documents.adapters.filesystem.sources import MAX_SOURCE_BYTES

MAX_SOURCE_PAGES = 200


class PageDocument(Protocol):
    pages: dict[int, object]

    def export_to_markdown(self, *, page_no: int | None = None) -> str: ...


class ConversionResult(Protocol):
    document: PageDocument
    status: str


class Converter(Protocol):
    def convert(
        self, source: Path, *, max_num_pages: int, max_file_size: int
    ) -> ConversionResult: ...


@dataclass(frozen=True)
class ParsedPage:
    number: int
    text: str


def parse_docling(
    path: Path, converter: Converter | None = None
) -> tuple[ParsedPage, ...]:
    if path.suffix.lower() not in {".docx", ".pdf"}:
        raise ValueError(f"Unsupported document format: {path.suffix}")
    try:
        size = path.stat().st_size
    except OSError:
        raise ValueError("Cannot read document source") from None
    if size == 0 or size > MAX_SOURCE_BYTES:
        raise ValueError("DOCX and PDF sources must be between 1 byte and 25 MB")

    if converter is None:
        converter = _create_converter()
    try:
        result = converter.convert(
            path,
            max_num_pages=MAX_SOURCE_PAGES,
            max_file_size=MAX_SOURCE_BYTES,
        )
    except Exception as error:
        raise ValueError(
            f"Document conversion failed: {type(error).__name__}"
        ) from None

    status = getattr(result.status, "value", result.status)
    if status != "success":
        raise ValueError(f"Document conversion was incomplete: {status}")

    document = result.document
    page_numbers = sorted(document.pages) or [1]
    pages = []
    for number in page_numbers:
        text = document.export_to_markdown(page_no=number).strip()
        if text:
            pages.append(ParsedPage(number, text))
    if not pages:
        text = document.export_to_markdown().strip()
        if text:
            pages.append(ParsedPage(1, text))
    if not pages:
        raise ValueError("Document conversion produced no readable text")
    return tuple(pages)


def _create_converter() -> Converter:
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (
            ConvertPipelineOptions,
            OcrMode,
            PdfPipelineOptions,
            RapidOcrOptions,
        )
        from docling.document_converter import (
            DocumentConverter,
            PdfFormatOption,
            WordFormatOption,
        )
    except ImportError:
        raise ValueError(
            "DOCX/PDF import requires the 'document-parsing' optional dependencies"
        ) from None

    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX],
        format_options={
            InputFormat.DOCX: WordFormatOption(
                pipeline_options=ConvertPipelineOptions(document_timeout=120)
            ),
            InputFormat.PDF: PdfFormatOption(
                pipeline_options=PdfPipelineOptions(
                    do_ocr=True,
                    ocr_options=RapidOcrOptions(
                        mode=OcrMode.FULL_PAGE,
                        lang=["cyrillic"],
                    ),
                    do_table_structure=True,
                    document_timeout=120,
                )
            ),
        },
    )
