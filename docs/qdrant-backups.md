# Qdrant logical snapshots

Create and verify local collection snapshots with the Qdrant REST API:

```powershell
uv run --locked --env-file .env python scripts/backup_qdrant.py
uv run --locked --env-file .env python scripts/backup_qdrant.py --verify backups/qdrant/<backup-id>
```

The command reads `QDRANT_URL` (default `http://127.0.0.1:6333`) and optional
`QDRANT_API_KEY` from the environment. It lists all collections, creates one
snapshot per collection, downloads each archive, and deletes the temporary
server-side snapshot after a successful download. The output folder under the
Git-ignored `backups/qdrant/` contains the downloaded `.snapshot` files,
`manifest.json`, and `SHA256SUMS`. A staging directory is atomically renamed
only after all collections have been downloaded and checksummed.

`--verify` checks the exact backup file set, manifest schema version, archive
sizes, per-archive SHA-256 values, and the checksum file. It does not restore
the snapshots or prove Qdrant can open them; the isolated restore exercise is
step 33.5.

## Pairing with PostgreSQL

PostgreSQL and Qdrant have independent snapshot APIs. There is no distributed
transaction across them, so a pair of snapshots is not automatically a single
point-in-time backup. For the local recovery run, stop the API and any
ingestion/indexing workers, confirm no indexing write is in flight, create the
PostgreSQL dump and Qdrant collection snapshots, then resume writers. Record
both artifact IDs in the run report. Do not run production ingestion while the
two stores are being captured. The current demo database and indexed documents
are synthetic.

Qdrant snapshots include collection config, points, and payloads, but not
collection aliases. The current application does not define aliases. If aliases
are introduced, include their definitions in the recovery procedure or switch
to a compatible full-storage backup. Snapshots are version-sensitive; restore
with a compatible Qdrant version and validate the result in an isolated service
before using it.

Qdrant's HTTP snapshot API is intended for single-node deployments here. The
Compose service is pinned to `qdrant/qdrant:v1.15.5`. The helper removes the
temporary snapshot from the service after downloading it, so retain the local
backup folder. Files are unencrypted and inherit the workspace ACL on Windows;
do not commit or upload them to an unapproved destination.
