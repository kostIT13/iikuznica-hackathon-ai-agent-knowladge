from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal, TypedDict
from uuid import UUID

from sqlalchemy import Connection

from ai_kuznica.access.domain.models import Profile
from ai_kuznica.agent.routing.intent import RoutedIntent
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


@dataclass(frozen=True)
class WorkflowContext:
    connection: Connection
    profile: Profile


@dataclass(frozen=True)
class WorkflowResult:
    status: RunStatus
    citations: tuple[Citation, ...] = ()
    role: str | None = None
    summary: str | None = None
    generation_source_ids: tuple[UUID, ...] = ()
    decision_trace: tuple[RuleStep, ...] = ()


class State(TypedDict, total=False):
    question: WorkflowInput
    intent: Intent
    query: str
    stages: tuple[Stage, ...]
    result: WorkflowResult
