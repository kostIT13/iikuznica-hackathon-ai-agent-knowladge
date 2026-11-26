import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, exists, func, select, update
from sqlalchemy import insert as sa_insert
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.schema import (
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.metadata.adapters.postgres.schema import (
    metadata_applications,
    metadata_candidates,
)
from ai_kuznica.metadata.domain.candidates import DocumentMetadataDraft
from ai_kuznica.metadata.extraction.service import (
    METADATA_PROMPT_VERSION,
    MetadataExtraction,
)

METADATA_SCHEMA_VERSION = 1


@dataclass(frozen=True)
class MetadataCandidate:
    id: UUID
    version_id: str
    source_sha256: str
    prompt_version: str
    schema_version: int
    model: str
    draft: DocumentMetadataDraft
    state: str
    created_at: datetime
    document_id: str | None = None
    document_title: str | None = None
    document_number: str | None = None
    reviewed_draft: DocumentMetadataDraft | None = None
    decision_note: str | None = None
    decided_at: datetime | None = None


@dataclass(frozen=True)
class MetadataSource:
    version_id: str
    source_path: str
    source_sha256: str


@dataclass(frozen=True)
class ReviewableCandidate:
    id: UUID
    version_id: str
    source_path: str
    source_sha256: str
    current_source_sha256: str | None
    draft: DocumentMetadataDraft


@dataclass(frozen=True)
class MetadataDecision:
    id: UUID
    state: str
    decided_at: datetime
    decision_note: str | None
    reviewed_draft: DocumentMetadataDraft | None


@dataclass(frozen=True)
class MetadataApplication:
    id: UUID
    candidate_id: UUID
    version_id: str
    source_sha256: str
    before_values: dict
    applied_values: dict
    applied_by: str
    applied_at: datetime


class MetadataCandidateRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def source_for_extraction(self, version_id: str) -> MetadataSource | None:
        query = select(
            document_versions.c.id.label("version_id"),
            document_versions.c.source_path,
            document_versions.c.source_sha256,
        ).where(
            document_versions.c.id == version_id,
            document_versions.c.published.is_(True),
            document_versions.c.source_sha256.is_not(None),
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        return MetadataSource(**row._mapping) if row else None

    def create_pending(
        self,
        version_id: str,
        source_sha256: str,
        extraction: MetadataExtraction,
    ) -> MetadataCandidate:
        with self._engine.begin() as connection:
            source = connection.execute(
                select(document_versions.c.source_sha256).where(
                    document_versions.c.id == version_id,
                    document_versions.c.published.is_(True),
                )
            ).scalar_one_or_none()
            if source is None or source != source_sha256:
                raise ValueError("Published source fingerprint changed or is missing")

            statement = (
                insert(metadata_candidates)
                .values(
                    id=uuid4(),
                    version_id=version_id,
                    source_sha256=source_sha256,
                    prompt_version=METADATA_PROMPT_VERSION,
                    schema_version=METADATA_SCHEMA_VERSION,
                    model=extraction.model[:200],
                    draft=extraction.draft.model_dump(mode="json"),
                )
                .on_conflict_do_nothing(
                    constraint="uq_metadata_candidates_source_prompt_schema"
                )
            )
            connection.execute(statement)
            row = connection.execute(
                select(metadata_candidates).where(
                    metadata_candidates.c.version_id == version_id,
                    metadata_candidates.c.source_sha256 == source_sha256,
                    metadata_candidates.c.model == extraction.model[:200],
                    metadata_candidates.c.prompt_version == METADATA_PROMPT_VERSION,
                    metadata_candidates.c.schema_version == METADATA_SCHEMA_VERSION,
                )
            ).one()
        return _candidate_from_row(row)

    def for_specialist(
        self, offset: int, limit: int, state: Literal["pending", "approved"]
    ) -> list[MetadataCandidate]:
        query = (
            select(
                metadata_candidates,
                documents.c.id.label("document_id"),
                documents.c.title.label("document_title"),
                func.coalesce(
                    document_versions.c.document_number, documents.c.number
                ).label("document_number"),
            )
            .join(
                document_versions,
                document_versions.c.id == metadata_candidates.c.version_id,
            )
            .join(documents, documents.c.id == document_versions.c.document_id)
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .where(
                document_acl.c.profile == Profile.SPECIALIST.value,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256
                == metadata_candidates.c.source_sha256,
                metadata_candidates.c.state == state,
            )
            .order_by(metadata_candidates.c.created_at, metadata_candidates.c.id)
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).all()
        return [_candidate_from_row(row) for row in rows]

    def reviewable_for_specialist(
        self, candidate_id: UUID
    ) -> ReviewableCandidate | None:
        query = (
            select(
                metadata_candidates,
                document_versions.c.source_path,
                document_versions.c.source_sha256.label("current_source_sha256"),
            )
            .join(
                document_versions,
                document_versions.c.id == metadata_candidates.c.version_id,
            )
            .join(documents, documents.c.id == document_versions.c.document_id)
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .where(
                metadata_candidates.c.id == candidate_id,
                metadata_candidates.c.state == "pending",
                document_acl.c.profile == Profile.SPECIALIST.value,
                document_versions.c.published.is_(True),
            )
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        if row is None:
            return None
        return ReviewableCandidate(
            id=row.id,
            version_id=row.version_id,
            source_path=row.source_path,
            source_sha256=row.source_sha256,
            current_source_sha256=row.current_source_sha256,
            draft=DocumentMetadataDraft.model_validate_json(json.dumps(row.draft)),
        )

    def record_decision(
        self,
        candidate_id: UUID,
        source_sha256: str,
        reviewer_id: str,
        decision: str,
        reviewed_draft: DocumentMetadataDraft | None,
        note: str | None,
    ) -> MetadataDecision | None:
        authorized_source = exists(
            select(1)
            .select_from(document_versions.join(documents).join(document_acl))
            .where(
                document_versions.c.id == metadata_candidates.c.version_id,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256 == source_sha256,
                documents.c.id == document_versions.c.document_id,
                document_acl.c.document_id == documents.c.id,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
        )
        with self._engine.begin() as connection:
            row = connection.execute(
                update(metadata_candidates)
                .where(
                    metadata_candidates.c.id == candidate_id,
                    metadata_candidates.c.state == "pending",
                    metadata_candidates.c.source_sha256 == source_sha256,
                    authorized_source,
                )
                .values(
                    state=decision,
                    reviewed_draft=(
                        reviewed_draft.model_dump(mode="json")
                        if reviewed_draft is not None
                        else None
                    ),
                    decision_note=note,
                    decided_at=func.clock_timestamp(),
                    decided_by=reviewer_id,
                )
                .returning(
                    metadata_candidates.c.id,
                    metadata_candidates.c.state,
                    metadata_candidates.c.decided_at,
                    metadata_candidates.c.decision_note,
                    metadata_candidates.c.reviewed_draft,
                )
            ).one_or_none()
        if row is None:
            return None
        return MetadataDecision(
            id=row.id,
            state=row.state,
            decided_at=row.decided_at,
            decision_note=row.decision_note,
            reviewed_draft=(
                DocumentMetadataDraft.model_validate_json(
                    json.dumps(row.reviewed_draft)
                )
                if row.reviewed_draft is not None
                else None
            ),
        )

    def apply_approved(
        self, candidate_id: UUID, reviewer_id: str
    ) -> MetadataApplication | None:
        visible_application = (
            select(metadata_applications)
            .join(
                metadata_candidates,
                metadata_candidates.c.id == metadata_applications.c.candidate_id,
            )
            .join(
                document_versions,
                document_versions.c.id == metadata_applications.c.version_id,
            )
            .join(documents, documents.c.id == document_versions.c.document_id)
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .where(
                metadata_applications.c.candidate_id == candidate_id,
                document_acl.c.profile == Profile.SPECIALIST.value,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256
                == metadata_applications.c.source_sha256,
            )
        )
        with self._engine.begin() as connection:
            existing = connection.execute(visible_application).one_or_none()
            if existing is not None:
                return _application_from_row(existing)

            candidate_query = (
                select(
                    metadata_candidates,
                    document_versions.c.document_id,
                    document_versions.c.effective_from,
                    document_versions.c.effective_to,
                    document_versions.c.replaces_id,
                    document_versions.c.document_type,
                    document_versions.c.document_number,
                    document_versions.c.document_status,
                )
                .join(
                    document_versions,
                    document_versions.c.id == metadata_candidates.c.version_id,
                )
                .join(documents, documents.c.id == document_versions.c.document_id)
                .join(document_acl, document_acl.c.document_id == documents.c.id)
                .where(
                    metadata_candidates.c.id == candidate_id,
                    metadata_candidates.c.state == "approved",
                    metadata_candidates.c.source_sha256
                    == document_versions.c.source_sha256,
                    document_versions.c.published.is_(True),
                    document_acl.c.profile == Profile.SPECIALIST.value,
                )
                .with_for_update(of=[metadata_candidates, document_versions])
            )
            candidate = connection.execute(candidate_query).one_or_none()
            if candidate is None:
                applied_during_wait = connection.execute(
                    visible_application
                ).one_or_none()
                if applied_during_wait is not None:
                    return _application_from_row(applied_during_wait)
                return None

            reviewed_draft = DocumentMetadataDraft.model_validate_json(
                json.dumps(candidate.reviewed_draft)
            )
            before = {
                "effective_from": candidate.effective_from.isoformat(),
                "effective_to": (
                    candidate.effective_to.isoformat()
                    if candidate.effective_to is not None
                    else None
                ),
                "replaces_id": candidate.replaces_id,
                "document_type": candidate.document_type,
                "document_number": candidate.document_number,
                "document_status": candidate.document_status,
            }
            values = {}
            _set_value(values, reviewed_draft.document_type, "document_type", 250)
            _set_value(values, reviewed_draft.document_number, "document_number", 100)
            _set_value(values, reviewed_draft.effective_from, "effective_from")
            _set_value(values, reviewed_draft.effective_to, "effective_to")
            _set_value(values, reviewed_draft.status, "document_status")

            replaces = reviewed_draft.replaces.value
            if replaces is not None:
                if len(replaces) > 100 or replaces == candidate.version_id:
                    raise ValueError("replaces must identify another published version")
                replacement_id = connection.execute(
                    select(document_versions.c.id).where(
                        document_versions.c.id == replaces,
                        document_versions.c.document_id == candidate.document_id,
                        document_versions.c.published.is_(True),
                    )
                ).scalar_one_or_none()
                if replacement_id is None:
                    raise ValueError(
                        "replaces must be resolved to a published version ID of the same document"
                    )
                values["replaces_id"] = replacement_id

            effective_from = values.get("effective_from", candidate.effective_from)
            effective_to = values.get("effective_to", candidate.effective_to)
            if effective_to is not None and effective_from >= effective_to:
                raise ValueError("effective_to must be later than effective_from")
            if not values:
                raise ValueError("approved draft has no values to apply")

            applied = {
                key: value.isoformat() if hasattr(value, "isoformat") else value
                for key, value in values.items()
            }
            changed_before = {key: before[key] for key in applied}
            version_update = connection.execute(
                update(document_versions)
                .where(
                    document_versions.c.id == candidate.version_id,
                    document_versions.c.source_sha256 == candidate.source_sha256,
                    document_versions.c.published.is_(True),
                )
                .values(**values)
            )
            if version_update.rowcount != 1:
                raise ValueError(
                    "Published version changed before metadata application"
                )
            application_id = uuid4()
            connection.execute(
                sa_insert(metadata_applications).values(
                    id=application_id,
                    candidate_id=candidate_id,
                    version_id=candidate.version_id,
                    source_sha256=candidate.source_sha256,
                    before_values=changed_before,
                    applied_values=applied,
                    applied_by=reviewer_id,
                )
            )
            candidate_update = connection.execute(
                update(metadata_candidates)
                .where(
                    metadata_candidates.c.id == candidate_id,
                    metadata_candidates.c.state == "approved",
                )
                .values(state="applied")
            )
            if candidate_update.rowcount != 1:
                raise ValueError("Metadata candidate changed before application")
            return MetadataApplication(
                id=application_id,
                candidate_id=candidate_id,
                version_id=candidate.version_id,
                source_sha256=candidate.source_sha256,
                before_values=changed_before,
                applied_values=applied,
                applied_by=reviewer_id,
                applied_at=connection.execute(
                    select(metadata_applications.c.applied_at).where(
                        metadata_applications.c.id == application_id
                    )
                ).scalar_one(),
            )


def _candidate_from_row(row) -> MetadataCandidate:
    keys = row._mapping.keys()
    return MetadataCandidate(
        id=row.id,
        version_id=row.version_id,
        source_sha256=row.source_sha256,
        prompt_version=row.prompt_version,
        schema_version=row.schema_version,
        model=row.model,
        draft=DocumentMetadataDraft.model_validate_json(json.dumps(row.draft)),
        state=row.state,
        created_at=row.created_at,
        document_id=row.document_id if "document_id" in keys else None,
        document_title=row.document_title if "document_title" in keys else None,
        document_number=row.document_number if "document_number" in keys else None,
        reviewed_draft=(
            DocumentMetadataDraft.model_validate_json(json.dumps(row.reviewed_draft))
            if row.reviewed_draft is not None
            else None
        ),
        decision_note=row.decision_note,
        decided_at=row.decided_at,
    )


def _application_from_row(row) -> MetadataApplication:
    return MetadataApplication(
        id=row.id,
        candidate_id=row.candidate_id,
        version_id=row.version_id,
        source_sha256=row.source_sha256,
        before_values=row.before_values,
        applied_values=row.applied_values,
        applied_by=row.applied_by,
        applied_at=row.applied_at,
    )


def _set_value(
    values: dict, candidate, key: str, max_length: int | None = None
) -> None:
    if candidate.value is None:
        return
    value = candidate.value
    if isinstance(value, str):
        value = value.strip()
        if not value or (max_length is not None and len(value) > max_length):
            raise ValueError(f"invalid approved metadata value: {key}")
    values[key] = value
