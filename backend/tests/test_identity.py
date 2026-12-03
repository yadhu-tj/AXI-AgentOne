import os
from typing import Annotated

import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.identity.authorization import enforce_role
from app.modules.identity.bootstrap import bootstrap_admin
from app.modules.identity.router import REFRESH_COOKIE, current_actor
from app.modules.identity.security import ActorContext
from app.modules.models import AuditLog, AuthSession, User


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_admin_login_refresh_and_revocation():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    origin = "https://erp.example.invalid"
    app = create_app(
        Settings(
            database_url=url,
            app_environment="test",
            auth_origin=origin,
            auth_signing_key="x" * 48,
        )
    )
    database = app.state.database

    @app.get("/test/admin")
    async def admin_only(actor: Annotated[ActorContext, Depends(current_actor)]):
        enforce_role(actor, "ADMIN")
        return {"ok": True}

    password = "fixture-identity-password"
    async with (
        app.router.lifespan_context(app),
        database.engine.connect() as connection,
    ):
        async with connection.begin() as transaction:
            database.sessions = async_sessionmaker(
                connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )
            assert await bootstrap_admin(database, " Admin@Example.invalid ", password)
            assert not await bootstrap_admin(
                database, "second@example.invalid", password
            )
            async with database.sessions() as session:
                user = await session.scalar(
                    select(User).where(User.email == "admin@example.invalid")
                )
                assert user.password_hash.startswith("$argon2id$")
                audit = await session.scalar(
                    select(AuditLog).where(AuditLog.entity_id == user.id)
                )
                assert audit.action == "ADMIN_BOOTSTRAPPED"

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url=origin
            ) as client:
                origin_header = {"Origin": origin}
                body = {"email": "ADMIN@example.invalid", "password": password}
                assert (
                    await client.post("/api/auth/login", json=body)
                ).status_code == 403
                wrong = await client.post(
                    "/api/auth/login",
                    json={**body, "password": "wrong"},
                    headers=origin_header,
                )
                assert wrong.status_code == 401
                logged_in = await client.post(
                    "/api/auth/login", json=body, headers=origin_header
                )
                assert logged_in.status_code == 200
                cookie = logged_in.headers["set-cookie"].lower()
                assert all(
                    part in cookie for part in ("secure", "httponly", "samesite=strict")
                )
                access = {"Authorization": f"Bearer {logged_in.json()['access_token']}"}
                first = client.cookies.get(REFRESH_COOKIE)
                assert (await client.get("/api/auth/me", headers=access)).json()[
                    "role"
                ] == "ADMIN"
                assert (
                    await client.get("/test/admin", headers=access)
                ).status_code == 200
                assert (await client.post("/api/auth/refresh")).status_code == 403

                rotated = await client.post("/api/auth/refresh", headers=origin_header)
                assert rotated.status_code == 200
                assert client.cookies.get(REFRESH_COOKIE) != first
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url=origin
                ) as replay:
                    replay.cookies.set(REFRESH_COOKIE, first, path="/api/auth")
                    assert (
                        await replay.post("/api/auth/refresh", headers=origin_header)
                    ).status_code == 401
                    assert (
                        await replay.post("/api/auth/logout", headers=origin_header)
                    ).status_code == 401

                async with database.sessions.begin() as session:
                    stored = await session.scalar(
                        select(AuthSession).where(AuthSession.user_id == user.id)
                    )
                    assert stored.refresh_token_hash != client.cookies.get(
                        REFRESH_COOKIE
                    )
                    assert (stored.expires_at - stored.created_at).days == 7
                    await session.execute(
                        update(User).where(User.id == user.id).values(role="EMPLOYEE")
                    )
                me = await client.get("/api/auth/me", headers=access)
                assert me.json()["role"] == "EMPLOYEE"
                assert (
                    await client.get("/test/admin", headers=access)
                ).status_code == 403
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url=origin
                ) as stale_tab:
                    stale_tab.cookies.set(REFRESH_COOKIE, first, path="/api/auth")
                    second_login = await stale_tab.post(
                        "/api/auth/login", json=body, headers=origin_header
                    )
                    assert second_login.status_code == 200
                    unrelated = {
                        "Authorization": f"Bearer {second_login.json()['access_token']}"
                    }
                    stale_tab.cookies.clear()
                    stale_tab.cookies.set(REFRESH_COOKIE, first, path="/api/auth")
                    assert (
                        await stale_tab.post(
                            "/api/auth/logout", headers={**origin_header, **unrelated}
                        )
                    ).status_code == 401
                    assert (
                        await stale_tab.post(
                            "/api/auth/logout", headers={**origin_header, **access}
                        )
                    ).status_code == 204
                    assert (
                        await stale_tab.get("/api/auth/me", headers=unrelated)
                    ).status_code == 200
                assert (
                    await client.get("/api/auth/me", headers=access)
                ).status_code == 401
                refreshed_access = {
                    "Authorization": f"Bearer {rotated.json()['access_token']}"
                }
                assert (
                    await client.get("/api/auth/me", headers=refreshed_access)
                ).status_code == 401
                assert (
                    await client.post("/api/auth/refresh", headers=origin_header)
                ).status_code == 401
            await transaction.rollback()
