import json
import re
from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from ai_kuznica.access.domain.models import Principal
from ai_kuznica.access.ports.sessions import PrincipalResolver
from ai_kuznica.agent.application.chat import (
    Chat,
    ClarificationAnswer,
    CompletedRun,
    Question,
)
from ai_kuznica.agent.runs.domain import RunState
from ai_kuznica.api.dependencies import require_principal
from ai_kuznica.api.errors import ErrorResponse
from ai_kuznica.api.schemas.citations import render_citation


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_message_id: UUID
    conversation_id: UUID | None = None

    @field_validator("conversation_id", mode="before")
    @classmethod
    def validate_conversation_id(cls, value):
        if not isinstance(value, str):
            raise ValueError("Expected a UUID string")
        return value


class QuestionRequest(ChatRequest):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    as_of: date | None = None

    @field_validator("as_of", mode="before")
    @classmethod
    def validate_date(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
        ):
            raise ValueError("Expected YYYY-MM-DD")
        return value


class ClarificationRequest(ChatRequest):
    conversation_id: UUID
    clarification_id: UUID
    value: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


def create_chat_router(
    chat: Chat, sessions: PrincipalResolver | None, timezone: ZoneInfo
) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["chat"])
    AuthenticatedPrincipal = Annotated[Principal, Depends(require_principal(sessions))]
    errors = {status: {"model": ErrorResponse} for status in (401, 404, 409, 422, 503)}

    @router.post(
        "/chat/stream",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {}}}, **errors},
    )
    def stream(
        body: QuestionRequest | ClarificationRequest, principal: AuthenticatedPrincipal
    ) -> StreamingResponse:
        today = datetime.now(timezone).date()
        if isinstance(body, QuestionRequest):
            message = Question(text=body.text, as_of=body.as_of)
        else:
            message = ClarificationAnswer(
                clarification_id=body.clarification_id, value=body.value
            )
        run = chat.submit(
            principal, body.client_message_id, body.conversation_id, message, today
        )
        return StreamingResponse(
            _frames(run, today),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @router.get("/runs/{run_id}", responses=errors)
    def status(
        run_id: UUID, principal: AuthenticatedPrincipal, response: Response
    ) -> dict:
        snapshot = chat.get(principal, run_id)
        response.headers["Cache-Control"] = "no-store"
        payload = {
            "run_id": str(snapshot.run_id),
            "conversation_id": str(snapshot.conversation_id),
            "status": snapshot.status.value,
        }
        if snapshot.status is RunState.COMPLETED and snapshot.result is not None:
            payload["result"] = _render(snapshot.result, datetime.now(timezone).date())
        elif snapshot.status is RunState.FAILED:
            payload["error"] = {
                "code": snapshot.error_code or "INTERNAL_ERROR",
                "message": "Не удалось выполнить запрос.",
            }
        return payload

    return router


def _render(run: CompletedRun, today: date) -> dict:
    result = run.result
    conditions = {}
    if result.legal_entity:
        conditions = {"contract_type": "agency", "legal_entity": result.legal_entity}
    if result.amount is not None:
        conditions.update(amount=format(result.amount, ".2f"), currency="RUB")
    rendered = {
        "run_id": str(result.run_id),
        "conversation_id": str(result.conversation_id),
        "status": result.status,
        "escalated_for_review": result.escalated_for_review,
        "as_of": result.as_of.isoformat(),
        "generation_mode": result.answer_mode
        if result.answer_mode
        else "api"
        if result.summary
        else "template"
        if result.role
        else "none",
        "applied_conditions": conditions,
        "citations": [
            render_citation(citation, today).model_dump(mode="json", exclude_unset=True)
            for citation in run.citations
        ],
    }
    if result.sub_results:
        citations_by_id = {str(item.chunk_id): item for item in run.citations}
        rendered["sub_results"] = [
            {
                "question": part.question,
                "status": part.status,
                "summary": part.summary,
                "role": part.role,
                "citations": [
                    render_citation(citations_by_id[str(chunk_id)], today).model_dump(
                        mode="json", exclude_unset=True
                    )
                    for chunk_id in part.citation_ids
                    if str(chunk_id) in citations_by_id
                ],
            }
            for part in result.sub_results
        ]
    if result.summary:
        rendered["answer"] = {"summary": result.summary}
    elif result.role:
        rendered["answer"] = {
            "summary": f"Договор подписывает {result.role}.",
            "role": result.role,
        }
        if result.decision_trace:
            rendered["answer"]["decision_trace"] = result.model_dump(
                mode="json", include={"decision_trace"}
            )["decision_trace"]
    if result.clarification_id:
        rendered["clarification"] = {
            "id": str(result.clarification_id),
            "field": result.clarification_field or "amount",
            "question": result.clarification_question
            or "На какую сумму заключается договор в рублях?",
            "suggested_values": result.suggested_values,
        }
    return rendered


def _frames(run: CompletedRun, today: date) -> Iterator[str]:
    ids = {
        "run_id": str(run.result.run_id),
        "conversation_id": str(run.result.conversation_id),
    }
    events = [{"type": "run_started"}]
    events.extend({"type": "stage_changed", "stage": stage} for stage in run.stages)
    events.append({"type": "result", "result": _render(run, today)})
    for sequence, event in enumerate(events, 1):
        payload = json.dumps({**event, **ids, "sequence": sequence}, ensure_ascii=False)
        yield f"event: {event['type']}\ndata: {payload}\n\n"
