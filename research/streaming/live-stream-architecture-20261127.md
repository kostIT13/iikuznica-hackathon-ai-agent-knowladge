# Live streaming and cancellation architecture

Date: 2026-11-27

## Current state

`POST /api/v1/chat/stream` now prepares the durable run before opening the SSE
response, then sends `run_started` before starting work in a worker thread.
LangGraph emits `stage_changed` callbacks when routing, retrieval, version
checks, and generation actually begin. A terminal `result` or safe `error`
event is sent after the work finishes. The browser already consumes stage
events. Aborting `fetch` triggers an owner-scoped run cancellation. The
worker's cooperative token stops subsequent stages and cancels active answer
generation/claim-review HTTP requests. A database watcher observes cancellation
across API processes; the database remains authoritative. Migration `0020`
and the lifecycle repository persist
`running`, `completed`, `failed`, and `cancelled` states. `GET /runs` returns
the owner-scoped state and revalidates citations for completed results.

External LLM calls release the active PostgreSQL transaction before waiting on
the provider. The worker keeps a PostgreSQL session-level advisory lock for the
owner so clarification and conversation turns remain serialized. The lock is
released in a `finally` block when the worker completes or fails.

Stage progress is live. The generator now returns individually grounded claims;
after all claims have passed quote checks, configured semantic review, and a
fresh source-visibility check, the SSE producer sends one `answer_delta` per
claim. The final result remains authoritative, and the web client verifies the
joined delta text and citation IDs against it. The provider currently returns
one complete structured response, so these safe deltas arrive after generation
and verification rather than as model tokens are produced. This remains a
cross-module lifecycle feature; it is not a router-only change.

## Goals and non-goals

Goals:

- Send `run_started` promptly, followed by stage events while those stages run.
- Stream only text that has passed grounding, citation, and configured semantic
  review checks.
- Allow the owner of a run to cancel work while it is running.
- Persist a single terminal status and make retry/status lookup deterministic.
- Preserve idempotency, access checks, audit behavior, and current result shape.
- Handle disconnects, duplicate submissions, process failures, and races with
  terminal persistence.

Non-goals for v1:

- Resuming an SSE stream with `Last-Event-ID`.
- Persisting every token/event for later replay.
- Sending raw provider chunks, prompts, source excerpts, or model reasoning to
  the browser or telemetry.
- Cancelling database/retrieval work in the middle of an individual synchronous
  SQL transaction. Cancellation is cooperative at safe stage/provider
  boundaries.

## Architecture decisions

### Run lifecycle is durable and owner-scoped

Add a run lifecycle record with `running`, `completed`, `failed`, and
`cancelled` states. A run row is created and committed before expensive work
begins. It stores the owner, message idempotency key, conversation ID, request
hash, safe terminal error code when present, timestamps, and the completed
result only after final verification. Do not write partial unverified answer
text to the run record.

Use a database compare-and-set transition for terminal state. Only
`running -> completed|failed|cancelled` is valid; the first successful terminal
transition wins. Cancellation must never overwrite a committed result, and a
late provider response must never replace `cancelled`. Preserve the existing
unique `(owner, client_message_id)` key and return the same run for idempotent
retries. A conflicting body remains `409 IDEMPOTENCY_CONFLICT`.

`GET /api/v1/runs/{run_id}` is owner-scoped and returns a stable status shape:

| Status | Fields | Client behavior |
| --- | --- | --- |
| `running` | `run_id`, `conversation_id`, `status` | Poll or keep reading SSE |
| `completed` | IDs, `status`, verified `result` | Render saved result |
| `failed` | IDs, `status`, safe error code | Show retryable/non-retryable error |
| `cancelled` | IDs, `status` | Show stopped state; a new attempt uses a new message ID |

Preserve citation revalidation before returning a completed result. Do not
reveal whether an unknown run belongs to another owner.

### Async generation with validated events

Make the provider boundary asynchronous end to end for generation and claim
review. Pass a cancellation token/deadline through application and provider
layers. The OpenAI-compatible HTTP client must close/cancel its in-flight
response when the owning run is cancelled or the client disconnects.

The current generator expects strict structured output. Do not forward raw
model token deltas: partial JSON and unverified text can contain unsupported
claims. First implement real stage events and a terminal verified result. Then
consider claim-level streaming: parse complete structured claims, verify each
claim against its exact quote and accessible citation, complete any required
semantic review, and emit an `answer_delta` only after that claim is accepted.
If the provider/API cannot safely support incremental structured output, keep
the validated final answer as one answer event; correctness takes precedence
over speculative token display.

### SSE wire contract

Retain `text/event-stream`, `Cache-Control: no-store`, disabled proxy buffering,
monotonic per-connection `sequence`, and `run_id`/`conversation_id` on every
event. Keep event name equal to JSON `type`. Add an optional versioned event
contract rather than changing existing completed result fields.

Event progression:

1. `run_started`
2. zero or more `stage_changed` events as work actually starts
3. zero or more validated `answer_delta` events for accepted generated claims
4. exactly one terminal event: `result`, `error`, or `cancelled`

No event after a terminal event is valid. On EOF without a terminal event, the
client queries the owner-scoped run endpoint. SSE delivery is best-effort; the
database lifecycle record is authoritative.

### Cancellation behavior

- Add `POST /api/v1/runs/{run_id}/cancel`; require the same authenticated owner
  and use a conditional state transition.
- A browser abort requests cancellation for the run once it knows `run_id`; a
  deliberate stop button uses the cancel endpoint and then aborts the stream.
- If abort happens before `run_started` is received, retry with the same
  idempotency key can discover the in-progress run and cancel it, or the server
  detects disconnect before starting expensive generation.
- Cancellation before terminal persistence produces `cancelled`. If completion
  was already committed, return `completed` and preserve the saved result.
- Provider cancellation is best-effort. Even if the provider finishes
  concurrently, terminal compare-and-set decides the single final state.
- Idempotent repeated cancel calls return the current terminal/running state;
  they do not create another run or overwrite a completed result.

## Module boundaries

| Module | Responsibility |
| --- | --- |
| `agent/application` | Run orchestration, cancellation checkpoints, lifecycle transitions |
| `agent/persistence` | Durable status, idempotency, compare-and-set terminal writes |
| `agent/graph` | Emit stage-start callbacks/events from actual graph execution |
| `providers/llm` | Async streaming-compatible transport and cooperative abort |
| `agent/generation` | Structured parsing, grounding, citation verification, safe deltas |
| `api/routers/chat.py` | SSE framing, disconnect handling, cancel/status routes |
| `web/features/chat` | Consume typed events, display incremental verified content, stop action |
| `observability` | Aggregate lifecycle/latency counters without content or raw IDs |

## Implementation submodules

1. **32.1 — contract and lifecycle design:** this document; reconcile API docs,
   domain statuses, migration strategy, cancellation race rules, and typed UI
   events. Done.
2. **32.2 — persistent run lifecycle:** migration `0020`, repository/application
   operations, owner-scoped status lookup, idempotent start, and terminal
   compare-and-set are implemented. Unit and PostgreSQL integration coverage is
   added; deployment environments still need to apply the migration.
3. **32.3 — live stage streaming:** create the run before work; make the SSE
   producer asynchronous; emit actual stage starts; and provide status recovery.
   Implemented. Disconnect cancellation and answer deltas remain separate
   substeps.
4. **32.4 — cooperative cancellation:** cancel endpoint, disconnect-to-cancel
   flow, provider request cancellation, and deterministic completion/cancel
   race behavior. Implemented. The owner-scoped `POST /runs/{run_id}/cancel`
   and disconnect cleanup share an atomic lifecycle transition; a lightweight
   database watcher feeds the worker cancellation token for cross-process
   requests.
5. **32.5 — verified answer deltas:** implemented as post-validation claim
   events because the provider returns complete structured output. Each claim
   is checked for grounding and exact quote support, included in required
   semantic review, and withheld unless citations remain accessible at the
   requested date. No raw provider tokens are exposed. The client checks the
   reconstructed answer and citation set against the terminal result.
6. **32.6 — React interaction and acceptance:** implemented. Runtime SSE shape,
   identity, sequence, stage ordering, final-answer reconstruction, and citation
   membership are checked. EOF recovery polls owner-scoped run state for up to
   two seconds; if the client never learned the run ID, it retries the original
   POST once with the same idempotency key. Mobile CSS collapses the workspace
   to one column at 850 px and adjusts composer actions at 520 px. TypeScript
   typecheck passes. Desktop/mobile E2E was not run in this iteration and stays
   on the pre-demo acceptance checklist.

## 32.6 implementation review

The client accepts only known event shapes with matching event names, stable run
IDs, and monotonic sequence numbers. A verified claim cannot arrive before the
generation stage or after a claim has started. At completion, the joined claim
text must equal the persisted answer and every referenced citation must be in
the final accessible citation set. Malformed or interrupted streams recover
from the durable run endpoint. When the run ID was never received, one replay
with the original message ID relies on server idempotency to avoid duplicate
work. The desktop/mobile layout rules were inspected in source; browser E2E and
visual viewport checks remain pending. No user or source document content was
added to this note.

## Acceptance matrix

Each case must assert both HTTP/UI behavior and the final persisted state:

- Normal completion emits the started event, actual stages, and one result;
  result citations remain accessible and valid.
- Exact retry returns the existing run; same key with a changed body conflicts.
- Disconnect during retrieval requests cancellation and prevents later stages
  at the next cooperative checkpoint.
- Cancel during provider generation cancels the request and persists
  `cancelled`.
- Cancel racing with completion yields exactly one terminal status; a committed
  completed result is never hidden or overwritten.
- EOF before terminal event recovers from the run endpoint.
- Unknown and other-owner run IDs return the same not-found response.
- Provider timeout/failure persists a safe `failed` status and never leaks
  prompts, source excerpts, raw provider errors, or partial unsupported text.
- Events have matching event name/type, monotonic sequence, matching run IDs,
  and no events after terminal.

## Risks and constraints

- The synchronous `Chat.submit()` currently holds a database transaction while
  retrieval and LLM work run. Refactor transaction boundaries before adding
  long-lived streaming; do not hold a PostgreSQL transaction open for the whole
  model response.
- Existing result rows use a JSON result as both status storage and completed
  payload. Migration must preserve old completed rows and their idempotent
  replay behavior.
- Current LLM output uses strict JSON Schema and post-generation grounding.
  Streaming raw provider tokens would bypass this safety boundary.
- Worker/process shutdown and multiple API replicas require DB-backed
  authority. In-memory cancellation flags alone are insufficient.
- Browser cancellation cannot guarantee provider billing stops immediately;
  report cancellation only after the server confirms the persisted state.

## Research policy

Use synthetic fixtures only until source-data scope is approved. Save design
notes, protocol experiments, benchmark results, and acceptance reports under
`research/`. Do not save raw prompts, source passages, tokens, credentials, or
unredacted request IDs in reports or telemetry.
