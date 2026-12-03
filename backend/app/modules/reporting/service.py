from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.capacity.service import ZERO, weekdays_between
from app.modules.identity.security import ActorContext
from app.modules.leave.models import LeaveRequest
from app.modules.projects.access import project_scope
from app.modules.projects.models import Project
from app.modules.tasks.lifecycle import TERMINAL_TASKS
from app.modules.tasks.models import Task
from app.modules.time_tracking.models import TimeLog

TASK_STATUSES = ("TO_DO", "IN_PROGRESS", "IN_REVIEW", "DONE", "CANCELLED")
LEAVE_STATUSES = ("PENDING", "APPROVED", "REJECTED", "CANCELLED")


def ratio(numerator: Decimal | int, denominator: Decimal | int) -> Decimal | None:
    return Decimal(numerator) / denominator if denominator else None


def leads_project(actor: ActorContext):
    return project_scope(actor) & (Project.lead_employee_id == actor.employee_id)


def task_scope(actor: ActorContext):
    if actor.role == "ADMIN":
        return true()
    if actor.employee_id is None:
        return false()
    own = Task.assigned_employee_id == actor.employee_id
    if actor.role == "TEAM_LEAD":
        own = or_(own, Project.lead_employee_id == actor.employee_id)
    return project_scope(actor) & own


def time_scope(actor: ActorContext):
    if actor.role == "ADMIN":
        return true()
    if actor.employee_id is None:
        return false()
    own = TimeLog.employee_id == actor.employee_id
    return or_(own, leads_project(actor)) if actor.role == "TEAM_LEAD" else own


class DatedReport(BaseModel):
    generated_at: datetime
    as_of_date: date


class PeriodReport(DatedReport):
    start_date: date
    end_date: date


class TaskTotals(BaseModel):
    status_counts: dict[str, int]
    overdue_count: int
    estimated_hours: Decimal
    done_estimated_hours: Decimal
    completion_ratio: Decimal | None
    effort_completion_ratio: Decimal | None


async def task_totals(session: AsyncSession, tasks, today: date) -> TaskTotals:
    source = tasks.subquery()
    grouped = await session.execute(
        select(
            source.c.status,
            func.count(),
            func.sum(source.c.estimated_hours),
            func.count().filter(
                source.c.due_date < today, source.c.status.not_in(TERMINAL_TASKS)
            ),
        ).group_by(source.c.status)
    )
    counts = dict.fromkeys(TASK_STATUSES, 0)
    overdue = 0
    estimates = ZERO
    done_estimates = ZERO
    for status, count, hours, late in grouped:
        counts[status] = count
        overdue += late
        if status != "CANCELLED":
            estimates += hours
        if status == "DONE":
            done_estimates = hours
    return TaskTotals(
        status_counts=counts,
        overdue_count=overdue,
        estimated_hours=estimates,
        done_estimated_hours=done_estimates,
        completion_ratio=ratio(
            counts["DONE"], sum(counts.values()) - counts["CANCELLED"]
        ),
        effort_completion_ratio=ratio(done_estimates, estimates),
    )


class LeaveTotals(BaseModel):
    requests: int = 0
    workdays: Decimal = ZERO


async def leave_totals(
    session: AsyncSession,
    start: date,
    end: date,
    employee_id: UUID | None,
    actor: ActorContext,
) -> dict[str, LeaveTotals]:
    totals = {status: LeaveTotals() for status in LEAVE_STATUSES}
    query = select(
        LeaveRequest.status,
        LeaveRequest.start_date,
        LeaveRequest.end_date,
        LeaveRequest.day_fraction,
    ).where(LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)
    if actor.role != "ADMIN" or employee_id is not None:
        query = query.where(
            LeaveRequest.employee_id
            == (employee_id if actor.role == "ADMIN" else actor.employee_id)
        )
    for status, first, last, fraction in await session.execute(query):
        totals[status].requests += 1
        totals[status].workdays += (
            weekdays_between(max(start, first), min(end, last)) * fraction
        )
    return totals
