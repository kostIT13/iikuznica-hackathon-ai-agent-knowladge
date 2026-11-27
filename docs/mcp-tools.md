# MCP tools

MCP exposes the document assistant to a second client over the FastMCP HTTP
transport at `http://localhost:8000/mcp`. It is mounted in the existing API
process and reuses the same PostgreSQL, Qdrant, embedding and application
services as the browser API.

## Authentication

The browser session endpoint returns an HttpOnly cookie, which is not suitable
for an external MCP client. Create a dedicated bearer session with
`POST /api/v1/demo/mcp-session` and JSON body `{"code":"<demo-code>"}`. The
response contains an opaque `access_token`, profile, token type and lifetime.
Send the token as `Authorization: Bearer <access_token>` on every MCP request.
The endpoint returns `Cache-Control: no-store`; clients should keep the token
in their local secret store and must not log it.

MCP tokens are regular demo sessions: they expire after eight hours and can be
revoked using `POST /api/v1/demo/logout` with the same bearer token. The MCP
token verifier checks the session store on each request, and each tool resolves
the principal again before accessing data. Revoked, expired and unknown tokens
are rejected. No separate MCP user registry or ACL is introduced.

## Tools

| Tool | Inputs | Behavior |
| --- | --- | --- |
| `search_documents` | `query`, optional `as_of`, `limit` | Calls the existing exact/hybrid search service and returns visible citations. |
| `get_active_edition` | `document_id`, optional `as_of` | Returns active versions visible under the caller's document ACL. |
| `get_citation` | `chunk_id` | Returns citation details only when the caller can access that chunk; hidden and unknown IDs share `not_found`. |
| `find_signatory` | `contract_type`, `legal_entity`, optional decimal `amount` and `as_of` | Calls the existing deterministic signatory resolver and returns its status and cited evidence. |

All date defaults use the configured organization timezone. Tool responses
reuse the API citation representation, including version, locator, excerpt and
source link. The current iteration does not expose mutation, document upload,
metadata publication or arbitrary SQL tools over MCP.

## Local smoke setup

1. Start the Compose services and wait for `GET /health/ready` to report ready.
2. Request a token from `POST http://localhost:8000/api/v1/demo/mcp-session`.
3. Configure an MCP client with endpoint `http://localhost:8000/mcp` and the
   returned bearer token.
4. Discover the four tools and call a search, citation lookup, active-edition
   lookup and signatory lookup. Repeat with the employee and specialist demo
   profiles to check that inaccessible data remains hidden.

For Docker Compose deployments, connect to the API service over the Compose
network using `http://api:8000/mcp`; for clients on the host, use port 8000.

## Local verification

The synthetic local MCP client smoke discovered exactly the four documented
tools and called search, edition, citation and signatory operations. The
specialist could read the specialist-only P-07 edition and its citation; the
employee received `not_found` for both lookups. Missing, invalid, expired and
revoked bearer tokens were rejected. All 13 checks passed; the report records
only booleans and counts, without tokens or document excerpts:
[`MCP smoke run`](../research/mcp/runs/mcp-smoke-20261128.json).
