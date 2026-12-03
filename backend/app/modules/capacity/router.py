from dataclasses import asdict
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.orm import aliased

from app.core.errors import AppError
from app.modules.capacity.service import (
    ZERO,
    approved_leave,
    calculate_week,
    estimated_hours_by_week,
    week_end,
    week_start,
)
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role
from app.modules.projects.models import Project, ProjectMember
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


@router.get("/{employee_id}/capacity")
async def capacity(
    employee_id: UUID, week_of: date, request: Request, actor: Actor
) -> CapacityView:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    query = select(Employee).where(Employee.id == employee_id)
    if actor.role != "ADMIN" and actor.employee_id != employee_id:
        if actor.role != "TEAM_LEAD":
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
        lead_membership = aliased(ProjectMember)
        query = query.where(
            exists(
                select(Project.id)
                .join(ProjectMember, ProjectMember.project_id == Project.id)
                .join(lead_membership, lead_membership.project_id == Project.id)
                .where(
                    Project.lead_employee_id == actor.employee_id,
                    ProjectMember.employee_id == employee_id,
                    ProjectMember.is_active.is_(True),
                    lead_membership.employee_id == actor.employee_id,
                    lead_membership.is_active.is_(True),
                )
            )
        )
    monday = week_start(week_of)
    sunday = week_end(monday)
    async with request.app.state.database.sessions.begin() as session:
        employee = await session.scalar(query.with_for_update(read=True, of=Employee))
        if employee is None:
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
        allocations = await estimated_hours_by_week(session, employee, monday, sunday)
        leaves = await approved_leave(session, employee, monday, sunday)
        result = calculate_week(employee, monday, leaves, allocations.get(monday, ZERO))
        return CapacityView(
            **asdict(result),
            assignable_hours=result.assignable_hours,
            remaining_hours=result.remaining_hours,
            positive_availability=max(ZERO, result.remaining_hours),
            overallocation_hours=max(ZERO, -result.remaining_hours),
        )
