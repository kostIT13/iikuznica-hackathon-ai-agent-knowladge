# Deployment options for MCP endpoint — 2026-11-28

## Scope

This is an initial architecture comparison for plan step 34.4. It uses official hosting documentation and the repository's current runtime shape. No account, pricing quote, region selection, deployment, provider credentials, or public endpoint was tested. The only dataset in scope is synthetic.

## Repository constraints

- Frontend: Vite static SPA, TypeScript/React.
- Backend: containerized FastAPI with FastMCP stateless HTTP on `/mcp`.
- Backend runtime also includes CPU BGE-M3 inference, document extraction dependencies, PostgreSQL/Qdrant clients, and SSE/API routes.
- PostgreSQL and Qdrant are stateful data services and must be private/managed or separately operated with tested backups; they should not be exposed to browser clients.
- Hosted MCP validation requires HTTPS, Bearer auth, access-control checks, rate/timeout limits, and a remote MCP client.

## Official platform documentation reviewed

- Vercel documents Python runtime support, including FastAPI and streamed responses: [Python runtime](https://vercel.com/docs/functions/runtimes/python), [function limits](https://vercel.com/docs/functions/limitations), [streaming functions](https://vercel.com/docs/functions/streaming-functions).
- Render documents Docker-capable web services, public/custom domains and configurable service ports: [Web Services](https://render.com/docs/web-services). It documents persistent disks and their plan restrictions; the service filesystem should not be treated as durable storage by default: [Persistent Disks](https://render.com/docs/disks).

## Assessment (inference)

Vercel is a plausible candidate for the static frontend. Its Python runtime means it can also be evaluated for the API, but the project's bundled model/runtime dependencies, initialization time, CPU and memory profile, streaming/MCP transport behavior and function constraints have not been measured there. Do not assume it is a good fit for the entire backend from framework compatibility alone.

A Docker web service is a useful first comparison for FastAPI/MCP because the API already ships as a container and includes local model inference. Render is one documented candidate, not a selected provider. Before selecting, compare current plan price, supported region, image/build constraints, CPU/RAM, cold start, persistent storage needs, SSE/MCP behavior and private network connectivity to PostgreSQL/Qdrant.

Initial topology to evaluate:

1. Vercel or another static host for the web client.
2. A Docker-capable API service for FastAPI/MCP and BGE-M3.
3. Private managed PostgreSQL and Qdrant in a compatible region.
4. Durable private object storage for originals/backups if required by the chosen product flow.

No host/region or price has been approved. The topology is a shortlist for a synthetic staging evaluation, not an instruction to deploy publicly.

## Decision gates

1. Confirm dataset remains synthetic and secrets are provisioned outside Git.
2. Select compatible region/networking for API, PostgreSQL and Qdrant.
3. Benchmark cold start, memory, CPU latency and image size with the real API image.
4. Verify MCP Streamable HTTP/stateless transport and web SSE through proxy/TLS.
5. Add rate limits to session issuance and MCP requests; enforce timeout/body-size limits.
6. Prove external HTTPS ACL/token-expiry/revocation checks and backup/restore/rollback.

## Outcome

34.4.1 design baseline is documented. Provider and region selection, platform configuration, abuse-control implementation and hosted acceptance remain open as 34.4.2–34.4.4.
