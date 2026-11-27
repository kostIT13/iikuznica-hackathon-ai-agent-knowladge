from datetime import date

from fastmcp import Context, FastMCP

from ai_kuznica.api.schemas.citations import render_citation
from ai_kuznica.mcp.services import McpServices
from ai_kuznica.mcp.tools.context import local_today, principal_for_context


def register_search_tools(server: FastMCP, services: McpServices) -> None:
    @server.tool
    def search_documents(
        query: str,
        as_of: date | None = None,
        limit: int = 10,
        ctx: Context = None,  # type: ignore[assignment]
    ) -> dict[str, object]:
        """Search documents visible to the authenticated demo profile."""
        if not query.strip() or len(query) > 4000:
            raise ValueError("query must contain 1 to 4000 non-whitespace characters")
        if not 1 <= limit <= 20:
            raise ValueError("limit must be between 1 and 20")
        principal = principal_for_context(ctx, services.sessions)
        selected_date = as_of or local_today(services.timezone)
        result = services.search.search(
            query.strip(), principal.profile, selected_date, limit
        )
        current_date = local_today(services.timezone)
        return {
            "mode": result.mode,
            "as_of": selected_date.isoformat(),
            "citations": [
                render_citation(citation, current_date).model_dump(mode="json")
                for citation in result.citations
            ],
        }
