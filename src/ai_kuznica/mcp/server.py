from zoneinfo import ZoneInfo

from fastmcp import FastMCP
from sqlalchemy import Engine

from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.mcp.auth import DemoSessionTokenVerifier
from ai_kuznica.mcp.services import McpServices
from ai_kuznica.mcp.tools import register_tools
from ai_kuznica.processes.adapters.postgres.signatory import PostgresSignatoryRuleStore
from ai_kuznica.retrieval.application.search import DocumentSearch


def create_mcp_app(
    *,
    engine: Engine,
    registry: DocumentRegistry,
    search: DocumentSearch,
    sessions: PrincipalResolver,
    signatory_rules: PostgresSignatoryRuleStore,
    timezone: ZoneInfo,
):
    server = FastMCP(
        "ИИ Кузница",
        instructions=(
            "Search corporate documents and retrieve answers supported by citations. "
            "Every tool uses the caller's active demo profile and document ACL."
        ),
        version="0.1.0",
        auth=DemoSessionTokenVerifier(sessions),
        mask_error_details=True,
    )
    register_tools(
        server,
        McpServices(
            engine=engine,
            registry=registry,
            search=search,
            sessions=sessions,
            signatory_rules=signatory_rules,
            timezone=timezone,
        ),
    )
    return server.http_app(path="/", transport="http", stateless_http=True)
