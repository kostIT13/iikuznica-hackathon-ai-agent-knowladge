from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Engine, String, func, literal, select, union_all

from ai_kuznica.access.sessions import Principal
from ai_kuznica.agent.schema import failures, runs

Vote = Literal["up", "down"]
JournalReason = Literal[
    "insufficient_evidence", "conflicting_sources", "search_only", "technical_error"
]
JOURNAL_REASONS = (
    "insufficient_evidence",
    "conflicting_sources",
    "search_only",
    "technical_error",
)


@dataclass(frozen=True)
class JournalEntry:
    message_id: UUID
    question: str | None
    created_at: datetime
    status: JournalReason


@dataclass(frozen=True)
class FeedbackReport:
    status_counts: dict[str, int]
    votes: dict[Vote, int]
    entries: list[JournalEntry]
    has_more: bool


class FeedbackJournal:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def report(self, owner: Principal, offset: int, limit: int) -> FeedbackReport:
        activity = union_all(
            select(
                runs.c.client_message_id.label("message_id"),
                runs.c.question,
                runs.c.created_at,
                runs.c.result["status"].as_string().label("status"),
                runs.c.vote,
            ).where(runs.c.owner == owner.session_id),
            select(
                failures.c.client_message_id,
                failures.c.question,
                failures.c.created_at,
                literal("technical_error"),
                literal(None, String(4)),
            ).where(failures.c.owner == owner.session_id),
        ).subquery()
        totals = select(activity.c.status, activity.c.vote, func.count()).group_by(
            activity.c.status, activity.c.vote
        )
        page = (
            select(
                activity.c.message_id,
                activity.c.question,
                activity.c.created_at,
                activity.c.status,
            )
            .where(activity.c.status.in_(JOURNAL_REASONS))
            .order_by(activity.c.created_at.desc(), activity.c.message_id)
            .offset(offset)
            .limit(limit + 1)
        )
        status_counts: dict[str, int] = {}
        votes: dict[Vote, int] = {"up": 0, "down": 0}
        with self._engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            for status, vote, count in connection.execute(totals):
                status_counts[status] = status_counts.get(status, 0) + count
                if vote is not None:
                    votes[vote] += count
            entries = [
                JournalEntry(**row) for row in connection.execute(page).mappings()
            ]
        return FeedbackReport(
            status_counts, votes, entries[:limit], len(entries) > limit
        )
