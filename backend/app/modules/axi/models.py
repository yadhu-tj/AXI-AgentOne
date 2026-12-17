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


class AxiSession(Entity, Created, Base):
    __tablename__ = "axi_sessions"
    __table_args__ = (
        Index("ix_axi_sessions_user_activity", "user_id", "last_activity_at"),
    )

    user_id: Mapped[UUID] = reference("users")
    title: Mapped[str | None] = mapped_column(String(150))
    context: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    preferred_language: Mapped[str | None] = mapped_column(String(10))
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AxiMessage(Entity, Created, Base):
    __tablename__ = "axi_messages"
    __table_args__ = (
        choices("role", "USER", "ASSISTANT"),
        choices("input_mode", "TEXT", "VOICE"),
        CheckConstraint("sequence_number > 0", name="positive_sequence"),
        UniqueConstraint("session_id", "sequence_number"),
    )

    session_id: Mapped[UUID] = reference("axi_sessions")
    sequence_number: Mapped[int]
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    input_mode: Mapped[str | None] = mapped_column(String(10))
    message_metadata: Mapped[dict | None] = mapped_column(
        "metadata", JSONB(none_as_null=True)
    )

    @property
    def pending_action_id(self) -> UUID | None:
        value = (self.message_metadata or {}).get("pending_action_id")
        return UUID(value) if value else None
