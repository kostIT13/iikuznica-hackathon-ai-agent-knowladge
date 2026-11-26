"""Extract numbered clauses from plain text while retaining page boundaries."""

import re
from dataclasses import dataclass

_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?(?P<number>\d+(?:\.\d+){0,8})[.)]?"
    r"\s+(?P<title>\S.*?)\s*(?:\*\*)?\s*$"
)


@dataclass(frozen=True)
class NumberedSection:
    number: str
    title: str
    text: str
    part: int


def extract_numbered_sections(text: str) -> tuple[NumberedSection, ...]:
    """Split page text at numbered headings; return empty if none are credible.

    A sequence is considered credible when it contains at least one nested
    heading or two top-level headings. This avoids treating numbered lists as
    document structure on pages that contain only a single list item.
    """
    lines = text.splitlines()
    headings = []
    for index, line in enumerate(lines):
        match = _HEADING.match(line)
        if match:
            headings.append((index, match.group("number"), match.group("title")))
    if not headings:
        return ()
    top_level = [item for item in headings if "." not in item[1]]
    if not any("." in item[1] for item in headings) and len(top_level) < 2:
        return ()

    sections = []
    occurrences: dict[str, int] = {}
    for offset, (line_index, number, title) in enumerate(headings):
        end = headings[offset + 1][0] if offset + 1 < len(headings) else len(lines)
        body = "\n".join(lines[line_index + 1 : end]).strip()
        prefix = "\n".join(lines[:line_index]).strip() if offset == 0 else ""
        content = "\n".join(part for part in (prefix, title, body) if part).strip()
        occurrences[number] = occurrences.get(number, 0) + 1
        sections.append(NumberedSection(number, title, content, occurrences[number]))
    return tuple(sections)
