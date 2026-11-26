from pathlib import Path

from ai_kuznica.documents.adapters.filesystem.sources import (
    read_markdown,
    read_source,
    source_fingerprint,
)
from ai_kuznica.ingestion.parsers.docling import ParsedPage, parse_docling


class PublishedSourceError(ValueError):
    pass


def load_verified_pages(
    source_path: str,
    source_sha256: str,
    files_root: Path,
) -> tuple[ParsedPage, ...]:
    root = files_root.resolve()
    path = (root / source_path).resolve()
    if not path.is_relative_to(root):
        raise PublishedSourceError("Published source path is outside the document root")

    raw = read_markdown(path) if path.suffix.lower() == ".md" else read_source(path)
    if source_fingerprint(raw, path) != source_sha256:
        raise PublishedSourceError("Published source fingerprint no longer matches")
    if path.suffix.lower() == ".md":
        try:
            text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            raise PublishedSourceError(
                "Published Markdown source is not valid UTF-8"
            ) from None
        pages = (ParsedPage(1, text),)
    else:
        pages = parse_docling(path)
    if source_fingerprint(read_source(path), path) != source_sha256:
        raise PublishedSourceError("Published source changed while being parsed")
    return pages
