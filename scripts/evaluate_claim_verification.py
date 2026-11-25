"""Evaluate deterministic claim grounding against a synthetic held-out set."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from ai_kuznica.agent.generation.grounding import claim_is_grounded
from ai_kuznica.documents.domain.models import Citation

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "research/agent/claim-verification-heldout.json"
DEFAULT_OUTPUT_DIR = ROOT / "research/agent/runs"


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * fraction))
    return ordered[index]


def evaluate(dataset_path: Path) -> dict[str, object]:
    dataset_bytes = dataset_path.read_bytes()
    cases = json.loads(dataset_bytes)
    latencies_ms: list[float] = []
    results = []
    true_positive = false_positive = false_negative = true_negative = 0

    for case in cases:
        citation = Citation(
            uuid4(),
            "synthetic",
            "Synthetic policy",
            None,
            "v1",
            date(2026, 1, 1),
            None,
            None,
            None,
            case["source"],
        )
        started = time.perf_counter_ns()
        accepted = claim_is_grounded(
            case["claim"], case["quote"], ["S1"], {"S1": citation}
        )
        latencies_ms.append((time.perf_counter_ns() - started) / 1_000_000)
        expected = case["expected_supported"]
        if accepted and expected:
            true_positive += 1
        elif accepted:
            false_positive += 1
        elif expected:
            false_negative += 1
        else:
            true_negative += 1
        results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "expected_supported": expected,
                "accepted": accepted,
                "correct": accepted == expected,
                "latency_ms": round(latencies_ms[-1], 4),
            }
        )

    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive
        else 0.0
    )
    recall = (
        true_positive / (true_positive + false_negative)
        if true_positive + false_negative
        else 0.0
    )
    positive_count = true_positive + false_negative
    return {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "commit": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "dataset": str(dataset_path.relative_to(ROOT)).replace("\\", "/"),
        "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
        "method": "deterministic quote, number, and date validation; no LLM call",
        "sample_count": len(cases),
        "metrics": {
            "precision": round(precision, 4),
            "false_refusal_rate": round(false_negative / positive_count, 4)
            if positive_count
            else 0.0,
            "recall": round(recall, 4),
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "true_negative": true_negative,
            "latency_ms_mean": round(statistics.mean(latencies_ms), 4),
            "latency_ms_p50": round(percentile(latencies_ms, 0.50), 4),
            "latency_ms_p95": round(percentile(latencies_ms, 0.95), 4),
        },
        "cases": results,
        "limitations": [
            "Synthetic set is small and does not estimate production quality.",
            "This measures the deterministic validator only, not LLM generation or prompt-injection resistance.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(args.dataset.resolve())
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = (
        args.output or DEFAULT_OUTPUT_DIR / f"claim-verification-{timestamp}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {"report": str(output_path), **report["metrics"]},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
