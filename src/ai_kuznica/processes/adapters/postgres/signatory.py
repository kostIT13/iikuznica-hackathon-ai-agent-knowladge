from datetime import date

from sqlalchemy import Connection, and_, func, or_, select

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.constants import IMPORT_LOCK_ID
from ai_kuznica.documents.adapters.postgres.schema import chunks, document_versions
from ai_kuznica.processes.adapters.postgres.schema import (
    process_profiles,
    processes,
    signatory_rules,
)
from ai_kuznica.processes.domain.signatory import Rule


class PostgresSignatoryRuleStore:
    def load_rules(
        self,
        connection: Connection,
        profile: Profile,
        contract_type: str,
        legal_entity: str,
        on_date: date,
    ) -> list[Rule] | None:
        # Keep the rules and their citations on the same side of publication.
        connection.execute(select(func.pg_advisory_xact_lock_shared(IMPORT_LOCK_ID)))
        process_ids = connection.scalars(
            select(processes.c.id)
            .join(
                process_profiles,
                and_(
                    process_profiles.c.process_id == processes.c.id,
                    process_profiles.c.profile == profile.value,
                ),
            )
            .where(
                processes.c.contract_type == contract_type,
                func.lower(processes.c.legal_entity) == legal_entity.lower(),
            )
            .limit(2)
        ).all()
        if len(process_ids) != 1:
            return None

        rows = connection.execute(
            select(
                signatory_rules.c.id,
                signatory_rules.c.role,
                signatory_rules.c.min_amount,
                signatory_rules.c.chunk_id,
                signatory_rules.c.overrides_id,
            )
            .join(chunks, signatory_rules.c.chunk_id == chunks.c.id)
            .join(document_versions, chunks.c.version_id == document_versions.c.id)
            .where(
                signatory_rules.c.process_id == process_ids[0],
                document_versions.c.effective_from <= on_date,
                or_(
                    document_versions.c.effective_to.is_(None),
                    on_date < document_versions.c.effective_to,
                ),
            )
            .order_by(signatory_rules.c.id)
        ).mappings()
        return [Rule(**row) for row in rows]
