import asyncio
import json
import re
from collections.abc import AsyncIterator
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
    ChatError,
    ClarificationAnswer,
    CompletedRun,
    Question,
)
from ai_kuznica.agent.runs.domain import RunState, StartedRun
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
        started = chat.prepare(
            principal, body.client_message_id, body.conversation_id, message
        )
        return StreamingResponse(
            _live_frames(
                chat,
                principal,
                body.client_message_id,
                message,
                today,
                started,
            ),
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

    @router.post("/runs/{run_id}/cancel", responses=errors)
    def cancel(
        run_id: UUID, principal: AuthenticatedPrincipal, response: Response
    ) -> dict:
        snapshot = chat.cancel(principal, run_id)
        response.headers["Cache-Control"] = "no-store"
        return {
            "run_id": str(snapshot.run_id),
            "conversation_id": str(snapshot.conversation_id),
            "status": snapshot.status.value,
        }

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


async def _live_frames(
    chat: Chat,
    principal: Principal,
    client_message_id: UUID,
    message: Question | ClarificationAnswer,
    today: date,
    started: StartedRun,
) -> AsyncIterator[str]:
    record = started.record
    ids = {
        "run_id": str(record.run_id),
        "conversation_id": str(record.conversation_id),
    }
    loop = asyncio.get_running_loop()
    events: asyncio.Queue[dict] = asyncio.Queue()

    def publish(event: dict) -> None:
        try:
            loop.call_soon_threadsafe(events.put_nowait, event)
        except RuntimeError:
            # The client may disconnect and close the request loop while the
            # synchronous workflow is still unwinding. Cancellation is handled
            # by the next run-lifecycle substep.
            pass

    def execute() -> None:
        try:
            result = chat.execute(
                principal,
                client_message_id,
                message,
                today,
                started,
                lambda stage: publish({"type": "stage_changed", "stage": stage}),
                lambda claim: publish(
                    {
                        "type": "answer_delta",
                        "text": claim.text,
                        "citation_ids": [str(item) for item in claim.citation_ids],
                    }
                ),
            )
            publish({"type": "result", "result": _render(result, today)})
        except ChatError as error:
            if error.code == "RUN_CANCELLED":
                publish({"type": "cancelled"})
                return
            messages = {
                "RUN_IN_PROGRESS": "Запрос ещё выполняется.",
                "RUN_FAILED": "Не удалось выполнить запрос.",
                "RUN_CANCELLED": "Выполнение запроса остановлено.",
                "NOT_FOUND": "Запрос не найден.",
                "IDEMPOTENCY_CONFLICT": "Этот идентификатор уже использован для другого запроса.",
                "STALE_CLARIFICATION": "Это уточнение больше не актуально.",
                "INVALID_REQUEST": "Введите корректную сумму в рублях.",
                "SERVICE_UNAVAILABLE": "Поиск временно недоступен.",
            }
            publish(
                {
                    "type": "error",
                    "error": {
                        "code": error.code,
                        "message": messages.get(
                            error.code, "Не удалось выполнить запрос."
                        ),
                    },
                }
            )
        except Exception:
            publish(
                {
                    "type": "error",
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "Не удалось выполнить запрос.",
                    },
                }
            )

    worker = asyncio.create_task(asyncio.to_thread(execute))
    terminal_sent = False
    sequence = 1
    try:
        yield _encode_sse({"type": "run_started", **ids, "sequence": sequence})
        while True:
            event = await events.get()
            sequence += 1
            yield _encode_sse({**event, **ids, "sequence": sequence})
            if event["type"] in {"result", "error", "cancelled"}:
                terminal_sent = True
                break
        await worker
    finally:
        if not terminal_sent:
            try:
                await asyncio.shield(
                    asyncio.to_thread(chat.cancel, principal, record.run_id)
                )
            except Exception:
                pass


def _encode_sse(event: dict) -> str:
    payload = json.dumps(event, ensure_ascii=False)
    return f"event: {event['type']}\ndata: {payload}\n\n"
