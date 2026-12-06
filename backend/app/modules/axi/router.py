from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select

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
from app.modules.axi.sessions import (
    append_turn,
    last_sequence,
    owned_session,
    require_open,
)
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.pending_actions.schemas import (
    ActionType,
    AssignmentProposal,
    PendingActionView,
    proposal_command,
    request_key_required,
)
from app.modules.pending_actions.service import (
    close_session_proposal,
    existing_proposal,
    prepare_proposal,
    resolve_codes,
    view,
)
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
    client_request_id: UUID | None = None
    proposal: AssignmentProposal | None = None


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sequence_number: int
    role: str
    content: str
    created_at: datetime
    pending_action_id: UUID | None


class ProposalTurnView(MessageView):
    pending_action: PendingActionView


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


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
            await close_session_proposal(
                session, row, actor, UUID(request.state.request_id)
            )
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
        if await last_sequence(session, session_id) != last:
            raise AppError(
                409,
                "AXI_SESSION_CHANGED",
                "The conversation changed. Retry with the updated history.",
                retryable=True,
            )
        assistant = await append_turn(
            session, row, last, prompt, answer, {"reports": tools}
        )
        return MessageView.model_validate(assistant)


@retry_transaction
async def send_proposal(
    session_id: UUID,
    body: TurnCreate,
    request: Request,
    actor: Actor,
    command: tuple[ActionType, str, str] | None,
) -> ProposalTurnView:
    if body.client_request_id is None:
        raise request_key_required()
    request_id = UUID(request.state.request_id)
    async with mutation(request, actor) as (session, _):
        row = await owned_session(session, session_id, actor, lock=True)
        if body.proposal is not None:
            spec = body.proposal
            action_type, task_id, employee_id = (
                spec.action_type,
                spec.task_id,
                spec.employee_id,
            )
        else:
            assert command is not None
            action_type, task_code, employee_code = command
            task_id, employee_id = await resolve_codes(
                session, task_code, employee_code
            )
        result = await existing_proposal(
            session,
            row,
            actor,
            body.client_request_id,
            action_type,
            task_id,
            employee_id,
            request_id,
        )
        if result is None:
            if not request.app.state.settings.axi_enabled:
                raise AppError(503, "AXI_DISABLED", "AXI is disabled.")
            await authorize_reasoning(session, actor)
            result = await prepare_proposal(
                session,
                row,
                actor,
                body.client_request_id,
                action_type,
                task_id,
                employee_id,
                request_id,
                body.content,
            )
        message, action = result
        return ProposalTurnView(
            **MessageView.model_validate(message).model_dump(),
            pending_action=view(action),
        )


@router.post("/sessions/{session_id}/messages", status_code=201)
async def send(
    session_id: UUID, body: TurnCreate, request: Request, actor: Actor
) -> ProposalTurnView | MessageView:
    enforce_role(actor, "ADMIN")
    command = proposal_command(body.content)
    if body.proposal is not None and command is not None:
        raise AppError(
            422,
            "AMBIGUOUS_PROPOSAL_INPUT",
            "Submit either the command or the structured proposal.",
        )
    if command is not None or body.proposal is not None:
        return await send_proposal(session_id, body, request, actor, command)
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
