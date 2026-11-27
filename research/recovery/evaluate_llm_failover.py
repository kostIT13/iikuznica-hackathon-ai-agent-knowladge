"""Offline simulation of the OpenAI-compatible LLM failover policy."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import httpx

from ai_kuznica.agent.generation.answer import AnswerDraft
from ai_kuznica.agent.generation.grounding import claim_is_grounded
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.providers.llm.client import open_llm_client
from ai_kuznica.providers.llm.contracts import LlmError
from ai_kuznica.providers.llm.settings import LlmSettings

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "research/recovery/runs/llm-failover-simulation-20261128.json"
QUOTE = "В организации действует единый порядок согласования документов."


def main() -> int:
    results = {
        "primary_success": run_case("success", None, ["primary"], True),
        "fallback_on_503": run_case("http_503", "success", ["primary", "fallback"], True),
        "fallback_on_429": run_case("http_429", "success", ["primary", "fallback"], True),
        "fallback_on_timeout": run_case("timeout", "success", ["primary", "fallback"], True),
        "fallback_on_connect_error": run_case("unavailable", "success", ["primary", "fallback"], True),
        "no_fallback_on_400": run_case("http_400", "success", ["primary"], False),
        "no_fallback_on_invalid_schema": run_case("invalid_schema", "success", ["primary"], False),
        "both_failed": run_case("http_503", "http_503", ["primary", "fallback"], False),
    }
    passed = all(result["passed"] for result in results.values())
    report = {
        "run_date": datetime.now(UTC).date().isoformat(),
        "run_date_local": datetime.now().astimezone().date().isoformat(),
        "operation": "synthetic-llm-failover-simulation",
        "result": "passed" if passed else "failed",
        "network_requests_sent": False,
        "real_credentials_used": False,
        "cases": results,
        "limitations": [
            "In-process httpx MockTransport simulation only; no provider API was called.",
            "The acceptance fixture evals/demo/acceptance.json is absent, so retrieval and answer quality were not benchmarked.",
        ],
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": report["result"], "cases": len(results), "report": str(REPORT.relative_to(ROOT))}, indent=2))
    return 0 if passed else 1


def run_case(primary: str, fallback: str | None, expected_calls: list[str], expect_answer: bool) -> dict[str, object]:
    citation = Citation(
        chunk_id=UUID("d6bfdf65-8e51-5f68-9f4c-9d80f8e79f6c"),
        document_id="synthetic-policy", document_title="Synthetic policy",
        document_number="S-1", version_id="synthetic-policy-v1",
        effective_from=date(2026, 1, 1), effective_to=None,
        section="1.1", page=1, excerpt=QUOTE,
    )
    calls: list[str] = []
    auth_checks: list[bool] = []
    behavior = {"primary": primary, "fallback": fallback}

    async def handler(request: httpx.Request) -> httpx.Response:
        endpoint = "primary" if request.url.host == "primary.synthetic" else "fallback"
        body = json.loads(request.content)
        calls.append(endpoint)
        expected_model = f"{endpoint}-model"
        expected_auth = f"Bearer {endpoint}-test-key"
        auth_ok = request.headers.get("authorization") == expected_auth and body.get("model") == expected_model
        auth_checks.append(auth_ok)
        mode = behavior[endpoint]
        if mode == "timeout":
            raise httpx.ReadTimeout("synthetic", request=request)
        if mode == "unavailable":
            raise httpx.ConnectError("synthetic", request=request)
        if mode.startswith("http_"):
            return httpx.Response(int(mode.split("_")[1]), request=request)
        output = {"claims": [{"unexpected": "field"}]} if mode == "invalid_schema" else {"claims": [{"text": QUOTE, "quote": QUOTE, "source_ids": ["S1"]}]}
        response_content = json.dumps(output, ensure_ascii=False)
        return httpx.Response(200, json={"model": expected_model, "choices": [{"message": {"content": response_content}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}, request=request, extensions={"auth_ok": auth_ok})

    values = {
        "LLM_BASE_URL": "https://primary.synthetic/v1", "LLM_MODEL": "primary-model", "LLM_API_KEY": "primary-test-key",
        "LLM_TIMEOUT_SECONDS": "1", "LLM_CLAIM_REVIEW_ENABLED": "false", "LANGFUSE_TRACING_ENABLED": "false",
    }
    if fallback is not None:
        values.update({"LLM_FALLBACK_BASE_URL": "https://fallback.synthetic/v1", "LLM_FALLBACK_MODEL": "fallback-model", "LLM_FALLBACK_API_KEY": "fallback-test-key"})
    with patch.dict(os.environ, values, clear=False):
        if fallback is None:
            for key in ("LLM_FALLBACK_BASE_URL", "LLM_FALLBACK_MODEL", "LLM_FALLBACK_API_KEY"):
                os.environ.pop(key, None)
        settings = LlmSettings.from_env()
        transport = httpx.MockTransport(handler)

        async def call():
            async with open_llm_client(settings, transport) as client:
                return await client.complete(instructions="synthetic", user_input="synthetic", output_type=AnswerDraft)

        try:
            completion = asyncio.run(call())
            answer = completion.output
            answer_ok = len(answer.claims) == 1 and claim_is_grounded(answer.claims[0].text, answer.claims[0].quote, answer.claims[0].source_ids, {"S1": citation})
            error = None
        except LlmError as exc:
            answer_ok, error = False, exc.kind
    success = calls == expected_calls and answer_ok is expect_answer and all(auth_checks)
    return {"passed": success, "primary_behavior": primary, "fallback_behavior": fallback, "calls": calls, "grounded_structured_answer": answer_ok, "error_kind": error, "auth_and_model_valid": all(auth_checks)}


if __name__ == "__main__":
    raise SystemExit(main())
