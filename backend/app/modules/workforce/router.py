from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.service import record_change
from app.modules.identity.accounts import (
    Actor,
    account_view,
    audit_account,
    disable_account,
)
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.identity.models import User
from app.modules.leave.models import LeaveRequest
from app.modules.projects.models import Project
from app.modules.tasks.models import Task
from app.modules.workforce.models import (
    Department,
    Employee,
    EmployeeSkill,
    Skill,
    employee_code_sequence,
)

router = APIRouter(prefix="/api/workforce", tags=["workforce"])
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Search = Annotated[str, Query(max_length=150)]


class DepartmentFields(BaseModel):
    name: Name
    description: str | None = Field(default=None, max_length=2000)


class SkillFields(BaseModel):
    name: Name


class EmployeeFields(BaseModel):
    full_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
    ]
    department_id: UUID
    designation: Name
    weekly_capacity_hours: Decimal = Field(gt=0, le=168, decimal_places=2)
    weekly_buffer_hours: Decimal = Field(
        default=Decimal("0"), ge=0, le=168, decimal_places=2
    )
    joining_date: date

    @model_validator(mode="after")
    def validate_buffer(self):
        if self.weekly_buffer_hours > self.weekly_capacity_hours:
            raise ValueError("Weekly buffer cannot exceed capacity.")
        return self


class EmployeeCreate(EmployeeFields):
    user_id: UUID | None = None


class EmployeeSkillFields(BaseModel):
    skill_ids: list[UUID] = Field(max_length=100)


class DepartmentView(DepartmentFields):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_active: bool


class SkillView(SkillFields):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


class EmployeeView(EmployeeFields):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    user_id: UUID | None
    employee_code: str
    is_active: bool


def audit(
    request, actor, session, action, entity_type, entity_id, before=None, after=None
):
    record_change(
        session,
        actor,
        UUID(request.state.request_id),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before=before,
        after=after,
    )


async def department_for_write(
    session: AsyncSession, department_id: UUID
) -> Department:
    row = await session.get(Department, department_id, with_for_update=True)
    if row is None:
        raise AppError(404, "DEPARTMENT_NOT_FOUND", "Department not found.")
    return row


async def require_active_department(session: AsyncSession, department_id: UUID) -> None:
    department = await department_for_write(session, department_id)
    if not department.is_active:
        raise AppError(409, "DEPARTMENT_INACTIVE", "The department is inactive.")


async def employee_for_write(session: AsyncSession, employee_id: UUID) -> Employee:
    row = await session.get(Employee, employee_id, with_for_update=True)
    if row is None:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
    return row


@router.get("/departments")
async def list_departments(
    request: Request,
    actor: Actor,
    limit: Limit = 50,
    offset: Offset = 0,
    q: Search = "",
) -> list[DepartmentView]:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            select(Department)
            .where(Department.name.icontains(q.strip(), autoescape=True))
            .order_by(Department.name, Department.id)
            .offset(offset)
            .limit(limit)
        )
        return [DepartmentView.model_validate(row) for row in rows]


@router.post("/departments", status_code=201)
@retry_transaction
async def create_department(
    body: DepartmentFields, request: Request, actor: Actor
) -> DepartmentView:
    async with mutation(request, actor) as (session, _):
        row = Department(**body.model_dump())
        session.add(row)
        await session.flush()
        result = DepartmentView.model_validate(row)
        audit(
            request,
            actor,
            session,
            "DEPARTMENT_CREATED",
            "department",
            row.id,
            after=result.model_dump(mode="json"),
        )
        return result


@router.put("/departments/{department_id}")
@retry_transaction
async def edit_department(
    department_id: UUID, body: DepartmentFields, request: Request, actor: Actor
) -> DepartmentView:
    async with mutation(request, actor) as (session, _):
        row = await department_for_write(session, department_id)
        before = DepartmentView.model_validate(row)
        row.name, row.description = body.name, body.description
        result = DepartmentView.model_validate(row)
        if result != before:
            audit(
                request,
                actor,
                session,
                "DEPARTMENT_UPDATED",
                "department",
                row.id,
                before.model_dump(mode="json"),
                result.model_dump(mode="json"),
            )
        return result


@router.post("/departments/{department_id}/deactivate")
@retry_transaction
async def deactivate_department(
    department_id: UUID, request: Request, actor: Actor
) -> DepartmentView:
    async with mutation(request, actor) as (session, _):
        row = await department_for_write(session, department_id)
        if row.is_active:
            assigned = await session.scalar(
                select(Employee.id)
                .where(Employee.department_id == row.id, Employee.is_active.is_(True))
                .limit(1)
            )
            if assigned is not None:
                raise AppError(
                    409, "DEPARTMENT_IN_USE", "The department has active employees."
                )
            row.is_active = False
            audit(
                request,
                actor,
                session,
                "DEPARTMENT_DEACTIVATED",
                "department",
                row.id,
                {"is_active": True},
                {"is_active": False},
            )
        return DepartmentView.model_validate(row)


@router.get("/skills")
async def list_skills(
    request: Request,
    actor: Actor,
    limit: Limit = 50,
    offset: Offset = 0,
    q: Search = "",
) -> list[SkillView]:
    enforce_role(actor, "ADMIN", "TEAM_LEAD")
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            select(Skill)
            .where(Skill.name.icontains(q.strip(), autoescape=True))
            .order_by(Skill.name, Skill.id)
            .offset(offset)
            .limit(limit)
        )
        return [SkillView.model_validate(row) for row in rows]


@router.post("/skills", status_code=201)
@retry_transaction
async def create_skill(body: SkillFields, request: Request, actor: Actor) -> SkillView:
    async with mutation(request, actor) as (session, _):
        row = Skill(name=body.name)
        session.add(row)
        await session.flush()
        audit(
            request,
            actor,
            session,
            "SKILL_CREATED",
            "skill",
            row.id,
            after={"name": row.name},
        )
        return SkillView.model_validate(row)


@router.put("/skills/{skill_id}")
@retry_transaction
async def rename_skill(
    skill_id: UUID, body: SkillFields, request: Request, actor: Actor
) -> SkillView:
    async with mutation(request, actor) as (session, _):
        row = await session.get(Skill, skill_id, with_for_update=True)
        if row is None:
            raise AppError(404, "SKILL_NOT_FOUND", "Skill not found.")
        if row.name != body.name:
            audit(
                request,
                actor,
                session,
                "SKILL_RENAMED",
                "skill",
                row.id,
                {"name": row.name},
                {"name": body.name},
            )
            row.name = body.name
        return SkillView.model_validate(row)


@router.get("/employees")
async def list_employees(
    request: Request,
    actor: Actor,
    limit: Limit = 50,
    offset: Offset = 0,
    q: Search = "",
) -> list[EmployeeView]:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            select(Employee)
            .where(
                or_(
                    Employee.full_name.icontains(q.strip(), autoescape=True),
                    Employee.employee_code.icontains(q.strip(), autoescape=True),
                )
            )
            .order_by(Employee.employee_code, Employee.id)
            .offset(offset)
            .limit(limit)
        )
        return [EmployeeView.model_validate(row) for row in rows]


@router.get("/employees/{employee_id}")
async def employee_detail(
    employee_id: UUID, request: Request, actor: Actor
) -> EmployeeView:
    enforce_role(actor, "ADMIN", "TEAM_LEAD", "EMPLOYEE")
    if actor.role != "ADMIN" and actor.employee_id != employee_id:
        raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
    async with request.app.state.database.sessions() as session:
        row = await session.get(Employee, employee_id)
        if row is None:
            raise AppError(404, "EMPLOYEE_NOT_FOUND", "Employee not found.")
        return EmployeeView.model_validate(row)


@router.post("/employees", status_code=201)
@retry_transaction
async def create_employee(
    body: EmployeeCreate, request: Request, actor: Actor
) -> EmployeeView:
    targets = (body.user_id,) if body.user_id is not None else ()
    async with mutation(
        request, actor, account_guard=bool(targets), target_users=targets
    ) as (session, _):
        if body.user_id is not None:
            account = await session.get(User, body.user_id)
            if account is None or not account.is_active:
                raise AppError(404, "ACCOUNT_NOT_FOUND", "Active account not found.")
        await require_active_department(session, body.department_id)
        number = await session.scalar(select(employee_code_sequence.next_value()))
        row = Employee(employee_code=f"EMP-{number:06d}", **body.model_dump())
        session.add(row)
        await session.flush()
        result = EmployeeView.model_validate(row)
        audit(
            request,
            actor,
            session,
            "EMPLOYEE_CREATED",
            "employee",
            row.id,
            after=result.model_dump(mode="json"),
        )
        return result


@router.put("/employees/{employee_id}")
@retry_transaction
async def edit_employee(
    employee_id: UUID, body: EmployeeFields, request: Request, actor: Actor
) -> EmployeeView:
    async with mutation(request, actor) as (session, _):
        await require_active_department(session, body.department_id)
        row = await employee_for_write(session, employee_id)
        if not row.is_active:
            raise AppError(409, "EMPLOYEE_INACTIVE", "The employee is inactive.")
        before = EmployeeView.model_validate(row)
        for field, value in body.model_dump().items():
            setattr(row, field, value)
        result = EmployeeView.model_validate(row)
        if result != before:
            audit(
                request,
                actor,
                session,
                "EMPLOYEE_UPDATED",
                "employee",
                row.id,
                before.model_dump(mode="json"),
                result.model_dump(mode="json"),
            )
        return result


@router.get("/employees/{employee_id}/skills")
async def employee_skills(
    employee_id: UUID, request: Request, actor: Actor
) -> list[SkillView]:
    await employee_detail(employee_id, request, actor)
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            select(Skill)
            .join(EmployeeSkill)
            .where(EmployeeSkill.employee_id == employee_id)
            .order_by(Skill.name, Skill.id)
        )
        return [SkillView.model_validate(row) for row in rows]


@router.put("/employees/{employee_id}/skills")
@retry_transaction
async def replace_employee_skills(
    employee_id: UUID, body: EmployeeSkillFields, request: Request, actor: Actor
) -> EmployeeSkillFields:
    wanted = set(body.skill_ids)
    async with mutation(request, actor) as (session, _):
        if wanted:
            existing = set(
                await session.scalars(
                    select(Skill.id)
                    .where(Skill.id.in_(wanted))
                    .order_by(Skill.id)
                    .with_for_update()
                )
            )
            if existing != wanted:
                raise AppError(
                    404, "SKILL_NOT_FOUND", "A requested skill was not found."
                )
        row = await employee_for_write(session, employee_id)
        if not row.is_active:
            raise AppError(409, "EMPLOYEE_INACTIVE", "The employee is inactive.")
        current = set(
            await session.scalars(
                select(EmployeeSkill.skill_id).where(
                    EmployeeSkill.employee_id == employee_id
                )
            )
        )
        removed = current - wanted
        if removed:
            await session.execute(
                delete(EmployeeSkill).where(
                    EmployeeSkill.employee_id == employee_id,
                    EmployeeSkill.skill_id.in_(removed),
                )
            )
        session.add_all(
            EmployeeSkill(employee_id=employee_id, skill_id=skill_id)
            for skill_id in sorted(wanted - current)
        )
        if wanted != current:
            audit(
                request,
                actor,
                session,
                "EMPLOYEE_SKILLS_UPDATED",
                "employee",
                row.id,
                {"skill_ids": [str(value) for value in sorted(current)]},
                {"skill_ids": [str(value) for value in sorted(wanted)]},
            )
        return EmployeeSkillFields(skill_ids=sorted(wanted))


@router.post("/employees/{employee_id}/deactivate")
@retry_transaction
async def deactivate_employee(
    employee_id: UUID, request: Request, actor: Actor
) -> EmployeeView:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        linked = await session.scalar(
            select(Employee.user_id).where(Employee.id == employee_id)
        )
    targets = (linked,) if linked is not None else ()
    async with mutation(request, actor, account_guard=True, target_users=targets) as (
        session,
        _,
    ):
        row = await employee_for_write(session, employee_id)
        if row.user_id != linked:
            raise AppError(
                409,
                "ACCOUNT_LINK_CHANGED",
                "The account link changed. Retry the request.",
                retryable=True,
            )
        if not row.is_active:
            return EmployeeView.model_validate(row)
        blockers = (
            select(Task.id).where(
                Task.assigned_employee_id == row.id,
                Task.status.not_in(("DONE", "CANCELLED")),
            ),
            select(Project.id).where(
                Project.lead_employee_id == row.id,
                Project.status.not_in(("COMPLETED", "CANCELLED")),
            ),
            select(LeaveRequest.id).where(
                LeaveRequest.employee_id == row.id, LeaveRequest.status == "PENDING"
            ),
        )
        for query in blockers:
            if await session.scalar(query.limit(1)) is not None:
                raise AppError(
                    409,
                    "EMPLOYEE_IN_USE",
                    "Resolve unfinished tasks, project leadership, and pending leave first.",
                )
        if linked is not None:
            user = await session.get(User, linked)
            if user is not None and user.is_active:
                before = account_view(user)
                await disable_account(session, user)
                audit_account(
                    session, request, actor, user, "ACCOUNT_DEACTIVATED", before
                )
        row.is_active = False
        audit(
            request,
            actor,
            session,
            "EMPLOYEE_DEACTIVATED",
            "employee",
            row.id,
            {"is_active": True},
            {"is_active": False},
        )
        return EmployeeView.model_validate(row)
