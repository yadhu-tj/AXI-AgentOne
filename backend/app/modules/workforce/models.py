from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Index,
    Numeric,
    Sequence,
    String,
    Text,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, Created, Entity, Timestamped, reference

employee_code_sequence = Sequence("employee_code_seq", metadata=Base.metadata)


class Department(Entity, Timestamped, Base):
    __tablename__ = "departments"
    __table_args__ = (
        Index("uq_departments_name", text("lower(btrim(name))"), unique=True),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(server_default=true())


class Employee(Entity, Timestamped, Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(
            "weekly_capacity_hours > 0 AND weekly_capacity_hours <= 168",
            name="capacity_range",
        ),
        CheckConstraint(
            "weekly_buffer_hours BETWEEN 0 AND weekly_capacity_hours",
            name="buffer_range",
        ),
        Index("ix_employees_department_active", "department_id", "is_active"),
    )

    user_id: Mapped[UUID | None] = reference("users", unique=True)
    employee_code: Mapped[str] = mapped_column(String(20), unique=True)
    full_name: Mapped[str] = mapped_column(String(150))
    department_id: Mapped[UUID] = reference("departments")
    designation: Mapped[str] = mapped_column(String(100))
    weekly_capacity_hours: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    weekly_buffer_hours: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), server_default="0"
    )
    joining_date: Mapped[date]
    is_active: Mapped[bool] = mapped_column(server_default=true())


class Skill(Entity, Created, Base):
    __tablename__ = "skills"
    __table_args__ = (Index("uq_skills_name", text("lower(btrim(name))"), unique=True),)

    name: Mapped[str] = mapped_column(String(100))


class EmployeeSkill(Created, Base):
    __tablename__ = "employee_skills"
    __table_args__ = (
        Index("ix_employee_skills_skill_employee", "skill_id", "employee_id"),
    )

    employee_id: Mapped[UUID] = reference(
        "employees", ondelete="CASCADE", primary_key=True
    )
    skill_id: Mapped[UUID] = reference("skills", primary_key=True)
