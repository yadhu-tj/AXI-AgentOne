from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Created, Entity, choices, reference


class PendingAction(Entity, Created, Base):
    __tablename__ = "pending_actions"
    __table_args__ = (
        choices("action_type", "ASSIGN_TASK", "ADD_MEMBER_AND_ASSIGN_TASK"),
        choices("status", "PENDING", "EXECUTED", "REJECTED", "FAILED", "EXPIRED"),
        choices("confirmation_method", "UI", "VOICE"),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "(status = 'PENDING') = (resolved_at IS NULL)", name="resolution"
        ),
        CheckConstraint(
            "status <> 'EXECUTED' OR (confirmed_by IS NOT NULL "
            "AND confirmation_method IS NOT NULL AND execution_result IS NOT NULL)",
            name="execution",
        ),
        UniqueConstraint("session_id", "client_request_id"),
        Index(
            "uq_pending_actions_pending_session",
            "session_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index(
            "ix_pending_actions_requester_status_expiry",
            "requested_by",
            "status",
            "expires_at",
        ),
    )

    session_id: Mapped[UUID] = reference("axi_sessions")
    client_request_id: Mapped[UUID]
    requested_by: Mapped[UUID] = reference("users")
    action_type: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))
    confirmed_by: Mapped[UUID | None] = reference("users")
    confirmation_method: Mapped[str | None] = mapped_column(String(10))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    execution_result: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    voice_challenge_hash: Mapped[str | None] = mapped_column(Text)
    voice_challenge_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    voice_challenge_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    voice_challenge_auth_session_id: Mapped[UUID | None] = reference("auth_sessions")
