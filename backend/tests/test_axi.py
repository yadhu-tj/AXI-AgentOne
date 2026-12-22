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


@pytest.mark.asyncio
@pytest.mark.postgres
@pytest.mark.parametrize("interrupted", [False, True])
async def test_phase114_connected_workflows(monkeypatch, interrupted):
    """Exercise chat, proposal, confirmation and board with no external providers."""
    from datetime import timedelta
    from pathlib import Path
    from uuid import UUID

    from sqlalchemy import func, select, text

    from app.core.calendar import IST
    from app.modules.capacity.service import week_start
    from app.modules.models import (
        AuditLog,
        Employee,
        PendingAction,
        Task,
        TaskAssignmentHistory,
    )

    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL")
    day = week_start(datetime.now(IST).date()) + timedelta(days=2)
    date = str(day)

    class Offline:
        def __init__(self):
            self.steps = []
            self.results = []

        async def complete(self, messages, tools):
            assert len(tools) == 8
            if messages[-1]["role"] == "tool":
                result = json.loads(messages[-1]["content"])
                assert "error" not in result, result
                self.results.append(result)
            step = self.steps.pop(0)
            if isinstance(step, str):
                return ProviderTurn(content=step)
            name, args = step
            return ProviderTurn.model_validate(
                {
                    "tool_calls": [
                        {
                            "id": str(uuid4()),
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ]
                }
            )

    tick = 0
    monkeypatch.setattr("app.modules.axi.service.monotonic", lambda: tick)
    provider = Offline()
    settings = Settings(
        database_url=url,
        app_environment="test",
        auth_signing_key=KEY,
        axi_enabled=True,
        axi_voice_enabled=False,
        axi_voice_confirmation_enabled=False,
        llm_provider="groq",
        groq_api_key=None,
        sarvam_api_key=None,
        axi_turns_per_minute=4,
        axi_groq_calls_per_minute=12,
    )
    app = create_app(settings, text_provider=provider)
    db = app.state.database
    async with (
        app.router.lifespan_context(app),
        db.engine.connect() as conn,
        conn.begin() as tx,
    ):
        db.sessions = db.reporting_sessions = async_sessionmaker(
            conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        user, sid = uuid4(), uuid4()
        now = datetime.now(UTC)
        async with db.sessions.begin() as session:
            session.add(
                User(
                    id=user,
                    email="workflow@example.invalid",
                    password_hash="fixture",
                    role="ADMIN",
                )
            )
            await session.flush()
            session.add(
                AuthSession(
                    id=sid,
                    user_id=user,
                    refresh_token_hash="fixture",
                    created_at=now,
                    last_used_at=now,
                    expires_at=now + SESSION_LIFETIME,
                )
            )
            fixture = (
                Path(__file__)
                .with_name("axi_phase11.sql")
                .read_text()
                .replace("2026-12-09", date)
            )
            for sql in fixture.strip().removesuffix(";").split(";"):
                await session.execute(text(sql))
            task = await session.scalar(
                select(Task).where(
                    Task.title == "Document subscription upgrade edge cases"
                )
            )
            asha = await session.scalar(
                select(Employee.id).where(Employee.full_name == "Asha Menon")
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://test.example.invalid",
            headers={"Authorization": f"Bearer {issue_access(KEY, user, sid, now)}"},
        ) as client:
            chat = (await client.post("/api/axi/sessions", json={})).json()["id"]
            path = f"/api/axi/sessions/{chat}/messages"
            seq = 0

            async def ask(prompt, *steps):
                nonlocal seq
                provider.steps = list(steps)
                result = await client.post(
                    path,
                    json=dict(
                        content=prompt,
                        expected_sequence=seq,
                        client_request_id=str(uuid4()),
                    ),
                )
                assert result.status_code == 201, result.text
                seq += 2
                assert result.json()["sequence_number"] == seq and not provider.steps
                return result.json()

            if interrupted:
                brief = await ask(
                    "Give me the organization-wide daily briefing.",
                    ("get_report", dict(kind="daily", date=date)),
                    "One late task and one due that day.",
                )
                assert brief["content"].index("Investigate slow") < brief[
                    "content"
                ].index(task.title)
                assert provider.results[-1]["due_today"]["examples"][0]["ref"] == "T2"
                await ask(
                    "Tell me the current owner of the second one.",
                    ("search_tasks", dict(task_ref="T2")),
                    "Unassigned.",
                )
                assert (
                    provider.results[-1]["owner"] is None
                    and provider.results[-1]["title"] == task.title
                )
            else:
                await ask(
                    "Add Don Binoy as a developer.",
                    "Use the workforce screen to add employees.",
                )
                await ask(
                    "Find the tasks scheduled for this date.",
                    (
                        "search_tasks",
                        dict(filters=dict(start=date, end=date, unassigned=True)),
                    ),
                    task.title,
                )
                assert provider.results[-1]["total"] == 1
            await ask(
                "അത് ആർക്കു കൊടുക്കാം?",
                ("evaluate_candidates", dict(task_ref="T1")),
                "Asha Menon has 26 hours left after this.",
            )
            candidates = provider.results[-1]["candidates"]
            assert len(candidates) == 1 and candidates[0]["full_name"] == "Asha Menon"
            assert float(candidates[0]["projected_remaining_hours"]) == 26
            if interrupted:
                await ask(
                    "Show team workload",
                    ("get_workload", dict(week_date=date)),
                    "Here is the team workload.",
                )
                assert provider.results[-1]["total"] == 4
                tick += 61
                await ask(
                    "Check organization totals",
                    ("get_report", dict(kind="organization")),
                    "Four employees.",
                )
                assert provider.results[-1]["active_employee_count"] == 4
            draft = await ask(
                "Enna avalkku assign cheytho",
                ("prepare_assignment", dict(task_ref="T1", employee_ref="E1")),
            )
            action = draft["pending_action"]
            assert (
                action["status"] == "PENDING"
                and action["proposal"]["employee_name"] == "Asha Menon"
            )
            aid = action["id"]

            async def check_board(assigned):
                response = await client.get(f"/api/projects/{task.project_id}/tasks")
                row = next(r for r in response.json() if r["id"] == str(task.id))
                assert row["assigned_employee_id"] == (str(asha) if assigned else None)
                async with db.sessions() as session:
                    assert await session.scalar(
                        select(func.count())
                        .select_from(TaskAssignmentHistory)
                        .where(TaskAssignmentHistory.task_id == task.id)
                    ) == int(assigned)
                    assert (
                        await session.scalar(
                            select(func.count())
                            .select_from(PendingAction)
                            .where(PendingAction.session_id == UUID(chat))
                        )
                        == 1
                    )
                    events = list(
                        await session.scalars(
                            select(AuditLog.action).where(
                                AuditLog.pending_action_id == UUID(aid)
                            )
                        )
                    )
                    assert events.count("PENDING_ACTION_CREATED") == 1
                    assert events.count("TASK_ASSIGNMENT_CHANGED") == int(assigned)
                    assert (await session.get(PendingAction, UUID(aid))).status == (
                        "EXECUTED" if assigned else "PENDING"
                    )

            await check_board(False)
            confirmed = await client.post(f"/api/pending-actions/{aid}/confirm")
            assert confirmed.status_code == 200, confirmed.text
            await check_board(True)
            tick += 61
            await ask(
                "Is Billing Platform at risk?",
                ("search_projects", dict(query="Billing")),
                ("get_project_overview", dict(project_ref="P1")),
                "One task falls after the deadline.",
            )
            risks = provider.results[-1]["risks"]
            assert (
                risks["past_deadline"]["examples"][0]["title"]
                == "Publish billing notes"
            )
            assert risks["unassigned"]["total"] == 2
        await tx.rollback()
