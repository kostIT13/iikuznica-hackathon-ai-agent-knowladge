from datetime import date
from decimal import Decimal, InvalidOperation

from fastmcp import Context, FastMCP

from ai_kuznica.api.schemas.citations import render_citation
from ai_kuznica.mcp.services import McpServices
from ai_kuznica.mcp.tools.context import local_today, principal_for_context
from ai_kuznica.processes.application.signatory import resolve_signatory


def register_process_tools(server: FastMCP, services: McpServices) -> None:
    @server.tool
    def find_signatory(
        contract_type: str,
        legal_entity: str,
        amount: str | None = None,
        as_of: date | None = None,
        ctx: Context = None,  # type: ignore[assignment]
    ) -> dict[str, object]:
        """Find the authorized signatory and supporting citations."""
        if not contract_type.strip() or len(contract_type) > 200:
            raise ValueError("contract_type must contain 1 to 200 characters")
        if not legal_entity.strip() or len(legal_entity) > 200:
            raise ValueError("legal_entity must contain 1 to 200 characters")
        try:
            parsed_amount = Decimal(amount) if amount is not None else None
        except InvalidOperation:
            raise ValueError("amount must be a decimal number") from None
        if parsed_amount is not None and (
            not parsed_amount.is_finite() or parsed_amount < 0
        ):
            raise ValueError("amount must be a finite non-negative number")
        principal = principal_for_context(ctx, services.sessions)
        with services.engine.connect() as connection:
            decision = resolve_signatory(
                connection,
                services.registry,
                services.signatory_rules,
                principal.profile,
                contract_type.strip(),
                legal_entity.strip(),
                as_of or local_today(services.timezone),
                parsed_amount,
            )
        current_date = local_today(services.timezone)
        return {
            "status": decision.status,
            "role": decision.role,
            "citations": [
                render_citation(citation, current_date).model_dump(mode="json")
                for citation in decision.citations
            ],
        }
