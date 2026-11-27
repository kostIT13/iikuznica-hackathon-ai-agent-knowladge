from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class RunState(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATES = frozenset({RunState.COMPLETED, RunState.FAILED, RunState.CANCELLED})


@dataclass(frozen=True)
class RunRecord:
    run_id: UUID
    owner: str
    client_message_id: UUID
    conversation_id: UUID
    request_hash: str
    status: RunState
    result: dict[str, Any] | None
    error_code: str | None
    started_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class StartedRun:
    record: RunRecord
    created: bool
