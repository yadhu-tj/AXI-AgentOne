import asyncio
from contextlib import asynccontextmanager

import httpx
from asyncpg import PostgresError
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import AppError, register_error_handlers
from app.modules import models  # noqa: F401
from app.modules.axi.provider import GroqProvider, TextProvider
from app.modules.axi.router import router as axi_router
from app.modules.axi.service import TextAgent
from app.modules.axi.speech import SarvamProvider, SpeechProvider, SpeechService
from app.modules.axi.voice import router as voice_router
from app.modules.capacity.router import router as capacity_router
from app.modules.identity.accounts import router as accounts_router
from app.modules.identity.router import router as identity_router
from app.modules.leave.router import router as leave_router
from app.modules.pending_actions.router import router as pending_actions_router
from app.modules.projects.router import router as projects_router
from app.modules.reporting.router import router as reporting_router
from app.modules.tasks.router import router as tasks_router
from app.modules.time_tracking.router import router as time_router
from app.modules.workforce.router import router as workforce_router


def create_app(
    settings: Settings | None = None,
    *,
    text_provider: TextProvider | None = None,
    speech_provider: SpeechProvider | None = None,
) -> FastAPI:
    config = settings if settings is not None else Settings()
    database = Database(config)
    client = None
    if text_provider is None and config.axi_enabled and config.groq_api_key:
        client = httpx.AsyncClient()
        text_provider = GroqProvider(
            client, config.groq_api_key.get_secret_value(), config.groq_model
        )
    if (
        speech_provider is None
        and config.axi_enabled
        and config.axi_voice_enabled
        and config.sarvam_api_key
    ):
        if client is None:
            client = httpx.AsyncClient()
        speech_provider = SarvamProvider(
            client, config.sarvam_api_key.get_secret_value()
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            try:
                if client is not None:
                    await client.aclose()
            finally:
                await database.engine.dispose()

    app = FastAPI(title="Workforce ERP", lifespan=lifespan)
    app.state.database = database
    app.state.settings = config
    app.state.axi = TextAgent(config, text_provider)
    app.state.speech = SpeechService(
        speech_provider, config.axi_speech_calls_per_minute
    )
    register_error_handlers(app)
    app.include_router(identity_router)
    app.include_router(accounts_router)
    app.include_router(workforce_router)
    app.include_router(projects_router)
    app.include_router(tasks_router)
    app.include_router(leave_router)
    app.include_router(capacity_router)
    app.include_router(time_router)
    app.include_router(reporting_router)
    app.include_router(axi_router)
    app.include_router(pending_actions_router)
    app.include_router(voice_router)

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    async def ready() -> dict[str, str]:
        try:
            async with asyncio.timeout(config.readiness_timeout_seconds):
                async with database.engine.connect() as connection:
                    await connection.execute(
                        text("SELECT 1 FROM public.system_settings LIMIT 1")
                    )
        except (TimeoutError, OSError, PostgresError, SQLAlchemyError):
            raise AppError(
                503,
                "DATABASE_UNAVAILABLE",
                "The database is unavailable.",
                retryable=True,
            ) from None
        return {"status": "ok"}

    return app
