import os
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.core.config import Settings
from app.core.database import Database
from app.modules import models
from app.modules.axi import reads, tools
from app.modules.identity.security import ActorContext


@pytest.mark.asyncio
@pytest.mark.postgres
async def test_phase11_fixture_reads():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL")
    db = Database(Settings(database_url=url, app_environment="test"))
    today = date(2026, 12, 9)
    actor = ActorContext(uuid4(), uuid4(), "ADMIN", None, False)
    try:
        async with db.reporting_sessions() as session:
            session.add(
                models.User(
                    id=actor.user_id,
                    email="baseline@example.invalid",
                    password_hash="fixture",
                    role="ADMIN",
                )
            )
            await session.flush()
            fixture = Path(__file__).with_name("axi_phase11.sql").read_text()
            for statement in fixture.strip().removesuffix(";").split(";"):
                await session.execute(text(statement))

            daily = await reads.get_daily_overview(session, actor, today)
            assert daily.due_today.total == daily.overdue.total == 1
            assert daily.unassigned.total == 4
            assert not daily.overloaded
            b = daily.due_today.examples[0]
            assert b.title == "Document subscription upgrade edge cases"
            risks = await reads.get_project_risks(session, actor, b.project_id, today)
            assert risks.past_deadline.total == 1
            assert risks.past_deadline.examples[0].title == "Publish billing notes"
            assert risks.distinct_at_risk == risks.unassigned.total == 3

            team = await reads.get_team_workload(
                session, actor, today, project_id=b.project_id
            )
            assert {r.employee.full_name: r.capacity.remaining_hours for r in team} == {
                "Asha Menon": 30,
                "Neel Varma": 4,
                "Mira Das": 0,
            }
            ranked = await reads.evaluate_candidates(session, actor, b.id, as_of=today)
            assert list(ranked.task.required_skills.values()) == ["Documentation"]
            assert ranked.eligible_count == 1
            assert not ranked.top_member_tie
            assert ranked.exclusion_counts["MISSING_SKILLS"] == 3
            assert ranked.eligible[0].full_name == "Asha Menon"
            assert ranked.eligible[0].projected_remaining_hours == 26
            mira = await tools.resolve(session, "mira", employee=True)
            named = await reads.evaluate_candidates(
                session, actor, b.id, as_of=today, employee_id=mira
            )
            assert named.evaluated.reasons == [
                "MISSING_SKILLS",
                "INSUFFICIENT_CAPACITY",
            ]
            conditional = await reads.evaluate_candidates(
                session, actor, daily.overdue.examples[0].id, as_of=today
            )
            assert conditional.eligible_count == 0
            assert conditional.membership_required[0].full_name == "Ananya Rao"
            time = await tools.time(
                tools.TimeArguments(
                    start_date=date(2026, 12, 7),
                    end_date=today,
                    employee="Asha",
                    project="Billing",
                ),
                actor,
                session,
            )
            assert time.log_count == time.actual_hours == 0
            assert time.estimated_due_hours == 4
            await session.execute(
                text(
                    "UPDATE employees SET weekly_buffer_hours=40 WHERE full_name='Mira Das'"
                )
            )
            zero = await reads.evaluate_candidates(
                session, actor, b.id, as_of=today, employee_id=mira
            )
            assert zero.evaluated.projected_utilization is None
            overloaded = await reads.get_project_risks(
                session, actor, b.project_id, today
            )
            assert overloaded.overloaded_owners.total == 1
            assert overloaded.distinct_at_risk == 4
            assert overloaded.overloaded[0].capacity.remaining_hours == -34
            # Give a second member the same skill, available hours and utilization.
            await session.execute(
                text("UPDATE tasks SET estimated_hours=4 WHERE title='Neel finished'")
            )
            await session.execute(
                text("""INSERT INTO employee_skills(employee_id,skill_id)
                SELECT e.id,s.id FROM employees e CROSS JOIN skills s
                WHERE e.full_name='Neel Varma' AND s.name='Documentation'""")
            )
            tied = await reads.evaluate_candidates(session, actor, b.id, as_of=today)
            assert tied.top_member_tie and tied.eligible_count == 2
    finally:
        await db.engine.dispose()
