import asyncio
import json
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.core.database import Database
from app.main import create_app
from app.modules.axi.provider import FunctionCall, ProviderTurn, ToolCall
from app.modules.capacity.service import week_start
from app.modules.identity.security import SESSION_LIFETIME, issue_access
from app.modules.leave import router as leave_module
from app.modules.models import (
    AuditLog,
    AuthSession,
    Department,
    Employee,
    LeaveRequest,
    Project,
    ProjectMember,
    Skill,
    Task,
    TaskAssignmentHistory,
    TaskRequiredSkill,
    TimeLog,
    User,
)
from app.modules.projects import router as projects
from app.modules.tasks import router as tasks_module
from app.modules.time_tracking import router as time_module
from app.modules.time_tracking.router import IST

KEY = "x" * 48
DAY = date(2026, 12, 1)


async def seed_actors(database):
    actors = {}
    async with database.sessions.begin() as session:
        department = Department(name="Projects Test")
        skill = Skill(name="Projects Test Skill")
        session.add_all([department, skill])
        await session.flush()
        for name, role in (
            ("admin", "ADMIN"),
            ("lead", "TEAM_LEAD"),
            ("other_lead", "TEAM_LEAD"),
            ("employee", "EMPLOYEE"),
        ):
            user = User(
                id=uuid4(),
                email=f"{name}@example.invalid",
                password_hash="fixture",
                role=role,
            )
            session.add(user)
            await session.flush()
            now = datetime.now(UTC)
            auth_session = AuthSession(
                id=uuid4(),
                user_id=user.id,
                refresh_token_hash="fixture",
                created_at=now,
                expires_at=now + SESSION_LIFETIME,
                last_used_at=now,
            )
            session.add(auth_session)
            employee_id = None
            if name != "admin":
                employee_id = uuid4()
                session.add(
                    Employee(
                        id=employee_id,
                        user_id=user.id,
                        employee_code=f"TEST-{name}",
                        full_name=name,
                        department_id=department.id,
                        designation="Engineer",
                        weekly_capacity_hours=Decimal("40"),
                        joining_date=DAY,
                    )
                )
            token = issue_access(KEY, user.id, auth_session.id, now)
            actors[name] = ({"Authorization": f"Bearer {token}"}, employee_id)
        return actors, skill.id


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_reports_totals_periods_and_role_boundaries():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    app = create_app(
        Settings(database_url=url, app_environment="test", auth_signing_key=KEY)
    )
    database = app.state.database
    monday = week_start(datetime.now(IST).date()) - timedelta(days=7)
    tuesday = monday + timedelta(days=1)
    period = {"start_date": monday.isoformat(), "end_date": tuesday.isoformat()}
    async with database.reporting_sessions.begin() as session:
        assert (
            await session.scalar(text("SHOW transaction_isolation"))
            == "repeatable read"
        )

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
            actors, _ = await seed_actors(database)
            admin, _ = actors["admin"]
            lead, lead_id = actors["lead"]
            other, other_id = actors["other_lead"]
            employee, employee_id = actors["employee"]
            assert lead_id and other_id and employee_id
            async with database.sessions.begin() as session:
                admin_id = await session.scalar(
                    select(User.id).where(User.role == "ADMIN")
                )
                assert admin_id is not None
                owned = Project(
                    id=uuid4(),
                    project_code="REPORT-1",
                    name="Led project",
                    status="ACTIVE",
                    lead_employee_id=lead_id,
                    start_date=monday,
                    due_date=tuesday,
                    created_by=admin_id,
                )
                private = Project(
                    id=uuid4(),
                    project_code="REPORT-2",
                    name="Private project",
                    status="ACTIVE",
                    lead_employee_id=other_id,
                    start_date=monday,
                    due_date=tuesday,
                    created_by=admin_id,
                )
                empty = Project(
                    id=uuid4(),
                    project_code="REPORT-3",
                    name="Empty project",
                    status="PLANNED",
                    lead_employee_id=lead_id,
                    start_date=monday,
                    due_date=tuesday,
                    created_by=admin_id,
                )
                session.add_all([owned, private, empty])
                await session.flush()
                now = datetime.now(UTC)
                session.add_all(
                    ProjectMember(
                        project_id=project_id,
                        employee_id=member_id,
                        added_by=admin_id,
                        is_active=True,
                        joined_at=now,
                    )
                    for project_id, member_id in (
                        (owned.id, lead_id),
                        (owned.id, employee_id),
                        (private.id, other_id),
                        (private.id, employee_id),
                        (empty.id, lead_id),
                    )
                )
                tasks = [
                    Task(
                        id=uuid4(),
                        project_id=project_id,
                        assigned_employee_id=worker,
                        title=f"Task {index}",
                        task_code=f"REPORT-{index}",
                        status=status,
                        priority="HIGH",
                        due_date=tuesday,
                        estimated_hours=Decimal(hours),
                        completed_at=now if status == "DONE" else None,
                        created_by=admin_id,
                    )
                    for index, (project_id, worker, status, hours) in enumerate(
                        (
                            (owned.id, employee_id, "DONE", 6),
                            (owned.id, lead_id, "TO_DO", 18),
                            (owned.id, employee_id, "CANCELLED", 80),
                            (private.id, employee_id, "TO_DO", 8),
                        )
                    )
                ]
                session.add_all(tasks)
                await session.flush()
                session.add_all(
                    [
                        TimeLog(
                            task_id=tasks[0].id,
                            employee_id=employee_id,
                            work_date=monday,
                            hours=Decimal(4),
                        ),
                        TimeLog(
                            task_id=tasks[0].id,
                            employee_id=lead_id,
                            work_date=monday,
                            hours=Decimal(2),
                        ),
                        TimeLog(
                            task_id=tasks[3].id,
                            employee_id=employee_id,
                            work_date=tuesday,
                            hours=Decimal(3),
                        ),
                        TimeLog(
                            task_id=tasks[3].id,
                            employee_id=employee_id,
                            work_date=tuesday + timedelta(days=1),
                            hours=Decimal(1),
                        ),
                        LeaveRequest(
                            employee_id=employee_id,
                            leave_type="SICK",
                            status="APPROVED",
                            start_date=monday - timedelta(days=3),
                            end_date=monday,
                            day_fraction=Decimal(1),
                        ),
                        LeaveRequest(
                            employee_id=other_id,
                            leave_type="CASUAL",
                            status="PENDING",
                            start_date=tuesday,
                            end_date=tuesday,
                            day_fraction=Decimal("0.5"),
                        ),
                    ]
                )
                inactive_capacity = await session.get(Employee, other_id)
                inactive_capacity.weekly_buffer_hours = Decimal(40)

            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="https://test.example.invalid",
            ) as client:

                async def report(path, headers, **params):
                    response = await client.get(
                        f"/api/reports/{path}", headers=headers, params=params
                    )
                    assert response.status_code == 200, response.text
                    return response.json()

                project = await report(f"projects/{owned.id}", lead)
                assert project["totals"]["overdue_count"] == 1
                assert Decimal(project["totals"]["completion_ratio"]) == Decimal("0.5")
                assert Decimal(project["totals"]["effort_completion_ratio"]) == Decimal(
                    "0.25"
                )
                assert Decimal(project["actual_hours"]) == 6
                own_project = await report(f"projects/{owned.id}", employee)
                assert Decimal(own_project["totals"]["estimated_hours"]) == 6
                assert Decimal(own_project["actual_hours"]) == 4
                assert (
                    await client.get(
                        f"/api/reports/projects/{private.id}", headers=lead
                    )
                ).status_code == 404
                assert (await report(f"projects/{empty.id}", admin))["totals"][
                    "completion_ratio"
                ] is None

                workload = await report(
                    f"workload/{employee_id}", lead, week_of=tuesday
                )
                assert Decimal(workload["capacity"]["allocated_hours"]) == 14
                assert Decimal(workload["capacity"]["assignable_hours"]) == 32
                assert Decimal(workload["utilization"]) == Decimal(14) / 32
                assert Decimal(workload["actual_hours"]) == 8
                assert (await report(f"workload/{other_id}", other, week_of=tuesday))[
                    "utilization"
                ] is None
                assert (
                    await client.get(
                        f"/api/reports/workload/{other_id}",
                        headers=employee,
                        params={"week_of": tuesday},
                    )
                ).status_code == 404

                task_report = await report("tasks", lead, limit=1, **period)
                overdue = await report("tasks", lead, overdue_only="true", **period)
                assert [row["id"] for row in overdue["entries"]] == [str(tasks[1].id)]
                assert len(task_report["entries"]) == 1
                assert sum(task_report["totals"]["status_counts"].values()) == 3
                own_tasks = await report("tasks", employee, **period)
                assert {task["id"] for task in own_tasks["entries"]} == {
                    str(tasks[i].id) for i in (0, 2, 3)
                }
                own_leave = await report("leave", employee, **period)
                assert Decimal(own_leave["totals"]["APPROVED"]["workdays"]) == 1
                assert own_leave["totals"]["PENDING"]["requests"] == 0
                admin_leave = await report("leave", admin, **period)
                assert Decimal(admin_leave["totals"]["PENDING"]["workdays"]) == Decimal(
                    "0.5"
                )
                assert (
                    await client.get(
                        "/api/reports/leave",
                        headers=lead,
                        params={**period, "employee_id": employee_id},
                    )
                ).status_code == 404

                filtered = await report(
                    "time",
                    admin,
                    **period,
                    employee_id=employee_id,
                    project_id=owned.id,
                )
                assert filtered["log_count"] == 1
                assert Decimal(filtered["actual_hours"]) == 4
                assert Decimal(filtered["estimated_due_hours"]) == 6
                assert (
                    await client.get(
                        "/api/reports/time",
                        headers=lead,
                        params={**period, "employee_id": employee_id},
                    )
                ).status_code == 403
                time = await report("time", employee, **period, offset=2)
                assert Decimal(time["actual_hours"]) == 7 and time["days"] == []
                assert Decimal(time["estimated_due_hours"]) == 14
                assert Decimal(time["variance_hours"]) == -7
                organization = await report("organization", admin)
                assert organization["active_employee_count"] == 3
                assert organization["project_status_counts"]["ACTIVE"] == 2
                assert (
                    await client.get("/api/reports/organization", headers=lead)
                ).status_code == 403
                assert (
                    await client.get(
                        "/api/reports/time",
                        headers=admin,
                        params={
                            "start_date": tuesday,
                            "end_date": monday,
                        },
                    )
                ).status_code == 422

                async with database.sessions.begin() as session:
                    other_profile = await session.get(Employee, other_id)
                    other_profile.full_name = "employee"

                dates = {"start": str(monday), "end": str(tuesday)}
                calls = [
                    ("get_report", {"kind": "organization"}),
                    ("search_projects", {"query": "report-1"}),
                    ("search_employees", {"query": "test-employee"}),
                    ("get_project_overview", {"project_ref": "P1"}),
                    ("get_workload", {"employee_ref": "E1", "week_date": str(tuesday)}),
                    (
                        "search_tasks",
                        {"project_ref": "P1", "filters": {**dates, "overdue": True}},
                    ),
                    ("get_report", {"kind": "leave", **dates, "employee_ref": "E1"}),
                    (
                        "get_report",
                        {
                            "kind": "time",
                            **dates,
                            "employee_ref": "E1",
                            "project_ref": "P1",
                        },
                    ),
                    ("get_report", {"kind": "daily", "date": str(tuesday)}),
                    (
                        "get_report",
                        {"kind": "time", "start": str(tuesday), "end": str(monday)},
                    ),
                ]

                class ReportProvider:
                    async def complete(self, messages, tools):
                        assert len(tools) == 8
                        outputs = [
                            json.loads(message["content"])
                            for message in messages
                            if message["role"] == "tool"
                        ]
                        if not outputs:
                            return ProviderTurn(
                                tool_calls=[
                                    ToolCall(
                                        id=f"report-{index}",
                                        function=FunctionCall(
                                            name=name,
                                            arguments=json.dumps(arguments),
                                        ),
                                    )
                                    for index, (name, arguments) in enumerate(calls)
                                ]
                            )
                        (
                            overview,
                            projects,
                            people,
                            project,
                            workload,
                            task,
                            leave,
                            time,
                            daily,
                            invalid,
                        ) = outputs
                        assert overview["active_employee_count"] == 3
                        assert projects["matches"][0]["ref"] == "P1"
                        assert people["matches"][0]["ref"] == "E1"
                        assert "risks" in project
                        assert str(owned.id) not in json.dumps(outputs)
                        assert Decimal(workload["capacity"]["allocated_hours"]) == 14
                        assert [row["task_code"] for row in task["matches"]] == [
                            tasks[1].task_code
                        ]
                        assert Decimal(leave["totals"]["APPROVED"]["workdays"]) == 1
                        assert Decimal(time["actual_hours"]) == 4
                        assert daily["as_of"] == str(tuesday)
                        assert invalid["error"] == "INVALID_TOOL_ARGUMENTS"
                        return ProviderTurn(
                            content="All six reports returned the expected results."
                        )

                app.state.settings.axi_enabled = True
                app.state.axi.provider = ReportProvider()
                chat = await client.post("/api/axi/sessions", headers=admin, json={})
                assert chat.status_code == 201
                answer = await client.post(
                    f"/api/axi/sessions/{chat.json()['id']}/messages",
                    headers=admin,
                    json={"content": "Compare the report data."},
                )
                assert answer.status_code == 201, answer.text
                assert (
                    answer.json()["content"]
                    == "All six reports returned the expected results."
                )
            await transaction.rollback()


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_concurrent_assignment_override_and_time_logs():
    runtime_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get("TEST_MIGRATION_DATABASE_URL") or os.environ.get(
        "MIGRATION_DATABASE_URL"
    )
    if not runtime_url or not migrator_url:
        pytest.skip(
            "Set the runtime and migration URLs for the PostgreSQL test database"
        )
    from sqlalchemy.engine import make_url

    runtime_target = make_url(runtime_url)
    migration_target = make_url(migrator_url)
    assert (runtime_target.host, runtime_target.port, runtime_target.database) == (
        migration_target.host,
        migration_target.port,
        migration_target.database,
    ), "Concurrent test fixtures require the migration URL for the test database"
    app = create_app(
        Settings(database_url=runtime_url, app_environment="test", auth_signing_key=KEY)
    )
    database = app.state.database
    cleanup = Database(Settings(database_url=migrator_url, app_environment="test"))
    today = datetime.now(IST).date()
    marker = uuid4().hex[:10]
    user_ids = [uuid4(), uuid4(), uuid4()]
    employee_ids = [uuid4(), uuid4()]
    project_ids = [uuid4(), uuid4()]
    task_ids = [uuid4(), uuid4()]
    department_id, skill_id = uuid4(), uuid4()
    try:
        async with database.sessions.begin() as session:
            session.add_all(
                [
                    Department(id=department_id, name=f"Concurrent {marker}"),
                    Skill(id=skill_id, name=f"Required {marker}"),
                    *[
                        User(
                            id=user_id,
                            role=role,
                            email=f"{index}-{marker}@example.invalid",
                            password_hash="fixture",
                        )
                        for index, (user_id, role) in enumerate(
                            zip(
                                user_ids,
                                ("ADMIN", "TEAM_LEAD", "EMPLOYEE"),
                                strict=True,
                            )
                        )
                    ],
                ]
            )
            await session.flush()
            now = datetime.now(UTC)
            headers = []
            for user_id in user_ids:
                auth = AuthSession(
                    id=uuid4(),
                    user_id=user_id,
                    refresh_token_hash="fixture",
                    created_at=now,
                    expires_at=now + SESSION_LIFETIME,
                    last_used_at=now,
                )
                session.add(auth)
                headers.append(
                    {
                        "Authorization": f"Bearer {issue_access(KEY, user_id, auth.id, now)}"
                    }
                )
            for index, employee_id in enumerate(employee_ids):
                session.add(
                    Employee(
                        id=employee_id,
                        user_id=user_ids[index + 1],
                        employee_code=f"CC-{marker}-{index}",
                        full_name=f"Fixture {index}",
                        designation="Engineer",
                        weekly_capacity_hours=Decimal(40),
                        department_id=department_id,
                        joining_date=today,
                    )
                )
            await session.flush()
            for index, project_id in enumerate(project_ids):
                session.add(
                    Project(
                        id=project_id,
                        project_code=f"CC-{marker}-{index}",
                        name="Concurrent project",
                        lead_employee_id=employee_ids[0],
                        status="ACTIVE",
                        start_date=today,
                        due_date=today,
                        created_by=user_ids[0],
                    )
                )
            await session.flush()
            for index, (project_id, task_id) in enumerate(
                zip(project_ids, task_ids, strict=True)
            ):
                session.add(
                    Task(
                        id=task_id,
                        task_code=f"CC-{marker}-{index}",
                        title="Concurrent task",
                        project_id=project_id,
                        created_by=user_ids[0],
                        priority="HIGH",
                        estimated_hours=Decimal(25),
                        due_date=today,
                        status="TO_DO",
                    )
                )
                session.add_all(
                    ProjectMember(
                        project_id=project_id,
                        employee_id=employee_id,
                        added_by=user_ids[0],
                        joined_at=now,
                        is_active=True,
                    )
                    for employee_id in employee_ids
                )

        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app=app),
                base_url="https://test.example.invalid",
            ) as client,
        ):
            admin, lead, employee = headers
            paths = [
                f"/api/projects/{project_id}/tasks/{task_id}"
                for project_id, task_id in zip(project_ids, task_ids, strict=True)
            ]
            body = {"employee_id": str(employee_ids[1])}
            barrier = asyncio.Barrier(2)
            original_lock = tasks_module.lock_employees

            async def simultaneous_lock(session, ids):
                await asyncio.wait_for(barrier.wait(), timeout=5)
                return await original_lock(session, ids)

            with patch.object(tasks_module, "lock_employees", simultaneous_lock):
                responses = await asyncio.wait_for(
                    asyncio.gather(
                        client.put(f"{paths[0]}/assignment", headers=admin, json=body),
                        client.put(f"{paths[1]}/assignment", headers=lead, json=body),
                    ),
                    timeout=15,
                )
            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = 0 if responses[0].status_code == 200 else 1
            loser = 1 - winner
            recommendation = await client.get(
                f"{paths[loser]}/recommendations", headers=admin
            )
            target = next(
                row
                for row in recommendation.json()
                if row["employee_id"] == body["employee_id"]
            )
            assert target["reasons"] == ["INSUFFICIENT_CAPACITY"]
            edit = {
                "title": "Concurrent task",
                "priority": "HIGH",
                "estimated_hours": "25",
                "due_date": str(today),
                "required_skill_ids": [str(skill_id)],
            }
            assert (
                await client.put(paths[winner], headers=lead, json=edit)
            ).status_code == 409
            assert (
                await client.put(
                    paths[winner],
                    headers=lead,
                    json={**edit, "override_reason": "Training"},
                )
            ).status_code == 200
            original_replace = tasks_module.replace_assignment
            aborts = iter(
                (
                    "DO $$ BEGIN RAISE EXCEPTION 'fixture abort' USING ERRCODE = '40001'; END $$",
                    "DO $$ BEGIN RAISE EXCEPTION 'fixture abort' USING ERRCODE = '40P01'; END $$",
                )
            )
            attempts = 0

            async def abort_first_attempts(session, *args):
                nonlocal attempts
                attempts += 1
                await original_replace(session, *args)
                await session.flush()
                abort = next(aborts, None)
                if abort is not None:
                    await session.execute(text(abort))

            with patch.object(tasks_module, "replace_assignment", abort_first_attempts):
                override = await client.put(
                    f"{paths[loser]}/assignment",
                    headers=admin,
                    json={**body, "override_reason": "Approved urgent cover"},
                )
            assert override.status_code == 200
            assert attempts == 3
            hours = {"work_date": str(today), "hours": "13"}
            barrier = asyncio.Barrier(2)
            with patch.object(time_module, "lock_employees", simultaneous_lock):
                time_results = await asyncio.wait_for(
                    asyncio.gather(
                        client.post(
                            f"{paths[winner]}/time-logs", headers=employee, json=hours
                        ),
                        client.post(
                            f"{paths[loser]}/time-logs",
                            headers=admin,
                            json={
                                **hours,
                                **body,
                                "correction_reason": "Submitted timesheet",
                            },
                        ),
                    ),
                    timeout=15,
                )
            assert sorted(result.status_code for result in time_results) == [201, 409]
            log_index = 0 if time_results[0].status_code == 201 else 1
            log_path = paths[(winner, loser)[log_index]]
            entry, capped = time_results[log_index], time_results[1 - log_index]
            assert capped.status_code == 409
            assert capped.json()["error"]["code"] == "DAILY_HOURS_EXCEEDED"
            future = await client.post(
                f"{paths[loser]}/time-logs",
                headers=employee,
                json={**hours, "work_date": str(today + timedelta(days=1))},
            )
            assert future.status_code == 422
            cleared = await client.put(
                f"{paths[winner]}/assignment", headers=lead, json={"employee_id": None}
            )
            assert cleared.status_code == 200
            logs = await client.get("/api/time-logs", headers=employee)
            assert Decimal(logs.json()["total_hours"]) == 13
            assert logs.json()["entries"][0]["id"] == entry.json()["id"]
            page = await client.get(
                f"{log_path}/time-logs", headers=lead, params={"offset": 1}
            )
            assert (
                page.json()["entries"] == []
                and Decimal(page.json()["total_hours"]) == 13
            )
            corrected = await client.put(
                f"{log_path}/time-logs/{entry.json()['id']}",
                headers=lead,
                json={
                    **hours,
                    "hours": "12",
                    "correction_reason": "Corrected timesheet",
                },
            )
            assert corrected.status_code == 200
            async with database.sessions() as session:
                history = await session.scalar(
                    select(TaskAssignmentHistory).where(
                        TaskAssignmentHistory.task_id == task_ids[winner]
                    )
                )
                assert history.unassigned_at is not None
                audit = await session.scalar(
                    select(AuditLog).where(
                        AuditLog.request_id == UUID(override.headers["X-Request-ID"])
                    )
                )
                assert audit.new_values["override"]["reason"] == "Approved urgent cover"
                assert (
                    len(
                        list(
                            await session.scalars(
                                select(TaskAssignmentHistory.id).where(
                                    TaskAssignmentHistory.task_id == task_ids[loser]
                                )
                            )
                        )
                    )
                    == 1
                )

            next_monday = week_start(today) + timedelta(days=7)
            async with database.sessions.begin() as session:
                task = await session.get(Task, task_ids[winner])
                task.due_date = next_monday
                task.estimated_hours = Decimal(37)
                await session.execute(
                    delete(TaskRequiredSkill).where(
                        TaskRequiredSkill.task_id == task.id
                    )
                )
            leave = await client.post(
                "/api/leave-requests",
                headers=employee,
                json={
                    "leave_type": "CASUAL",
                    "start_date": str(next_monday),
                    "end_date": str(next_monday),
                },
            )
            assert leave.status_code == 201
            barrier = asyncio.Barrier(2)
            with (
                patch.object(tasks_module, "lock_employees", simultaneous_lock),
                patch.object(leave_module, "lock_employees", simultaneous_lock),
            ):
                assigned, approved = await asyncio.wait_for(
                    asyncio.gather(
                        client.put(
                            f"{paths[winner]}/assignment", headers=lead, json=body
                        ),
                        client.put(
                            f"/api/leave-requests/{leave.json()['id']}/status",
                            headers=admin,
                            json={"status": "APPROVED"},
                        ),
                    ),
                    timeout=15,
                )
            assert sorted((assigned.status_code, approved.status_code)) == [200, 409]
            conflict = approved if assigned.status_code == 200 else assigned
            expected = (
                "LEAVE_OVERLOAD_CONFIRMATION_REQUIRED"
                if assigned.status_code == 200
                else "EMPLOYEE_INELIGIBLE"
            )
            assert conflict.json()["error"]["code"] == expected
    finally:
        await database.engine.dispose()
        try:
            async with cleanup.sessions.begin() as session:
                for model, column, ids in (
                    (AuditLog, AuditLog.actor_user_id, user_ids),
                    (TimeLog, TimeLog.task_id, task_ids),
                    (TaskAssignmentHistory, TaskAssignmentHistory.task_id, task_ids),
                    (LeaveRequest, LeaveRequest.employee_id, employee_ids),
                    (Task, Task.id, task_ids),
                    (ProjectMember, ProjectMember.project_id, project_ids),
                    (Project, Project.id, project_ids),
                    (Employee, Employee.id, employee_ids),
                    (AuthSession, AuthSession.user_id, user_ids),
                    (User, User.id, user_ids),
                    (Skill, Skill.id, [skill_id]),
                    (Department, Department.id, [department_id]),
                ):
                    await session.execute(delete(model).where(column.in_(ids)))
        finally:
            await cleanup.engine.dispose()


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_project_scope_lifecycle_and_task_cancellation():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    app = create_app(
        Settings(database_url=url, app_environment="test", auth_signing_key=KEY)
    )
    database = app.state.database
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
            actors, skill_id = await seed_actors(database)
            admin, _ = actors["admin"]
            lead, lead_id = actors["lead"]
            other_lead, other_id = actors["other_lead"]
            employee, employee_id = actors["employee"]

            async with AsyncClient(
                transport=ASGITransport(app=app, raise_app_exceptions=False),
                base_url="https://test.example.invalid",
            ) as client:
                project_fields = {
                    "name": "Project test",
                    "start_date": str(DAY),
                    "due_date": str(DAY),
                }
                creation = {**project_fields, "lead_employee_id": str(lead_id)}
                assert (
                    await client.post("/api/projects", headers=lead, json=creation)
                ).status_code == 403
                created = await client.post(
                    "/api/projects", headers=admin, json=creation
                )
                assert created.status_code == 201, created.text
                project_id = created.json()["id"]
                project = f"/api/projects/{project_id}"
                tasks = f"{project}/tasks"
                assert created.json()["status"] == "PLANNED"
                assert (await client.get(project, headers=employee)).status_code == 404
                assert (
                    await client.delete(f"{project}/members/{lead_id}", headers=lead)
                ).status_code == 409
                options = f"{project}/member-options"
                assert (
                    await client.get(options, headers=lead, params={"q": "other_lead"})
                ).json() == []
                assert (
                    await client.put(f"{project}/members/{other_id}", headers=lead)
                ).status_code == 200
                assert (
                    await client.put(project, headers=other_lead, json=project_fields)
                ).status_code == 403
                assert (
                    await client.put(
                        f"{project}/members/{employee_id}", headers=other_lead
                    )
                ).status_code == 403
                assert (
                    await client.put(f"{project}/members/{employee_id}", headers=lead)
                ).status_code == 200
                assert (await client.get(project, headers=employee)).status_code == 200
                assert (
                    await client.get(f"{project}/members", headers=employee)
                ).status_code == 403
                allowed = await client.get(
                    options, headers=lead, params={"q": "employee"}
                )
                assert allowed.status_code == 200
                assert [row["employee_id"] for row in allowed.json()] == [
                    str(employee_id)
                ]
                assert (
                    await client.get(options, headers=employee, params={"q": "lead"})
                ).status_code == 403

                body = {
                    "title": "Task test",
                    "priority": "HIGH",
                    "estimated_hours": "1.25",
                    "due_date": str(DAY),
                    "required_skill_ids": [str(skill_id)],
                }
                assert (
                    await client.post(tasks, headers=other_lead, json=body)
                ).status_code == 403
                assert (
                    await client.post(
                        tasks,
                        headers=lead,
                        json={
                            **body,
                            "assigned_employee_id": str(employee_id),
                        },
                    )
                ).status_code == 422
                first = await client.post(tasks, headers=lead, json=body)
                assert first.status_code == 201, first.text
                first_id = first.json()["id"]
                first_path = f"{tasks}/{first_id}"
                assert first.json()["required_skill_ids"] == [str(skill_id)]
                assert first.json()["assigned_employee_id"] is None
                second = await client.post(
                    tasks, headers=lead, json={**body, "title": "Unfinished"}
                )
                assert second.status_code == 201
                second_id = second.json()["id"]
                edited = await client.put(
                    f"{tasks}/{second_id}",
                    headers=lead,
                    json={
                        **body,
                        "priority": "URGENT",
                        "required_skill_ids": [],
                    },
                )
                assert edited.status_code == 200
                assert edited.json()["required_skill_ids"] == []
                assert (await client.get(tasks, headers=employee)).json() == []
                assert (
                    await client.get(first_path, headers=other_lead)
                ).status_code == 404

                async def project_status(status):
                    return await client.put(
                        f"{project}/status", headers=lead, json={"status": status}
                    )

                async def task_status(status, headers):
                    return await client.put(
                        f"{first_path}/status", headers=headers, json={"status": status}
                    )

                assert (await project_status("ACTIVE")).status_code == 200
                assert (await project_status("ON_HOLD")).status_code == 200
                assert (
                    await client.post(tasks, headers=lead, json=body)
                ).status_code == 409
                assert (await project_status("ACTIVE")).status_code == 200
                assert (await project_status("COMPLETED")).status_code == 409
                assert (await task_status("IN_PROGRESS", lead)).status_code == 403
                # Seed an assignment to exercise lifecycle permissions before the assignment API exists.
                async with database.sessions.begin() as session:
                    task = await session.get(Task, UUID(first_id))
                    task.assigned_employee_id = employee_id
                assert (
                    await client.delete(
                        f"{project}/members/{employee_id}", headers=lead
                    )
                ).status_code == 409
                assert (await task_status("DONE", lead)).status_code == 409
                assert (await task_status("IN_PROGRESS", employee)).status_code == 200
                assert (await task_status("IN_REVIEW", employee)).status_code == 200
                assert (await task_status("DONE", employee)).status_code == 403
                assert (await task_status("IN_PROGRESS", lead)).status_code == 200
                assert (await task_status("IN_REVIEW", employee)).status_code == 200
                done = await task_status("DONE", lead)
                assert done.status_code == 200 and done.json()["completed_at"]
                assert (await task_status("CANCELLED", lead)).status_code == 409

                stale = await client.put(
                    f"{project}/status",
                    headers=lead,
                    json={"status": "CANCELLED", "expected_cancel_count": 0},
                )
                assert stale.status_code == 409
                assert stale.json()["error"]["code"] == "CANCELLATION_PREVIEW_CHANGED"

                original_audit = projects.audit_project

                def invalid_audit(
                    session, request, actor, row, action, before=None, after=None
                ):
                    session.add(
                        AuditLog(
                            actor_user_id=actor.user_id,
                            action=action,
                            entity_type="project",
                            entity_id=row.id,
                            entity_key="bad-locator",
                            source="MANUAL",
                            request_id=uuid4(),
                        )
                    )

                with patch.object(projects, "audit_project", invalid_audit):
                    assert (await project_status("CANCELLED")).status_code == 500
                assert projects.audit_project is original_audit
                assert (await client.get(project, headers=lead)).json()[
                    "status"
                ] == "ACTIVE"
                assert (await client.get(f"{tasks}/{second_id}", headers=lead)).json()[
                    "status"
                ] == "TO_DO"
                cancellation = await client.put(
                    f"{project}/status",
                    headers=lead,
                    json={"status": "CANCELLED", "expected_cancel_count": 1},
                )
                assert cancellation.status_code == 200
                results = {
                    task["id"]: task["status"]
                    for task in (await client.get(tasks, headers=lead)).json()
                }
                assert results == {first_id: "DONE", second_id: "CANCELLED"}
                assert (await project_status("ACTIVE")).status_code == 409
                request_id = UUID(cancellation.headers["X-Request-ID"])
                async with database.sessions() as session:
                    events = set(
                        await session.scalars(
                            select(AuditLog.action).where(
                                AuditLog.request_id == request_id
                            )
                        )
                    )
                assert events == {"TASK_CANCELLED", "PROJECT_STATUS_CHANGED"}

                next_project = await client.post(
                    "/api/projects", headers=admin, json=creation
                )
                assert next_project.status_code == 201
                next_path = f"/api/projects/{next_project.json()['id']}"
                handover = await client.put(
                    f"{next_path}/lead",
                    headers=admin,
                    json={"lead_employee_id": str(other_id)},
                )
                assert handover.status_code == 200
                assert handover.json()["lead_employee_id"] == str(other_id)
                assert (
                    await client.put(next_path, headers=lead, json=project_fields)
                ).status_code == 403
                assert (
                    await client.get(
                        f"{next_path}/tasks/{first_id}", headers=other_lead
                    )
                ).status_code == 404
                assert (
                    await client.delete(
                        f"{next_path}/members/{lead_id}", headers=other_lead
                    )
                ).status_code == 204
                assert (await client.get(next_path, headers=lead)).status_code == 404
                pending = await client.post(
                    f"{next_path}/tasks", headers=other_lead, json=body
                )
                assert pending.status_code == 201
                individual_cancel = await client.put(
                    f"{next_path}/tasks/{pending.json()['id']}/status",
                    headers=other_lead,
                    json={"status": "CANCELLED"},
                )
                assert individual_cancel.status_code == 200
                for status in ("ACTIVE", "COMPLETED"):
                    response = await client.put(
                        f"{next_path}/status",
                        headers=other_lead,
                        json={"status": status},
                    )
                    assert (
                        response.status_code == 200
                        and response.json()["status"] == status
                    )
            await transaction.rollback()


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_approved_leave_updates_weekly_capacity():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    app = create_app(
        Settings(database_url=url, app_environment="test", auth_signing_key=KEY)
    )
    database = app.state.database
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
            actors, _ = await seed_actors(database)
            admin, _ = actors["admin"]
            lead, lead_id = actors["lead"]
            employee, employee_id = actors["employee"]
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="https://test.example.invalid",
            ) as client:
                capacity = f"/api/workforce/employees/{employee_id}/capacity"
                leave_api = "/api/leave-requests"
                assert (
                    await client.get(capacity, headers=lead, params={"week_of": DAY})
                ).status_code == 404
                project = await client.post(
                    "/api/projects",
                    headers=admin,
                    json={
                        "name": "Capacity",
                        "lead_employee_id": str(lead_id),
                        "start_date": str(DAY),
                        "due_date": str(DAY),
                    },
                )
                assert project.status_code == 201
                project_id = project.json()["id"]
                project_api = f"/api/projects/{project_id}"
                assert (
                    await client.put(
                        f"{project_api}/members/{employee_id}", headers=lead
                    )
                ).status_code == 200
                assert (
                    await client.get(capacity, headers=lead, params={"week_of": DAY})
                ).status_code == 200
                task = await client.post(
                    f"{project_api}/tasks",
                    headers=lead,
                    json={
                        "title": "Allocation",
                        "priority": "MEDIUM",
                        "estimated_hours": "37.25",
                        "due_date": "2026-12-06",
                    },
                )
                assert task.status_code == 201
                async with database.sessions.begin() as session:
                    row = await session.get(Task, UUID(task.json()["id"]))
                    row.assigned_employee_id = employee_id

                request_body = {
                    "leave_type": "CASUAL",
                    "start_date": "2026-12-04",
                    "end_date": "2026-12-07",
                    "reason": "Private fixture reason",
                }
                leave = await client.post(
                    leave_api, headers=employee, json=request_body
                )
                assert leave.status_code == 201
                assert (
                    await client.post(leave_api, headers=employee, json=request_body)
                ).status_code == 409
                status_api = f"{leave_api}/{leave.json()['id']}/status"
                assert (
                    await client.put(
                        status_api, headers=employee, json={"status": "APPROVED"}
                    )
                ).status_code == 403
                assert (await client.get(leave_api, headers=lead)).json() == []
                assert Decimal(
                    (
                        await client.get(
                            capacity,
                            headers=employee,
                            params={
                                "week_of": DAY,
                            },
                        )
                    ).json()["remaining_hours"]
                ) == Decimal("2.75")
                conflict = await client.put(
                    status_api, headers=admin, json={"status": "APPROVED"}
                )
                assert conflict.status_code == 409
                acknowledgement = conflict.json()["error"]["details"][
                    "acknowledged_overload"
                ]
                assert acknowledgement[0]["week_start"] == "2026-11-30"
                assert Decimal(acknowledgement[0]["remaining_hours"]) == Decimal(
                    "-5.25"
                )
                async with database.sessions.begin() as session:
                    assigned = await session.get(Task, UUID(task.json()["id"]))
                    assigned.estimated_hours = Decimal("38.25")
                stale = await client.put(
                    status_api,
                    headers=admin,
                    json={
                        "status": "APPROVED",
                        "acknowledged_overload": acknowledgement,
                    },
                )
                assert stale.status_code == 409
                acknowledgement = stale.json()["error"]["details"][
                    "acknowledged_overload"
                ]
                assert Decimal(acknowledgement[0]["remaining_hours"]) == Decimal(
                    "-6.25"
                )
                approved = await client.put(
                    status_api,
                    headers=admin,
                    json={
                        "status": "APPROVED",
                        "acknowledged_overload": acknowledgement,
                    },
                )
                assert approved.status_code == 200
                for day, remaining in (("2026-12-06", "-6.25"), ("2026-12-07", "32")):
                    snapshot = (
                        await client.get(
                            capacity, headers=employee, params={"week_of": day}
                        )
                    ).json()
                    assert Decimal(snapshot["approved_leave_hours"]) == Decimal(8)
                    assert Decimal(snapshot["remaining_hours"]) == Decimal(remaining)
                assert (
                    await client.put(
                        status_api, headers=employee, json={"status": "CANCELLED"}
                    )
                ).status_code == 403
                cancelled = await client.put(
                    status_api, headers=admin, json={"status": "CANCELLED"}
                )
                assert cancelled.status_code == 200
                assert (
                    Decimal(
                        (
                            await client.get(
                                capacity,
                                headers=employee,
                                params={
                                    "week_of": DAY,
                                },
                            )
                        ).json()["approved_leave_hours"]
                    )
                    == 0
                )
                async with database.sessions() as session:
                    audit = await session.scalar(
                        select(AuditLog).where(
                            AuditLog.request_id
                            == UUID(approved.headers["X-Request-ID"])
                        )
                    )
                    assert audit.new_values["acknowledged_overload"] == acknowledgement
            await transaction.rollback()
