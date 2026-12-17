import asyncio
import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app
from app.modules.axi.provider import GROQ_ENDPOINT, GroqProvider, ProviderTurn
from app.modules.identity.security import SESSION_LIFETIME, issue_access
from app.modules.models import AuthSession, User

KEY = "k" * 48


class FakeProvider:
    def __init__(self):
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0
        self.tool_name = "get_report"

    async def complete(self, messages, tools):
        self.calls += 1
        assert {item["function"]["name"] for item in tools} == {
            "get_report",
            "search_tasks",
            "search_projects",
            "search_employees",
            "get_project_overview",
            "get_workload",
            "evaluate_candidates",
            "prepare_assignment",
        }
        if messages[-1]["role"] == "tool":
            assert json.loads(messages[-1]["content"])["employee_count"] == 0
            return ProviderTurn(content="There are no employees in this snapshot.")
        self.entered.set()
        await self.release.wait()
        return ProviderTurn.model_validate(
            {
                "tool_calls": [
                    {
                        "id": "fixture",
                        "function": {
                            "name": self.tool_name,
                            "arguments": '{"kind":"organization"}',
                        },
                    }
                ],
            }
        )


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_text_agent_reads_reports_and_enforces_session_boundaries():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    provider = FakeProvider()
    app = create_app(
        Settings(
            database_url=url,
            app_environment="test",
            auth_signing_key=KEY,
            axi_enabled=True,
        ),
        text_provider=provider,
    )
    database = app.state.database
    async with (
        app.router.lifespan_context(app),
        database.engine.connect() as connection,
    ):
        async with connection.begin() as transaction:
            database.sessions = database.reporting_sessions = async_sessionmaker(
                connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )
            headers = []
            async with database.sessions.begin() as session:
                now = datetime.now(UTC)
                for index, role in enumerate(("ADMIN", "ADMIN", "EMPLOYEE")):
                    user_id, session_id = uuid4(), uuid4()
                    session.add(
                        User(
                            id=user_id,
                            email=f"axi-{index}@example.invalid",
                            password_hash="fixture",
                            role=role,
                        )
                    )
                    await session.flush()
                    session.add(
                        AuthSession(
                            id=session_id,
                            user_id=user_id,
                            refresh_token_hash="fixture",
                            created_at=now,
                            last_used_at=now,
                            expires_at=now + SESSION_LIFETIME,
                        )
                    )
                    headers.append(
                        {
                            "Authorization": f"Bearer {issue_access(KEY, user_id, session_id, now)}"
                        }
                    )
            admin, other, employee = headers
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="https://test.example.invalid",
            ) as client:
                base = "/api/axi"
                assert (
                    await client.post(f"{base}/sessions", headers=employee, json={})
                ).status_code == 403
                created = await client.post(
                    f"{base}/sessions", headers=admin, json={"title": "Overview"}
                )
                assert created.status_code == 201
                session_url = f"{base}/sessions/{created.json()['id']}"
                url_messages = f"{session_url}/messages"
                assert (
                    await client.get(url_messages, headers=other)
                ).status_code == 404
                body = {"content": "How many employees are there?"}
                task = asyncio.create_task(
                    client.post(url_messages, headers=admin, json=body)
                )
                try:
                    await asyncio.wait_for(provider.entered.wait(), 10)
                    assert (
                        await client.post(url_messages, headers=admin, json=body)
                    ).status_code == 409
                finally:
                    provider.release.set()
                answer = await asyncio.wait_for(task, 10)
                assert answer.status_code == 201
                assert answer.json()["role"] == "ASSISTANT"
                history = (await client.get(url_messages, headers=admin)).json()
                assert [item["sequence_number"] for item in history] == [1, 2]
                assert [item["role"] for item in history] == ["USER", "ASSISTANT"]

                provider.tool_name = "assign_task"
                blocked = await client.post(url_messages, headers=admin, json=body)
                assert blocked.status_code == 502
                assert blocked.json()["error"]["code"] == "AXI_TOOL_NOT_ALLOWED"
                assert (await client.get(url_messages, headers=admin)).json() == history
                assert (
                    await client.put(
                        f"{base}/settings", headers=admin, json={"enabled": False}
                    )
                ).status_code == 200
                calls = provider.calls
                assert (
                    await client.post(url_messages, headers=admin, json=body)
                ).status_code == 503
                assert provider.calls == calls
                assert (
                    await client.put(
                        f"{base}/settings", headers=admin, json={"enabled": True}
                    )
                ).status_code == 200
                assert (
                    await client.post(f"{session_url}/close", headers=admin)
                ).status_code == 200
                assert (
                    await client.post(url_messages, headers=admin, json=body)
                ).status_code == 409
            await transaction.rollback()


@pytest.mark.asyncio
async def test_groq_adapter_validates_contract_and_applies_cooldown():
    responses = iter(
        [
            httpx.Response(
                200, json={"choices": [{"message": {"content": "Fixture answer"}}]}
            ),
            httpx.Response(429, headers={"Retry-After": "10"}),
        ]
    )

    def respond(request):
        assert str(request.url) == GROQ_ENDPOINT
        assert request.headers["authorization"] == "Bearer fixture-key"
        payload = json.loads(request.content)
        assert payload["parallel_tool_calls"] is False
        assert payload["max_completion_tokens"] == 800
        return next(responses)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        provider = GroqProvider(client, "fixture-key", "fixture-model")
        assert (await provider.complete([], [])).content == "Fixture answer"
        with pytest.raises(AppError) as failure:
            await provider.complete([], [])
        assert failure.value.status_code == 429
        with pytest.raises(AppError) as cooldown:
            await provider.complete([], [])
        assert cooldown.value.code == "AXI_PROVIDER_COOLDOWN"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("timed_out", "expected"),
    [
        (True, "AXI_PROVIDER_TIMEOUT"),
        (False, "AXI_PROVIDER_RESPONSE_INVALID"),
    ],
)
async def test_groq_adapter_sanitizes_provider_failures(timed_out, expected):
    def respond(request):
        if timed_out:
            raise httpx.ReadTimeout("Provider internals", request=request)
        return httpx.Response(200, json={"choices": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        provider = GroqProvider(client, "fixture-key", "fixture-model")
        with pytest.raises(AppError) as failure:
            await provider.complete([], [])
        assert failure.value.code == expected
