from datetime import date
from unittest.mock import Mock

import pytest
from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.agent.graph.state import WorkflowInput
from ai_kuznica.agent.graph.workflow import ChatWorkflow
from ai_kuznica.agent.routing.intent import IntentDecision
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.retrieval.application.results import SearchResult
from ai_kuznica.retrieval.application.search import DocumentSearch


class FixedIntentRouter:
    def __init__(self, intent: str, confidence: float) -> None:
        self.decision = IntentDecision(intent=intent, confidence=confidence)
        self.calls = 0

    def route(self, text: str, cancellation_token=None) -> IntentDecision:
        self.calls += 1
        return self.decision


@pytest.mark.parametrize(
    ("question", "queries", "stages", "exact_only", "prefer_exact"),
    [
        (
            "Что сказано в пункте 4.2 Р-12?",
            ["Что сказано в пункте 4.2 Р-12?", "пункте 4.2 Р-12"],
            ("routing", "retrieving", "retrieving"),
            False,
            False,
        ),
        (
            "Какая редакция Р-12 действует?",
            ["Какая редакция Р-12 действует?"],
            ("routing", "checking_versions"),
            True,
            False,
        ),
        (
            "Кто ответственный за этап проверки по Р-18?",
            [
                "Кто ответственный за этап проверки по Р-18?",
                "Кто ответственный за этап проверки по Р-18",
            ],
            ("routing", "retrieving", "retrieving"),
            False,
            True,
        ),
        ("Кто подписывает агентский договор?", [], ("routing",), False, False),
    ],
)
def test_graph_routes_and_bounds_retry(
    question, queries, stages, exact_only, prefer_exact
) -> None:
    connection = Mock(spec=Connection)
    registry = Mock(spec=DocumentRegistry)
    search = Mock(spec=DocumentSearch)
    search.search.return_value = SearchResult("exact", [])
    day = date(2026, 11, 15)

    result, actual_stages = ChatWorkflow(registry, search).run(
        WorkflowInput(question, day, None, None), connection, Profile.EMPLOYEE
    )

    assert result.status == "insufficient_evidence"
    assert actual_stages == stages
    assert [call.args[0] for call in search.search.call_args_list] == queries
    for call in search.search.call_args_list:
        assert call.args[1:3] == (Profile.EMPLOYEE, day)
        assert call.kwargs["connection"] is connection
        assert call.kwargs.get("exact_only", False) is exact_only
        assert call.kwargs.get("prefer_exact", False) is prefer_exact


def test_llm_router_classifies_high_confidence_version_paraphrase() -> None:
    router = FixedIntentRouter("edition", 0.91)
    search = Mock(spec=DocumentSearch)
    search.search.return_value = SearchResult("exact", [])

    result, stages = ChatWorkflow(
        Mock(spec=DocumentRegistry), search, intent_router=router
    ).run(
        WorkflowInput(
            "Какая версия Р-12 была актуальна?", date(2026, 11, 15), None, None
        ),
        Mock(spec=Connection),
        Profile.EMPLOYEE,
    )

    assert result.status == "insufficient_evidence"
    assert stages == ("routing", "checking_versions")
    assert search.search.call_args.kwargs["exact_only"] is True
    assert router.calls == 1


def test_deterministic_route_skips_llm_router() -> None:
    router = FixedIntentRouter("passages", 0.99)
    search = Mock(spec=DocumentSearch)
    search.search.return_value = SearchResult("exact", [])

    _, stages = ChatWorkflow(
        Mock(spec=DocumentRegistry), search, intent_router=router
    ).run(
        WorkflowInput("Какая редакция Р-12 действует?", date(2026, 11, 15), None, None),
        Mock(spec=Connection),
        Profile.EMPLOYEE,
    )

    assert stages == ("routing", "checking_versions")
    assert router.calls == 0


def test_llm_router_falls_back_on_low_confidence() -> None:
    router = FixedIntentRouter("edition", 0.55)
    search = Mock(spec=DocumentSearch)
    search.search.return_value = SearchResult("exact", [])

    _, stages = ChatWorkflow(
        Mock(spec=DocumentRegistry), search, intent_router=router
    ).run(
        WorkflowInput(
            "Какая версия Р-12 была актуальна?", date(2026, 11, 15), None, None
        ),
        Mock(spec=Connection),
        Profile.EMPLOYEE,
    )

    assert stages == ("routing", "retrieving", "retrieving")
    assert search.search.call_args.kwargs.get("exact_only", False) is False
    assert router.calls == 1


def test_llm_router_does_not_override_signatory_without_entity() -> None:
    router = FixedIntentRouter("signatory", 0.99)
    search = Mock(spec=DocumentSearch)
    search.search.return_value = SearchResult("exact", [])

    _, stages = ChatWorkflow(
        Mock(spec=DocumentRegistry), search, intent_router=router
    ).run(
        WorkflowInput("Кто должен подписать договор?", date(2026, 11, 15), None, None),
        Mock(spec=Connection),
        Profile.EMPLOYEE,
    )

    assert stages == ("routing", "retrieving", "retrieving")
    assert router.calls == 1
