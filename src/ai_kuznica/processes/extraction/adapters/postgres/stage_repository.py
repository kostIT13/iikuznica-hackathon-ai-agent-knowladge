"""Idempotent storage for unapproved process-stage candidate batches."""

import json
from uuid import UUID, uuid4

from sqlalchemy import Engine, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.schema import (
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.processes.adapters.postgres.stage_graph_schema import process_graphs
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
from ai_kuznica.processes.extraction.ports.stage_candidates import (
    ProcessStageSource,
    StageDecision,
    StageReviewContext,
)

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
        return _candidate(row)

    def for_specialist(
        self, offset: int, limit: int, state: str
    ) -> list[ProcessStageCandidate]:
        query = (
            select(
                process_stage_candidates,
                documents.c.id.label("document_id"),
                documents.c.title.label("document_title"),
                process_graphs.c.id.is_not(None).label("graph_published"),
            )
            .join(
                document_versions,
                document_versions.c.id == process_stage_candidates.c.version_id,
            )
            .join(documents, documents.c.id == document_versions.c.document_id)
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .outerjoin(
                process_graphs,
                process_graphs.c.candidate_id == process_stage_candidates.c.id,
            )
            .where(
                process_stage_candidates.c.state == state,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256
                == process_stage_candidates.c.source_sha256,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
            .order_by(
                process_stage_candidates.c.created_at,
                process_stage_candidates.c.id,
            )
            .offset(offset)
            .limit(limit + 1)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(query).all()
        return [_candidate(row) for row in rows]

    def reviewable_for_specialist(
        self, candidate_id: UUID
    ) -> StageReviewContext | None:
        query = (
            select(
                process_stage_candidates,
                document_versions.c.source_path,
                document_versions.c.source_sha256.label("current_source_sha256"),
                documents.c.id.label("document_id"),
                documents.c.title.label("document_title"),
                process_graphs.c.id.is_not(None).label("graph_published"),
            )
            .join(
                document_versions,
                document_versions.c.id == process_stage_candidates.c.version_id,
            )
            .join(documents, documents.c.id == document_versions.c.document_id)
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .outerjoin(
                process_graphs,
                process_graphs.c.candidate_id == process_stage_candidates.c.id,
            )
            .where(
                process_stage_candidates.c.id == candidate_id,
                process_stage_candidates.c.state == "pending",
                document_versions.c.published.is_(True),
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
        )
        with self._engine.connect() as connection:
            row = connection.execute(query).one_or_none()
        if row is None:
            return None
        return StageReviewContext(
            _candidate(row), row.source_path, row.current_source_sha256
        )

    def record_decision(
        self,
        candidate_id: UUID,
        source_sha256: str,
        reviewer_id: str,
        decision: str,
        reviewed_drafts: ProcessStageDrafts | None,
        note: str | None,
    ) -> StageDecision | None:
        authorized = exists(
            select(1)
            .select_from(document_versions.join(documents).join(document_acl))
            .where(
                document_versions.c.id == process_stage_candidates.c.version_id,
                document_versions.c.published.is_(True),
                document_versions.c.source_sha256 == source_sha256,
                document_acl.c.document_id == documents.c.id,
                document_acl.c.profile == Profile.SPECIALIST.value,
            )
        )
        with self._engine.begin() as connection:
            row = connection.execute(
                update(process_stage_candidates)
                .where(
                    process_stage_candidates.c.id == candidate_id,
                    process_stage_candidates.c.state == "pending",
                    process_stage_candidates.c.source_sha256 == source_sha256,
                    authorized,
                )
                .values(
                    state=decision,
                    reviewed_drafts=(
                        reviewed_drafts.model_dump(mode="json")
                        if reviewed_drafts is not None
                        else None
                    ),
                    decision_note=note,
                    decided_at=func.clock_timestamp(),
                    decided_by=reviewer_id,
                )
                .returning(
                    process_stage_candidates.c.id,
                    process_stage_candidates.c.state,
                    process_stage_candidates.c.decided_at,
                    process_stage_candidates.c.decided_by,
                    process_stage_candidates.c.decision_note,
                    process_stage_candidates.c.reviewed_drafts,
                )
            ).one_or_none()
        if row is None:
            return None
        return StageDecision(
            row.id,
            row.state,
            row.decided_at,
            row.decided_by,
            row.decision_note,
            (
                ProcessStageDrafts.model_validate_json(json.dumps(row.reviewed_drafts))
                if row.reviewed_drafts is not None
                else None
            ),
        )


def _candidate(row) -> ProcessStageCandidate:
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
        state=row.state,
        reviewed_drafts=(
            ProcessStageDrafts.model_validate_json(json.dumps(row.reviewed_drafts))
            if row.reviewed_drafts is not None
            else None
        ),
        decision_note=row.decision_note,
        decided_at=row.decided_at,
        decided_by=row.decided_by,
        document_id=getattr(row, "document_id", None),
        document_title=getattr(row, "document_title", None),
        graph_published=getattr(row, "graph_published", False),
    )
