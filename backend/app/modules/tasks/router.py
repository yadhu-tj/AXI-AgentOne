from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.service import record_change
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import mutation
from app.modules.projects.access import (
    locked_project,
    manages_project,
    project_scope,
    require_manager,
    visible_project,
)
from app.modules.projects.models import Project, ProjectMember
from app.modules.tasks.assignment import (
    Candidate,
    close_assignment,
    evaluate,
    replace_assignment,
    validate_candidate,
)
from app.modules.tasks.lifecycle import (
    TERMINAL_TASKS,
    lock_assignees,
    set_task_status,
    validate_task_transition,
)
from app.modules.tasks.models import Task, TaskRequiredSkill, task_code_sequence
from app.modules.workforce.locking import lock_employees
from app.modules.workforce.models import Employee, Skill

router = APIRouter(prefix="/api/projects/{project_id}/tasks", tags=["tasks"])
TaskStatus = Literal["TO_DO", "IN_PROGRESS", "IN_REVIEW", "DONE", "CANCELLED"]
Priority = Literal["LOW", "MEDIUM", "HIGH", "URGENT"]


class TaskFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    description: str | None = Field(default=None, max_length=4000)
    priority: Priority
    estimated_hours: Decimal = Field(gt=0, le=Decimal("9999.99"), decimal_places=2)
    due_date: date
    required_skill_ids: list[UUID] = Field(default_factory=list, max_length=100)


class TaskView(TaskFields):
    id: UUID
    task_code: str
    project_id: UUID
    assigned_employee_id: UUID | None
    status: TaskStatus
    completed_at: datetime | None


class TaskStatusChange(BaseModel):
    status: TaskStatus


OverrideReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]


class TaskEdit(TaskFields):
    override_reason: OverrideReason | None = None


class AssignmentChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: UUID | None
    override_reason: OverrideReason | None = None


def task_view(task: Task, skill_ids: list[UUID]) -> TaskView:
    return TaskView(
        id=task.id,
        task_code=task.task_code,
        project_id=task.project_id,
        title=task.title,
        description=task.description,
        priority=task.priority,
        estimated_hours=task.estimated_hours,
        due_date=task.due_date,
        required_skill_ids=skill_ids,
        assigned_employee_id=task.assigned_employee_id,
        status=task.status,
        completed_at=task.completed_at,
    )


def visible_tasks(project_id: UUID, actor: Actor):
    query = (
        select(Task)
        .join(Project, Task.project_id == Project.id)
        .where(Project.id == project_id)
    )
    if actor.role != "ADMIN":
        scope = Task.assigned_employee_id == actor.employee_id
        if actor.role == "TEAM_LEAD":
            scope = or_(Project.lead_employee_id == actor.employee_id, scope)
        query = query.where(project_scope(actor), scope)
    return query


async def skills_for_tasks(
    session: AsyncSession, tasks: list[Task]
) -> dict[UUID, list[UUID]]:
    skills: dict[UUID, list[UUID]] = defaultdict(list)
    if tasks:
        rows = await session.execute(
            select(TaskRequiredSkill.task_id, TaskRequiredSkill.skill_id)
            .where(TaskRequiredSkill.task_id.in_([task.id for task in tasks]))
            .order_by(TaskRequiredSkill.skill_id)
        )
        for task_id, skill_id in rows:
            skills[task_id].append(skill_id)
    return skills


async def require_skills(session: AsyncSession, skill_ids: list[UUID]) -> None:
    if skill_ids:
        found = set(
            await session.scalars(select(Skill.id).where(Skill.id.in_(skill_ids)))
        )
        if found != set(skill_ids):
            raise AppError(404, "SKILL_NOT_FOUND", "A required skill was not found.")


async def locked_task(session: AsyncSession, project_id: UUID, task_id: UUID) -> Task:
    task = await session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.project_id == project_id)
        .with_for_update()
    )
    if task is None:
        raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
    return task


def audit_task(session, request, actor, task, action, before=None, after=None):
    record_change(
        session,
        actor,
        UUID(request.state.request_id),
        action=action,
        entity_type="task",
        entity_id=task.id,
        before=before,
        after=after,
    )


@router.get("")
async def list_tasks(
    project_id: UUID,
    request: Request,
    actor: Actor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TaskView]:
    async with request.app.state.database.sessions() as session:
        await visible_project(session, project_id, actor)
        tasks = list(
            await session.scalars(
                visible_tasks(project_id, actor)
                .order_by(Task.task_code, Task.id)
                .offset(offset)
                .limit(limit)
            )
        )
        skills = await skills_for_tasks(session, tasks)
        return [task_view(task, skills[task.id]) for task in tasks]


@router.get("/{task_id}")
async def get_task(
    project_id: UUID, task_id: UUID, request: Request, actor: Actor
) -> TaskView:
    async with request.app.state.database.sessions() as session:
        await visible_project(session, project_id, actor)
        task = await session.scalar(
            visible_tasks(project_id, actor).where(Task.id == task_id)
        )
        if task is None:
            raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
        return task_view(task, (await skills_for_tasks(session, [task]))[task.id])


@router.post("", status_code=201)
@retry_transaction
async def create_task(
    project_id: UUID, body: TaskFields, request: Request, actor: Actor
) -> TaskView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        require_manager(user, employee_id, project)
        if project.status not in ("PLANNED", "ACTIVE"):
            raise AppError(
                409,
                "PROJECT_BLOCKS_TASK_CREATION",
                "The project is not accepting new tasks.",
            )
        skills = sorted(set(body.required_skill_ids))
        await require_skills(session, skills)
        number = await session.scalar(select(task_code_sequence.next_value()))
        task = Task(
            **body.model_dump(exclude={"required_skill_ids"}),
            task_code=f"TSK-{number:06d}",
            project_id=project_id,
            status="TO_DO",
            created_by=user.id,
        )
        session.add(task)
        await session.flush()
        session.add_all(
            TaskRequiredSkill(task_id=task.id, skill_id=skill_id) for skill_id in skills
        )
        result = task_view(task, skills)
        audit_task(
            session,
            request,
            actor,
            task,
            "TASK_CREATED",
            after=result.model_dump(mode="json"),
        )
        return result


@router.put("/{task_id}")
@retry_transaction
async def edit_task(
    project_id: UUID, task_id: UUID, body: TaskEdit, request: Request, actor: Actor
) -> TaskView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        require_manager(user, employee_id, project)
        task = await locked_task(session, project_id, task_id)
        if task.status in TERMINAL_TASKS:
            raise AppError(409, "TASK_CLOSED", "The task is closed.")
        current_skills = (await skills_for_tasks(session, [task]))[task.id]
        wanted = sorted(set(body.required_skill_ids))
        before = task_view(task, current_skills)
        override = None
        if task.assigned_employee_id is not None and (
            current_skills != wanted
            or task.due_date != body.due_date
            or task.estimated_hours != body.estimated_hours
        ):
            employees = await lock_employees(session, {task.assigned_employee_id})
            (candidate,) = await evaluate(
                session,
                list(employees.values()),
                task,
                body.due_date,
                body.estimated_hours,
                set(wanted),
            )
            validate_candidate(candidate, body.override_reason)
            if candidate.reasons:
                override = {
                    "reason": body.override_reason,
                    "violations": candidate.reasons,
                }
        if current_skills != wanted:
            await require_skills(session, wanted)
            removed = set(current_skills) - set(wanted)
            if removed:
                await session.execute(
                    delete(TaskRequiredSkill).where(
                        TaskRequiredSkill.task_id == task.id,
                        TaskRequiredSkill.skill_id.in_(removed),
                    )
                )
            session.add_all(
                TaskRequiredSkill(task_id=task.id, skill_id=skill_id)
                for skill_id in sorted(set(wanted) - set(current_skills))
            )
        for field, value in body.model_dump(
            exclude={"required_skill_ids", "override_reason"}
        ).items():
            setattr(task, field, value)
        result = task_view(task, wanted)
        if before != result:
            audit_task(
                session,
                request,
                actor,
                task,
                "TASK_UPDATED",
                before.model_dump(mode="json"),
                {
                    **result.model_dump(mode="json"),
                    **({"override": override} if override else {}),
                },
            )
        return result


@router.get("/{task_id}/recommendations")
async def recommend(
    project_id: UUID, task_id: UUID, request: Request, actor: Actor
) -> list[Candidate]:
    async with request.app.state.database.sessions() as session:
        project = await visible_project(session, project_id, actor)
        if not manages_project(actor.role, actor.employee_id, project):
            raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
        task = await session.scalar(
            select(Task).where(Task.project_id == project_id, Task.id == task_id)
        )
        if task is None:
            raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
        if project.status != "ACTIVE" or task.status in TERMINAL_TASKS:
            raise AppError(
                409, "TASK_NOT_ASSIGNABLE", "This task is unavailable for assignment."
            )
        query = select(Employee)
        if actor.role != "ADMIN":
            query = query.join(
                ProjectMember, ProjectMember.employee_id == Employee.id
            ).where(
                ProjectMember.project_id == project_id,
                ProjectMember.is_active.is_(True),
            )
        employees = list(await session.scalars(query))
        skills = (await skills_for_tasks(session, [task]))[task.id]
        candidates = await evaluate(
            session, employees, task, task.due_date, task.estimated_hours, set(skills)
        )
        return sorted(
            candidates,
            key=lambda item: (
                bool(set(item.reasons) - {"PROJECT_MEMBERSHIP_REQUIRED"}),
                not item.project_member,
                item.projected_utilization is None,
                item.projected_utilization or Decimal(0),
                -item.remaining_hours,
                item.employee_code,
            ),
        )


@router.put("/{task_id}/assignment")
@retry_transaction
async def assign(
    project_id: UUID,
    task_id: UUID,
    body: AssignmentChange,
    request: Request,
    actor: Actor,
) -> TaskView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, manager_id = await locked_project(session, project_id, user)
        require_manager(user, manager_id, project)
        task = await locked_task(session, project_id, task_id)
        if task.status in TERMINAL_TASKS or (
            body.employee_id is not None and project.status != "ACTIVE"
        ):
            raise AppError(
                409, "TASK_NOT_ASSIGNABLE", "This task is unavailable for assignment."
            )
        previous = task.assigned_employee_id
        skills = (await skills_for_tasks(session, [task]))[task.id]
        if previous == body.employee_id:
            return task_view(task, skills)
        employees = await lock_employees(
            session,
            {value for value in (previous, body.employee_id) if value is not None},
        )
        after = {
            "employee_id": str(body.employee_id) if body.employee_id else None,
            "status": "TO_DO",
        }
        if body.employee_id is not None:
            employee = employees.get(body.employee_id)
            if employee is None:
                raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
            (candidate,) = await evaluate(
                session,
                [employee],
                task,
                task.due_date,
                task.estimated_hours,
                set(skills),
            )
            validate_candidate(candidate, body.override_reason)
            if candidate.reasons:
                after["override"] = {
                    "reason": body.override_reason,
                    "violations": candidate.reasons,
                }
        before = {
            "employee_id": str(previous) if previous else None,
            "status": task.status,
        }
        await replace_assignment(session, task, body.employee_id, user.id)
        audit_task(
            session, request, actor, task, "TASK_ASSIGNMENT_CHANGED", before, after
        )
        return task_view(task, skills)


@router.put("/{task_id}/status")
@retry_transaction
async def change_status(
    project_id: UUID,
    task_id: UUID,
    body: TaskStatusChange,
    request: Request,
    actor: Actor,
) -> TaskView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        task = await locked_task(session, project_id, task_id)
        validate_task_transition(
            task,
            body.status,
            manager=manages_project(user.role, employee_id, project),
            employee_id=employee_id,
        )
        if body.status == "CANCELLED":
            await lock_assignees(session, [task])
            await close_assignment(session, task, datetime.now(UTC))
        set_task_status(
            session, actor, UUID(request.state.request_id), task, body.status
        )
        return task_view(task, (await skills_for_tasks(session, [task]))[task.id])
