import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.errors import AppError

ActionType = Literal["ASSIGN_TASK", "ADD_MEMBER_AND_ASSIGN_TASK"]
ActionStatus = Literal["PENDING", "EXECUTED", "REJECTED", "FAILED", "EXPIRED"]
PROPOSAL_COMMAND = re.compile(
    r"propose (add member and )?assign (TSK-[0-9]{6,16}) to (EMP-[0-9]{6,16})",
    re.ASCII | re.IGNORECASE,
)


class AssignmentProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action_type: ActionType
    task_id: UUID
    employee_id: UUID


class AssignmentSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: UUID
    task_code: str
    task_title: str
    project_id: UUID
    project_name: str
    employee_id: UUID
    employee_code: str
    employee_name: str
    due_date: date
    estimated_hours: Decimal
    required_skill_ids: list[UUID]
    remaining_hours: Decimal
    projected_remaining_hours: Decimal


class ActionOutcome(BaseModel):
    code: str
    assignment_id: UUID | None = None
    task_id: UUID | None = None
    employee_id: UUID | None = None
    membership_added: bool | None = None
    eligibility_reasons: list[str] | None = None
    missing_skill_ids: list[UUID] | None = None


class PendingActionView(BaseModel):
    id: UUID
    session_id: UUID
    client_request_id: UUID
    action_type: ActionType
    status: ActionStatus
    proposal: AssignmentSnapshot | None
    created_at: datetime
    expires_at: datetime
    resolved_at: datetime | None
    confirmation_method: Literal["UI", "VOICE"] | None
    result: ActionOutcome | None


def proposal_command(content: str) -> tuple[ActionType, str, str] | None:
    command = PROPOSAL_COMMAND.fullmatch(content)
    if command is None:
        return None
    compound, task, employee = command.groups()
    return (
        "ADD_MEMBER_AND_ASSIGN_TASK" if compound else "ASSIGN_TASK",
        task.upper(),
        employee.upper(),
    )


def natural_proposal_command(content: str) -> tuple[str, str] | None:
    match = re.fullmatch(
        r"(?:(?:please|can you|could you) )?(?:assign|give) (.+?) to (.+?)[.!?]*",
        " ".join(content.split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    task, person = (value.strip(" \"'“”") for value in match.groups())
    return (task, person) if task and person else None


def request_key_required() -> AppError:
    return AppError(
        422,
        "PROPOSAL_REQUEST_ID_REQUIRED",
        "Provide a client request ID for the proposal.",
    )
