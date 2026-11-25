"""Run the claim verification held-out set through its optional LLM review."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import time
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from ai_kuznica.agent.generation.answer import AnswerGenerator, Claim
from ai_kuznica.agent.generation.grounding import (
    claim_is_grounded,
    requires_semantic_review,
)
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.providers.llm import LlmError, LlmSettings

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = ROOT / "research/agent/claim-verification-heldout.json"
DEFAULT_OUTPUT_DIR = ROOT / "research/agent/runs"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    dataset_path = args.dataset.resolve()
    dataset_bytes = dataset_path.read_bytes()
    cases = json.loads(dataset_bytes)
    settings = LlmSettings.from_env()
    settings = LlmSettings(
        settings.base_url,
        settings.model,
        settings.api_key,
        settings.timeout_seconds,
        True,
        settings.claim_review_timeout_seconds,
    )
    generator = AnswerGenerator(settings)

    review_claims: list[tuple[Claim, list[str]]] = []
    sources: dict[str, Citation] = {}
    review_case_indices: list[int] = []
    deterministic_decisions: list[bool] = []
    for index, case in enumerate(cases):
        source_id = f"S{index + 1}"
        source = Citation(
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
        sources[source_id] = source
        accepted = claim_is_grounded(case["claim"], case["quote"], [source_id], sources)
        deterministic_decisions.append(accepted)
        if accepted and requires_semantic_review(case["claim"]):
            review_case_indices.append(index)
            review_claims.append(
                (
                    Claim(
                        text=case["claim"],
                        quote=case["quote"],
                        source_ids=[source_id],
                    ),
                    [source_id],
                )
            )

    started = time.perf_counter()
    error_kind = None
    error_stage = None
    try:
        review_result = asyncio.run(generator._review_claims(review_claims, sources))
    except LlmError as error:
        review_result = None
        error_kind = error.kind
        error_stage = error.failure_stage
    wall_latency_ms = (time.perf_counter() - started) * 1000

    decisions = deterministic_decisions[:]
    if review_result is None:
        for index in review_case_indices:
            decisions[index] = False
    else:
        for index, supported in zip(
            review_case_indices, review_result.decisions, strict=True
        ):
            decisions[index] = deterministic_decisions[index] and supported

    true_positive = sum(
        decision and case["expected_supported"]
        for decision, case in zip(decisions, cases, strict=True)
    )
    false_positive = sum(
        decision and not case["expected_supported"]
        for decision, case in zip(decisions, cases, strict=True)
    )
    false_negative = sum(
        not decision and case["expected_supported"]
        for decision, case in zip(decisions, cases, strict=True)
    )
    true_negative = sum(
        not decision and not case["expected_supported"]
        for decision, case in zip(decisions, cases, strict=True)
    )
    positive_count = true_positive + false_negative
    precision = (
        true_positive / (true_positive + false_positive)
        if true_positive + false_positive
        else 0.0
    )
    results = [
        {
            "id": case["id"],
            "category": case["category"],
            "expected_supported": case["expected_supported"],
            "deterministic_accepted": deterministic_decisions[index],
            "semantic_review_applied": index in review_case_indices,
            "accepted": decisions[index],
            "correct": decisions[index] == case["expected_supported"],
        }
        for index, case in enumerate(cases)
    ]
    report = {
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
        "provider_model": settings.model,
        "method": "deterministic grounding plus optional LLM semantic review",
        "review_error_kind": error_kind,
        "review_error_stage": error_stage,
        "review_case_ids": [cases[index]["id"] for index in review_case_indices],
        "sample_count": len(cases),
        "metrics": {
            "precision": round(precision, 4),
            "false_refusal_rate": round(false_negative / positive_count, 4)
            if positive_count
            else 0.0,
            "recall": round(true_positive / positive_count, 4)
            if positive_count
            else 0.0,
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "true_negative": true_negative,
            "review_cases": len(review_case_indices),
            "review_latency_ms_provider": round(review_result.elapsed_ms, 2)
            if review_result
            else None,
            "review_latency_ms_wall": round(wall_latency_ms, 2),
            "prompt_tokens": review_result.prompt_tokens if review_result else None,
            "completion_tokens": review_result.completion_tokens
            if review_result
            else None,
        },
        "cases": results,
        "limitations": [
            "Small synthetic set; review outcomes vary by provider model and model revision.",
            "Token usage is recorded when returned by the provider; monetary cost depends on provider pricing.",
        ],
    }
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = (
        args.output or DEFAULT_OUTPUT_DIR / f"claim-review-live-{timestamp}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "report": str(output_path),
                **report["metrics"],
                "review_error_kind": error_kind,
                "review_error_stage": error_stage,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
