from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.models import AuditLog
from app.modules.axi.models import AxiMessage, AxiSession
from app.modules.axi.service import (
    AXI_SWITCH,
    TextAgent,
    authorize_reasoning,
    runtime_enabled,
)
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.system_settings.models import SystemSetting

router = APIRouter(prefix="/api/axi", tags=["axi"])
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
        ]
        | None
    ) = None


class SessionView(SessionCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime
    last_activity_at: datetime
    closed_at: datetime | None


class TurnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sequence_number: int
    role: str
    content: str
    created_at: datetime


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


async def owned_session(
    session: AsyncSession, session_id: UUID, actor: Actor, *, lock: bool = False
) -> AxiSession:
    query = select(AxiSession).where(
        AxiSession.id == session_id, AxiSession.user_id == actor.user_id
    )
    if lock:
        query = query.with_for_update()
    row = await session.scalar(query)
    if row is None:
        raise AppError(404, "AXI_SESSION_NOT_FOUND", "AXI session not found.")
    return row


def require_open(row: AxiSession) -> None:
    if row.closed_at is not None:
        raise AppError(409, "AXI_SESSION_CLOSED", "This AXI session is closed.")


@router.get("/sessions")
async def sessions(
    request: Request, actor: Actor, limit: Limit = 50, offset: Offset = 0
) -> list[SessionView]:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            select(AxiSession)
            .where(AxiSession.user_id == actor.user_id)
            .order_by(AxiSession.last_activity_at.desc(), AxiSession.id)
            .offset(offset)
            .limit(limit)
        )
        return [SessionView.model_validate(row) for row in rows]


@router.post("/sessions", status_code=201)
@retry_transaction
async def create_session(
    body: SessionCreate, request: Request, actor: Actor
) -> SessionView:
    async with mutation(request, actor) as (session, user):
        row = AxiSession(
            user_id=user.id, title=body.title, last_activity_at=datetime.now(UTC)
        )
        session.add(row)
        await session.flush()
        return SessionView.model_validate(row)


@router.post("/sessions/{session_id}/close")
@retry_transaction
async def close_session(
    session_id: UUID, request: Request, actor: Actor
) -> SessionView:
    async with mutation(request, actor) as (session, _):
        row = await owned_session(session, session_id, actor, lock=True)
        if row.closed_at is None:
            row.closed_at = row.last_activity_at = datetime.now(UTC)
        return SessionView.model_validate(row)


@router.get("/sessions/{session_id}/messages")
async def messages(
    session_id: UUID,
    request: Request,
    actor: Actor,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[MessageView]:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        await owned_session(session, session_id, actor)
        rows = await session.scalars(
            select(AxiMessage)
            .where(AxiMessage.session_id == session_id)
            .order_by(AxiMessage.sequence_number)
            .offset(offset)
            .limit(limit)
        )
        return [MessageView.model_validate(row) for row in rows]


@retry_transaction
async def persist_turn(
    request: Request,
    actor: Actor,
    session_id: UUID,
    last: int,
    prompt: str,
    answer: str,
    tools: list[str],
) -> MessageView:
    async with mutation(request, actor) as (session, _):
        await authorize_reasoning(session, actor)
        row = await owned_session(session, session_id, actor, lock=True)
        require_open(row)
        latest = await session.scalar(
            select(func.max(AxiMessage.sequence_number)).where(
                AxiMessage.session_id == session_id
            )
        )
        if (latest or 0) != last:
            raise AppError(
                409,
                "AXI_SESSION_CHANGED",
                "The conversation changed. Retry with the updated history.",
                retryable=True,
            )
        assistant = AxiMessage(
            session_id=session_id,
            sequence_number=last + 2,
            role="ASSISTANT",
            content=answer,
            message_metadata={"reports": tools},
        )
        session.add_all(
            [
                AxiMessage(
                    session_id=session_id,
                    sequence_number=last + 1,
                    role="USER",
                    content=prompt,
                    input_mode="TEXT",
                ),
                assistant,
            ]
        )
        row.last_activity_at = datetime.now(UTC)
        await session.flush()
        return MessageView.model_validate(assistant)


@router.post("/sessions/{session_id}/messages", status_code=201)
async def send(
    session_id: UUID, body: TurnCreate, request: Request, actor: Actor
) -> MessageView:
    enforce_role(actor, "ADMIN")
    database = request.app.state.database
    agent: TextAgent = request.app.state.axi
    async with database.sessions() as session:
        await authorize_reasoning(session, actor)
        row = await owned_session(session, session_id, actor)
        require_open(row)
    if not agent.settings.axi_enabled or agent.provider is None:
        raise AppError(
            503, "AXI_DISABLED", "AXI is disabled or the text provider is unavailable."
        )
    if agent.turn_lock.locked():
        raise AppError(
            409, "AXI_BUSY", "An AXI turn is already in progress.", retryable=True
        )
    async with agent.turn_lock:
        async with database.sessions() as session:
            row = await owned_session(session, session_id, actor)
            require_open(row)
            recent = list(
                await session.scalars(
                    select(AxiMessage)
                    .where(AxiMessage.session_id == session_id)
                    .order_by(AxiMessage.sequence_number.desc())
                    .limit(8)
                )
            )
            last = recent[0].sequence_number if recent else 0
            history = [
                {"role": message.role.lower(), "content": message.content[:1000]}
                for message in reversed(recent)
            ]
        agent.reserve_turn(actor)
        try:
            answer, reports = await agent.answer(database, actor, history, body.content)
        except TimeoutError:
            raise AppError(
                504,
                "AXI_TURN_TIMEOUT",
                "AXI timed out while answering.",
                retryable=True,
            ) from None
        return await persist_turn(
            request, actor, session_id, last, body.content, answer, reports
        )


@router.get("/settings")
async def get_switch(request: Request, actor: Actor) -> Switch:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        return Switch(enabled=await runtime_enabled(session))


@router.put("/settings")
@retry_transaction
async def set_switch(body: Switch, request: Request, actor: Actor) -> Switch:
    async with mutation(request, actor, account_guard=True) as (session, user):
        row = await session.get(SystemSetting, AXI_SWITCH, with_for_update=True)
        previous = row is None or row.value is True
        if previous == body.enabled:
            return body
        if row is None:
            row = SystemSetting(key=AXI_SWITCH)
            session.add(row)
        row.value = body.enabled
        row.updated_by = user.id
        session.add(
            AuditLog(
                actor_user_id=user.id,
                action="AXI_SWITCH_CHANGED",
                entity_type="setting",
                entity_key=AXI_SWITCH,
                source="MANUAL",
                request_id=UUID(request.state.request_id),
                old_values={"enabled": previous},
                new_values={"enabled": body.enabled},
            )
        )
        return body
