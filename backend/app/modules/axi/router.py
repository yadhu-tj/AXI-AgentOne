from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.models import AuditLog
from app.modules.axi.memory import TTL, Display, TurnResult, load_display, store_display
from app.modules.axi.models import AxiMessage, AxiSession
from app.modules.axi.native import Draft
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
from app.modules.pending_actions.models import PendingAction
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
    infer_assignment_type,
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
    expected_sequence: Annotated[int, Field(ge=0, strict=True)] | None = None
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
            .where(AxiSession.deleted_at.is_(None))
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
            store_display(row, 0, None)
            row.closed_at = row.last_activity_at = datetime.now(UTC)
            await close_session_proposal(
                session, row, actor, UUID(request.state.request_id)
            )
        return SessionView.model_validate(row)


@router.delete("/sessions/{session_id}", status_code=204)
@retry_transaction
async def delete_session(session_id: UUID, request: Request, actor: Actor) -> None:
    async with mutation(request, actor) as (session, _):
        row = await owned_session(
            session, session_id, actor, lock=True, include_deleted=True
        )
        if row.deleted_at is not None:
            return
        now = datetime.now(UTC)
        await close_session_proposal(
            session, row, actor, UUID(request.state.request_id)
        )
        row.deleted_at = now
        row.closed_at = row.closed_at or now
        row.title = None
        row.context = {}
        row.preferred_language = None
        await session.execute(delete(AxiMessage).where(AxiMessage.session_id == row.id))
        session.add(
            AuditLog(
                actor_user_id=actor.user_id,
                action="AXI_CHAT_DELETED",
                entity_type="axi_session",
                entity_id=row.id,
                source="MANUAL",
                request_id=UUID(request.state.request_id),
            )
        )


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
    result: TurnResult,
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
            session,
            row,
            last,
            prompt,
            result.answer,
            {"reports": result.reports},
            result.display,
        )
        return MessageView.model_validate(assistant)


@retry_transaction
async def send_proposal(
    session_id: UUID,
    body: TurnCreate,
    request: Request,
    actor: Actor,
    command: tuple[ActionType, str, str] | None,
    draft: Draft | None = None,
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
        elif draft is not None:
            task_id, employee_id = draft.task_id, draft.employee_id
            action_type = await infer_assignment_type(
                session, row, body.client_request_id, task_id, employee_id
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
            if (
                body.expected_sequence is not None
                and await last_sequence(session, row.id) != body.expected_sequence
            ):
                raise AppError(
                    409,
                    "AXI_SESSION_CHANGED",
                    "Review the latest messages before retrying.",
                    retryable=True,
                )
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


async def replay_draft(session, row, actor, body):
    """A lost HTTP response must not trigger a second interpretation."""
    action = await session.scalar(
        select(PendingAction).where(
            PendingAction.session_id == row.id,
            PendingAction.requested_by == actor.user_id,
            PendingAction.client_request_id == body.client_request_id,
        )
    )
    if action is None:
        return None
    reply = await session.scalar(
        select(AxiMessage).where(
            AxiMessage.session_id == row.id,
            AxiMessage.role == "ASSISTANT",
            AxiMessage.message_metadata["pending_action_id"].as_string()
            == str(action.id),
        )
    )
    if reply:
        original = await session.scalar(
            select(AxiMessage.content).where(
                AxiMessage.session_id == row.id,
                AxiMessage.role == "USER",
                AxiMessage.sequence_number == reply.sequence_number - 1,
            )
        )
        if original == body.content:
            return ProposalTurnView(
                **MessageView.model_validate(reply).model_dump(),
                pending_action=view(action),
            )
    raise AppError(
        409,
        "PROPOSAL_REQUEST_ID_REUSED",
        "This request ID belongs to a different proposal.",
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
    if not agent.settings.axi_enabled:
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
            if body.client_request_id:
                replay = await replay_draft(session, row, actor, body)
                if replay:
                    return replay
            recent = list(
                await session.scalars(
                    select(AxiMessage)
                    .where(AxiMessage.session_id == session_id)
                    .order_by(AxiMessage.sequence_number.desc())
                    .limit(8)
                )
            )
            last = recent[0].sequence_number if recent else 0
            if body.expected_sequence is not None and body.expected_sequence != last:
                raise AppError(
                    409,
                    "AXI_SESSION_CHANGED",
                    "The conversation changed. Review the latest messages before retrying.",
                    retryable=True,
                )
            now = datetime.now(UTC)
            display = load_display(row, last, now)
            history = [
                {"role": message.role.lower(), "content": message.content[:1000]}
                for message in reversed(recent)
                if now - message.created_at < TTL
            ]
        agent.reserve_turn(actor)
        try:
            result = await agent.answer(database, actor, history, body.content, display)
        except TimeoutError:
            raise AppError(
                504,
                "AXI_TURN_TIMEOUT",
                "AXI timed out while answering.",
                retryable=True,
            ) from None
        if isinstance(result, Draft):
            if body.expected_sequence is None:
                raise AppError(
                    409,
                    "AXI_SESSION_CHANGED",
                    "Refresh the conversation before requesting a draft.",
                )
            if datetime.now(UTC) - row.last_activity_at >= TTL and display != Display():
                raise AppError(
                    409,
                    "AXI_REFERENCE_CHANGED",
                    "Refresh the conversation before requesting a draft.",
                )
            return await send_proposal(session_id, body, request, actor, None, result)
        return await persist_turn(
            request, actor, session_id, last, body.content, result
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
