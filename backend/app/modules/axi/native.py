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

from app.core.errors import AppError
from app.modules.axi import reads
from app.modules.axi.memory import Display, TurnResult
from app.modules.axi.replies import candidate_summary, daily_summary, hours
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


class ProjectScope(Args):
    project_ref: ProjectRef | None = None
    project_query: Query | None = None


class Overview(ProjectScope):
    include_risks: bool = True
    finish: Literal["overview_en", "deadline_en"] | None = None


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


class Tasks(ProjectScope):
    task_ref: TaskRef | None = None
    query: Query | None = None
    filters: Filters | None = None


class Employees(Args):
    query: Query


class PersonScope(Args):
    employee_ref: PersonRef | None = None
    employee_query: Query | None = None


class Scope(ProjectScope, PersonScope):
    pass


class Workload(Scope):
    week_date: Day
    finish: Literal["capacity_en"] | None = None


class Evaluation(PersonScope):
    task_ref: TaskRef | None = None
    task_query: Query | None = None
    finish: Literal["fit_en"] | None = None


class Report(Scope):
    finish: Literal["briefing_en", "logged_en"] | None = None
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
        "Use task_ref alone for details, otherwise search by title tokens, code or filters. For pending work use start/end due dates; date filters default to open tasks.",
    ),
    "search_employees": (Employees, "Find employees by name tokens or code."),
    "get_workload": (
        Workload,
        "Weekly busyness, free hours and overload. Team by default, or one employee or project. No task fit.",
    ),
    "evaluate_candidates": (
        Evaluation,
        "Rank for a task or check one person’s fit including available hours. No separate workload lookup.",
    ),
    "get_report": (
        Report,
        "Never weekly capacity. Broad briefing only (daily, date, optional project), organization totals, leave/time (start,end, optional employee; project only for time).",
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

    def shrink(node):
        node.pop("default", None)
        node.pop("title", None)
        # Optional arguments may be omitted. Keep server validation strict.
        if "anyOf" in node and node["anyOf"][-1] == {"type": "null"}:
            node.update(node.pop("anyOf")[0])
        for field in node.get("properties", {}).values():
            shrink(field)

    shrink(spec)
    return spec


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {"name": name, "description": desc, "parameters": schema(model)},
    }
    for name, (model, desc) in TOOLS.items()
]


def validate(args):
    for kind in ("employee", "project", "task"):
        if getattr(args, kind + "_query", None) and getattr(args, kind + "_ref", None):
            raise ValueError
    if isinstance(args, Overview) and not (args.project_ref or args.project_query):
        raise ValueError
    if isinstance(args, Evaluation) and not (args.task_ref or args.task_query):
        raise ValueError
    if isinstance(args, Tasks):
        if args.task_ref and args.model_fields_set != {"task_ref"}:
            raise ValueError
        f = args.filters
        if f and (
            (f.employee_ref and f.unassigned) or (f.start and f.end and f.start > f.end)
        ):
            raise ValueError
    if (
        isinstance(args, Workload)
        and (args.employee_ref or args.employee_query)
        and (args.project_ref or args.project_query)
    ):
        raise ValueError
    if isinstance(args, Report):
        if args.finish and args.finish != {
            "daily": "briefing_en",
            "time": "logged_en",
        }.get(args.kind):
            raise ValueError
        fields = args.model_fields_set - {"kind", "finish"}
        for kind in ("employee", "project"):
            if kind + "_query" in fields:
                fields.remove(kind + "_query")
                fields.add(kind + "_ref")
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


INTERNAL_REF = re.compile(
    r"(?<![\w`])(?:(?i:task|employee|project) )?`?(?P<ref>[TEP][1-9][0-9]*)`?(?!\w|-[0-9])"
)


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
        self.labels: dict[str, str] = {}
        self.name_lookup = False
        self.ready = None
        self.date_match = None
        self.calculations = []
        self.changed = False
        self.keep_context = True
        self.draft_blocked = False
        self.employee_search = None
        self.task_search = None

    def bind(self, kind, value, label=None):
        ids = self.ids[kind]
        if value not in ids:
            ids.append(value)
        ref = f"{kind}{ids.index(value) + 1}"
        if label is not None:
            self.labels[ref] = label
        return ref

    def resolve(self, ref):
        if ref is None:
            return None
        ids = self.ids[ref[0]]
        index = int(ref[1:]) - 1
        if index >= len(ids):
            raise ValueError
        return ids[index]

    def finish(self, text, used, evidence):
        # A set of numbers cannot verify which operands were subtracted.
        # Use the typed result for one calculation plus any entity lookups.
        if len(self.calculations) == 1 and not self.draft_blocked:
            operation, summary, empty = self.calculations[0]
            if (
                used
                <= {"search_tasks", "search_employees", "search_projects", operation}
                and operation in used
                and (empty or quantities(text))
                and not re.search(r"[\u0d00-\u0d7f]", text)
            ):
                return self.result(summary, used)
        # Remove only consecutive list markers. Keep every factual number.
        markers = list(re.finditer(r"(?m)^ *(\d+)[.)] +", text))
        if len(markers) > 1 and all(m[1] == str(i) for i, m in enumerate(markers, 1)):
            text = re.sub(r"(?m)^ *\d+[.)] +", "- ", text)
        if used and quantities(text) - quantities(
            json.dumps(evidence, ensure_ascii=False)
        ):
            if (
                self.date_match
                and used == {"search_tasks"}
                and len(evidence) == 1
                and not self.draft_blocked
            ):
                return self.result(self.date_match, used)
            if (
                self.ready
                and not self.draft_blocked
                and len(evidence) == len(used)
                and (
                    (
                        "get_project_overview" in used
                        and used <= {"search_projects", "get_project_overview"}
                    )
                    or (
                        "get_workload" in used
                        and used <= {"search_employees", "get_workload"}
                    )
                )
            ):
                return self.result(self.ready, used)
            # A fabricated figure must never escape. Recover a single verified
            # evaluation only when it is the final and sole substantive read.
            if (
                self.ready
                and "evaluate_candidates" in used
                and used <= {"search_employees", "search_tasks", "evaluate_candidates"}
                and len(evidence) == len(used)
                and not self.draft_blocked
            ):
                return self.result(self.ready, used)
            text = "I couldn't verify the figures in that answer. Please narrow the question."
        else:
            refs = {match["ref"] for match in INTERNAL_REF.finditer(text)}
            if refs <= self.labels.keys():
                text = INTERNAL_REF.sub(
                    lambda match: f"“{self.labels[match['ref']]}”", text
                )
            else:
                text = "I couldn't verify which record that refers to. Could you give its name or code?"

        if self.order and "get_project_overview" in used and "search_tasks" in used:
            # The result order may be a broad intermediate lookup, not a displayed list.
            self.display = Display.tasks([], self.display.project_id)
            self.order = []
        if len(self.order) > 1 and not all(name in text for name in self.order):
            text += "\n" + "\n".join(
                f"{i}. {name}" for i, name in enumerate(self.order, 1)
            )
        return self.result(text, used)

    def result(self, text, used):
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
        self.ready = None
        for kind, prefix, search in (
            ("task", "T", reads.search_tasks),
            ("employee", "E", reads.search_employees),
            ("project", "P", reads.search_projects),
        ):
            query = getattr(args, kind + "_query", None)
            if query:
                self.name_lookup = True
                count, rows = await search(session, actor, query)
                if count != 1:
                    raise AppError(
                        422,
                        "REFERENCE_NOT_UNIQUE",
                        f"Found {count} matches. Ask for the {kind} code.",
                    )
                row = rows[0]
                label = {"T": "title", "E": "full_name", "P": "name"}[prefix]
                ref = self.bind(prefix, row.id, getattr(row, label))
                args = args.model_copy(update={kind + "_ref": ref})
        task = self.resolve(getattr(args, "task_ref", None))
        person = self.resolve(getattr(args, "employee_ref", None))
        project = self.resolve(getattr(args, "project_ref", None))
        if isinstance(args, Assignment):
            if (
                self.draft_blocked
                or self.name_lookup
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
            if args.include_risks or args.finish == "deadline_en":
                risk = await reads.get_project_risks(
                    session, actor, project, self.today
                )
                result["risks"] = signals(risk)

                def describe(group, label):
                    names = ", ".join(f"“{r.title}”" for r in group.examples[:3])
                    return f"{group.total} {label}" + (f" ({names})" if names else "")

                deadline = risk.project_deadline.strftime("%d %b %Y")
                late = describe(risk.past_deadline, "past the project deadline")
                if args.finish == "deadline_en":
                    self.ready = (
                        f"{result['name']} is due {deadline}. Open tasks: {late}."
                    )
                else:
                    self.ready = (
                        f"{result['name']} is due {deadline}. Open tasks: "
                        f"{describe(risk.overdue, 'overdue')}, {late}, "
                        f"{risk.unassigned.total} unassigned."
                        + (
                            f" Tasks with overloaded owners: {risk.overloaded_owners.total}."
                            if risk.overloaded_owners.total
                            else ""
                        )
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
                self.bind("T", task, row.title)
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
                    open_only=bool((f.start or f.end) and not f.status),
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
            if not task and total == 1 and (f.start or f.end):
                only = rows[0]
                owner = owners.get(only.assigned_employee_id)
                assignment = f"{owner} owns it." if owner else "It’s unassigned."
                self.date_match = (
                    f"“{only.title}” is due {only.due_date:%A, %d %b %Y}. {assignment}"
                )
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
                    exclude={
                        "eligible",
                        "membership_required",
                        "evaluated",
                        "capacity_gap",
                    },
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
                        ref=self.bind("E", row.employee_id, row.full_name),
                        missing_skills=[skills[k] for k in row.missing_skill_ids],
                    )
                )
            self.display = Display.tasks([task], data.task.project_id).candidates(
                [r.employee_id for r in rows]
            )
            self.changed = True
            self.order = [r.full_name for r in rows]
            self.ready = candidate_summary(data)
            self.calculations.append(("evaluate_candidates", self.ready, not rows))
            return result
        if isinstance(args, (Workload, Report)):
            if project and project != self.display.project_id:
                self.keep_context = False
                self.display = Display(shown_project_ids=[project], project_id=project)
            if person and person not in self.display.shown_employee_ids:
                self.keep_context = False
        if isinstance(args, Workload):

            def describe(name, capacity):
                left = capacity.remaining_hours
                status = "left" if left >= 0 else "over capacity"
                return f"{name} has {hours(abs(left))} {status} for the week of {capacity.week_start:%d %b}."

            if person:
                report = await reports.workload_report(
                    person, args.week_date, actor, session
                )
                if args.employee_ref in self.labels:
                    self.ready = describe(
                        self.labels[args.employee_ref], report.capacity
                    )
                return compact(report)
            rows = await reads.get_team_workload(
                session, actor, args.week_date, project_id=project
            )
            if 0 < len(rows) <= 10:
                self.ready = "\n".join(
                    describe(row.employee.full_name, row.capacity) for row in rows
                )
            return {"total": len(rows), "members": compact(rows[:10])}
        if args.kind == "organization":
            return compact(await reports.organization_report(actor, session))
        if args.kind == "daily":
            daily = await reads.get_daily_overview(
                session, actor, args.date, project_id=project
            )
            result = signals(daily)
            summary = daily_summary(daily, self.today)
            # An initial briefing supplies a single, deduplicated ordinal list.
            # A side report must not replace a task already under discussion.
            if not self.display.shown_task_ids:
                tasks = {}
                for key, label in (
                    ("overdue", "overdue"),
                    (
                        "due_today",
                        "due today" if daily.as_of == self.today else "due that day",
                    ),
                    ("unassigned", "unassigned"),
                ):
                    for row, item in zip(
                        getattr(daily, key).examples, result[key]["examples"]
                    ):
                        tasks.setdefault(row.id, f"{row.title} — {label}")
                        item["ref"] = self.bind("T", row.id, row.title)
                if tasks:
                    self.display = Display.tasks(list(tasks), project)
                    self.order = list(tasks.values())
                    self.changed = True
                    summary += "\n" + "\n".join(
                        f"{i}. {name}" for i, name in enumerate(self.order, 1)
                    )
            else:
                # The briefing is a side read. Name examples without changing
                # the list the user was already working from.
                examples = [
                    f"{group.examples[0].title} is {label}."
                    for group, label in (
                        (daily.overdue, "overdue"),
                        (
                            daily.due_today,
                            "due today"
                            if daily.as_of == self.today
                            else "due that day",
                        ),
                    )
                    if group.examples
                ]
                if examples:
                    summary += " " + " ".join(examples)
            self.ready = summary
            return result
        period = reports.ReportPeriod(args.start, args.end)
        if args.kind == "leave":
            return compact(
                await reports.leave_report(actor, session, period, employee_id=person)
            )
        report = await reports.time_report(
            actor, session, period, employee_id=person, project_id=project, limit=7
        )
        who = self.labels.get(args.employee_ref, "The team")
        scope = (
            f" on {self.labels[args.project_ref]}"
            if args.project_ref in self.labels
            else ""
        )
        when = f"from {args.start:%d %b %Y} to {args.end:%d %b %Y}"
        if report.log_count:
            self.ready = f"{who} logged {hours(report.actual_hours)}{scope} {when}."
        else:
            self.ready = (
                f"No time entries for {who}{scope} {when}. That’s 0 hours logged."
            )
        self.calculations.append(("get_report", self.ready, not report.log_count))
        return compact(report)

    def matches(self, kind, total, rows):
        name_field = {"P": "name", "T": "title", "E": "full_name"}[kind]
        return {
            "total": total,
            "matches": [
                dict(compact(r), ref=self.bind(kind, r.id, getattr(r, name_field)))
                for r in rows
            ],
        }
