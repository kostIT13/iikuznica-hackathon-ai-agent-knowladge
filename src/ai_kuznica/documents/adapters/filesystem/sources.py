from hashlib import sha256
from pathlib import Path

MAX_MARKDOWN_BYTES = 1_000_000


def read_markdown(path: Path) -> bytes:
    with path.open("rb") as source:
        content = source.read(MAX_MARKDOWN_BYTES + 1)
    if len(content) > MAX_MARKDOWN_BYTES:
        raise ValueError("Markdown source exceeds 1 MB")
    return content


def markdown_fingerprint(content: bytes) -> str:
    normalized = content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return sha256(normalized).hexdigest()
