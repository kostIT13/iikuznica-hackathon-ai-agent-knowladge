"""Markdown-aware child chunking for sections that exceed a retrieval window."""

import re
from dataclasses import dataclass

from ai_kuznica.documents.domain.chunks import SectionChunk

MAX_CHUNK_CHARACTERS = 1400
HEADING = re.compile(r"^#{3,6}[ \t]+(.+?)\s*#*\s*$")
TABLE_SEPARATOR = re.compile(
    r"^\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?$|^\|?\s*:?-{3,}:?\s*\|?$"
)
LIST_ITEM = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?…])(\s+)")


@dataclass(frozen=True)
class _Block:
    text: str
    subsection: str | None
    table: bool = False
    table_number: int | None = None


def chunk_section(
    text: str, max_characters: int = MAX_CHUNK_CHARACTERS
) -> tuple[SectionChunk, ...]:
    """Create precise child excerpts; table chunks always repeat their header."""
    if max_characters < 100:
        raise ValueError("max_characters must be at least 100")
    if len(text) <= max_characters:
        return ()

    blocks = _parse_blocks(text)
    output: list[SectionChunk] = []
    pending: list[str] = []
    pending_subsection: str | None = None
    pending_size = 0

    def flush() -> None:
        nonlocal pending, pending_subsection, pending_size
        if pending:
            output.append(
                SectionChunk(
                    excerpt="\n\n".join(pending), subsection=pending_subsection
                )
            )
        pending = []
        pending_subsection = None
        pending_size = 0

    for block in blocks:
        if block.table:
            flush()
            output.extend(_chunk_table(block, max_characters))
            continue

        for piece in _split_text(block.text, max_characters):
            if pending and (
                pending_subsection != block.subsection
                or pending_size + 2 + len(piece) > max_characters
            ):
                flush()
            if not pending:
                pending_subsection = block.subsection
            pending.append(piece)
            pending_size += len(piece) + (2 if len(pending) > 1 else 0)
    flush()

    return tuple(
        SectionChunk(
            excerpt=chunk.excerpt,
            subsection=chunk.subsection,
            table_rows=chunk.table_rows,
        )
        for chunk in output
    )


def _parse_blocks(text: str) -> list[_Block]:
    lines = text.splitlines()
    blocks: list[_Block] = []
    subsection_path: list[str] = []
    paragraph: list[str] = []
    table_number = 0
    index = 0

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(
                _Block(
                    "\n".join(paragraph).strip(), " / ".join(subsection_path) or None
                )
            )
            paragraph.clear()

    while index < len(lines):
        line = lines[index]
        heading = HEADING.match(line)
        if heading:
            flush_paragraph()
            level = len(line) - len(line.lstrip("#"))
            subsection_path = subsection_path[: max(0, level - 3)]
            subsection_path.append(heading.group(1).strip())
            index += 1
            continue

        if line.lstrip().startswith("|"):
            flush_paragraph()
            table_lines = [line]
            index += 1
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                table_lines.append(lines[index])
                index += 1
            if len(table_lines) >= 2 and TABLE_SEPARATOR.match(table_lines[1].strip()):
                table_number += 1
                blocks.append(
                    _Block(
                        "\n".join(table_lines),
                        " / ".join(subsection_path) or None,
                        table=True,
                        table_number=table_number,
                    )
                )
            else:
                paragraph.extend(table_lines)
            continue

        if LIST_ITEM.match(line):
            flush_paragraph()
            blocks.append(_Block(line.strip(), " / ".join(subsection_path) or None))
            index += 1
            continue

        if not line.strip():
            flush_paragraph()
        else:
            paragraph.append(line.rstrip())
        index += 1
    flush_paragraph()
    return blocks


def _split_text(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    result: list[str] = []
    current = ""
    parts = SENTENCE_BOUNDARY.split(text)
    sentences = [
        parts[index] + (parts[index + 1] if index + 1 < len(parts) else "")
        for index in range(0, len(parts), 2)
    ]
    for sentence in sentences:
        if len(sentence) > limit:
            if current:
                result.append(current)
                current = ""
            result.extend(_split_words(sentence, limit))
            continue
        candidate = current + sentence
        if current and len(candidate) > limit:
            result.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        result.append(current)
    return result


def _split_words(text: str, limit: int) -> list[str]:
    words = re.findall(r"\s*\S+\s*", text)
    result: list[str] = []
    current = ""
    for word in words:
        if len(word) > limit:
            if current:
                result.append(current)
                current = ""
            result.extend(
                word[index : index + limit] for index in range(0, len(word), limit)
            )
            continue
        if current and len(current) + len(word) > limit:
            result.append(current)
            current = word
        else:
            current += word
    if current:
        result.append(current)
    return result


def _chunk_table(block: _Block, limit: int) -> list[SectionChunk]:
    lines = block.text.splitlines()
    header, separator, *rows = lines
    repeated_header = f"{header}\n{separator}"
    result: list[SectionChunk] = []
    current: list[str] = []
    row_start = 1
    size = len(repeated_header)

    def flush(row_end: int) -> None:
        nonlocal current, row_start, size
        if current:
            result.append(
                SectionChunk(
                    excerpt=f"{repeated_header}\n" + "\n".join(current),
                    subsection=block.subsection,
                    table_rows=(
                        f"Таблица {block.table_number}, строки {row_start}–{row_end}"
                    ),
                )
            )
        current = []
        row_start = row_end + 1
        size = len(repeated_header)

    for row_number, row in enumerate(rows, 1):
        if current and size + 1 + len(row) > limit:
            flush(row_number - 1)
        if len(repeated_header) + 1 + len(row) > 6000:
            raise ValueError("A Markdown table row exceeds the 6000-character limit")
        current.append(row)
        size += 1 + len(row)
    flush(len(rows))
    return result
