"""Local, temporary DOCX/PDF extraction for contract-review previews."""

import hashlib
import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from ai_kuznica.contract_review.domain.source import ContractClause, ExtractedContract
from ai_kuznica.documents.adapters.filesystem.sources import MAX_SOURCE_BYTES
from ai_kuznica.ingestion.chunking.markdown import chunk_section
from ai_kuznica.ingestion.normalization.numbered_sections import (
    extract_numbered_sections,
)
from ai_kuznica.ingestion.parsers.docling import (
    Converter,
    parse_docling,
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"
_ALLOWED_MIME = {
    ".docx": {DOCX_MIME, "application/octet-stream"},
    ".pdf": {PDF_MIME, "application/octet-stream"},
}
MAX_DOCX_ENTRIES = 5000
MAX_DOCX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_COMPRESSION_RATIO = 500
MAX_EXCERPT_CHARACTERS = 1400
MAX_CONTRACT_CLAUSES = 5000
MAX_EXTRACTED_CHARACTERS = 1_000_000


def extract_contract_upload(
    filename: str,
    content_type: str | None,
    payload: bytes,
    *,
    converter: Converter | None = None,
) -> ExtractedContract:
    """Validate, parse locally, return evidence excerpts, and delete the temp file."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in _ALLOWED_MIME:
        raise ValueError("Only DOCX and PDF files are supported")
    if len(payload) == 0 or len(payload) > MAX_SOURCE_BYTES:
        raise ValueError("The upload must be between 1 byte and 25 MB")
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime not in _ALLOWED_MIME[suffix]:
        raise ValueError("The declared media type does not match the file type")
    _validate_container(suffix, payload)
    digest = hashlib.sha256(payload).hexdigest()

    with TemporaryDirectory(prefix="kuznica-contract-review-") as temporary:
        source = Path(temporary) / f"upload{suffix}"
        source.write_bytes(payload)
        pages = parse_docling(source, converter)
    clauses = _build_clauses(pages, digest, suffix == ".pdf")
    return ExtractedContract(
        source_sha256=digest,
        file_type=suffix[1:],
        has_reliable_page_numbers=suffix == ".pdf",
        clauses=clauses,
    )


def _validate_container(suffix: str, payload: bytes) -> None:
    if suffix == ".pdf":
        if payload[:1024].find(b"%PDF-") < 0:
            raise ValueError("The file does not have a valid PDF header")
        return
    try:
        with ZipFile(BytesIO(payload)) as archive:
            entries = archive.infolist()
    except (BadZipFile, OSError):
        raise ValueError("The DOCX package is invalid") from None
    names = {entry.filename for entry in entries}
    if (
        len(entries) > MAX_DOCX_ENTRIES
        or len(names) != len(entries)
        or "[Content_Types].xml" not in names
        or "word/document.xml" not in names
    ):
        raise ValueError("The DOCX package is incomplete or contains too many entries")
    total_size = 0
    for entry in entries:
        if (
            entry.flag_bits & 0x1
            or ".." in Path(entry.filename).parts
            or entry.filename.startswith(("/", "\\"))
        ):
            raise ValueError("The DOCX package contains an unsafe entry")
        total_size += entry.file_size
        if entry.file_size and (
            not entry.compress_size
            or entry.file_size / entry.compress_size > MAX_COMPRESSION_RATIO
        ):
            raise ValueError("The DOCX package compression ratio is too high")
        if entry.filename.endswith(".rels") and entry.file_size <= 2 * 1024 * 1024:
            relationships = archive.read(entry).upper().replace(b" ", b"")
            if b'TARGETMODE="EXTERNAL"' in relationships:
                raise ValueError("The DOCX package contains external relationships")
    if total_size > MAX_DOCX_UNCOMPRESSED_BYTES:
        raise ValueError("The DOCX package expands beyond the permitted size")


def _build_clauses(pages, digest: str, reliable_pages: bool) -> list[ContractClause]:
    clauses: list[ContractClause] = []
    section_occurrences: dict[str, int] = {}
    ordinal = 0
    extracted_characters = 0

    def append_clause(locator: str, text: str) -> None:
        nonlocal ordinal, extracted_characters
        ordinal += 1
        extracted_characters += len(text)
        if ordinal > MAX_CONTRACT_CLAUSES:
            raise ValueError("The upload contains too many extractable passages")
        if extracted_characters > MAX_EXTRACTED_CHARACTERS:
            raise ValueError("The extracted text exceeds the 1 MB response limit")
        clauses.append(_clause(digest, ordinal, locator, text))

    for page in pages:
        sections = extract_numbered_sections(page.text)
        if sections:
            for section in sections:
                section_occurrences[section.number] = (
                    section_occurrences.get(section.number, 0) + 1
                )
                fragments = _fragments(section.text)
                for fragment_index, fragment in enumerate(fragments, start=1):
                    locator = f"п. {section.number}"
                    if section_occurrences[section.number] > 1:
                        locator += f", повтор {section_occurrences[section.number]}"
                    if len(fragments) > 1:
                        locator += f", фрагмент {fragment_index}"
                    if reliable_pages:
                        locator += f", стр. {page.number}"
                    append_clause(locator, fragment)
        else:
            paragraphs = [
                part.strip() for part in re.split(r"\n\s*\n", page.text) if part.strip()
            ]
            if not paragraphs and page.text.strip():
                paragraphs = [page.text.strip()]
            for paragraph in paragraphs:
                for fragment_index, fragment in enumerate(
                    _fragments(paragraph), start=1
                ):
                    if reliable_pages:
                        locator = f"стр. {page.number}, фрагмент {fragment_index}"
                    else:
                        locator = f"фрагмент {ordinal + 1} (страница не подтверждена)"
                    append_clause(locator, fragment)
    if not clauses:
        raise ValueError("The document contains no readable passages")
    return clauses


def _fragments(text: str) -> tuple[str, ...]:
    if len(text) <= MAX_EXCERPT_CHARACTERS:
        return (text,)
    chunks = chunk_section(text, MAX_EXCERPT_CHARACTERS)
    return tuple(chunk.excerpt.strip() for chunk in chunks if chunk.excerpt.strip())


def _clause(digest: str, ordinal: int, locator: str, text: str) -> ContractClause:
    if len(text) > 6000:
        raise ValueError("An extracted passage exceeds the evidence limit")
    return ContractClause(
        source_id=f"contract:{digest[:24]}:{ordinal}",
        locator=locator,
        text=text,
    )
