from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import Connection, Engine, and_, func, or_, select

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)


@dataclass(frozen=True)
class Citation:
    chunk_id: UUID
    document_id: str
    document_title: str
    document_number: str | None
    version_id: str
    effective_from: date
    effective_to: date | None
    section: str | None
    page: int | None
    excerpt: str
    subsection: str | None = None
    table_rows: str | None = None
    parent_excerpt: str | None = None


@dataclass(frozen=True)
class DocumentSource:
    path: str
    sha256: str | None


@dataclass(frozen=True)
class DocumentVersion:
    version_id: str
    effective_from: date
    effective_to: date | None
    source_path: str
    preview_chunk_id: UUID | None


@dataclass(frozen=True)
class EditionExcerpt:
    section: str | None
    page: int | None
    excerpt: str


@dataclass(frozen=True)
class ConflictingEdition:
    version_id: str
    effective_from: date
    effective_to: date | None
    preview: EditionExcerpt | None


@dataclass(frozen=True)
class EditionConflict:
    document_id: str
    title: str
    number: str | None
    overlap_from: date
    overlap_to: date | None
    versions: tuple[ConflictingEdition, ConflictingEdition]


class DocumentRegistry:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_citation(self, chunk_id: UUID, profile: Profile) -> Citation | None:
        with self._engine.connect() as connection:
            return self.get_citations(connection, [chunk_id], profile).get(chunk_id)

    def get_citations(
        self, connection: Connection, chunk_ids: list[UUID], profile: Profile
    ) -> dict[UUID, Citation]:
        parent_chunk = chunks.alias("parent_chunk")
        query = (
            self._authorized_versions(
                profile,
                chunks.c.id.label("chunk_id"),
                documents.c.id.label("document_id"),
                documents.c.title.label("document_title"),
                documents.c.number.label("document_number"),
                document_versions.c.id.label("version_id"),
                document_versions.c.effective_from,
                document_versions.c.effective_to,
                chunks.c.section,
                chunks.c.page,
                chunks.c.excerpt,
                chunks.c.subsection,
                chunks.c.table_rows,
                parent_chunk.c.excerpt.label("parent_excerpt"),
            )
            .join(chunks, chunks.c.version_id == document_versions.c.id)
            .outerjoin(parent_chunk, chunks.c.parent_chunk_id == parent_chunk.c.id)
            .where(chunks.c.id.in_(chunk_ids))
        )
        return {
            row["chunk_id"]: Citation(**row)
            for row in connection.execute(query).mappings()
        }

    def list_versions(
        self, document_id: str, profile: Profile, section: str | None = None
    ) -> list[DocumentVersion]:
        preview = select(chunks.c.id).where(
            chunks.c.version_id == document_versions.c.id
        )
        if section is not None:
            preview = preview.order_by(
                (chunks.c.section == section).desc().nulls_last()
            )
        preview = preview.order_by(chunks.c.position, chunks.c.id).limit(1)
        query = (
            self._authorized_versions(
                profile,
                document_versions.c.id.label("version_id"),
                document_versions.c.effective_from,
                document_versions.c.effective_to,
                document_versions.c.source_path,
                preview.scalar_subquery().label("preview_chunk_id"),
            )
            .where(document_versions.c.document_id == document_id)
            .order_by(document_versions.c.effective_from.desc(), document_versions.c.id)
        )
        with self._engine.connect() as connection:
            return [
                DocumentVersion(**row) for row in connection.execute(query).mappings()
            ]

    def search_scope(
        self, connection: Connection, profile: Profile, as_of: date
    ) -> list[str]:
        return list(
            connection.scalars(
                self._authorized_versions(profile, document_versions.c.id).where(
                    document_versions.c.effective_from <= as_of,
                    or_(
                        document_versions.c.effective_to.is_(None),
                        as_of < document_versions.c.effective_to,
                    ),
                )
            )
        )

    def list_edition_conflicts(
        self, profile: Profile, offset: int, limit: int
    ) -> list[EditionConflict]:
        visible = self._authorized_versions(
            profile,
            document_versions.c.id.label("version_id"),
            document_versions.c.document_id,
            document_versions.c.effective_from,
            document_versions.c.effective_to,
            documents.c.title,
            documents.c.number,
        ).cte("visible_editions")
        first, second = visible.alias("first_edition"), visible.alias("second_edition")
        overlap_from = func.greatest(first.c.effective_from, second.c.effective_from)
        # PostgreSQL LEAST ignores NULL, so an open end yields the other end.
        overlap_to = func.least(first.c.effective_to, second.c.effective_to)
        pairs = (
            select(
                first.c.document_id,
                first.c.title,
                first.c.number,
                overlap_from.label("overlap_from"),
                overlap_to.label("overlap_to"),
                first.c.version_id.label("first_id"),
                second.c.version_id.label("second_id"),
                first.c.effective_from.label("first_from"),
                second.c.effective_from.label("second_from"),
                first.c.effective_to.label("first_to"),
                second.c.effective_to.label("second_to"),
            )
            .select_from(
                first.join(
                    second,
                    and_(
                        first.c.document_id == second.c.document_id,
                        first.c.version_id < second.c.version_id,
                        or_(
                            first.c.effective_to.is_(None),
                            second.c.effective_from < first.c.effective_to,
                        ),
                        or_(
                            second.c.effective_to.is_(None),
                            first.c.effective_from < second.c.effective_to,
                        ),
                    ),
                )
            )
            .order_by(
                overlap_from.desc(),
                first.c.document_id,
                first.c.version_id,
                second.c.version_id,
            )
            .offset(offset)
            .limit(limit)
            .subquery()
        )

        def preview(key):
            return (
                select(
                    func.jsonb_build_object(
                        "section",
                        chunks.c.section,
                        "page",
                        chunks.c.page,
                        "excerpt",
                        chunks.c.excerpt,
                    )
                )
                .where(chunks.c.version_id == key)
                .order_by(chunks.c.position, chunks.c.id)
                .limit(1)
                .scalar_subquery()
            )

        query = select(
            pairs,
            preview(pairs.c.first_id).label("first_preview"),
            preview(pairs.c.second_id).label("second_preview"),
        ).order_by(
            pairs.c.overlap_from.desc(),
            pairs.c.document_id,
            pairs.c.first_id,
            pairs.c.second_id,
        )
        conflicts = []
        with self._engine.connect() as connection:
            for row in connection.execute(query).mappings():
                first_preview, second_preview = (
                    row["first_preview"],
                    row["second_preview"],
                )
                conflicts.append(
                    EditionConflict(
                        row["document_id"],
                        row["title"],
                        row["number"],
                        row["overlap_from"],
                        row["overlap_to"],
                        (
                            ConflictingEdition(
                                row["first_id"],
                                row["first_from"],
                                row["first_to"],
                                EditionExcerpt(**first_preview)
                                if first_preview
                                else None,
                            ),
                            ConflictingEdition(
                                row["second_id"],
                                row["second_from"],
                                row["second_to"],
                                EditionExcerpt(**second_preview)
                                if second_preview
                                else None,
                            ),
                        ),
                    )
                )
        return conflicts

    def find_exact(
        self,
        connection: Connection,
        profile: Profile,
        versions: list[str],
        numbers: list[str],
        section: str | None,
        limit: int,
        *,
        one_per_version: bool = False,
    ) -> list[UUID]:
        query = (
            self._authorized_versions(profile, chunks.c.id)
            .join(chunks, chunks.c.version_id == document_versions.c.id)
            .where(
                document_versions.c.id.in_(versions),
                func.regexp_replace(
                    func.lower(documents.c.number), "[^[:alnum:]]", "", "g"
                ).in_(numbers),
            )
        )
        if section is not None:
            query = query.where(chunks.c.section == section)
        if one_per_version:
            ranked = query.add_columns(
                document_versions.c.effective_from,
                func.row_number()
                .over(
                    partition_by=document_versions.c.id,
                    order_by=(chunks.c.position, chunks.c.id),
                )
                .label("position_in_version"),
            ).subquery()
            return list(
                connection.scalars(
                    select(ranked.c.id)
                    .where(ranked.c.position_in_version == 1)
                    .order_by(ranked.c.effective_from.desc(), ranked.c.id)
                    .limit(limit)
                )
            )
        query = query.order_by(
            document_versions.c.effective_from.desc(), chunks.c.position, chunks.c.id
        ).limit(limit)
        return list(connection.scalars(query))

    def get_source(
        self, document_id: str, version_id: str, profile: Profile
    ) -> DocumentSource | None:
        query = self._authorized_versions(
            profile, document_versions.c.source_path, document_versions.c.source_sha256
        ).where(
            document_versions.c.document_id == document_id,
            document_versions.c.id == version_id,
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        return DocumentSource(row.source_path, row.source_sha256) if row else None

    def _authorized_versions(self, profile: Profile, *columns):
        visible = document_versions.join(documents).join(
            document_acl, document_acl.c.document_id == documents.c.id
        )
        return (
            select(*columns)
            .select_from(visible)
            .where(
                document_versions.c.published.is_(True),
                document_acl.c.profile == profile.value,
            )
        )
