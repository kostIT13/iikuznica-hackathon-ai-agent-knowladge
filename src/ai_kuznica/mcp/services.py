from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import Engine

from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.processes.adapters.postgres.signatory import PostgresSignatoryRuleStore
from ai_kuznica.retrieval.application.search import DocumentSearch


@dataclass(frozen=True)
class McpServices:
    engine: Engine
    registry: DocumentRegistry
    search: DocumentSearch
    sessions: PrincipalResolver
    signatory_rules: PostgresSignatoryRuleStore
    timezone: ZoneInfo
