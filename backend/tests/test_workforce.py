import os
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.identity.bootstrap import bootstrap_admin
from app.modules.models import AuditLog, Department, Employee, LeaveRequest
from app.modules.workforce import router as workforce

ORIGIN = "https://erp.example.invalid"
ADMIN_PASSWORD = "fixture-admin-password"
TEMP_PASSWORD = "fixture-temp-password"
NEW_PASSWORD = "fixture-new-password"


async def login(client, email, password):
    result = await client.post(
        "/api/auth/login",
        headers={"Origin": ORIGIN},
        json={"email": email, "password": password},
    )
    assert result.status_code == 200
    return {"Authorization": f"Bearer {result.json()['access_token']}"}


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_workforce_scope_and_atomic_audit(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    app = create_app(
        Settings(
            database_url=url,
            app_environment="test",
            auth_origin=ORIGIN,
            auth_signing_key="x" * 48,
        )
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
            assert await bootstrap_admin(
                database, "admin@example.invalid", ADMIN_PASSWORD
            )
            transport = ASGITransport(app=app, raise_app_exceptions=False)
            async with (
                AsyncClient(transport=transport, base_url=ORIGIN) as admin_client,
                AsyncClient(transport=transport, base_url=ORIGIN) as employee_client,
            ):
                admin = await login(
                    admin_client, "admin@example.invalid", ADMIN_PASSWORD
                )
                admin_id = (
                    await admin_client.get("/api/auth/me", headers=admin)
                ).json()["user_id"]
                result = await admin_client.put(
                    f"/api/accounts/{admin_id}/role",
                    headers=admin,
                    json={"role": "EMPLOYEE"},
                )
                assert result.status_code == 409
                assert result.json()["error"]["code"] == "LAST_ADMIN"
                base = "/api/workforce"
                department = await admin_client.post(
                    f"{base}/departments", headers=admin, json={"name": " Engineering "}
                )
                assert department.status_code == 201
                duplicate = await admin_client.post(
                    f"{base}/departments", headers=admin, json={"name": "engineering"}
                )
                assert duplicate.status_code == 409
                department_id = department.json()["id"]
                payload = {
                    "full_name": "Example Employee",
                    "department_id": department_id,
                    "designation": "Engineer",
                    "weekly_capacity_hours": "40",
                    "weekly_buffer_hours": "5",
                    "joining_date": "2026-11-30",
                }
                employee = await admin_client.post(
                    f"{base}/employees", headers=admin, json=payload
                )
                assert employee.status_code == 201
                other = await admin_client.post(
                    f"{base}/employees", headers=admin, json=payload
                )
                assert other.status_code == 201
                assert employee.json()["employee_code"] != other.json()["employee_code"]
                employee_id = employee.json()["id"]
                employee_path = f"{base}/employees/{employee_id}"
                blocked_department = await admin_client.post(
                    f"{base}/departments/{department_id}/deactivate", headers=admin
                )
                assert blocked_department.status_code == 409
                skill = await admin_client.post(
                    f"{base}/skills", headers=admin, json={"name": "Python"}
                )
                assert skill.status_code == 201
                skill_id = skill.json()["id"]
                skill_edit = await admin_client.put(
                    f"{base}/skills/{skill_id}",
                    headers=admin,
                    json={"name": "Python Backend"},
                )
                assert skill_edit.status_code == 200
                changed = await admin_client.put(
                    f"{employee_path}/skills",
                    headers=admin,
                    json={"skill_ids": [skill_id]},
                )
                assert changed.json() == {"skill_ids": [skill_id]}
                account = await admin_client.post(
                    "/api/accounts",
                    headers=admin,
                    json={
                        "email": "employee@example.invalid",
                        "role": "EMPLOYEE",
                        "temporary_password": TEMP_PASSWORD,
                        "employee_id": employee_id,
                    },
                )
                assert account.status_code == 201
                employee_auth = await login(
                    employee_client, "employee@example.invalid", TEMP_PASSWORD
                )
                assert (
                    await employee_client.get(employee_path, headers=employee_auth)
                ).status_code == 403
                change = await employee_client.post(
                    "/api/auth/change-password",
                    headers=employee_auth,
                    json={
                        "current_password": TEMP_PASSWORD,
                        "new_password": NEW_PASSWORD,
                    },
                )
                assert change.status_code == 204
                assert (
                    await employee_client.get("/api/auth/me", headers=employee_auth)
                ).status_code == 401
                employee_auth = await login(
                    employee_client, "employee@example.invalid", NEW_PASSWORD
                )
                assert (
                    await employee_client.get(employee_path, headers=employee_auth)
                ).status_code == 200
                assert (
                    await employee_client.get(
                        f"{base}/employees/{other.json()['id']}", headers=employee_auth
                    )
                ).status_code == 404
                assert (
                    await employee_client.put(
                        employee_path, headers=employee_auth, json=payload
                    )
                ).status_code == 403
                assert (
                    await employee_client.get(
                        f"{employee_path}/skills", headers=employee_auth
                    )
                ).json() == [{"id": skill_id, "name": "Python Backend"}]

                second_session = await login(
                    employee_client, "employee@example.invalid", NEW_PASSWORD
                )
                logout = await employee_client.post(
                    "/api/auth/logout-all", headers=second_session
                )
                assert logout.status_code == 204
                for credentials in (employee_auth, second_session):
                    assert (
                        await employee_client.get("/api/auth/me", headers=credentials)
                    ).status_code == 401
                employee_auth = await login(
                    employee_client, "employee@example.invalid", NEW_PASSWORD
                )
                reset = await admin_client.post(
                    f"/api/accounts/{account.json()['id']}/reset-password",
                    headers=admin,
                    json={"temporary_password": TEMP_PASSWORD},
                )
                assert reset.status_code == 204
                assert (
                    await employee_client.get("/api/auth/me", headers=employee_auth)
                ).status_code == 401
                employee_auth = await login(
                    employee_client, "employee@example.invalid", TEMP_PASSWORD
                )
                assert (
                    await employee_client.get("/api/auth/me", headers=employee_auth)
                ).json()["must_change_password"]

                original_audit = workforce.record_change

                def fail_audit(session, actor, request_id, **fields):
                    session.add(
                        AuditLog(
                            actor_user_id=actor.user_id,
                            action=fields["action"],
                            entity_type="department",
                            entity_id=fields["entity_id"],
                            entity_key="invalid-second-locator",
                            request_id=request_id,
                            source="MANUAL",
                        )
                    )

                monkeypatch.setattr(workforce, "record_change", fail_audit)
                failed = await admin_client.put(
                    f"{base}/departments/{department_id}",
                    headers=admin,
                    json={"name": "Should Roll Back"},
                )
                assert failed.status_code == 500
                monkeypatch.setattr(workforce, "record_change", original_audit)
                async with database.sessions() as session:
                    assert (
                        await session.scalar(select(Department.name))
                    ) == "Engineering"

                async with database.sessions.begin() as session:
                    leave_id = uuid4()
                    day = date(2026, 11, 30)
                    session.add(
                        LeaveRequest(
                            id=leave_id,
                            employee_id=UUID(employee_id),
                            leave_type="CASUAL",
                            start_date=day,
                            end_date=day,
                            day_fraction=1,
                            status="PENDING",
                        )
                    )
                assert (
                    await admin_client.post(
                        f"{employee_path}/deactivate", headers=admin
                    )
                ).status_code == 409
                async with database.sessions.begin() as session:
                    leave = await session.get(LeaveRequest, leave_id)
                    leave.status = "CANCELLED"
                deactivated = await admin_client.post(
                    f"{employee_path}/deactivate", headers=admin
                )
                assert deactivated.status_code == 200
                assert not deactivated.json()["is_active"]
                assert (
                    await employee_client.get("/api/auth/me", headers=employee_auth)
                ).status_code == 401
                async with database.sessions() as session:
                    events = list(
                        await session.scalars(
                            select(AuditLog).where(
                                AuditLog.request_id
                                == UUID(deactivated.headers["X-Request-ID"])
                            )
                        )
                    )
                    assert {event.action for event in events} == {
                        "ACCOUNT_DEACTIVATED",
                        "EMPLOYEE_DEACTIVATED",
                    }
                    all_events = list(await session.scalars(select(AuditLog)))
                    assert not any(
                        "password_hash" in str(event.new_values)
                        or TEMP_PASSWORD in str(event.new_values)
                        for event in all_events
                    )
                async with database.sessions.begin() as session:
                    page_people = [
                        Employee(
                            employee_code=f"EMP-{900001 + index:06d}",
                            full_name=f"Page Fixture {index:03d}",
                            department_id=UUID(department_id),
                            designation="Tester",
                            weekly_capacity_hours=40,
                            joining_date=day,
                        )
                        for index in range(101)
                    ]
                    session.add_all(page_people)
                    await session.flush()
                    session.add_all(
                        [
                            LeaveRequest(
                                employee_id=page_people[-1].id,
                                leave_type="CASUAL",
                                start_date=day + timedelta(days=index),
                                end_date=day + timedelta(days=index),
                                day_fraction=1,
                                status="CANCELLED" if index else "PENDING",
                                reason="Queue fixture",
                            )
                            for index in range(61)
                        ]
                    )
                people = await admin_client.get(
                    f"{base}/employees",
                    headers=admin,
                    params={"q": "Page Fixture", "limit": 100, "offset": 100},
                )
                assert people.status_code == 200 and [
                    row["employee_code"] for row in people.json()
                ] == ["EMP-900101"]
                first_leave = await admin_client.get(
                    "/api/leave-requests", headers=admin, params={"q": "EMP-900101"}
                )
                assert first_leave.status_code == 200 and len(first_leave.json()) == 50
                assert all(row["status"] == "CANCELLED" for row in first_leave.json())
                pending = await admin_client.get(
                    "/api/leave-requests",
                    headers=admin,
                    params={"q": "EMP-900101", "status": "PENDING"},
                )
                assert pending.status_code == 200 and len(pending.json()) == 1
                assert pending.json()[0]["employee_name"] == "Page Fixture 100"
                assert pending.json()[0]["reason"] == "Queue fixture"
            await transaction.rollback()
