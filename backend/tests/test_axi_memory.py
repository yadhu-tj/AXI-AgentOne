from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.axi.memory import Display, load_display, store_display
from app.modules.axi.models import AxiSession
from app.modules.axi.service import task_reference


def test_scoped_references_and_employee_focus():
    a, b, project, asha, mira = [uuid4() for _ in range(5)]
    listing = Display.tasks((a, b), project)
    assert listing.resolve("P1", "P") == project
    assert task_reference("it", listing) == (True, None)
    assert task_reference("the second one", listing) == (True, b)
    assert task_reference("number eleven", listing) == (True, None)
    selected = listing.select_task(b, project).candidates((asha,))
    assert selected.focus_employee_id == asha
    pair = selected.candidates((asha, mira))
    assert pair.focus_employee_id is None
    assert pair.resolve("E2", "E") == mira
    assert pair.resolve("E2", "T") is None
    assert pair.resolve("E9", "E") is None
    assert pair.select_task(a, project).shown_employee_ids == ()
    with pytest.raises(ValidationError):
        pair.candidates((asha, mira), selected=uuid4())
    with pytest.raises(ValidationError):
        Display.tasks((a, a))


def test_context_expiry_version_and_binding():
    now = datetime.now(UTC)
    row = AxiSession(
        id=uuid4(), user_id=uuid4(), last_activity_at=now, context={"other": 42}
    )
    shown = Display.tasks((uuid4(),))
    store_display(row, 2, shown)
    assert load_display(row, 2, now + timedelta(minutes=14)) == shown
    assert load_display(row, 2, now + timedelta(minutes=15)) == Display()
    assert load_display(row, 4, now) == Display()
    saved = row.context["workflow"]
    for change in (
        {"session_id": str(uuid4())},
        {"user_id": str(uuid4())},
        {"version": 2},
        {"shown_task_ids": ["bad"]},
        {"focus_task_id": str(uuid4())},
    ):
        row.context["workflow"] = saved | change
        assert load_display(row, 2, now) == Display()
    row.context["workflow"] = saved
    row.closed_at = now
    assert load_display(row, 2, now) == Display()
    row.closed_at = None
    row.deleted_at = now
    assert load_display(row, 2, now) == Display()
    store_display(row, 4, None)
    assert row.context == {"other": 42}
