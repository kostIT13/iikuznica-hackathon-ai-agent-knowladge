from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import Connection

from ai_kuznica.quality.ports.issues import QualityIssueStore

if TYPE_CHECKING:
    from ai_kuznica.agent.application.chat import RunResult


class CaptureQualityIssue:
    def __init__(self, store: QualityIssueStore) -> None:
        self._store = store

    def after_run(
        self,
        connection: Connection,
        *,
        owner: str,
        result: RunResult,
        question: str | None,
    ) -> bool:
        reason = result.status
        unresolved_part = next(
            (
                part.status
                for part in result.sub_results
                if part.status in ("insufficient_evidence", "conflicting_sources")
            ),
            None,
        )
        if unresolved_part is not None:
            reason = unresolved_part
        if (
            reason not in ("insufficient_evidence", "conflicting_sources")
            or not question
        ):
            return False
        self._store.add(
            connection,
            issue_id=uuid4(),
            run_id=result.run_id,
            conversation_id=result.conversation_id,
            owner=owner,
            question=question,
            reason=reason,
            source_chunk_ids=tuple(result.citation_ids),
        )
        return True
