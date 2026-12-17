"""Verified display order for a single AXI conversation. Never parse assistant prose."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from app.modules.axi.models import AxiSession

TTL = timedelta(minutes=15)


class Display(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    shown_task_ids: tuple[UUID, ...] = Field(default=(), max_length=10)
    focus_task_id: UUID | None = None
    project_id: UUID | None = None
    shown_project_ids: tuple[UUID, ...] = Field(default=(), max_length=12)
    recommendation_task_id: UUID | None = None
    shown_employee_ids: tuple[UUID, ...] = Field(default=(), max_length=3)
    focus_employee_id: UUID | None = None
    awaiting: Literal["task", "employee", "project"] | None = None

    @model_validator(mode="after")
    def check_bindings(self):
        for ids, focus in (
            (self.shown_task_ids, self.focus_task_id),
            (self.shown_employee_ids, self.focus_employee_id),
            (self.shown_project_ids, self.project_id),
        ):
            if len(ids) != len(set(ids)) or (focus and focus not in ids):
                raise ValueError("Invalid display selection")
        if self.shown_employee_ids:
            if (
                not self.focus_task_id
                or self.recommendation_task_id != self.focus_task_id
            ):
                raise ValueError("Candidates require a matching task")
        elif self.recommendation_task_id:
            raise ValueError("Missing candidates")
        return self

    @classmethod
    def tasks(cls, ids, project=None):
        return cls(
            shown_task_ids=ids,
            focus_task_id=ids[0] if len(ids) == 1 else None,
            project_id=project,
            shown_project_ids=(project,) if project else (),
        )

    def select_task(self, task_id: UUID, project_id: UUID):
        # A new selection invalidates the previous employee comparison.
        return Display(
            shown_task_ids=self.shown_task_ids,
            focus_task_id=task_id,
            project_id=project_id,
            shown_project_ids=(project_id,),
        )

    def candidates(self, ids, *, selected=None):
        return Display(
            **{
                **self.model_dump(),
                "recommendation_task_id": self.focus_task_id if ids else None,
                "shown_employee_ids": ids,
                "focus_employee_id": selected or (ids[0] if len(ids) == 1 else None),
                "awaiting": None,
            }
        )

    def resolve(self, ref: str, kind: Literal["T", "E", "P"]) -> UUID | None:
        ids = {
            "T": self.shown_task_ids,
            "E": self.shown_employee_ids,
            "P": self.shown_project_ids,
        }[kind]
        return next(
            (value for i, value in enumerate(ids, 1) if ref == f"{kind}{i}"), None
        )


class Workflow(Display):
    version: Literal[1]
    source_sequence: int = Field(strict=True, ge=2)
    user_id: UUID
    session_id: UUID
    as_of: AwareDatetime


def load_display(row: AxiSession, last: int, now: datetime) -> Display:
    if row.closed_at or row.deleted_at or not isinstance(row.context, dict):
        return Display()
    try:
        saved = Workflow.model_validate(row.context.get("workflow"))
    except ValidationError:
        return Display()
    if (
        saved.user_id != row.user_id
        or saved.session_id != row.id
        or saved.source_sequence != last
        or not timedelta(0) <= now - saved.as_of < TTL
        or not timedelta(0) <= now - row.last_activity_at < TTL
    ):
        return Display()
    return Display.model_validate(saved.model_dump(include=set(Display.model_fields)))


def store_display(row: AxiSession, sequence: int, display: Display | None):
    context = dict(row.context) if isinstance(row.context, dict) else {}
    context.pop("workflow", None)
    if display and display != Display():
        saved = Workflow(
            **display.model_dump(),
            version=1,
            user_id=row.user_id,
            session_id=row.id,
            source_sequence=sequence,
            as_of=row.last_activity_at.astimezone(UTC),
        )
        context["workflow"] = saved.model_dump(mode="json")
    row.context = context


@dataclass(frozen=True)
class TurnResult:
    answer: str
    reports: list[str]
    display: Display = field(default_factory=Display)
