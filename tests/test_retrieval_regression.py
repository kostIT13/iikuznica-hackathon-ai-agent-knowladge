import runpy
from pathlib import Path

from ai_kuznica.retrieval.evaluation.regression import regression_failures

LIVE_EVAL = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/run_live_evaluation.py")
)


def report(recall: float = 0.8, leakage: float = 0.0) -> dict:
    metrics = {
        "recall_at_10": recall,
        "mrr_at_10": 0.7,
        "required_citation_coverage": 0.8,
        "restricted_source_leak_rate": leakage,
    }
    return {
        "split": "all",
        "corpus_manifest_sha256": "same-corpus",
        "dataset_cases": {"total": 180},
        "embedding_model": "BAAI/bge-m3",
        "embedding_revision": "pinned-revision",
        "top_k": 10,
        "modes": {mode: metrics.copy() for mode in ("exact", "dense", "sparse", "rrf")},
    }


def check(candidate: dict) -> list[str]:
    return regression_failures(
        report(),
        candidate,
        required_modes=["exact", "dense", "sparse", "rrf"],
        metrics=["recall_at_10", "mrr_at_10", "required_citation_coverage"],
        allowed_metric_drop=0.02,
        max_restricted_leak_rate=0.0,
    )


def test_quality_drop_beyond_baseline_tolerance_fails() -> None:
    candidate = report(recall=0.77)
    assert any("recall_at_10" in failure for failure in check(candidate))


def test_restricted_source_leak_fails_even_when_quality_is_unchanged() -> None:
    candidate = report(leakage=0.01)
    assert any("restricted_source_leak_rate" in failure for failure in check(candidate))


def test_small_quality_variation_and_zero_leakage_pass() -> None:
    assert check(report(recall=0.79)) == []


def test_different_dataset_cannot_be_compared_to_baseline() -> None:
    candidate = report()
    candidate["dataset_cases"]["total"] = 179
    assert any("dataset_cases" in failure for failure in check(candidate))


def test_provider_outage_is_not_reported_as_quality_regression() -> None:
    classify = LIVE_EVAL["_classify_evaluation"]
    result = classify(
        {
            "passed": False,
            "generation_cases": {"case-1": [{"error": "HTTP 503"}]},
        }
    )
    assert result == {
        "provider_status": "unavailable",
        "evaluation_status": "provider_unavailable",
        "quality_regression": None,
        "quality_passed": None,
    }


def test_quality_failure_is_recorded_when_provider_was_available() -> None:
    classify = LIVE_EVAL["_classify_evaluation"]
    result = classify({"passed": False, "generation_cases": {"case-1": [{}]}})
    assert result["provider_status"] == "available"
    assert result["quality_regression"] is True


def test_report_redacts_provider_secrets() -> None:
    redact = LIVE_EVAL["_redact"]
    assert redact({"answer": "token-value"}, ["token-value"]) == {
        "answer": "[REDACTED]"
    }
