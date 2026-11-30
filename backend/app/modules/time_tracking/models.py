from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Entity, Timestamped, reference


class TimeLog(Entity, Timestamped, Base):
    __tablename__ = "time_logs"
    __table_args__ = (
        CheckConstraint("hours > 0 AND hours <= 24", name="hours_range"),
        Index("ix_time_logs_employee_work_date", "employee_id", "work_date"),
        Index("ix_time_logs_task_id", "task_id"),
    )

    task_id: Mapped[UUID] = reference("tasks")
    employee_id: Mapped[UUID] = reference("employees")
    work_date: Mapped[date]
    hours: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    description: Mapped[str | None] = mapped_column(Text)
