import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from sqlalchemy import create_engine, delete, select

from ai_kuznica.documents.schema import (
    chunks,
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.ingestion.manifest import prepare_manifest
from ai_kuznica.processes.schema import processes

DEMO = Path(__file__).resolve().parents[1] / "fixtures" / "demo"


def test_manifest_rejects_duplicate_access_keys(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.yaml"
    manifest_path.write_text(
        "documents:\n  - allowed_profiles: [employee]\n    allowed_profiles: [specialist]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate YAML key"):
        prepare_manifest(manifest_path, tmp_path)


def test_cli_keeps_citation_ids_and_rolls_back_a_changed_version(
    tmp_path: Path,
) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is needed for the PostgreSQL integration test")

    root = tmp_path / "demo"
    shutil.copytree(DEMO, root)
    manifest_path = root / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    prefix = f"test-{uuid4().hex[:12]}-"
    for document in manifest["documents"]:
        document["id"] = prefix + document["id"]
        for version in document["versions"]:
            version["id"] = prefix + version["id"]
            if "replaces" in version:
                version["replaces"] = prefix + version["replaces"]
    for process in manifest["processes"]:
        process["id"] = prefix + process["id"]
        for rule in process["rules"]:
            rule["id"] = prefix + rule["id"]
            rule["evidence"]["version_id"] = prefix + rule["evidence"]["version_id"]
            if "overrides" in rule:
                rule["overrides"] = prefix + rule["overrides"]
    manifest_path.write_text(
        yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8"
    )
    ids = [document["id"] for document in manifest["documents"]]
    env = {**os.environ, "DATABASE_URL": database_url, "DOCUMENT_FILES_ROOT": str(root)}
    engine = create_engine(database_url)

    def import_bundle() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "ai_kuznica.ingestion", str(manifest_path)],
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=25,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: import_bundle(), range(2)))
        for result in results:
            assert result.returncode == 0, result.stderr
        first, second = (json.loads(result.stdout) for result in results)
        assert first == second
        assert (first["documents"], first["versions"], first["chunks"]) == (15, 18, 18)
        with engine.connect() as connection:
            title = connection.scalar(
                select(documents.c.title).where(documents.c.id == ids[0])
            )
            assert title == "Регламент Р-12. Агентские договоры"
            stored = connection.execute(
                select(chunks.c.id, chunks.c.version_id, chunks.c.section)
                .join(document_versions)
                .where(document_versions.c.document_id.in_(ids))
            ).all()
        assert {(str(row.id), row.version_id, row.section) for row in stored} == {
            (row["chunk_id"], row["version_id"], row["section"])
            for row in first["citations"]
        }

        manifest["documents"][0]["allowed_profiles"] = []
        manifest_path.write_text(
            yaml.safe_dump(manifest, allow_unicode=True), encoding="utf-8"
        )
        source = root / manifest["documents"][1]["versions"][0]["file"]
        original = source.read_text(encoding="utf-8")
        source.write_text(original + "\nИзменённый текст.\n", encoding="utf-8")
        rejected = import_bundle()
        assert rejected.returncode == 1
        assert "create a new version ID" in rejected.stderr

        with engine.connect() as connection:
            grants = connection.execute(
                select(document_acl.c.profile).where(
                    document_acl.c.document_id == ids[0]
                )
            ).scalars()
            assert set(grants) == {"employee", "specialist"}

        source.write_text(original, encoding="utf-8")
        assert import_bundle().returncode == 0
        with engine.connect() as connection:
            grants = connection.execute(
                select(document_acl.c.profile).where(
                    document_acl.c.document_id == ids[0]
                )
            ).all()
            assert not grants
    finally:
        with engine.begin() as connection:
            connection.execute(
                delete(processes).where(
                    processes.c.id.in_(
                        [process["id"] for process in manifest["processes"]]
                    )
                )
            )
            connection.execute(delete(documents).where(documents.c.id.in_(ids)))
        engine.dispose()
