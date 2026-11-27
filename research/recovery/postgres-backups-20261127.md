# PostgreSQL backup design and validation

Date: 2026-11-27

## Scope

Implement a repeatable local logical backup of the application PostgreSQL
database. One local synthetic demo backup was created and verified. The active
database was not modified. Qdrant point-in-time coordination, remote storage,
encryption, retention, and restore into an isolated database are separate
recovery substeps.

## Design

- Use PostgreSQL custom-format `pg_dump`; this preserves database schema and
  rows, including application ACL, citation, run, and document metadata rows.
- Export a repeatable-read, read-only PostgreSQL snapshot, read the Alembic
  revision in that transaction, and pass the same snapshot ID to `pg_dump`.
  The exported snapshot is held open only until the dump completes.
- Omit PostgreSQL cluster roles, SQL grants, and source object owners. Restores
  will use the explicitly configured target DB owner; application-level ACL rows
  remain in the dump.
- Keep the database password out of command-line arguments. Host client mode
  passes it only in a minimized child environment. Docker Compose mode runs the
  matching PostgreSQL client inside the local service and does not pass
  `DATABASE_URL` to the Docker CLI.
- Stage output under ignored `backups/postgres/`, create a manifest and hashes,
  verify the custom archive can be listed, set restrictive POSIX file modes,
  then atomically rename the completed directory. On Windows, generated files
  inherit the workspace directory ACL. Failure cleanup removes only the run's
  own staging directory.
- Verification checks manifest version, dump size, dump/manifest SHA-256, and
  archive table of contents. This does not execute a database restore.

## Validation status

- Ruff lint and format checks passed for `scripts/backup_postgres.py`.
- The command help path ran successfully.
- Created `backups/postgres/20261127T160124Z-f810a176` through the running
  Compose PostgreSQL 17.12 service. The archive is 71,848 bytes and records
  Alembic revision `0020` from the same exported snapshot as the dump.
- `--verify --docker-compose` passed after creation. It checked both SHA-256
  entries, manifest size, and `pg_restore --list` on the 71,848-byte archive.
- The first attempt exposed a stream bug: `pg_dump --file -` wrote a file named
  `-` inside the container while the host archive remained empty. The exact
  71,848-byte container artifact and empty host backup directory were removed.
  Compose mode now omits `--file` so `pg_dump` streams to stdout, and
  `pg_restore --list` reads the archive from stdin. The corrected run produced
  and verified the recorded backup artifact.
- The local `.env` had an unquoted `LANGFUSE_INIT_USER_NAME=Local Admin`, which
  caused `uv --env-file` to reject the file. The template and generator now
  quote values containing spaces, and only that non-secret value was quoted in
  the ignored local `.env`. The documented uv command then successfully
  verified the backup.
- No automated tests or full database restore were run.
- No `pg_dump`/`pg_restore` client binaries are installed on the host. A
  direct local check used the Docker Compose client tools instead.
- `git diff --check` passed.

## Operational limits

The archive is local and unencrypted. Keep it access-controlled and do not
commit, upload, or send it to an unapproved destination. PostgreSQL and Qdrant
are not backed up atomically in this step. The next steps must create a Qdrant
snapshot and restore both stores into an isolated project before calling the
recovery process complete.
