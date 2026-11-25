from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from graphlib import CycleError, TopologicalSorter
from typing import Literal
from uuid import UUID

from sqlalchemy import Connection, and_, func, or_, select

from ai_kuznica.access.sessions import Profile
from ai_kuznica.documents.adapters.postgres.constants import IMPORT_LOCK_ID
from ai_kuznica.documents.adapters.postgres.registry import DocumentRegistry
from ai_kuznica.documents.adapters.postgres.schema import chunks, document_versions
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.processes.schema import process_profiles, processes, signatory_rules

DecisionStatus = Literal[
    "answered", "insufficient_evidence", "needs_clarification", "conflicting_sources"
]
RuleOutcome = Literal["applied", "overridden", "below_threshold"]


@dataclass(frozen=True)
class RuleStep:
    outcome: RuleOutcome
    role: str
    chunk_id: UUID
    effective_from: date
    effective_to: date | None
    min_amount_inclusive: Decimal | None
    overrides_role: str | None


@dataclass(frozen=True)
class Decision:
    status: DecisionStatus
    role: str | None = None
    citations: tuple[Citation, ...] = ()
    trace: tuple[RuleStep, ...] = ()


@dataclass(frozen=True)
class Rule:
    id: str
    role: str
    min_amount: Decimal | None
    chunk_id: UUID
    overrides_id: str | None


def resolve_signatory(
    connection: Connection,
    registry: DocumentRegistry,
    profile: Profile,
    contract_type: str,
    legal_entity: str,
    on_date: date,
    amount: Decimal | None,
) -> Decision:
    # Keep the rules and their citations on the same side of a concurrent publication.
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
        return Decision("insufficient_evidence")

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
    rules = [Rule(**row) for row in rows]
    ids = list(dict.fromkeys(rule.chunk_id for rule in rules))
    citations = registry.get_citations(connection, ids, profile)
    if not rules or len(citations) != len(ids):
        return Decision("insufficient_evidence")

    return select_rule(rules, citations, amount)


def select_rule(
    rules: list[Rule], citations: dict[UUID, Citation], amount: Decimal | None
) -> Decision:
    if amount is None and any(rule.min_amount for rule in rules):
        return Decision("needs_clarification")
    eligible = {
        rule.id: rule
        for rule in rules
        if rule.min_amount is None or rule.min_amount <= (amount or Decimal(0))
    }
    overridden = {rule.overrides_id for rule in eligible.values()}
    winners = [rule for rule in eligible.values() if rule.id not in overridden]
    if not winners:
        return Decision("insufficient_evidence")

    roles = {rule.role for rule in winners}
    selected_ids = dict.fromkeys(rule.chunk_id for rule in winners)
    # With an explicit exception, retain the rule it replaces as part of the evidence.
    basis = tuple(
        citations[key]
        for key in dict.fromkeys(rule.chunk_id for rule in eligible.values())
    )
    if len(roles) > 1:
        evidence = tuple(citations[key] for key in selected_ids)
        if len(evidence) < 2:
            return Decision("insufficient_evidence")
        return Decision("conflicting_sources", citations=evidence)
    return Decision(
        "answered",
        role=winners[0].role,
        citations=basis,
        trace=_rule_steps(rules, citations, eligible, overridden),
    )


def _rule_steps(
    rules: list[Rule],
    citations: dict[UUID, Citation],
    eligible: dict[str, Rule],
    overridden: set[str | None],
) -> tuple[RuleStep, ...]:
    by_id = {rule.id: rule for rule in rules}
    dependencies = {
        rule.id: (rule.overrides_id,) if rule.overrides_id in by_id else ()
        for rule in rules
    }
    try:
        order = tuple(TopologicalSorter(dependencies).static_order())
    except CycleError:
        # A publication rejects cycles. Preserve answers from legacy rows without a trace.
        return ()

    steps = []
    for rule_id in order:
        rule = by_id[rule_id]
        source = citations[rule.chunk_id]
        target = by_id.get(rule.overrides_id) if rule.overrides_id else None
        if rule_id not in eligible:
            outcome: RuleOutcome = "below_threshold"
        elif rule_id in overridden:
            outcome = "overridden"
        else:
            outcome = "applied"
        steps.append(
            RuleStep(
                outcome,
                rule.role,
                source.chunk_id,
                source.effective_from,
                source.effective_to,
                rule.min_amount,
                target.role if target else None,
            )
        )
    return tuple(steps)
