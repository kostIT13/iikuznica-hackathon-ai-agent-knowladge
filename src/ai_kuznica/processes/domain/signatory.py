from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from graphlib import CycleError, TopologicalSorter
from typing import Literal
from uuid import UUID

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.documents.domain.models import Citation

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
