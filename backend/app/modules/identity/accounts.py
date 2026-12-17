from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_change
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.identity.models import AuthSession, User
from app.modules.identity.router import AUTH_PATH, REFRESH_COOKIE, current_actor
from app.modules.identity.security import (
    ActorContext,
    Role,
    hash_password,
    unauthorized,
    verify_password,
)
from app.modules.identity.service import normalize_email
from app.modules.workforce.models import Employee

router = APIRouter(prefix="/api", tags=["identity"])
Actor = Annotated[ActorContext, Depends(current_actor)]
NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=1024)]


class AccountCreate(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    role: Role
    temporary_password: NewPassword
    employee_id: UUID | None = None


class RoleChange(BaseModel):
    role: Role


class PasswordReset(BaseModel):
    temporary_password: NewPassword


class PasswordChange(BaseModel):
    current_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: NewPassword


def account_view(user: User) -> dict:
    return {
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
    }


async def revoke_sessions(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def protect_last_admin(session: AsyncSession, user: User) -> None:
    if not user.is_active or user.role != "ADMIN":
        return
    alternative = await session.scalar(
        select(User.id)
        .where(User.id != user.id, User.is_active.is_(True), User.role == "ADMIN")
        .limit(1)
    )
    if alternative is None:
        raise AppError(
            409, "LAST_ADMIN", "At least one active administrator is required."
        )


async def disable_account(session: AsyncSession, user: User) -> None:
    await protect_last_admin(session, user)
    user.is_active = False
    await revoke_sessions(session, user.id)


async def target_account(session: AsyncSession, user_id: UUID) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found.")
    return user


def audit_account(session, request, actor, user, action, before=None):
    record_change(
        session,
        actor,
        UUID(request.state.request_id),
        action=action,
        entity_type="user",
        entity_id=user.id,
        before=before,
        after=account_view(user),
    )


def clear_refresh(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(
        REFRESH_COOKIE, path=AUTH_PATH, secure=True, httponly=True, samesite="strict"
    )


@router.get("/accounts")
async def list_accounts(
    request: Request,
    actor: Actor,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        users = await session.scalars(
            select(User).order_by(User.email, User.id).offset(offset).limit(limit)
        )
        return [{"id": user.id, **account_view(user)} for user in users]


@router.get("/admin/audit")
async def audit_entries(
    request: Request,
    actor: Actor,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        rows = await session.execute(
            select(
                AuditLog.id,
                AuditLog.created_at,
                AuditLog.action,
                AuditLog.entity_type,
                AuditLog.source,
                User.email.label("actor_email"),
            )
            .outerjoin(User, User.id == AuditLog.actor_user_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id)
            .offset(offset)
            .limit(limit)
        )
        return [dict(row) for row in rows.mappings()]


@router.post("/accounts", status_code=201)
@retry_transaction
async def create_account(body: AccountCreate, request: Request, actor: Actor):
    enforce_role(actor, "ADMIN")
    email = normalize_email(body.email)
    if (
        email.count("@") != 1
        or not all(email.split("@"))
        or any(c.isspace() for c in email)
    ):
        raise AppError(422, "INVALID_EMAIL", "Enter a valid email address.")
    password_hash = await hash_password(body.temporary_password.get_secret_value())
    async with mutation(request, actor, account_guard=True) as (session, _):
        employee = None
        if body.employee_id is not None:
            employee = await session.get(
                Employee, body.employee_id, with_for_update=True
            )
            if employee is None or not employee.is_active:
                raise AppError(404, "EMPLOYEE_NOT_FOUND", "Active employee not found.")
            if employee.user_id is not None:
                raise AppError(
                    409,
                    "ACCOUNT_ALREADY_LINKED",
                    "This employee already has an account.",
                )
        user = User(
            email=email,
            password_hash=password_hash,
            role=body.role,
            is_active=True,
            must_change_password=True,
        )
        session.add(user)
        await session.flush()
        if employee is not None:
            employee.user_id = user.id
            record_change(
                session,
                actor,
                UUID(request.state.request_id),
                action="EMPLOYEE_ACCOUNT_LINKED",
                entity_type="employee",
                entity_id=employee.id,
                before={"user_id": None},
                after={"user_id": str(user.id)},
            )
        audit_account(session, request, actor, user, "ACCOUNT_CREATED")
        return {"id": user.id, **account_view(user)}


@router.put("/accounts/{user_id}/role")
@retry_transaction
async def change_role(user_id: UUID, body: RoleChange, request: Request, actor: Actor):
    async with mutation(
        request, actor, account_guard=True, target_users=(user_id,)
    ) as (session, _):
        user = await target_account(session, user_id)
        if user.role != body.role:
            before = account_view(user)
            await protect_last_admin(session, user)
            user.role = body.role
            await revoke_sessions(session, user.id)
            audit_account(session, request, actor, user, "ACCOUNT_ROLE_CHANGED", before)
        return {"id": user.id, **account_view(user)}


@router.post("/accounts/{user_id}/deactivate")
@retry_transaction
async def deactivate_account(user_id: UUID, request: Request, actor: Actor):
    async with mutation(
        request, actor, account_guard=True, target_users=(user_id,)
    ) as (session, _):
        user = await target_account(session, user_id)
        if user.is_active:
            before = account_view(user)
            await disable_account(session, user)
            audit_account(session, request, actor, user, "ACCOUNT_DEACTIVATED", before)
        return {"id": user.id, **account_view(user)}


@router.post("/accounts/{user_id}/reset-password", status_code=204)
@retry_transaction
async def reset_password(
    user_id: UUID, body: PasswordReset, request: Request, actor: Actor
) -> None:
    enforce_role(actor, "ADMIN")
    password_hash = await hash_password(body.temporary_password.get_secret_value())
    async with mutation(
        request, actor, account_guard=True, target_users=(user_id,)
    ) as (session, _):
        user = await target_account(session, user_id)
        before = account_view(user)
        user.password_hash = password_hash
        user.must_change_password = True
        await revoke_sessions(session, user.id)
        audit_account(session, request, actor, user, "ACCOUNT_PASSWORD_RESET", before)


@router.post("/auth/logout-all", status_code=204)
@retry_transaction
async def logout_all(request: Request, response: Response, actor: Actor) -> None:
    async with mutation(request, actor, admin=False) as (session, user):
        await revoke_sessions(session, user.id)
        audit_account(session, request, actor, user, "ACCOUNT_SESSIONS_REVOKED")
    clear_refresh(response)


@router.post("/auth/change-password", status_code=204)
@retry_transaction
async def change_password(
    body: PasswordChange, request: Request, response: Response, actor: Actor
) -> None:
    async with request.app.state.database.sessions() as session:
        previous = await session.scalar(
            select(User.password_hash).where(User.id == actor.user_id)
        )
    if not await verify_password(body.current_password.get_secret_value(), previous):
        raise unauthorized()
    if body.current_password.get_secret_value() == body.new_password.get_secret_value():
        raise AppError(422, "PASSWORD_UNCHANGED", "Choose a different password.")
    password_hash = await hash_password(body.new_password.get_secret_value())
    async with mutation(request, actor, admin=False) as (session, user):
        if user.password_hash != previous:
            raise unauthorized()
        before = account_view(user)
        user.password_hash = password_hash
        user.must_change_password = False
        await revoke_sessions(session, user.id)
        audit_account(session, request, actor, user, "ACCOUNT_PASSWORD_CHANGED", before)
    clear_refresh(response)
