from datetime import date
from typing import Protocol

from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.processes.domain.signatory import Rule


class SignatoryRuleStore(Protocol):
    def load_rules(
        self,
        connection: Connection,
        profile: Profile,
        contract_type: str,
        legal_entity: str,
        on_date: date,
    ) -> list[Rule] | None: ...
