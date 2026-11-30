from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Numeric,
    Sequence,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Created, Entity, Timestamped, choices, reference

task_code_sequence = Sequence("task_code_seq", metadata=Base.metadata)


class Task(Entity, Timestamped, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        choices("status", "TO_DO", "IN_PROGRESS", "IN_REVIEW", "DONE", "CANCELLED"),
        choices("priority", "LOW", "MEDIUM", "HIGH", "URGENT"),
        CheckConstraint("estimated_hours > 0", name="positive_estimate"),
        CheckConstraint(
            "(status = 'DONE') = (completed_at IS NOT NULL)", name="completion"
        ),
        Index("ix_tasks_employee_due", "assigned_employee_id", "due_date"),
        Index("ix_tasks_project_status", "project_id", "status"),
    )

    task_code: Mapped[str] = mapped_column(String(20), unique=True)
    project_id: Mapped[UUID] = reference("projects")
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    assigned_employee_id: Mapped[UUID | None] = reference("employees")
    status: Mapped[str] = mapped_column(String(20))
    priority: Mapped[str] = mapped_column(String(10))
    estimated_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    due_date: Mapped[date]
    created_by: Mapped[UUID] = reference("users")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskRequiredSkill(Created, Base):
    __tablename__ = "task_required_skills"
    __table_args__ = (
        Index("ix_task_required_skills_skill_task", "skill_id", "task_id"),
    )

    task_id: Mapped[UUID] = reference("tasks", ondelete="CASCADE", primary_key=True)
    skill_id: Mapped[UUID] = reference("skills", primary_key=True)


class TaskAssignmentHistory(Entity, Base):
    __tablename__ = "task_assignment_history"
    __table_args__ = (
        CheckConstraint("unassigned_at >= assigned_at", name="assignment_range"),
        Index("ix_task_assignment_history_task_assigned", "task_id", "assigned_at"),
        Index("ix_task_assignment_history_employee_task", "employee_id", "task_id"),
        Index(
            "uq_task_assignment_history_open",
            "task_id",
            unique=True,
            postgresql_where=text("unassigned_at IS NULL"),
        ),
    )

    task_id: Mapped[UUID] = reference("tasks")
    employee_id: Mapped[UUID] = reference("employees")
    assigned_by: Mapped[UUID] = reference("users")
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
