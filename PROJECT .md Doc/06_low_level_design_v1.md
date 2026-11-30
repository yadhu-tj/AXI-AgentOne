# Workforce & Agentic ERP — Low-Level Design

**Version:** 1.0 — review draft | **Assistant:** AXI | **Scope:** solo portfolio V1, fictional digital agency of 30–100 employees | **Date:** 30 November 2026

## Document status and scope

This document consolidates the ten LLD discussions. It is a design baseline, not an implementation or test report. Earlier feasibility experiments used the name Jarvis; AXI is the current name. The core ERP must work independently of AI. Mandatory V1 voice and button confirmation supersede the earlier button-only baseline. Proposed numerical defaults require measurement. The master specification, HLD, ADRs and database design still require reconciliation; this document does not modify those files.

## 1. Backend project structure

Use a feature-based modular monolith: Python 3.12, FastAPI, SQLAlchemy 2 async, asyncpg, Alembic, Pydantic 2 and Settings, Uvicorn, HTTPX, Groq SDK, Argon2id, PyJWT, Pytest and Ruff. Pin compatible versions during implementation. React/TypeScript frontend remains separate; Docker supports reproducible deployment. No microservices, Redis, Celery, LangChain or local LLM required.

```text
backend/
  app/
    main.py
    core/
      config.py database.py security.py dependencies.py
      unit_of_work.py locking.py transaction_retry.py
      exceptions.py exception_handlers.py error_codes.py
      middleware.py logging.py resilience.py
    modules/
      identity/ workforce/ projects/ tasks/ leave/
      capacity/ time_tracking/ audit/ reporting/
      pending_actions/ system_settings/ axi/
    integrations/
      llm/ base.py groq.py
      speech/ stt_base.py tts_base.py sarvam.py
  migrations/
  tests/
  scripts/
  pyproject.toml
  alembic.ini
  Dockerfile
  .env.example
```

Each feature owns its routers, schemas, models, repositories, services and policies as needed. Use native FastAPI dependency injection and domain-specific repositories rather than generic CRUD abstractions. Public service interfaces define cross-module dependencies. Core business modules do not depend on AXI; AXI does not directly access other modules' repositories. The outer application workflow owns the transaction. Inner services share the session and never independently commit. External adapters isolate provider-specific APIs. Use asynchronous I/O and synchronous lightweight deterministic calculations.

| Module | Principal services |
|---|---|
| Identity | AuthenticationService, AuthorizationService, SessionService, AccountService |
| Workforce | EmployeeService, DepartmentService, SkillService |
| Projects | ProjectService, MembershipService |
| Tasks | TaskService, AssignmentService |
| Leave | LeaveService |
| Capacity | CapacityService, EligibilityService, RecommendationService, CalendarService |
| Time tracking | TimeLogService |
| Audit/reporting | AuditService, ReportingService |
| Pending actions | ProposalService, ConfirmationService, ChallengeService, ExecutionService |
| Settings | SettingsService |
| AXI | AgentOrchestrator, SessionService, PolicyGate, ToolExecutor |

## 2. Database access and unit of work

Use PostgreSQL Read Committed by default, an async engine and async_sessionmaker with expire_on_commit=False and autoflush=False. Initial pool settings per worker: pool_size=5, max_overflow=5, pool_timeout=10 seconds, pre_ping enabled. Verify against hosting connection limits. No global AsyncSession or concurrent sharing of a session.

```python
@asynccontextmanager
async def unit_of_work():
    async with SessionFactory() as session:
        async with session.begin():
            yield session
```

Illustrative code only. Repositories expose targeted operations such as get_for_update and list_employee_weekly_tasks; explicitly flush when subsequent queries need pending writes. Materialize DTOs before closing sessions; use eager loading, pagination, SQL aggregation and batch queries. Never hold a transaction open while awaiting Groq, Sarvam or human approval. AXI reads, proposal creation and confirmation use separate short units of work. Multi-query coherent reports may use short Repeatable Read transactions.

Alembic migrations run as a controlled deployment step, not on each worker startup. Review generated migrations, particularly partial unique indexes, exclusion constraints, grants and data migrations. Test clean installation and upgrade paths. Use separate migration and runtime database roles. Unknown commit outcomes require verification, not blind retries.

## 3. Authentication, authorization and RBAC

Admin-created accounts only; no public signup. Bootstrap the first administrator securely. Hash passwords with Argon2id using bounded worker threads. Temporary passwords require change; administrator-assisted reset revokes sessions. Protect the last active administrator with a concurrency-safe invariant.

Access JWT: 15 minutes, HS256 with fixed algorithm and issuer/audience/type validation; claims sub, sid, jti, type, iss, aud, iat, exp. Do not trust role claims. Store access token in frontend memory. Refresh token: opaque cryptographically random secret, hashed in auth_sessions, fixed seven-day session lifetime, rotate under row lock, HttpOnly Secure cookie restricted to auth path. Frontend single-flight refresh. No localStorage/sessionStorage token persistence. Same-origin reverse proxy preferred; exact cookie SameSite, CSRF and origin policies must be finalized. Existing schema does not provide full historical refresh-token reuse detection.

Every protected request checks current user role, active status and session validity against PostgreSQL. Mutations revalidate authority inside the transaction. ActorContext is immutable trusted server data: user_id, session_id, role, employee_id. Never accept these authority fields from LLM arguments.

| Role | Scope |
|---|---|
| ADMIN | Organization-wide administration, leave approval, AXI, settings |
| TEAM_LEAD | Led projects and scoped members/tasks; manual overrides within authority |
| EMPLOYEE | Own tasks, workload, leave and time logs; limited member project view |

AXI is not a separate principal. It acts on behalf of the authenticated administrator, cannot grant permissions, override eligibility, execute SQL or confirm its own proposal. Voice confirmation is not biometric authentication. Public demo voice disabled by default.

Proposed auth endpoints: login, refresh, logout, logout-all, me, change-password; admin account creation, role changes, deactivation and reset. Add users.must_change_password boolean default false. Exact rate limits and refresh replay handling remain API/security design items.

## 4. Core domain services

### Workforce

Employee profiles may exist without accounts; admin accounts may exist without employee profiles. UUIDv4 identifiers are authoritative; unique employee/project/task codes are human-readable. Generate codes with PostgreSQL sequences; gaps acceptable. Names are not unique. Resolve ambiguous names using code, department and designation. Skills use normalized catalogue IDs, no proficiency scoring. Employees belong to one department. Deactivation preserves history, blocks unresolved unfinished assignments, active leadership and pending leave, and atomically disables linked login/revokes sessions where applicable. Last-admin protection still applies.

### Projects and membership

Project states: PLANNED, ACTIVE, ON_HOLD, COMPLETED, CANCELLED. Planned projects permit task creation but not assignment. Active projects permit both. On hold retains allocations but blocks new tasks/assignments. Completion requires all tasks Done or Cancelled. Cancellation atomically cancels unfinished tasks and releases their estimated allocations; Done and time history remain. Terminal projects cannot receive new assignments. Lead must be active member; member removal blocked while unfinished assigned tasks remain. AXI may recommend across the organization; nonmember assignment requires explicit compound membership-and-assignment approval. Leads cannot grant access outside their scope.

### Tasks and assignments

Task lifecycle: TO_DO → IN_PROGRESS → IN_REVIEW → DONE; scoped lead/admin approves completion or returns review to IN_PROGRESS. Assignee performs ordinary progression; any broader manager progression permission requires explicit reconciliation with original requirements. Scoped lead/admin may cancel unfinished tasks. Done and Cancelled terminal in V1. Single assignee. Reassignment/unassignment resets unfinished task to TO_DO, preserves logs and closes assignment history. Changes to estimate, due date or skills revalidate affected assignment. Manual authorized capacity/skill overrides require explicit reason and audit; AXI strictly blocked from violations. Both use shared AssignmentService with trusted server-side execution policy.

### Leave

PENDING → APPROVED/REJECTED/CANCELLED; approved cancellation separately authorized. Admin approval in V1. Casual/Sick/Other; full or half day, half-day single date; no overlapping active requests, including two half-days on same date. Mon–Fri schedule, no holidays, entitlements or payroll. Approved leave reduces capacity; approval causing overload requires fresh acknowledgment and audit, no automatic redistribution. This is a demo assumption, not verified company policy.

### Time tracking

Manual logs only; positive decimal hours, no future work dates, max 24 hours per employee/day enforced transactionally. Actual hours are SUM of logs, never substituted for estimated allocation. Preserve previous assignee logs and assignment periods. Own edits before completion; authorized audited corrections after completion. No logging on unassigned tasks. Historical assignment-period and correction permissions require precise API rules.

## 5. Capacity and eligibility engine

Use pure Python Decimal calculations with async batch retrieval. Single Asia/Kolkata business timezone; UTC instants in TIMESTAMPTZ, local DATE for deadlines and leave. ISO week Monday–Sunday; working days Monday–Friday. Daily contractual capacity = weekly contractual capacity / 5. Approved leave is intersected with target week and weekdays, weighted by day fraction. Keep sufficient intermediate precision; define rounding at output boundary.

```
assignable = max(0, contractual - approved_leave - buffer)
remaining = assignable - allocated_estimates
positive_availability = max(0, remaining)
overallocation = max(0, -remaining)
```

Allocate entire estimate to ISO week of due date. Done tasks still count; Cancelled and unassigned tasks do not. On-hold allocations remain. Overdue work is flagged separately, not silently rolled into current week. No weekly workload table or historical snapshots. Historical calculations can change when contractual capacity changes. Actual hours do not change estimated allocations.

Eligibility requires active employee, valid active project/task, all required skill IDs, sufficient capacity and membership or authorized compound action. No semantic skill guessing. Exact capacity allowed; zero effective capacity excluded for positive tasks. No required skills means skill check passes. When editing existing assignments exclude their previous allocation before evaluating replacement.

Ranking: existing member first; then lower projected utilization (allocated + proposed hours)/assignable; then higher remaining hours; then stable employee code. Return reasons for exclusions, including overlapping reasons. No performance or experience scoring. Recommendations are advisory snapshots, not reservations.

| Employee | Effective capacity | Allocated | Remaining |
|---|---:|---:|---:|
| Arjun | 40 | 24 | 16 |
| Rahul K. | 40 | 32 | 8 |
| Rahul S. | 40 | 20 | 20 |
| Meera | 32 | 28 | 4 |

Fictional Apollo task requires 12h, Python and FastAPI. Arjun is eligible and has 4h remaining after assignment. Other candidates may fail skills or capacity. Confirmation recalculates fresh under lock. Material task changes (estimate, deadline, required skills) invalidate the proposal.

## 6. Transaction management and concurrency

Use pessimistic row locks for integrity-critical mutations, fresh reads after locks, short transactions and database constraints. Lock hierarchy proposed for all workflows:

1. Global integrity guards and relevant settings.
2. User accounts.
3. Authentication sessions.
4. AXI sessions.
5. Pending actions.
6. Department and skill catalogue records.
7. Projects.
8. Tasks.
9. Employees.
10. Dependent records (membership, history, leave, time logs, etc.).

Acquire only needed locks; sort IDs within each category. If a newly discovered record belongs earlier in the hierarchy, restart the transaction. Account for implicit foreign-key locks. The hierarchy is not yet proven against implementation.

| Operation | Principal locks (in addition to applicable authority locks) |
|---|---|
| Assign/unassign/edit task allocation | Project, task, affected employee |
| Reassign | Project, task, both employees in stable order |
| Change required skills | Catalogue, project, task, employee |
| Leave approve/cancel | Employee, leave request |
| Capacity/buffer change | Employee |
| Employee skills change | Catalogue, employee |
| Remove project member | Project, relevant tasks, employee, membership |
| Cancel project | Project, affected tasks, affected employees |
| Time log | Project, task, employee |
| Confirm AXI action | AXI session as needed, pending action, project, task, employee |

All capacity-affecting mutations must coordinate on employee row, not just task row. Example: Arjun has 16h free; competing 12h and 10h assignments cannot both pass without explicit authorized manual override. First commits; second recalculates and rejects. Leave approval may create overload only after fresh acknowledgment. Compound membership, assignment, history, audit and action status commit atomically. Audit failure rolls back business mutation. Last-admin invariant uses transaction-scoped advisory lock before user locks.

Initial lock timeout 3s, statement timeout 10s, pool timeout 10s. At most two retries after initial attempt for known-safe deadlock/serialization/selected lock timeout; fresh UoW, randomized exponential backoff. No external requests inside transactions. Unknown commit requires status verification. Use database constraints for uniqueness, FK, checks, leave exclusion and one open assignment-history record. Test with independent connections and controlled barriers.

## 7. AXI pending action engine

Only ASSIGN_TASK and ADD_MEMBER_AND_ASSIGN_TASK supported. Explicit backend handler registry and strict Pydantic schemas. LLM can prepare, never confirm or execute. Deterministic policy gate uses original input and trusted context; default READ_ONLY, explicit supported action commands enable PROPOSAL_ALLOWED. Ambiguous commands clarify or offer explicit UI proposal option. No second LLM call. Reject proposal tool calls in read-only mode even if model requests them.

```mermaid
flowchart TD
  U[Administrator] --> A[AXI orchestrator]
  A --> G[Intent and tool policy gate]
  G --> P[Proposal service]
  P --> S[(Pending action)]
  S --> H[Human review]
  H --> B[Button confirmation]
  H --> V[Voice challenge and STT]
  B --> C[Confirmation service]
  V --> C
  C --> D[Domain assignment service]
  D --> T[Atomic assignment history audit and result]
```

State machine: PENDING → EXECUTED, REJECTED, FAILED or EXPIRED; all destination states terminal. No persistent EXECUTING state. Proposal TTL 15 minutes; no capacity reservation. One active proposal per AXI session; resolve previous before creating another. Enforce under session lock, with database uniqueness where appropriate and lazy expiry. Deduplicate creation per originating request. Payload immutable, constructed by backend: action type, task/employee/project UUIDs, estimate decimal string, due date, required skill IDs, expected unassigned state and membership requirement. Owner, expiry and status never supplied by LLM.

Proposal card and spoken approval prompt derive from structured backend data, not model free text. Display employee identity, project/task, estimate, available/remaining capacity and membership impact. Voice and button both mandatory V1.

### Voice confirmation

After TTS playback completes, stop playback, clear microphone buffers, apply short delay and issue server challenge. Listen for approximately 15 seconds. Challenge is cryptographically random, single-use, bound to action, user, auth session and AXI session; store hash, expiry, used timestamp and auth-session reference. Replacement invalidates old challenge. Backend receives bounded audio, calls Sarvam STT outside transaction and validates exact normalized allowlisted phrases. No raw audio persistence. No LLM confirmation call. Initial phrases: “Confirm assignment”, “Reject assignment”, “അസൈൻമെന്റ് സ്ഥിരീകരിക്കൂ”, “അസൈൻമെന്റ് വേണ്ട”, “Assignment confirm ചെയ്യൂ”, “Assignment cancel ചെയ്യൂ”. Test actual transcription variants; reject negation, casual yes/okay and ambiguity. Voice rejection uses rejection handler.

Server checks timely audio receipt within challenge window; separate bounded STT processing deadline. Final transaction rechecks proposal expiry, challenge identity, consumption/replacement and authentication. Exact receipt/processing proof and one-use protocol need security review. Disable microphone during TTS, processing, inactive proposal or tab closure. Only one voice interaction per frontend instance. Voice is not proof of speaker identity; ambient speech/replay remains a risk. Public voice off; supervised demo only. Button fallback always available subject to authority and action validity.

### Confirmation transaction

Revalidate actor/session, lock action, verify owner/state/expiry/challenge, lock project/task/employee, compare snapshot, recalculate eligibility, apply membership if explicitly approved, assign, update history, audit, persist execution_result and mark EXECUTED in same transaction. No external calls while locked. Capacity change still sufficient may execute; insufficient capacity, inactive employee, missing skill, changed task or invalid project rejects. Existing membership may avoid redundant insert if compound approval still valid. Duplicate confirmation returns original authorized outcome. Terminal business failures may persist FAILED without business mutation; unexpected partial writes roll back first. Never mark failed blindly after unknown commit. Temporary failures may leave action pending. Expire lazily under lock and use periodic maintenance command.

Proposed endpoints: GET /api/pending-actions and /{id}; POST /{id}/confirm, /reject, /voice-challenge, /voice-confirm. Voice and button converge on ConfirmationService. No generic public arbitrary proposal endpoint. Persist structured outcome independently of Groq availability.

## 8. Audit and reporting

AuditService records events, before/after changes, overrides, entity history and action history. Audit rows contain actor_user_id, action, entity_type, entity_id, source MANUAL/AXI/SYSTEM, old_values/new_values JSONB, reason, pending_action_id, request_id, server timestamp. Actor is human admin for AXI. Compound events share request/action IDs. Use event-specific allowlists; exclude password hashes, tokens, keys, nonce, raw audio and private leave descriptions. Runtime DB role INSERT/SELECT only on audit table, no UPDATE/DELETE; privileged administrators remain capable of tampering. Business audit insertion is atomic with mutation. Audit meaningful identity/workforce/project/task/leave/time/AXI/settings/override events; operational/security failures logged separately. No arbitrary audit write endpoint.

ReportingService calculates on demand from PostgreSQL and shared Capacity Engine. No reporting database, cache, materialized view or warehouse V1. Six categories and read-only AXI tools:

| Category | Tool |
|---|---|
| Organization overview | get_organization_overview |
| Workload | get_workload_report |
| Project progress | get_project_report |
| Tasks | get_task_report |
| Leave | get_leave_report |
| Time | get_time_report |

Report assignable, allocated, net remaining, positive availability and overallocation separately. Utilization = allocated/assignable; define zero-denominator as unavailable, flag overload separately. Project progress = Done count / noncancelled count; effort-weighted = Done estimates / noncancelled estimates; empty denominator unavailable. Neither predicts delivery date. Time variance = actual minus estimated; no automatic employee performance scoring. Distinguish task due-week allocations from time-log work-date periods. Report timestamps and periods explicitly. Batch queries, paginate details, short coherent snapshot where needed.

Admin sees all; lead sees led projects and authorized members' aggregate cross-project workload without unrelated project details; employee sees own tasks/workload/leave/time and limited member project view. Leave reports admin/own only. Audit admin and scoped lead, not employee. Filter before returning data. AXI admin only. Send compact typed summary to LLM and authorized structured detail directly to frontend charts/tables. Critical numeric summaries can be deterministic; no LLM-generated chart code. Historical capacity reporting limited by absence of snapshots.

## 9. Error handling and failure recovery

Central AppError and FastAPI exception handlers. Standard response: error.code, message, authorized details, retryable, request_id. Never expose stack traces, raw SQL or secrets. HTTP mapping: 400 invalid operation, 401 unauthenticated, 403 forbidden, 404 not found, 409 conflict, 410 expired proposal, 413 oversized request, 422 validation, 429 rate limit, 500 internal, 502 invalid provider response, 503 unavailable, 504 timeout.

| Failure | Recovery |
|---|---|
| Groq unavailable | Manual ERP and existing proposal confirmation remain usable |
| Sarvam STT unavailable | Text and button fallback |
| Sarvam TTS unavailable | Display text |
| PostgreSQL unavailable | Fail closed; never authorize from stale context |
| Invalid tool arguments | Validate registry/schema/policy/authority; compact error, bounded correction |
| Agent deadline | Return safe partial outcome and any persisted proposal |
| Unknown confirmation commit | Retrieve action ID and original result; do not report failure prematurely |
| Interrupted session | Restore persisted messages/context/proposals, no automatic reasoning replay |

For manual mutations with uncertain outcomes, refresh authoritative state; stronger idempotency for create operations to be defined in API contracts. A PENDING read alone may not prove a competing transaction has finished; safe retry must use locking/idempotency. Record interrupted status in message metadata and correlate originating request with proposal. Clear old microphone/challenge state on restart.

### Provider resilience and limits

Observed PoC quota 8,000 TPM and complex turns ~3,300 tokens, not current verified quota. Target ~1,800 tokens through compact tools, recent 4–6 turns and structured context. Per-user/IP and global budget protection, no paid fallback. Initial limits: 8 agent iterations, 12 tool calls, 20s per LLM call, 45s total reasoning, one concurrent turn per session and one global reasoning turn. Cache identical reads per turn, block repeated failures. Respect 429 retry guidance; no immediate retry. At most one safe Groq transient retry within budget; no blind STT/TTS retries. Disable SDK automatic retries where they conflict with budget policy.

Independent in-memory circuit breakers for Groq/STT/TTS: three consecutive transient failures, 30s cooldown, one half-open probe. Quota cooldown separate; invalid credentials or exhausted credits disable affected integration until recovery. Single backend worker initially; process-local protection does not coordinate across workers or restarts. Global durable budget accounting and exact rate limits need implementation decisions. Bound audio duration/size/format, release microphone on all exits.

Runtime switches AXI_ENABLED, AXI_VOICE_ENABLED, AXI_VOICE_CONFIRMATION_ENABLED, AXI_AUTO_LISTEN_ENABLED; environment restrictions override DB settings. Check before external calls and before voice execution; ordinary AI reasoning disable does not cancel existing button proposals. Public demo voice and auto-listening off by default. Distinguish emergency execution disable from reasoning disable if needed. Settings admin-only, typed allowlist and audit.

Structured operational logs: request ID, error code, latency, provider status, tokens, iterations, transaction retries. No raw audio, prompts or credentials in ordinary logs. Target retention 30 days; AXI messages 90 days, auth sessions 30 days after expiry, preserve pending/audit records V1. Maintenance command handles cleanup, no Celery. Health endpoints /health/live, /health/ready, /api/admin/system/status (admin only). Infer provider health from recent calls; unknown when no evidence; no billable probes.

Backup: GitHub source, Alembic schema, reproducible fictional seeds, secure environment configuration, daily logical PostgreSQL backup during active demo and mandatory pre-demo backup. Proposed RPO 24h, RTO 2h; verify host support and perform restore drill. No guaranteed recovery until tested.

## 10. Testing architecture

Pytest, pytest-asyncio, HTTPX, unittest.mock, respx, pytest-cov; real PostgreSQL via Docker, not SQLite for integration. Frontend Vitest, React Testing Library, Playwright. GitHub Actions runs lint, pinned dependency install, unit tests, PostgreSQL migrations, integration/concurrency/security, frontend build/tests and mocked E2E. No live provider credentials in routine CI. Controlled manual live evaluations only. Use fake provider adapters to simulate malformed calls, rate limits, timeouts and tool sequences.

```text
tests/
  conftest.py factories/ fixtures/
  unit/ integration/ concurrency/ security/ resilience/
  axi/ evaluations/
```

Separate dev/test/demo databases; destructive test setup refuses unapproved targets. Use rollback isolation where compatible; independent committed connections and explicit cleanup for concurrency tests. Fixed test clock, fictional fixtures, stable Apollo/Orion/Nexus regression dataset, 30–100 employee demo seeds. Native unit tests, one PostgreSQL container and one browser worker locally; full CI remotely to limit 8GB laptop memory pressure.

### Acceptance matrix

| Area | Required tests |
|---|---|
| Capacity/calendar | Decimal arithmetic, zero clamp, overload, exact capacity, ISO boundaries, cross-week leave, half-day/weekend, Done counted, Cancelled excluded |
| Eligibility | Skills, inactive employee, membership, deterministic ranking, no candidates, stale proposal |
| Database | Clean migrations, FK/unique/check/exclusion constraints, audit grants, history consistency |
| Domain | Lifecycle, scoped membership, project cancellation, deactivation, manual override reason, time-log daily cap |
| Concurrency | Competing assignments, leave vs assignment, reassignment, skill change, deactivation, cancellation, duplicate voice/button, last admin, daily logs, deadlock retry |
| Atomicity | Audit failure rollback, compound membership rollback, unknown commit recovery |
| Auth/security | Role and object scopes, forged/expired JWT, revoked session, refresh rotation, CSRF, SQL injection/XSS, direct API bypass, cross-admin proposal denial |
| AXI | Read-only gate, invalid tool/schema, repetition guard, ambiguity, missing entity, context revalidation, no confirmation tool, no override, prompt injection |
| Voice | English/Malayalam/mixed, explicit confirm/reject, negation, casual speech, silence, playback, expired/replayed challenge, replaced challenge, permission denial, network loss |
| Reports | Correct totals, zero denominator, aggregate overload, authorization, coherent snapshot, deterministic rendering without LLM |
| Resilience | 429, timeout, circuit recovery, STT/TTS fallback, DB outage, interrupted session, kill switches, safe errors, backup restore |
| E2E | Login → recommendation → explicit proposal → confirmation → task board → workload → audit; manual ERP with providers offline |

Start with 40–50 curated AXI evaluation prompts including paraphrases and Malayalam/mixed language. Measure observable outcomes, not exact wording. Proposed ≥90% task success and zero unauthorized mutations in test suite; this does not prove absence of vulnerabilities. Real voice tests on intended hardware/browser with consented speakers and varied noise. Voice replay/ambient risk cannot be eliminated by phrase testing.

| Metric | Initial target (unverified) |
|---|---|
| Basic ERP API | <300ms |
| Assignment | <500ms |
| Organization report / button confirmation | <1s |
| Simple AXI text | <5s |
| Complex AXI | <10s |
| Voice interaction | <15s excluding human review; define measurement boundary |
| Complex workflow tokens | ~1,800 |
| Overall backend line coverage | 80% |
| Capacity and pending actions | 95% each |
| Auth | 90% |
| Domain and orchestration | 85% each |

Earlier PoC median 3.31s across eight recorded turns, outlier 31.47s, ~3,300 tokens complex turns; excludes full voice integration. Measure distributions under defined workloads. Coverage is not a substitute for invariant tests. Release requires core workflows, integrity, security, AXI/voice, failure recovery, restore drill, CI and supervised demo rehearsal to pass. None of the V1 acceptance tests have yet been verified.

## 11. Schema reconciliation and review register

The existing 18-table design remains the baseline; no new tables were approved during these LLD sections. Proposed changes below must be reflected in the database specification and migrations before implementation.

| Item | Required reconciliation |
|---|---|
| users | must_change_password boolean default false |
| pending_actions | confirmation_method UI/VOICE, immutable execution_result JSONB, voice_challenge_hash, voice_challenge_expires_at, voice_challenge_used_at, voice_challenge_auth_session_id; correlate originating request for deduplication |
| Pending action uniqueness | One active pending action per AXI session; expiry under lock before replacement; enforce partial uniqueness if adopted |
| axi_messages | Processing status/error/request metadata in JSONB |
| audit_logs | Entity identifier must support settings string keys as well as UUIDs; decide representation |
| Human-readable codes | PostgreSQL sequences and uniqueness |
| system_settings | Typed feature switches, TTL and window configuration; runtime/environment precedence |
| Master/HLD/ADR | Mandatory V1 voice + button, server-side STT, deterministic confirmation, no extra LLM call |

### External review priorities

- Verify lock ordering against all mutation paths, implicit FK locks, session and settings locks; ensure capacity-changing operations serialize correctly.
- Resolve voice challenge receipt/processing semantics, replay and concurrent consumption, trusted server proof, audio limits and public-demo risk.
- Specify proposal request deduplication, manual mutation idempotency and recovery after unknown commits; define terminal failure persistence.
- Finalize cookie/CSRF/origin settings, refresh reuse policy, last-admin protection and account bootstrap.
- Resolve task progression authority, historical time corrections, deactivation rules and project transition edge cases.
- Define Decimal rounding, zero-capacity utilization, report periods and scope; verify query plans.
- Confirm provider quotas, hosting limits, process-local limiter assumptions, backup/restore capability and actual browser support.
- Reconcile all earlier documents before implementation; numerical targets, library versions and provider behavior remain untested.

## 12. Next phase

External review of this consolidated LLD, resolve critical findings, reconcile schema/master/HLD/ADRs, then REST API contracts, detailed AXI agent architecture, security and reliability specification, infrastructure/development plan and implementation. Build core ERP first, then agent, then voice and final demo validation. Keep the original PoC separate from production code. Do not expand V1 scope without an explicit decision.
