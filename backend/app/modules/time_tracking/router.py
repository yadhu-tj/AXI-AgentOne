from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Date, DateTime, cast, func, literal, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.calendar import IST
from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.service import record_change
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.projects.access import locked_project, manages_project, visible_project
from app.modules.tasks.lifecycle import TERMINAL_TASKS
from app.modules.tasks.models import Task, TaskAssignmentHistory
from app.modules.tasks.router import OverrideReason, locked_task
from app.modules.time_tracking.models import TimeLog
from app.modules.workforce.locking import lock_employees

router = APIRouter(prefix="/api", tags=["time logs"])
TASK_LOGS = "/projects/{project_id}/tasks/{task_id}/time-logs"


class TimeFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_date: date
    hours: Decimal = Field(gt=0, le=24, decimal_places=2)
    description: str | None = Field(default=None, max_length=2000)
    correction_reason: OverrideReason | None = None


class TimeCreate(TimeFields):
    employee_id: UUID | None = None


class TimeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    employee_id: UUID
    work_date: date
    hours: Decimal
    description: str | None


class TimePage(BaseModel):
    total_hours: Decimal
    entries: list[TimeView]


async def time_page(
    session: AsyncSession, criteria: list, limit: int, offset: int
) -> TimePage:
    totals = (
        select(func.coalesce(func.sum(TimeLog.hours), 0).label("hours"))
        .where(*criteria)
        .subquery()
    )
    entries = (
        select(TimeLog)
        .where(*criteria)
        .order_by(TimeLog.work_date.desc(), TimeLog.id)
        .offset(offset)
        .limit(limit)
        .subquery()
    )
    entry = aliased(TimeLog, entries)
    rows = (
        await session.execute(
            select(totals.c.hours, entry)
            .select_from(totals)
            .outerjoin(entry, true())
            .order_by(entry.work_date.desc(), entry.id)
        )
    ).all()
    return TimePage(
        total_hours=rows[0][0],
        entries=[TimeView.model_validate(row[1]) for row in rows if row[1] is not None],
    )


Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/time-logs")
async def own_logs(
    request: Request, actor: Actor, limit: Limit = 50, offset: Offset = 0
) -> TimePage:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    async with request.app.state.database.sessions() as session:
        return await time_page(
            session, [TimeLog.employee_id == actor.employee_id], limit, offset
        )


@router.get(TASK_LOGS)
async def task_logs(
    project_id: UUID,
    task_id: UUID,
    request: Request,
    actor: Actor,
    limit: Limit = 50,
    offset: Offset = 0,
) -> TimePage:
    async with request.app.state.database.sessions() as session:
        project = await visible_project(session, project_id, actor)
        task = await session.scalar(
            select(Task).where(Task.id == task_id, Task.project_id == project_id)
        )
        if task is None:
            raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
        criteria = [TimeLog.task_id == task_id]
        if not manages_project(actor.role, actor.employee_id, project):
            criteria.append(TimeLog.employee_id == actor.employee_id)
            if (
                actor.employee_id != task.assigned_employee_id
                or actor.employee_id is None
            ):
                if (
                    await session.scalar(select(TimeLog.id).where(*criteria).limit(1))
                    is None
                ):
                    raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
        return await time_page(session, criteria, limit, offset)


async def save_entry(
    session: AsyncSession,
    task: Task,
    employee_id: UUID,
    body: TimeFields,
    request: Request,
    actor: Actor,
    existing: TimeLog | None = None,
) -> TimeView:
    if body.work_date > datetime.now(IST).date():
        raise AppError(422, "FUTURE_WORK_DATE", "Work dates must be today or earlier.")
    if task.completed_at and body.work_date > task.completed_at.astimezone(IST).date():
        raise AppError(
            409, "WORK_AFTER_COMPLETION", "The work date is after task completion."
        )
    start = func.timezone("Asia/Kolkata", cast(literal(body.work_date, Date), DateTime))
    end = func.timezone(
        "Asia/Kolkata",
        cast(literal(body.work_date + timedelta(days=1), Date), DateTime),
    )
    history = await session.scalar(
        select(TaskAssignmentHistory.id)
        .where(
            TaskAssignmentHistory.task_id == task.id,
            TaskAssignmentHistory.employee_id == employee_id,
            TaskAssignmentHistory.assigned_at < end,
            or_(
                TaskAssignmentHistory.unassigned_at.is_(None),
                TaskAssignmentHistory.unassigned_at > start,
            ),
        )
        .limit(1)
    )
    if history is None:
        raise AppError(
            409, "WORK_OUTSIDE_ASSIGNMENT", "No assignment overlaps the work date."
        )
    totals = select(func.coalesce(func.sum(TimeLog.hours), 0)).where(
        TimeLog.employee_id == employee_id,
        TimeLog.work_date == body.work_date,
    )
    if existing:
        totals = totals.where(TimeLog.id != existing.id)
    if await session.scalar(totals) + body.hours > 24:
        raise AppError(
            409, "DAILY_HOURS_EXCEEDED", "Daily logged hours cannot exceed 24."
        )
    before = None
    if existing:
        before = {
            "work_date": existing.work_date.isoformat(),
            "hours": str(existing.hours),
        }
    entry = existing or TimeLog(task_id=task.id, employee_id=employee_id)
    entry.work_date, entry.hours, entry.description = (
        body.work_date,
        body.hours,
        body.description,
    )
    if existing is None:
        session.add(entry)
        await session.flush()
    after = {"work_date": entry.work_date.isoformat(), "hours": str(entry.hours)}
    if body.correction_reason:
        after["correction_reason"] = body.correction_reason
    record_change(
        session,
        actor,
        UUID(request.state.request_id),
        entity_type="time_log",
        entity_id=entry.id,
        action="TIME_LOG_UPDATED" if existing else "TIME_LOG_CREATED",
        before=before,
        after=after,
    )
    return TimeView.model_validate(entry)


def check_time_write(
    task: Task,
    target_id: UUID,
    employee_id: UUID | None,
    manager: bool,
    reason: str | None,
) -> None:
    if (
        employee_id == target_id == task.assigned_employee_id
        and task.status not in TERMINAL_TASKS
    ):
        return
    if not manager:
        raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
    if reason is None:
        raise AppError(
            422,
            "CORRECTION_REASON_REQUIRED",
            "Provide a reason for the time correction.",
        )


@router.post(TASK_LOGS, status_code=201)
@retry_transaction
async def create_log(
    project_id: UUID, task_id: UUID, body: TimeCreate, request: Request, actor: Actor
) -> TimeView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        task = await locked_task(session, project_id, task_id)
        target_id = body.employee_id or employee_id
        if target_id is None:
            raise AppError(
                422, "EMPLOYEE_REQUIRED", "Select the employee who performed the work."
            )
        check_time_write(
            task,
            target_id,
            employee_id,
            manages_project(user.role, employee_id, project),
            body.correction_reason,
        )
        if target_id not in await lock_employees(session, {target_id}):
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
        return await save_entry(session, task, target_id, body, request, actor)


@router.put(TASK_LOGS + "/{log_id}")
@retry_transaction
async def edit_log(
    project_id: UUID,
    task_id: UUID,
    log_id: UUID,
    body: TimeFields,
    request: Request,
    actor: Actor,
) -> TimeView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        task = await locked_task(session, project_id, task_id)
        row = await session.scalar(
            select(TimeLog).where(TimeLog.id == log_id, TimeLog.task_id == task_id)
        )
        manager = manages_project(user.role, employee_id, project)
        if row is None or (row.employee_id != employee_id and not manager):
            raise AppError(404, "TIME_LOG_NOT_FOUND", "Time log not found.")
        check_time_write(
            task, row.employee_id, employee_id, manager, body.correction_reason
        )
        await lock_employees(session, {row.employee_id})
        return await save_entry(
            session, task, row.employee_id, body, request, actor, row
        )
