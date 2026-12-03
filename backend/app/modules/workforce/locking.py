from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.workforce.models import Employee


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
