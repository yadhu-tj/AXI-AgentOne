from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.identity.security import ActorContext
from app.modules.projects.models import Project
from app.modules.reporting import router as reports
from app.modules.workforce.models import Employee

Reference = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectArguments(NoArguments):
    project: Reference


class WorkloadArguments(NoArguments):
    employee: Reference
    week_of: date


class PeriodArguments(NoArguments):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_dates(self):
        if not 0 <= (self.end_date - self.start_date).days <= 365:
            raise ValueError("Choose an ordered date range of at most 366 days.")
        return self

    def period(self) -> reports.ReportPeriod:
        return reports.ReportPeriod(self.start_date, self.end_date)


class ProjectPeriodArguments(PeriodArguments):
    project: Reference | None = None


class TaskArguments(ProjectPeriodArguments):
    overdue_only: bool = False


class LeaveArguments(PeriodArguments):
    employee: Reference | None = None


async def resolve(session: AsyncSession, reference: str, *, employee: bool) -> UUID:
    if employee:
        model, code, name = Employee, Employee.employee_code, Employee.full_name
    else:
        model, code, name = Project, Project.project_code, Project.name
    value = reference.lower()
    match = await session.scalar(select(model.id).where(func.lower(code) == value))
    if match is not None:
        return match
    matches = list(
        await session.execute(
            select(model.id, code)
            .where(func.lower(name) == value)
            .order_by(code)
            .limit(6)
        )
    )
    if len(matches) == 1:
        return matches[0][0]
    if matches:
        raise AppError(
            409,
            "AMBIGUOUS_REFERENCE",
            "Ask for the exact code.",
            details={"matching_codes": [row[1] for row in matches[:5]]},
        )
    raise AppError(404, "REFERENCE_NOT_FOUND", "Ask for the exact name or code.")


async def organization(args: NoArguments, actor: ActorContext, session: AsyncSession):
    return await reports.organization_report(actor, session)


async def project(args: ProjectArguments, actor: ActorContext, session: AsyncSession):
    return await reports.project_report(
        await resolve(session, args.project, employee=False), actor, session
    )


async def workload(args: WorkloadArguments, actor: ActorContext, session: AsyncSession):
    return await reports.workload_report(
        await resolve(session, args.employee, employee=True),
        args.week_of,
        actor,
        session,
    )


async def tasks(args: TaskArguments, actor: ActorContext, session: AsyncSession):
    project_id = (
        await resolve(session, args.project, employee=False) if args.project else None
    )
    return await reports.tasks_report(
        actor,
        session,
        args.period(),
        project_id=project_id,
        limit=5,
        overdue_only=args.overdue_only,
    )


async def leave(args: LeaveArguments, actor: ActorContext, session: AsyncSession):
    employee_id = (
        await resolve(session, args.employee, employee=True) if args.employee else None
    )
    return await reports.leave_report(
        actor, session, args.period(), employee_id=employee_id
    )


async def time(
    args: ProjectPeriodArguments, actor: ActorContext, session: AsyncSession
):
    project_id = (
        await resolve(session, args.project, employee=False) if args.project else None
    )
    return await reports.time_report(
        actor, session, args.period(), project_id=project_id, limit=7
    )


TOOLS = {
    "get_organization_overview": (
        NoArguments,
        organization,
        "Current organization counts.",
    ),
    "get_project_report": (
        ProjectArguments,
        project,
        "Project progress by exact name or project code.",
    ),
    "get_workload_report": (
        WorkloadArguments,
        workload,
        "Employee workload by exact name or employee code and ISO week date.",
    ),
    "get_task_report": (
        TaskArguments,
        tasks,
        "Task totals and up to five tasks due in an inclusive range. Optional project name or code and overdue-only filter.",
    ),
    "get_leave_report": (
        LeaveArguments,
        leave,
        "Leave counts and working days by status. Optional employee name or code.",
    ),
    "get_time_report": (
        ProjectPeriodArguments,
        time,
        "Logged and estimated hours in a date range, with up to seven daily rows. Optional project name or code.",
    ),
}

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": arguments.model_json_schema(),
        },
    }
    for name, (arguments, _, description) in TOOLS.items()
]
