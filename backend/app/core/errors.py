import logging
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

voice_logger = logging.getLogger("uvicorn.error.axi_voice")


def voice_stage(path: str) -> str | None:
    if path.startswith("/api/axi/sessions/"):
        if path.endswith("/voice/transcribe"):
            return "transcription"
        if path.endswith("/messages"):
            return "chat"
        if path.endswith("/speech"):
            return "speech_synthesis"
    if path.startswith("/api/pending-actions/") and path.endswith("/voice-confirm"):
        return "voice_confirmation"
    return None


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details


def register_error_handlers(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_identifier(request: Request, call_next):
        request.state.request_id = str(uuid4())
        stage = voice_stage(request.url.path) if request.method == "POST" else None
        started = monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        if stage:
            voice_logger.info(
                "axi_stage=%s status=%s duration_ms=%.0f error_code=%s request_id=%s",
                stage,
                response.status_code,
                (monotonic() - started) * 1000,
                getattr(request.state, "error_code", "-"),
                request.state.request_id,
            )
        return response

    def error_response(request: Request, error: AppError, headers=None) -> JSONResponse:
        request_id = request.state.request_id
        request.state.error_code = error.code
        return JSONResponse(
            status_code=error.status_code,
            content={
                "error": {
                    "code": error.code,
                    "message": error.message,
                    "retryable": error.retryable,
                    "request_id": request_id,
                    **({"details": error.details} if error.details is not None else {}),
                }
            },
            headers={**(headers or {}), "X-Request-ID": request_id},
        )

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
        return error_response(request, error)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, _error: RequestValidationError):
        return error_response(
            request, AppError(422, "INVALID_REQUEST", "The request is invalid.")
        )

    @app.exception_handler(HTTPException)
    async def handle_http(request: Request, error: HTTPException) -> JSONResponse:
        return error_response(
            request,
            AppError(error.status_code, f"HTTP_{error.status_code}", "Request failed."),
            headers=error.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, _error: Exception) -> JSONResponse:
        return error_response(
            request, AppError(500, "INTERNAL_ERROR", "An unexpected error occurred.")
        )
