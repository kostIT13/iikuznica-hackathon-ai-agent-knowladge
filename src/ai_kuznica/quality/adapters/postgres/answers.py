from datetime import date, timedelta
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
                revision_number=1,
                question_key=question_key(issue.question),
                question=issue.question,
                answer=answer_text,
                citation_ids=[str(item) for item in draft.citation_ids],
                profiles=[profile.value for profile in draft.profiles],
                published_by=draft.reviewer_id,
                available_from=published_at,
                review_due=published_at + timedelta(days=90),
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
            1,
            issue.question,
            answer_text,
            draft.citation_ids,
            draft.profiles,
            published,
            published_at + timedelta(days=90),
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
                    answers.c.review_due > as_of,
                    answers.c.retired_at.is_(None),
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
            row["revision_number"],
            row["question"],
            row["answer"],
            ids,
            tuple(Profile(value) for value in row["profiles"]),
            row["published_at"],
            row["review_due"],
            row["retired_at"],
        )
        return answer, tuple(citations[item] for item in ids)

    def list_for_review(self, connection: Connection) -> tuple[VerifiedAnswer, ...]:
        rows = connection.execute(
            select(answers).where(
                answers.c.retired_at.is_(None)
            ).order_by(answers.c.review_due, answers.c.published_at)
        ).mappings()
        return tuple(
            VerifiedAnswer(
                row["id"], row["issue_id"], row["revision_number"],
                row["question"], row["answer"],
                tuple(UUID(value) for value in row["citation_ids"]),
                tuple(Profile(value) for value in row["profiles"]),
                row["published_at"], row["review_due"], row["retired_at"],
            )
            for row in rows
        )

    def retire(
        self, connection: Connection, answer_id: UUID, reviewer_id: str, reason: str
    ) -> VerifiedAnswer:
        row = connection.execute(
            select(answers).where(answers.c.id == answer_id).with_for_update()
        ).mappings().one_or_none()
        if row is None:
            raise LookupError("Verified answer not found")
        if row["retired_at"] is not None:
            raise ValueError("Verified answer is already retired")
        retired = connection.execute(
            update(answers)
            .where(answers.c.id == answer_id, answers.c.retired_at.is_(None))
            .values(
                retired_at=func.clock_timestamp(),
                retired_by=reviewer_id,
                retirement_reason=reason.strip(),
            )
            .returning(answers.c.retired_at)
        ).scalar_one()
        return VerifiedAnswer(
            row["id"], row["issue_id"], row["revision_number"],
            row["question"], row["answer"],
            tuple(UUID(value) for value in row["citation_ids"]),
            tuple(Profile(value) for value in row["profiles"]),
            row["published_at"], row["review_due"], retired,
        )

    def review(
        self, connection: Connection, answer_id: UUID, reviewer_id: str, today: date
    ) -> VerifiedAnswer:
        row = connection.execute(
            select(answers).where(answers.c.id == answer_id).with_for_update()
        ).mappings().one_or_none()
        if row is None:
            raise LookupError("Verified answer not found")
        if row["retired_at"] is not None:
            raise ValueError("Retired answer cannot be reviewed")
        citation_ids = tuple(UUID(value) for value in row["citation_ids"])
        for profile in (Profile(value) for value in row["profiles"]):
            citations = self._registry.get_citations(connection, list(citation_ids), profile)
            if set(citations) != set(citation_ids):
                raise ValueError("Evidence is no longer visible to every target profile")
            if any(
                citations[item].effective_from > today
                or (citations[item].effective_to is not None and today >= citations[item].effective_to)
                for item in citation_ids
            ):
                raise ValueError("Evidence is no longer active; answer cannot be renewed")
        review_due = today + timedelta(days=90)
        connection.execute(
            update(answers).where(answers.c.id == answer_id).values(
                review_due=review_due, reviewed_at=func.clock_timestamp(), reviewed_by=reviewer_id,
            )
        )
        return VerifiedAnswer(
            row["id"], row["issue_id"], row["revision_number"],
            row["question"], row["answer"],
            citation_ids, tuple(Profile(value) for value in row["profiles"]),
            row["published_at"], review_due, None,
        )

    def revise(
        self,
        connection: Connection,
        answer_id: UUID,
        answer_text: str,
        reviewer_id: str,
        today: date,
    ) -> VerifiedAnswer:
        current = connection.execute(
            select(answers).where(answers.c.id == answer_id).with_for_update()
        ).mappings().one_or_none()
        if current is None:
            raise LookupError("Verified answer not found")
        if current["retired_at"] is not None:
            raise ValueError("Retired answer cannot be revised")
        citation_ids = tuple(UUID(value) for value in current["citation_ids"])
        profiles = tuple(Profile(value) for value in current["profiles"])
        for profile in profiles:
            citations = self._registry.get_citations(connection, list(citation_ids), profile)
            if set(citations) != set(citation_ids) or any(
                citations[item].effective_from > today
                or (citations[item].effective_to is not None and today >= citations[item].effective_to)
                for item in citation_ids
            ):
                raise ValueError("Evidence is no longer active and visible; answer cannot be revised")

        revision_number = current["revision_number"] + 1
        connection.execute(
            update(answers).where(answers.c.id == answer_id).values(
                retired_at=func.clock_timestamp(), retired_by=reviewer_id,
                retirement_reason=f"Superseded by revision {revision_number}",
            )
        )
        new_id = uuid4()
        normalized_answer = answer_text.strip()
        published_at = connection.execute(
            answers.insert().values(
                id=new_id,
                issue_id=current["issue_id"],
                revision_number=revision_number,
                question_key=current["question_key"],
                question=current["question"],
                answer=normalized_answer,
                citation_ids=current["citation_ids"],
                profiles=current["profiles"],
                published_by=reviewer_id,
                available_from=today,
                review_due=today + timedelta(days=90),
            ).returning(answers.c.published_at)
        ).scalar_one()
        return VerifiedAnswer(
            new_id, current["issue_id"], revision_number,
            current["question"], normalized_answer, citation_ids, profiles,
            published_at, today + timedelta(days=90), None,
        )
