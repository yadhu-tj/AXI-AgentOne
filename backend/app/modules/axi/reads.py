"""Admin-only read services. Call within one reporting transaction per workflow."""

from collections import Counter
from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.capacity.router import CapacityView
from app.modules.capacity.service import team_capacities, week_start
from app.modules.identity.authorization import enforce_role
from app.modules.identity.security import ActorContext
from app.modules.projects.access import visible_project
from app.modules.projects.models import Project, ProjectMember
from app.modules.reporting.router import TaskRow
from app.modules.search import match_reference
from app.modules.tasks.assignment import Candidate
from app.modules.tasks.lifecycle import TERMINAL_TASKS
from app.modules.tasks.models import Task, TaskRequiredSkill
from app.modules.tasks.recommendations import ranked_candidates
from app.modules.workforce.models import Employee, Skill


class EmployeeMatch(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    employee_code: str
    full_name: str
    designation: str
    is_active: bool


class ProjectMatch(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_code: str
    name: str
    status: str
    due_date: date


class TaskDetails(TaskRow):
    project_name: str
    project_status: str
    required_skills: dict[UUID, str]
    due_week: date


async def _matches(session, statement, schema):
    rows = (
        await session.execute(statement.add_columns(func.count().over()).limit(10))
    ).all()
    return rows[0][1] if rows else 0, [schema.model_validate(row) for row, _ in rows]


async def search_employees(session: AsyncSession, actor: ActorContext, query: str):
    enforce_role(actor, "ADMIN")
    statement = (
        select(Employee)
        .where(match_reference(Employee.full_name, Employee.employee_code, query))
        .order_by(Employee.employee_code)
    )
    return await _matches(session, statement, EmployeeMatch)


async def search_projects(
    session: AsyncSession,
    actor: ActorContext,
    query: str | None = None,
    *,
    status: str | None = None,
):
    enforce_role(actor, "ADMIN")
    statement = select(Project).order_by(Project.project_code)
    if query is not None:
        statement = statement.where(
            match_reference(Project.name, Project.project_code, query)
        )
    if status:
        statement = statement.where(Project.status == status)
    return await _matches(session, statement, ProjectMatch)


async def search_tasks(
    session: AsyncSession,
    actor: ActorContext,
    query: str | None = None,
    *,
    project_id: UUID | None = None,
    employee_id: UUID | None = None,
    unassigned: bool = False,
    priority: str | None = None,
    status: str | None = None,
    start: date | None = None,
    end: date | None = None,
    overdue_before: date | None = None,
    open_only: bool = False,
):
    enforce_role(actor, "ADMIN")
    if (employee_id and unassigned) or (start and end and start > end):
        raise AppError(422, "INVALID_TASK_FILTER", "Choose compatible task filters.")
    statement = select(Task).order_by(Task.due_date, Task.task_code)
    if open_only:
        statement = statement.where(Task.status.not_in(TERMINAL_TASKS))
    if query is not None:
        statement = statement.where(match_reference(Task.title, Task.task_code, query))
    for field, value in (
        (Task.project_id, project_id),
        (Task.assigned_employee_id, employee_id),
        (Task.priority, priority),
        (Task.status, status),
    ):
        if value is not None:
            statement = statement.where(field == value)
    if unassigned:
        statement = statement.where(
            Task.assigned_employee_id.is_(None), Task.status.not_in(TERMINAL_TASKS)
        )
    if start:
        statement = statement.where(Task.due_date >= start)
    if end:
        statement = statement.where(Task.due_date <= end)
    if overdue_before:
        statement = statement.where(
            Task.status.not_in(TERMINAL_TASKS), Task.due_date < overdue_before
        )
    return await _matches(session, statement, TaskRow)


async def get_task_details(
    session: AsyncSession, actor: ActorContext, task_id: UUID
) -> TaskDetails:
    enforce_role(actor, "ADMIN")
    task = await session.get(Task, task_id)
    if task is None:
        raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
    project = await session.get(Project, task.project_id)
    skills = await session.execute(
        select(Skill.id, Skill.name)
        .join(TaskRequiredSkill)
        .where(TaskRequiredSkill.task_id == task_id)
        .order_by(Skill.name)
    )
    return TaskDetails(
        **TaskRow.model_validate(task).model_dump(),
        project_name=project.name,
        project_status=project.status,
        required_skills=dict(skills.all()),
        due_week=week_start(task.due_date),
    )


class CandidateResult(BaseModel):
    task: TaskDetails
    eligible: list[Candidate]
    membership_required: list[Candidate]
    evaluated: Candidate | None
    eligible_count: int
    conditional_count: int
    top_member_tie: bool
    exclusion_counts: dict[str, int]
    all_missing_skills: bool = False
    capacity_gap: Candidate | None = None


async def evaluate_candidates(
    session: AsyncSession,
    actor: ActorContext,
    task_id: UUID,
    *,
    as_of: date,
    employee_id: UUID | None = None,
) -> CandidateResult:
    """Rank eligible members or return the full evaluation of one person."""
    task = await get_task_details(session, actor, task_id)
    if (
        task.status != "TO_DO"
        or task.assigned_employee_id
        or task.project_status != "ACTIVE"
    ):
        raise AppError(
            409,
            "TASK_NOT_ASSIGNABLE",
            "Choose an unassigned to-do task in an active project.",
        )
    if task.due_week < week_start(as_of):
        raise AppError(
            409, "PAST_DUE_WEEK", "Update the deadline before requesting candidates."
        )
    rows = await ranked_candidates(
        session, actor, task.project_id, task_id, employee_id=employee_id
    )
    eligible = [row for row in rows if not row.reasons]
    conditional = [
        row for row in rows if row.reasons == ["PROJECT_MEMBERSHIP_REQUIRED"]
    ]
    # Employee codes stabilize display order but never decide a material tie.
    tied = len(eligible) > 1 and (
        eligible[0].projected_utilization,
        eligible[0].remaining_hours,
    ) == (eligible[1].projected_utilization, eligible[1].remaining_hours)
    exclusions = Counter(
        reason
        for row in rows
        for reason in row.reasons
        if reason != "PROJECT_MEMBERSHIP_REQUIRED"
    )
    return CandidateResult(
        top_member_tie=tied,
        exclusion_counts=dict(exclusions),
        all_missing_skills=bool(rows) and all(r.missing_skill_ids for r in rows),
        capacity_gap=next(
            (
                r
                for r in rows
                if r.project_member and r.reasons == ["INSUFFICIENT_CAPACITY"]
            ),
            None,
        )
        if not eligible and not employee_id
        else None,
        task=task,
        eligible=eligible[:3],
        membership_required=conditional[: max(0, 3 - len(eligible))],
        evaluated=rows[0] if employee_id else None,
        eligible_count=len(eligible),
        conditional_count=len(conditional),
    )


class WorkloadRow(BaseModel):
    employee: EmployeeMatch
    capacity: CapacityView


async def get_team_workload(
    session: AsyncSession,
    actor: ActorContext,
    week_of: date,
    *,
    project_id: UUID | None = None,
) -> list[WorkloadRow]:
    enforce_role(actor, "ADMIN")
    query = (
        select(Employee)
        .where(Employee.is_active.is_(True))
        .order_by(Employee.employee_code)
    )
    if project_id:
        await visible_project(session, project_id, actor)
        query = query.join(
            ProjectMember, ProjectMember.employee_id == Employee.id
        ).where(
            ProjectMember.project_id == project_id, ProjectMember.is_active.is_(True)
        )
    employees = list(await session.scalars(query))
    capacities = await team_capacities(session, employees, week_of)
    return [
        WorkloadRow(
            employee=EmployeeMatch.model_validate(e),
            capacity=CapacityView.from_week(capacities[e.id]),
        )
        for e in employees
    ]


class TaskSignal(BaseModel):
    total: int
    examples: list[TaskRow]


class DailyOverview(BaseModel):
    as_of: date
    overdue: TaskSignal
    due_today: TaskSignal
    unassigned: TaskSignal
    overloaded: list[WorkloadRow]


class ProjectRisks(DailyOverview):
    project_deadline: date
    past_deadline: TaskSignal
    overloaded_owners: TaskSignal
    distinct_at_risk: int


def _open_tasks(project_id):
    statement = select(Task).where(Task.status.not_in(TERMINAL_TASKS))
    if project_id:
        statement = statement.where(Task.project_id == project_id)
    return statement


async def _signal(session, project_id, condition):
    statement = (
        _open_tasks(project_id).where(condition).order_by(Task.due_date, Task.task_code)
    )
    total, rows = await _matches(session, statement, TaskRow)
    return TaskSignal(total=total, examples=rows)


async def get_daily_overview(
    session: AsyncSession,
    actor: ActorContext,
    as_of: date,
    *,
    project_id: UUID | None = None,
) -> DailyOverview:
    """Unassigned includes all open work in scope, including future dates."""
    team = await get_team_workload(session, actor, as_of, project_id=project_id)
    return DailyOverview(
        as_of=as_of,
        overdue=await _signal(session, project_id, Task.due_date < as_of),
        due_today=await _signal(session, project_id, Task.due_date == as_of),
        unassigned=await _signal(
            session, project_id, Task.assigned_employee_id.is_(None)
        ),
        overloaded=[row for row in team if row.capacity.remaining_hours < 0],
    )


async def get_project_risks(
    session: AsyncSession, actor: ActorContext, project_id: UUID, as_of: date
) -> ProjectRisks:
    enforce_role(actor, "ADMIN")
    project = await visible_project(session, project_id, actor)
    daily = await get_daily_overview(session, actor, as_of, project_id=project_id)
    late = Task.due_date > project.due_date
    overloaded = Task.assigned_employee_id.in_(
        [row.employee.id for row in daily.overloaded]
    )
    risk = (
        (Task.due_date < as_of)
        | Task.assigned_employee_id.is_(None)
        | late
        | overloaded
    )
    total = await session.scalar(
        _open_tasks(project_id).where(risk).with_only_columns(func.count(Task.id))
    )
    return ProjectRisks(
        **daily.model_dump(),
        project_deadline=project.due_date,
        past_deadline=await _signal(session, project_id, late),
        overloaded_owners=await _signal(session, project_id, overloaded),
        distinct_at_risk=total,
    )
