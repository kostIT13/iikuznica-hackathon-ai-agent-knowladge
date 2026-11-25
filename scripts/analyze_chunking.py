"""Write a structural-only report for the synthetic evaluation corpus."""

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from ai_kuznica.documents import publication
from ai_kuznica.documents.domain.chunks import CHUNKING_VERSION
from ai_kuznica.ingestion import chunking
from ai_kuznica.ingestion.chunking.markdown import MAX_CHUNK_CHARACTERS
from ai_kuznica.ingestion.manifest.prepare import prepare_manifest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "fixtures/evaluation/manifest.yaml"
DOCUMENT_ROOT = ROOT / "fixtures/evaluation"


def _git_value(*args: str) -> str | None:
    try:
        value = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return value or None


def main() -> int:
    started = datetime.now(UTC)
    documents, _ = prepare_manifest(MANIFEST, DOCUMENT_ROOT)
    sections = [
        section
        for document in documents
        for version in document.versions
        for section in version.sections
    ]
    children = [child for section in sections for child in section.children]
    report = {
        "report_type": "structural_chunking_only",
        "run_started_at_utc": started.isoformat(),
        "git_commit": _git_value("rev-parse", "HEAD"),
        "git_worktree_dirty": _git_value("status", "--porcelain") not in (None, ""),
        "dataset_manifest": "fixtures/evaluation/manifest.yaml",
        "dataset_manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "chunker_source_sha256": hashlib.sha256(
            Path(chunking.__file__).read_bytes()
        ).hexdigest(),
        "publication_source_sha256": hashlib.sha256(
            Path(publication.__file__).read_bytes()
        ).hexdigest(),
        "documents": len(documents),
        "versions": sum(len(document.versions) for document in documents),
        "sections": len(sections),
        "long_sections": sum(bool(section.children) for section in sections),
        "parent_chunks": len(sections),
        "child_chunks": len(children),
        "table_child_chunks": sum(child.table_rows is not None for child in children),
        "chunking_version": CHUNKING_VERSION,
        "target_child_characters": MAX_CHUNK_CHARACTERS,
        "maximum_child_characters": max(
            (len(child.excerpt) for child in children), default=0
        ),
        "embedding_or_retrieval_run": False,
    }
    timestamp = started.strftime("%Y%m%dT%H%M%S%fZ")
    output = ROOT / "research/retrieval/runs" / f"chunking-{timestamp}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
