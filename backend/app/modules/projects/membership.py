from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.projects.models import ProjectMember


async def activate_membership(
    session: AsyncSession, project_id: UUID, employee_id: UUID, actor_id: UUID
) -> tuple[ProjectMember, bool | None]:
    """Activate membership while the caller holds the project and employee locks."""
    member = await session.get(ProjectMember, (project_id, employee_id))
    previous = member.is_active if member is not None else None
    if previous:
        return member, previous
    if member is None:
        member = ProjectMember(project_id=project_id, employee_id=employee_id)
        session.add(member)
    member.is_active = True
    member.added_by = actor_id
    member.joined_at = datetime.now(UTC)
    return member, previous
