from dataclasses import dataclass
from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

from ai_kuznica.access.domain.models import Profile

CHUNKING_VERSION = 2


@dataclass(frozen=True)
class SectionChunk:
    excerpt: str
    subsection: str | None = None
    table_rows: str | None = None


@dataclass(frozen=True)
class Section:
    number: str | None
    excerpt: str
    children: tuple[SectionChunk, ...] = ()
    page: int | None = None


@dataclass(frozen=True)
class PreparedVersion:
    id: str
    effective_from: date
    effective_to: date | None
    replaces: str | None
    source_path: str
    source_sha256: str
    sections: tuple[Section, ...]
    chunking_version: int = CHUNKING_VERSION


@dataclass(frozen=True)
class PreparedDocument:
    id: str
    title: str
    number: str | None
    profiles: frozenset[Profile]
    versions: tuple[PreparedVersion, ...]


@dataclass(frozen=True)
class PublishedCitation:
    version_id: str
    section: str | None
    chunk_id: UUID
    page: int | None = None


def section_chunk_id(version_id: str, section: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"urn:ai-kuznica:chunk:{version_id}:{section}")


def page_chunk_id(version_id: str, page: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"urn:ai-kuznica:chunk:{version_id}:page:{page}")


def section_identity(section: Section) -> str:
    if section.number is not None:
        return section.number
    if section.page is not None:
        return f"page-{section.page}"
    raise ValueError("A section must have either a number or a page locator")


def child_chunk_id(version_id: str, section: str, position: int) -> UUID:
    return uuid5(
        NAMESPACE_URL,
        f"urn:ai-kuznica:chunk:v{CHUNKING_VERSION}:{version_id}:{section}:{position}",
    )


def chunk_index_text(
    document: PreparedDocument,
    section: Section,
    child: SectionChunk | None = None,
) -> str:
    context = [f"Документ: {document.title}."]
    if document.number:
        context.append(f"Номер: {document.number}.")
    if section.number is not None:
        context.append(f"Пункт: {section.number}.")
    if section.page is not None:
        context.append(f"Страница: {section.page}.")
    if child and child.subsection:
        context.append(f"Подраздел: {child.subsection}.")
    if child and child.table_rows:
        context.append(f"Локатор таблицы: {child.table_rows}.")
    return " ".join(context) + "\n" + (child.excerpt if child else section.excerpt)
