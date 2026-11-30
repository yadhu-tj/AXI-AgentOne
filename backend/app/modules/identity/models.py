from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, false, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Created, Entity, Timestamped, choices, reference


class User(Entity, Timestamped, Base):
    __tablename__ = "users"
    __table_args__ = (
        choices("role", "ADMIN", "TEAM_LEAD", "EMPLOYEE"),
        Index("uq_users_email", text("lower(btrim(email))"), unique=True),
    )

    email: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(server_default=true())
    must_change_password: Mapped[bool] = mapped_column(server_default=false())


class AuthSession(Entity, Created, Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        Index("ix_auth_sessions_user_expiry", "user_id", "expires_at"),
    )

    user_id: Mapped[UUID] = reference("users")
    refresh_token_hash: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
