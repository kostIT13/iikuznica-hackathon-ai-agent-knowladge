"""Evaluate ambiguous intent routing and persist a private-data-free report."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from ai_kuznica.agent.routing.intent import (
    CONFIDENCE_THRESHOLD,
    ROUTING_CANDIDATE,
    LlmIntentRouter,
)
from ai_kuznica.providers.llm import LlmSettings

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "research/agent/intent-routing-set.json"
DEFAULT_OUTPUT_DIR = ROOT / "research/agent/runs"


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * fraction))
    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    dataset_path = args.dataset.resolve()
    dataset_bytes = dataset_path.read_bytes()
    cases = json.loads(dataset_bytes)
    settings = LlmSettings.from_env()
    router = LlmIntentRouter(settings)
    outcomes = []
    attempted_latencies: list[float] = []
    prompt_tokens = completion_tokens = 0
    api_errors = 0

    for case in cases:
        started = time.perf_counter()
        decision = router.route(case["question"])
        wall_ms = (time.perf_counter() - started) * 1000
        candidate = bool(ROUTING_CANDIDATE.search(case["question"]))
        if decision is None:
            routed_intent = "passages"
            confidence = None
            if candidate:
                api_errors += 1
        else:
            confidence = decision.confidence
            routed_intent = (
                decision.intent if confidence >= CONFIDENCE_THRESHOLD else "passages"
            )
            attempted_latencies.append(decision.latency_ms or wall_ms)
            prompt_tokens += decision.prompt_tokens or 0
            completion_tokens += decision.completion_tokens or 0
        outcomes.append(
            {
                "id": case["id"],
                "expected_intent": case["expected_intent"],
                "routed_intent": routed_intent,
                "confidence": confidence,
                "candidate": candidate,
                "correct": routed_intent == case["expected_intent"],
                "wall_latency_ms": round(wall_ms, 2),
                "provider_latency_ms": round(decision.latency_ms, 2)
                if decision and decision.latency_ms is not None
                else None,
            }
        )

    correct = sum(outcome["correct"] for outcome in outcomes)
    candidate_count = sum(outcome["candidate"] for outcome in outcomes)
    fallback_count = sum(
        outcome["routed_intent"] == "passages" and outcome["candidate"]
        for outcome in outcomes
    )
    report = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "commit": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "working_tree_dirty": bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        ),
        "dataset": str(dataset_path.relative_to(ROOT)).replace("\\", "/"),
        "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
        "provider_model": settings.model,
        "confidence_threshold": CONFIDENCE_THRESHOLD,
        "sample_count": len(cases),
        "metrics": {
            "intent_accuracy": round(correct / len(cases), 4) if cases else 0.0,
            "candidate_count": candidate_count,
            "fallback_rate_for_candidates": round(fallback_count / candidate_count, 4)
            if candidate_count
            else 0.0,
            "api_error_count": api_errors,
            "latency_ms_mean": round(statistics.mean(attempted_latencies), 2)
            if attempted_latencies
            else None,
            "latency_ms_p50": round(percentile(attempted_latencies, 0.50), 2)
            if attempted_latencies
            else None,
            "latency_ms_p95": round(percentile(attempted_latencies, 0.95), 2)
            if attempted_latencies
            else None,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
        },
        "cases": outcomes,
        "limitations": [
            "Small synthetic set, one configured model revision, and no document retrieval in this routing-only evaluation.",
            "Monetary cost depends on provider pricing; report records token usage only.",
        ],
    }
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = args.output or DEFAULT_OUTPUT_DIR / f"intent-routing-{timestamp}.json"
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
