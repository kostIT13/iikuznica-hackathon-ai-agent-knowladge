from dataclasses import dataclass
from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import Connection, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)

IMPORT_LOCK_ID = 0x41494B55
CHUNKING_VERSION = 2


@dataclass(frozen=True)
class SectionChunk:
    excerpt: str
    subsection: str | None = None
    table_rows: str | None = None


@dataclass(frozen=True)
class Section:
    number: str
    excerpt: str
    children: tuple[SectionChunk, ...] = ()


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
    section: str
    chunk_id: UUID


def section_chunk_id(version_id: str, section: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"urn:ai-kuznica:chunk:{version_id}:{section}")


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
    context.append(f"Пункт: {section.number}.")
    if child and child.subsection:
        context.append(f"Подраздел: {child.subsection}.")
    if child and child.table_rows:
        context.append(f"Локатор таблицы: {child.table_rows}.")
    return " ".join(context) + "\n" + (child.excerpt if child else section.excerpt)


def publish_documents(
    connection: Connection, prepared: list[PreparedDocument]
) -> list[PublishedCitation]:
    citations: list[PublishedCitation] = []
    connection.execute(select(func.pg_advisory_xact_lock(IMPORT_LOCK_ID)))
    for document in prepared:
        connection.execute(
            insert(documents)
            .values(id=document.id, title=document.title, number=document.number)
            .on_conflict_do_update(
                index_elements=[documents.c.id],
                set_={"title": document.title, "number": document.number},
            )
        )
        profiles = sorted(profile.value for profile in document.profiles)
        connection.execute(
            delete(document_acl).where(
                document_acl.c.document_id == document.id,
                document_acl.c.profile.not_in(profiles),
            )
        )
        if profiles:
            connection.execute(
                insert(document_acl)
                .values(
                    [
                        {"document_id": document.id, "profile": profile}
                        for profile in profiles
                    ]
                )
                .on_conflict_do_nothing()
            )
        for version in document.versions:
            citations.extend(_publish_version(connection, document, version))
    return citations


def _publish_version(
    connection: Connection, document: PreparedDocument, version: PreparedVersion
) -> list[PublishedCitation]:
    previous = connection.execute(
        select(
            document_versions.c.document_id,
            document_versions.c.source_sha256,
            document_versions.c.chunking_version,
        ).where(document_versions.c.id == version.id)
    ).one_or_none()
    values = dict(
        effective_from=version.effective_from,
        effective_to=version.effective_to,
        replaces_id=version.replaces,
        source_path=version.source_path,
        source_sha256=version.source_sha256,
        chunking_version=version.chunking_version,
        published=True,
    )
    citations = [
        PublishedCitation(
            version.id, section.number, section_chunk_id(version.id, section.number)
        )
        for section in version.sections
    ]

    if previous is None:
        connection.execute(
            document_versions.insert().values(
                id=version.id, document_id=document.id, **values
            )
        )
        connection.execute(chunks.insert(), _chunk_rows(document, version, citations))
        return citations

    if previous.document_id != document.id:
        raise ValueError(f"Version {version.id} already belongs to another document")
    if previous.source_sha256 not in (None, version.source_sha256):
        raise ValueError(f"Content changed for {version.id}; create a new version ID")

    saved = connection.execute(
        select(
            chunks.c.id,
            chunks.c.section,
            chunks.c.excerpt,
            chunks.c.page,
            chunks.c.position,
            chunks.c.parent_chunk_id,
            chunks.c.subsection,
            chunks.c.table_rows,
            chunks.c.index_text,
        )
        .where(chunks.c.version_id == version.id)
        .order_by(chunks.c.position)
    ).all()
    parents = [row for row in saved if row.parent_chunk_id is None]
    expected_parents = [
        (item.chunk_id, section.number, section.excerpt)
        for item, section in zip(citations, version.sections, strict=True)
    ]
    if [(row.id, row.section, row.excerpt) for row in parents] != expected_parents:
        raise ValueError(
            f"Stored sections differ for {version.id}; create a new version ID"
        )

    expected_rows = _chunk_rows(document, version, citations)
    if previous.chunking_version < version.chunking_version:
        if (
            previous.chunking_version != 1
            or version.chunking_version != CHUNKING_VERSION
            or len(saved) != len(parents)
        ):
            raise ValueError(
                f"Unsupported chunking upgrade for {version.id}: "
                f"{previous.chunking_version} -> {version.chunking_version}"
            )
        child_rows = [
            row for row in expected_rows if row["parent_chunk_id"] is not None
        ]
        if child_rows:
            connection.execute(chunks.insert(), child_rows)
        for row in expected_rows:
            if row["parent_chunk_id"] is None:
                connection.execute(
                    chunks.update()
                    .where(chunks.c.id == row["id"])
                    .values(index_text=row["index_text"])
                )
        connection.execute(
            document_versions.update()
            .where(document_versions.c.id == version.id)
            .values(chunking_version=version.chunking_version)
        )
    elif previous.chunking_version == version.chunking_version:
        expected_by_id = {row["id"]: row for row in expected_rows}
        actual_by_id = {row.id: row for row in saved}
        fields = (
            "position",
            "section",
            "excerpt",
            "parent_chunk_id",
            "subsection",
            "table_rows",
            "index_text",
        )
        if set(expected_by_id) != set(actual_by_id) or any(
            any(
                getattr(actual_by_id[chunk_id], field) != expected[field]
                for field in fields
            )
            for chunk_id, expected in expected_by_id.items()
        ):
            raise ValueError(
                f"Stored sections differ for {version.id}; create a new version ID"
            )
    else:
        raise ValueError(
            f"Stored chunking version {previous.chunking_version} is newer than "
            f"supported version {version.chunking_version} for {version.id}"
        )

    connection.execute(
        document_versions.update()
        .where(document_versions.c.id == version.id)
        .values(**values)
    )
    return citations


def _chunk_rows(
    document: PreparedDocument,
    version: PreparedVersion,
    citations: list[PublishedCitation],
) -> list[dict]:
    rows = []
    child_position = 0
    for position, (section, citation) in enumerate(
        zip(version.sections, citations, strict=True)
    ):
        rows.append(
            {
                "id": citation.chunk_id,
                "version_id": version.id,
                "position": position,
                "section": section.number,
                "excerpt": section.excerpt,
                "parent_chunk_id": None,
                "subsection": None,
                "table_rows": None,
                "index_text": chunk_index_text(document, section),
            }
        )
        for child in section.children:
            rows.append(
                {
                    "id": child_chunk_id(version.id, section.number, child_position),
                    "version_id": version.id,
                    "position": len(version.sections) + child_position,
                    "section": section.number,
                    "excerpt": child.excerpt,
                    "parent_chunk_id": citation.chunk_id,
                    "subsection": child.subsection,
                    "table_rows": child.table_rows,
                    "index_text": chunk_index_text(document, section, child),
                }
            )
            child_position += 1
    return rows
