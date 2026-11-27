import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete

from ai_kuznica.agent.persistence.schema import runs
from ai_kuznica.agent.runs.adapters.postgres.repository import PostgresRunRepository
from ai_kuznica.agent.runs.domain import RunState


@pytest.mark.integration
def test_postgres_run_lifecycle_is_owner_scoped_and_terminal_is_immutable() -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is needed for PostgreSQL integration")

    engine = create_engine(database_url)
    owner = f"run-test-{uuid4().hex}"
    other_owner = f"run-test-{uuid4().hex}"
    message_id = uuid4()
    conversation_id = uuid4()
    repository = PostgresRunRepository(engine)
    try:
        first = repository.start(
            run_id=uuid4(),
            owner=owner,
            client_message_id=message_id,
            conversation_id=conversation_id,
            request_hash="a" * 64,
            question="synthetic question",
        )
        repeated = repository.start(
            run_id=uuid4(),
            owner=owner,
            client_message_id=message_id,
            conversation_id=conversation_id,
            request_hash="a" * 64,
            question="synthetic question",
        )

        assert first.created
        assert not repeated.created
        assert repeated.record.run_id == first.record.run_id
        assert repository.get(other_owner, first.record.run_id) is None

        completed = repository.finish(
            owner,
            first.record.run_id,
            RunState.COMPLETED,
            result={"answer": "verified synthetic result"},
        )
        later_cancel = repository.finish(owner, first.record.run_id, RunState.CANCELLED)

        cancellable = repository.start(
            run_id=uuid4(),
            owner=owner,
            client_message_id=uuid4(),
            conversation_id=conversation_id,
            request_hash="b" * 64,
            question="another synthetic question",
        )
        cancelled = repository.finish(
            owner, cancellable.record.run_id, RunState.CANCELLED
        )
        late_completion = repository.finish(
            owner,
            cancellable.record.run_id,
            RunState.COMPLETED,
            result={"answer": "must not overwrite cancellation"},
        )

        assert completed is not None and completed.status is RunState.COMPLETED
        assert later_cancel == completed
        assert completed.finished_at is not None
        assert cancelled is not None and cancelled.status is RunState.CANCELLED
        assert late_completion == cancelled
    finally:
        with engine.begin() as connection:
            connection.execute(delete(runs).where(runs.c.owner == owner))
        engine.dispose()
