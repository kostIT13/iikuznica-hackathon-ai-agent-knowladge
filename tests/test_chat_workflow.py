from datetime import date
from unittest.mock import Mock

import pytest
from sqlalchemy import Connection

from ai_kuznica.access.sessions import Profile
from ai_kuznica.agent.workflow import ChatWorkflow, WorkflowInput
from ai_kuznica.documents.registry import DocumentRegistry
from ai_kuznica.retrieval.service import DocumentSearch, SearchResult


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
