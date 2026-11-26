"""Idempotent storage for unapproved process-stage candidate batches."""

import json
from uuid import uuid4

from sqlalchemy import Engine, exists, select
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.schema import (
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.processes.extraction.adapters.postgres.stage_schema import (
    process_stage_candidates,
)
from ai_kuznica.processes.extraction.application.extract_stages import (
    PROCESS_STAGE_PROMPT_VERSION,
)
from ai_kuznica.processes.extraction.domain.stage_candidates import (
    ProcessStageCandidate,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import ProcessStageDrafts
from ai_kuznica.processes.extraction.domain.stages import ProcessParagraphIssue
from ai_kuznica.processes.extraction.ports.stage_candidates import ProcessStageSource

PROCESS_STAGE_SCHEMA_VERSION = 1


class PostgresProcessStageCandidateStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def source_for_extraction(self, version_id: str) -> ProcessStageSource | None:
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
        return ProcessStageSource(**row._mapping) if row else None

    def create_pending(
        self,
        version_id: str,
        source_sha256: str,
        model: str,
        drafts: ProcessStageDrafts,
        parse_issues: tuple[ProcessParagraphIssue, ...],
    ) -> ProcessStageCandidate:
        authorized = exists(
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
            if not connection.scalar(select(authorized)):
                raise ValueError(
                    "Published specialist-accessible source changed or is missing"
                )
            connection.execute(
                insert(process_stage_candidates)
                .values(
                    id=uuid4(),
                    version_id=version_id,
                    source_sha256=source_sha256,
                    prompt_version=PROCESS_STAGE_PROMPT_VERSION,
                    schema_version=PROCESS_STAGE_SCHEMA_VERSION,
                    model=model[:200],
                    drafts=drafts.model_dump(mode="json"),
                    parse_issues=[issue.__dict__ for issue in parse_issues],
                )
                .on_conflict_do_nothing(
                    constraint="uq_process_stage_source_prompt_schema"
                )
            )
            row = connection.execute(
                select(process_stage_candidates).where(
                    process_stage_candidates.c.version_id == version_id,
                    process_stage_candidates.c.source_sha256 == source_sha256,
                    process_stage_candidates.c.model == model[:200],
                    process_stage_candidates.c.prompt_version
                    == PROCESS_STAGE_PROMPT_VERSION,
                    process_stage_candidates.c.schema_version
                    == PROCESS_STAGE_SCHEMA_VERSION,
                )
            ).one()
        return ProcessStageCandidate(
            id=row.id,
            version_id=row.version_id,
            source_sha256=row.source_sha256,
            prompt_version=row.prompt_version,
            schema_version=row.schema_version,
            model=row.model,
            drafts=ProcessStageDrafts.model_validate_json(json.dumps(row.drafts)),
            parse_issues=tuple(
                ProcessParagraphIssue(**issue) for issue in row.parse_issues
            ),
            created_at=row.created_at,
        )
