from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.capacity.service import ZERO, calculate_week, week_end, week_start
from app.modules.leave.models import LeaveRequest
from app.modules.projects.models import ProjectMember
from app.modules.tasks.models import Task, TaskAssignmentHistory
from app.modules.workforce.models import Employee, EmployeeSkill


class Candidate(BaseModel):
    employee_id: UUID
    employee_code: str
    full_name: str
    project_member: bool
    missing_skill_ids: list[UUID]
    assignable_hours: Decimal
    remaining_hours: Decimal
    projected_remaining_hours: Decimal
    projected_utilization: Decimal | None
    reasons: list[str]


async def evaluate(
    session: AsyncSession,
    employees: list[Employee],
    task: Task,
    due_date: date,
    estimate: Decimal,
    required: set[UUID],
) -> list[Candidate]:
    if not employees:
        return []
    ids = [employee.id for employee in employees]
    monday = week_start(due_date)
    sunday = week_end(monday)
    members = set(
        await session.scalars(
            select(ProjectMember.employee_id).where(
                ProjectMember.project_id == task.project_id,
                ProjectMember.employee_id.in_(ids),
                ProjectMember.is_active.is_(True),
            )
        )
    )
    skills = defaultdict(set)
    if required:
        rows = await session.execute(
            select(EmployeeSkill.employee_id, EmployeeSkill.skill_id).where(
                EmployeeSkill.employee_id.in_(ids), EmployeeSkill.skill_id.in_(required)
            )
        )
        for employee_id, skill_id in rows:
            skills[employee_id].add(skill_id)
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
                    Task.id != task.id,
                    Task.assigned_employee_id.in_(ids),
                    Task.status != "CANCELLED",
                    Task.due_date.between(monday, sunday),
                )
                .group_by(Task.assigned_employee_id)
            )
        ).all()
    )
    candidates = []
    for employee in employees:
        assigned = totals.get(employee.id, ZERO)
        capacity = calculate_week(employee, monday, leaves[employee.id], assigned)
        missing = sorted(required - skills[employee.id])
        member = employee.id in members
        reasons = []
        if not employee.is_active:
            reasons.append("EMPLOYEE_INACTIVE")
        if not member:
            reasons.append("PROJECT_MEMBERSHIP_REQUIRED")
        if missing:
            reasons.append("MISSING_SKILLS")
        if capacity.remaining_hours < estimate:
            reasons.append("INSUFFICIENT_CAPACITY")
        candidates.append(
            Candidate(
                employee_id=employee.id,
                employee_code=employee.employee_code,
                full_name=employee.full_name,
                project_member=member,
                missing_skill_ids=missing,
                assignable_hours=capacity.assignable_hours,
                remaining_hours=capacity.remaining_hours,
                projected_remaining_hours=capacity.remaining_hours - estimate,
                projected_utilization=(assigned + estimate) / capacity.assignable_hours
                if capacity.assignable_hours
                else None,
                reasons=reasons,
            )
        )
    return candidates


def validate_candidate(candidate: Candidate, override_reason: str | None) -> None:
    hard = {"EMPLOYEE_INACTIVE", "PROJECT_MEMBERSHIP_REQUIRED"}
    reasons = set(candidate.reasons)
    if reasons & hard or (reasons and override_reason is None):
        raise AppError(
            409,
            "EMPLOYEE_INELIGIBLE",
            "The employee does not meet assignment requirements.",
            details={
                "reasons": candidate.reasons,
                "missing_skill_ids": [
                    str(value) for value in candidate.missing_skill_ids
                ],
            },
        )


async def lock_employees(session: AsyncSession, ids: set[UUID]) -> dict[UUID, Employee]:
    if not ids:
        return {}
    employees = await session.scalars(
        select(Employee)
        .where(Employee.id.in_(ids))
        .order_by(Employee.id)
        .with_for_update()
    )
    return {employee.id: employee for employee in employees}


async def close_assignment(session: AsyncSession, task: Task, now: datetime) -> None:
    history = await session.scalar(
        select(TaskAssignmentHistory)
        .where(
            TaskAssignmentHistory.task_id == task.id,
            TaskAssignmentHistory.unassigned_at.is_(None),
        )
        .with_for_update()
    )
    if history is not None:
        history.unassigned_at = now
        await session.flush()


async def replace_assignment(
    session: AsyncSession, task: Task, employee_id: UUID | None, user_id: UUID
):
    now = datetime.now(UTC)
    await close_assignment(session, task, now)
    if employee_id is not None:
        session.add(
            TaskAssignmentHistory(
                task_id=task.id,
                employee_id=employee_id,
                assigned_by=user_id,
                assigned_at=now,
            )
        )
    task.assigned_employee_id = employee_id
    task.status = "TO_DO"
