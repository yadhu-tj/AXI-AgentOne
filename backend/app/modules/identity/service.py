import hmac
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Database
from app.core.unit_of_work import retry_transaction, unit_of_work
from app.modules.identity.models import AuthSession, User
from app.modules.identity.security import (
    SESSION_LIFETIME,
    ActorContext,
    access_identity,
    refresh_session_id,
    refresh_token,
    token_hash,
    unauthorized,
    verify_password,
)
from app.modules.workforce.models import Employee


def normalize_email(email: str) -> str:
    return email.strip().lower()


@retry_transaction
async def login(
    database: Database, email: str, password: str
) -> tuple[UUID, str, datetime]:
    async with database.sessions() as session:
        credentials = (
            await session.execute(
                select(User.id, User.password_hash).where(
                    func.lower(func.btrim(User.email)) == normalize_email(email)
                )
            )
        ).one_or_none()
    stored_hash = credentials.password_hash if credentials else None
    verified = await verify_password(password, stored_hash)
    if not credentials or not verified:
        raise unauthorized()

    async with unit_of_work(database.sessions) as session:
        user = await session.get(User, credentials.id, with_for_update=True)
        if not user or not user.is_active or user.password_hash != stored_hash:
            raise unauthorized()
        now = datetime.now(UTC)
        session_id = uuid4()
        secret = refresh_token(session_id)
        expiry = now + SESSION_LIFETIME
        session.add(
            AuthSession(
                id=session_id,
                user_id=user.id,
                refresh_token_hash=token_hash(secret),
                created_at=now,
                last_used_at=now,
                expires_at=expiry,
            )
        )
        return user.id, secret, expiry


@retry_transaction
async def use_refresh(
    database: Database, token: str, *, revoke: bool = False
) -> tuple[UUID, str, datetime] | None:
    session_id = refresh_session_id(token)
    async with unit_of_work(database.sessions) as session:
        user_id = await session.scalar(
            select(AuthSession.user_id).where(AuthSession.id == session_id)
        )
        if user_id is None:
            raise unauthorized()
        user, auth_session = await load_active_session(
            session, user_id, session_id, lock=True
        )
        if not hmac.compare_digest(auth_session.refresh_token_hash, token_hash(token)):
            raise unauthorized()
        now = datetime.now(UTC)
        if revoke:
            auth_session.revoked_at = now
            return None
        replacement = refresh_token(session_id)
        auth_session.refresh_token_hash = token_hash(replacement)
        auth_session.last_used_at = now
        return user.id, replacement, auth_session.expires_at


@retry_transaction
async def revoke_access_session(
    database: Database, key: str, token: str, expected_session_id: UUID | None
) -> None:
    user_id, session_id = access_identity(key, token)
    if expected_session_id is not None and session_id != expected_session_id:
        raise unauthorized()
    async with unit_of_work(database.sessions) as session:
        _, auth_session = await load_active_session(
            session, user_id, session_id, lock=True
        )
        auth_session.revoked_at = datetime.now(UTC)


async def load_active_session(
    session: AsyncSession, user_id: UUID, session_id: UUID, *, lock: bool
) -> tuple[User, AuthSession]:
    user = await session.get(
        User, user_id, with_for_update=lock, populate_existing=True
    )
    auth_session = await session.get(
        AuthSession, session_id, with_for_update=lock, populate_existing=True
    )
    if (
        not user
        or not user.is_active
        or not auth_session
        or auth_session.user_id != user_id
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= datetime.now(UTC)
    ):
        raise unauthorized()
    return user, auth_session


async def actor_for_token(session: AsyncSession, key: str, token: str) -> ActorContext:
    user_id, session_id = access_identity(key, token)
    result = (
        await session.execute(
            select(
                User.role, User.must_change_password, Employee.id.label("employee_id")
            )
            .join(AuthSession, AuthSession.user_id == User.id)
            .outerjoin(
                Employee, (Employee.user_id == User.id) & Employee.is_active.is_(True)
            )
            .where(
                User.id == user_id,
                User.is_active.is_(True),
                AuthSession.id == session_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > func.now(),
            )
        )
    ).one_or_none()
    if result is None:
        raise unauthorized()
    return ActorContext(
        user_id,
        session_id,
        result.role,
        result.employee_id,
        result.must_change_password,
    )
