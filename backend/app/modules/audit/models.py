from uuid import UUID

from sqlalchemy import CheckConstraint, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Created, Entity, choices, reference


class AuditLog(Entity, Created, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        choices("source", "MANUAL", "AXI", "SYSTEM"),
        CheckConstraint(
            "(entity_id IS NULL) <> (entity_key IS NULL)", name="one_entity_locator"
        ),
        Index(
            "ix_audit_logs_entity_id_created", "entity_type", "entity_id", "created_at"
        ),
        Index(
            "ix_audit_logs_entity_key_created",
            "entity_type",
            "entity_key",
            "created_at",
        ),
        Index("ix_audit_logs_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_logs_pending_action_id", "pending_action_id"),
        Index("ix_audit_logs_request_id", "request_id"),
    )

    actor_user_id: Mapped[UUID | None] = reference("users")
    action: Mapped[str] = mapped_column(String(50))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[UUID | None]
    entity_key: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(20))
    old_values: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    new_values: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    reason: Mapped[str | None] = mapped_column(Text)
    pending_action_id: Mapped[UUID | None] = reference("pending_actions")
    request_id: Mapped[UUID]
