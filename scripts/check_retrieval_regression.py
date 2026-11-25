"""Compare a retrieval evaluation report with the committed quality baseline."""

import argparse
import json
from pathlib import Path
from typing import Any

from ai_kuznica.retrieval.evaluation.regression import regression_failures

ROOT = Path(__file__).resolve().parents[1]
THRESHOLDS_PATH = ROOT / "research/retrieval/regression-thresholds.json"


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            f"cannot read JSON report {path}: {type(error).__name__}"
        ) from None
    if not isinstance(value, dict):
        raise ValueError(f"JSON report must contain an object: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="candidate evaluation JSON report")
    args = parser.parse_args()
    try:
        thresholds = _load_json(THRESHOLDS_PATH)
        baseline_path = ROOT / thresholds["baseline"]
        baseline = _load_json(baseline_path)
        candidate_path = args.candidate
        if not candidate_path.is_absolute():
            candidate_path = ROOT / candidate_path
        candidate = _load_json(candidate_path)
        failures = regression_failures(
            baseline,
            candidate,
            required_modes=thresholds["required_modes"],
            metrics=thresholds["metrics"],
            allowed_metric_drop=thresholds["allowed_metric_drop"],
            max_restricted_leak_rate=thresholds["restricted_source_leak_rate"],
        )
    except (KeyError, TypeError, ValueError) as error:
        parser.exit(2, f"Invalid regression configuration/report: {error}\n")

    if failures:
        print("Retrieval regression check failed:")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print(
        "Retrieval regression check passed: "
        f"{len(thresholds['required_modes'])} modes, "
        f"{candidate['dataset_cases']['total']} cases, "
        "restricted-source leakage 0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
