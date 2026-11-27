"""Create and verify a private logical PostgreSQL backup."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP_ROOT = ROOT / "backups" / "postgres"
MANIFEST_NAME = "manifest.json"
DUMP_NAME = "database.dump"
CHECKSUM_NAME = "SHA256SUMS"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_BACKUP_ROOT,
        help="Directory in which a timestamped backup folder is created",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        help="Verify an existing timestamped backup folder instead of creating one",
    )
    parser.add_argument(
        "--docker-compose",
        action="store_true",
        help="Run pg_dump/pg_restore inside the local postgres Compose service",
    )
    parser.add_argument(
        "--compose-project",
        help="Compose project name when the stack was started with -p",
    )
    args = parser.parse_args()
    try:
        if args.verify:
            verify_backup(
                args.verify,
                docker_compose=args.docker_compose,
                compose_project=args.compose_project,
            )
            print("Backup archive, manifest, and checksums are valid.")
        else:
            backup_path = create_backup(
                args.output_dir,
                docker_compose=args.docker_compose,
                compose_project=args.compose_project,
            )
            print(f"PostgreSQL backup created: {backup_path}")
        return 0
    except (OSError, ValueError, RuntimeError, SQLAlchemyError) as error:
        print(f"PostgreSQL backup failed: {error}", file=sys.stderr)
        return 1


def create_backup(
    output_root: Path,
    *,
    docker_compose: bool = False,
    compose_project: str | None = None,
) -> Path:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url and docker_compose:
        database_url = URL.create(
            "postgresql+psycopg",
            username="kuznica",
            password=os.getenv("POSTGRES_PASSWORD") or "kuznica",
            host="127.0.0.1",
            port=5432,
            database="kuznica",
        ).render_as_string(hide_password=False)
    if not database_url:
        raise ValueError("DATABASE_URL is required")
    url = make_url(database_url)
    _validate_database_url(url)
    if docker_compose:
        _validate_compose_target(url)
    pg_dump = shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore")
    docker = shutil.which("docker") if docker_compose else None
    if docker_compose and docker is None:
        raise RuntimeError("docker must be installed for --docker-compose")
    if not docker_compose and (pg_dump is None or pg_restore is None):
        raise RuntimeError("pg_dump and pg_restore must be installed")

    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    backup_id = (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    )
    staging = output_root / f".tmp-{backup_id}"
    destination = output_root / backup_id
    staging.mkdir(mode=0o700)
    try:
        dump_path = staging / DUMP_NAME
        env = _postgres_environment(url)
        engine = create_engine(database_url)
        with engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            server_version = connection.exec_driver_sql(
                "SHOW server_version_num"
            ).scalar_one()
            revisions = (
                [
                    row[0]
                    for row in connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version ORDER BY version_num"
                    ).all()
                ]
                if inspect(connection).has_table("alembic_version")
                else []
            )
            snapshot = connection.exec_driver_sql(
                "SELECT pg_export_snapshot()"
            ).scalar_one()
            dump_command = [
                "--format=custom",
                "--no-owner",
                "--no-acl",
                "--no-password",
                "--snapshot",
                snapshot,
            ]
            if docker_compose:
                command = _compose_exec(
                    docker, compose_project, "pg_dump", dump_command
                )
                env.pop("PGPASSWORD", None)
                env.pop("PGPASSFILE", None)
            else:
                dump_command.extend(("--file", str(dump_path)))
                command = [pg_dump, *dump_command]
            if url.host and not docker_compose:
                command.extend(("--host", url.host))
            if url.port and not docker_compose:
                command.extend(("--port", str(url.port)))
            if url.username:
                command.extend(("--username", url.username))
            if url.database:
                command.extend(("--dbname", url.database))
            else:
                raise ValueError("DATABASE_URL must include a database name")
            try:
                if docker_compose:
                    with dump_path.open("wb") as archive:
                        subprocess.run(
                            command,
                            check=True,
                            stdout=archive,
                            stderr=subprocess.PIPE,
                            env=_compose_environment(),
                        )
                else:
                    subprocess.run(
                        command,
                        check=True,
                        capture_output=True,
                        text=True,
                        env=env,
                    )
            except subprocess.CalledProcessError as error:
                raise RuntimeError(
                    f"pg_dump exited with status {error.returncode}"
                ) from None
        engine.dispose()

        _verify_archive(
            pg_restore,
            dump_path,
            docker_compose=docker_compose,
            compose_project=compose_project,
            docker=docker,
        )
        dump_digest = _sha256(dump_path)
        manifest = {
            "schema_version": 1,
            "created_at": datetime.now(UTC).isoformat(),
            "database": url.database,
            "server_version_num": str(server_version),
            "pg_dump_version": (
                _compose_tool_version(docker, compose_project, "pg_dump")
                if docker_compose
                else _tool_version(pg_dump)
            ),
            "format": "custom",
            "includes_database_roles": False,
            "alembic_revisions": revisions,
            "dump_file": DUMP_NAME,
            "dump_size_bytes": dump_path.stat().st_size,
            "dump_sha256": dump_digest,
        }
        manifest_path = staging / MANIFEST_NAME
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        manifest_digest = _sha256(manifest_path)
        (staging / CHECKSUM_NAME).write_text(
            f"{dump_digest}  {DUMP_NAME}\n{manifest_digest}  {MANIFEST_NAME}\n",
            encoding="ascii",
        )
        for path in staging.iterdir():
            path.chmod(0o600)
        staging.chmod(0o700)
        staging.replace(destination)
        return destination
    except BaseException:
        if staging.exists() and staging.parent == output_root:
            shutil.rmtree(staging)
        raise


def verify_backup(
    backup_path: Path,
    *,
    docker_compose: bool = False,
    compose_project: str | None = None,
) -> None:
    backup_path = backup_path.resolve(strict=True)
    if not backup_path.is_dir():
        raise ValueError("backup path must be a directory")
    expected_names = {MANIFEST_NAME, DUMP_NAME, CHECKSUM_NAME}
    if {path.name for path in backup_path.iterdir()} != expected_names:
        raise ValueError("backup directory contains missing or unexpected files")
    manifest_path = backup_path / MANIFEST_NAME
    dump_path = backup_path / DUMP_NAME
    checksums_path = backup_path / CHECKSUM_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        checksum_lines = checksums_path.read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError("backup manifest or checksum file is unreadable") from None
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != 1
        or manifest.get("format") != "custom"
        or manifest.get("dump_file") != DUMP_NAME
        or not isinstance(manifest.get("dump_sha256"), str)
    ):
        raise ValueError("unsupported or malformed backup manifest")
    expected = {
        DUMP_NAME: _sha256(dump_path),
        MANIFEST_NAME: _sha256(manifest_path),
    }
    actual = _parse_checksums(checksum_lines)
    if actual != expected or expected[DUMP_NAME] != manifest["dump_sha256"]:
        raise ValueError("backup checksum mismatch")
    if manifest.get("dump_size_bytes") != dump_path.stat().st_size:
        raise ValueError("backup size does not match manifest")
    pg_restore = shutil.which("pg_restore")
    docker = shutil.which("docker") if docker_compose else None
    if docker_compose and docker is None:
        raise RuntimeError("docker must be installed for --docker-compose")
    if not docker_compose and pg_restore is None:
        raise RuntimeError("pg_restore must be installed to verify the archive")
    _verify_archive(
        pg_restore,
        dump_path,
        docker_compose=docker_compose,
        compose_project=compose_project,
        docker=docker,
    )


def _validate_database_url(url: URL) -> None:
    if not url.drivername.startswith("postgresql"):
        raise ValueError("DATABASE_URL must use PostgreSQL")
    unsupported = set(url.query) - {"sslmode"}
    if unsupported:
        raise ValueError("DATABASE_URL contains unsupported query options")


def _validate_compose_target(url: URL) -> None:
    if (
        url.host not in {"localhost", "127.0.0.1"}
        or url.port != 5432
        or url.username != "kuznica"
        or url.database != "kuznica"
    ):
        raise ValueError(
            "--docker-compose requires DATABASE_URL to target the local Compose demo database"
        )


def _postgres_environment(url: URL) -> dict[str, str]:
    env = _minimal_environment()
    if url.password is not None:
        env["PGPASSWORD"] = url.password
    sslmode = url.query.get("sslmode")
    if isinstance(sslmode, str):
        env["PGSSLMODE"] = sslmode
    return env


def _verify_archive(
    pg_restore: str | None,
    dump_path: Path,
    *,
    docker_compose: bool = False,
    compose_project: str | None = None,
    docker: str | None = None,
) -> None:
    command = (
        _compose_exec(docker, compose_project, "pg_restore", ["--list"])
        if docker_compose
        else [pg_restore, "--list", str(dump_path)]
    )
    try:
        if docker_compose:
            with dump_path.open("rb") as archive:
                subprocess.run(
                    command,
                    check=True,
                    stdin=archive,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                )
        else:
            subprocess.run(
                command,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                env=_minimal_environment(),
            )
    except subprocess.CalledProcessError as error:
        raise ValueError(f"pg_restore exited with status {error.returncode}") from None


def _compose_exec(
    docker: str | None,
    project: str | None,
    executable: str,
    args: list[str],
) -> list[str]:
    if docker is None:
        raise RuntimeError("docker must be installed for --docker-compose")
    command = [
        docker,
        "compose",
        "--project-directory",
        str(ROOT),
        "-f",
        str(ROOT / "docker-compose.yml"),
    ]
    if project:
        command.extend(("--project-name", project))
    return [*command, "exec", "-T", "postgres", executable, *args]


def _tool_version(binary: str) -> str:
    try:
        result = subprocess.run(
            [binary, "--version"],
            check=True,
            capture_output=True,
            text=True,
            env=_minimal_environment(),
        )
    except subprocess.CalledProcessError:
        raise RuntimeError(f"could not query {Path(binary).name} version") from None
    return result.stdout.strip()


def _compose_tool_version(
    docker: str | None, project: str | None, executable: str
) -> str:
    try:
        result = subprocess.run(
            _compose_exec(docker, project, executable, ["--version"]),
            check=True,
            capture_output=True,
            text=True,
            env=_compose_environment(),
        )
    except subprocess.CalledProcessError:
        raise RuntimeError(f"could not query {executable} version in Compose") from None
    return result.stdout.strip()


def _compose_environment() -> dict[str, str]:
    return _minimal_environment(
        additional={
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_CONFIG",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
            "COMPOSE_PROJECT_NAME",
            "COMPOSE_PROFILES",
        }
    )


def _minimal_environment(additional: set[str] | None = None) -> dict[str, str]:
    allowed = {
        "path",
        "systemroot",
        "windir",
        "temp",
        "tmp",
        "pathext",
        "programfiles",
        "programfiles(x86)",
        "programw6432",
        "commonprogramfiles",
        "commonprogramfiles(x86)",
        "home",
        "userprofile",
        "pgsslrootcert",
        "pgsslcert",
        "pgsslkey",
    }
    allowed.update(name.casefold() for name in (additional or set()))
    return {
        name: value for name, value in os.environ.items() if name.casefold() in allowed
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _parse_checksums(lines: list[str]) -> dict[str, str]:
    result = {}
    for line in lines:
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            raise ValueError("malformed checksum file")
        digest, name = parts
        name = name.lstrip("*")
        if name not in {DUMP_NAME, MANIFEST_NAME} or name in result:
            raise ValueError("unexpected file in checksum manifest")
        result[name] = digest
    if set(result) != {DUMP_NAME, MANIFEST_NAME}:
        raise ValueError("checksum file is incomplete")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
