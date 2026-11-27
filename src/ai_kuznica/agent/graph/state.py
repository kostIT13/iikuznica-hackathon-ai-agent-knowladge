from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable, Literal, TypedDict
from uuid import UUID

from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.agent.generation.answer import VerifiedClaim
from ai_kuznica.agent.routing.intent import RoutedIntent
from ai_kuznica.agent.runs.domain import CancellationToken
from ai_kuznica.documents.domain.models import Citation
from ai_kuznica.processes.domain.signatory import DecisionStatus, RuleStep

Stage = Literal["routing", "retrieving", "checking_versions", "generating"]
RunStatus = DecisionStatus | Literal["search_only"]
Intent = RoutedIntent


@dataclass(frozen=True)
class WorkflowInput:
    text: str
    as_of: date
    entity: str | None
    amount: Decimal | None
    process_scope: str | None = None


@dataclass(frozen=True)
class WorkflowContext:
    connection: Connection
    profile: Profile
    on_stage: Callable[[Stage], None] | None = None
    cancellation_token: CancellationToken | None = None
    on_answer_delta: Callable[[VerifiedClaim], None] | None = None


@dataclass(frozen=True)
class WorkflowResult:
    status: RunStatus
    citations: tuple[Citation, ...] = ()
    role: str | None = None
    summary: str | None = None
    generation_source_ids: tuple[UUID, ...] = ()
    decision_trace: tuple[RuleStep, ...] = ()
    clarification_field: str | None = None
    clarification_question: str | None = None
    suggested_values: tuple[str, ...] = ()
    answer_mode: str | None = None


class State(TypedDict, total=False):
    question: WorkflowInput
    intent: Intent
    query: str
    stages: tuple[Stage, ...]
    result: WorkflowResult
