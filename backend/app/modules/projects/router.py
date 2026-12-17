from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.service import record_change
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.projects.access import (
    locked_project,
    manages_project,
    project_scope,
    require_manager,
    visible_project,
)
from app.modules.projects.membership import activate_membership
from app.modules.projects.models import Project, ProjectMember, project_code_sequence
from app.modules.tasks.assignment import close_assignment
from app.modules.tasks.lifecycle import TERMINAL_TASKS, lock_assignees, set_task_status
from app.modules.tasks.models import Task
from app.modules.workforce.models import Employee

router = APIRouter(prefix="/api/projects", tags=["projects"])
ProjectStatus = Literal["PLANNED", "ACTIVE", "ON_HOLD", "COMPLETED", "CANCELLED"]
PROJECT_TRANSITIONS = {
    "PLANNED": {"ACTIVE", "CANCELLED"},
    "ACTIVE": {"ON_HOLD", "COMPLETED", "CANCELLED"},
    "ON_HOLD": {"ACTIVE", "CANCELLED"},
}
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class ProjectFields(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
    ]
    description: str | None = Field(default=None, max_length=4000)
    start_date: date
    due_date: date

    @model_validator(mode="after")
    def valid_dates(self):
        if self.due_date < self.start_date:
            raise ValueError("Due date must be on or after the start date.")
        return self


class LeadChange(BaseModel):
    lead_employee_id: UUID


class ProjectCreate(ProjectFields, LeadChange):
    pass


class ProjectView(ProjectFields, LeadChange):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_code: str
    status: ProjectStatus


class ProjectStatusChange(BaseModel):
    status: ProjectStatus
    expected_cancel_count: int | None = Field(default=None, ge=0)


class MemberView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    employee_id: UUID
    is_active: bool
    joined_at: datetime


class MemberDetail(MemberView):
    full_name: str
    employee_code: str


class MemberOption(BaseModel):
    employee_id: UUID
    full_name: str
    employee_code: str


def audit_project(session, request, actor, project, action, before=None, after=None):
    record_change(
        session,
        actor,
        UUID(request.state.request_id),
        action=action,
        entity_type="project",
        entity_id=project.id,
        before=before,
        after=after,
    )


def ensure_open(project: Project) -> None:
    if project.status in ("COMPLETED", "CANCELLED"):
        raise AppError(409, "PROJECT_CLOSED", "The project is closed.")


async def activate_member(
    session: AsyncSession,
    project: Project,
    employee_id: UUID,
    request: Request,
    actor: Actor,
) -> ProjectMember:
    employee = await session.get(Employee, employee_id, with_for_update=True)
    if employee is None or not employee.is_active:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Active employee not found.")
    member, previous = await activate_membership(
        session, project.id, employee_id, actor.user_id
    )
    if previous:
        return member
    before = (
        {"employee_id": str(employee_id), "is_active": False}
        if previous is False
        else None
    )
    audit_project(
        session,
        request,
        actor,
        project,
        "PROJECT_MEMBER_ADDED",
        before,
        {"employee_id": str(employee_id), "is_active": True},
    )
    return member


@router.get("")
async def list_projects(
    request: Request, actor: Actor, limit: Limit = 50, offset: Offset = 0
) -> list[ProjectView]:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    query = select(Project)
    if actor.role != "ADMIN":
        query = query.where(project_scope(actor))
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            query.order_by(Project.project_code, Project.id).offset(offset).limit(limit)
        )
        return [ProjectView.model_validate(row) for row in rows]


@router.post("", status_code=201)
@retry_transaction
async def create_project(
    body: ProjectCreate, request: Request, actor: Actor
) -> ProjectView:
    async with mutation(request, actor) as (session, _):
        lead = await session.get(Employee, body.lead_employee_id, with_for_update=True)
        if lead is None or not lead.is_active:
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Active employee not found.")
        number = await session.scalar(select(project_code_sequence.next_value()))
        project = Project(
            **body.model_dump(),
            project_code=f"PRJ-{number:06d}",
            created_by=actor.user_id,
            status="PLANNED",
        )
        session.add(project)
        await session.flush()
        result = ProjectView.model_validate(project)
        audit_project(
            session,
            request,
            actor,
            project,
            "PROJECT_CREATED",
            after=result.model_dump(mode="json"),
        )
        await activate_member(session, project, body.lead_employee_id, request, actor)
        return result


@router.get("/{project_id}")
async def get_project(project_id: UUID, request: Request, actor: Actor) -> ProjectView:
    async with request.app.state.database.sessions() as session:
        return ProjectView.model_validate(
            await visible_project(session, project_id, actor)
        )


@router.put("/{project_id}")
@retry_transaction
async def edit_project(
    project_id: UUID, body: ProjectFields, request: Request, actor: Actor
) -> ProjectView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        require_manager(user, employee_id, project)
        ensure_open(project)
        before = ProjectView.model_validate(project)
        for field, value in body.model_dump().items():
            setattr(project, field, value)
        result = ProjectView.model_validate(project)
        if before != result:
            audit_project(
                session,
                request,
                actor,
                project,
                "PROJECT_UPDATED",
                before.model_dump(mode="json"),
                result.model_dump(mode="json"),
            )
        return result


@router.put("/{project_id}/lead")
@retry_transaction
async def change_lead(
    project_id: UUID, body: LeadChange, request: Request, actor: Actor
) -> ProjectView:
    async with mutation(request, actor) as (session, user):
        project, _ = await locked_project(session, project_id, user)
        ensure_open(project)
        if project.lead_employee_id != body.lead_employee_id:
            previous = project.lead_employee_id
            await activate_member(
                session, project, body.lead_employee_id, request, actor
            )
            project.lead_employee_id = body.lead_employee_id
            audit_project(
                session,
                request,
                actor,
                project,
                "PROJECT_LEAD_CHANGED",
                {"lead_employee_id": str(previous)},
                {"lead_employee_id": str(body.lead_employee_id)},
            )
        return ProjectView.model_validate(project)


@router.get("/{project_id}/members")
async def list_members(
    project_id: UUID,
    request: Request,
    actor: Actor,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[MemberDetail]:
    async with request.app.state.database.sessions() as session:
        project = await visible_project(session, project_id, actor)
        if not manages_project(actor.role, actor.employee_id, project):
            raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
        members = await session.execute(
            select(ProjectMember, Employee.full_name, Employee.employee_code)
            .join(Employee, Employee.id == ProjectMember.employee_id)
            .where(ProjectMember.project_id == project_id)
            .order_by(ProjectMember.employee_id)
            .offset(offset)
            .limit(limit)
        )
        return [
            MemberDetail(
                **MemberView.model_validate(member).model_dump(),
                full_name=name,
                employee_code=code,
            )
            for member, name, code in members
        ]


@router.get("/{project_id}/member-options")
async def member_options(
    project_id: UUID,
    request: Request,
    actor: Actor,
    q: Annotated[str, Query(min_length=1, max_length=150)],
) -> list[MemberOption]:
    search = q.strip()
    async with request.app.state.database.sessions() as session:
        project = await visible_project(session, project_id, actor)
        if not manages_project(actor.role, actor.employee_id, project):
            raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
        if not search:
            return []
        options = select(Employee.id, Employee.full_name, Employee.employee_code).where(
            Employee.is_active.is_(True),
            or_(
                Employee.employee_code.icontains(search, autoescape=True),
                Employee.full_name.icontains(search, autoescape=True),
            ),
        )
        if actor.role == "TEAM_LEAD":
            led_members = (
                select(ProjectMember.employee_id)
                .join(Project, Project.id == ProjectMember.project_id)
                .where(
                    Project.lead_employee_id == actor.employee_id,
                    or_(
                        ProjectMember.is_active.is_(True),
                        ProjectMember.project_id == project_id,
                    ),
                )
            )
            options = options.where(Employee.id.in_(led_members))
        rows = await session.execute(
            options.order_by(Employee.full_name, Employee.id).limit(25)
        )
        return [
            MemberOption(employee_id=id_, full_name=name, employee_code=code)
            for id_, name, code in rows
        ]


@router.put("/{project_id}/members/{employee_id}")
@retry_transaction
async def add_member(
    project_id: UUID, employee_id: UUID, request: Request, actor: Actor
) -> MemberView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, manager_id = await locked_project(session, project_id, user)
        require_manager(user, manager_id, project)
        ensure_open(project)
        member = await activate_member(session, project, employee_id, request, actor)
        return MemberView.model_validate(member)


@router.delete("/{project_id}/members/{employee_id}", status_code=204)
@retry_transaction
async def remove_member(
    project_id: UUID, employee_id: UUID, request: Request, actor: Actor
) -> None:
    async with mutation(request, actor, admin=False) as (session, user):
        project, manager_id = await locked_project(session, project_id, user)
        require_manager(user, manager_id, project)
        ensure_open(project)
        if project.lead_employee_id == employee_id:
            raise AppError(
                409,
                "LEAD_MEMBERSHIP_REQUIRED",
                "The project lead must remain a member.",
            )
        member = await session.get(ProjectMember, (project_id, employee_id))
        if member is None or not member.is_active:
            return
        unfinished = await session.scalar(
            select(Task.id)
            .where(
                Task.project_id == project_id,
                Task.assigned_employee_id == employee_id,
                Task.status.not_in(TERMINAL_TASKS),
            )
            .limit(1)
        )
        if unfinished is not None:
            raise AppError(
                409, "MEMBER_HAS_TASKS", "Resolve the member's unfinished tasks first."
            )
        member.is_active = False
        audit_project(
            session,
            request,
            actor,
            project,
            "PROJECT_MEMBER_REMOVED",
            {"employee_id": str(employee_id), "is_active": True},
            {"employee_id": str(employee_id), "is_active": False},
        )


@router.put("/{project_id}/status")
@retry_transaction
async def change_status(
    project_id: UUID, body: ProjectStatusChange, request: Request, actor: Actor
) -> ProjectView:
    async with mutation(request, actor, admin=False) as (session, user):
        project, employee_id = await locked_project(session, project_id, user)
        require_manager(user, employee_id, project)
        previous = project.status
        if body.status not in PROJECT_TRANSITIONS.get(previous, ()):
            raise AppError(
                409,
                "INVALID_PROJECT_TRANSITION",
                "This project transition is unavailable.",
            )
        if body.status in ("COMPLETED", "CANCELLED"):
            open_tasks = select(Task).where(
                Task.project_id == project_id, Task.status.not_in(TERMINAL_TASKS)
            )
            if body.status == "COMPLETED":
                if await session.scalar(open_tasks.limit(1)) is not None:
                    raise AppError(
                        409,
                        "PROJECT_HAS_TASKS",
                        "Resolve unfinished tasks before completing the project.",
                    )
            else:
                tasks = list(
                    await session.scalars(
                        open_tasks.order_by(Task.id).with_for_update()
                    )
                )
                if (
                    body.expected_cancel_count is not None
                    and body.expected_cancel_count != len(tasks)
                ):
                    raise AppError(
                        409,
                        "CANCELLATION_PREVIEW_CHANGED",
                        "The number of unfinished tasks changed. Review the updated count before cancelling.",
                    )
                await lock_assignees(session, tasks)
                now = datetime.now(UTC)
                for task in tasks:
                    await close_assignment(session, task, now)
                    set_task_status(
                        session,
                        actor,
                        UUID(request.state.request_id),
                        task,
                        "CANCELLED",
                    )
        project.status = body.status
        audit_project(
            session,
            request,
            actor,
            project,
            "PROJECT_STATUS_CHANGED",
            {"status": previous},
            {"status": project.status},
        )
        return ProjectView.model_validate(project)
