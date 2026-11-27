from datetime import date
from uuid import UUID

from fastmcp import Context, FastMCP

from ai_kuznica.api.schemas.citations import render_citation
from ai_kuznica.mcp.services import McpServices
from ai_kuznica.mcp.tools.context import local_today, principal_for_context


def register_document_tools(server: FastMCP, services: McpServices) -> None:
    @server.tool
    def get_active_edition(
        document_id: str,
        as_of: date | None = None,
        ctx: Context = None,  # type: ignore[assignment]
    ) -> dict[str, object]:
        """Return the active edition for a document visible to the caller."""
        if not document_id.strip() or len(document_id) > 200:
            raise ValueError("document_id must contain 1 to 200 characters")
        principal = principal_for_context(ctx, services.sessions)
        selected_date = as_of or local_today(services.timezone)
        versions = services.registry.list_versions(
            document_id.strip(), principal.profile
        )
        active = [
            version
            for version in versions
            if version.effective_from <= selected_date
            and (version.effective_to is None or selected_date < version.effective_to)
        ]
        return {
            "document_id": document_id.strip(),
            "as_of": selected_date.isoformat(),
            "status": "found" if active else "not_found",
            "editions": [
                {
                    "version_id": version.version_id,
                    "effective_from": version.effective_from.isoformat(),
                    "effective_to": version.effective_to.isoformat()
                    if version.effective_to
                    else None,
                    "document_type": version.document_type,
                    "document_number": version.document_number,
                    "preview_chunk_id": str(version.preview_chunk_id)
                    if version.preview_chunk_id
                    else None,
                }
                for version in active
            ],
        }

    @server.tool
    def get_citation(
        chunk_id: str,
        ctx: Context = None,  # type: ignore[assignment]
    ) -> dict[str, object]:
        """Fetch a citation only when its document is visible to the caller."""
        try:
            parsed_id = UUID(chunk_id)
        except ValueError:
            raise ValueError("chunk_id must be a UUID") from None
        principal = principal_for_context(ctx, services.sessions)
        citation = services.registry.get_citation(parsed_id, principal.profile)
        if citation is None:
            return {"status": "not_found"}
        return {
            "status": "found",
            "citation": render_citation(
                citation, local_today(services.timezone)
            ).model_dump(mode="json"),
        }
