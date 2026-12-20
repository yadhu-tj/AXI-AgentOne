# AXI Workforce

Find who can take a task, see the skills and capacity behind the recommendation,
and approve the assignment. AXI records the change and the project board shows
who owns the task. The workspace is for a software company and tracks delivery
projects, engineering capacity, leave, and time. It serves a single organization
using a React frontend, FastAPI backend, and PostgreSQL. The backend includes
database migrations and health endpoints.
See the [implementation plan](PROJECT%20.md%20Doc/07_implementation_plan_v1.1.md) for milestone scope.

## Local setup

For a software delivery walkthrough, the separate
[`seed_software_workspace.sql`](backend/scripts/seed_software_workspace.sql)
fixture uses a fresh database with one administrator. It creates Billing
Platform, Customer Portal, and Observability Rollout, with eight tasks across
to-do, in-progress, review, and done. It includes named owners, one overdue
unassigned task, skill requirements, and example time entries. Existing
workspaces should use their own database so this dataset can be removed as a unit.

Install Python 3.12 and Docker with Compose. Run these commands from the repository
root in PowerShell.

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -e './backend[dev]'
Copy-Item .env.example .env
Copy-Item backend/.env.example backend/.env
```

Set three distinct passwords in the root `.env`. In `backend/.env`, configure
`DATABASE_URL` for `erp_runtime` and `MIGRATION_DATABASE_URL` for `erp_migrator`
using the corresponding passwords and the same database name and port. Use random
hexadecimal passwords or percent-encode special characters in the URLs. Both
files are ignored by Git.

Set `AUTH_SIGNING_KEY` in `backend/.env` to a random value generated with
`python -c "import secrets; print(secrets.token_urlsafe(48))"`. Set
`AUTH_ORIGIN=http://localhost:3000` for the local browser.

```powershell
docker compose up -d --wait postgres
& $python -m alembic -c backend/alembic.ini upgrade head
& $python -m app.modules.identity.bootstrap
& $python -m uvicorn app.main:create_app --factory --reload --reload-dir backend/app
```

Enter the first administrator’s email and password when the bootstrap command prompts you.

`GET /health/live` checks the API process. `GET /health/ready` uses runtime
credentials to query the migrated schema and returns 503 when the check fails.

### Frontend

Install Node.js 24. With FastAPI running on port 8000, open a second terminal
at the repository root and run:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open [the local workspace](http://localhost:3000) and sign in with your first
administrator account. Keep `AUTH_ORIGIN=http://localhost:3000` in
`backend/.env` for local testing. If FastAPI uses a different address, set
`AXI_BACKEND_URL` in the frontend terminal before starting Vite.

### Local demo walkthrough

Use the configured frontend, API, and administrator with a dedicated local demo
database. Seed the dataset with one command from the repository root:

```powershell
& $python backend/scripts/seed_demo.py --email admin@example.invalid
```

Use your local demo administrator’s email and enter its password at the
prompt. The seed checks for unrelated records before writing, can resume after
a partial run, and verifies the organization report afterward.

1. On **Overview**, check for **3 active employees** and **2 active projects**.
2. On **Overview**, select **Demo Review accessibility** to open that exact task.
3. In **Reports**, run the **Organization** report and confirm **4 projects**
   across 2 active, 1 planned, and 1 on hold. Confirm **2 departments**.
4. Run the **Tasks** report for the demo projects’ due dates. The baseline is
   **6 tasks and 24 estimated hours**.
5. In **AXI assistant**, select **Draft assignment**, **Demo Harbor Website**,
   and **Demo Review accessibility**. The skill fit table shows that **Demo Neel
   Varma** meets the accessibility requirement and **Demo Asha Menon** is missing
   it. Review the proposed capacity and whether Neel will join the project. On a
   disposable demo database, approve the proposal and return to the board to see
   Neel’s name on the task. You can reject the proposal to keep it unassigned.

Set `AXI_ENABLED=true` to use assignment proposals. This walkthrough and button
approval work without Groq or Sarvam keys. If Groq is configured, also ask
“How many projects are there?” and expect **4**. Voice remains optional.

### Frontend checks

From `frontend`, run:

```powershell
npm test
npm run build
npx playwright install chromium
npm run test:browser
```

The browser suite uses fixture API responses and simulated audio. It checks
sign-in, session recovery, role navigation, the board, report retry, WAV
dictation and button confirmation when microphone permission is denied.

The separate `npm run test:demo` check uses the real API. Run it against a
fresh, seeded, disposable local demo with `AXI_ENABLED=true`. Set
`AXI_DEMO_TEST_ORIGIN` to its browser URL if it differs from `http://localhost:3000`.
Supply `AXI_DEMO_TEST_EMAIL` and `AXI_DEMO_PASSWORD` in the test process environment.
This check approves one assignment and reloads the board to verify the assignee.

Docker runs `backend/scripts/init.sql` on the first startup of an empty data
volume. To provision a native PostgreSQL database or an existing Compose
volume, first create the target database if needed and set
`ERP_MIGRATOR_PASSWORD` and `ERP_RUNTIME_PASSWORD` in the environment of the
process running `psql`. Then run
`psql -X -U postgres -d workforce_erp -f backend/scripts/init.sql` as the
bootstrap administrator before running Alembic. Add the host and port for your
server. Provisioning updates the two login passwords, so reuse the current
values when provisioning another database on the same server. Managed
PostgreSQL needs equivalent role grants and permission to install `btree_gist`.
Provide the migration URL to the migration process and the runtime URL to the API.

## Verification

The local checks use the same commands as GitHub Actions.

```powershell
& $python -m ruff check backend
& $python -m ruff format --check backend
& $python -m alembic -c backend/alembic.ini check
& $python -m pytest backend
```

For the full test suite, use a separate PostgreSQL database. For example, set
`POSTGRES_DB=workforce_erp_test` and `POSTGRES_PORT=55433` in a separate Compose
environment file and start it with
`docker compose --env-file .env.test -p workforce-erp-test up -d --wait postgres`.
Set `MIGRATION_DATABASE_URL` to the test migrator URL and
`TEST_DATABASE_URL` to the test runtime URL, then run `alembic upgrade head`
with the configuration above before running Pytest. Use a separate database and
credentials for demos as well. Integration tests skip when `TEST_DATABASE_URL`
is unset.

Migration 001 scopes proposal deduplication to an AXI session and client request
UUID. Milestone 07 will define how the API accepts and reuses that UUID.

## API authentication

Use `POST /api/auth/login` with a JSON email and password, then send the returned
access token as a Bearer token to `GET /api/auth/me`. The browser sends the
Secure refresh cookie to `POST /api/auth/refresh` and `POST /api/auth/logout`.
Serve the browser and API through the same HTTPS origin. Send the configured
Origin header on these POST requests. Send the current Bearer token on logout
so it can revoke the same session if a refresh has just rotated the cookie.
Each refresh replaces the previous token while preserving the session's original
expiry. A stale cookie by itself returns HTTP 401 on logout.

## Account and workforce administration

- Administrators create invited accounts under `/api/accounts` using temporary
  passwords. An account can be linked to an existing employee profile. The
  account must change its password before using workforce endpoints.
- `POST /api/auth/change-password` and `POST /api/auth/logout-all` require a
  Bearer token and revoke all sessions for that account. Password resets,
  role changes, and account deactivation also revoke existing sessions.
- Administrators manage departments, employee profiles, and the skill catalogue
  under `/api/workforce`. Updates use PUT, and employee skill updates replace
  the complete set. Employees and team leads can read their own profile and
  skills. Project-based access will be added with project membership.
- Deactivation preserves records. Resolve unfinished assignments, project
  leadership, and pending leave before deactivating an employee. Deactivation
  also disables any linked active account. Deactivate or move active employees
  before deactivating their department.

Write operations record the actor, request identifier, and relevant changes in
the same transaction as the business update. Endpoint schemas are available
through FastAPI's `/docs`.

## Projects and tasks

Administrators create projects under `/api/projects` and can change the lead.
Creating a project or appointing a lead also activates that employee's project
membership. Administrators and the project's lead manage the project and its
members. Other active members can view the project summary and their own tasks.

Projects start as `PLANNED` and can move to `ACTIVE`. Active projects can be
put on hold or completed. An on-hold project must be resumed before completion.
Completion requires every task to be done or cancelled. Any open project can
be cancelled, which cancels unfinished tasks in the same transaction and
preserves completed tasks.

Create tasks under `/api/projects/{project_id}/tasks` while the project is
planned or active. Assignees can start their tasks and submit them for review.
An administrator or the project's lead can approve completion, return a task
from review, or cancel an unfinished task.

Managers can get recommendations and update assignments under each task's
`/recommendations` and `/assignment` endpoints. Assignment requires an active
project and an active member. Missing skills and insufficient capacity require
an explicit `override_reason`, which is recorded in the audit trail. Changes
to an assigned task's estimate, deadline, or skills recheck eligibility.
Reassignment and unassignment close the old assignment and reset the task to
`TO_DO`.

## Time logs

Assignees record actual hours under each task's `/time-logs` endpoint and can
review their history at `GET /api/time-logs`. Work dates use Asia/Kolkata and
must overlap an assignment. The API enforces the 24-hour daily cap across
tasks. Administrators and project leads must give a correction reason when
editing another employee's log or correcting work on a closed task. Actual
hours are separate from weekly estimated allocation.

## Leave and weekly capacity

Employees submit leave under `/api/leave-requests` and can cancel their own
pending requests. Administrators approve or reject requests and can cancel
approved leave. If approval would create or worsen an overload, the API returns
`409` with `error.details.acknowledged_overload`. Resubmit that list after
review. Approval recalculates the impact before saving.

Use `GET /api/workforce/employees/{employee_id}/capacity?week_of=YYYY-MM-DD`
for the ISO week containing the supplied business date. The response includes
contractual hours, approved weekday leave, buffer, and estimated task allocation.
Administrators can view any employee's capacity. Team leads can also view capacity
for active members of projects they lead.

## Reports

The read-only reporting APIs are under `/api/reports`.

| Endpoint | Period and contents |
|---|---|
| `GET /organization` | Current employee, department, skill, project, and task totals for administrators |
| `GET /projects/{project_id}` | Status counts, overdue tasks, completion ratios, and logged hours across visible records |
| `GET /workload/{employee_id}?week_of=YYYY-MM-DD` | Weekly capacity, utilization, and actual hours across projects |
| `GET /tasks` | Tasks due in the period, with totals and paginated records |
| `GET /leave` | Overlapping requests and weekday fractions by status for administrators or the requesting employee |
| `GET /time` | Actual hours by work date, estimated hours by task due date, and the difference for the period |

Task, leave, and time reports take inclusive `start_date` and `end_date`
parameters. Task and time reports accept an optional `project_id`. Totals
cover the full authorized period when detail rows are paginated.
Completion ratios exclude cancelled tasks. Ratios with a zero denominator
return `null`. Historical workload uses current contractual hours and buffer.
Time variance compares hours logged in the period with estimates due in that
same period.

## AXI text chat

AXI is disabled by default. To enable it, set `AXI_ENABLED=true` and
`GROQ_API_KEY` in the backend environment. `GROQ_MODEL` defaults to
`openai/gpt-oss-20b`. When enabled, chat prompts and selected report results
are sent to Groq. Use a test database with synthetic data for live evaluation.

Authenticate as an administrator, create a session with `POST /api/axi/sessions`,
then send `{"content":"How many employees are active?"}` to
`POST /api/axi/sessions/{id}/messages`. The corresponding GET returns the
session history. The session's `/close` endpoint closes it to new turns.
Administrators can pause provider use with `PUT /api/axi/settings` and
`{"enabled":false}`. The environment switch takes precedence.

The text adapter exposes [eight native tools](backend/app/modules/axi/native.py).
Seven read projects, tasks, employees, workload, candidates and reports.
Only `prepare_assignment` can request a reviewable draft. It cannot confirm one.
The model interprets English, Malayalam, Manglish and mixed prompts. Live
language quality remains unverified. Without a provider, limited local English
lookups, explicit proposal commands and the structured form remain available.
Try “Brief me in two sentences” for overdue work and tasks due today in IST.
The local briefing lists up to three examples per group and supports follow-ups
such as “What about the second one?” Ordinary assignment sentences have no offline parser.
The text service runs one turn at a time per process. Each user has separate
rolling one-minute limits for provider-backed turns (`AXI_TURNS_PER_MINUTE`,
default 4) and local attempts (`AXI_LOCAL_TURNS_PER_MINUTE`, default 30).
A provider failure followed by local fallback can use both budgets. Local-only
questions use no provider quota. The shared provider call limit still applies. Run a single worker for a
shared local budget. The test suite uses a fake provider and requires no key.

### Conversation references

After a direct task list, try “Who owns the second one?” followed by “When is it due?”.
AXI looks up the displayed record again, even if its due date has changed the board order.
References belong to one administrator and one open conversation. They expire after
15 minutes of inactivity, independently of proposal expiry. A new list replaces the
previous list. Initial daily briefings number distinct example tasks in display
order. Compatible workload and report checks retain the task and candidate
list. Approval still checks current eligibility. A clarification can retain multiple choices.
Only verified results supply references. A candidate list belongs to one task.
After several candidates appear, select a unique name, employee code or list
position. AXI shows a fresh shortlist and waits for a selection before drafting.
Examples include “Assign it to Neel,” “രണ്ടാമത്തെ ആളിന് കൊടുക്കൂ” and
“Neelinu assign cheytho.” The shortlist check supports a bounded set of choices
and asks for clarification if it cannot verify the target. A contextual draft
requires both `expected_sequence` and `client_request_id`.

Text clients can send `expected_sequence` on the message POST. Use the last displayed
message's `sequence_number`, or zero for an empty chat. A stale turn returns HTTP 409
with `AXI_SESSION_CHANGED`. Refresh the transcript and review the draft before resending.
The browser retains unsent text. Retries of an existing proposal keep the same
`client_request_id`. The session's internal workflow object stays server-side.
Provider-backed questions may include the current names of displayed records
with compact references. Use fictional data and an agreed budget for live tests.

### Assignment proposals

With a configured text provider, try `Assign Demo Review accessibility to Demo Neel Varma`. AXI looks
up the task and employee, asks for clarification when it cannot identify one
match, and puts any required project membership on the proposal for review.
The assignment is applied only after confirmation.

Use the trash button beside a conversation to delete its messages. Deleting a
chat dismisses its pending proposal and preserves completed assignments and the
audit trail. Existing local databases need migration `003` for chat deletion.

Under **Workforce → Administration**, an admin can change account roles, reset
passwords, and browse audit history.

In an open AXI conversation, select **Draft assignment**, choose an active
project, a task, and an eligible employee, then select **Create proposal**.
The proposal card shows the task, assignee, and projected remaining capacity
before you confirm. If the employee is outside the project, the draft says
that approval will also add them as a member.

Send an explicit command such as `propose assign TSK-000001 to EMP-000002`
through the session's messages endpoint. For a nonmember, use
`propose add member and assign TSK-000001 to EMP-000002`. A client can also send
the `proposal` object with `action_type`, `task_id`, and `employee_id` to use a
structured selection. Include a UUID in `client_request_id` and reuse it when
retrying the same proposal. A retry with the original text and request ID returns the saved draft without a second model call.

The response includes a structured proposal for review. An administrator can
have one pending proposal per AXI session. Proposals expire after 15 minutes.
Use `GET /api/pending-actions` or `GET /api/pending-actions/{id}` to recover the
current state. Closing the AXI session resolves its pending proposal.

Use `POST /api/pending-actions/{id}/confirm` for the administrator's button
confirmation, or `POST /api/pending-actions/{id}/reject` to decline. These
requests return the stored terminal outcome on retry. Confirmation rechecks
the task, membership, required skills, and capacity before committing the
assignment, history, and audit entries together. It runs independently of Groq.
Use `python -m app.modules.pending_actions.expire` to record expiry for
unattended proposals.

### AXI voice

Voice is off by default. For supervised testing, set `SARVAM_API_KEY` and
`AXI_VOICE_ENABLED=true` in `backend/.env`. Switch on
`AXI_VOICE_CONFIRMATION_ENABLED=true` only for supervised confirmation.
Administrators can pause voice and confirmation at runtime with
`PUT /api/axi/voice/settings` using `enabled` and `confirmation_enabled`.

- `POST /api/axi/sessions/{id}/voice/transcribe` transcribes a WAV recording.
  Review the transcript, then send it through the existing text endpoint.
- `POST /api/axi/sessions/{id}/messages/{message_id}/speech?language=ml-IN`
  returns WAV audio for an assistant message. Use `en-IN` for English.
- After playback finishes, use `POST /api/pending-actions/{id}/voice-challenge`.
  Within 15 seconds, send the recording to
  `POST /api/pending-actions/{id}/voice-confirm` with the nonce in the
  `X-AXI-Voice-Challenge` header. Upload a mono, 16-bit PCM WAV recording
  of up to 12 seconds with `Content-Type: audio/wav`. Sample rates from
  8 to 24 kHz are accepted. Use 16 kHz for the speech adapter.

Confirmation accepts exact phrases such as “Confirm assignment”,
“അസൈൻമെന്റ് സ്ഥിരീകരിക്കൂ”, and “Assignment confirm ചെയ്യൂ”.
Rejection accepts “Reject assignment”, “അസൈൻമെന്റ് വേണ്ട”, and
“Assignment cancel ചെയ്യൂ”. Each submitted challenge is single-use.
Keep the button available for unrecognized speech, provider failures,
or expired challenges. Voice confirmation requires supervision and a
signed-in administrator.

### Supervised browser voice check

Use fictional projects and tasks. Start the backend with AXI and the required
voice controls enabled, then sign in as an administrator at `localhost:3000`.

Open a conversation and select **Start live voice**. Choose **English** for
short English phrases or **Malayalam + English** for mixed speech before
starting. Say a phrase and pause. AXI mutes the microphone while it prepares and plays
its reply. When playback finishes, the mic reopens for your next question. Select **End live voice** to release the microphone.
Voice turns are sent after a pause or when one turn reaches the capture limit.
If a pause leaves AXI listening, use **Send voice now**. The mic level meter
shows whether Chrome is receiving input.

1. In **AXI assistant**, use **Dictate message** to record a Malayalam request
   and a mixed Malayalam-English request. Check that the transcript appears
   in the message field for review before sending it.
2. On an assistant reply, play it in Malayalam and English. Check audio playback
   and verify the browser microphone indicator clears after stopping recording.
3. Ask AXI for separate assignment proposals on different tasks. For each,
   play the proposal reply, choose **Confirm by voice**, and record one of the
   confirmation phrases above. Check the proposal status and task assignee.
4. Deny microphone permission or let a challenge expire. Verify the pending
   proposal is still actionable with **Confirm** or **Reject**.

The PostgreSQL suite covers one-time challenges and competing confirmations.
The supervised check exercises the microphone, speaker, and live speech provider.
