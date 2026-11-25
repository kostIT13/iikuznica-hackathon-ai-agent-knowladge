from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import Connection, delete
from sqlalchemy.dialects.postgresql import insert

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.domain.chunks import PublishedCitation
from ai_kuznica.processes.schema import process_profiles, processes, signatory_rules


@dataclass(frozen=True)
class PreparedRule:
    id: str
    role: str
    min_amount: Decimal | None
    version_id: str
    section: str
    overrides: str | None


@dataclass(frozen=True)
class PreparedProcess:
    id: str
    contract_type: str
    legal_entity: str
    profiles: frozenset[Profile]
    rules: tuple[PreparedRule, ...]


def publish_processes(
    connection: Connection,
    prepared: list[PreparedProcess],
    citations: list[PublishedCitation],
) -> None:
    chunk_ids = {(item.version_id, item.section): item.chunk_id for item in citations}
    for process in prepared:
        values = {
            "contract_type": process.contract_type,
            "legal_entity": process.legal_entity,
        }
        connection.execute(
            insert(processes)
            .values(id=process.id, **values)
            .on_conflict_do_update(index_elements=[processes.c.id], set_=values)
        )
        connection.execute(
            delete(signatory_rules).where(signatory_rules.c.process_id == process.id)
        )
        connection.execute(
            delete(process_profiles).where(process_profiles.c.process_id == process.id)
        )
        if process.profiles:
            connection.execute(
                process_profiles.insert(),
                [
                    {"process_id": process.id, "profile": profile.value}
                    for profile in sorted(process.profiles)
                ],
            )
        for rule in process.rules:
            connection.execute(
                signatory_rules.insert().values(
                    id=rule.id,
                    process_id=process.id,
                    role=rule.role,
                    min_amount=rule.min_amount,
                    chunk_id=chunk_ids[rule.version_id, rule.section],
                    overrides_id=rule.overrides,
                )
            )
