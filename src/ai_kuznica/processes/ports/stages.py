"""Published process graph access contract."""

from datetime import date
from typing import Protocol

from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.processes.domain.stages import ProcessStageRecord


class ProcessStageStore(Protocol):
    def visible_stages(
        self,
        connection: Connection,
        profile: Profile,
        on_date: date,
        process_scope: str | None = None,
    ) -> list[ProcessStageRecord]: ...
