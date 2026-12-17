from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.identity.security import ActorContext
from app.modules.projects.access import manages_project, visible_project
from app.modules.projects.models import ProjectMember
from app.modules.tasks.assignment import Candidate, evaluate
from app.modules.tasks.lifecycle import TERMINAL_TASKS
from app.modules.tasks.models import Task, TaskRequiredSkill
from app.modules.workforce.models import Employee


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


async def ranked_candidates(
    session: AsyncSession,
    actor: ActorContext,
    project_id: UUID,
    task_id: UUID,
    *,
    employee_id: UUID | None = None,
) -> list[Candidate]:
    """Return board order, including ineligible people and their reasons."""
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
    if employee_id is not None:
        query = query.where(Employee.id == employee_id)
    employees = list(await session.scalars(query))
    if employee_id is not None and not employees:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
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
