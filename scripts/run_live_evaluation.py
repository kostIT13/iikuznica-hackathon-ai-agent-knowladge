"""Run a live LLM evaluation and store a credential-free research report."""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "research/live-eval/runs"
REQUIRED_PROVIDER_SETTINGS = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")


def _redact(value: Any, secrets: list[str]) -> Any:
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        return value
    if isinstance(value, list):
        return [_redact(item, secrets) for item in value]
    if isinstance(value, dict):
        return {key: _redact(item, secrets) for key, item in value.items()}
    return value


def _write_report(report: dict[str, Any]) -> Path:
    RUNS.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = RUNS / f"live-{timestamp}.json"
    secrets = [os.getenv(name, "") for name in REQUIRED_PROVIDER_SETTINGS]
    path.write_text(
        json.dumps(_redact(report, secrets), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def _provider_error(report: dict[str, Any]) -> bool:
    generation = report.get("generation_cases", {})
    if not isinstance(generation, dict):
        return False
    return any(
        isinstance(run, dict) and "error" in run
        for runs in generation.values()
        if isinstance(runs, list)
        for run in runs
    )


def _classify_evaluation(report: dict[str, Any]) -> dict[str, Any]:
    if _provider_error(report):
        return {
            "provider_status": "unavailable",
            "evaluation_status": "provider_unavailable",
            "quality_regression": None,
            "quality_passed": None,
        }
    quality_passed = report.get("passed") is True
    return {
        "provider_status": "available",
        "evaluation_status": "completed",
        "quality_regression": not quality_passed,
        "quality_passed": quality_passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    missing = [name for name in REQUIRED_PROVIDER_SETTINGS if not os.getenv(name)]
    if missing:
        path = _write_report(
            {
                "schema_version": 1,
                "started_at_utc": datetime.now(UTC).isoformat(),
                "provider_status": "not_configured",
                "evaluation_status": "not_run",
                "missing_settings": missing,
                "quality_regression": None,
            }
        )
        print(
            f"Live evaluation skipped: provider configuration missing; report={path.relative_to(ROOT)}"
        )
        return 0

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/evaluate_demo.py"),
            "--base-url",
            args.base_url,
            "--search-mode",
            "hybrid",
            "--llm",
            "api",
        ],
        capture_output=True,
        check=False,
        cwd=ROOT,
        text=True,
    )
    try:
        evaluation = json.loads(completed.stdout)
        if not isinstance(evaluation, dict):
            raise ValueError("evaluation output is not an object")
    except (json.JSONDecodeError, ValueError):
        path = _write_report(
            {
                "schema_version": 1,
                "started_at_utc": datetime.now(UTC).isoformat(),
                "provider_status": "unknown",
                "evaluation_status": "not_completed",
                "failure_scope": "evaluation_setup",
                "error_type": re.search(
                    r"\b(?:HTTP\w+|ConnectError|ReadTimeout|RequestError)\b",
                    completed.stderr,
                ).group(0)
                if re.search(
                    r"\b(?:HTTP\w+|ConnectError|ReadTimeout|RequestError)\b",
                    completed.stderr,
                )
                else "EvaluationSetupError",
                "quality_regression": None,
            }
        )
        print(
            f"Live evaluation could not complete; failure is separate from quality; report={path.relative_to(ROOT)}"
        )
        return 0

    classification = _classify_evaluation(evaluation)
    provider_failed = classification["provider_status"] == "unavailable"
    quality_passed = classification["quality_passed"] is True
    path = _write_report(
        {
            "schema_version": 1,
            "started_at_utc": datetime.now(UTC).isoformat(),
            **classification,
            "evaluation": evaluation,
        }
    )
    if provider_failed:
        print(
            f"Live evaluation provider unavailable; quality was not scored; report={path.relative_to(ROOT)}"
        )
        return 0
    print(
        f"Live evaluation {'passed' if quality_passed else 'failed'}; report={path.relative_to(ROOT)}"
    )
    return 0 if quality_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
