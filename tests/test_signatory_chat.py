import asyncio
import json
import os
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, delete, select

from ai_kuznica.access.adapters.postgres.schema import sessions
from ai_kuznica.agent.generation.answer import AnswerGenerator
from ai_kuznica.agent.graph.workflow import ChatWorkflow
from ai_kuznica.agent.persistence.schema import failures, runs
from ai_kuznica.agent.routing.signatory_input import (
    amount_from_question,
    question_entity,
)
from ai_kuznica.bootstrap import create_app
from ai_kuznica.config import Settings
from ai_kuznica.documents.adapters.postgres.publication import publish_documents
from ai_kuznica.documents.adapters.postgres.schema import (
    document_acl,
    document_versions,
    documents,
)
from ai_kuznica.ingestion.manifest.prepare import prepare_manifest
from ai_kuznica.processes.adapters.postgres.publication import publish_processes
from ai_kuznica.processes.adapters.postgres.schema import processes, signatory_rules
from ai_kuznica.providers.llm import LlmSettings
from ai_kuznica.retrieval.domain.models import EmbeddingUnavailable

DEMO = Path("fixtures/demo")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("на 4 999 999,99 ₽", Decimal("4999999.99")),
        ("на 5 млн рублей", Decimal("5000000.00")),
        ("на 5 000 000 ₽", Decimal("5000000.00")),
        ("на -5 000 000 ₽", None),
        ("на 5 00 000 ₽", None),
        ("на 5 ₽ либо 10 ₽", None),
    ],
)
def test_canonical_amount(text, expected) -> None:
    assert amount_from_question(text) == expected


def test_normalizes_documented_quote_styles() -> None:
    assert (
        question_entity("Кто подписывает агентский договор для ООО „Альфа“?")
        == "ООО «Альфа»"
    )
    assert (
        question_entity("Чья подпись нужна для агентского договора ООО «Альфа»?")
        == "ООО «Альфа»"
    )


def test_signing_rules_in_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is needed for the PostgreSQL integration test")

    prefix = f"t-{uuid4().hex[:8]}-"
    entity = f"ООО «Альфа {prefix.rstrip('-')}»"
    bundle, process_bundle = prepare_manifest(DEMO / "manifest.yaml", DEMO)
    prepared = [
        replace(
            document,
            id=prefix + document.id,
            versions=tuple(
                replace(
                    version,
                    id=prefix + version.id,
                    replaces=prefix + version.replaces if version.replaces else None,
                )
                for version in document.versions
            ),
        )
        for document in bundle
    ]
    process = process_bundle[0]
    prepared_process = replace(
        process,
        id=prefix + process.id,
        legal_entity=entity,
        rules=tuple(
            replace(
                rule,
                id=prefix + rule.id,
                version_id=prefix + rule.version_id,
                overrides=prefix + rule.overrides if rule.overrides else None,
            )
            for rule in process.rules
        ),
    )
    engine = create_engine(database_url)
    with engine.begin() as connection:
        citations = publish_documents(connection, prepared)
        publish_processes(connection, [prepared_process], citations)

    tokens: list[str] = []
    question = f"Кто подписывает агентский договор для {entity}?"
    settings = Settings(
        database_url=database_url,
        demo_employee_code="employee-test",
        demo_specialist_code="specialist-test",
    )

    def body(text: str, as_of: str = "2026-11-15") -> dict:
        return {"client_message_id": str(uuid4()), "text": text, "as_of": as_of}

    async def submit(client: httpx.AsyncClient, message: dict) -> dict:
        response = await client.post("/api/v1/chat/stream", json=message)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        frames = []
        for raw in response.text.strip().split("\n\n"):
            event, data = raw.split("\n")
            frame = json.loads(data.removeprefix("data: "))
            assert event == f"event: {frame['type']}"
            assert frame["sequence"] == len(frames) + 1
            frames.append(frame)
        assert frames[0]["type"] == "run_started"
        assert frames[-1]["type"] == "result"
        result = frames[-1]["result"]
        assert all(frame["run_id"] == result["run_id"] for frame in frames)
        return result

    async def verify() -> None:
        provider_calls = []

        def respond(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            context = json.loads(payload["messages"][1]["content"])
            provider_calls.append(context["question"])
            assert all("П-07" not in item["title"] for item in context["evidence"])
            if "Р-18" not in context["question"]:
                return httpx.Response(429)
            assert [item["id"] for item in context["evidence"]] == ["S1"]
            assert "юрист договорного отдела" in context["evidence"][0]["text"]
            return httpx.Response(
                200,
                json={
                    "model": "test-model",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "content": json.dumps(
                                    {
                                        "claims": [
                                            {
                                                "text": "За проверку отвечает юрист договорного отдела.",
                                                "quote": "За проверку отвечает юрист договорного отдела.",
                                                "source_ids": ["S1"],
                                            }
                                        ]
                                    }
                                )
                            },
                        }
                    ],
                },
            )

        generator = AnswerGenerator(
            LlmSettings(httpx.URL("https://example.test/v1"), "test-model", "test-key"),
            transport=httpx.MockTransport(respond),
        )
        app = create_app(settings, answer_generator=generator)
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(
                    transport=transport, base_url="http://test"
                ) as specialist,
                httpx.AsyncClient(
                    transport=transport, base_url="http://test"
                ) as employee,
            ):
                for client, profile in (
                    (specialist, "specialist"),
                    (employee, "employee"),
                ):
                    login = await client.post(
                        "/api/v1/demo/session", json={"code": f"{profile}-test"}
                    )
                    assert login.status_code == 200
                    tokens.append(client.cookies["kuznica_session"])

                below_request = body(question + " На сумму 4 999 999,99 ₽.")
                below = await submit(specialist, below_request)
                assert below["answer"]["role"] == "директор подразделения"
                assert [item["locator"]["section"] for item in below["citations"]] == [
                    "4.2"
                ]
                base_rule, exception_rule = below["answer"]["decision_trace"]
                assert base_rule["outcome"] == "applied"
                assert base_rule["chunk_id"] == below["citations"][0]["chunk_id"]
                assert (
                    exception_rule["outcome"],
                    exception_rule["min_amount_inclusive"],
                ) == ("below_threshold", "5000000.00")
                assert exception_rule["chunk_id"] != base_rule["chunk_id"]
                below_path = "/api/v1/runs/" + below["run_id"]
                assert (await specialist.get(below_path)).json()["result"] == below
                trace_source = "/api/v1/citations/" + exception_rule["chunk_id"]
                assert (await specialist.get(trace_source)).status_code == 200
                assert (await employee.get(trace_source)).status_code == 404

                archive = await submit(
                    specialist, body(question + " Сумма 5 млн ₽.", "2026-09-30")
                )
                assert archive["answer"]["role"] == "операционный директор"
                assert archive["citations"][0]["version_status"] == "archived"
                assert archive["answer"]["decision_trace"] == [
                    {
                        "outcome": "applied",
                        "role": "операционный директор",
                        "chunk_id": archive["citations"][0]["chunk_id"],
                        "effective_from": "2026-07-01",
                        "effective_to": "2026-10-01",
                        "min_amount_inclusive": None,
                        "overrides_role": None,
                    }
                ]
                with engine.begin() as connection:
                    row = runs.c.id == archive["run_id"]
                    legacy_result = connection.scalar(select(runs.c.result).where(row))
                    del legacy_result["decision_trace"]
                    connection.execute(
                        runs.update().where(row).values(result=legacy_result)
                    )
                legacy = await specialist.get("/api/v1/runs/" + archive["run_id"])
                assert legacy.status_code == 200
                assert "decision_trace" not in legacy.json()["result"]["answer"]

                edition = await submit(
                    specialist, body("Какая редакция Р-12 действует?", "2026-09-30")
                )
                assert edition["status"] == "search_only"
                assert [item["version_id"] for item in edition["citations"]] == [
                    prefix + "agency-policy-2026-01"
                ]

                stage = await submit(
                    employee, body("Кто ответственный за этап проверки по Р-18?")
                )
                assert (
                    stage["status"] == "answered" and stage["generation_mode"] == "api"
                )
                assert stage["answer"] == {
                    "summary": "За проверку отвечает юрист договорного отдела."
                }
                assert "юрист договорного отдела" in stage["citations"][0]["excerpt"]
                saved_stage = await employee.get("/api/v1/runs/" + stage["run_id"])
                assert saved_stage.json()["result"] == stage
                with engine.begin() as connection:
                    connection.execute(
                        delete(document_acl).where(
                            document_acl.c.document_id == prefix + "agency-review",
                            document_acl.c.profile == "employee",
                        )
                    )
                assert (
                    await employee.get("/api/v1/runs/" + stage["run_id"])
                ).status_code == 404

                fallback = await submit(
                    employee, body("Что написано в пункте 4.2 Р-12?")
                )
                assert (
                    fallback["status"] == "search_only"
                    and fallback["generation_mode"] == "none"
                )
                assert fallback["citations"][0]["locator"]["section"] == "4.2"

                missing = await submit(employee, body("Что сказано в П-07?"))
                assert (
                    missing["status"] == "insufficient_evidence"
                    and not missing["citations"]
                )

                clarify = await submit(specialist, body(question))
                assert clarify["status"] == "needs_clarification"
                followup = {
                    "client_message_id": str(uuid4()),
                    "conversation_id": clarify["conversation_id"],
                    "clarification_id": clarify["clarification"]["id"],
                    "value": "5 млн",
                }
                result = await submit(specialist, followup)
                assert result["answer"]["role"] == "финансовый директор"
                assert result["applied_conditions"]["amount"] == "5000000.00"
                assert {item["locator"]["section"] for item in result["citations"]} == {
                    "4.2",
                    "2.1",
                }
                base_rule, exception_rule = result["answer"]["decision_trace"]
                assert (base_rule["outcome"], exception_rule["outcome"]) == (
                    "overridden",
                    "applied",
                )
                assert exception_rule["overrides_role"] == "директор подразделения"
                assert exception_rule["effective_from"] == "2026-11-01"
                assert exception_rule["min_amount_inclusive"] == "5000000.00"
                assert await submit(specialist, followup) == result
                changed = await specialist.post(
                    "/api/v1/chat/stream", json={**followup, "value": "6 млн"}
                )
                assert changed.status_code == 409
                assert changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
                path = "/api/v1/runs/" + result["run_id"]
                assert (await specialist.get(path)).json()["result"] == result
                assert (await employee.get(path)).status_code == 404
                assert (
                    await employee.put(path + "/feedback", json={"vote": "up"})
                ).status_code == 404
                for vote in ("up", "up", "down"):
                    rated = await specialist.put(
                        path + "/feedback", json={"vote": vote}
                    )
                    assert rated.status_code == 200 and rated.json() == {"vote": vote}
                report_path = "/api/v1/feedback/report"
                assert (await specialist.get(report_path)).json()["votes"] == {
                    "up": 0,
                    "down": 1,
                }
                assert (await employee.get(report_path)).json()["votes"] == {
                    "up": 0,
                    "down": 0,
                }

                hidden = await submit(
                    employee, body(question + " На сумму 5 000 000 ₽.")
                )
                assert hidden["status"] == "insufficient_evidence"
                assert not hidden["citations"] and "answer" not in hidden

                failed_request = body("Что известно о тестовом пункте Р-999999?")
                workflow_run = ChatWorkflow.run
                offline = True

                def sometimes_offline(self, request, connection, profile):
                    if offline and request.text == failed_request["text"]:
                        raise EmbeddingUnavailable("Test dependency outage")
                    return workflow_run(self, request, connection, profile)

                monkeypatch.setattr(ChatWorkflow, "run", sometimes_offline)
                for _ in range(2):
                    outage = await employee.post(
                        "/api/v1/chat/stream", json=failed_request
                    )
                    assert outage.status_code == 503
                employee_report = (
                    await employee.get(report_path, params={"limit": 1})
                ).json()
                assert employee_report["has_more"]
                assert employee_report["status_counts"]["technical_error"] == 1
                assert (
                    employee_report["entries"][0]["question"] == failed_request["text"]
                )
                assert employee_report["entries"][0]["status"] == "technical_error"
                assert (
                    "technical_error"
                    not in (await specialist.get(report_path)).json()["status_counts"]
                )
                offline = False
                assert (await submit(employee, failed_request))[
                    "status"
                ] == "insufficient_evidence"
                after_retry = (await employee.get(report_path)).json()
                assert "technical_error" not in after_retry["status_counts"]
                assert after_retry["entries"][0]["question"] == failed_request["text"]
                assert after_retry["entries"][0]["status"] == "insufficient_evidence"

                with engine.begin() as connection:
                    connection.execute(
                        signatory_rules.update()
                        .where(
                            signatory_rules.c.id
                            == prefix + "agency-signatory-exception"
                        )
                        .values(overrides_id=None)
                    )
                conflict = await submit(
                    specialist, body(question + " На сумму 5 000 000 ₽.")
                )
                assert conflict["status"] == "conflicting_sources"
                assert len(conflict["citations"]) == 2 and "answer" not in conflict
                specialist_report = (await specialist.get(report_path)).json()
                assert specialist_report["status_counts"]["conflicting_sources"] == 1
                assert (
                    specialist_report["entries"][0]["status"] == "conflicting_sources"
                )

                with engine.begin() as connection:
                    connection.execute(
                        delete(document_acl).where(
                            document_acl.c.document_id == prefix + "agency-exception"
                        )
                    )
                assert (await specialist.get(path)).status_code == 404
                assert (
                    await specialist.put(path + "/feedback", json={"vote": "up"})
                ).status_code == 404
                assert (await specialist.get(below_path)).status_code == 404
                assert (
                    await specialist.post("/api/v1/chat/stream", json=below_request)
                ).status_code == 404
                revoked = await submit(specialist, body(question + " Сумма 5 млн ₽."))
                assert (
                    revoked["status"] == "insufficient_evidence"
                    and not revoked["citations"]
                )

                with engine.begin() as connection:
                    connection.execute(
                        document_versions.update()
                        .where(
                            document_versions.c.id == prefix + "agency-policy-2026-01"
                        )
                        .values(effective_to=None)
                    )
                overlap = await submit(
                    specialist, body("Какая редакция Р-12 действует?")
                )
                assert overlap["status"] == "conflicting_sources"
                assert len({item["version_id"] for item in overlap["citations"]}) == 2
                assert len(provider_calls) == 2

    try:
        asyncio.run(verify())
    finally:
        owner_ids = [sha256(token.encode()).hexdigest() for token in tokens]
        with engine.begin() as connection:
            connection.execute(delete(runs).where(runs.c.owner.in_(owner_ids)))
            connection.execute(delete(failures).where(failures.c.owner.in_(owner_ids)))
            connection.execute(
                delete(sessions).where(sessions.c.token_hash.in_(owner_ids))
            )
            connection.execute(
                delete(processes).where(processes.c.id == prepared_process.id)
            )
            connection.execute(
                delete(documents).where(
                    documents.c.id.in_([item.id for item in prepared])
                )
            )
        engine.dispose()
