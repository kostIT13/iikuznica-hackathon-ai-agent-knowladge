"""Pure regression checks for retrieval evaluation report objects."""

import math
from typing import Any


def regression_failures(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    *,
    required_modes: list[str],
    metrics: list[str],
    allowed_metric_drop: float,
    max_restricted_leak_rate: float,
) -> list[str]:
    """Return baseline, quality, or access-isolation violations."""
    failures = []
    for field in (
        "split",
        "corpus_manifest_sha256",
        "dataset_cases",
        "embedding_model",
        "embedding_revision",
        "index_chunking_versions",
        "top_k",
    ):
        if candidate.get(field) != baseline.get(field):
            failures.append(f"incompatible evaluation field: {field}")

    baseline_modes = baseline.get("modes", {})
    candidate_modes = candidate.get("modes", {})
    if not isinstance(baseline_modes, dict) or not isinstance(candidate_modes, dict):
        return [*failures, "baseline and candidate must contain mode objects"]

    for mode in required_modes:
        expected = baseline_modes.get(mode)
        actual = candidate_modes.get(mode)
        if not isinstance(expected, dict) or not isinstance(actual, dict):
            failures.append(f"missing required retrieval mode: {mode}")
            continue

        leakage = actual.get("restricted_source_leak_rate")
        if (
            not isinstance(leakage, (int, float))
            or not math.isfinite(leakage)
            or leakage > max_restricted_leak_rate
        ):
            failures.append(
                f"{mode}.restricted_source_leak_rate={leakage!r} "
                f"exceeds {max_restricted_leak_rate}"
            )

        for metric in metrics:
            before = expected.get(metric)
            after = actual.get(metric)
            if (
                not isinstance(before, (int, float))
                or not math.isfinite(before)
                or not isinstance(after, (int, float))
                or not math.isfinite(after)
            ):
                failures.append(f"{mode}.{metric} is missing or not numeric")
                continue
            floor = max(0.0, before - allowed_metric_drop)
            if after < floor:
                failures.append(
                    f"{mode}.{metric}={after:.4f} is below baseline floor {floor:.4f} "
                    f"(baseline {before:.4f}, allowed drop {allowed_metric_drop:.4f})"
                )
    return failures
