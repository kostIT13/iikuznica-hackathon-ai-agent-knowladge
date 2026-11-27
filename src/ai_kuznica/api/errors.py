from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from ai_kuznica.agent.application.chat import ChatError


class ErrorDetails(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetails
    run_id: str | None = None


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, run_id: str | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.payload = ErrorResponse(
            error=ErrorDetails(code=code, message=message), run_id=run_id
        )
        self.run_id = run_id


def not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "Источник не найден.")


def auth_required() -> ApiError:
    return ApiError(401, "AUTH_REQUIRED", "Требуется действующая сессия.")


def forbidden() -> ApiError:
    return ApiError(403, "FORBIDDEN", "Недостаточно прав для этой операции.")


def register_api_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_error(_: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            error.payload.model_dump(exclude_none=True),
            status_code=error.status,
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, _: RequestValidationError
    ) -> JSONResponse:
        return await handle_error(
            request, ApiError(422, "INVALID_REQUEST", "Некорректный запрос.")
        )

    @app.exception_handler(OperationalError)
    async def unavailable(request: Request, _: OperationalError) -> JSONResponse:
        return await handle_error(
            request, ApiError(503, "SERVICE_UNAVAILABLE", "Сервис временно недоступен.")
        )

    @app.exception_handler(ChatError)
    async def chat_error(request: Request, error: ChatError) -> JSONResponse:
        status, message = {
            "NOT_FOUND": (404, "Запрос не найден."),
            "IDEMPOTENCY_CONFLICT": (
                409,
                "Этот идентификатор уже использован для другого запроса.",
            ),
            "STALE_CLARIFICATION": (409, "Это уточнение больше не актуально."),
            "INVALID_REQUEST": (422, "Введите корректную сумму в рублях."),
            "SERVICE_UNAVAILABLE": (503, "Поиск временно недоступен."),
            "RUN_IN_PROGRESS": (409, "Запрос ещё выполняется."),
            "RUN_FAILED": (503, "Не удалось выполнить запрос."),
            "RUN_CANCELLED": (409, "Выполнение запроса остановлено."),
        }[error.code]
        return await handle_error(
            request,
            ApiError(
                status,
                error.code,
                message,
                str(error.run_id) if error.run_id else None,
            ),
        )
