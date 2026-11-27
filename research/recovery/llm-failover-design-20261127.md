# LLM failover design

Date: 2026-11-27

## Scope

The service currently has one OpenAI-compatible API endpoint. Grounded-answer
generation degrades to accessible excerpts when that API fails. This change
adds an optional second endpoint without changing authorization, retrieval, or
answer-verification boundaries.

## Decision

- Configure the optional secondary API with a separate HTTPS base URL, model,
  and API key. Require all three values together.
- Retry only transient availability failures: timeout, transport failure, 429,
  and 5xx. Do not retry refusal, malformed structured output, schema failure,
  other 4xx, or redirect responses.
- Start each LLM operation at the primary. No health probe, persistent routing,
  circuit breaker, or provider state is introduced.
- Apply the same JSON Schema output contract and existing grounding, citation,
  semantic-review, and access checks to either provider's response.
- If both endpoints fail, preserve the current safe degraded behavior: exact
  lookups/rule answers remain independent, and unsupported semantic answers
  fall back to accessible source excerpts.
- Secrets remain deployment configuration; no credential values or provider
  response content are recorded in this report.

## Data boundary

On eligible primary failure, the secondary receives the same prompt and
accessible synthetic evidence that would otherwise have gone to the primary.
The current corpus is synthetic. Any change to the data scope requires an
explicit provider-boundary review before configuring the secondary endpoint.

## Operational tradeoffs

Each endpoint receives its own configured timeout, so a dual-provider request
can take up to approximately twice the configured timeout. Every call starts
with the primary; a sustained outage therefore incurs this delay each time.
Malformed or semantically unsafe answers do not trigger provider switching,
which avoids using a different model to hide quality/schema problems.

## Validation status

- Ruff lint and formatting checks passed for the provider settings/client changes.
- Tests were not run in this iteration.
- No live primary or secondary credential is present in the repository; no
  provider request or comparative live eval was run for this design.
- Before enabling the secondary on the demo stand, exercise primary timeout,
  primary 429/503, secondary failure, and both-provider outage against the
  synthetic fixture. Confirm exact retrieval and safe `search_only` behavior.
- Save all future run reports under `research/` without prompts, evidence,
  tokens, API keys, or unredacted request identifiers.
