import os
from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.identity.security import SESSION_LIFETIME, issue_access
from app.modules.models import (
    AuditLog,
    AuthSession,
    Department,
    Employee,
    Skill,
    Task,
    User,
)
from app.modules.projects import router as projects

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
                cancellation = await project_status("CANCELLED")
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
