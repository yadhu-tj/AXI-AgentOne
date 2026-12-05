from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.identity.security import ActorContext


def record_change(
    session: AsyncSession,
    actor: ActorContext,
    request_id: UUID,
    *,
    action: str,
    entity_type: str,
    entity_id: UUID,
    before: dict | None = None,
    after: dict | None = None,
    source: Literal["MANUAL", "AXI"] = "MANUAL",
    pending_action_id: UUID | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_user_id=actor.user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            request_id=request_id,
            source=source,
            pending_action_id=pending_action_id,
            old_values=before,
            new_values=after,
        )
    )
