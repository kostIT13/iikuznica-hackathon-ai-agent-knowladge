from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

DEFAULT_OUTPUT_DIR = Path("backups/qdrant")
MANIFEST_VERSION = 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create and verify private Qdrant collection snapshots."
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()

    try:
        if args.verify:
            verify_backup(args.verify)
            print(f"Verified Qdrant backup: {args.verify}")
        else:
            path = create_backup(args.output_dir)
            print(f"Created Qdrant backup: {path}")
        return 0
    except (
        OSError,
        ValueError,
        httpx.HTTPError,
        KeyError,
        json.JSONDecodeError,
    ) as exc:
        print(f"Qdrant backup failed: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1


def create_backup(output_dir: Path) -> Path:
    base_url = os.getenv("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
    headers = {}
    api_key = os.getenv("QDRANT_API_KEY")
    if api_key:
        headers["api-key"] = api_key

    output_dir.mkdir(parents=True, exist_ok=True)
    backup_id = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    staging = Path(tempfile.mkdtemp(prefix=f".{backup_id}-", dir=output_dir))
    published = output_dir / backup_id
    try:
        with httpx.Client(base_url=base_url, headers=headers, timeout=120) as client:
            collection_response = client.get("/collections")
            collection_response.raise_for_status()
            collections = sorted(
                item["name"]
                for item in collection_response.json()["result"]["collections"]
            )
            if not collections:
                raise ValueError("Qdrant has no collections to back up")

            snapshots = []
            for collection in collections:
                if not re.fullmatch(r"[A-Za-z0-9_-]+", collection):
                    raise ValueError(f"Unsupported collection name: {collection!r}")
                created_response = client.post(
                    f"/collections/{collection}/snapshots", params={"wait": "true"}
                )
                created_response.raise_for_status()
                created = created_response.json()["result"]
                snapshot_name = created["name"]
                if not re.fullmatch(r"[A-Za-z0-9_.-]+", snapshot_name):
                    raise ValueError(f"Unsupported snapshot name: {snapshot_name!r}")
                downloaded = client.get(
                    f"/collections/{collection}/snapshots/{snapshot_name}"
                )
                downloaded.raise_for_status()
                content = downloaded.content
                expected_size = created.get("size")
                if expected_size is not None and len(content) != expected_size:
                    raise ValueError(
                        f"Snapshot size mismatch for {collection}: "
                        f"expected {expected_size}, got {len(content)}"
                    )
                filename = f"{collection}.snapshot"
                target = staging / filename
                target.write_bytes(content)
                _restrict_file(target)
                snapshots.append(
                    {
                        "collection": collection,
                        "file": filename,
                        "snapshot_name": snapshot_name,
                        "creation_time": created.get("creation_time"),
                        "size_bytes": len(content),
                        "qdrant_checksum": created.get("checksum"),
                        "sha256": hashlib.sha256(content).hexdigest(),
                    }
                )
                deleted = client.delete(
                    f"/collections/{collection}/snapshots/{snapshot_name}"
                )
                deleted.raise_for_status()

        manifest = {
            "schema_version": MANIFEST_VERSION,
            "backup_id": backup_id,
            "created_at": datetime.now(UTC).isoformat(),
            "qdrant_url": _safe_url(base_url),
            "collections": snapshots,
            "consistency": "Each collection snapshot is created independently; pause all index writes during the PostgreSQL/Qdrant backup window.",
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        _restrict_file(manifest_path)
        _write_checksums(
            staging, [item["file"] for item in snapshots] + ["manifest.json"]
        )
        if os.name != "nt":
            staging.chmod(0o700)
        staging.rename(published)
        return published
    except Exception:
        _remove_own_staging(staging)
        raise


def verify_backup(path: Path) -> None:
    if not path.is_dir() or path.is_symlink():
        raise ValueError("Backup path must be a regular directory")
    manifest_path = path / "manifest.json"
    checksums_path = path / "SHA256SUMS"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != MANIFEST_VERSION:
        raise ValueError("Unsupported Qdrant manifest version")
    collections = manifest.get("collections")
    if not isinstance(collections, list) or not collections:
        raise ValueError("Manifest contains no collection snapshots")
    expected_files = {"manifest.json", "SHA256SUMS"}
    for item in collections:
        filename = item["file"]
        if Path(filename).name != filename or filename in expected_files:
            raise ValueError(f"Unsafe or duplicate snapshot file entry: {filename!r}")
        expected_files.add(filename)
        snapshot_path = path / filename
        if snapshot_path.is_symlink() or not snapshot_path.is_file():
            raise ValueError(f"Missing or unsafe snapshot file: {filename}")
        content = snapshot_path.read_bytes()
        if len(content) != item["size_bytes"]:
            raise ValueError(f"Snapshot size mismatch: {filename}")
        if hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise ValueError(f"Snapshot SHA-256 mismatch: {filename}")
    actual_files = {entry.name for entry in path.iterdir()}
    if actual_files != expected_files:
        raise ValueError("Backup directory contains missing or unexpected files")
    _verify_checksum_file(path, checksums_path, expected_files - {"SHA256SUMS"})


def _write_checksums(directory: Path, filenames: list[str]) -> None:
    lines = []
    for filename in sorted(filenames):
        digest = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
        lines.append(f"{digest}  {filename}")
    path = directory / "SHA256SUMS"
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    _restrict_file(path)


def _verify_checksum_file(directory: Path, path: Path, filenames: set[str]) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or unsafe SHA256SUMS")
    parsed = {}
    for line in path.read_text(encoding="ascii").splitlines():
        digest, separator, filename = line.partition("  ")
        if not separator or filename in parsed:
            raise ValueError("Malformed SHA256SUMS")
        parsed[filename] = digest
    if set(parsed) != filenames:
        raise ValueError("SHA256SUMS entries do not match backup contents")
    for filename, digest in parsed.items():
        actual = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError(f"SHA256SUMS mismatch: {filename}")


def _safe_url(url: str) -> str:
    parsed = httpx.URL(url)
    return str(
        parsed.copy_with(username=None, password=None, query=None, fragment=None)
    )


def _restrict_file(path: Path) -> None:
    if os.name != "nt":
        path.chmod(0o600)


def _remove_own_staging(path: Path) -> None:
    if path.is_dir() and path.name.startswith(".") and not path.is_symlink():
        shutil.rmtree(path)


if __name__ == "__main__":
    raise SystemExit(main())
