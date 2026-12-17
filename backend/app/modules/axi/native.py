"""Native model surface. Handles have stable meanings for one reasoning turn."""

import json
import re
from dataclasses import dataclass
from datetime import date as Day
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.modules.axi import reads
from app.modules.axi.memory import Display, TurnResult
from app.modules.projects.router import ProjectStatus
from app.modules.reporting import router as reports
from app.modules.workforce.models import Employee

TaskRef = Annotated[str, Field(pattern=r"^T[1-9][0-9]?$")]
PersonRef = Annotated[str, Field(pattern=r"^E[1-9][0-9]?$")]
ProjectRef = Annotated[str, Field(pattern=r"^P[1-9][0-9]?$")]
Query = Annotated[str, Field(min_length=1, max_length=150)]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Projects(Args):
    query: Query | None = None
    status: ProjectStatus | None = None


class Overview(Args):
    project_ref: ProjectRef
    include_risks: bool = True


class Filters(Args):
    employee_ref: PersonRef | None = None
    unassigned: bool = False
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] | None = None
    status: Literal["TO_DO", "IN_PROGRESS", "IN_REVIEW", "DONE", "CANCELLED"] | None = (
        None
    )
    start: Day | None = None
    end: Day | None = None
    overdue: bool = False


class Tasks(Args):
    task_ref: TaskRef | None = None
    query: Query | None = None
    project_ref: ProjectRef | None = None
    filters: Filters | None = None


class Employees(Args):
    query: Query


class Scope(Args):
    employee_ref: PersonRef | None = None
    project_ref: ProjectRef | None = None


class Workload(Scope):
    week_date: Day


class Evaluation(Args):
    task_ref: TaskRef
    employee_ref: PersonRef | None = None


class Report(Scope):
    kind: Literal["organization", "daily", "leave", "time"]
    date: Day | None = None
    start: Day | None = None
    end: Day | None = None


class Assignment(Args):
    task_ref: TaskRef
    employee_ref: PersonRef


@dataclass(frozen=True)
class Draft:
    task_id: UUID
    employee_id: UUID


TOOLS = {
    "search_projects": (Projects, "List or search projects by name tokens or code."),
    "get_project_overview": (
        Overview,
        "Status, progress, deadline and optionally risks.",
    ),
    "search_tasks": (
        Tasks,
        "Use task_ref alone for details, otherwise search by title tokens, code or filters. Dates filter due dates.",
    ),
    "search_employees": (Employees, "Find employees by name tokens or code."),
    "get_workload": (
        Workload,
        "Weekly capacity for one employee or a team, optionally scoped to project members. Choose at most one scope.",
    ),
    "evaluate_candidates": (
        Evaluation,
        "Rank candidates or evaluate one employee. Use for advice and hypotheticals.",
    ),
    "get_report": (
        Report,
        "Organization without filters, daily with date and optional project, leave/time with inclusive start and end and optional employee. Only time also allows project for ranges.",
    ),
    "prepare_assignment": (
        Assignment,
        "Draft only for a clear current assignment request with unambiguous targets. Never for advice, negation or confirmation.",
    ),
}


def schema(model):
    spec = model.model_json_schema()
    # Inline the single nested filter definition for providers using root JSON pointers.
    if "$defs" in spec:
        definitions = spec.pop("$defs")
        spec["properties"]["filters"]["anyOf"][0] = definitions["Filters"]
    for field in spec["properties"].values():
        field.pop("title", None)
        field.pop("default", None)
    spec.pop("title", None)
    return spec


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {"name": name, "description": desc, "parameters": schema(model)},
    }
    for name, (model, desc) in TOOLS.items()
]


def validate(args):
    if isinstance(args, Tasks):
        if args.task_ref and args.model_fields_set != {"task_ref"}:
            raise ValueError
        f = args.filters
        if f and (
            (f.employee_ref and f.unassigned) or (f.start and f.end and f.start > f.end)
        ):
            raise ValueError
    if isinstance(args, Workload) and args.employee_ref and args.project_ref:
        raise ValueError
    if isinstance(args, Report):
        fields = args.model_fields_set - {"kind"}
        if args.kind == "organization":
            if fields:
                raise ValueError
        elif args.kind == "daily":
            if not args.date or fields - {"date", "project_ref"}:
                raise ValueError
        elif (
            "date" in fields
            or (args.kind == "leave" and "project_ref" in fields)
            or not args.start
            or not args.end
            or not 0 <= (args.end - args.start).days <= 365
        ):
            raise ValueError


def compact(value):
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, list):
        return [compact(x) for x in value]
    if isinstance(value, dict):
        return {
            k: compact(v)
            for k, v in value.items()
            if k != "id" and not k.endswith(("_id", "_ids"))
        }
    return value


def quantities(text):
    # Check explicit numerals only. This cannot validate the meaning of a sentence.
    return {Decimal(n) for n in re.findall(r"(?<![\w-])-?\d+(?:\.\d+)?(?![\w-])", text)}


def signals(report):
    data = compact(report)
    for value in data.values():
        if isinstance(value, dict) and "examples" in value:
            value["examples"] = value["examples"][:3]
    data["overloaded_count"] = len(data["overloaded"])
    data["overloaded"] = data["overloaded"][:5]
    return data


class NativeTurn:
    def __init__(self, display: Display, today: Day):
        self.today = today
        self.display = display
        self.ids = {
            "T": list(display.shown_task_ids),
            "E": list(display.shown_employee_ids),
            "P": list(display.shown_project_ids),
        }
        self.bound = dict.fromkeys(display.shown_employee_ids, display.focus_task_id)
        self.order = []
        self.changed = False
        self.keep_context = True
        self.draft_blocked = False
        self.employee_search = None
        self.task_search = None

    def bind(self, kind, value):
        ids = self.ids[kind]
        if value not in ids:
            ids.append(value)
        return f"{kind}{ids.index(value) + 1}"

    def resolve(self, ref):
        if ref is None:
            return None
        ids = self.ids[ref[0]]
        index = int(ref[1:]) - 1
        if index >= len(ids):
            raise ValueError
        return ids[index]

    def finish(self, text, used, evidence):
        if used and quantities(text) - quantities(
            json.dumps(evidence, ensure_ascii=False)
        ):
            text = "I couldn't verify the figures in that answer. Please narrow the question."

        if len(self.order) > 1:
            text += "\n" + "\n".join(
                f"{i}. {name}" for i, name in enumerate(self.order, 1)
            )
        compatible = (
            used
            and used <= {"get_workload", "get_report"}
            and self.keep_context
            and not self.draft_blocked
        )
        display = self.display if self.changed or compatible else Display()
        if not used and not self.draft_blocked:
            for kind, choices in (
                ("employee", self.display.shown_employee_ids),
                ("task", self.display.shown_task_ids),
                ("project", self.display.shown_project_ids),
            ):
                if len(choices) > 1:
                    display = self.display.model_copy(update={"awaiting": kind})
                    break
        return TurnResult(text, sorted(used), display)

    async def run(self, args, actor, session):
        validate(args)
        task = self.resolve(getattr(args, "task_ref", None))
        person = self.resolve(getattr(args, "employee_ref", None))
        project = self.resolve(getattr(args, "project_ref", None))
        if isinstance(args, Assignment):
            if (
                self.draft_blocked
                or task not in self.display.shown_task_ids
                or (
                    self.employee_search is not None
                    and self.employee_search != [person]
                )
                or (self.task_search is not None and self.task_search != [task])
                or self.bound.get(person, task) != task
            ):
                raise ValueError
            return Draft(task, person)
        if isinstance(args, Projects):
            total, rows = await reads.search_projects(
                session, actor, args.query, status=args.status
            )
            self.display = Display(
                shown_project_ids=[r.id for r in rows],
                project_id=rows[0].id if total == 1 else None,
            )
            self.changed = True
            self.order = [r.name for r in rows]
            return self.matches("P", total, rows)
        if isinstance(args, Overview):
            result = compact(await reports.project_report(project, actor, session))
            if args.include_risks:
                result["risks"] = signals(
                    await reads.get_project_risks(session, actor, project, self.today)
                )
            self.display = Display(shown_project_ids=[project], project_id=project)
            self.changed = True
            self.order = []
            return result
        if isinstance(args, Employees):
            total, rows = await reads.search_employees(session, actor, args.query)
            self.employee_search = [row.id for row in rows]
            for row in rows:
                self.bound.pop(row.id, None)
            self.display = self.display.candidates(
                self.employee_search[:3] if self.display.focus_task_id else []
            )
            self.changed = True
            self.order = (
                [f"{row.full_name} ({row.employee_code})" for row in rows[:3]]
                if self.display.focus_task_id
                else []
            )
            return self.matches("E", total, rows)
        if isinstance(args, Tasks):
            if task:
                row = await reads.get_task_details(session, actor, task)
                result = compact(row)
                result["required_skills"] = list(row.required_skills.values())
                rows = [row]
                project = row.project_id
            else:
                f = args.filters or Filters()
                total, rows = await reads.search_tasks(
                    session,
                    actor,
                    args.query,
                    project_id=project,
                    employee_id=self.resolve(f.employee_ref),
                    overdue_before=self.today if f.overdue else None,
                    **f.model_dump(exclude={"employee_ref", "overdue"}),
                )
                self.task_search = [row.id for row in rows]
                result = self.matches("T", total, rows)
            owners = dict(
                (
                    await session.execute(
                        select(Employee.id, Employee.full_name).where(
                            Employee.id.in_(
                                [
                                    r.assigned_employee_id
                                    for r in rows
                                    if r.assigned_employee_id
                                ]
                            )
                        )
                    )
                ).all()
            )
            for item, row in zip(
                [result] if task else result["matches"], rows, strict=True
            ):
                item["owner"] = owners.get(row.assigned_employee_id)
            self.display = Display.tasks([r.id for r in rows], project)
            self.changed = True
            self.order = [r.title for r in rows]
            return result
        if isinstance(args, Evaluation):
            data = await reads.evaluate_candidates(
                session, actor, task, as_of=self.today, employee_id=person
            )
            rows = (
                [data.evaluated] if person else data.eligible + data.membership_required
            )
            result = compact(
                data.model_dump(
                    mode="json",
                    exclude={"eligible", "membership_required", "evaluated"},
                )
            )
            skills = data.task.required_skills
            result["task"]["required_skills"] = list(skills.values())
            result["candidates"] = []
            for row in rows:
                self.bound[row.employee_id] = task
                result["candidates"].append(
                    dict(
                        compact(row),
                        ref=self.bind("E", row.employee_id),
                        missing_skills=[skills[k] for k in row.missing_skill_ids],
                    )
                )
            self.display = Display.tasks([task], data.task.project_id).candidates(
                [r.employee_id for r in rows]
            )
            self.changed = True
            self.order = [r.full_name for r in rows]
            return result
        if isinstance(args, (Workload, Report)):
            if project and project != self.display.project_id:
                self.keep_context = False
                self.display = Display(shown_project_ids=[project], project_id=project)
            if person and person not in self.display.shown_employee_ids:
                self.keep_context = False
        if isinstance(args, Workload):
            if person:
                return compact(
                    await reports.workload_report(
                        person, args.week_date, actor, session
                    )
                )
            rows = await reads.get_team_workload(
                session, actor, args.week_date, project_id=project
            )
            return {"total": len(rows), "members": compact(rows[:10])}
        if args.kind == "organization":
            return compact(await reports.organization_report(actor, session))
        if args.kind == "daily":
            daily = await reads.get_daily_overview(
                session, actor, args.date, project_id=project
            )
            result = signals(daily)
            # An initial briefing supplies a single, deduplicated ordinal list.
            # A side report must not replace a task already under discussion.
            if not self.display.shown_task_ids:
                tasks = {}
                for key in ("overdue", "due_today", "unassigned"):
                    for row, item in zip(
                        getattr(daily, key).examples, result[key]["examples"]
                    ):
                        tasks[row.id] = row.title
                        item["ref"] = self.bind("T", row.id)
                if tasks:
                    self.display = Display.tasks(list(tasks), project)
                    self.order = list(tasks.values())
                    self.changed = True
            return result
        period = reports.ReportPeriod(args.start, args.end)
        if args.kind == "leave":
            return compact(
                await reports.leave_report(actor, session, period, employee_id=person)
            )
        return compact(
            await reports.time_report(
                actor, session, period, employee_id=person, project_id=project, limit=7
            )
        )

    def matches(self, kind, total, rows):
        return {
            "total": total,
            "matches": [dict(compact(r), ref=self.bind(kind, r.id)) for r in rows],
        }
