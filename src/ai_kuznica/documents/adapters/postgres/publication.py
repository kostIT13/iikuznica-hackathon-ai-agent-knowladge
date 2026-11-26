from sqlalchemy import Connection, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.documents.adapters.postgres.constants import IMPORT_LOCK_ID
from ai_kuznica.documents.adapters.postgres.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.documents.domain.chunks import (
    CHUNKING_VERSION,
    PreparedDocument,
    PreparedVersion,
    PublishedCitation,
    child_chunk_id,
    chunk_index_text,
    numbered_section_chunk_id,
    page_chunk_id,
    section_chunk_id,
    section_identity,
)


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
            version.id,
            section.number,
            page_chunk_id(version.id, section.page)
            if section.page is not None
            else section_chunk_id(version.id, section_identity(section)),
            section.page,
        )
        for section in version.sections
    ]
    for section, parent in zip(version.sections, citations, strict=True):
        citations.extend(
            PublishedCitation(
                version.id,
                child.source_number,
                numbered_section_chunk_id(
                    version.id,
                    child.source_page or section.page or 1,
                    child.source_number or "unknown",
                    child.source_part or 1,
                ),
                child.source_page,
            )
            for child in section.numbered_children
        )

    if previous is None:
        connection.execute(
            document_versions.insert().values(
                id=version.id, document_id=document.id, **values
            )
        )
        connection.execute(
            chunks.insert(),
            _chunk_rows(document, version, citations[: len(version.sections)]),
        )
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
            chunks.c.locator_part,
            chunks.c.index_text,
        )
        .where(chunks.c.version_id == version.id)
        .order_by(chunks.c.position)
    ).all()
    parents = [row for row in saved if row.parent_chunk_id is None]
    expected_parents = [
        (item.chunk_id, section.number, section.page, section.excerpt)
        for item, section in zip(
            citations[: len(version.sections)], version.sections, strict=True
        )
    ]
    if [
        (row.id, row.section, row.page, row.excerpt) for row in parents
    ] != expected_parents:
        raise ValueError(
            f"Stored sections differ for {version.id}; create a new version ID"
        )

    expected_rows = _chunk_rows(document, version, citations[: len(version.sections)])
    if previous.chunking_version < version.chunking_version:
        if (
            previous.chunking_version not in (1, 2)
            or version.chunking_version != CHUNKING_VERSION
            or (previous.chunking_version == 1 and len(saved) != len(parents))
        ):
            raise ValueError(
                f"Unsupported chunking upgrade for {version.id}: "
                f"{previous.chunking_version} -> {version.chunking_version}"
            )
        expected_by_id = {row["id"]: row for row in expected_rows}
        saved_ids = {row.id for row in saved}
        if any(
            chunk_id not in expected_by_id and saved_by_id_row.parent_chunk_id is None
            for chunk_id, saved_by_id_row in ((row.id, row) for row in saved)
        ):
            raise ValueError(
                f"Stored sections differ for {version.id}; create a new version ID"
            )
        child_rows = [
            row
            for row in expected_rows
            if row["parent_chunk_id"] is not None and row["id"] not in saved_ids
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
        if previous.chunking_version == 2 and version.chunking_version == 3:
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
            "page",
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
        for row in expected_rows:
            connection.execute(
                chunks.update()
                .where(chunks.c.id == row["id"])
                .values(locator_part=row["locator_part"])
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
                "page": section.page,
                "excerpt": section.excerpt,
                "parent_chunk_id": None,
                "subsection": None,
                "table_rows": None,
                "locator_part": None,
                "index_text": chunk_index_text(document, section),
            }
        )
        for child in section.children:
            rows.append(
                {
                    "id": child_chunk_id(
                        version.id, section_identity(section), child_position
                    ),
                    "version_id": version.id,
                    "position": len(version.sections) + child_position,
                    "section": section.number,
                    "page": section.page,
                    "excerpt": child.excerpt,
                    "parent_chunk_id": citation.chunk_id,
                    "subsection": child.subsection,
                    "table_rows": child.table_rows,
                    "locator_part": None,
                    "index_text": chunk_index_text(document, section, child),
                }
            )
            child_position += 1
        for child in section.numbered_children:
            page = child.source_page or section.page or 1
            chunk_id = numbered_section_chunk_id(
                version.id,
                page,
                child.source_number or "unknown",
                child.source_part or 1,
            )
            rows.append(
                {
                    "id": chunk_id,
                    "version_id": version.id,
                    "position": len(version.sections) + child_position,
                    "section": child.source_number,
                    "page": child.source_page,
                    "excerpt": child.excerpt,
                    "parent_chunk_id": citation.chunk_id,
                    "subsection": child.source_title,
                    "table_rows": None,
                    "locator_part": child.source_part,
                    "index_text": chunk_index_text(document, section, child),
                }
            )
            child_position += 1
    return rows
