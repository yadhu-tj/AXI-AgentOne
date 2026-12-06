import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import Database
from app.core.unit_of_work import unit_of_work
from app.modules.models import (
    AuditLog,
    AxiSession,
    Department,
    Employee,
    LeaveRequest,
    PendingAction,
    Project,
    Task,
    TaskAssignmentHistory,
    User,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.postgres]


@pytest.fixture
def database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    return Database(Settings(database_url=url, app_environment="test"))


@pytest_asyncio.fixture
async def session(database: Database) -> AsyncIterator[AsyncSession]:
    try:
        async with database.sessions() as session:
            yield session
            await session.rollback()
    finally:
        await database.engine.dispose()


async def test_runtime_audit_permissions(session: AsyncSession):
    assert await session.scalar(text("SELECT current_user")) == "erp_runtime"
    assert await session.scalar(text("SHOW lock_timeout")) == "3s"
    assert await session.scalar(text("SHOW statement_timeout")) == "10s"
    row = AuditLog(
        action="TEST",
        entity_type="settings",
        entity_key="AXI_ENABLED",
        source="SYSTEM",
        request_id=uuid4(),
    )
    session.add(row)
    await session.flush()
    assert (
        await session.scalar(
            text("SELECT entity_key FROM audit_logs WHERE id = :id"), {"id": row.id}
        )
        == "AXI_ENABLED"
    )
    for statement in (
        "UPDATE audit_logs SET reason = 'changed'",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
        "CREATE TABLE public.forbidden (id integer)",
        "SET ROLE erp_migrator",
    ):
        with pytest.raises(DBAPIError) as exc:
            async with session.begin_nested():
                await session.execute(text(statement))
        assert exc.value.orig.sqlstate == "42501"


async def assert_insert_rejected(session: AsyncSession, row, sqlstate: str) -> None:
    with pytest.raises(DBAPIError) as exc:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    assert exc.value.orig.sqlstate == sqlstate


async def test_pending_proposal_uniqueness_and_immutable_result(session: AsyncSession):
    now = datetime.now(UTC)
    user = User(email="admin@example.invalid", password_hash="fixture", role="ADMIN")
    session.add(user)
    await session.flush()
    axi_session = AxiSession(user_id=user.id, last_activity_at=now)
    session.add(axi_session)
    await session.flush()

    def proposal(request_id=None):
        return PendingAction(
            session_id=axi_session.id,
            client_request_id=request_id or uuid4(),
            requested_by=user.id,
            action_type="ASSIGN_TASK",
            payload={},
            status="PENDING",
            expires_at=now + timedelta(minutes=15),
        )

    action = proposal()
    session.add(action)
    await session.flush()
    await assert_insert_rejected(session, proposal(), "23505")

    action.status = "EXECUTED"
    action.confirmed_by = user.id
    action.confirmation_method = "UI"
    action.resolved_at = now
    action.execution_result = {"status": "ok"}
    await session.flush()
    await assert_insert_rejected(session, proposal(action.client_request_id), "23505")
    session.add(proposal())
    await session.flush()

    with pytest.raises(DBAPIError) as exc:
        async with session.begin_nested():
            action.execution_result = {"status": "changed"}
            await session.flush()
    assert exc.value.orig.sqlstate == "23514"


async def test_workforce_constraints(session: AsyncSession):
    now = datetime.now(UTC)
    day = date(2026, 11, 30)
    department = Department(name="Engineering")
    user = User(email="tester@example.invalid", password_hash="fixture", role="ADMIN")
    session.add_all([department, user])
    await session.flush()
    await assert_insert_rejected(session, Department(name=" engineering "), "23505")
    employee = Employee(
        employee_code="EMP-1",
        full_name="Fixture Employee",
        department_id=department.id,
        designation="Engineer",
        weekly_capacity_hours=Decimal("40"),
        joining_date=day,
    )
    session.add(employee)
    await session.flush()

    def leave(start: date, end: date, status: str):
        return LeaveRequest(
            employee_id=employee.id,
            leave_type="CASUAL",
            start_date=start,
            end_date=end,
            day_fraction=Decimal("1.0"),
            status=status,
        )

    second_day = day + timedelta(days=1)
    session.add(leave(day, second_day, "PENDING"))
    await session.flush()
    await assert_insert_rejected(
        session, leave(second_day, second_day, "APPROVED"), "23P01"
    )
    session.add(leave(second_day, second_day, "CANCELLED"))
    await session.flush()

    project = Project(
        project_code="PROJ-1",
        name="Fixture Project",
        lead_employee_id=employee.id,
        status="ACTIVE",
        start_date=day,
        due_date=second_day,
        created_by=user.id,
    )
    session.add(project)
    await session.flush()
    task = Task(
        task_code="TASK-1",
        project_id=project.id,
        title="Fixture Task",
        status="TO_DO",
        priority="URGENT",
        estimated_hours=Decimal("1"),
        due_date=second_day,
        created_by=user.id,
    )
    session.add(task)
    await session.flush()

    def assignment():
        return TaskAssignmentHistory(
            task_id=task.id,
            employee_id=employee.id,
            assigned_by=user.id,
            assigned_at=now,
        )

    session.add(assignment())
    await session.flush()
    await assert_insert_rejected(session, assignment(), "23505")


async def test_unit_of_work_rolls_back(database: Database):
    name = f"Rollback {uuid4()}"
    try:
        with pytest.raises(RuntimeError, match="abort"):
            async with unit_of_work(database.sessions) as session:
                session.add(Department(name=name))
                await session.flush()
                raise RuntimeError("abort")
        async with database.sessions() as session:
            assert (
                await session.scalar(
                    text("SELECT name FROM departments WHERE name = :name"),
                    {"name": name},
                )
                is None
            )
    finally:
        await database.engine.dispose()
