import os
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_live_and_unavailable_readiness():
    settings = Settings(
        database_url="postgresql+asyncpg://local@127.0.0.1:1/workforce_erp_test",
        app_environment="test",
    )
    app = create_app(settings)
    with patch.object(
        AsyncEngine, "connect", side_effect=OSError("sensitive connection detail")
    ):
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            live = await client.get("/health/live")
            response = await client.get("/health/ready")
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "DATABASE_UNAVAILABLE",
            "message": "The database is unavailable.",
            "retryable": True,
            "request_id": response.headers["X-Request-ID"],
        }
    }


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_ready_with_migrated_database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    app = create_app(Settings(database_url=url, app_environment="test"))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
