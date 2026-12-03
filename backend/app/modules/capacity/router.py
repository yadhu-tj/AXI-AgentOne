from dataclasses import asdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core.errors import AppError
from app.modules.capacity.access import visible_employee
from app.modules.capacity.service import (
    ZERO,
    WeeklyCapacity,
    load_weekly_capacity,
    week_start,
)
from app.modules.identity.accounts import Actor
from app.modules.workforce.models import Employee

router = APIRouter(prefix="/api/workforce/employees", tags=["capacity"])


class CapacityView(BaseModel):
    week_start: date
    contractual_hours: Decimal
    approved_leave_hours: Decimal
    buffer_hours: Decimal
    allocated_hours: Decimal
    assignable_hours: Decimal
    remaining_hours: Decimal
    positive_availability: Decimal
    overallocation_hours: Decimal

    @classmethod
    def from_week(cls, week: WeeklyCapacity) -> "CapacityView":
        return cls(
            **asdict(week),
            assignable_hours=week.assignable_hours,
            remaining_hours=week.remaining_hours,
            positive_availability=max(ZERO, week.remaining_hours),
            overallocation_hours=max(ZERO, -week.remaining_hours),
        )


@router.get("/{employee_id}/capacity")
async def capacity(
    employee_id: UUID, week_of: date, request: Request, actor: Actor
) -> CapacityView:
    query = visible_employee(employee_id, actor)
    monday = week_start(week_of)
    async with request.app.state.database.sessions.begin() as session:
        employee = await session.scalar(query.with_for_update(read=True, of=Employee))
        if employee is None:
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
        return CapacityView.from_week(
            await load_weekly_capacity(session, employee, monday)
        )
