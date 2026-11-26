from datetime import date, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.quality.adapters.postgres.schema import answers, issues
from ai_kuznica.quality.domain.issues import VerifiedAnswerDraft


@pytest.mark.integration
def test_publish_expires_on_review_date_and_revision_supersedes_previous(
    quality_harness,
) -> None:
    today = date(2026, 2, 1)
    draft = VerifiedAnswerDraft(
        issue_id=quality_harness.issue_id,
        answer="Согласование выполняет юридический отдел.",
        citation_ids=(quality_harness.citation.chunk_id,),
        profiles=(Profile.EMPLOYEE,),
        reviewer_id="synthetic-specialist",
    )

    with quality_harness.engine.begin() as connection:
        first = quality_harness.store.publish(connection, draft, today)
        before_review = quality_harness.store.find(
            connection, "Кто согласует тестовый документ?", Profile.EMPLOYEE,
            first.review_due - timedelta(days=1),
        )
        at_review_date = quality_harness.store.find(
            connection, "Кто согласует тестовый документ?", Profile.EMPLOYEE,
            first.review_due,
        )

    assert first.revision_number == 1
    assert before_review is not None
    assert before_review[0].answer == draft.answer
    assert at_review_date is None

    with quality_harness.engine.begin() as connection:
        second = quality_harness.store.revise(
            connection,
            first.id,
            "Согласование выполняет юридическая служба.",
            "synthetic-specialist",
            today + timedelta(days=1),
        )
        current = quality_harness.store.find(
            connection, "Кто согласует тестовый документ?", Profile.EMPLOYEE,
            today + timedelta(days=1),
        )
        history = connection.execute(
            select(answers.c.revision_number, answers.c.retired_at, answers.c.retirement_reason)
            .where(answers.c.issue_id == quality_harness.issue_id)
            .order_by(answers.c.revision_number)
        ).mappings().all()

    assert second.revision_number == 2
    assert current is not None and current[0].id == second.id
    assert len(history) == 2
    assert history[0]["retired_at"] is not None
    assert history[0]["retirement_reason"] == "Superseded by revision 2"
    assert history[1]["retired_at"] is None


@pytest.mark.integration
def test_review_requires_all_citations_to_remain_current_and_accessible(
    quality_harness,
) -> None:
    today = date(2026, 2, 1)
    draft = VerifiedAnswerDraft(
        issue_id=quality_harness.issue_id,
        answer="Согласование выполняет юридический отдел.",
        citation_ids=(quality_harness.citation.chunk_id,),
        profiles=(Profile.EMPLOYEE,),
        reviewer_id="synthetic-specialist",
    )
    with quality_harness.engine.begin() as connection:
        published = quality_harness.store.publish(connection, draft, today)
        renewed = quality_harness.store.review(
            connection, published.id, "synthetic-specialist", published.review_due
        )

    assert renewed.review_due == published.review_due + timedelta(days=90)

    quality_harness.registry.visible_profiles.clear()
    with quality_harness.engine.begin() as connection:
        with pytest.raises(ValueError, match="no longer visible"):
            quality_harness.store.review(
                connection, published.id, "synthetic-specialist", renewed.review_due
            )


@pytest.mark.integration
def test_retired_answer_is_not_returned_and_issue_dismissal_is_audited(
    quality_harness,
) -> None:
    from ai_kuznica.quality.adapters.postgres.issues import PostgresQualityIssueStore

    today = date(2026, 2, 1)
    draft = VerifiedAnswerDraft(
        issue_id=quality_harness.issue_id,
        answer="Согласование выполняет юридический отдел.",
        citation_ids=(quality_harness.citation.chunk_id,),
        profiles=(Profile.EMPLOYEE,),
        reviewer_id="synthetic-specialist",
    )
    with quality_harness.engine.begin() as connection:
        published = quality_harness.store.publish(connection, draft, today)
    with quality_harness.engine.begin() as connection:
        quality_harness.store.retire(
            connection, published.id, "synthetic-specialist", "Эксперт признал ответ устаревшим."
        )
        result = quality_harness.store.find(
            connection, "Кто согласует тестовый документ?", Profile.EMPLOYEE, today
        )
    assert result is None

    dismissed_issue_id = uuid4()
    with quality_harness.engine.begin() as connection:
        connection.execute(
            issues.insert().values(
                id=dismissed_issue_id, run_id=uuid4(), conversation_id=uuid4(),
                owner="synthetic-owner", question="Синтетический закрываемый вопрос?",
                reason="insufficient_evidence", source_chunk_ids=[],
            )
        )
    PostgresQualityIssueStore(quality_harness.engine).dismiss(
        dismissed_issue_id,
        "synthetic-specialist",
        "Повтор уже обработан службой качества.",
    )
    with quality_harness.engine.connect() as connection:
        issue = connection.execute(
            select(issues.c.state, issues.c.closed_by, issues.c.closed_at, issues.c.closure_reason)
            .where(issues.c.id == dismissed_issue_id)
        ).mappings().one()
    assert issue["state"] == "dismissed"
    assert issue["closed_by"] == "synthetic-specialist"
    assert issue["closed_at"] is not None
    assert issue["closure_reason"] == "Повтор уже обработан службой качества."
    with quality_harness.engine.begin() as connection:
        connection.execute(delete(issues).where(issues.c.id == dismissed_issue_id))
