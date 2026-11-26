"""Idempotent storage of unapproved signing-matrix extraction batches."""

import json
from uuid import UUID, uuid4

from sqlalchemy import Engine, exists, select
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.schema import (
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.processes.extraction.adapters.postgres.schema import (
    signatory_matrix_candidates,
)
from ai_kuznica.processes.extraction.application.extract import SIGNATORY_PROMPT_VERSION
from ai_kuznica.processes.extraction.domain.candidates import SigningMatrixCandidate
from ai_kuznica.processes.extraction.domain.drafts import SigningMatrixDrafts
from ai_kuznica.processes.extraction.domain.tables import TableParseIssue
from ai_kuznica.processes.extraction.ports.candidates import SigningMatrixSource

SIGNATORY_SCHEMA_VERSION = 1


class PostgresSigningMatrixCandidateStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def source_for_extraction(self, version_id: str) -> SigningMatrixSource | None:
        authorized = exists(
            select(1)
            .select_from(documents.join(document_acl))
            .where(
                documents.c.id == document_versions.c.document_id,
                document_acl.c.document_id == documents.c.id,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
        )
        query = select(
            document_versions.c.id.label("version_id"),
            document_versions.c.source_path,
            document_versions.c.source_sha256,
        ).where(
            document_versions.c.id == version_id,
            document_versions.c.published.is_(True),
            document_versions.c.source_sha256.is_not(None),
            authorized,
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        return SigningMatrixSource(**row._mapping) if row else None

    def create_pending(
        self,
        version_id: str,
        source_sha256: str,
        model: str,
        drafts: SigningMatrixDrafts,
        parse_issues: tuple[TableParseIssue, ...],
    ) -> SigningMatrixCandidate:
        specialist_source = exists(
            select(1)
            .select_from(document_versions.join(documents).join(document_acl))
            .where(
                document_versions.c.id == version_id,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256 == source_sha256,
                document_acl.c.document_id == documents.c.id,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
        )
        with self._engine.begin() as connection:
            if not connection.scalar(select(specialist_source)):
                raise ValueError(
                    "Published specialist-accessible source changed or is missing"
                )
            statement = (
                insert(signatory_matrix_candidates)
                .values(
                    id=uuid4(),
                    version_id=version_id,
                    source_sha256=source_sha256,
                    prompt_version=SIGNATORY_PROMPT_VERSION,
                    schema_version=SIGNATORY_SCHEMA_VERSION,
                    model=model[:200],
                    draft=drafts.model_dump(mode="json"),
                    parse_issues=[issue.__dict__ for issue in parse_issues],
                )
                .on_conflict_do_nothing(
                    constraint="uq_signatory_candidate_source_prompt_schema"
                )
            )
            connection.execute(statement)
            row = connection.execute(
                select(signatory_matrix_candidates).where(
                    signatory_matrix_candidates.c.version_id == version_id,
                    signatory_matrix_candidates.c.source_sha256 == source_sha256,
                    signatory_matrix_candidates.c.model == model[:200],
                    signatory_matrix_candidates.c.prompt_version
                    == SIGNATORY_PROMPT_VERSION,
                    signatory_matrix_candidates.c.schema_version
                    == SIGNATORY_SCHEMA_VERSION,
                )
            ).one()
        return _candidate(row)

    def get_for_specialist(self, candidate_id: UUID) -> SigningMatrixCandidate | None:
        query = (
            select(signatory_matrix_candidates)
            .join(
                document_versions,
                document_versions.c.id == signatory_matrix_candidates.c.version_id,
            )
            .join(documents, documents.c.id == document_versions.c.document_id)
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .where(
                signatory_matrix_candidates.c.id == candidate_id,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256
                == signatory_matrix_candidates.c.source_sha256,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        return _candidate(row) if row else None


def _candidate(row) -> SigningMatrixCandidate:
    return SigningMatrixCandidate(
        id=row.id,
        version_id=row.version_id,
        source_sha256=row.source_sha256,
        prompt_version=row.prompt_version,
        schema_version=row.schema_version,
        model=row.model,
        draft=SigningMatrixDrafts.model_validate_json(json.dumps(row.draft)),
        parse_issues=tuple(TableParseIssue(**issue) for issue in row.parse_issues),
        created_at=row.created_at,
    )
