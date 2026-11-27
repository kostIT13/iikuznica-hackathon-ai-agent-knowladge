"""Profile the configured BGE-M3 adapter using synthetic inputs and local weights only."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, process_time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ai_kuznica.retrieval.adapters.embeddings.bge_m3 import (  # noqa: E402
    BGE_FILES,
    BGE_MODEL,
    BGE_REVISION,
    BgeM3Encoder,
)
from ai_kuznica.retrieval.evaluation.performance.environment import (  # noqa: E402
    collect_environment,
)
from ai_kuznica.retrieval.evaluation.performance.protocol import synthetic_text  # noqa: E402
from ai_kuznica.retrieval.evaluation.performance.runner import (  # noqa: E402
    PeakMemorySampler,
    run_profiles,
)


def _git_state() -> tuple[str, bool | None]:
    try:
        commit = subprocess.run(
            ("git", "rev-parse", "HEAD"),
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ("git", "status", "--porcelain"),
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown", None
    return commit, dirty


def _resolve_cached_model(model_id: str) -> tuple[str | None, list[str]]:
    required = (
        "config.json",
        "pytorch_model.bin",
        "sparse_linear.pt",
        "colbert_linear.pt",
        "sentencepiece.bpe.model",
    )
    model_path = Path(model_id).expanduser()
    if model_path.is_dir():
        snapshot = model_path
    else:
        try:
            from huggingface_hub import snapshot_download

            snapshot = Path(
                snapshot_download(
                    repo_id=model_id,
                    revision=BGE_REVISION if model_id == BGE_MODEL else None,
                    allow_patterns=BGE_FILES,
                    local_files_only=True,
                )
            )
        except Exception as error:
            from huggingface_hub import try_to_load_from_cache

            revision = BGE_REVISION if model_id == BGE_MODEL else None
            missing = [
                name
                for name in required
                if not isinstance(
                    try_to_load_from_cache(model_id, name, revision=revision), str
                )
            ]
            return None, [*missing, f"preflight:{type(error).__name__}"]
    missing = [name for name in required if not (snapshot / name).is_file()]
    return (str(snapshot), missing) if not missing else (None, missing)


def _output_path(value: str | None, started_at: datetime) -> Path:
    if value:
        path = Path(value)
        return path if path.is_absolute() else ROOT / path
    return (
        ROOT
        / "research"
        / "retrieval"
        / "runs"
        / f"embedding-performance-{started_at.strftime('%Y%m%dT%H%M%SZ')}.json"
    )


def _write_report(path: Path, report: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Profile BGE-M3 using only pinned, locally cached model weights."
    )
    parser.add_argument("--model", default=os.getenv("BGE_M3_MODEL") or BGE_MODEL)
    parser.add_argument("--calls", type=int, default=20, help="Fixed calls per profile")
    parser.add_argument(
        "--inference-batch-size",
        type=int,
        default=8,
        help="FlagEmbedding's internal encode batch size (production default: 8).",
    )
    parser.add_argument("--batch-sizes", type=int, nargs="+", default=[1, 4, 8, 16])
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument(
        "--torch-threads",
        type=int,
        default=min(4, os.cpu_count() or 1),
        help="Set intra-op CPU threads; rerun in a fresh process to compare values.",
    )
    parser.add_argument("--output", help="Optional report path; defaults to research/.")
    args = parser.parse_args()
    if args.calls < 1 or args.torch_threads < 1 or args.inference_batch_size < 1:
        parser.error("calls, thread count, and inference batch size must be positive")
    if any(value < 1 for value in [*args.batch_sizes, *args.concurrency]):
        parser.error("batch sizes and concurrency levels must be positive")
    return args


def main() -> int:
    args = _parse_args()
    started_at = datetime.now(UTC)
    commit, dirty = _git_state()
    import torch

    torch.set_num_threads(args.torch_threads)
    model_path, missing_files = _resolve_cached_model(args.model)
    report: dict[str, object] = {
        "run_started_at_utc": started_at.isoformat(),
        "git_commit": commit,
        "git_worktree_dirty": dirty,
        "status": "blocked_missing_local_model_weights"
        if model_path is None
        else "running",
        "data_policy": "synthetic_inputs_only; no network downloads",
        "model": {
            "id": args.model,
            "revision": BGE_REVISION if args.model == BGE_MODEL else None,
            "resolved_local_path": model_path,
            "missing_files": missing_files,
        },
        "environment": collect_environment(),
        "protocol": {
            "calls_per_profile": args.calls,
            "inference_batch_size": args.inference_batch_size,
            "external_batch_sizes": args.batch_sizes,
            "request_concurrency": args.concurrency,
            "torch_threads": args.torch_threads,
            "warmup_calls_excluded": 2,
        },
        "cold_first_encode_ms": None,
        "cold_first_encode_memory": None,
        "profiles": None,
        "failure_type": None,
        "limitations": [],
    }
    output_path = _output_path(args.output, started_at)
    if model_path is None:
        report["limitations"] = [
            "The pinned model snapshot is not fully present in the local Hugging Face cache.",
            "The benchmark intentionally did not download model weights or access the network.",
        ]
        _write_report(output_path, report)
        print(
            f"Benchmark blocked: local model weights are unavailable; report={output_path}"
        )
        return 2

    try:
        encoder = BgeM3Encoder(
            model_path, inference_batch_size=args.inference_batch_size
        )
        process = psutil.Process()
        cold_rss_before = process.memory_info().rss
        cold_cpu_before = process_time()
        started = perf_counter()
        with PeakMemorySampler() as cold_sampler:
            (probe,) = encoder.encode([synthetic_text(0)])
        cold_wall_seconds = perf_counter() - started
        cold_cpu_seconds = process_time() - cold_cpu_before
        cold_rss_after = process.memory_info().rss
        if not probe.dense or not probe.sparse:
            raise RuntimeError(
                "BGE-M3 returned an incomplete dense or sparse embedding"
            )
        encoder.encode([synthetic_text(1)])
        encoder.encode([synthetic_text(2)])
        report["cold_first_encode_ms"] = round(cold_wall_seconds * 1000, 3)
        report["cold_first_encode_memory"] = {
            "process_cpu_seconds": round(cold_cpu_seconds, 3),
            "rss_before_bytes": cold_rss_before,
            "rss_after_bytes": cold_rss_after,
            "rss_peak_bytes": cold_sampler.peak_bytes,
        }
        report["profiles"] = run_profiles(
            encoder.encode,
            args.calls,
            args.batch_sizes,
            args.concurrency,
        )
    except Exception as error:
        report["status"] = "failed_during_benchmark"
        report["failure_type"] = type(error).__name__
        report["limitations"] = [
            "The exception message is intentionally omitted from the report.",
            "No production data or external provider was used.",
        ]
        report["run_completed_at_utc"] = datetime.now(UTC).isoformat()
        _write_report(output_path, report)
        print(f"Benchmark failed ({type(error).__name__}); report={output_path}")
        return 2
    except KeyboardInterrupt:
        report["status"] = "interrupted"
        report["failure_type"] = "KeyboardInterrupt"
        report["limitations"] = [
            "The run was interrupted before a complete profile was produced.",
            "Partial measurements are not reported as a baseline.",
        ]
        report["run_completed_at_utc"] = datetime.now(UTC).isoformat()
        _write_report(output_path, report)
        print(f"Benchmark interrupted; report={output_path}")
        return 130
    report["status"] = "completed"
    report["run_completed_at_utc"] = datetime.now(UTC).isoformat()
    report["limitations"] = [
        "Synthetic text measures encoder throughput only; retrieval quality must be checked separately on the heldout golden set.",
        "Repeat with different --torch-threads values in fresh processes for thread-count comparisons.",
    ]
    _write_report(output_path, report)
    print(f"Benchmark completed; report={output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
