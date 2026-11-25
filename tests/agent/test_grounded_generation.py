import json
from datetime import date
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.agent.generation.answer import AnswerGenerator, GeneratedAnswer
from ai_kuznica.agent.graph.state import WorkflowInput
from ai_kuznica.agent.graph.workflow import ChatWorkflow
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.providers.llm import LlmSettings
from ai_kuznica.retrieval.application.results import SearchResult
from ai_kuznica.retrieval.application.search import DocumentSearch

DAY = date(2026, 11, 15)


def citation() -> Citation:
    return Citation(
        uuid4(),
        "rule",
        "Регламент Р-18",
        "Р-18",
        "v1",
        DAY,
        None,
        "2.3",
        None,
        "За проверку отвечает юрист.",
    )


@pytest.mark.parametrize(
    ("response_status", "source_ids", "expected"),
    [
        (200, ["S1"], True),
        (200, ["unknown"], False),
        (200, [], False),
        (429, [], False),
    ],
)
def test_generator_validates_citations_and_falls_back(
    response_status, source_ids, expected
) -> None:
    source = citation()

    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["max_completion_tokens"] == 900
        context = json.loads(payload["messages"][1]["content"])
        assert context["evidence"] == [
            {"id": "S1", "title": source.document_title, "text": source.excerpt}
        ]
        return httpx.Response(
            response_status,
            json={
                "model": "test",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {
                                    "claims": [
                                        {
                                            "text": "За этап отвечает юрист.",
                                            "quote": "За проверку отвечает юрист.",
                                            "source_ids": source_ids,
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
        LlmSettings(httpx.URL("https://example.test/v1"), "test", "test-key"),
        transport=httpx.MockTransport(respond),
    )
    answer = generator.generate("Кто отвечает за проверку?", DAY, (source,))
    if expected:
        assert answer == GeneratedAnswer("За этап отвечает юрист.", (source.chunk_id,))
    else:
        assert answer is None


@pytest.mark.parametrize(
    ("claim_text", "quote", "expected"),
    [
        ("Срок составляет 10 дней.", "Срок составляет 10 дней.", True),
        ("Срок составляет 20 дней.", "Срок составляет 10 дней.", False),
        ("Срок составляет 10 дней.", "Ответственный назначается приказом.", False),
        ("Ответственный — юрист.", "За проверку отвечает юрист.", True),
    ],
)
def test_generator_requires_grounded_quote_and_numbers(
    claim_text: str, quote: str, expected: bool
) -> None:
    source = Citation(
        uuid4(),
        "rule",
        "Регламент Р-18",
        "Р-18",
        "v1",
        DAY,
        None,
        "2.3",
        None,
        "Срок составляет 10 дней. За проверку отвечает юрист.",
    )

    def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "test",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {
                                    "claims": [
                                        {
                                            "text": claim_text,
                                            "quote": quote,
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
        LlmSettings(httpx.URL("https://example.test/v1"), "test", "test-key"),
        transport=httpx.MockTransport(respond),
    )
    answer = generator.generate("Каков срок?", DAY, (source,))
    assert (answer is not None) is expected


@pytest.mark.parametrize("revoked", [True, False])
def test_graph_rechecks_every_source_after_generation(revoked: bool) -> None:
    primary, secondary = citation(), citation()
    both = {source.chunk_id: source for source in (primary, secondary)}
    registry = Mock(spec=DocumentRegistry)
    registry.get_citations.side_effect = [
        both,
        {primary.chunk_id: primary} if revoked else both,
    ]
    search = Mock(spec=DocumentSearch)
    search.search.return_value = SearchResult("exact", [primary, secondary])
    generator = Mock(spec=AnswerGenerator)
    generator.generate.return_value = GeneratedAnswer(
        "За этап отвечает юрист.", (primary.chunk_id,)
    )
    result, stages = ChatWorkflow(registry, search, generator).run(
        WorkflowInput("Кто отвечает за этап проверки?", DAY, None, None),
        Mock(spec=Connection),
        Profile.EMPLOYEE,
    )
    assert stages == ("routing", "retrieving", "generating")
    assert result.citations == (primary,)
    if revoked:
        assert result.status == "search_only" and result.summary is None
    else:
        assert result.status == "answered"
        assert result.generation_source_ids == (primary.chunk_id, secondary.chunk_id)
