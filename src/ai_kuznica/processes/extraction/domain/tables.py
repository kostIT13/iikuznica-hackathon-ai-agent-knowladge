"""Immutable Markdown table source and row locators."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TableRowSource:
    version_id: str
    page: int
    table_number: int
    row_number: int
    headers: tuple[str, ...]
    cells: tuple[str, ...]
    header_quote: str
    row_quote: str

    def __post_init__(self) -> None:
        if not self.version_id.strip():
            raise ValueError("version_id is required")
        if min(self.page, self.table_number, self.row_number) < 1:
            raise ValueError("page, table_number and row_number must be positive")
        if not self.headers or len(self.headers) != len(self.cells):
            raise ValueError("table row must have the same number of cells as headers")
        if any(not header.strip() for header in self.headers):
            raise ValueError("table headers must not be empty")

    def as_mapping(self) -> dict[str, str]:
        """Map values by header, preserving original cell text."""
        return dict(zip(self.headers, self.cells, strict=True))


@dataclass(frozen=True)
class TableParseIssue:
    page: int
    table_number: int
    row_number: int
    code: str
    detail: str


@dataclass(frozen=True)
class ParsedTablePage:
    rows: tuple[TableRowSource, ...]
    issues: tuple[TableParseIssue, ...]
