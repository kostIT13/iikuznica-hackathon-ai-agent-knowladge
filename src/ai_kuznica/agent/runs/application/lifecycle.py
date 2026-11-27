import re
from typing import Any
from uuid import UUID, uuid4

from ai_kuznica.agent.runs.domain import (
    TERMINAL_STATES,
    RunRecord,
    RunState,
    StartedRun,
)
from ai_kuznica.agent.runs.ports import RunRepository


class RunIdempotencyConflict(Exception):
    """The same owner-scoped message key was reused with another request body."""


class RunLifecycle:
    def __init__(self, repository: RunRepository) -> None:
        self._repository = repository

    def start(
        self,
        *,
        owner: str,
        client_message_id: UUID,
        conversation_id: UUID,
        request_hash: str,
        question: str | None,
    ) -> StartedRun:
        started = self._repository.start(
            run_id=uuid4(),
            owner=owner,
            client_message_id=client_message_id,
            conversation_id=conversation_id,
            request_hash=request_hash,
            question=question,
        )
        if started.record.request_hash != request_hash:
            raise RunIdempotencyConflict
        return started

    def get(self, owner: str, run_id: UUID) -> RunRecord | None:
        return self._repository.get(owner, run_id)

    def complete(
        self, owner: str, run_id: UUID, result: dict[str, Any]
    ) -> RunRecord | None:
        return self._finish(owner, run_id, RunState.COMPLETED, result=result)

    def fail(self, owner: str, run_id: UUID, error_code: str) -> RunRecord | None:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,47}", error_code):
            raise ValueError("error_code must be a short safe ASCII code")
        return self._finish(owner, run_id, RunState.FAILED, error_code=error_code)

    def cancel(self, owner: str, run_id: UUID) -> RunRecord | None:
        return self._finish(owner, run_id, RunState.CANCELLED)

    def _finish(
        self,
        owner: str,
        run_id: UUID,
        status: RunState,
        *,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
    ) -> RunRecord | None:
        if status not in TERMINAL_STATES:
            raise ValueError("only terminal states can finish a run")
        return self._repository.finish(
            owner,
            run_id,
            status,
            result=result,
            error_code=error_code,
        )
