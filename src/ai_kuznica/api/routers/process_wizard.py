"""Read-only, ACL-filtered API for navigating published process graphs."""

from collections import defaultdict
from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import Engine

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import not_found
from ai_kuznica.api.schemas.citations import CitationResponse, render_citation
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.processes.adapters.postgres.stage_graph import ProcessGraphRepository


class ProcessOption(BaseModel):
    process_id: UUID
    scope: str
    name: str
    source_title: str
    version_id: str
    effective_from: date
    effective_to: date | None
    stages: int


class ProcessStep(BaseModel):
    position: int
    name: str
    facts: dict[str, list[str]]
    citations: list[CitationResponse]


class ProcessJourney(BaseModel):
    process_id: UUID
    scope: str
    name: str
    source_title: str
    version_id: str
    effective_from: date
    effective_to: date | None
    steps: list[ProcessStep]


def create_process_wizard_router(
    engine: Engine,
    graph_store: ProcessGraphRepository,
    registry: DocumentRegistry,
    sessions: PrincipalResolver | None,
    timezone: ZoneInfo,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/process-wizard", tags=["process-wizard"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]

    @router.get("/processes", response_model=list[ProcessOption])
    def processes(
        principal: AuthenticatedPrincipal,
        response: Response,
        as_of: date | None = None,
    ) -> list[ProcessOption]:
        selected_date = as_of or datetime.now(timezone).date()
        with engine.connect() as connection:
            stages = graph_store.visible_stages(
                connection, principal.profile, selected_date
            )
        groups: dict[tuple[UUID, str], list] = defaultdict(list)
        for stage in stages:
            groups[(stage.graph_id, stage.process_scope or "")].append(stage)
        options = []
        for (graph_id, name), rows in groups.items():
            first = rows[0]
            options.append(
                ProcessOption(
                    process_id=graph_id,
                    scope=name,
                    name=name or rows[0].document_title,
                    source_title=first.document_title,
                    version_id=first.version_id,
                    effective_from=first.effective_from,
                    effective_to=first.effective_to,
                    stages=len(rows),
                )
            )
        response.headers["Cache-Control"] = "no-store"
        return sorted(
            options, key=lambda option: (option.name.casefold(), option.version_id)
        )

    @router.get("/{process_id}", response_model=ProcessJourney)
    def journey(
        process_id: UUID,
        principal: AuthenticatedPrincipal,
        response: Response,
        as_of: date | None = None,
        scope: Annotated[str, Query(max_length=250)] = "",
    ) -> ProcessJourney:
        selected_date = as_of or datetime.now(timezone).date()
        with engine.connect() as connection:
            visible = graph_store.visible_stages(
                connection, principal.profile, selected_date
            )
            rows = [
                stage
                for stage in visible
                if stage.graph_id == process_id and (stage.process_scope or "") == scope
            ]
            if not rows:
                raise not_found()
            required = list(
                dict.fromkeys(
                    chunk_id for stage in rows for chunk_id in stage.evidence_chunk_ids
                )
            )
            citations = registry.get_citations(connection, required, principal.profile)
        today = datetime.now(timezone).date()
        steps = []
        for position, stage in enumerate(rows, start=1):
            facts: dict[str, list[str]] = {}
            evidence_ids: set[UUID] = {
                chunk_id
                for chunk_id in stage.evidence_chunk_ids
                if chunk_id in citations
            }
            for key, values in stage.facts.items():
                if key in {"stage_name", "process_scope"}:
                    continue
                safe_values = []
                for fact in values if isinstance(values, list) else []:
                    if not isinstance(fact, dict) or not fact.get("value"):
                        continue
                    evidence_id = fact.get("evidence_chunk_id")
                    if evidence_id and UUID(evidence_id) in citations:
                        safe_values.append(str(fact["value"]))
                        evidence_ids.add(UUID(evidence_id))
                if safe_values:
                    facts[key] = safe_values
            if not evidence_ids:
                continue
            rendered = [
                render_citation(citations[key], today)
                for key in sorted(evidence_ids)
                if key in citations
            ]
            steps.append(
                ProcessStep(
                    position=position,
                    name=stage.stage_name,
                    facts=facts,
                    citations=rendered,
                )
            )
        if not steps:
            raise not_found()
        first = rows[0]
        response.headers["Cache-Control"] = "no-store"
        return ProcessJourney(
            process_id=process_id,
            scope=scope,
            name=first.process_scope or first.document_title,
            source_title=first.document_title,
            version_id=first.version_id,
            effective_from=first.effective_from,
            effective_to=first.effective_to,
            steps=steps,
        )

    return router
