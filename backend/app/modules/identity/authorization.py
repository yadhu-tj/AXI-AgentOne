from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import Request
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import unit_of_work
from app.modules.identity.models import User
from app.modules.identity.security import ActorContext, Role
from app.modules.identity.service import load_active_session


def enforce_role(actor: ActorContext, *roles: Role) -> None:
    if actor.must_change_password or actor.role not in roles:
        raise AppError(403, "FORBIDDEN", "This operation is forbidden.")


async def lock_account_changes(session: AsyncSession) -> None:
    await session.execute(text("SELECT pg_advisory_xact_lock(769303, 1)"))


@asynccontextmanager
async def mutation(
    request: Request,
    actor: ActorContext,
    *,
    admin: bool = True,
    account_guard: bool = False,
    target_users: tuple[UUID, ...] = (),
) -> AsyncIterator[tuple[AsyncSession, User]]:
    if admin:
        enforce_role(actor, "ADMIN")
    try:
        async with unit_of_work(request.app.state.database.sessions) as session:
            if account_guard:
                await lock_account_changes(session)
            if target_users:
                await session.execute(
                    select(User.id)
                    .where(User.id.in_({actor.user_id, *target_users}))
                    .order_by(User.id)
                    .with_for_update()
                )
            user, _ = await load_active_session(
                session, actor.user_id, actor.session_id, lock=True
            )
            if admin and (user.role != "ADMIN" or user.must_change_password):
                raise AppError(403, "FORBIDDEN", "This operation is forbidden.")
            yield session, user
    except IntegrityError as error:
        if error.orig.sqlstate == "23505":
            raise AppError(
                409, "ALREADY_EXISTS", "A record with that value already exists."
            ) from None
        raise
