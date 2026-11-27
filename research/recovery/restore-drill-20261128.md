# Isolated PostgreSQL and Qdrant recovery drill

Date: 2026-11-28 (Asia/Novosibirsk; operation timestamps are recorded in UTC)

## Recovery tooling

- `deploy/recovery/docker-compose.yml` runs separate PostgreSQL 17, Qdrant
  1.15.5, and API services. It uses Compose-project-scoped volumes and
  loopback-only ports 55432, 16333, and 18000.
- `scripts/recovery/restore_demo.py` validates both backup artifact sets,
  refuses nonempty targets, restores PostgreSQL without source roles/ACL,
  applies current Alembic migrations when needed, uploads Qdrant snapshots,
  compares all database chunk IDs and version payloads, checks a dense vector
  self-query, and verifies synthetic citation and profile ACL routes.
- Recovery API credentials are fixed to non-production synthetic values; no
  provider credentials are loaded and no LLM API is called. The smoke uses exact
  search because the recovery service intentionally has no encoder weights.
- Successful and failed attempts are retained in `runs/`. The final recovery
  project remains available for inspection; it can be removed using its exact
  project name from the report and `docker compose ... down -v`.

## Source-volume investigation

The first candidate pair came from the default `ai-kuznica` project. Its
PostgreSQL backup contained 21 chunks at Alembic revision `0020`, while its
Qdrant snapshot had 480 points. There were **zero shared point IDs**. A dense
self-query against Qdrant still worked and an API smoke against the restored
PostgreSQL copy passed, but the stores were not a usable pair. This failed
attempt is captured in
[`restore-drill-ai-kuznica-restore-20261128c.json`](runs/restore-drill-ai-kuznica-restore-20261128c.json).

Research led to the existing `ai-kuznica-baseline` volumes. Its `kuznica`
database had 18 chunks at revision `0006`; the same project's Qdrant collection
had 594 points. All 18 PostgreSQL chunk IDs appeared in Qdrant with matching
`version_id` payloads. The other 576 points belonged to version IDs outside
this database's query scope. No out-of-scope point had a version ID present in
the restored database. The cross-database comparison, which prints only IDs
and aggregate counts, is preserved in
[`compare_postgres_qdrant.py`](compare_postgres_qdrant.py).

The recovery process restored this matched demo subset, upgraded PostgreSQL
from revision `0006` to current revision `0020`, and passed. The final report is
[`restore-drill-ai-kuznica-restore-20261128d.json`](runs/restore-drill-ai-kuznica-restore-20261128d.json):

- PostgreSQL chunks restored: 18; Qdrant points: 594.
- Matched chunks: 18/18; missing chunks: 0; version payload mismatches: 0.
- Qdrant dense self-query returned the restored point.
- Employee and specialist login passed.
- Employee could not search or open version history for specialist-only P-07;
  specialist access passed.
- R-18 section 2.3 search citation and citation-by-ID endpoint passed.

The 576 extra Qdrant points are inert for this database under the current
retrieval contract: search scopes queries to `version_id` values obtained from
PostgreSQL, and citation records are resolved in PostgreSQL. They still consume
space. If this volume is used beyond the synthetic demo, create a clean index
and snapshot that contains only the intended corpus.

The standard `scripts/evaluate_demo.py` could not run because the repository has
no `evals/demo/acceptance.json`; the recovery CLI therefore uses a small,
explicit API smoke for login, exact citation, restricted search, and version
history. No automated test suite was run. Ruff lint/format checks and Compose
configuration validation passed.

## Runtime state

Docker Engine was started after an initial named-pipe permission issue. The
default and baseline database/Qdrant services were used only to create and
inspect local synthetic backups; no source rows or points were changed. The
temporary failed recovery projects were removed with their own project-scoped
volumes. The final isolated project `ai-kuznica-restore-20261128d` is retained
for inspection. The standard `ai-kuznica` source services were stopped again;
their named volumes remain intact.
