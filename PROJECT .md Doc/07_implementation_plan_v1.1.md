# Workforce & Agentic ERP — Implementation Plan V1.1

**Status:** Phase 9 published on `working`. Phase 10 is planned.

**Revision:** 1.1 with the Phase 10 polish update of 8 December 2026

**Assistant:** AXI  
**Date:** 30 November 2026

## 1. Architecture freeze

The master specification, feasibility report, architecture decision records, HLD, database design/ERD and LLD (documents 01–06) remain the baseline. This document records accepted review corrections and supersedes conflicting implementation details. Do not rewrite the entire design for minor changes; record material decisions in ADRs. Preserve the original Jarvis PoC separately. Build the ERP in a fresh repository.

Scope remains a solo-developed portfolio V1 for a fictional 30–100-person agency. FastAPI modular monolith, PostgreSQL, deterministic business services, administrator-only AXI, Groq reasoning and Sarvam speech adapters. No paid fallback, Redis, Celery, microservices or live attendance in V1. Core ERP must work independently of AI providers. Both button and supervised voice confirmation are required; voice is disabled by default for public demos.

## 2. External review disposition

The review supports employee-level locking, short Read Committed transactions, PostgreSQL constraints, immutable server-derived ActorContext, real PostgreSQL testing and fake providers in CI. These are design strengths, not proof of correctness. Accept the schema corrections and tested voice variants. Retain consistent lock ordering rather than relying on deadlock retries. Freeze extensive upfront documentation; define API contracts and security requirements alongside each module before implementing its endpoints.

## 3. Migration 001 reconciliation

- [ ] Enable `btree_gist` before creating the leave exclusion constraint; verify hosted database permissions and extension support.
- [ ] Add `users.must_change_password BOOLEAN NOT NULL DEFAULT FALSE`.
- [ ] Add `pending_actions.execution_result JSONB` for immutable terminal execution outcomes.
- [ ] Add voice challenge hash, expiry, used timestamp and auth-session FK (`voice_challenge_hash`, `voice_challenge_expires_at`, `voice_challenge_used_at`, `voice_challenge_auth_session_id`). Never persist raw nonce or audio.
- [ ] Implement request deduplication for proposal creation. Finalize key scope and uniqueness in the endpoint contract; proposed scope is session plus stable client request identifier.
- [ ] Enforce one PENDING proposal per AXI session with a partial unique index on session_id WHERE status = 'PENDING'. Lock the session and expire stale proposals before creating replacements; do not use a time-dependent index predicate.
- [ ] Make `audit_logs.entity_id` nullable UUID; add nullable `entity_key VARCHAR(100)` and CHECK that exactly one is non-null. Use entity_key for settings.
- [ ] Include LOW, MEDIUM, HIGH and URGENT in the task priority CHECK.
- [ ] Enforce one open assignment-history record per task using a partial unique index WHERE unassigned_at IS NULL.
- [ ] Enforce overlapping active leave exclusion by employee and inclusive date range for PENDING/APPROVED requests; half-day policy remains one request per date.
- [ ] Configure audit table INSERT/SELECT privileges only for non-owner application role; separate migration role. Verify no inherited UPDATE/DELETE/TRUNCATE privilege.
- [ ] Review all existing foreign keys, checks, indexes and deletion rules against documents 05–06 before applying the migration.

## 4. Non-negotiable implementation rules

Use short async SQLAlchemy units of work. No Groq, Sarvam or human waits inside database transactions. Outer service owns commit; repositories do not commit. Lock order: relevant global guards/settings, users, auth sessions, AXI sessions, pending actions, catalogues, projects, tasks, employees, dependent records. Sort same-tier IDs consistently. Acquire only required locks; restart when newly discovered dependencies require earlier locks. Lock employee rows for every capacity-affecting write and revalidate after acquisition. Two bounded retries after initial attempt for safe transient transaction failures; verify unknown commit outcomes before replay.

Capacity = max(0, contractual hours − approved leave − buffer) − allocated estimated hours. Use Decimal; positive availability is clamped separately. ISO due-date week in Asia/Kolkata, Monday–Friday leave calculation, Done included, Cancelled excluded. Actual logged time does not change estimated allocation. Manual scoped override requires audited reason; AXI cannot override. Assignment, history, audit and pending execution result commit atomically.

Server-derived ActorContext and current database role/session govern every protected operation. AXI is not a principal. Read-only intent is default; explicit proposal intent required. LLM cannot confirm or execute mutations directly. Confirmation revalidates ownership, expiry, state, skills, membership, capacity and material task snapshot. Existing proposals can be confirmed by button without Groq. Voice uses authenticated action-bound single-use challenge, server STT and exact normalized allowlisted phrases; preserve negation, no fuzzy or substring matching. Test actual Malayalam and mixed-language variants. Voice is not biometric authentication.

## 5. Development milestones

| Milestone | Scope | Exit criteria |
|---|---|---|
| 01 Backend Foundation | Repository, config, Docker PostgreSQL, async ORM, migrations, health checks, test infrastructure | Clean migration, working health endpoints, initial CI green |
| 02 Identity, Workforce & Audit | Authentication, RBAC, employee/department/skill services, audit infrastructure | Session revocation, scoped access and atomic audit tests pass |
| 03 Projects & Tasks | Project membership, task creation, lifecycle and cancellation | State transitions and project scope verified; assignment deferred until capacity engine |
| 04 Workforce Intelligence | Leave, capacity, eligibility, recommendations, assignments, time logs | Decimal calculations, concurrency, overrides and assignment history verified |
| 05 Reporting | Organization, workload, projects, tasks, leave and time reports | Authoritative totals, scoped access and consistent snapshots verified |
| 06 AXI Text Agent | Groq adapter, read-only tools, sessions, policy gate and bounded orchestration | Fake-provider tests and controlled live read-only evaluations pass |
| 07 Pending Action Engine | Proposals, button confirmation, deduplication, atomic execution and recovery | No unauthorized mutation; concurrent confirmation executes once |
| 08 AXI Voice | Sarvam STT/TTS, Malayalam, challenge and microphone lifecycle | Tested phrases, replay rejection, text fallback and supervised device rehearsal |
| 09 Frontend | ERP dashboard, Kanban, AXI chat/voice and structured report components | Browser workflows and error recovery verified |
| 10 Project Polish | Local demo setup, workflow usability, ERP correctness, AXI answer quality, and regression checks | Core demo workflows pass locally, blocking defects are resolved, and remaining limitations are documented |

Testing, security and API contract design are continuous. Milestone 06 does not expose proposal tools until milestone 07 is ready. Audit infrastructure precedes audited business mutations; capacity precedes assignment. These ordering refinements avoid duplicate implementation.

## 6. Milestone 01 — Backend Foundation

Stack: Python 3.12, FastAPI, SQLAlchemy 2 async, asyncpg, Alembic, Pydantic 2 and Settings, Uvicorn, Pytest/pytest-asyncio, HTTPX, Ruff, Docker, Git/GitHub. Pin compatible versions after local verification.

```text
workforce-erp/
  backend/
    app/
      main.py
      core/
      modules/
      integrations/
    migrations/
    tests/
    scripts/
    pyproject.toml
    alembic.ini
    Dockerfile
    .env.example
  frontend/
  docs/
  .github/workflows/
  docker-compose.yml
  .gitignore
  README.md
```

Create module files as needed, not hundreds of empty placeholders. Run Python natively and PostgreSQL in Docker initially to reduce memory pressure on the 8 GB laptop. Use separate dev, test and demo databases. Never commit secrets or real employee data.

### PostgreSQL role initialization

- Create `backend/scripts/init.sql` to bootstrap separate migration and restricted runtime database roles. Mount it read-only into `/docker-entrypoint-initdb.d/` using Docker Compose.
- Keep credentials outside version control; inject secrets through a secure initialization mechanism rather than hardcoding passwords in SQL. The bootstrap administrator is not the application runtime user.
- The migration role owns application schema objects and applies Alembic migrations. The runtime role must not own those objects, inherit elevated privileges, or have schema-changing permissions.
- Place required table-level GRANT statements at the end of Migration 001. Grant the runtime role only the privileges required for normal operations; for `audit_logs`, allow SELECT and INSERT only. Verify that UPDATE, DELETE and TRUNCATE are denied, including through inherited roles. Grant necessary schema and sequence access separately.
- Docker initialization scripts run only when the PostgreSQL data directory is empty. For existing volumes, apply an explicit role bootstrap procedure; do not delete data merely to rerun initialization.
- Reproduce role initialization in CI and run privilege tests using the actual restricted runtime credentials, not the migration or bootstrap administrator credentials.
- For hosted PostgreSQL, provision equivalent roles separately and verify provider permissions for role creation and `btree_gist` before deployment.

### Foundation checklist

- [ ] Initialize fresh Git repository and preserve PoC.
- [ ] Create virtual environment and pin dependencies.
- [ ] Configure FastAPI app and validated environment settings.
- [ ] Start PostgreSQL in Docker with persistent development volume.
- [ ] Bootstrap migration and runtime roles; verify audit permissions and CI initialization.
- [ ] Configure async engine and session factory (initial pool 5 + overflow 5, timeout 10s, pre-ping, Read Committed).
- [ ] Implement Unit of Work and centralized safe error handling.
- [ ] Create SQLAlchemy models reflecting all 18 baseline tables and reconciliation above.
- [ ] Generate and manually review Migration 001, including extension, constraints and grants.
- [ ] Apply migration to fresh development and test PostgreSQL; verify schema and constraints.
- [ ] Implement `/health/live` and `/health/ready` without paid provider calls.
- [ ] Configure Pytest, Ruff and initial GitHub Actions workflow.
- [ ] Document local startup, migration and test commands; confirm no secrets tracked.

Estimated effort: approximately 7–12 hours with AI assistance; environment and migration issues may extend this. No implementation has yet been verified.

## 7. Verification and release gates

Use real PostgreSQL for integration/concurrency tests and fake Groq/Sarvam adapters in CI. No live provider credentials in ordinary CI. Run deterministic unit tests, independent-connection concurrency tests, RBAC/CSRF/session tests, audit rollback, unknown-commit recovery, and Playwright browser workflows. Use fictional fixtures and fixed clocks. Live AI evaluations are manual and budget-limited.

Proposed targets: 80% overall backend line coverage, 90% curated AXI task success, zero unauthorized executions. Critical invariants need explicit passing tests irrespective of coverage. Verify provider limits, voice transcription variants, latency, runtime switches and actual backup restoration before demo. Daily backups during active demo use, pre-demo backup, provisional RPO 24h/RTO 2h; not guaranteed until tested.

## 8. Remaining decisions and limitations

Finalize endpoint-specific request deduplication, CSRF/cookie deployment configuration, exact dependency versions, historical time-log correction permissions, voice audio formats and tested phrase variants, hosting and extension support during relevant milestones. Keep unresolved decisions visible in ADRs rather than silently inventing policy. Free-tier quotas and hosting limits can change. No architecture review establishes production security or race freedom without tests.

## 9. Phase 10 — Project Polish

Deployment is deferred until explicitly requested. Phase 10 uses the local workspace and fictional data. Keep the current demo voice behavior and free-tier usage. Mid-reply interruption tuning, rate-limit changes, and additional microphone or language testing remain deferred. Use automated voice checks to catch regressions.

| Subphase | Work | Done when |
|---|---|---|
| **10.1 Local demo baseline** | Make the fictional demo data reproducible. Record the expected counts and write a repeatable walkthrough from sign-in through a project, a report, and AXI. Log issues with steps to reproduce and expected behavior. | A fresh local demo database can reproduce the same walkthrough and totals without touching existing data. |
| **10.2 Frontend and workflow usability** | Walk the admin, team lead, and employee views. Polish navigation, project and task forms, Kanban, and reports. Review keyboard use, narrow layouts, loading, empty states, and failed-request feedback. | Each role can finish its main workflows and understand errors and next actions. |
| **10.3 ERP correctness and consistency** | Reconcile dashboard totals, reports, and task boards using the same fixtures. Check project and task transitions, assignment capacity, role scope, and retry behavior. Fix confirmed discrepancies with focused tests. | Totals agree across screens, protected actions respect role scope, and retries preserve a single assignment and audit outcome. |
| **10.4 AXI answer and approval polish** | Check answers against known demo values. Polish wording, clarification for ambiguous requests, proposal summaries, and feedback when a provider is unavailable. Run repeatable checks with fake providers. | AXI returns grounded answers, asks for missing details when needed, and applies assignments only after explicit approval. |
| **10.5 Regression and local rehearsal** | Run the backend suite against PostgreSQL, frontend unit and browser tests, and a production build smoke test. Rehearse the demo locally. Record coverage, failures, and deferred issues. | The main demo walkthrough and regression suite pass, and each remaining issue has a documented disposition. |

**10.1 baseline verified.** The local seed ran twice against a fresh database with the same totals. The production build displayed the expected report, and a guided AXI proposal updated the project board after approval. Use the [local demo walkthrough](../README.md#local-demo-walkthrough) to reproduce the baseline.

For **10.2**, give live voice a dedicated AXI interface with a microphone-responsive signal, clear listening and playback states, and a consistent way to end the session. Keep the transcript and assignment proposals available. Use a restrained visual system across the workspace and preserve familiar controls for everyday ERP work.

**Review follow-up.** Separate destructive actions from status updates, make queue filtering and pagination explicit, and keep member search within the viewer’s role scope. Rehearse the skill-based assignment with the [local demo browser check](../README.md#frontend-checks) against disposable PostgreSQL. This demo path works with button approval and no paid provider calls.
