from hashlib import sha256
from pathlib import Path

MAX_MARKDOWN_BYTES = 1_000_000
MAX_SOURCE_BYTES = 25 * 1024 * 1024


def read_markdown(path: Path) -> bytes:
    with path.open("rb") as source:
        content = source.read(MAX_MARKDOWN_BYTES + 1)
    if len(content) > MAX_MARKDOWN_BYTES:
        raise ValueError("Markdown source exceeds 1 MB")
    return content


def read_source(path: Path) -> bytes:
    with path.open("rb") as source:
        content = source.read(MAX_SOURCE_BYTES + 1)
    if len(content) > MAX_SOURCE_BYTES:
        raise ValueError("Document source exceeds 25 MB")
    return content


def markdown_fingerprint(content: bytes) -> str:
    normalized = content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return sha256(normalized).hexdigest()


def source_fingerprint(content: bytes, path: Path) -> str:
    if path.suffix.lower() == ".md":
        return markdown_fingerprint(content)
    return sha256(content).hexdigest()
