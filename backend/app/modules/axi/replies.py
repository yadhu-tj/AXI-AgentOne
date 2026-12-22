"""User-facing summaries for verified AXI read results."""

from datetime import date
from decimal import Decimal

from app.modules.axi.reads import CandidateResult, DailyOverview
from app.modules.tasks.assignment import Candidate


def daily_summary(report: DailyOverview, today: date) -> str:
    overdue = report.overdue.total
    due = report.due_today.total
    if report.as_of != today:
        when = f"On {report.as_of:%B} {report.as_of.day}, {report.as_of.year}"
        return f"{when}, {overdue} tasks were overdue and {due} were due that day."
    if not overdue and not due:
        return "Nothing is overdue or due today."
    if not overdue:
        return f"No tasks are overdue. {count_tasks(due)} due today."
    if not due:
        return f"{count_tasks(overdue)} overdue. Nothing is due today."
    return f"{count_tasks(overdue)} overdue and {due} due today."


def count_tasks(count: int) -> str:
    return f"{count} task is" if count == 1 else f"{count} tasks are"


def hours(amount: Decimal) -> str:
    value = format(amount.normalize(), "f")
    return f"{value} {'hour' if amount == 1 else 'hours'}"


def candidate_details(
    candidate: Candidate, result: CandidateResult, *, plural=False
) -> str:
    missing = candidate.missing_skill_ids
    reasons = candidate.reasons
    details = []
    if missing:
        names = ", ".join(result.task.required_skills[skill] for skill in missing)
        details.append(f"is missing required skills ({names})")
    elif result.task.required_skills:
        details.append("meets the skill requirements")
    if "EMPLOYEE_INACTIVE" in reasons:
        details.append("is inactive")
    if "PROJECT_MEMBERSHIP_REQUIRED" in reasons:
        details.append("needs to join the project first")
    remaining = candidate.projected_remaining_hours
    if "INSUFFICIENT_CAPACITY" in reasons:
        details.append(f"is {hours(abs(remaining))} short of the time needed that week")
    elif remaining >= 0:
        details.append(f"would have {hours(remaining)} left that week")
    if plural:
        verbs = {"is": "are", "meets": "meet", "needs": "need"}
        details = [
            verbs.get(d.split()[0], d.split()[0]) + d[d.index(" ") :] for d in details
        ]
    return (
        ", ".join(details[:-1]) + " and " + details[-1]
        if len(details) > 1
        else (details[0] if details else "did not meet the assignment requirements")
    )


def candidate_summary(result: CandidateResult) -> str:
    title = f"“{result.task.title}”"
    if person := result.evaluated:
        if not person.reasons:
            return (
                f"{person.full_name} has {hours(person.remaining_hours)} free that week "
                f"and meets the assignment requirements. Allowing {hours(result.task.estimated_hours)} "
                f"for {title} would mean {hours(person.projected_remaining_hours)} left."
            )
        elif person.reasons == ["PROJECT_MEMBERSHIP_REQUIRED"]:
            lead = f"{person.full_name} could take {title} after joining the project."
        else:
            lead = (
                f"{person.full_name} can’t take {title} under the current requirements."
            )
        return f"{lead} They {candidate_details(person, result, plural=True)}."

    candidates = result.eligible + result.membership_required
    gap = result.capacity_gap
    note = (
        f" {gap.full_name} has the skills but is {hours(abs(gap.projected_remaining_hours))} short."
        if gap
        else ""
    )
    if not candidates:
        if result.all_missing_skills:
            skills = ", ".join(result.task.required_skills.values())
            return f"No one available meets the skill requirements for {title}. Required skills: {skills}."
        return f"No one currently meets the assignment requirements for {title}.{note}"
    if not result.eligible:
        lead = f"Nobody on the project meets the requirements for {title}.{note}"
    elif result.top_member_tie:
        lead = f"The top two candidates are tied for {title}."
    else:
        lead = f"I’d recommend {candidates[0].full_name} for {title}."
    if len(candidates) == 1:
        person = candidates[0]
        subject = person.full_name if not result.eligible else "They"
        return f"{lead} {subject} {candidate_details(person, result, plural=bool(result.eligible))}."
    options = "\n".join(
        f"{i}. {person.full_name} {candidate_details(person, result)}."
        for i, person in enumerate(candidates, 1)
    )
    return f"{lead}\n{options}"
