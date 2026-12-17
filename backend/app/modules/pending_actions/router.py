from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.axi.models import AxiSession
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.pending_actions.models import PendingAction
from app.modules.pending_actions.schemas import ActionOutcome, PendingActionView
from app.modules.pending_actions.service import (
    confirm_action,
    expire_if_due,
    lock_owned_action,
    resolve_action,
    view,
)

router = APIRouter(prefix="/api/pending-actions", tags=["pending actions"])


def visible_actions(actor: Actor):
    return (
        select(PendingAction)
        .join(AxiSession, AxiSession.id == PendingAction.session_id)
        .where(
            PendingAction.requested_by == actor.user_id,
            AxiSession.user_id == actor.user_id,
            AxiSession.deleted_at.is_(None),
        )
    )


@router.get("")
async def list_actions(
    request: Request,
    actor: Actor,
    session_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PendingActionView]:
    enforce_role(actor, "ADMIN")
    query = visible_actions(actor)
    if session_id is not None:
        query = query.where(PendingAction.session_id == session_id)
    async with request.app.state.database.sessions() as session:
        rows = await session.scalars(
            query.order_by(PendingAction.created_at.desc(), PendingAction.id)
            .offset(offset)
            .limit(limit)
        )
        return [view(row) for row in rows]


@router.get("/{action_id}")
async def get_action(
    action_id: UUID, request: Request, actor: Actor
) -> PendingActionView:
    enforce_role(actor, "ADMIN")
    async with request.app.state.database.sessions() as session:
        row = await session.scalar(
            visible_actions(actor).where(PendingAction.id == action_id)
        )
        if row is None:
            raise AppError(404, "PENDING_ACTION_NOT_FOUND", "Pending action not found.")
        return view(row)


@router.post("/{action_id}/confirm")
@retry_transaction
async def confirm(action_id: UUID, request: Request, actor: Actor) -> PendingActionView:
    async with mutation(request, actor) as (session, _):
        return view(
            await confirm_action(
                session, action_id, actor, UUID(request.state.request_id)
            )
        )


@router.post("/{action_id}/reject")
@retry_transaction
async def reject(action_id: UUID, request: Request, actor: Actor) -> PendingActionView:
    async with mutation(request, actor) as (session, _):
        _, action = await lock_owned_action(session, action_id, actor)
        request_id = UUID(request.state.request_id)
        if action.status == "PENDING" and not expire_if_due(
            session, action, request_id, actor
        ):
            resolve_action(
                session,
                action,
                "REJECTED",
                ActionOutcome(code="PROPOSAL_REJECTED"),
                request_id,
                actor,
            )
        return view(action)
