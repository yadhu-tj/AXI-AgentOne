import json
from datetime import date
from uuid import uuid4

import pytest

from app.modules.axi.memory import Display
from app.modules.axi.native import TOOLS, NativeTurn, validate


@pytest.mark.parametrize(
    "name,args",
    [
        (
            "get_workload",
            dict(week_date="2026-12-17", employee_ref="E1", project_ref="P1"),
        ),
        ("get_report", dict(kind="salary")),
        ("get_report", dict(kind="organization", date="2026-12-17")),
        (
            "get_report",
            dict(kind="leave", start="2026-12-17", end="2026-12-17", project_ref="P1"),
        ),
        ("get_report", dict(kind="daily")),
        ("search_tasks", dict(task_ref="T1", query="login")),
        ("search_tasks", dict(filters=dict(unassigned=True, employee_ref="E1"))),
        ("prepare_assignment", dict(task_ref="T1", employee_ref="T1")),
        ("prepare_assignment", dict(task_ref=str(uuid4()), employee_ref="E1")),
        ("prepare_assignment", dict(task_ref="T1", employee_ref="E1", confirm=True)),
    ],
)
def test_invalid_modes(name, args):
    with pytest.raises(ValueError):
        validate(TOOLS[name][0].model_validate_json(json.dumps(args)))


@pytest.mark.asyncio
async def test_candidate_cannot_follow_task_switch():
    first, second, person = uuid4(), uuid4(), uuid4()
    state = NativeTurn(Display.tasks([first]).candidates([person]), date.today())
    state.bind("T", second)
    state.display = Display.tasks([second])
    with pytest.raises(ValueError):
        await state.run(
            TOOLS["prepare_assignment"][0](task_ref="T2", employee_ref="E1"), None, None
        )


def test_unverified_quantity_falls_back():
    state = NativeTurn(Display(), date.today())
    evidence = [{"remaining_hours": "-1.00"}]
    assert (
        "verify"
        in state.finish("There are 80 hours left.", {"get_workload"}, evidence).answer
    )
    assert (
        "-1" in state.finish("-1 hours remaining.", {"get_workload"}, evidence).answer
    )


@pytest.mark.parametrize("tool", ["get_workload", "get_report"])
def test_side_read_preserves_ambiguous_choices_without_selecting(tool):
    original = Display.tasks([uuid4()], uuid4()).candidates([uuid4(), uuid4()])
    turn = NativeTurn(original, date.today())
    assert turn.finish("Summary", {tool}, []).display == original
    turn.draft_blocked = True
    assert turn.finish("Unavailable", {tool}, []).display == Display()


def test_model_prose_still_replaces_verified_task_handle():
    turn = NativeTurn(Display(), date.today())
    turn.bind("T", uuid4(), "Publish delivery notes")
    result = turn.finish("Task `T1` is unassigned.", {"search_tasks"}, [])
    assert result.answer == "“Publish delivery notes” is unassigned."


def test_list_numbers_are_not_quantities():
    state = NativeTurn(Display(), date.today())
    result = state.finish("1. Alpha\n2. Beta", {"search_tasks"}, [{}])
    assert "Alpha" in result.answer and "Beta" in result.answer
    result = state.finish("1. Alpha\n2. Beta has 99 hours", {"search_tasks"}, [{}])
    assert "verify" in result.answer
