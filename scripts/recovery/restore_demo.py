"""Restore PostgreSQL and Qdrant backups into an isolated local Compose project."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from scripts.backup_postgres import _compose_environment, _sha256
from scripts.backup_qdrant import verify_backup as verify_qdrant_backup

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "deploy" / "recovery" / "docker-compose.yml"
DATABASE_URL = (
    "postgresql+psycopg://kuznica:kuznica-recovery-only@127.0.0.1:55432/kuznica"
)
QDRANT_URL = "http://127.0.0.1:16333"
API_URL = "http://127.0.0.1:18000"
EMPLOYEE_CODE = "recovery-only-employee"
SPECIALIST_CODE = "recovery-only-specialist"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-backup", type=Path, required=True)
    parser.add_argument("--qdrant-backup", type=Path, required=True)
    parser.add_argument(
        "--project",
        default=f"ai-kuznica-restore-{datetime.now(UTC):%Y%m%d%H%M%S}",
        help="Unique Compose project name; must start with ai-kuznica-restore-",
    )
    args = parser.parse_args()
    try:
        report = restore_and_validate(
            args.postgres_backup, args.qdrant_backup, args.project
        )
    except (OSError, ValueError, RuntimeError, httpx.HTTPError) as exc:
        _write_failure_record(args, exc)
        print(f"Recovery drill failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "passed": report["passed"],
                "project": report["project"],
                "database_chunks": report["database_chunks"],
                "qdrant_points": report["qdrant_points"],
                "api_evaluation": report["api_evaluation"],
                "research_record": report["research_record"],
            },
            indent=2,
        )
    )
    return 0 if report["passed"] else 1


def restore_and_validate(
    postgres_backup: Path, qdrant_backup: Path, project: str
) -> dict:
    postgres_backup = _backup_path(postgres_backup, "postgres")
    qdrant_backup = _backup_path(qdrant_backup, "qdrant")
    if not re.fullmatch(r"ai-kuznica-restore-[a-z0-9-]+", project):
        raise ValueError("Compose project must start with ai-kuznica-restore-")
    pg_manifest = _verify_postgres_files(postgres_backup)
    verify_qdrant_backup(qdrant_backup)
    qdrant_manifest = json.loads(
        (qdrant_backup / "manifest.json").read_text(encoding="utf-8")
    )
    env = _compose_environment()
    _compose(project, ["up", "-d", "--wait", "postgres", "qdrant"], env)
    try:
        _assert_empty_target(project, env)
        _restore_postgres(project, postgres_backup / "database.dump", env)
        engine = create_engine(DATABASE_URL)
        try:
            with engine.connect() as connection:
                rows = connection.execute(
                    text("SELECT id::text, version_id::text FROM chunks ORDER BY id")
                ).all()
                db_points = {row[0]: row[1] for row in rows}
                revisions = (
                    connection.execute(
                        text(
                            "SELECT version_num FROM alembic_version ORDER BY version_num"
                        )
                    )
                    .scalars()
                    .all()
                )
        finally:
            engine.dispose()
        if revisions != pg_manifest.get("alembic_revisions"):
            raise ValueError("restored Alembic revision differs from backup manifest")
        source_revisions = revisions
        expected_heads = sorted(
            ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_heads()
        )
        if revisions != expected_heads:
            _compose(
                project,
                ["run", "--rm", "api", "alembic", "upgrade", "head"],
                env,
            )
            engine = create_engine(DATABASE_URL)
            try:
                with engine.connect() as connection:
                    revisions = (
                        connection.execute(
                            text(
                                "SELECT version_num FROM alembic_version ORDER BY version_num"
                            )
                        )
                        .scalars()
                        .all()
                    )
            finally:
                engine.dispose()

        qdrant_points, qdrant_queries = _restore_and_check_qdrant(
            qdrant_manifest, qdrant_backup
        )
        point_map = {}
        database_versions = set(db_points.values())
        for collection, restored_points in qdrant_points.items():
            intersection = set(db_points) & set(restored_points)
            qdrant_only_ids = set(restored_points) - set(db_points)
            version_mismatches = sum(
                db_points[key] != restored_points[key] for key in intersection
            )
            qdrant_only_in_database_scope = sum(
                restored_points[key] in database_versions for key in qdrant_only_ids
            )
            point_map[collection] = {
                "points": len(restored_points),
                "matching_chunk_ids": len(intersection),
                "missing_from_qdrant": len(set(db_points) - set(restored_points)),
                "unreferenced_qdrant_points": len(qdrant_only_ids),
                "unreferenced_points_in_database_version_scope": qdrant_only_in_database_scope,
                "version_payload_mismatches": version_mismatches,
            }
        point_map_match = all(
            values["missing_from_qdrant"] == 0
            and values["unreferenced_points_in_database_version_scope"] == 0
            and values["version_payload_mismatches"] == 0
            for values in point_map.values()
        )

        _compose(project, ["up", "-d", "--wait", "api"], env)
        _wait_for_api(API_URL)
        evaluation = _api_smoke()
        passed = point_map_match and bool(evaluation.get("passed"))
        report = {
            "run_date": datetime.now(UTC).date().isoformat(),
            "run_date_local": datetime.now(ZoneInfo("Asia/Novosibirsk"))
            .date()
            .isoformat(),
            "passed": passed,
            "operation": "isolated-postgres-qdrant-restore-drill",
            "result": "passed" if passed else "failed",
            "failure_reason": (
                None
                if passed
                else "postgres_qdrant_point_map_mismatch"
                if not point_map_match
                else "api_acl_citation_smoke_failed"
            ),
            "project": project,
            "source_scope": "synthetic demo backups",
            "source_modified": False,
            "postgres_backup": str(postgres_backup.relative_to(ROOT)),
            "qdrant_backup": str(qdrant_backup.relative_to(ROOT)),
            "alembic_revisions": revisions,
            "source_alembic_revisions": source_revisions,
            "database_chunks": len(db_points),
            "qdrant_points": sum(len(points) for points in qdrant_points.values()),
            "postgres_qdrant_point_map_match": point_map_match,
            "postgres_qdrant_point_map": point_map,
            "qdrant_dense_self_query": qdrant_queries,
            "api_evaluation": {
                "passed": bool(evaluation.get("passed")),
                "search_mode": "exact",
                "llm": "off",
                "employee_login": evaluation["employee_login"],
                "specialist_login": evaluation["specialist_login"],
                "review_citation": evaluation["review_citation"],
                "citation_endpoint": evaluation["citation_endpoint"],
                "restricted_search_hidden": evaluation["restricted_search_hidden"],
                "restricted_history_denied": evaluation["restricted_history_denied"],
                "specialist_restricted_access": evaluation[
                    "specialist_restricted_access"
                ],
            },
            "qdrant_hybrid_query": "not performed; API recovery profile uses exact search without model weights",
            "cleanup": "isolated project and named volumes are retained for inspection",
            "notes": [
                "This drill restores into a unique Compose project with separate named volumes and loopback-only ports.",
                "The API smoke checks citation behavior and employee/specialist access using synthetic demo documents.",
                "Every PostgreSQL chunk must exist in Qdrant with a matching version_id; unreferenced points are only accepted when their version_id is outside the restored database scope.",
                "The project does not load or send credentials to an LLM provider.",
            ],
        }
        record_dir = ROOT / "research" / "recovery" / "runs"
        record_dir.mkdir(parents=True, exist_ok=True)
        record = record_dir / f"restore-drill-{project}.json"
        record.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return {**report, "research_record": str(record.relative_to(ROOT))}
    except Exception as exc:
        raise RuntimeError(
            f"recovery failed in isolated project {project}; stack retained for inspection"
        ) from exc


def _backup_path(path: Path, kind: str) -> Path:
    resolved = path.resolve(strict=True)
    allowed = (ROOT / "backups" / kind).resolve(strict=True)
    if not resolved.is_relative_to(allowed) or not resolved.is_dir():
        raise ValueError(f"Backup must be a folder under backups/{kind}")
    return resolved


def _write_failure_record(args: argparse.Namespace, error: Exception) -> None:
    project = re.sub(r"[^a-zA-Z0-9_-]+", "_", args.project)[:80]
    record = {
        "run_date": datetime.now(UTC).date().isoformat(),
        "run_date_local": datetime.now(ZoneInfo("Asia/Novosibirsk")).date().isoformat(),
        "operation": "isolated-postgres-qdrant-restore-drill",
        "result": "blocked-or-failed",
        "project": project,
        "postgres_backup_argument": args.postgres_backup.name,
        "qdrant_backup_argument": args.qdrant_backup.name,
        "failure_type": type(error).__name__,
        "source_modified": False,
        "notes": [
            "The detailed exception message is omitted to avoid recording local paths or connection data.",
            "Inspect the terminal output and Docker state before retrying.",
        ],
    }
    record_dir = ROOT / "research" / "recovery" / "runs"
    record_dir.mkdir(parents=True, exist_ok=True)
    (record_dir / f"restore-drill-{project}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _verify_postgres_files(path: Path) -> dict:
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1 or manifest.get("format") != "custom":
        raise ValueError("Unsupported PostgreSQL backup manifest")
    dump = path / "database.dump"
    if dump.stat().st_size != manifest.get("dump_size_bytes"):
        raise ValueError("PostgreSQL archive size does not match manifest")
    if _sha256(dump) != manifest.get("dump_sha256"):
        raise ValueError("PostgreSQL archive SHA-256 does not match manifest")
    expected = {
        "database.dump": _sha256(dump),
        "manifest.json": _sha256(path / "manifest.json"),
    }
    lines = (path / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    actual = {
        name: digest for digest, name in (line.split(maxsplit=1) for line in lines)
    }
    if actual != expected:
        raise ValueError("PostgreSQL SHA256SUMS does not match backup files")
    if {item.name for item in path.iterdir()} != {
        "database.dump",
        "manifest.json",
        "SHA256SUMS",
    }:
        raise ValueError("PostgreSQL backup contains unexpected files")
    return manifest


def _compose(project: str, args: list[str], env: dict[str, str]) -> None:
    command = [
        "docker",
        "compose",
        "--project-directory",
        str(ROOT),
        "--project-name",
        project,
        "-f",
        str(COMPOSE_FILE),
        *args,
    ]
    try:
        subprocess.run(
            command,
            check=True,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"isolated Compose command failed ({exc.returncode})"
        ) from None


def _assert_empty_target(project: str, env: dict[str, str]) -> None:
    try:
        result = subprocess.run(
            _compose_command(
                project,
                [
                    "exec",
                    "-T",
                    "postgres",
                    "psql",
                    "-U",
                    "kuznica",
                    "-d",
                    "kuznica",
                    "-Atqc",
                    "SELECT count(*) FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace",
                ],
            ),
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
    except subprocess.CalledProcessError:
        raise RuntimeError(
            "could not confirm the isolated PostgreSQL target is empty"
        ) from None
    if result.stdout.strip() != "0":
        raise ValueError("isolated PostgreSQL target is not empty; refusing restore")
    with httpx.Client(base_url=QDRANT_URL, timeout=5, trust_env=False) as client:
        existing = client.get("/collections")
        existing.raise_for_status()
        if existing.json()["result"]["collections"]:
            raise ValueError("isolated Qdrant target is not empty; refusing restore")


def _restore_postgres(project: str, archive: Path, env: dict[str, str]) -> None:
    command = _compose_command(
        project,
        [
            "exec",
            "-T",
            "postgres",
            "pg_restore",
            "--no-owner",
            "--no-acl",
            "-U",
            "kuznica",
            "-d",
            "kuznica",
        ],
    )
    try:
        with archive.open("rb") as source:
            subprocess.run(
                command,
                check=True,
                stdin=source,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env,
            )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"isolated pg_restore failed ({exc.returncode})") from None


def _restore_and_check_qdrant(
    manifest: dict, backup: Path
) -> tuple[dict[str, dict[str, str]], dict[str, bool]]:
    points = {}
    query_checks = {}
    with httpx.Client(base_url=QDRANT_URL, timeout=120, trust_env=False) as client:
        for item in manifest["collections"]:
            collection = item["collection"]
            with (backup / item["file"]).open("rb") as snapshot:
                response = client.post(
                    f"/collections/{collection}/snapshots/upload",
                    params={"priority": "snapshot", "wait": "true"},
                    files={
                        "snapshot": (item["file"], snapshot, "application/octet-stream")
                    },
                )
            response.raise_for_status()
            collection_points = {}
            offset = None
            while True:
                payload = {"limit": 256, "with_payload": True, "with_vector": True}
                if offset is not None:
                    payload["offset"] = offset
                page = client.post(
                    f"/collections/{collection}/points/scroll", json=payload
                )
                page.raise_for_status()
                result = page.json()["result"]
                for point in result["points"]:
                    version_id = point.get("payload", {}).get("version_id")
                    if not version_id:
                        raise ValueError(
                            f"Qdrant point {point['id']} has no version_id payload"
                        )
                    point_id = str(point["id"])
                    collection_points[point_id] = version_id
                    if len(collection_points) == 1:
                        vectors = point.get("vector")
                        dense = (
                            vectors.get("dense") if isinstance(vectors, dict) else None
                        )
                        if not isinstance(dense, list) or not dense:
                            raise ValueError(
                                f"Qdrant point {point_id} has no dense vector"
                            )
                        query = client.post(
                            f"/collections/{collection}/points/query",
                            json={
                                "query": dense,
                                "using": "dense",
                                "filter": {
                                    "must": [
                                        {
                                            "key": "version_id",
                                            "match": {"value": version_id},
                                        }
                                    ]
                                },
                                "limit": 1,
                            },
                        )
                        query.raise_for_status()
                        matches = query.json()["result"]["points"]
                        if not matches or str(matches[0]["id"]) != point_id:
                            raise ValueError(
                                f"Qdrant dense self-query failed for {collection}"
                            )
                        query_checks[collection] = True
                offset = result.get("next_page_offset")
                if offset is None:
                    break
            points[collection] = collection_points
    return points, query_checks


def _compose_command(project: str, args: list[str]) -> list[str]:
    return [
        "docker",
        "compose",
        "--project-directory",
        str(ROOT),
        "--project-name",
        project,
        "-f",
        str(COMPOSE_FILE),
        *args,
    ]


def _wait_for_api(url: str) -> None:
    with httpx.Client(base_url=url, timeout=3, trust_env=False) as client:
        for _ in range(60):
            try:
                if client.get("/health/live").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
    raise RuntimeError("isolated recovery API did not become healthy")


def _api_smoke() -> dict[str, bool]:
    with (
        httpx.Client(base_url=API_URL, timeout=15, trust_env=False) as employee,
        httpx.Client(base_url=API_URL, timeout=15, trust_env=False) as specialist,
    ):
        employee_login = employee.post(
            "/api/v1/demo/session", json={"code": EMPLOYEE_CODE}
        )
        specialist_login = specialist.post(
            "/api/v1/demo/session", json={"code": SPECIALIST_CODE}
        )
        employee_search = employee.get(
            "/api/v1/search",
            params={"q": "Р-18 пункт 2.3", "as_of": "2026-11-15"},
        )
        employee_search.raise_for_status()
        review_citations = [
            item
            for item in employee_search.json()["citations"]
            if item["version_id"] == "agency-review-2026-01"
            and item.get("locator", {}).get("section") == "2.3"
        ]
        citation_ok = False
        if review_citations:
            citation_id = review_citations[0]["chunk_id"]
            citation_response = specialist.get(f"/api/v1/citations/{citation_id}")
            citation_response.raise_for_status()
            citation_ok = citation_response.json()["chunk_id"] == citation_id

        employee_restricted_search = employee.get(
            "/api/v1/search",
            params={"q": "П-07 финансовый директор", "as_of": "2026-11-15"},
        )
        specialist_restricted_search = specialist.get(
            "/api/v1/search",
            params={"q": "П-07 финансовый директор", "as_of": "2026-11-15"},
        )
        employee_restricted_search.raise_for_status()
        specialist_restricted_search.raise_for_status()
        employee_hidden = all(
            item["version_id"] != "agency-exception-2026-07"
            for item in employee_restricted_search.json()["citations"]
        )
        specialist_visible = any(
            item["version_id"] == "agency-exception-2026-07"
            for item in specialist_restricted_search.json()["citations"]
        )
        employee_history = employee.get("/api/v1/documents/agency-exception/versions")
        specialist_history = specialist.get(
            "/api/v1/documents/agency-exception/versions"
        )
        return {
            "passed": (
                employee_login.is_success
                and employee_login.json().get("profile") == "employee"
                and specialist_login.is_success
                and specialist_login.json().get("profile") == "specialist"
                and bool(review_citations)
                and citation_ok
                and employee_hidden
                and employee_history.status_code == 404
                and specialist_history.is_success
                and specialist_visible
            ),
            "employee_login": employee_login.is_success
            and employee_login.json().get("profile") == "employee",
            "specialist_login": specialist_login.is_success
            and specialist_login.json().get("profile") == "specialist",
            "review_citation": bool(review_citations),
            "citation_endpoint": citation_ok,
            "restricted_search_hidden": employee_hidden,
            "restricted_history_denied": employee_history.status_code == 404,
            "specialist_restricted_access": specialist_history.is_success
            and specialist_visible,
        }


if __name__ == "__main__":
    raise SystemExit(main())
