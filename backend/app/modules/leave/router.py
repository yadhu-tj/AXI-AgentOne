from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.service import record_change
from app.modules.capacity.service import (
    approved_leave,
    calculate_week,
    estimated_hours_by_week,
    leave_hours,
    week_end,
    week_start,
)
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.leave.models import LeaveRequest
from app.modules.workforce.locking import lock_employees
from app.modules.workforce.models import Employee

router = APIRouter(prefix="/api/leave-requests", tags=["leave"])
LeaveStatus = Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]


class LeaveFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_type: Literal["CASUAL", "SICK", "OTHER"]
    start_date: date
    end_date: date
    day_fraction: Decimal = Decimal("1")
    reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def valid_period(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after the start date.")
        if self.day_fraction not in (Decimal("0.5"), Decimal("1")):
            raise ValueError("Choose a half day or a full day.")
        if self.day_fraction == Decimal("0.5") and self.end_date != self.start_date:
            raise ValueError("Half-day leave must start and end on the same date.")
        return self


class LeaveView(LeaveFields):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    employee_id: UUID
    status: LeaveStatus
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    review_note: str | None


class LeaveListView(LeaveView):
    employee_name: str
    employee_code: str


class OverloadWeek(BaseModel):
    week_start: date
    remaining_hours: Decimal


class LeaveDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["APPROVED", "REJECTED", "CANCELLED"]
    review_note: str | None = Field(default=None, max_length=2000)
    acknowledged_overload: list[OverloadWeek] = Field(default_factory=list)


def audit_leave(session, request, actor, leave, action, before=None, after=None):
    record_change(
        session,
        actor,
        UUID(request.state.request_id),
        entity_type="leave_request",
        entity_id=leave.id,
        action=action,
        before=before,
        after=after,
    )


async def approval_overload(
    session: AsyncSession, employee: Employee, leave: LeaveRequest
) -> list[OverloadWeek]:
    first, last = week_start(leave.start_date), week_end(week_start(leave.end_date))
    allocations = await estimated_hours_by_week(session, employee, first, last)
    if not allocations:
        return []
    existing = await approved_leave(
        session, employee, min(allocations), week_end(max(allocations))
    )
    overload = []
    for monday, allocated in sorted(allocations.items()):
        before = calculate_week(employee, monday, existing, allocated)
        after = replace(
            before,
            approved_leave_hours=before.approved_leave_hours
            + leave_hours(employee, leave, monday),
        )
        if after.remaining_hours < min(Decimal(0), before.remaining_hours):
            overload.append(
                OverloadWeek(week_start=monday, remaining_hours=after.remaining_hours)
            )
    return overload


@router.get("")
async def list_leave(
    request: Request,
    actor: Actor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: LeaveStatus | None = None,
    q: Annotated[str, Query(max_length=150)] = "",
) -> list[LeaveListView]:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    query = select(LeaveRequest, Employee.full_name, Employee.employee_code).join(
        Employee, Employee.id == LeaveRequest.employee_id
    )
    if actor.role != "ADMIN":
        query = query.where(LeaveRequest.employee_id == actor.employee_id)
    if status:
        query = query.where(LeaveRequest.status == status)
    if q.strip():
        query = query.where(
            or_(
                Employee.full_name.icontains(q.strip(), autoescape=True),
                Employee.employee_code.icontains(q.strip(), autoescape=True),
            )
        )
    async with request.app.state.database.sessions() as session:
        rows = await session.execute(
            query.order_by(LeaveRequest.start_date.desc(), LeaveRequest.id)
            .offset(offset)
            .limit(limit)
        )
        return [
            LeaveListView(
                **LeaveView.model_validate(row).model_dump(),
                employee_name=name,
                employee_code=code,
            )
            for row, name, code in rows
        ]


@router.post("", status_code=201)
@retry_transaction
async def request_leave(body: LeaveFields, request: Request, actor: Actor) -> LeaveView:
    async with mutation(request, actor, admin=False) as (session, user):
        if user.must_change_password:
            raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
        employee = await session.scalar(
            select(Employee)
            .where(Employee.user_id == user.id, Employee.is_active.is_(True))
            .with_for_update()
        )
        if employee is None:
            raise AppError(
                403,
                "EMPLOYEE_PROFILE_REQUIRED",
                "An active employee profile is required.",
            )
        leave = LeaveRequest(
            **body.model_dump(), employee_id=employee.id, status="PENDING"
        )
        session.add(leave)
        try:
            await session.flush()
        except IntegrityError as error:
            if error.orig.sqlstate == "23P01":
                raise AppError(
                    409,
                    "LEAVE_OVERLAP",
                    "The dates overlap a pending or approved request.",
                ) from None
            raise
        audit_leave(
            session,
            request,
            actor,
            leave,
            "LEAVE_REQUESTED",
            after={
                "employee_id": str(employee.id),
                "leave_type": leave.leave_type,
                "start_date": leave.start_date.isoformat(),
                "end_date": leave.end_date.isoformat(),
                "day_fraction": str(leave.day_fraction),
                "status": leave.status,
            },
        )
        return LeaveView.model_validate(leave)


@router.put("/{leave_id}/status")
@retry_transaction
async def decide_leave(
    leave_id: UUID, body: LeaveDecision, request: Request, actor: Actor
) -> LeaveView:
    async with mutation(request, actor, admin=False) as (session, user):
        if user.must_change_password:
            raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
        employee_id = await session.scalar(
            select(LeaveRequest.employee_id).where(LeaveRequest.id == leave_id)
        )
        employees = await lock_employees(
            session, {employee_id} if employee_id else set()
        )
        employee = employees.get(employee_id)
        if employee is None or (user.role != "ADMIN" and employee.user_id != user.id):
            raise AppError(404, "LEAVE_NOT_FOUND", "Leave request not found.")
        leave = await session.get(LeaveRequest, leave_id, with_for_update=True)
        if leave is None:
            raise AppError(404, "LEAVE_NOT_FOUND", "Leave request not found.")
        admin = user.role == "ADMIN"
        if not admin and (body.status != "CANCELLED" or leave.status == "APPROVED"):
            raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
        allowed = leave.status == "PENDING" or (
            leave.status == "APPROVED" and body.status == "CANCELLED"
        )
        if not allowed:
            raise AppError(
                409, "INVALID_LEAVE_TRANSITION", "This leave transition is unavailable."
            )
        overload = []
        if body.status == "APPROVED":
            if not employee.is_active:
                raise AppError(409, "EMPLOYEE_INACTIVE", "The employee is inactive.")
            overload = await approval_overload(session, employee, leave)
            if overload != body.acknowledged_overload:
                raise AppError(
                    409,
                    "LEAVE_OVERLOAD_CONFIRMATION_REQUIRED",
                    "Review and acknowledge the current capacity impact.",
                    details={
                        "acknowledged_overload": [
                            week.model_dump(mode="json") for week in overload
                        ]
                    },
                )
        previous = leave.status
        leave.status = body.status
        if body.status in ("APPROVED", "REJECTED") or previous == "APPROVED":
            leave.reviewed_by = user.id
            leave.reviewed_at = datetime.now(UTC)
            leave.review_note = body.review_note
        after = {"status": leave.status}
        if overload:
            after["acknowledged_overload"] = [
                week.model_dump(mode="json") for week in overload
            ]
        audit_leave(
            session,
            request,
            actor,
            leave,
            "LEAVE_STATUS_CHANGED",
            {"status": previous},
            after,
        )
        return LeaveView.model_validate(leave)
