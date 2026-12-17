import argparse
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from getpass import getpass
from urllib.parse import urlsplit

import httpx

from app.core.calendar import IST

DEPARTMENTS = ("Demo Delivery", "Demo Operations")
DEMO_SKILL = "Demo Accessibility Review"
SKILLED_EMPLOYEE = "Demo Neel Varma"
SKILLED_TASK = "Demo Review accessibility"
EMPLOYEES = {
    "Demo Asha Menon": "Demo Delivery",
    "Demo Neel Varma": "Demo Delivery",
    "Demo Mira Das": "Demo Operations",
}
PROJECTS = {
    "Demo Harbor Website": (
        "Demo Asha Menon",
        "ACTIVE",
        {
            "Demo Draft homepage": 4,
            "Demo Review accessibility": 6,
            "Demo Prepare launch notes": 2,
        },
    ),
    "Demo Cedar Inventory": (
        "Demo Neel Varma",
        "ACTIVE",
        {"Demo Map stock categories": 5, "Demo Check import samples": 3},
    ),
    "Demo Lantern Training": (
        "Demo Mira Das",
        "PLANNED",
        {"Demo Outline training guide": 4},
    ),
    "Demo Atlas Rollout": ("Demo Asha Menon", "ON_HOLD", {}),
}


def api(client, method, path, payload=None):
    response = client.request(method, path, json=payload)
    if response.is_error:
        raise ValueError(f"{method} {path} returned HTTP {response.status_code}.")
    return response.json() if response.content else None


def read_demo_rows(client, path, field, expected):
    rows = api(client, "GET", f"{path}?limit=100")
    by_name = {row[field]: row for row in rows}
    if len(rows) != len(by_name) or by_name.keys() - set(expected):
        raise ValueError(
            f"Unexpected records in {path}. Use a dedicated local demo database."
        )
    return by_name


def seed(client):
    departments = read_demo_rows(client, "/workforce/departments", "name", DEPARTMENTS)
    employees = read_demo_rows(client, "/workforce/employees", "full_name", EMPLOYEES)
    projects = read_demo_rows(client, "/projects", "name", PROJECTS)
    skills = read_demo_rows(client, "/workforce/skills", "name", {DEMO_SKILL})
    tasks = {}
    for name, project in projects.items():
        _, expected_status, expected_tasks = PROJECTS[name]
        path = f"/projects/{project['id']}/tasks"
        tasks[name] = read_demo_rows(client, path, "title", expected_tasks)
        allowed = {"PLANNED", expected_status}
        if expected_status == "ON_HOLD":
            allowed.add("ACTIVE")  # A prior run may have stopped between transitions.
        if project["status"] not in allowed or any(
            Decimal(task["estimated_hours"]) != expected_tasks[title]
            for title, task in tasks[name].items()
        ):
            raise ValueError(
                f"Demo records for {name} have been modified. Use a fresh demo database."
            )
        if (
            expected_tasks.keys() - tasks[name].keys()
            and project["status"] == "ON_HOLD"
        ):
            raise ValueError(f"{name} cannot accept its missing demo tasks.")
    if any(
        not row["is_active"] for row in [*departments.values(), *employees.values()]
    ):
        raise ValueError(
            "Some demo employees or departments are inactive. Use a fresh demo database."
        )

    today = datetime.now(IST).date()
    due = today + timedelta(days=7)
    for name in DEPARTMENTS:
        if name not in departments:
            departments[name] = api(
                client, "POST", "/workforce/departments", {"name": name}
            )
    for name, department in EMPLOYEES.items():
        if name not in employees:
            employees[name] = api(
                client,
                "POST",
                "/workforce/employees",
                {
                    "full_name": name,
                    "department_id": departments[department]["id"],
                    "designation": "Project coordinator",
                    "weekly_capacity_hours": 40,
                    "weekly_buffer_hours": 4,
                    "joining_date": today.isoformat(),
                },
            )
    skill = skills.get(DEMO_SKILL)
    if skill is None:
        skill = api(client, "POST", "/workforce/skills", {"name": DEMO_SKILL})
    skill_id = skill["id"]
    employee_path = f"/workforce/employees/{employees[SKILLED_EMPLOYEE]['id']}/skills"
    personal_skills = {row["id"] for row in api(client, "GET", employee_path)}
    if skill_id not in personal_skills:
        api(
            client,
            "PUT",
            employee_path,
            {"skill_ids": sorted(personal_skills | {skill_id})},
        )
    for name, (lead, status, expected_tasks) in PROJECTS.items():
        project = projects.get(name)
        if project is None:
            project = api(
                client,
                "POST",
                "/projects",
                {
                    "name": name,
                    "lead_employee_id": employees[lead]["id"],
                    "start_date": today.isoformat(),
                    "due_date": due.isoformat(),
                },
            )
        path = f"/projects/{project['id']}"
        for task_title, hours in expected_tasks.items():
            existing = tasks.get(name, {}).get(task_title)
            if existing is None:
                task_due = project["due_date"]
                if task_title == SKILLED_TASK:
                    task_due = max(
                        date.fromisoformat(project["start_date"]),
                        date.fromisoformat(task_due) - timedelta(days=1),
                    ).isoformat()
                api(
                    client,
                    "POST",
                    f"{path}/tasks",
                    {
                        "title": task_title,
                        "priority": "MEDIUM",
                        "estimated_hours": hours,
                        "due_date": task_due,
                        "required_skill_ids": [skill_id]
                        if task_title == SKILLED_TASK
                        else [],
                    },
                )
            elif (
                task_title == SKILLED_TASK
                and skill_id not in existing["required_skill_ids"]
            ):
                fields = {
                    key: existing[key]
                    for key in (
                        "title",
                        "description",
                        "priority",
                        "estimated_hours",
                        "due_date",
                    )
                }
                fields["required_skill_ids"] = [
                    *existing["required_skill_ids"],
                    skill_id,
                ]
                api(client, "PUT", f"{path}/tasks/{existing['id']}", fields)
        if status != "PLANNED" and project["status"] == "PLANNED":
            project = api(client, "PUT", f"{path}/status", {"status": "ACTIVE"})
        if status == "ON_HOLD" and project["status"] == "ACTIVE":
            api(client, "PUT", f"{path}/status", {"status": "ON_HOLD"})

    report = api(client, "GET", "/reports/organization")
    expected_statuses = {
        "ACTIVE": 2,
        "PLANNED": 1,
        "ON_HOLD": 1,
        "COMPLETED": 0,
        "CANCELLED": 0,
    }
    if (
        report["department_count"] != 2
        or report["active_employee_count"] != 3
        or report["skill_count"] != 1
        or report["project_status_counts"] != expected_statuses
        or sum(report["tasks"]["status_counts"].values()) != 6
        or Decimal(report["tasks"]["estimated_hours"]) != 24
    ):
        raise ValueError("The organization report did not match the demo baseline.")
    print(
        "Verified 2 departments, 3 active employees, 4 projects, and 6 tasks estimated at 24 hours."
    )


def main():
    parser = argparse.ArgumentParser(
        description="Seed the local AXI demo through its API."
    )
    parser.add_argument("--url", default="http://localhost:3000")
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    origin = args.url.rstrip("/")
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.username
        or parsed.password
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        parser.error("Use the origin of a local AXI demo instance.")
    password = os.getenv("AXI_DEMO_PASSWORD") or getpass(
        "Local demo administrator password: "
    )
    try:
        with httpx.Client(
            base_url=f"{origin}/api/",
            headers={"Origin": origin},
            timeout=15,
            trust_env=False,
        ) as client:
            login = api(
                client,
                "POST",
                "/auth/login",
                {"email": args.email, "password": password},
            )
            client.headers["Authorization"] = f"Bearer {login['access_token']}"
            seed(client)
    except (ValueError, httpx.HTTPError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
