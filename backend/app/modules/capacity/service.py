from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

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
    first = max(leave.start_date, monday).toordinal()
    last = min(leave.end_date, week_end(monday)).toordinal()
    weekdays = sum(
        date.fromordinal(day).weekday() < 5 for day in range(first, last + 1)
    )
    return employee.weekly_capacity_hours / 5 * weekdays * leave.day_fraction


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
