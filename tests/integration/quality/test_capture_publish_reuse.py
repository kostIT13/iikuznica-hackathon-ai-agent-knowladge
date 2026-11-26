from datetime import date
from uuid import uuid4

import pytest

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.agent.application.chat import RunResult
from ai_kuznica.quality.adapters.postgres.issues import PostgresQualityIssueStore
from ai_kuznica.quality.application.capture import CaptureQualityIssue
from ai_kuznica.quality.domain.issues import VerifiedAnswerDraft


@pytest.mark.integration
def test_unanswered_run_enters_queue_and_published_answer_serves_exact_repeat(
    quality_harness,
) -> None:
    question = "Куда сотруднику обратиться с тестовым вопросом без основания?"
    run_id = uuid4()
    result = RunResult(
        run_id=run_id,
        conversation_id=uuid4(),
        as_of=date(2026, 2, 1),
        status="insufficient_evidence",
        citation_ids=[],
    )
    issue_store = PostgresQualityIssueStore(quality_harness.engine)
    capture = CaptureQualityIssue(issue_store)

    with quality_harness.engine.begin() as connection:
        assert capture.after_run(
            connection,
            owner="synthetic-employee",
            result=result,
            question=question,
        )

    queued = next(
        item for item in issue_store.list_open(0, 50) if item.run_id == run_id
    )
    expert_answer = "Синтетический ответ эксперта Q-TEST для проверки сценария."
    draft = VerifiedAnswerDraft(
        issue_id=queued.id,
        answer=expert_answer,
        citation_ids=(quality_harness.citation.chunk_id,),
        profiles=(Profile.EMPLOYEE,),
        reviewer_id="synthetic-specialist",
    )
    with quality_harness.engine.begin() as connection:
        quality_harness.store.publish(connection, draft, date(2026, 2, 1))
        repeated = quality_harness.store.find(
            connection, question, Profile.EMPLOYEE, date(2026, 2, 2)
        )

    assert repeated is not None
    assert repeated[0].answer == expert_answer
    assert repeated[0].citation_ids == (quality_harness.citation.chunk_id,)
    assert repeated[0].revision_number == 1
