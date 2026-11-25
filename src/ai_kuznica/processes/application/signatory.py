from datetime import date
from decimal import Decimal

from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.processes.domain.signatory import Decision, select_rule
from ai_kuznica.processes.ports.signatory import SignatoryRuleStore


def resolve_signatory(
    connection: Connection,
    registry: DocumentRegistry,
    rule_store: SignatoryRuleStore,
    profile: Profile,
    contract_type: str,
    legal_entity: str,
    on_date: date,
    amount: Decimal | None,
) -> Decision:
    rules = rule_store.load_rules(
        connection, profile, contract_type, legal_entity, on_date
    )
    if rules is None:
        return Decision("insufficient_evidence")
    ids = list(dict.fromkeys(rule.chunk_id for rule in rules))
    citations = registry.get_citations(connection, ids, profile)
    if not rules or len(citations) != len(ids):
        return Decision("insufficient_evidence")
    return select_rule(rules, citations, amount)
