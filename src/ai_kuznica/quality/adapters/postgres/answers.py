from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import Connection, func, select, update

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.constants import IMPORT_LOCK_ID
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.quality.adapters.postgres.schema import answers, issues
from ai_kuznica.quality.domain.issues import (
    VerifiedAnswer,
    VerifiedAnswerDraft,
    question_key,
)


class PostgresVerifiedAnswerStore:
    def __init__(self, registry: DocumentRegistry) -> None:
        self._registry = registry

    def publish(
        self,
        connection: Connection,
        draft: VerifiedAnswerDraft,
        published_at: date,
    ) -> VerifiedAnswer:
        connection.execute(select(func.pg_advisory_xact_lock_shared(IMPORT_LOCK_ID)))
        issue = connection.execute(
            select(issues.c.id, issues.c.question, issues.c.state)
            .where(issues.c.id == draft.issue_id)
            .with_for_update()
        ).one_or_none()
        if issue is None:
            raise LookupError("Quality issue not found")
        if issue.state != "open":
            raise ValueError("Quality issue is no longer open")
        if not draft.citation_ids or len(set(draft.citation_ids)) != len(
            draft.citation_ids
        ):
            raise ValueError("Answer requires distinct evidence citations")
        if not draft.profiles:
            raise ValueError("Answer must target at least one profile")

        for profile in draft.profiles:
            citations = self._registry.get_citations(
                connection, list(draft.citation_ids), profile
            )
            if set(citations) != set(draft.citation_ids):
                raise ValueError(
                    "Every citation must be visible to every target profile"
                )
            if any(
                citations[item].effective_from > published_at
                or (
                    citations[item].effective_to is not None
                    and published_at >= citations[item].effective_to
                )
                for item in draft.citation_ids
            ):
                raise ValueError("Evidence citation is not active on publication date")

        answer_id = uuid4()
        answer_text = draft.answer.strip()
        published = connection.execute(
            answers.insert()
            .values(
                id=answer_id,
                issue_id=draft.issue_id,
                question_key=question_key(issue.question),
                question=issue.question,
                answer=answer_text,
                citation_ids=[str(item) for item in draft.citation_ids],
                profiles=[profile.value for profile in draft.profiles],
                published_by=draft.reviewer_id,
                available_from=published_at,
            )
            .returning(answers.c.published_at)
        ).scalar_one()
        connection.execute(
            update(issues)
            .where(issues.c.id == draft.issue_id)
            .values(state="published")
        )
        return VerifiedAnswer(
            answer_id,
            draft.issue_id,
            issue.question,
            answer_text,
            draft.citation_ids,
            draft.profiles,
            published,
        )

    def find(
        self,
        connection: Connection,
        question: str,
        profile: Profile,
        as_of: date,
    ) -> tuple[VerifiedAnswer, tuple] | None:
        connection.execute(select(func.pg_advisory_xact_lock_shared(IMPORT_LOCK_ID)))
        row = (
            connection.execute(
                select(answers)
                .where(
                    answers.c.question_key == question_key(question),
                    answers.c.profiles.contains([profile.value]),
                    answers.c.available_from <= as_of,
                )
                .order_by(answers.c.published_at.desc(), answers.c.id.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        ids = tuple(UUID(value) for value in row["citation_ids"])
        citations = self._registry.get_citations(connection, list(ids), profile)
        if len(citations) != len(ids) or any(
            citations[item].effective_from > as_of
            or (
                citations[item].effective_to is not None
                and as_of >= citations[item].effective_to
            )
            for item in ids
        ):
            return None
        answer = VerifiedAnswer(
            row["id"],
            row["issue_id"],
            row["question"],
            row["answer"],
            ids,
            tuple(Profile(value) for value in row["profiles"]),
            row["published_at"],
        )
        return answer, tuple(citations[item] for item in ids)
