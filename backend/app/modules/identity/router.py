from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr

from app.core.config import Settings
from app.core.database import Database
from app.core.errors import AppError
from app.modules.identity.security import (
    ACCESS_LIFETIME,
    ActorContext,
    issue_access,
    refresh_session_id,
    unauthorized,
)
from app.modules.identity.service import (
    actor_for_token,
    login,
    revoke_access_session,
    use_refresh,
)

AUTH_PATH = "/api/auth"
REFRESH_COOKIE = "erp_refresh"
router = APIRouter(prefix=AUTH_PATH, tags=["identity"])
bearer = HTTPBearer(auto_error=False)


class LoginBody(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: SecretStr = Field(min_length=1, max_length=1024)


def signing_key(settings: Settings) -> str:
    if settings.auth_signing_key is None:
        raise AppError(503, "AUTH_UNAVAILABLE", "Authentication is unavailable.")
    return settings.auth_signing_key.get_secret_value()


def check_origin(request: Request, settings: Settings) -> None:
    if request.headers.getlist("origin") != [settings.auth_origin]:
        raise AppError(403, "ORIGIN_FORBIDDEN", "The request origin is not allowed.")


def token_response(response: Response, key: str, user_id, token: str, expires_at):
    now = datetime.now(UTC)
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=int((expires_at - now).total_seconds()),
        path=AUTH_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return {
        "access_token": issue_access(key, user_id, refresh_session_id(token), now),
        "token_type": "bearer",
        "expires_in": int(ACCESS_LIFETIME.total_seconds()),
    }


async def current_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> ActorContext:
    if credentials is None:
        raise unauthorized()
    database: Database = request.app.state.database
    async with database.sessions() as session:
        return await actor_for_token(
            session, signing_key(request.app.state.settings), credentials.credentials
        )


@router.post("/login")
async def login_endpoint(body: LoginBody, request: Request, response: Response):
    settings: Settings = request.app.state.settings
    check_origin(request, settings)
    key = signing_key(settings)
    result = await login(
        request.app.state.database, body.email, body.password.get_secret_value()
    )
    return token_response(response, key, *result)


@router.post("/refresh")
async def refresh_endpoint(request: Request, response: Response):
    settings: Settings = request.app.state.settings
    check_origin(request, settings)
    key = signing_key(settings)
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise unauthorized()
    result = await use_refresh(request.app.state.database, token)
    assert result is not None
    return token_response(response, key, *result)


@router.post("/logout", status_code=204)
async def logout_endpoint(
    request: Request,
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    settings = request.app.state.settings
    check_origin(request, settings)
    database: Database = request.app.state.database
    token = request.cookies.get(REFRESH_COOKIE)
    revoked = False
    if token:
        try:
            await use_refresh(database, token, revoke=True)
            revoked = True
        except AppError as error:
            if error.status_code != 401 or credentials is None:
                raise
    if credentials is not None and not revoked:
        await revoke_access_session(
            database,
            signing_key(settings),
            credentials.credentials,
            refresh_session_id(token) if token else None,
        )
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(
        REFRESH_COOKIE, path=AUTH_PATH, secure=True, httponly=True, samesite="strict"
    )


@router.get("/me")
async def me(
    response: Response, actor: Annotated[ActorContext, Depends(current_actor)]
):
    response.headers["Cache-Control"] = "no-store"
    return actor
