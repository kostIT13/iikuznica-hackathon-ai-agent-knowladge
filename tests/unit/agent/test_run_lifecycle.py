from datetime import UTC, datetime
from uuid import uuid4

import pytest

from ai_kuznica.agent.runs.application.lifecycle import (
    RunIdempotencyConflict,
    RunLifecycle,
)
from ai_kuznica.agent.runs.domain import RunRecord, RunState, StartedRun

pytestmark = pytest.mark.unit


class FakeRunRepository:
    def __init__(self) -> None:
        self.record: RunRecord | None = None

    def start(self, **values) -> StartedRun:
        if self.record is None:
            self.record = RunRecord(
                run_id=values["run_id"],
                owner=values["owner"],
                client_message_id=values["client_message_id"],
                conversation_id=values["conversation_id"],
                request_hash=values["request_hash"],
                status=RunState.RUNNING,
                result=None,
                error_code=None,
                started_at=datetime.now(UTC),
                finished_at=None,
            )
            return StartedRun(self.record, True)
        return StartedRun(self.record, False)

    def get(self, owner: str, run_id) -> RunRecord | None:
        if self.record and self.record.owner == owner and self.record.run_id == run_id:
            return self.record
        return None

    def finish(self, owner, run_id, status, *, result=None, error_code=None):
        current = self.get(owner, run_id)
        if current is None:
            return None
        if current.status is RunState.RUNNING:
            self.record = RunRecord(
                **{
                    **current.__dict__,
                    "status": status,
                    "result": result,
                    "error_code": error_code,
                    "finished_at": datetime.now(UTC),
                }
            )
        return self.record


def test_lifecycle_starts_once_and_reuses_same_idempotency_key() -> None:
    repository = FakeRunRepository()
    lifecycle = RunLifecycle(repository)
    values = {
        "owner": "session-hash",
        "client_message_id": uuid4(),
        "conversation_id": uuid4(),
        "request_hash": "a" * 64,
        "question": "synthetic question",
    }

    first = lifecycle.start(**values)
    second = lifecycle.start(**values)

    assert first.created
    assert not second.created
    assert first.record.run_id == second.record.run_id
    assert first.record.status is RunState.RUNNING


def test_lifecycle_rejects_changed_request_and_unsafe_failure_code() -> None:
    repository = FakeRunRepository()
    lifecycle = RunLifecycle(repository)
    values = {
        "owner": "session-hash",
        "client_message_id": uuid4(),
        "conversation_id": uuid4(),
        "request_hash": "a" * 64,
        "question": None,
    }
    lifecycle.start(**values)

    with pytest.raises(RunIdempotencyConflict):
        lifecycle.start(**{**values, "request_hash": "b" * 64})
    with pytest.raises(ValueError):
        lifecycle.fail("session-hash", repository.record.run_id, "provider said secret")


def test_first_terminal_transition_wins() -> None:
    repository = FakeRunRepository()
    lifecycle = RunLifecycle(repository)
    started = lifecycle.start(
        owner="session-hash",
        client_message_id=uuid4(),
        conversation_id=uuid4(),
        request_hash="c" * 64,
        question=None,
    )

    completed = lifecycle.complete(
        "session-hash", started.record.run_id, {"answer": "verified"}
    )
    cancelled = lifecycle.cancel("session-hash", started.record.run_id)

    assert completed is not None and completed.status is RunState.COMPLETED
    assert cancelled == completed
