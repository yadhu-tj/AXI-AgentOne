from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.calendar import IST
from app.core.errors import AppError
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_change
from app.modules.axi.memory import Display
from app.modules.axi.models import AxiMessage, AxiSession
from app.modules.axi.sessions import (
    append_turn,
    last_sequence,
    owned_session,
    require_open,
)
from app.modules.capacity.service import week_start
from app.modules.identity.security import ActorContext
from app.modules.pending_actions.models import PendingAction
from app.modules.pending_actions.schemas import (
    ActionOutcome,
    ActionStatus,
    ActionType,
    AssignmentSnapshot,
    PendingActionView,
)
from app.modules.projects.membership import activate_membership
from app.modules.projects.models import Project, ProjectMember
from app.modules.search import match_reference
from app.modules.tasks.assignment import (
    Candidate,
    evaluate,
    replace_assignment,
    validate_candidate,
)
from app.modules.tasks.models import Task, TaskRequiredSkill
from app.modules.workforce.locking import lock_employees
from app.modules.workforce.models import Employee

PROPOSAL_TTL = timedelta(minutes=15)


@dataclass(frozen=True)
class AssignmentTarget:
    project: Project
    task: Task
    employee: Employee
    required_skills: list[UUID]
    candidate: Candidate


def snapshot_of(action: PendingAction) -> AssignmentSnapshot | None:
    try:
        return AssignmentSnapshot.model_validate(action.payload)
    except ValidationError:
        return None


def view(action: PendingAction) -> PendingActionView:
    status = action.status
    result = (
        ActionOutcome.model_validate(action.execution_result)
        if action.execution_result
        else None
    )
    if status == "PENDING" and action.expires_at <= datetime.now(UTC):
        status = "EXPIRED"
        result = ActionOutcome(code="PROPOSAL_EXPIRED")
    return PendingActionView(
        id=action.id,
        session_id=action.session_id,
        client_request_id=action.client_request_id,
        action_type=action.action_type,
        status=status,
        proposal=snapshot_of(action),
        created_at=action.created_at,
        expires_at=action.expires_at,
        resolved_at=action.resolved_at,
        confirmation_method=action.confirmation_method,
        result=result,
    )


async def inspect_target(
    session: AsyncSession,
    task_id: UUID,
    employee_id: UUID,
    action_type: ActionType,
    expected: AssignmentSnapshot | None = None,
) -> AssignmentTarget:
    project_id = await session.scalar(select(Task.project_id).where(Task.id == task_id))
    if project_id is None:
        raise AppError(404, "TASK_NOT_FOUND", "Task not found.")
    project = await session.get(Project, project_id, with_for_update=True)
    task = await session.get(Task, task_id, with_for_update=True)
    if project is None or task is None or task.project_id != project_id:
        raise AppError(
            409, "TASK_CHANGED", "The task changed. Create another proposal."
        )
    if (
        project.status != "ACTIVE"
        or task.status != "TO_DO"
        or task.assigned_employee_id is not None
    ):
        raise AppError(
            409,
            "TASK_NOT_ASSIGNABLE",
            "Select an unassigned task in an active project.",
        )
    employee = (await lock_employees(session, {employee_id})).get(employee_id)
    if employee is None:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
    skills = list(
        await session.scalars(
            select(TaskRequiredSkill.skill_id)
            .where(TaskRequiredSkill.task_id == task_id)
            .order_by(TaskRequiredSkill.skill_id)
        )
    )
    if expected is not None and (
        project.id != expected.project_id
        or task.title != expected.task_title
        or task.due_date != expected.due_date
        or task.estimated_hours != expected.estimated_hours
        or skills != expected.required_skill_ids
    ):
        raise AppError(
            409, "TASK_CHANGED", "The task changed. Create another proposal."
        )
    if task.due_date < week_start(datetime.now(IST).date()):
        raise AppError(
            409,
            "PAST_DUE_WEEK",
            "Update the deadline before assigning work from a past week.",
        )
    (candidate,) = await evaluate(
        session, [employee], task, task.due_date, task.estimated_hours, set(skills)
    )
    add_membership = action_type == "ADD_MEMBER_AND_ASSIGN_TASK"
    validate_candidate(candidate, None, add_membership=add_membership)
    if expected is None and add_membership and candidate.project_member:
        raise AppError(
            409,
            "EMPLOYEE_ALREADY_MEMBER",
            "Use a standard assignment for an existing member.",
        )
    return AssignmentTarget(project, task, employee, skills, candidate)


def resolve_action(
    session: AsyncSession,
    action: PendingAction,
    status: ActionStatus,
    outcome: ActionOutcome,
    request_id: UUID,
    actor: ActorContext | None,
) -> None:
    action.status = status
    action.resolved_at = datetime.now(UTC)
    action.execution_result = outcome.model_dump(mode="json", exclude_none=True)
    if status in ("FAILED", "EXPIRED"):
        action.failure_reason = outcome.code
    session.add(
        AuditLog(
            actor_user_id=actor.user_id if actor else None,
            action=f"PENDING_ACTION_{status}",
            entity_type="pending_action",
            entity_id=action.id,
            request_id=request_id,
            pending_action_id=action.id,
            source="AXI" if actor else "SYSTEM",
            old_values={"status": "PENDING"},
            new_values={"status": status, "result": action.execution_result},
        )
    )


def expire_if_due(
    session: AsyncSession,
    action: PendingAction,
    request_id: UUID,
    actor: ActorContext | None = None,
) -> bool:
    if action.status == "PENDING" and action.expires_at <= datetime.now(UTC):
        resolve_action(
            session,
            action,
            "EXPIRED",
            ActionOutcome(code="PROPOSAL_EXPIRED"),
            request_id,
            actor,
        )
        return True
    return False


async def pending_for_session(
    session: AsyncSession, session_id: UUID
) -> PendingAction | None:
    return await session.scalar(
        select(PendingAction)
        .where(
            PendingAction.session_id == session_id,
            PendingAction.status == "PENDING",
        )
        .with_for_update()
    )


async def close_session_proposal(
    session: AsyncSession, row: AxiSession, actor: ActorContext, request_id: UUID
) -> None:
    action = await pending_for_session(session, row.id)
    if action is not None and not expire_if_due(session, action, request_id, actor):
        resolve_action(
            session,
            action,
            "REJECTED",
            ActionOutcome(code="AXI_SESSION_CLOSED"),
            request_id,
            actor,
        )


async def lock_owned_action(
    session: AsyncSession, action_id: UUID, actor: ActorContext
) -> tuple[AxiSession, PendingAction]:
    query = select(PendingAction).where(
        PendingAction.id == action_id, PendingAction.requested_by == actor.user_id
    )
    session_id = await session.scalar(query.with_only_columns(PendingAction.session_id))
    if session_id is None:
        raise AppError(404, "PENDING_ACTION_NOT_FOUND", "Pending action not found.")
    row = await owned_session(session, session_id, actor, lock=True)
    action = await session.scalar(query.with_for_update())
    if action is None:
        raise AppError(404, "PENDING_ACTION_NOT_FOUND", "Pending action not found.")
    return row, action


async def resolve_codes(
    session: AsyncSession, task_code: str, employee_code: str
) -> tuple[UUID, UUID]:
    task_id = await session.scalar(select(Task.id).where(Task.task_code == task_code))
    if task_id is None:
        raise AppError(404, "TASK_NOT_FOUND", "Task code not found.")
    employee_id = await session.scalar(
        select(Employee.id).where(Employee.employee_code == employee_code)
    )
    if employee_id is None:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee code not found.")
    return task_id, employee_id


async def resolve_assignment_names(
    session: AsyncSession, task: str, employee: str
) -> tuple[UUID, UUID]:
    async def resolve(model, name, code, fragment, label):
        search = fragment.removeprefix("the ") if label == "task" else fragment
        matches = list(
            await session.scalars(
                select(model.id).where(match_reference(name, code, search)).limit(2)
            )
        )
        if len(matches) != 1:
            message = (
                f"{label.title()} was not found."
                if not matches
                else f"More than one {label} matches. Use its full name or code."
            )
            raise AppError(
                422,
                "AXI_ASSIGNMENT_CLARIFICATION",
                f"{message} You can also use Draft assignment to choose it.",
            )
        return matches[0]

    return (
        await resolve(Task, Task.title, Task.task_code, task, "task"),
        await resolve(
            Employee, Employee.full_name, Employee.employee_code, employee, "employee"
        ),
    )


async def infer_assignment_type(
    session, row, request_id, task_id, employee_id
) -> ActionType:
    previous = await session.scalar(
        select(PendingAction.action_type).where(
            PendingAction.session_id == row.id,
            PendingAction.client_request_id == request_id,
        )
    )
    if previous is not None:
        return previous
    membership = await session.scalar(
        select(ProjectMember.is_active)
        .join(Task, Task.project_id == ProjectMember.project_id)
        .where(
            Task.id == task_id,
            ProjectMember.employee_id == employee_id,
        )
    )
    return "ASSIGN_TASK" if membership else "ADD_MEMBER_AND_ASSIGN_TASK"


async def existing_proposal(
    session: AsyncSession,
    row: AxiSession,
    actor: ActorContext,
    client_request_id: UUID,
    action_type: ActionType,
    task_id: UUID,
    employee_id: UUID,
    request_id: UUID,
) -> tuple[AxiMessage, PendingAction] | None:
    action = await session.scalar(
        select(PendingAction)
        .where(
            PendingAction.session_id == row.id,
            PendingAction.client_request_id == client_request_id,
            PendingAction.requested_by == actor.user_id,
        )
        .with_for_update()
    )
    if action is None:
        return None
    snapshot = snapshot_of(action)
    if (
        snapshot is None
        or action.action_type != action_type
        or snapshot.task_id != task_id
        or snapshot.employee_id != employee_id
    ):
        raise AppError(
            409,
            "PROPOSAL_REQUEST_ID_REUSED",
            "This request ID belongs to a different proposal.",
        )
    message = await session.scalar(
        select(AxiMessage).where(
            AxiMessage.session_id == row.id,
            AxiMessage.role == "ASSISTANT",
            AxiMessage.message_metadata["pending_action_id"].as_string()
            == str(action.id),
        )
    )
    if message is None:
        raise AppError(
            409,
            "PROPOSAL_CHAT_HISTORY_MISSING",
            "Find the original proposal under pending actions.",
        )
    expire_if_due(session, action, request_id, actor)
    return message, action


async def prepare_proposal(
    session: AsyncSession,
    row: AxiSession,
    actor: ActorContext,
    client_request_id: UUID,
    action_type: ActionType,
    task_id: UUID,
    employee_id: UUID,
    request_id: UUID,
    prompt: str,
) -> tuple[AxiMessage, PendingAction]:
    require_open(row)
    pending = await pending_for_session(session, row.id)
    if pending is not None:
        if not expire_if_due(session, pending, request_id, actor):
            raise AppError(
                409,
                "AXI_PROPOSAL_PENDING",
                "Resolve the existing proposal first.",
                details={"pending_action_id": str(pending.id)},
            )
        await session.flush()
    target = await inspect_target(session, task_id, employee_id, action_type)
    snapshot = AssignmentSnapshot(
        task_id=task_id,
        task_code=target.task.task_code,
        task_title=target.task.title,
        project_id=target.project.id,
        project_name=target.project.name,
        employee_id=employee_id,
        employee_code=target.employee.employee_code,
        employee_name=target.employee.full_name,
        due_date=target.task.due_date,
        estimated_hours=target.task.estimated_hours,
        required_skill_ids=target.required_skills,
        remaining_hours=target.candidate.remaining_hours,
        projected_remaining_hours=target.candidate.projected_remaining_hours,
    )
    now = datetime.now(UTC)
    action = PendingAction(
        session_id=row.id,
        client_request_id=client_request_id,
        requested_by=actor.user_id,
        action_type=action_type,
        status="PENDING",
        payload=snapshot.model_dump(mode="json"),
        created_at=now,
        expires_at=now + PROPOSAL_TTL,
    )
    session.add(action)
    await session.flush()
    record_change(
        session,
        actor,
        request_id,
        action="PENDING_ACTION_CREATED",
        entity_type="pending_action",
        entity_id=action.id,
        source="AXI",
        pending_action_id=action.id,
        after={
            "status": "PENDING",
            "action_type": action_type,
            "task_id": str(task_id),
            "employee_id": str(employee_id),
        },
    )
    operation = (
        "Add the employee to the project and assign"
        if action_type == "ADD_MEMBER_AND_ASSIGN_TASK"
        else "Assign"
    )
    message = await append_turn(
        session,
        row,
        await last_sequence(session, row.id),
        prompt,
        f"Proposal ready. {operation} {snapshot.task_code} to {snapshot.employee_name} "
        f"({snapshot.employee_code}). Review the proposal and confirm to apply it.",
        {"pending_action_id": str(action.id)},
        Display.tasks((task_id,), snapshot.project_id).candidates((employee_id,)),
    )
    return message, action


async def confirm_action(
    session: AsyncSession,
    action_id: UUID,
    actor: ActorContext,
    request_id: UUID,
) -> PendingAction:
    row, action = await lock_owned_action(session, action_id, actor)
    return await confirm_locked_action(
        session, row, action, actor, request_id, method="UI"
    )


async def confirm_locked_action(
    session: AsyncSession,
    row: AxiSession,
    action: PendingAction,
    actor: ActorContext,
    request_id: UUID,
    *,
    method: Literal["UI", "VOICE"],
) -> PendingAction:
    if action.status != "PENDING" or expire_if_due(session, action, request_id, actor):
        return action
    if row.closed_at is not None:
        resolve_action(
            session,
            action,
            "REJECTED",
            ActionOutcome(code="AXI_SESSION_CLOSED"),
            request_id,
            actor,
        )
        return action
    snapshot = snapshot_of(action)
    try:
        if snapshot is None:
            raise AppError(409, "PROPOSAL_INVALID", "Create another proposal.")
        target = await inspect_target(
            session,
            snapshot.task_id,
            snapshot.employee_id,
            action.action_type,
            expected=snapshot,
        )
    except AppError as error:
        if not expire_if_due(session, action, request_id, actor):
            details = (
                error.details
                if error.code == "EMPLOYEE_INELIGIBLE" and error.details
                else {}
            )
            resolve_action(
                session,
                action,
                "FAILED",
                ActionOutcome(
                    code=error.code,
                    eligibility_reasons=details.get("reasons"),
                    missing_skill_ids=details.get("missing_skill_ids"),
                ),
                request_id,
                actor,
            )
        return action
    if expire_if_due(session, action, request_id, actor):
        return action
    membership_added = not target.candidate.project_member
    if membership_added:
        _, previous = await activate_membership(
            session, target.project.id, target.employee.id, actor.user_id
        )
        record_change(
            session,
            actor,
            request_id,
            action="PROJECT_MEMBER_ADDED",
            entity_type="project",
            entity_id=target.project.id,
            source="AXI",
            pending_action_id=action.id,
            before={"employee_id": str(target.employee.id), "is_active": False}
            if previous is False
            else None,
            after={"employee_id": str(target.employee.id), "is_active": True},
        )
    assignment = await replace_assignment(
        session, target.task, target.employee.id, actor.user_id
    )
    assert assignment is not None
    record_change(
        session,
        actor,
        request_id,
        action="TASK_ASSIGNMENT_CHANGED",
        entity_type="task",
        entity_id=target.task.id,
        source="AXI",
        pending_action_id=action.id,
        before={"employee_id": None, "status": "TO_DO"},
        after={"employee_id": str(target.employee.id), "status": target.task.status},
    )
    action.confirmed_by = actor.user_id
    action.confirmation_method = method
    resolve_action(
        session,
        action,
        "EXECUTED",
        ActionOutcome(
            code="ASSIGNMENT_EXECUTED",
            assignment_id=assignment.id,
            task_id=target.task.id,
            employee_id=target.employee.id,
            membership_added=membership_added,
        ),
        request_id,
        actor,
    )
    return action
