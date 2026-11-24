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


@dataclass(frozen=True)
class Section:
    number: str
    excerpt: str


@dataclass(frozen=True)
class PreparedVersion:
    id: str
    effective_from: date
    effective_to: date | None
    replaces: str | None
    source_path: str
    source_sha256: str
    sections: tuple[Section, ...]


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


def read_index_excerpts(
    connection: Connection, chunk_ids: list[UUID]
) -> dict[UUID, str]:
    return {
        chunk_id: excerpt
        for chunk_id, excerpt in connection.execute(
            select(chunks.c.id, chunks.c.excerpt).where(chunks.c.id.in_(chunk_ids))
        )
    }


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
            citations.extend(_publish_version(connection, document.id, version))
    return citations


def _publish_version(
    connection: Connection, document_id: str, version: PreparedVersion
) -> list[PublishedCitation]:
    previous = connection.execute(
        select(
            document_versions.c.document_id, document_versions.c.source_sha256
        ).where(document_versions.c.id == version.id)
    ).one_or_none()
    values = dict(
        effective_from=version.effective_from,
        effective_to=version.effective_to,
        replaces_id=version.replaces,
        source_path=version.source_path,
        source_sha256=version.source_sha256,
        published=True,
    )
    if previous is None:
        connection.execute(
            document_versions.insert().values(
                id=version.id, document_id=document_id, **values
            )
        )
        citations = [
            PublishedCitation(
                version.id,
                section.number,
                uuid5(
                    NAMESPACE_URL, f"urn:ai-kuznica:chunk:{version.id}:{section.number}"
                ),
            )
            for section in version.sections
        ]
        connection.execute(
            chunks.insert(),
            [
                {
                    "id": citation.chunk_id,
                    "version_id": version.id,
                    "position": position,
                    "section": section.number,
                    "excerpt": section.excerpt,
                }
                for position, (citation, section) in enumerate(
                    zip(citations, version.sections, strict=True)
                )
            ],
        )
        return citations

    if previous.document_id != document_id:
        raise ValueError(f"Version {version.id} already belongs to another document")
    if previous.source_sha256 not in (None, version.source_sha256):
        raise ValueError(f"Content changed for {version.id}; create a new version ID")

    saved = connection.execute(
        select(chunks.c.id, chunks.c.section, chunks.c.excerpt, chunks.c.page)
        .where(chunks.c.version_id == version.id)
        .order_by(chunks.c.position)
    ).all()
    expected = [(section.number, section.excerpt, None) for section in version.sections]
    if [(row.section, row.excerpt, row.page) for row in saved] != expected:
        raise ValueError(
            f"Stored sections differ for {version.id}; create a new version ID"
        )

    connection.execute(
        document_versions.update()
        .where(document_versions.c.id == version.id)
        .values(**values)
    )
    return [PublishedCitation(version.id, row.section, row.id) for row in saved]
