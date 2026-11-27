import asyncio
import json
import time
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from ai_kuznica.access.domain.models import Principal, Profile
from ai_kuznica.agent.application.chat import (
    CompletedRun,
    Question,
    RunResult,
)
from ai_kuznica.agent.runs.domain import RunRecord, RunState, StartedRun
from ai_kuznica.api.routers.chat import _live_frames

pytestmark = pytest.mark.unit


class SlowChat:
    def execute(
        self, owner, message_id, message, today, started, on_stage, on_answer_delta
    ):
        time.sleep(0.05)
        on_stage("retrieving")
        time.sleep(0.1)
        return CompletedRun(
            RunResult(
                run_id=started.record.run_id,
                conversation_id=started.record.conversation_id,
                as_of=date(2026, 11, 27),
                status="insufficient_evidence",
                citation_ids=[],
            ),
            (),
        )


def test_chat_sse_emits_started_then_stage_before_terminal_result() -> None:
    run_id = uuid4()
    conversation_id = uuid4()
    message_id = uuid4()
    record = RunRecord(
        run_id=run_id,
        owner="session-hash",
        client_message_id=message_id,
        conversation_id=conversation_id,
        request_hash="d" * 64,
        status=RunState.RUNNING,
        result=None,
        error_code=None,
        started_at=datetime.now(UTC),
        finished_at=None,
    )

    async def read_events() -> list[dict]:
        stream = _live_frames(
            SlowChat(),
            Principal("session-hash", Profile.EMPLOYEE),
            message_id,
            Question(text="synthetic question"),
            date(2026, 11, 27),
            StartedRun(record, True),
        )
        frames = [await anext(stream)]
        frames.append(await asyncio.wait_for(anext(stream), timeout=0.5))
        frames.append(await asyncio.wait_for(anext(stream), timeout=0.5))
        await stream.aclose()
        return [json.loads(frame.split("data: ", maxsplit=1)[1]) for frame in frames]

    events = asyncio.run(read_events())

    assert [event["type"] for event in events] == [
        "run_started",
        "stage_changed",
        "result",
    ]
    assert events[1]["stage"] == "retrieving"
    assert all(event["run_id"] == str(run_id) for event in events)
    assert [event["sequence"] for event in events] == [1, 2, 3]
