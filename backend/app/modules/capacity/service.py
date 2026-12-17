from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.leave.models import LeaveRequest
from app.modules.tasks.models import Task
from app.modules.workforce.models import Employee

ZERO = Decimal(0)


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_end(monday: date) -> date:
    return date.fromordinal(min(monday.toordinal() + 6, date.max.toordinal()))


def leave_hours(employee: Employee, leave: LeaveRequest, monday: date) -> Decimal:
    weekdays = weekdays_between(
        max(leave.start_date, monday), min(leave.end_date, week_end(monday))
    )
    return employee.weekly_capacity_hours / 5 * weekdays * leave.day_fraction


def weekdays_between(first: date, last: date) -> int:
    if last < first:
        return 0
    full_weeks, extra_days = divmod((last - first).days + 1, 7)
    return full_weeks * 5 + sum(
        (first.weekday() + offset) % 7 < 5 for offset in range(extra_days)
    )


@dataclass(frozen=True)
class WeeklyCapacity:
    week_start: date
    contractual_hours: Decimal
    approved_leave_hours: Decimal
    buffer_hours: Decimal
    allocated_hours: Decimal

    @property
    def assignable_hours(self) -> Decimal:
        return max(
            ZERO, self.contractual_hours - self.approved_leave_hours - self.buffer_hours
        )

    @property
    def remaining_hours(self) -> Decimal:
        return self.assignable_hours - self.allocated_hours


async def estimated_hours_by_week(
    session: AsyncSession, employee: Employee, first: date, last: date
) -> dict[date, Decimal]:
    rows = await session.execute(
        select(Task.due_date, func.sum(Task.estimated_hours))
        .where(
            Task.assigned_employee_id == employee.id,
            Task.status != "CANCELLED",
            Task.due_date.between(first, last),
        )
        .group_by(Task.due_date)
    )
    totals: dict[date, Decimal] = {}
    for due_date, hours in rows:
        monday = week_start(due_date)
        totals[monday] = totals.get(monday, ZERO) + hours
    return totals


async def approved_leave(
    session: AsyncSession, employee: Employee, first: date, last: date
) -> list[LeaveRequest]:
    return list(
        await session.scalars(
            select(LeaveRequest).where(
                LeaveRequest.employee_id == employee.id,
                LeaveRequest.status == "APPROVED",
                LeaveRequest.start_date <= last,
                LeaveRequest.end_date >= first,
            )
        )
    )


def calculate_week(
    employee: Employee, monday: date, leaves: list[LeaveRequest], allocated: Decimal
) -> WeeklyCapacity:
    return WeeklyCapacity(
        monday,
        employee.weekly_capacity_hours,
        sum((leave_hours(employee, leave, monday) for leave in leaves), ZERO),
        employee.weekly_buffer_hours,
        allocated,
    )


async def load_weekly_capacity(
    session: AsyncSession, employee: Employee, monday: date
) -> WeeklyCapacity:
    sunday = week_end(monday)
    allocations = await estimated_hours_by_week(session, employee, monday, sunday)
    leaves = await approved_leave(session, employee, monday, sunday)
    return calculate_week(employee, monday, leaves, allocations.get(monday, ZERO))


async def team_capacities(
    session: AsyncSession,
    employees: list[Employee],
    week_of: date,
    *,
    exclude_task_id: UUID | None = None,
) -> dict[UUID, WeeklyCapacity]:
    """Batch the same week calculation for team reporting and candidate evaluation."""
    if not employees:
        return {}
    ids = [employee.id for employee in employees]
    monday = week_start(week_of)
    sunday = week_end(monday)
    leaves = defaultdict(list)
    for leave in await session.scalars(
        select(LeaveRequest).where(
            LeaveRequest.employee_id.in_(ids),
            LeaveRequest.status == "APPROVED",
            LeaveRequest.start_date <= sunday,
            LeaveRequest.end_date >= monday,
        )
    ):
        leaves[leave.employee_id].append(leave)
    totals = dict(
        (
            await session.execute(
                select(Task.assigned_employee_id, func.sum(Task.estimated_hours))
                .where(
                    Task.id != exclude_task_id if exclude_task_id else True,
                    Task.assigned_employee_id.in_(ids),
                    Task.status != "CANCELLED",
                    Task.due_date.between(monday, sunday),
                )
                .group_by(Task.assigned_employee_id)
            )
        ).all()
    )
    return {
        e.id: calculate_week(e, monday, leaves[e.id], totals.get(e.id, ZERO))
        for e in employees
    }
