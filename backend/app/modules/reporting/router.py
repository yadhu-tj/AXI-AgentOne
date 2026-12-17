from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.calendar import IST
from app.core.errors import AppError
from app.modules.capacity.access import visible_employee
from app.modules.capacity.router import CapacityView
from app.modules.capacity.service import (
    load_weekly_capacity,
    week_end,
    week_start,
)
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role
from app.modules.projects.access import visible_project
from app.modules.projects.models import Project
from app.modules.reporting.service import (
    DatedReport,
    LeaveTotals,
    PeriodReport,
    TaskTotals,
    leave_totals,
    ratio,
    task_scope,
    task_totals,
    time_scope,
)
from app.modules.tasks.lifecycle import TERMINAL_TASKS
from app.modules.tasks.models import Task
from app.modules.time_tracking.models import TimeLog
from app.modules.workforce.models import Department, Employee, Skill

router = APIRouter(prefix="/api/reports", tags=["reporting"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


async def report_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.database.reporting_sessions.begin() as session:
        yield session


Session = Annotated[AsyncSession, Depends(report_session)]


@dataclass(frozen=True)
class ReportPeriod:
    start_date: date
    end_date: date


def valid_period(start_date: date, end_date: date) -> ReportPeriod:
    if end_date < start_date:
        raise AppError(
            422, "INVALID_REPORT_PERIOD", "End date must be on or after the start date."
        )
    return ReportPeriod(start_date, end_date)


Period = Annotated[ReportPeriod, Depends(valid_period)]


def timestamp() -> DatedReport:
    now = datetime.now(UTC)
    return DatedReport(generated_at=now, as_of_date=now.astimezone(IST).date())


class ProjectReport(DatedReport):
    project_id: UUID
    project_code: str
    name: str
    status: str
    totals: TaskTotals
    actual_hours: Decimal


class WorkloadReport(PeriodReport):
    employee_id: UUID
    capacity: CapacityView
    utilization: Decimal | None
    actual_hours: Decimal


class TaskRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    task_code: str
    title: str
    status: str
    priority: str
    due_date: date
    assigned_employee_id: UUID | None
    estimated_hours: Decimal


class TasksReport(PeriodReport):
    totals: TaskTotals
    entries: list[TaskRow]


class LeaveReport(PeriodReport):
    totals: dict[str, LeaveTotals]


class TimeDay(BaseModel):
    work_date: date
    actual_hours: Decimal
    log_count: int


class TimeReport(PeriodReport):
    actual_hours: Decimal
    log_count: int
    estimated_due_hours: Decimal
    variance_hours: Decimal
    days: list[TimeDay]


class OrganizationReport(DatedReport):
    employee_count: int
    active_employee_count: int
    department_count: int
    active_department_count: int
    skill_count: int
    project_status_counts: dict[str, int]
    tasks: TaskTotals


@router.get("/projects/{project_id}")
async def project_report(
    project_id: UUID, actor: Actor, session: Session
) -> ProjectReport:
    project = await visible_project(session, project_id, actor)
    stamp = timestamp()
    query = (
        select(Task).join(Project).where(Project.id == project_id, task_scope(actor))
    )
    totals = await task_totals(session, query, stamp.as_of_date)
    actual = await session.scalar(
        select(func.coalesce(func.sum(TimeLog.hours), 0))
        .select_from(TimeLog)
        .join(Task)
        .join(Project)
        .where(Project.id == project_id, time_scope(actor))
    )
    return ProjectReport(
        **stamp.model_dump(),
        project_id=project.id,
        project_code=project.project_code,
        name=project.name,
        status=project.status,
        totals=totals,
        actual_hours=actual,
    )


@router.get("/workload/{employee_id}")
async def workload_report(
    employee_id: UUID, week_of: date, actor: Actor, session: Session
) -> WorkloadReport:
    employee = await session.scalar(visible_employee(employee_id, actor))
    if employee is None:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
    monday = week_start(week_of)
    sunday = week_end(monday)
    week = await load_weekly_capacity(session, employee, monday)
    actual = await session.scalar(
        select(func.coalesce(func.sum(TimeLog.hours), 0)).where(
            TimeLog.employee_id == employee_id,
            TimeLog.work_date.between(monday, sunday),
        )
    )
    return WorkloadReport(
        **timestamp().model_dump(),
        start_date=monday,
        end_date=sunday,
        employee_id=employee_id,
        capacity=CapacityView.from_week(week),
        utilization=ratio(week.allocated_hours, week.assignable_hours),
        actual_hours=actual,
    )


@router.get("/tasks")
async def tasks_report(
    actor: Actor,
    session: Session,
    period: Period,
    project_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    overdue_only: bool = False,
) -> TasksReport:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    query = (
        select(Task)
        .join(Project)
        .where(
            task_scope(actor), Task.due_date.between(period.start_date, period.end_date)
        )
    )
    if project_id is not None:
        await visible_project(session, project_id, actor)
        query = query.where(Project.id == project_id)
    stamp = timestamp()
    if overdue_only:
        query = query.where(
            Task.due_date < stamp.as_of_date, Task.status.not_in(TERMINAL_TASKS)
        )
    totals = await task_totals(session, query, stamp.as_of_date)
    rows = await session.scalars(
        query.order_by(Task.due_date, Task.id).offset(offset).limit(limit)
    )
    return TasksReport(
        **stamp.model_dump(),
        **asdict(period),
        totals=totals,
        entries=[TaskRow.model_validate(task) for task in rows],
    )


@router.get("/leave")
async def leave_report(
    actor: Actor, session: Session, period: Period, employee_id: UUID | None = None
) -> LeaveReport:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    if (
        actor.role != "ADMIN"
        and employee_id is not None
        and employee_id != actor.employee_id
    ):
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
    totals = await leave_totals(
        session, period.start_date, period.end_date, employee_id, actor
    )
    return LeaveReport(**timestamp().model_dump(), **asdict(period), totals=totals)


@router.get("/time")
async def time_report(
    actor: Actor,
    session: Session,
    period: Period,
    project_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
    employee_id: UUID | None = None,
) -> TimeReport:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    time_filter = [
        time_scope(actor),
        TimeLog.work_date.between(period.start_date, period.end_date),
    ]
    task_filter = [
        task_scope(actor),
        Task.due_date.between(period.start_date, period.end_date),
        Task.status != "CANCELLED",
    ]
    if project_id is not None:
        await visible_project(session, project_id, actor)
        time_filter.append(Project.id == project_id)
        task_filter.append(Project.id == project_id)
    if employee_id is not None:
        enforce_role(actor, "ADMIN")
        if await session.get(Employee, employee_id) is None:
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
        time_filter.append(TimeLog.employee_id == employee_id)
        task_filter.append(Task.assigned_employee_id == employee_id)
    hours = (
        select(TimeLog.work_date, TimeLog.hours)
        .join(Task)
        .join(Project)
        .where(*time_filter)
        .subquery()
    )
    actual, count = (
        await session.execute(
            select(func.coalesce(func.sum(hours.c.hours), 0), func.count())
        )
    ).one()
    days = (
        await session.execute(
            select(hours.c.work_date, func.sum(hours.c.hours), func.count())
            .group_by(hours.c.work_date)
            .order_by(hours.c.work_date)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    estimated = await session.scalar(
        select(func.coalesce(func.sum(Task.estimated_hours), 0))
        .join(Project)
        .where(*task_filter)
    )
    return TimeReport(
        **timestamp().model_dump(),
        **asdict(period),
        actual_hours=actual,
        log_count=count,
        estimated_due_hours=estimated,
        variance_hours=actual - estimated,
        days=[
            TimeDay(work_date=day, actual_hours=total, log_count=logs)
            for day, total, logs in days
        ],
    )


@router.get("/organization")
async def organization_report(actor: Actor, session: Session) -> OrganizationReport:
    enforce_role(actor, "ADMIN")
    employees, active_employees = (
        await session.execute(
            select(func.count(Employee.id), func.count().filter(Employee.is_active))
        )
    ).one()
    departments, active_departments = (
        await session.execute(
            select(func.count(Department.id), func.count().filter(Department.is_active))
        )
    ).one()
    skills = await session.scalar(select(func.count(Skill.id)))
    status_counts = dict.fromkeys(
        ("PLANNED", "ACTIVE", "ON_HOLD", "COMPLETED", "CANCELLED"), 0
    )
    status_counts.update(
        (
            await session.execute(
                select(Project.status, func.count()).group_by(Project.status)
            )
        ).all()
    )
    stamp = timestamp()
    return OrganizationReport(
        **stamp.model_dump(),
        employee_count=employees,
        active_employee_count=active_employees,
        department_count=departments,
        active_department_count=active_departments,
        skill_count=skills,
        project_status_counts=status_counts,
        tasks=await task_totals(session, select(Task), stamp.as_of_date),
    )
