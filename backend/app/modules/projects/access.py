from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.identity.authorization import enforce_role
from app.modules.identity.models import User
from app.modules.identity.security import ActorContext
from app.modules.projects.models import Project, ProjectMember
from app.modules.workforce.models import Employee


def project_scope(actor: ActorContext):
    return exists().where(
        ProjectMember.project_id == Project.id,
        ProjectMember.employee_id == actor.employee_id,
        ProjectMember.is_active.is_(True),
    )


async def visible_project(
    session: AsyncSession, project_id: UUID, actor: ActorContext
) -> Project:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    query = select(Project).where(Project.id == project_id)
    if actor.role != "ADMIN":
        query = query.where(project_scope(actor))
    project = await session.scalar(query)
    if project is None:
        raise AppError(404, "PROJECT_NOT_FOUND", "Project not found.")
    return project


def manages_project(role: str, employee_id: UUID | None, project: Project) -> bool:
    return role == "ADMIN" or (
        role == "TEAM_LEAD" and employee_id == project.lead_employee_id
    )


async def locked_project(
    session: AsyncSession, project_id: UUID, user: User
) -> tuple[Project, UUID | None]:
    if user.must_change_password:
        raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
    project = await session.get(Project, project_id, with_for_update=True)
    if project is None:
        raise AppError(404, "PROJECT_NOT_FOUND", "Project not found.")
    employee_id = await session.scalar(
        select(Employee.id)
        .join(ProjectMember, ProjectMember.employee_id == Employee.id)
        .where(
            Employee.user_id == user.id,
            Employee.is_active.is_(True),
            ProjectMember.project_id == project_id,
            ProjectMember.is_active.is_(True),
        )
    )
    if employee_id is None and user.role != "ADMIN":
        raise AppError(404, "PROJECT_NOT_FOUND", "Project not found.")
    return project, employee_id


def require_manager(user: User, employee_id: UUID | None, project: Project) -> None:
    if not manages_project(user.role, employee_id, project):
        raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
