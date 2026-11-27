from typing import Any, Protocol
from uuid import UUID

from ai_kuznica.agent.runs.domain import RunRecord, RunState, StartedRun


class RunRepository(Protocol):
    def start(
        self,
        *,
        run_id: UUID,
        owner: str,
        client_message_id: UUID,
        conversation_id: UUID,
        request_hash: str,
        question: str | None,
    ) -> StartedRun: ...

    def get(self, owner: str, run_id: UUID) -> RunRecord | None: ...

    def finish(
        self,
        owner: str,
        run_id: UUID,
        status: RunState,
        *,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
    ) -> RunRecord | None: ...
