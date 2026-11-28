# MCP deployment and operations

**Status:** an OCI Always Free ARM64 profile is prepared for a synthetic demo.
No OCI account, VM, region or public URL has been provisioned. The current MCP
server is local-only as part of the FastAPI Compose service at
`http://localhost:8000/mcp`.

This document records the deployment architecture and security gates for step
34.4. It does not publish a service or create cloud credentials.

## 1. Hosting boundary

The app is a containerized FastAPI service with mounted FastMCP stateless HTTP,
CPU-based BGE‑M3 inference, PostgreSQL, Qdrant and source files. Keep the MCP
route in the same API process so it reuses the existing session resolver,
document ACL, date filters and application services.

### Initial demo topology

| Component | Candidate | Decision status |
| --- | --- | --- |
| Static React/Vite web | GitHub Pages for static preview; complete UI served by Nginx on OCI VM | Pages remains UI-only; full mode uses same-origin API proxy. |
| FastAPI + MCP + BGE‑M3 | OCI Always Free `VM.Standard.A1.Flex` (ARM64), Docker Compose | Provisional hackathon target; ARM64 image build and VM capacity must be verified. No SLA. |
| PostgreSQL | PostgreSQL 17 container on the same VM | Private Docker data network and persistent volume; no public port. |
| Qdrant | Qdrant 1.15.5 container on the same VM | Private Docker data network and persistent volume; no public port. |
| Original documents | Synthetic `fixtures/demo` corpus in the API image | No real corporate documents; backup and restore still need an operational rehearsal. |

Vercel documents Python/FastAPI support and streamed Python function responses,
so it remains suitable to evaluate for the static frontend and can be tested as
an API candidate. However, this repository's API image includes BGE‑M3,
FlagEmbedding/Transformers, Docling dependencies, PostgreSQL/Qdrant clients and
MCP. The API deployment must be evaluated against function bundle/runtime
limits, model initialization, CPU/memory usage, filesystem persistence and
long-lived requests before choosing a serverless target. This is an inference
from this project's runtime shape and Vercel's published Python runtime and
function limits. [Vercel Python runtime](https://vercel.com/docs/functions/runtimes/python),
[function limits](https://vercel.com/docs/functions/limitations),
[streaming functions](https://vercel.com/docs/functions/streaming-functions).

Render documents public Docker/web service deployment, FastAPI support, custom
domains and configurable ports; it is a practical container-host candidate.
The service must bind to `0.0.0.0`, use the platform's configured listen port,
and keep PostgreSQL/Qdrant on private or managed endpoints. A persistent disk is
paid and local changes otherwise live on ephemeral filesystem, so do not store
the only copy of documents, model weights or backups in the service layer.
[Render Web Services](https://render.com/docs/web-services),
[Render Persistent Disks](https://render.com/docs/disks).

**Initial deployment choice:** for a no-monthly-cost synthetic demo, use one
OCI Always Free ARM64 VM for the complete Compose stack. The current free
tenancy limit is 2 OCPU and 12 GB RAM; capacity may be unavailable, idle
instances may be reclaimed, and the VM has no high availability. This is a demo
target, not a production recommendation. Research and constraints are recorded
in [`research/deployment/free-hosting-options-2026-11-28.md`](../research/deployment/free-hosting-options-2026-11-28.md); the VM setup is in [`deploy/oci/README.md`](../deploy/oci/README.md).

The Vite UI, API and MCP endpoint share one origin through Caddy and Nginx,
preserving SSE without separate CORS configuration. A temporary
`<public-ip>.nip.io` hostname avoids buying a domain, but creates a third-party
DNS dependency. The default local Compose stack remains separate from this OCI
profile.

## 2. Public URL and network rules

Expected external endpoint shape: `https://<api-domain>/mcp`. The browser API
and MCP endpoint can share an origin. If the web UI uses another domain, allow
only that exact web origin in CORS where browser access is required; ordinary
MCP clients authenticate with the Bearer header and do not need browser CORS.

Before launch:

- Terminate TLS at the hosting edge; redirect HTTP to HTTPS and configure the
  application/proxy trust chain so secure cookies are issued correctly.
- The OCI profile enables FastMCP host/origin protection with exact
  `PUBLIC_HOST` allowlists. Caddy accepts that host and forwards the original
  host; Nginx trusts forwarded client addresses only from its private proxy
  subnet. Do not trust arbitrary forwarded-host headers.
- Do not publish PostgreSQL, Qdrant, Langfuse, Prometheus, Grafana or object
  storage administration ports on the public interface.
- Restrict API-to-database/vector-store traffic to private network paths. MCP
  clients must never receive database URLs, Qdrant credentials or source paths.
- Disable shared caching for `/mcp`, `/api/v1/demo/*`, and all authenticated API
  routes. Preserve the `Cache-Control: no-store` behavior for token exchange.
- Confirm that the selected proxy passes Streamable HTTP responses and does not
  buffer, truncate or impose an incompatible idle timeout.

## 3. Identity, secrets and token lifecycle

The current MCP token exchange is a demo mechanism: a shared employee or
specialist code creates an opaque eight-hour session. The session token is
stored in PostgreSQL only as a hash, and logout revokes it. This is adequate for
a controlled synthetic demonstration, not enterprise authentication.

For a restricted public demo:

- Generate distinct, high-entropy access codes per demo environment. Do not
  reuse local codes or put them in a tracked file, URL, QR code, MCP config
  committed to Git, support ticket or build artifact.
- Set codes and LLM credentials in the platform's secret store. Keep secrets
  out of Docker build arguments, image layers, logs and deployment manifests.
- Rotate access codes and LLM keys after a public event or suspected exposure;
  revoke active demo sessions by deleting/revoking their server-side entries or
  rotating the session signing/lookup policy as applicable.
- Review whether the eight-hour session lifetime is appropriate for the
  event. Provide an operator procedure to revoke one session and all sessions.
- For any non-demo user population, replace shared codes with a real identity
  provider and user-bound authorization before exposure.

Secrets to configure by environment include `DATABASE_URL`, `QDRANT_URL`,
optional `QDRANT_API_KEY`, `BGE_M3_MODEL`, `DOCUMENT_FILES_ROOT`, the employee
and specialist demo codes, primary/fallback LLM settings, and observability
secrets only if Langfuse is intentionally enabled. `POSTGRES_PASSWORD=kuznica`
is for the local Compose default only.

## 4. Abuse controls and service limits

The FastAPI app does not implement a distributed rate limiter. The single-VM
OCI profile adds Nginx per-IP limits: 10 requests/minute (burst 5) on demo
session issuance, and 60 requests/minute (burst 30) on other API and MCP
routes. These thresholds still need a public smoke check and are not per-user
limits; they assume one Nginx instance. The shared demo codes make edge limits
important.

Before making the service public, apply and verify at the chosen edge or in the
API:

- Verify rate limits on `/api/v1/demo/session` and `/api/v1/demo/mcp-session`
  by source IP and failed attempts, with monitoring for repeated failures.
- The current Nginx profile limits MCP/API requests by source IP. Per-session
  limits and concurrency controls for expensive hybrid search, signatory
  resolution and generation remain future work.
- Keep tool-level bounds: search query up to 4,000 characters, result count
  1–20, decimal amount validation and one document/citation identifier per
  call. Add an explicit request body cap at the proxy.
- Configure provider timeout/fallback policy from
  [LLM failover docs](llm-provider-failover.md). At present the default provider
  request timeout is 8 seconds per endpoint; fallback may add a second request.
- Establish MCP request, DB connection and upstream model timeouts under the
  hosting platform's maximum request duration. Never let a proxy timeout exceed
  resource/concurrency limits indefinitely.
- Avoid an in-memory-only limiter if deploying multiple instances. Use the
  selected platform's edge/WAF limiter or a shared, durable rate-limit store.

Rate thresholds must be chosen from the demo traffic and hosting plan, then
recorded with the test result. No numeric production threshold is selected in
this repo yet.

## 5. Health, operations and recovery

- Use `/health/live` for process liveness and `/health/ready` for PostgreSQL,
  Qdrant and configured embedding readiness.
- After every deployment, run authenticated MCP `tools/list` and one safe
  synthetic `search_documents` call; verify `get_active_edition`, citation ACL,
  invalid/revoked token rejection and browser entry as separate checks.
- Run database migrations as an explicit release/pre-deploy action; then import
  and index only the approved synthetic manifest. Do not auto-publish new
  document content during API boot.
- Configure secret-safe logs, error rate/latency alerts, service resource
  alerts, DB pool monitoring and external LLM usage/cost limits.
- Schedule paired PostgreSQL/Qdrant backups while writers are paused, retain
  checksums and a manifest, encrypt copies outside the runtime filesystem, and
  regularly restore into a separate project/namespace. Current local backup
  tooling does not provide remote storage, encryption or automatic retention.
- Define rollback to the previous image and compatible schema. Apply backward-
  compatible migrations before rolling API replicas, and document restore
  behavior for any schema or vector index change.

## 6. Step 34.4 completion checklist

Split the remaining work into smaller deployment modules:

1. **34.4.1 — Deployment architecture record:** document target topology and
   compare total cost, region, container support, SSE/MCP compatibility,
   model-resource needs, secrets and data stores. OCI is selected provisionally;
   account, region, capacity and ARM64 build remain unverified.
2. **34.4.2 — Runtime configuration:** add platform-specific port, public host,
   CORS/trusted-host/proxy settings and secret names after the host is selected.
3. **34.4.3 — Abuse controls:** implement or configure token-issuance and MCP
   request rate limits; verify retry/lockout without logging bearer tokens.
4. **34.4.4 — Public smoke and operations:** deploy synthetic-only staging, run
   HTTPS MCP client and web journeys, check ACL/token lifecycle, failover,
   backups, restore and rollback; record every run under `research/mcp/runs/`.

Do not mark step 34 or public deployment complete until 34.4.1–34.4.4 are
verified. No real corporate material or LLM request is part of this step.
