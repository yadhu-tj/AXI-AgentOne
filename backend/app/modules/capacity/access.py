from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.orm import aliased

from app.core.errors import AppError
from app.modules.identity.authorization import enforce_role
from app.modules.identity.security import ActorContext
from app.modules.projects.models import Project, ProjectMember
from app.modules.workforce.models import Employee


def visible_employee(employee_id: UUID, actor: ActorContext):
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    query = select(Employee).where(Employee.id == employee_id)
    if actor.role == "ADMIN" or actor.employee_id == employee_id:
        return query
    if actor.role != "TEAM_LEAD":
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
    lead_membership = aliased(ProjectMember)
    return query.where(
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
