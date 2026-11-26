# Contract review data lifecycle decision

Date: 2026-11-27
Scope: MVP contract review, steps 29.3–29.6
Decision: keep contract review transient until a data owner approves durable storage and retention.

## Data flow

1. An authenticated browser sends one DOCX/PDF body to the API. The request is limited to 25 MB and its media type is checked against the file signature/container.
2. The API holds the request bytes in memory and writes a generated filename into a private `TemporaryDirectory` for local Docling processing. The caller-provided filename is not sent or persisted.
3. Docling extracts bounded text passages. The temporary directory is cleaned up when extraction finishes or raises. The contract is not inserted into PostgreSQL, Qdrant, or the document source store.
4. The matcher searches the existing rule corpus using the authenticated profile and the selected effective date. It creates an in-memory report with quotes from the uploaded contract and authorized policy citations. No LLM is called.
5. The API returns the report with `Cache-Control: no-store`. The React view keeps it in component memory. The user can explicitly download a JSON copy to their own device; that copy is outside server retention controls.
6. Opening a policy source makes a separate citation request. The API checks the current profile's ACL again before returning the source URL.

## Retention and audit

- Server-side report retention: none.
- Server-side upload retention: none after request processing and temporary-file cleanup.
- Browser report retention: while the view remains mounted; choosing another file, changing the date, closing the report, or reloading clears it.
- Operational audit of who reviewed which contract: not implemented. The API does not write the contract name, file hash, clause text, findings, or actor to an audit table.
- Standard HTTP access logs should not contain request bodies. The selected date is sent in `X-Review-As-Of` rather than the URL so it does not appear in the access-log path/query string.
- A forced process or machine failure may prevent normal temporary-directory cleanup. Deployment must use an ephemeral/private temp volume and clear abandoned `kuznica-contract-review-*` directories at startup or through an OS/container cleanup policy before claiming stronger deletion guarantees.

## Why durable audit is deferred

The provided materials do not define a data owner, approved retention period, reviewer access policy, or deletion/legal-hold rules for uploaded contracts and generated findings. Persisting reports or actor-linked review metadata now would invent a corporate policy. Until those decisions are approved, transient processing is the default. The user can export a report locally when needed.

## Requirements before enabling server persistence

- Name the data owner and lawful/business purpose for keeping a review.
- Approve exactly which fields can persist (for example, actor, timestamp, effective date, policy version IDs, finding statuses, and whether quotes or file hashes are prohibited).
- Define retention duration, deletion trigger/job, backup expiry, and any legal hold process.
- Define who can reopen reports and how ACL changes affect historical evidence.
- Add authenticated audit/read APIs, migrations, deletion tests, and an end-to-end test proving a deleted upload/report cannot be reopened.

## Consequences

The current feature is useful for one-session review and explicit local export. Reports cannot be reopened from another browser or restored after refresh. The project must not describe the current implementation as an auditable durable review history.
