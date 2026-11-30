from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Entity, Timestamped, choices, reference


class LeaveRequest(Entity, Timestamped, Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        choices("leave_type", "CASUAL", "SICK", "OTHER"),
        choices("status", "PENDING", "APPROVED", "REJECTED", "CANCELLED"),
        CheckConstraint("end_date >= start_date", name="date_range"),
        CheckConstraint(
            "day_fraction = 1.0 OR (day_fraction = 0.5 AND end_date = start_date)",
            name="day_fraction",
        ),
        ExcludeConstraint(
            ("employee_id", "="),
            (text("daterange(start_date, end_date, '[]')"), "&&"),
            where=text("status IN ('PENDING', 'APPROVED')"),
            name="ex_leave_requests_active_overlap",
        ),
        Index(
            "ix_leave_requests_employee_status_start",
            "employee_id",
            "status",
            "start_date",
        ),
    )

    employee_id: Mapped[UUID] = reference("employees")
    leave_type: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date]
    end_date: Mapped[date]
    day_fraction: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    reviewed_by: Mapped[UUID | None] = reference("users")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
