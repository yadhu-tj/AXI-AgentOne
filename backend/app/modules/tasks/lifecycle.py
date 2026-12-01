from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.audit.service import record_change
from app.modules.identity.security import ActorContext
from app.modules.tasks.models import Task
from app.modules.workforce.models import Employee

TERMINAL_TASKS = ("DONE", "CANCELLED")


async def lock_assignees(session: AsyncSession, tasks: list[Task]) -> None:
    assignees = {
        task.assigned_employee_id for task in tasks if task.assigned_employee_id
    }
    if assignees:
        await session.execute(
            select(Employee.id)
            .where(Employee.id.in_(assignees))
            .order_by(Employee.id)
            .with_for_update()
        )


def set_task_status(
    session: AsyncSession,
    actor: ActorContext,
    request_id: UUID,
    task: Task,
    status: str,
) -> None:
    previous = task.status
    task.status = status
    task.completed_at = datetime.now(UTC) if status == "DONE" else None
    record_change(
        session,
        actor,
        request_id,
        entity_type="task",
        entity_id=task.id,
        action="TASK_CANCELLED" if status == "CANCELLED" else "TASK_STATUS_CHANGED",
        before={"status": previous},
        after={
            "status": status,
            "completed_at": task.completed_at.isoformat()
            if task.completed_at
            else None,
        },
    )


def validate_task_transition(
    task: Task, status: str, *, manager: bool, employee_id: UUID | None
):
    if not manager and (
        employee_id is None or task.assigned_employee_id != employee_id
    ):
        raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
    if task.status in TERMINAL_TASKS:
        raise AppError(409, "INVALID_TASK_TRANSITION", "This task is already closed.")
    if status == "CANCELLED" or (
        task.status == "IN_REVIEW" and status in ("DONE", "IN_PROGRESS")
    ):
        permitted = manager
    elif (task.status, status) in (
        ("TO_DO", "IN_PROGRESS"),
        ("IN_PROGRESS", "IN_REVIEW"),
    ):
        permitted = employee_id is not None and task.assigned_employee_id == employee_id
    else:
        raise AppError(
            409, "INVALID_TASK_TRANSITION", "This transition is not available."
        )
    if not permitted:
        raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
