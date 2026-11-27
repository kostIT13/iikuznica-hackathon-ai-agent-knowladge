# PostgreSQL logical backups

The repository provides a local logical-backup command. It writes a custom
`pg_dump` archive under the ignored `backups/postgres/` directory, together with
a manifest and SHA-256 checksums. It reads the SQLAlchemy `DATABASE_URL` from
the process environment; `uv --env-file .env` loads the local configuration.

```powershell
uv run --locked --env-file .env python scripts/backup_postgres.py --docker-compose
uv run --locked --env-file .env python scripts/backup_postgres.py --docker-compose --verify backups/postgres/<backup-id>
```

The Compose mode requires the matching local PostgreSQL service to be running
and the host `DATABASE_URL` to point to its default `kuznica` database. If
`DATABASE_URL` is unset, Compose mode builds that URL from `POSTGRES_PASSWORD`
loaded by `uv --env-file .env` (or the Compose default `kuznica`). When the
stack uses `docker compose -p <name>`, append `--compose-project <name>`. The
mode runs the PostgreSQL 17 client tools inside the service and exports the
archive to the host without exposing the database URL to the Docker process.

Alternatively, install compatible PostgreSQL `pg_dump` and `pg_restore` client
utilities on the host and omit `--docker-compose`. Both modes keep the password
out of process arguments, disable interactive password prompts, and suppress
subprocess diagnostics that could include connection details. The client process
receives a minimal environment rather than inheriting unrelated application
secrets.

## Backup contents and consistency

- The custom archive includes the selected database schema and data. Application
  document access rules, citations, run state, and metadata are database rows
  and are included in the dump.
- The dump omits PostgreSQL role definitions, object owners, and SQL grants.
  Restores use the configured target database role; this archive is not a
  cluster-wide physical backup.
- An exported PostgreSQL snapshot is shared with the metadata queries and
  `pg_dump`. The recorded Alembic revision and database contents therefore use
  the same snapshot. The source transaction stays open until `pg_dump` exits.
- The command writes into a staging directory, applies restrictive POSIX mode
  bits, verifies the archive can be listed by `pg_restore`, computes checksums,
  and atomically renames the completed folder. On Windows, files inherit the
  workspace directory ACL. Failed runs remove only their own staging folder.
- `--verify` checks the manifest, file size, both checksums, and archive table
  of contents. It does not connect to or restore into a database.

Keep backup folders access-controlled and outside Git. The recovery tooling
does not add encryption, remote storage, or retention cleanup. The local demo
corpus is synthetic; for any other data classification, encrypt and store
copies under an approved policy. PostgreSQL and Qdrant snapshots have no shared
transaction; stop API and indexing writers while capturing a paired set.

The restore rehearsal uses a separate Compose project and its own volumes. See
the [isolated recovery instructions](recovery-drill.md). Do not point a restore
operation at the active database or Qdrant service.
