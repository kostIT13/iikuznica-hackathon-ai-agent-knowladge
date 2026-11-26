"""Publish approved process drafts and load scoped stages for chat."""

import json
from dataclasses import dataclass
from datetime import date
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import Connection, Engine, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.constants import IMPORT_LOCK_ID
from ai_kuznica.documents.adapters.postgres.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.processes.adapters.postgres.stage_graph_schema import (
    process_graph_stages,
    process_graphs,
)
from ai_kuznica.processes.domain.stages import ProcessStageRecord
from ai_kuznica.processes.extraction.adapters.postgres.stage_schema import (
    process_stage_candidates,
)
from ai_kuznica.processes.extraction.domain.stage_drafts import (
    ProcessStageDrafts,
)


@dataclass(frozen=True)
class StageGraphPublication:
    graph_id: UUID
    version_id: str
    stages: int
    published_at: object


class ProcessGraphRepository:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def publish_candidate(
        self, candidate_id: UUID, publisher_id: str
    ) -> StageGraphPublication | None:
        with self._engine.begin() as connection:
            connection.execute(
                select(func.pg_advisory_xact_lock_shared(IMPORT_LOCK_ID))
            )
            row = connection.execute(
                select(
                    process_stage_candidates.c.id,
                    process_stage_candidates.c.version_id,
                    process_stage_candidates.c.source_sha256,
                    process_stage_candidates.c.reviewed_drafts,
                    document_versions.c.document_id,
                    document_versions.c.document_status,
                    document_versions.c.effective_from,
                    document_versions.c.effective_to,
                    documents.c.title,
                )
                .join(
                    document_versions,
                    document_versions.c.id == process_stage_candidates.c.version_id,
                )
                .join(documents, documents.c.id == document_versions.c.document_id)
                .join(document_acl, document_acl.c.document_id == documents.c.id)
                .where(
                    process_stage_candidates.c.id == candidate_id,
                    process_stage_candidates.c.state == "approved",
                    process_stage_candidates.c.reviewed_drafts.is_not(None),
                    document_versions.c.published.is_(True),
                    document_versions.c.source_sha256
                    == process_stage_candidates.c.source_sha256,
                    document_versions.c.document_status == "active",
                    documents.c.owner_id.is_not(None),
                    document_acl.c.profile == Profile.SPECIALIST.value,
                )
            ).one_or_none()
            if row is None:
                return None

            graph_id = candidate_id
            existing = connection.execute(
                select(process_graphs.c.published_at).where(
                    process_graphs.c.candidate_id == candidate_id,
                    process_graphs.c.source_sha256 == row.source_sha256,
                )
            ).one_or_none()
            if existing is not None:
                count = connection.scalar(
                    select(func.count())
                    .select_from(process_graph_stages)
                    .where(process_graph_stages.c.graph_id == graph_id)
                )
                return StageGraphPublication(
                    graph_id, row.version_id, count or 0, existing.published_at
                )

            drafts = ProcessStageDrafts.model_validate_json(
                json.dumps(row.reviewed_drafts)
            )
            if not drafts.stages:
                raise ValueError("Approved process draft contains no stages")
            prepared = []
            for position, stage in enumerate(drafts.stages):
                facts = _stage_facts(stage)
                evidence_ids: list[UUID] = []
                flat_facts = [fact for items in facts.values() for fact in items]
                for fact in flat_facts:
                    evidence = fact["evidence"]
                    locator_query = select(chunks.c.id, chunks.c.excerpt).where(
                        chunks.c.version_id == row.version_id,
                        chunks.c.section == evidence["section"],
                        chunks.c.locator_part == evidence["part"],
                        chunks.c.parent_chunk_id.is_not(None),
                    )
                    if evidence["page"] is None:
                        locator_query = locator_query.where(chunks.c.page.is_(None))
                    else:
                        locator_query = locator_query.where(
                            chunks.c.page == evidence["page"]
                        )
                    matches = connection.execute(locator_query).all()
                    if (
                        len(matches) != 1
                        or evidence["source_quote"] not in matches[0].excerpt
                    ):
                        raise ValueError(
                            "Reviewed process evidence has no matching numbered source chunk"
                        )
                    fact["evidence_chunk_id"] = str(matches[0].id)
                    evidence_ids.append(matches[0].id)
                unique_ids = list(dict.fromkeys(evidence_ids))
                if not unique_ids:
                    raise ValueError("Every published process stage requires evidence")
                name_evidence = stage.stage_name.evidence
                stage_id = uuid5(
                    NAMESPACE_URL,
                    f"urn:ai-kuznica:process-stage:{candidate_id}:{position}",
                )
                prepared.append(
                    {
                        "id": stage_id,
                        "graph_id": graph_id,
                        "position": position,
                        "section": name_evidence.section,
                        "locator_part": name_evidence.part,
                        "page": name_evidence.page,
                        "stage_name": stage.stage_name.value,
                        "process_scope": (
                            stage.process_scope.value if stage.process_scope else None
                        ),
                        "facts": facts,
                        "evidence_chunk_ids": [str(item) for item in unique_ids],
                    }
                )

            connection.execute(
                insert(process_graphs).values(
                    id=graph_id,
                    document_id=row.document_id,
                    version_id=row.version_id,
                    candidate_id=candidate_id,
                    source_sha256=row.source_sha256,
                    published_by=publisher_id,
                )
            )
            connection.execute(process_graph_stages.insert(), prepared)
            published_at = connection.scalar(
                select(process_graphs.c.published_at).where(
                    process_graphs.c.id == graph_id
                )
            )
        return StageGraphPublication(
            graph_id, row.version_id, len(prepared), published_at
        )

    def visible_stages(
        self,
        connection: Connection,
        profile: Profile,
        on_date: date,
        process_scope: str | None = None,
    ) -> list[ProcessStageRecord]:
        query = (
            select(
                process_graph_stages,
                process_graphs.c.id.label("graph_id"),
                process_graphs.c.document_id,
                process_graphs.c.version_id,
                documents.c.title.label("document_title"),
                document_versions.c.effective_from,
                document_versions.c.effective_to,
            )
            .join(
                process_graphs, process_graphs.c.id == process_graph_stages.c.graph_id
            )
            .join(documents, documents.c.id == process_graphs.c.document_id)
            .join(
                document_versions, document_versions.c.id == process_graphs.c.version_id
            )
            .join(document_acl, document_acl.c.document_id == documents.c.id)
            .where(
                document_acl.c.profile == profile.value,
                document_versions.c.published.is_(True),
                document_versions.c.document_status == "active",
                document_versions.c.source_sha256 == process_graphs.c.source_sha256,
                process_graphs.c.published_at <= func.clock_timestamp(),
                document_versions.c.effective_from <= on_date,
                or_(
                    document_versions.c.effective_to.is_(None),
                    on_date < document_versions.c.effective_to,
                ),
            )
            .order_by(process_graphs.c.document_id, process_graph_stages.c.position)
            .limit(1000)
        )
        if process_scope:
            query = query.where(
                func.lower(documents.c.title).contains(process_scope.lower())
                | func.lower(process_graph_stages.c.process_scope).contains(
                    process_scope.lower()
                )
            )
        rows = connection.execute(query).mappings()
        return [
            ProcessStageRecord(
                id=row.id,
                graph_id=row.graph_id,
                document_id=row.document_id,
                document_title=row.document_title,
                version_id=row.version_id,
                effective_from=row.effective_from,
                effective_to=row.effective_to,
                section=row.section,
                part=row.locator_part,
                page=row.page,
                stage_name=row.stage_name,
                process_scope=row.process_scope,
                facts=row.facts,
                evidence_chunk_ids=tuple(UUID(item) for item in row.evidence_chunk_ids),
            )
            for row in rows
        ]


def _stage_facts(stage) -> dict[str, list[dict]]:
    values = {
        "stage_name": [stage.stage_name],
        "process_scope": [stage.process_scope] if stage.process_scope else [],
        "responsible": stage.responsible,
        "participants": stage.participants,
        "preconditions": stage.preconditions,
        "inputs": stage.inputs,
        "decision_or_transition": stage.decision_or_transition,
        "outputs": stage.outputs,
        "deadlines": stage.deadlines,
        "return_conditions": stage.return_conditions,
        "exceptions": stage.exceptions,
    }
    return {
        name: [fact.model_dump(mode="json") for fact in items]
        for name, items in values.items()
    }
