# MCP server integration research — 2026-11-28

## Decision

Use the standalone FastMCP Python package and mount its stateless HTTP app under
the existing FastAPI `/mcp` path. Keep MCP as an adapter: tool handlers delegate
to the current document search, registry and signatory application services.
This avoids duplicating retrieval, temporal version filtering or ACL rules.

## Authentication boundary

The existing browser session uses an HttpOnly cookie and does not return its
opaque token to clients. MCP clients need an explicit bearer credential, so the
API issues a separate demo session through `/api/v1/demo/mcp-session`. The same
session table, eight-hour lifetime, revocation operation and principal resolver
are reused. FastMCP's `TokenVerifier` rejects missing, invalid, expired and
revoked tokens; each tool also resolves the bearer token to a current principal
before invoking a service. No OIDC or external identity provider is introduced.

## Package and protocol choice

The project uses FastMCP 4.2.6 (`fastmcp>=4.2,<5`) with its stateless HTTP
transport. FastMCP 4 is the current stable line and negotiates protocol versions
with clients; the server is mounted in FastAPI rather than deployed as another
container. Stateless transport also avoids storing per-client MCP protocol
sessions in this single-process demo environment.

References checked on 2026-11-28:

- FastMCP 4 release notes: https://blog.gofastmcp.com/3mufbh2vcv22o
- FastMCP documentation: https://gofastmcp.com/
- MCP Python SDK docs: https://py.sdk.modelcontextprotocol.io/

## Tool boundaries

- `search_documents` delegates to `DocumentSearch.search` with the resolved
  profile and existing hybrid/exact logic.
- `get_active_edition` reads only profile-authorized versions from
  `DocumentRegistry` and filters them by the effective date.
- `get_citation` performs an ACL-scoped citation lookup and returns the same
  not-found status for hidden and nonexistent chunk identifiers.
- `find_signatory` delegates to the deterministic signatory resolver and
  returns its supporting citations.

The MCP session exchange and server adapter are implemented. The local MCP
client smoke passed all 13 checks, including discovery, tool schemas, visible
search, specialist-only edition and citation access, employee denial, signatory
tool execution, and missing/invalid/expired/revoked bearer tokens. The
redacted run record is
[`runs/mcp-smoke-20261128.json`](runs/mcp-smoke-20261128.json); the executable
scenario is [`evaluate_mcp_smoke.py`](evaluate_mcp_smoke.py). Remaining work is
public endpoint/deployment hardening and external-client compatibility; the
local full UI and remote hosted endpoint were not exercised.
