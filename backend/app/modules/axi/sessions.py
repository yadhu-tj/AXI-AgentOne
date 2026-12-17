from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.axi.memory import Display, store_display
from app.modules.axi.models import AxiMessage, AxiSession
from app.modules.identity.security import ActorContext


async def owned_session(
    session: AsyncSession,
    session_id: UUID,
    actor: ActorContext,
    *,
    lock: bool = False,
    include_deleted: bool = False,
) -> AxiSession:
    query = select(AxiSession).where(
        AxiSession.id == session_id, AxiSession.user_id == actor.user_id
    )
    if not include_deleted:
        query = query.where(AxiSession.deleted_at.is_(None))
    if lock:
        query = query.with_for_update()
    row = await session.scalar(query)
    if row is None:
        raise AppError(404, "AXI_SESSION_NOT_FOUND", "AXI session not found.")
    return row


def require_open(row: AxiSession) -> None:
    if row.closed_at is not None:
        raise AppError(409, "AXI_SESSION_CLOSED", "This AXI session is closed.")


async def last_sequence(session: AsyncSession, session_id: UUID) -> int:
    return await session.scalar(
        select(func.coalesce(func.max(AxiMessage.sequence_number), 0)).where(
            AxiMessage.session_id == session_id
        )
    )


async def append_turn(
    session: AsyncSession,
    row: AxiSession,
    last: int,
    prompt: str,
    answer: str,
    metadata: dict,
    display: Display | None = None,
) -> AxiMessage:
    assistant = AxiMessage(
        session_id=row.id,
        sequence_number=last + 2,
        role="ASSISTANT",
        content=answer,
        message_metadata=metadata,
    )
    session.add_all(
        [
            AxiMessage(
                session_id=row.id,
                sequence_number=last + 1,
                role="USER",
                content=prompt,
                input_mode="TEXT",
            ),
            assistant,
        ]
    )
    row.last_activity_at = datetime.now(UTC)
    store_display(row, last + 2, display)
    await session.flush()
    return assistant
