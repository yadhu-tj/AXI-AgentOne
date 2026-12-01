import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import jwt
from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.errors import AppError

Role = Literal["ADMIN", "TEAM_LEAD", "EMPLOYEE"]
ACCESS_LIFETIME = timedelta(minutes=15)
SESSION_LIFETIME = timedelta(days=7)
ISSUER = "workforce-erp"
AUDIENCE = "workforce-erp-api"

_hasher = PasswordHasher()
_password_threads = CapacityLimiter(2)
# Use the same verification cost for an unknown email.
_dummy_hash = _hasher.hash(secrets.token_urlsafe(32))


@dataclass(frozen=True)
class ActorContext:
    user_id: UUID
    session_id: UUID
    role: Role
    employee_id: UUID | None
    must_change_password: bool


def unauthorized() -> AppError:
    return AppError(401, "INVALID_CREDENTIALS", "Authentication failed.")


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(_hasher.hash, password, limiter=_password_threads)


async def verify_password(password: str, stored_hash: str | None) -> bool:
    try:
        return await to_thread.run_sync(
            _hasher.verify,
            stored_hash or _dummy_hash,
            password,
            limiter=_password_threads,
        )
    except (InvalidHashError, VerificationError):
        return False


def refresh_token(session_id: UUID) -> str:
    return f"{session_id}.{secrets.token_urlsafe(32)}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def refresh_session_id(token: str) -> UUID:
    try:
        selector, secret = token.split(".", 1)
        if len(selector) != 36 or len(secret) != 43:
            raise ValueError
        return UUID(selector)
    except ValueError:
        raise unauthorized() from None


def issue_access(key: str, user_id: UUID, session_id: UUID, now: datetime) -> str:
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "jti": str(uuid4()),
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + ACCESS_LIFETIME,
            "type": "access",
        },
        key,
        algorithm="HS256",
    )


def access_identity(key: str, token: str) -> tuple[UUID, UUID]:
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={
                "require": ["sub", "sid", "jti", "iss", "aud", "iat", "exp", "type"]
            },
        )
        if claims["type"] != "access":
            raise ValueError
        UUID(claims["jti"])
        return UUID(claims["sub"]), UUID(claims["sid"])
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        raise unauthorized() from None
