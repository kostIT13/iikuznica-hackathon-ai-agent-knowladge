# Qdrant snapshots and PostgreSQL pairing

Date: 2026-11-27

## Scope and current result

Added `scripts/backup_qdrant.py` for local, single-node Qdrant collection
snapshots. The repository's Compose service is pinned to `qdrant/qdrant:v1.15.5`
and the current index adapter names collections from the embedding model hash.
The helper enumerates every existing collection instead of assuming one model
namespace. It downloads each collection snapshot, hashes the result, removes
the temporary server-side snapshot, writes a manifest and checksum list, and
publishes the artifact directory atomically.

The snapshot creation and file-integrity workflow was run against the live
Compose service on 2026-11-27 UTC. Artifact:
`backups/qdrant/20261127T160926Z-3f816822` (ignored by Git). The sole collection
was `kuznica-bge-v1-d790e737453c3895`; the downloaded custom snapshot was
7,429,632 bytes. Qdrant's returned checksum matched the locally computed SHA-256
exactly. The follow-up `--verify` command passed manifest, exact-file-set, size,
and checksum validation. The tool received HTTP success while deleting the
temporary server-side snapshot after download. Machine-readable evidence is in
[`qdrant-backup-20261127.json`](runs/qdrant-backup-20261127.json).

The Qdrant run is a standalone snapshot, not a coordinated pair with the
PostgreSQL artifact from substep 33.3. It does not prove restore compatibility;
step 33.5 must import into a separate Qdrant service and validate retrieval and
ACL behavior against a matched PostgreSQL dump.

## Consistency boundary

Qdrant and PostgreSQL do not expose a shared transaction. PostgreSQL's backup
uses an exported MVCC snapshot for its own contents; Qdrant snapshots are
created independently per collection. The operator must stop the API and
indexing workers, wait for in-flight writes to finish, create both backups, and
resume writers. The run report must record both artifact IDs. A future
maintenance command could make this workflow easier, but it must not imply
cross-store atomicity.

The current application does not use collection aliases. Qdrant's collection
snapshot excludes aliases, so the present format covers active collection
configuration, vectors, and payloads only. If aliases become part of routing,
add their definitions to the backup or change to a compatible full-storage
snapshot. Snapshot restore compatibility must be checked with the pinned server
version during isolated recovery.

## Validation and limits

- Ruff lint and format checks passed for `scripts/backup_qdrant.py`.
- The helper help path ran successfully.
- Live create, download, server-side delete, and local artifact verification
  passed against the running Compose Qdrant v1.15.5 service.
- The `--verify` path checks manifest version, exact file set, sizes, and SHA-256
  values; it does not parse or restore the Qdrant archive.
- The live run did not stop application/index writers or capture PostgreSQL at
  the same time. No cross-store consistency claim is made.
- Isolated restore and end-to-end retrieval validation remain pending for 33.5.
- Artifacts are local, unencrypted, and ignored by Git. No user corpus is
  included in the synthetic demo recovery run.

## References

- [Qdrant v1.15 snapshots API](https://api.qdrant.tech/v-1-15-x/llms.txt)
- [Qdrant snapshot operations and restore limits](https://qdrant.tech/documentation/operations/snapshots/)
- [Qdrant collection snapshot creation API](https://api.qdrant.tech/v-1-15-x/api-reference/snapshots/create-snapshot)
- [Qdrant collection snapshot deletion API](https://api.qdrant.tech/v-1-15-x/api-reference/snapshots/delete-snapshot)
