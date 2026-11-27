"""Local MCP interoperability and profile ACL smoke against the synthetic demo stack."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values
from fastmcp import Client
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
API_URL = os.getenv("MCP_SMOKE_API_URL", "http://127.0.0.1:8000")
MCP_URL = f"{API_URL}/mcp"
REPORT = ROOT / "research/mcp/runs/mcp-smoke-20261128.json"
AS_OF = "2026-11-15"


def main() -> int:
    codes = dotenv_values(ROOT / ".env")
    employee_code = codes.get("DEMO_EMPLOYEE_CODE")
    specialist_code = codes.get("DEMO_SPECIALIST_CODE")
    if not employee_code or not specialist_code:
        raise SystemExit("Both demo codes must be configured in the local .env.")

    api_database_url = os.getenv("MCP_SMOKE_DATABASE_URL")
    if not api_database_url:
        raise SystemExit("MCP_SMOKE_DATABASE_URL must be provided for the expiry case.")
    report = asyncio.run(_evaluate(employee_code, specialist_code, api_database_url))
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    summary = {
        "result": report["result"],
        "checks": len(report["checks"]),
        "passed": sum(check["passed"] for check in report["checks"].values()),
        "failed_checks": [
            name for name, check in report["checks"].items() if not check["passed"]
        ],
        "report": str(REPORT.relative_to(ROOT)),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if report["result"] == "passed" else 1


async def _evaluate(
    employee_code: str, specialist_code: str, database_url: str
) -> dict[str, Any]:
    checks: dict[str, dict[str, Any]] = {}
    tokens: dict[str, str] = {}
    expired_hash: str | None = None
    response_details: dict[str, Any] = {}
    try:
        async with httpx.AsyncClient(base_url=API_URL, timeout=10) as api:
            ready = await api.get("/health/ready")
            ready.raise_for_status()
            response_details["ready"] = ready.json().get("status") == "ready"

            employee = await _create_session(api, employee_code)
            specialist = await _create_session(api, specialist_code)
            tokens["employee"] = employee["access_token"]
            tokens["specialist"] = specialist["access_token"]
            checks["demo_bearer_sessions"] = _check(
                employee["profile"] == "employee"
                and specialist["profile"] == "specialist"
                and employee["expires_in"] == 28800
                and specialist["expires_in"] == 28800
            )

            no_auth_rejected = await _discovery_rejected(None)
            invalid_auth_rejected = await _discovery_rejected("x" * 43)
            checks["missing_and_invalid_bearer_rejected"] = _check(
                no_auth_rejected and invalid_auth_rejected
            )

            async with Client(MCP_URL, auth=tokens["employee"]) as employee_client:
                tools = await employee_client.list_tools()
                tool_names = {tool.name for tool in tools}
                expected = {
                    "search_documents",
                    "get_active_edition",
                    "get_citation",
                    "find_signatory",
                }
                injected_context_hidden = all(
                    "ctx" not in (tool.input_schema.get("properties") or {})
                    for tool in tools
                    if tool.name in expected
                )
                checks["tool_discovery_and_schemas"] = _check(
                    tool_names == expected and injected_context_hidden,
                    discovered_tool_count=len(tool_names),
                    context_parameter_hidden=injected_context_hidden,
                )

                employee_search = _data(
                    await employee_client.call_tool(
                        "search_documents",
                        {"query": "Р-18", "as_of": AS_OF, "limit": 5},
                    )
                )
                employee_citations = employee_search.get("citations", [])
                checks["employee_search_visible_document"] = _check(
                    employee_search.get("mode") in {"exact", "hybrid"}
                    and isinstance(employee_citations, list)
                )

                hidden_edition = _data(
                    await employee_client.call_tool(
                        "get_active_edition",
                        {"document_id": "agency-exception", "as_of": AS_OF},
                    )
                )
                checks["employee_hidden_edition"] = _check(
                    hidden_edition.get("status") == "not_found"
                    and not hidden_edition.get("editions")
                )

            async with Client(MCP_URL, auth=tokens["specialist"]) as specialist_client:
                specialist_search = _data(
                    await specialist_client.call_tool(
                        "search_documents",
                        {"query": "Р-18", "as_of": AS_OF, "limit": 5},
                    )
                )
                checks["specialist_search_visible_document"] = _check(
                    specialist_search.get("mode") in {"exact", "hybrid"}
                    and isinstance(specialist_search.get("citations"), list)
                )

                visible_edition = _data(
                    await specialist_client.call_tool(
                        "get_active_edition",
                        {"document_id": "agency-exception", "as_of": AS_OF},
                    )
                )
                editions = visible_edition.get("editions", [])
                preview_ids = [item.get("preview_chunk_id") for item in editions]
                preview_ids = [item for item in preview_ids if item]
                checks["specialist_hidden_edition_visible"] = _check(
                    visible_edition.get("status") == "found" and bool(preview_ids)
                )

                citation_id = (
                    preview_ids[0]
                    if preview_ids
                    else "00000000-0000-0000-0000-000000000000"
                )
                specialist_citation = _data(
                    await specialist_client.call_tool(
                        "get_citation", {"chunk_id": citation_id}
                    )
                )
                checks["specialist_can_fetch_citation"] = _check(
                    specialist_citation.get("status") == "found"
                    and isinstance(specialist_citation.get("citation"), dict)
                )

                signatory = _data(
                    await specialist_client.call_tool(
                        "find_signatory",
                        {
                            "contract_type": "agency",
                            "legal_entity": "ООО «Альфа»",
                            "amount": "5000000",
                            "as_of": AS_OF,
                        },
                    )
                )
                checks["signatory_tool_executes"] = _check(
                    signatory.get("status")
                    in {
                        "answered",
                        "insufficient_evidence",
                        "needs_clarification",
                        "conflicting_sources",
                    }
                )

            async with Client(MCP_URL, auth=tokens["employee"]) as employee_client:
                hidden_citation = _data(
                    await employee_client.call_tool(
                        "get_citation", {"chunk_id": citation_id}
                    )
                )
                checks["employee_cannot_fetch_specialist_citation"] = _check(
                    hidden_citation.get("status") == "not_found"
                )

            expired = await _create_session(api, specialist_code)
            tokens["expired"] = expired["access_token"]
            expired_hash = hashlib.sha256(expired["access_token"].encode()).hexdigest()
            _expire_session(database_url, expired_hash)
            checks["expired_bearer_rejected"] = _check(
                await _discovery_rejected(tokens["expired"])
            )

            revoked = await _create_session(api, employee_code)
            tokens["revoked"] = revoked["access_token"]
            logout = await api.post(
                "/api/v1/demo/logout",
                headers={"Authorization": f"Bearer {tokens['revoked']}"},
            )
            checks["session_revoked"] = _check(logout.status_code == 204)
            checks["revoked_bearer_rejected"] = _check(
                await _discovery_rejected(tokens["revoked"])
            )

    except Exception as exc:
        checks.setdefault(
            "unexpected_error", _check(False, error_type=type(exc).__name__)
        )
    finally:
        await _cleanup_sessions(tokens, expired_hash)

    passed = (
        all(check["passed"] for check in checks.values())
        and response_details.get("ready") is True
    )
    return {
        "run_date_utc": datetime.now(UTC).date().isoformat(),
        "run_date_local": "2026-11-28",
        "operation": "mcp-synthetic-client-acl-smoke",
        "result": "passed" if passed else "failed",
        "network_scope": "local API, PostgreSQL and synthetic demo fixtures only",
        "real_credentials_used": False,
        "document_text_or_tokens_recorded": False,
        "api_ready": response_details.get("ready", False),
        "checks": checks,
        "limitations": [
            "Hybrid embeddings may be disabled in this local Compose profile; search was checked for authorized response shape and exact/hybrid mode.",
            "The full web UI and an external hosted MCP client were not exercised.",
        ],
    }


async def _create_session(api: httpx.AsyncClient, code: str) -> dict[str, Any]:
    response = await api.post("/api/v1/demo/mcp-session", json={"code": code})
    response.raise_for_status()
    return response.json()


async def _discovery_rejected(token: str | None) -> bool:
    try:
        async with Client(MCP_URL, auth=token) as client:
            await client.list_tools()
    except Exception:
        return True
    return False


def _expire_session(database_url: str, token_hash: str) -> None:
    url = make_url(database_url)
    if url.host == "postgres":
        url = url.set(host="127.0.0.1")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            result = connection.execute(
                text(
                    "UPDATE demo_sessions SET expires_at = now() - interval '1 minute' "
                    "WHERE token_hash = :token_hash"
                ),
                {"token_hash": token_hash},
            )
            if result.rowcount != 1:
                raise RuntimeError("Could not expire the synthetic test session.")
    finally:
        engine.dispose()


async def _cleanup_sessions(tokens: dict[str, str], expired_hash: str | None) -> None:
    async with httpx.AsyncClient(base_url=API_URL, timeout=5) as api:
        for name, token in tokens.items():
            if name == "expired":
                continue
            try:
                await api.post(
                    "/api/v1/demo/logout",
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError:
                pass
    if expired_hash:
        url_value = os.getenv("MCP_SMOKE_DATABASE_URL")
        if url_value:
            url = make_url(url_value)
            if url.host == "postgres":
                url = url.set(host="127.0.0.1")
            engine = create_engine(url)
            try:
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "DELETE FROM demo_sessions WHERE token_hash = :token_hash"
                        ),
                        {"token_hash": expired_hash},
                    )
            finally:
                engine.dispose()


def _data(result: Any) -> dict[str, Any]:
    value = result.structured_content or result.data
    return value if isinstance(value, dict) else {}


def _check(passed: bool, **details: Any) -> dict[str, Any]:
    return {"passed": passed, **details}


if __name__ == "__main__":
    raise SystemExit(main())
