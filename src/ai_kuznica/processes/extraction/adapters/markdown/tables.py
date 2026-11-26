"""Extract table rows while retaining page, table and row provenance."""

import re

from ai_kuznica.ingestion.parsers.docling import ParsedPage
from ai_kuznica.processes.extraction.domain.tables import (
    ParsedTablePage,
    TableParseIssue,
    TableRowSource,
)

_SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")


def parse_markdown_tables(
    version_id: str, pages: tuple[ParsedPage, ...]
) -> ParsedTablePage:
    if not version_id.strip():
        raise ValueError("version_id is required")
    if not pages:
        raise ValueError("at least one parsed page is required")

    rows: list[TableRowSource] = []
    issues: list[TableParseIssue] = []
    table_number = 0
    for page in pages:
        if page.number < 1:
            raise ValueError("page numbers must be positive")
        lines = page.text.splitlines()
        index = 0
        while index < len(lines):
            if not _is_table_line(lines[index]):
                index += 1
                continue
            block = []
            while index < len(lines) and _is_table_line(lines[index]):
                block.append(lines[index].strip())
                index += 1
            if len(block) < 2:
                continue
            header_cells = _split_row(block[0])
            separator_cells = _split_row(block[1])
            if len(header_cells) != len(separator_cells) or not all(
                _SEPARATOR_CELL.fullmatch(cell.replace(" ", ""))
                for cell in separator_cells
            ):
                continue

            table_number += 1
            header_quote = block[0]
            if len({header.casefold() for header in header_cells}) != len(header_cells):
                issues.append(
                    TableParseIssue(
                        page.number,
                        table_number,
                        0,
                        "duplicate_headers",
                        "Table contains duplicate column names",
                    )
                )
                continue
            for offset, original in enumerate(block[2:], start=1):
                cell_values = _split_row(original)
                if len(cell_values) != len(header_cells):
                    issues.append(
                        TableParseIssue(
                            page.number,
                            table_number,
                            offset,
                            "column_count_mismatch",
                            f"Expected {len(header_cells)} cells, found {len(cell_values)}",
                        )
                    )
                    continue
                try:
                    rows.append(
                        TableRowSource(
                            version_id=version_id,
                            page=page.number,
                            table_number=table_number,
                            row_number=offset,
                            headers=header_cells,
                            cells=cell_values,
                            header_quote=header_quote,
                            row_quote=original,
                        )
                    )
                except ValueError as error:
                    issues.append(
                        TableParseIssue(
                            page.number, table_number, offset, "invalid_row", str(error)
                        )
                    )
    return ParsedTablePage(tuple(rows), tuple(issues))


def _is_table_line(line: str) -> bool:
    return line.lstrip().startswith("|")


def _split_row(line: str) -> tuple[str, ...]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for character in text:
        if character == "|" and not escaped:
            cells.append("".join(current).replace("\\|", "|").strip())
            current.clear()
        else:
            current.append(character)
        escaped = character == "\\" and not escaped
        if character != "\\":
            escaped = False
    cells.append("".join(current).replace("\\|", "|").strip())
    return tuple(cells)
