from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Sequence, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Entity, Timestamped, choices, reference

project_code_sequence = Sequence("project_code_seq", metadata=Base.metadata)


class Project(Entity, Timestamped, Base):
    __tablename__ = "projects"
    __table_args__ = (
        choices("status", "PLANNED", "ACTIVE", "ON_HOLD", "COMPLETED", "CANCELLED"),
        CheckConstraint("due_date >= start_date", name="date_range"),
        Index("ix_projects_lead_status", "lead_employee_id", "status"),
    )

    project_code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    lead_employee_id: Mapped[UUID] = reference("employees")
    status: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date]
    due_date: Mapped[date]
    created_by: Mapped[UUID] = reference("users")


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (
        Index("ix_project_members_employee_project", "employee_id", "project_id"),
    )

    project_id: Mapped[UUID] = reference("projects", primary_key=True)
    employee_id: Mapped[UUID] = reference("employees", primary_key=True)
    added_by: Mapped[UUID] = reference("users")
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(server_default=true())
