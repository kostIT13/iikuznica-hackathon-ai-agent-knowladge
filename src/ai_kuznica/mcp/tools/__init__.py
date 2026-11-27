"""MCP tool groups split by business capability."""

from fastmcp import FastMCP

from ai_kuznica.mcp.services import McpServices
from ai_kuznica.mcp.tools.documents import register_document_tools
from ai_kuznica.mcp.tools.processes import register_process_tools
from ai_kuznica.mcp.tools.search import register_search_tools


def register_tools(server: FastMCP, services: McpServices) -> None:
    register_search_tools(server, services)
    register_document_tools(server, services)
    register_process_tools(server, services)
