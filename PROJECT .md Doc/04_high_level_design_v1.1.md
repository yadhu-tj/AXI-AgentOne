# Workforce & Agentic ERP System — High-Level Design

**Document:** 04 | **Version:** 1.1 | **Date:** 30 November 2026  
**Assistant:** AXI | **Scope:** Portfolio MVP / V1

## 1. Purpose and scope

Design a workforce and project management ERP for a fictional digital agency of 30–100 employees, developed by a solo developer with no out-of-pocket API or hosting expenditure. AXI is an admin-only text and voice assistant supporting English, Malayalam and mixed-language commands. The ERP must remain usable independently of AI providers.

V1 includes employee profiles, departments, skills, projects, tasks, leave approval, weekly capacity, basic time tracking, audit records, reporting and AI-assisted assignment. Live attendance, advanced analytics, multi-tenancy, distributed workers and automatic AI-provider failover are outside V1.

## 2. Approved architectural decisions

| Decision | Selected approach |
|---|---|
| Backend architecture | Modular monolith, Python and FastAPI |
| Code organization | Feature-based layered architecture |
| Execution | Async I/O with synchronous lightweight business calculations |
| Database | PostgreSQL |
| AI architecture | Single agent with deterministic tools |
| Provider integration | Lightweight adapters for Groq and Sarvam |
| Deployment | Docker-supported development; separate frontend, backend and managed database hosting |
| Infrastructure | No Redis, Celery or Kubernetes for V1 |

## 3. System context and containers

```mermaid
flowchart TD
    U[Admin / Lead / Employee] --> F[React web application]
    F -->|HTTPS REST| B[FastAPI modular monolith]
    B --> D[(PostgreSQL)]
    B -->|LLM adapter| G[Groq]
    B -->|Speech adapters| S[Sarvam AI]
```

The browser downloads the frontend from static hosting and calls the backend directly over HTTPS. Provider credentials remain server-side. React and TypeScript are the proposed frontend choices; exact hosting vendors remain open.

## 4. Module boundaries

| Module | Responsibility |
|---|---|
| Identity | Authentication, user accounts, RBAC and scoped authorization |
| Workforce | Employee profiles, departments, skills and contractual capacity |
| Projects | Project records and membership |
| Tasks | Assignment, deadlines, priorities and lifecycle transitions |
| Leave | Requests, approval and rejection |
| Capacity | Weekly workload, leave deductions, skill eligibility and recommendations |
| Time tracking | Actual hours logged against tasks |
| Audit | Activity history and override reasons |
| Reporting | Read-only operational summaries and analytics |
| AXI | Agent orchestration, session context, policy gate and tool execution |
| Pending actions | Proposal persistence, confirmation, rejection and execution coordination |

These are logical modules in one deployable backend, not separate services. Capacity need not own database tables. Module boundaries can be refined during LLD.

## 5. Internal structure and dependency rules

```text
backend/
  app/
    core/                  # Configuration, database, shared infrastructure
    modules/
      identity/
      workforce/
      projects/
      tasks/
      leave/
      capacity/
      time_tracking/
      audit/
      reporting/
      axi/
      pending_actions/
    integrations/
      llm/
        base.py
        groq.py
      speech/
        base.py
        sarvam.py
  tests/
  migrations/
```

Each feature contains router, schemas, service, repository and models where needed. Routers handle HTTP; schemas validate boundaries; services own authorization and business rules; repositories handle persistence. Modules communicate through defined service interfaces. Avoid circular imports and cross-module repository access by AXI. Shared transaction management coordinates related writes; repositories must not independently commit a multi-module operation.

```mermaid
flowchart TD
    R[API router] --> S[Business service]
    S --> P[Repository]
    P --> D[(PostgreSQL)]
    A[AXI tool executor] --> S
    S --> V[Domain validation]
```

## 6. Core domain invariants

- Roles: admin, team lead and employee. Leads operate within their authorized scope; AXI is admin-only.
- Task lifecycle: To-Do → In Progress → In Review → Done. Only authorized leads/admins approve completion or return work for revision.
- Weekly allocation uses the ISO week of the task due date; estimated hours are counted in that week, including Done tasks. Overdue tasks remain visible; rescheduling is explicit. Actual logged hours are separate.
- Available capacity = contractual weekly capacity minus approved leave, any configured operational buffer, and allocated estimated hours. Negative remaining capacity indicates overload.
- AXI cannot propose assignments violating skill or capacity requirements. Authorized manual UI assignments may override warnings only with an explicit reason recorded in the audit trail.
- Manual and AI-assisted assignments share the authoritative assignment service; source and override permissions are determined server-side.
- Confirmation revalidates current authorization, task state, skills and capacity. Related writes, proposal state and audit entries commit atomically. Concurrency controls must prevent double confirmation and competing assignments from exceeding capacity.

## 7. Execution and concurrency

Use asynchronous database and provider I/O. Keep lightweight capacity calculations, skill matching and validation synchronous. Do not call blocking SDKs directly on the event loop. Use bounded provider concurrency, request deadlines and controlled retries; no persistent job broker in V1. Do not hold a database transaction open while waiting for an external AI call. Acquire a fresh transaction for confirmation and revalidation. ### Employee-level concurrency protocol

Use PostgreSQL `SELECT ... FOR UPDATE` on the target employee row before calculating capacity during confirmation. Locking only the task row is insufficient: two different tasks can compete for the same employee's remaining hours. Acquire the employee lock and then re-read current allocation, leave, skills and task state in the same transaction; lock and validate the task and pending action as well. Use a consistent global lock order across all write paths, including reassignment (lock both employees in sorted ID order), manual assignment, changes to estimated hours or due dates, leave approval and changes to capacity or eligibility. Re-read affected records after locks are acquired; retry or reject if the affected employee set changed. Commit assignment, proposal state and audit together. Manual overrides remain explicitly authorized and audited; AXI never overrides. PostgreSQL READ COMMITTED with fresh reads after lock acquisition is the proposed baseline; exact lock ordering, isolation and retry contracts will be finalized and tested in database design and LLD. No external API call may occur while locks are held.

Proposed implementation libraries: SQLAlchemy 2.x Async, asyncpg, Alembic, HTTPX, Pydantic v2 and Groq Async SDK. These are not independently integration-tested or separately finalized.

## 8. AXI architecture

```mermaid
flowchart TD
    I[Authenticated admin input] --> N[Input / language processing]
    N --> C[Session manager]
    C --> P[Intent and policy gate]
    P --> O[Single agent orchestrator]
    O <-->|Bounded reasoning loop| L[LLM adapter]
    O --> T[Tool registry and executor]
    T --> E[ERP services]
    T --> Q[Pending action service]
    T --> O
    O --> R[Structured response builder]
    R --> U[Admin UI]
    U -->|Independent confirmation REST endpoint| Q
    Q -->|Revalidate and execute| E
```

Authentication precedes privileged processing, including provider-backed voice requests. Input processing handles text or transcribed speech. Session context retains resolved employee/task IDs and pending action IDs independently of a bounded recent conversation history. Requery live data before consequential operations.

The policy gate defaults to read-only for exploratory, recommendation, comparison or ambiguous requests. Explicit modification commands may enable proposal tools. The executor independently enforces allowed operations; prompt instructions alone are insufficient. Do not introduce a second LLM call for intent classification. Use deterministic, conservative rules/patterns or an explicit UI mode selection to authorize proposal capability, with read-only as the default. Ambiguous or unsupported multilingual commands require clarification or explicit mode selection. Expose only read tools in read-only mode and reject mutation/proposal tools independently in the executor. A proposal-enabled request still requires an explicit modification command and independent human confirmation before any domain mutation. Exact patterns and UI interaction remain LLD decisions; test negation, hypothetical requests, mixed-language commands and prompt injection.

The orchestrator uses a bounded tool loop, allowlisted tools, validated arguments, duplicate-call prevention and compact results. The PoC used an eight-iteration limit; production tuning remains open. Deterministic services calculate workload and eligibility; the LLM interprets and orchestrates, not authorizes or calculates authoritative values.

### Assignment sequence

```mermaid
sequenceDiagram
    actor Admin
    participant AXI
    participant LLM
    participant ERP
    participant Pending
    Admin->>AXI: Find best developer and assign task
    AXI->>AXI: Authenticate and gate intent
    AXI->>LLM: Allowed tools and context
    LLM-->>AXI: Search and recommendation calls
    AXI->>ERP: Resolve task and eligible employees
    ERP-->>AXI: Ranked eligible candidates
    AXI->>Pending: Prepare validated proposal
    AXI-->>Admin: Proposal and projected workload
    Admin->>Pending: Confirm via authenticated REST API
    Pending->>ERP: Revalidate and execute atomically
    Pending-->>Admin: Confirmed or rejected result
```

Confirmation endpoint: `POST /api/pending-actions/{id}/confirm`. Confirmation is never exposed as an LLM tool. Rejection does not change task allocation. Pending action ownership, expiry, idempotency and exact endpoint contracts require LLD. A recommendation-only request must not create a proposal.

## 9. Provider abstraction and failure handling

Separate interfaces for LLM completion/tool calling, speech recognition and speech synthesis. Groq (GPT-OSS 120B tested in PoC) and Sarvam are initial adapters. Normalize provider responses and errors. No automatic switching or paid fallback in V1.

| Failure | Behavior |
|---|---|
| Groq rate limit / timeout | Bounded retry where safe, otherwise busy/error response |
| Groq outage | AXI unavailable; normal ERP remains usable |
| Speech credits exhausted or STT fails | Text input fallback |
| TTS failure | Display text response |
| Invalid tool call | Reject without unauthorized mutation |
| Stale proposal | Reject or require fresh proposal after revalidation |

Observed PoC limit: 8,000 TPM; typical complex workflow ~3,300 tokens. Target ~1,800 tokens is unvalidated. Use compact tool schemas/results, last 4–6 turns as an initial history budget, structured context and rate-limit-aware concurrency. Wake word AXI is desired but unvalidated; push-to-talk is the fallback. Voice confirmation is not required for V1; independent UI confirmation is the safe baseline.

## 10. Deployment and development

Docker Compose supports local frontend, backend and PostgreSQL containers on a local network. Native frontend/backend development with only PostgreSQL containerized is also supported for memory-constrained hardware. Development, isolated testing and public demo environments are planned; no separately hosted staging environment is required.

Public deployment: static frontend, one FastAPI backend deployment (Uvicorn), managed PostgreSQL and external AI APIs. Candidate hosts: Vercel or Cloudflare Pages; Render or equivalent; Neon or Supabase. Free-tier eligibility, cold starts, timeouts and database limits must be verified before selection. GitHub and GitHub Actions are proposed for source control and CI/CD.

## 11. Security, observability and testing

Server-side RBAC on all privileged operations; scoped access for leads; HTTPS; secrets in environment configuration; explicit CORS policy; input validation; safe logs without credentials or unnecessary voice content; database migrations; health checks; structured error logs and provider latency/token metrics. Public demo uses fictional data and must protect limited AI credits from abuse. Authentication mechanism, demo access controls and retention policies remain open.

### Public demo quota protection

Apply authenticated per-user and supplementary IP rate limits to `/api/axi/*` before provider calls, plus global provider-specific token/request and speech-credit budgets. Limit concurrent requests and audio duration; reject excess traffic with a clear busy or quota response. IP limits must use trusted proxy configuration. Enforce budgets server-side, including retries and voice endpoints, and fail closed for AI calls when budget enforcement is unavailable. Keep normal ERP functionality independent.

Provide independent server-side switches `AXI_ENABLED` and `AXI_VOICE_ENABLED`. Environment variables establish startup defaults (changing them normally requires a restart). For immediate disabling without redeployment or restart, use an authenticated, audited runtime setting, proposed to be stored in PostgreSQL and checked before each provider call. Disabling voice leaves text available if AXI is enabled; disabling AXI blocks new AI calls. In-flight calls may already have consumed quota. Exact rate thresholds, accounting, runtime configuration interface and multi-worker coordination are deferred to LLD; no Redis is required for V1.

Test domain invariants, role boundaries, concurrent assignment and confirmation, rollback/audit atomicity, ambiguous intent, read-only enforcement, provider failures, Malayalam commands and text fallback. Add concurrent confirmations for different tasks targeting the same employee, concurrent leave approval and assignment, reassignment lock ordering, deterministic gate false positives, quota exhaustion and runtime kill-switch tests. PoC results establish feasibility only, not production readiness.

## 12. Open decisions and next phase

- Database schema, constraints, indexes, exact lock ordering, isolation validation and migration strategy; employee-level serialization is approved.
- Authentication/session mechanism and exact authorization scopes.
- Pending action lifecycle, expiry and idempotency contracts.
- Deterministic intent gate rules and UI mode, token budgeting, session retention and voice activation; no separate LLM classification call.
- Exact frontend libraries, hosting providers, demo rate thresholds, global quota accounting and runtime kill-switch implementation.
- Docker/WSL compatibility and memory usage on the development laptop (8 GB RAM); not yet measured.

Next: database design (ER model, tables, relationships and invariants), then LLD, API contracts, agent implementation contracts, development, testing and deployment.

**Status:** Major HLD choices approved in discussion. Detailed implementation choices and operational feasibility remain subject to validation. This document consolidates the discussion; it does not claim that implementation or deployment has occurred.

## Revision history

- **1.0:** Initial approved high-level architecture.
- **1.1:** External review incorporated: deterministic intent gating without an extra LLM call; employee-level locking across capacity-affecting writes; public demo rate limits, global budgets and independent runtime kill switches. Implementation and performance remain unvalidated.
