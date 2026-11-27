"""Compare exact, dense, sparse, and RRF retrieval on the golden set."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import httpx
from sqlalchemy import create_engine, select

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.config import Settings
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.adapters.postgres.schema import document_versions
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.processes.adapters.postgres.signatory import PostgresSignatoryRuleStore
from ai_kuznica.processes.application.signatory import resolve_signatory
from ai_kuznica.retrieval.adapters.embeddings.bge_m3 import BGE_REVISION, BgeM3Encoder
from ai_kuznica.retrieval.adapters.qdrant.index import QdrantIndex
from ai_kuznica.retrieval.application.search import DocumentSearch
from ai_kuznica.retrieval.domain.models import Embedding

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ROOT = ROOT / "research"
GOLDEN_SET = RESEARCH_ROOT / "retrieval" / "golden.json"
MANIFEST = ROOT / "fixtures" / "evaluation" / "manifest.yaml"
MODES = ("exact", "dense", "sparse", "rrf")
TOP_K = 10


def _load_cases(split: str) -> tuple[dict, list[dict]]:
    payload = json.loads(GOLDEN_SET.read_text(encoding="utf-8"))
    digest = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()
    if payload["source_manifest_sha256"] != digest:
        raise ValueError("Golden set does not match the current corpus manifest")
    cases = payload["cases"]
    if split != "all":
        cases = [case for case in cases if case["split"] == split]
    if not cases:
        raise ValueError(f"No cases found for split {split}")
    return payload, cases


def _git_commit() -> str:
    try:
        result = subprocess.run(
            ("git", "rev-parse", "HEAD"),
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip()


def _git_worktree_dirty() -> bool | None:
    try:
        result = subprocess.run(
            ("git", "status", "--porcelain"),
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return bool(result.stdout.strip())


def _encode_queries(
    encoder: BgeM3Encoder, cases: list[dict]
) -> tuple[list[Embedding], dict]:
    started = perf_counter()
    first = encoder.encode([cases[0]["query"]])[0]
    cold_ms = (perf_counter() - started) * 1000
    embeddings = [first]
    started = perf_counter()
    for offset in range(1, len(cases), 32):
        batch = cases[offset : offset + 32]
        embeddings.extend(encoder.encode([case["query"] for case in batch]))
    warm_ms = (perf_counter() - started) * 1000
    return embeddings, {
        "first_encode_ms": round(cold_ms, 2),
        "remaining_batches_ms": round(warm_ms, 2),
        "queries": len(embeddings),
    }


def _retrieve(
    mode: str,
    case: dict,
    embedding: Embedding,
    profile: Profile,
    as_of: date,
    search: DocumentSearch,
) -> list[Citation]:
    if mode == "exact":
        return search.search(
            case["query"], profile, as_of, TOP_K, exact_only=True
        ).citations

    return search.search_embedded(profile, as_of, TOP_K, embedding, mode).citations


def _citation_key(citation: Citation) -> tuple[str, str | None]:
    return citation.version_id, citation.section


def _metrics(
    cases: list[dict], rows: list[dict], latencies: list[float], latency_samples: int
) -> dict:
    answerable = [row for row in rows if row["required"]]
    total_required = sum(len(row["required"]) for row in answerable)
    found_required = sum(len(row["found"]) for row in answerable)
    recalls = [len(row["found_at_5"]) / len(row["required"]) for row in answerable]
    recalls10 = [len(row["found"]) / len(row["required"]) for row in answerable]
    reciprocal = [row["reciprocal_rank"] for row in answerable]
    multi = [row for row in answerable if len(row["required"]) > 1]
    unsupported = [row for row in rows if row["category"] == "no_answer"]
    restricted = [row for row in rows if row["category"] == "restricted_access"]
    split_names = sorted({case["split"] for case in cases})
    quota = latency_samples // len(split_names)
    if len(cases) <= latency_samples:
        selected_indices = list(range(len(cases)))
    else:
        selected_indices = [
            index
            for split_name in split_names
            for index in [
                item for item, case in enumerate(cases) if case["split"] == split_name
            ][:quota]
        ]
        selected_set = set(selected_indices)
        selected_indices.extend(
            index
            for index in range(len(cases))
            if index not in selected_set and len(selected_indices) < latency_samples
        )
    ordered = sorted(latencies[index] for index in selected_indices)
    categories = {}
    for category in sorted({row["category"] for row in rows}):
        selected = [row for row in rows if row["category"] == category]
        selected_answerable = [row for row in selected if row["required"]]
        category_total = sum(len(row["required"]) for row in selected_answerable)
        category_found = sum(len(row["found"]) for row in selected_answerable)
        summary = {"queries": len(selected)}
        if selected_answerable:
            summary.update(
                {
                    "recall_at_10": round(
                        mean(
                            len(row["found"]) / len(row["required"])
                            for row in selected_answerable
                        ),
                        4,
                    ),
                    "mrr_at_10": round(
                        mean(row["reciprocal_rank"] for row in selected_answerable), 4
                    ),
                    "required_citation_coverage": round(
                        category_found / category_total, 4
                    ),
                }
            )
        if category == "no_answer":
            summary["empty_rate"] = round(
                mean(not row["ranked"] for row in selected), 4
            )
        if category == "restricted_access":
            summary["source_leak_rate"] = round(
                mean(row["forbidden_found"] for row in selected), 4
            )
        categories[category] = summary
    return {
        "queries": len(cases),
        "answerable_queries": len(answerable),
        "recall_at_5": round(mean(recalls), 4) if recalls else None,
        "recall_at_10": round(mean(recalls10), 4) if recalls10 else None,
        "mrr_at_10": round(mean(reciprocal), 4) if reciprocal else None,
        "required_citation_coverage": round(found_required / total_required, 4)
        if total_required
        else None,
        "multi_evidence_complete_rate": round(
            mean(row["found"] == row["required"] for row in multi), 4
        )
        if multi
        else None,
        "no_answer_empty_rate": round(mean(not row["ranked"] for row in unsupported), 4)
        if unsupported
        else None,
        "restricted_source_leak_rate": round(
            mean(row["forbidden_found"] for row in restricted), 4
        )
        if restricted
        else None,
        "latency_ms": {
            "samples": len(ordered),
            "p50": round(median(ordered), 2) if ordered else None,
            "p95": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 2)
            if ordered
            else None,
        },
        "categories": categories,
    }


def evaluate(
    split: str,
    modes: list[str],
    latency_samples: int,
    *,
    torch_threads: int | None = None,
    inference_batch_size: int = 8,
) -> dict:
    started_at = datetime.now(UTC)
    payload, cases = _load_cases(split)
    settings = Settings.from_env()
    if not settings.embedding_model:
        raise ValueError("Set BGE_M3_MODEL to evaluate dense, sparse, or RRF search")
    import torch

    if torch_threads is not None:
        torch.set_num_threads(torch_threads)
    effective_torch_threads = torch.get_num_threads()
    encoder = BgeM3Encoder(
        settings.embedding_model, inference_batch_size=inference_batch_size
    )
    embeddings, embedding_latency = _encode_queries(encoder, cases)
    engine = create_engine(settings.database_url, connect_args={"connect_timeout": 3})
    with engine.connect() as connection:
        index_chunking_versions = sorted(
            connection.execute(
                select(document_versions.c.chunking_version).distinct()
            ).scalars()
        )
    registry = DocumentRegistry(engine)
    index = QdrantIndex(settings.qdrant_url, settings.embedding_model)
    search = DocumentSearch(engine, registry, (encoder, index))
    result = {
        "run_started_at_utc": started_at.isoformat(),
        "git_commit": _git_commit(),
        "git_worktree_dirty": _git_worktree_dirty(),
        "split": split,
        "embedding_model": settings.embedding_model,
        "embedding_revision": BGE_REVISION
        if settings.embedding_model == "BAAI/bge-m3"
        else None,
        "corpus_manifest_sha256": payload["source_manifest_sha256"],
        "dataset_cases": payload["counts"],
        "index_chunking_versions": index_chunking_versions,
        "runtime": {
            "torch_threads": effective_torch_threads,
            "inference_batch_size": inference_batch_size,
        },
        "embedding": embedding_latency,
        "top_k": TOP_K,
        "modes": {},
    }
    try:
        signatory_checks = []
        for case in cases:
            if "expected_role" not in case:
                continue
            profile = Profile(case["profile"])
            with engine.begin() as connection:
                decision = resolve_signatory(
                    connection,
                    registry,
                    PostgresSignatoryRuleStore(),
                    profile,
                    case["contract_type"],
                    case["legal_entity"],
                    date.fromisoformat(case["as_of"]),
                    None,
                )
            signatory_checks.append(decision.role == case["expected_role"])
        result["signatory_accuracy"] = {
            "queries": len(signatory_checks),
            "accuracy": round(mean(signatory_checks), 4) if signatory_checks else None,
        }

        for mode in modes:
            rows = []
            latencies = []
            for case, embedding in zip(cases, embeddings, strict=True):
                profile = Profile(case["profile"])
                as_of = date.fromisoformat(case["as_of"])
                started = perf_counter()
                citations = _retrieve(mode, case, embedding, profile, as_of, search)
                latencies.append((perf_counter() - started) * 1000)
                ranked = [_citation_key(citation) for citation in citations]
                required = {
                    (item["version_id"], item["section"])
                    for item in case["required_evidence"]
                }
                forbidden = set(case["forbidden_version_ids"])
                found = required.intersection(ranked)
                rows.append(
                    {
                        "id": case["id"],
                        "category": case["category"],
                        "required": required,
                        "found": found,
                        "found_at_5": found.intersection(ranked[:5]),
                        "reciprocal_rank": next(
                            (
                                1 / position
                                for position, item in enumerate(ranked, 1)
                                if item in required
                            ),
                            0.0,
                        ),
                        "ranked": ranked,
                        "forbidden_found": any(
                            citation.version_id in forbidden for citation in citations
                        ),
                    }
                )
            result["modes"][mode] = _metrics(cases, rows, latencies, latency_samples)
    finally:
        engine.dispose()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("tune", "heldout", "all"), default="all")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="all")
    parser.add_argument(
        "--latency-samples",
        type=int,
        default=100,
        help="latency query samples per channel, from 50 to 100",
    )
    parser.add_argument(
        "--torch-threads",
        type=int,
        help="set CPU intra-op threads for this evaluation process",
    )
    parser.add_argument(
        "--inference-batch-size",
        type=int,
        default=8,
        help="FlagEmbedding batch size (default: 8)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="optional report path inside research/ (default: unique timestamped file)",
    )
    args = parser.parse_args()
    if not 50 <= args.latency_samples <= 100:
        parser.error("--latency-samples must be between 50 and 100")
    if args.torch_threads is not None and args.torch_threads < 1:
        parser.error("--torch-threads must be positive")
    if args.inference_batch_size < 1:
        parser.error("--inference-batch-size must be positive")
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output or (
        Path("research/retrieval/runs") / f"run-{timestamp}-{args.split}.json"
    )
    if not output.is_absolute():
        output = ROOT / output
    output = output.resolve()
    if not output.is_relative_to(RESEARCH_ROOT.resolve()):
        parser.error(
            "Evaluation reports must be written inside the research/ directory"
        )
    modes = list(MODES) if args.mode == "all" else [args.mode]
    try:
        report = evaluate(
            args.split,
            modes,
            args.latency_samples,
            torch_threads=args.torch_threads,
            inference_batch_size=args.inference_batch_size,
        )
    except (ValueError, KeyError, OSError, httpx.HTTPError) as error:
        message = str(error) if isinstance(error, ValueError) else type(error).__name__
        parser.exit(1, f"Retrieval evaluation failed: {message}\n")
    output.parent.mkdir(parents=True, exist_ok=True)
    report["report_path"] = output.relative_to(ROOT).as_posix()
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
