# Workforce & Agentic ERP — AXI
## Database design specification | V1 | 30 November 2026

Status: consolidated discussion baseline for external review, not implemented or tested DDL. Scope: single Indian organization, 30–100 employees, PostgreSQL, FastAPI modular monolith. Core ERP works independently of AXI. No Redis, attendance surveillance, payroll, multi-tenancy or automatic task redistribution.

## 1. Schema conventions
UUID primary keys for entities; composite keys for association tables; meaningful key for settings. Human-readable employee/project/task codes are unique and immutable. All timestamps use TIMESTAMPTZ (UTC instants); business dates use DATE and Asia/Kolkata. ISO weeks Monday–Sunday; working days Monday–Friday. Required fields NOT NULL unless marked nullable (?). Decimal hours, not floating point. Application generates UUIDs and maintains updated_at. PK and FK mean primary and foreign key. All FK deletion policies default RESTRICT; only pure skill association rows may cascade from employee/task deletion. Business records are deactivated or cancelled, not physically deleted. Case-insensitive trimmed uniqueness for email, department and skill names. Codes normalized before insertion. All enum-like fields use CHECK constraints.

## 2. Identity and workforce (6 tables)
| Table | Columns and constraints |
|---|---|
| users | id UUID PK; email VARCHAR(255) unique normalized; password_hash TEXT; role VARCHAR(20) ADMIN/TEAM_LEAD/EMPLOYEE; is_active BOOLEAN default true; created_at, updated_at TIMESTAMPTZ |
| auth_sessions | id UUID PK; user_id UUID FK users; refresh_token_hash TEXT; created_at, expires_at, last_used_at TIMESTAMPTZ; revoked_at TIMESTAMPTZ?; expiry after creation |
| departments | id UUID PK; name VARCHAR(100) unique normalized; description TEXT?; is_active BOOLEAN default true; created_at, updated_at TIMESTAMPTZ |
| employees | id UUID PK; user_id UUID? FK users unique; employee_code VARCHAR(20) unique; full_name VARCHAR(150); department_id UUID FK departments; designation VARCHAR(100); weekly_capacity_hours NUMERIC(5,2) >0 and <=168; weekly_buffer_hours NUMERIC(5,2) default 0, between 0 and capacity; joining_date DATE; is_active BOOLEAN default true; created_at, updated_at TIMESTAMPTZ |
| skills | id UUID PK; name VARCHAR(100) unique normalized; created_at TIMESTAMPTZ |
| employee_skills | employee_id UUID FK employees; skill_id UUID FK skills; created_at TIMESTAMPTZ; composite PK(employee_id, skill_id) |

Account and employee profile are separate, optional one-to-one. Admin may have no employee profile. Employee names are not unique; AXI clarifies ambiguous matches using code, department and designation. One department per employee. No proficiency scores. Block employee deactivation until active assignments and leadership responsibilities are resolved; revoke linked account access atomically. Admin-only AXI; leads operate within authorized project scope; employees access their own permitted work.

Authentication baseline: JWT access token 15 minutes; rotating hashed refresh token, seven-day session lifetime; token includes session ID. Validate current user role, active account and unrevoked, unexpired session on every authenticated request. Revalidate within privileged mutation transaction. Logout revokes session. Refresh rotation atomic; replay handling and cookie/CSRF strategy to be specified in LLD. No secrets in logs.

## 3. Projects and tasks (5 tables)
| Table | Columns and constraints |
|---|---|
| projects | id UUID PK; project_code VARCHAR(20) unique; name VARCHAR(150); description TEXT?; lead_employee_id UUID FK employees; status VARCHAR(20) PLANNED/ACTIVE/ON_HOLD/COMPLETED/CANCELLED; start_date, due_date DATE (due >= start); created_by UUID FK users; created_at, updated_at TIMESTAMPTZ |
| project_members | project_id UUID FK projects; employee_id UUID FK employees; added_by UUID FK users; joined_at TIMESTAMPTZ; is_active BOOLEAN default true; composite PK(project_id, employee_id) |
| tasks | id UUID PK; task_code VARCHAR(20) unique; project_id UUID FK projects; title VARCHAR(200); description TEXT?; assigned_employee_id UUID? FK employees; status VARCHAR(20) TODO/IN_PROGRESS/IN_REVIEW/DONE/CANCELLED; priority VARCHAR(10) CHECK (proposed LOW/MEDIUM/HIGH); estimated_hours NUMERIC(6,2) >0; due_date DATE; created_by UUID FK users; completed_at TIMESTAMPTZ?; created_at, updated_at TIMESTAMPTZ |
| task_required_skills | task_id UUID FK tasks; skill_id UUID FK skills; created_at TIMESTAMPTZ; composite PK(task_id, skill_id) |
| task_assignment_history | id UUID PK; task_id UUID FK tasks; employee_id UUID FK employees; assigned_by UUID FK users; assigned_at TIMESTAMPTZ; unassigned_at TIMESTAMPTZ? (>= assigned_at); partial unique index on task_id WHERE unassigned_at IS NULL |

Task lifecycle: TODO → IN_PROGRESS → IN_REVIEW → DONE; authorized lead/admin may return review to IN_PROGRESS. Cancellation is terminal in V1; completed tasks stay DONE. Only one current assignee; preserve prior contributions. Update current assignee and history atomically; open history must match current assignee. Require active membership for new assignments. Organization-wide AXI recommendation may include nonmembers, but membership addition and assignment require explicit compound approval and one transaction. Manual admin/scoped lead overrides of skill or capacity require reason and audit; AXI cannot override either. All required skills must match for AXI. Project cancellation cancels unfinished tasks atomically; completed tasks and logs retained. On-hold projects retain allocations; no new assignments to completed/cancelled projects. Proposed conservative rule: no new assignment on hold until resumed. Exact project transitions and membership removal rules require LLD review.

## 4. Leave and capacity (1 table)
| Table | Columns and constraints |
|---|---|
| leave_requests | id UUID PK; employee_id UUID FK employees; leave_type VARCHAR(20) CASUAL/SICK/OTHER; start_date, end_date DATE (end >= start); day_fraction NUMERIC(2,1) in (0.5,1.0), half-day single date only; reason TEXT?; status VARCHAR(20) PENDING/APPROVED/REJECTED/CANCELLED; reviewed_by UUID? FK users; reviewed_at TIMESTAMPTZ?; review_note TEXT?; created_at, updated_at TIMESTAMPTZ |

Only approved leave deducts capacity. Prevent overlapping pending/approved requests using employee lock and PostgreSQL exclusion constraint (btree_gist extension; inclusive daterange). Simplified model disallows two half-day requests on same date. Approved cancellation authorized and audited. Warn but allow authorized approval that causes overload; no automatic reassignment. Working schedule centralized; no holidays or entitlement balances. Daily capacity = weekly contractual capacity / 5. Cross-week leave deducts only working days intersecting target week, multiplied by day fraction.

Available = contractual weekly hours − approved leave hours − configured buffer − sum of assigned estimated hours due in target ISO week, excluding CANCELLED. DONE counts; overdue tasks shown separately, not silently rolled forward. Negative availability retained. Actual hours separate. No weekly aggregate table. Historical capacity is not immutable: current capacity/buffer and current task estimates can change retrospective results. Cancellation releases estimates even if actual work occurred. These are deliberate V1 limitations.

## 5. Time tracking (1 table)
| Table | Columns and constraints |
|---|---|
| time_logs | id UUID PK; task_id UUID FK tasks; employee_id UUID FK employees; work_date DATE; hours NUMERIC(5,2) >0 and <=24; description TEXT?; created_at, updated_at TIMESTAMPTZ |

Manual entries only; no future dates (IST); sum across employee/day <=24 under employee lock. Validate assignment history against work date; previous assignee contributions preserved. Own edits before completion, authorized audited corrections afterward. No logging against unassigned tasks except explicitly authorized historical corrections for verified prior assignment (proposed clarification). Actual hours derived by SUM, never duplicated in tasks. Date-only logs cannot establish exact intraday work intervals; validate overlap with assignment period, not precise time of work. Define correction and cancellation rules in LLD.

## 6. AXI and pending actions (3 tables)
| Table | Columns and constraints |
|---|---|
| axi_sessions | id UUID PK; user_id UUID FK users; title VARCHAR(150)?; context JSONB default {}; preferred_language VARCHAR(10)?; created_at, last_activity_at TIMESTAMPTZ; closed_at TIMESTAMPTZ? |
| axi_messages | id UUID PK; session_id UUID FK axi_sessions; sequence_number INTEGER >0; role VARCHAR(20) USER/ASSISTANT; content TEXT; input_mode VARCHAR(10)? (TEXT/VOICE); metadata JSONB?; created_at TIMESTAMPTZ; unique(session_id, sequence_number) |
| pending_actions | id UUID PK; session_id UUID FK axi_sessions; requested_by UUID FK users; action_type VARCHAR(50) ASSIGN_TASK/ADD_MEMBER_AND_ASSIGN_TASK; payload JSONB; status VARCHAR(20) PENDING/EXECUTED/REJECTED/FAILED/EXPIRED; confirmed_by UUID? FK users; confirmation_method VARCHAR(10)? UI/VOICE; created_at, expires_at TIMESTAMPTZ (expiry > creation); resolved_at TIMESTAMPTZ?; failure_reason TEXT? |

Context stores IDs, target week and language, not authoritative availability. Recent 4–6 turns subject to token budget; no raw audio or hidden reasoning stored. Serialize message sequencing and context updates per session without holding DB locks during provider calls; exact mechanism open. Deterministic read-only default gate, explicit assignment intent required for proposals, ambiguity clarified. Groq cannot call confirmation endpoint. Strict action-specific payload schema; validate referenced task, employee and project on proposal and execution. JSONB references are not FK-enforced; reject invalid/stale IDs in service. Proposal immutable after presentation. Ownership must match session owner and authenticated admin. Default TTL 15 minutes. Terminal states cannot execute again; transient errors may allow retry. EXECUTED requires confirmed_by, method and resolved_at; terminal states require resolved_at; PENDING has no resolution. Duplicate confirmation returns existing authorized outcome.

Both UI and voice confirmation mandatory V1. Push-to-talk and automatic follow-up listening; explicit English/Malayalam phrases, no casual yes; bind to presented action, proposed 15-second listening window after playback; microphone off during TTS; unclear speech fails closed. Authenticated session required; voice is not biometric authentication. Same POST /api/pending-actions/{id}/confirm service; no additional LLM call. Server must validate action-specific voice window and source rather than trusting client-supplied method alone; exact challenge mechanism open. Public demo voice disabled by default. No always-listening wake word. Browser and Sarvam reliability/credits remain untested.

## 7. Audit and settings (2 tables)
| Table | Columns and constraints |
|---|---|
| audit_logs | id UUID PK; actor_user_id UUID? FK users; action VARCHAR(50); entity_type VARCHAR(50); entity_id UUID; source VARCHAR(20) MANUAL/AXI/SYSTEM; old_values, new_values JSONB?; reason TEXT?; pending_action_id UUID? FK pending_actions; request_id UUID; created_at TIMESTAMPTZ |
| system_settings | key VARCHAR(100) PK; value JSONB; description TEXT?; updated_by UUID? FK users; updated_at TIMESTAMPTZ |

Append-only audit via separate migration owner and restricted application role (no UPDATE/DELETE/TRUNCATE). Not tamper-proof against DB owner. Required audit and business mutation commit together. Compound action generates linked audit rows; record confirmation method in sanitized audit metadata. Audit role/account, workforce, project/membership, task, leave, override, time corrections, AXI resolution and settings changes. Generic entity references have no FK; settings keys are strings, so proposed correction: entity_id nullable for settings events and add entity_key VARCHAR(100)? with check requiring exactly one locator. Never store secrets, tokens or unnecessary sensitive leave details. Operational errors/security events separate.

Allowlisted typed settings: AXI_ENABLED, AXI_VOICE_ENABLED, AXI_VOICE_CONFIRMATION_ENABLED, AXI_AUTO_LISTEN_ENABLED (true in supervised demo), PENDING_ACTION_TTL_MINUTES=15, VOICE_CONFIRMATION_WINDOW_SECONDS=15. Environment kill switches override DB; public voice off. Check before external operations and voice confirmation. Core ERP independent. Rate limits require actual enforcement, not just settings. Secrets in environment/secret store.

## 8. Integrity and concurrency
Read Committed with explicit row locks; fresh reads after locks. Proposed global order: users → auth_sessions (clarification) → pending_actions → projects → tasks → employees → dependent records. Sort UUIDs within each class. Session/context locking and settings locking must be integrated into LLD lock matrix. Discover affected records, acquire in order, revalidate discovery; restart if set changes. All capacity/eligibility writers follow protocol: assignment, reassignment, estimate/due date, leave approval/cancellation, skills, capacity/buffer, deactivation, task cancellation and project/membership changes. Lock both employees on reassignment. Project cancellation locks affected tasks/employees in order. Daily time totals use employee lock. Authorization revocation coordinates with user/session locks. No external calls under locks. Short transactions, bounded lock timeout and retry whole transaction for deadlock/serialization errors; no blind retry after uncertain commit. Lock pending action, validate ownership/status/expiry and current authorization, lock domain rows, revalidate, apply membership+assignment, history and audit, mark executed, commit. Failed validation must not leave partial writes; persist terminal failure safely after rollback or via savepoint. Expiry checked at execution decision after lock waits. Idempotency by pending action ID; lost response recovered by authorized status lookup. Manual mutation retry policy open.

Structural constraints alone do not enforce all cross-table invariants. Restrict writes to services and test all mutation paths. Proposed additional checks: DONE iff completed_at present; nonblank normalized names/codes; review metadata consistency; assignment history intervals nonoverlapping (service plus optional exclusion constraint). Exact SQL and migration order deferred to implementation.

## 9. Initial index plan
PK/unique indexes implicit. Additional candidates: employees(department_id,is_active); employee_skills(skill_id,employee_id); projects(lead_employee_id,status); project_members(employee_id,project_id); tasks(assigned_employee_id,due_date), tasks(project_id,status); task_required_skills(skill_id,task_id); leave_requests(employee_id,status,start_date); time_logs(employee_id,work_date), time_logs(task_id); task_assignment_history(task_id,assigned_at), (employee_id,task_id); auth_sessions(user_id,expires_at); axi_sessions(user_id,last_activity_at); pending_actions(requested_by,status,expires_at), (session_id); audit_logs(entity_type,entity_id,created_at), (actor_user_id,created_at), (pending_action_id), (request_id). Review FK indexes and query plans using EXPLAIN ANALYZE; avoid redundant indexes. Token search normalized case-insensitive matching; optional trigram only if needed.

## 10. Retention and maintenance
Conversation content 90 days; clear stale context and retain minimal session metadata for pending-action FK. Pending actions and business audit retained for V1; operational logs 30 days; expired auth sessions removed 30 days after expiry. No raw recordings. Periodic maintenance command, scheduling mechanism open. Retention defaults not verified legal/company policy. Backups, restore testing, provider retention and deletion policies need deployment review.

## 11. Acceptance tests (not yet executed)
- Duplicate normalized identifiers, invalid FK, null and invalid domain values rejected.
- Role/scope violations, invalid transitions, inactive employee and stale proposal rejected.
- Two concurrent assignments cannot silently overallocate; concurrent leave/assignment, skill change and project cancellation remain consistent.
- Manual override requires authorized actor and reason; AXI cannot override.
- Concurrent daily logs cannot exceed 24h; overlapping leave rejected; cross-week and IST boundary cases correct.
- Assignment history and current assignee agree; prior logs survive reassignment.
- Voice/button race, retry after lost response, expired proposal, revoked session and ambiguous speech cannot cause duplicate or unauthorized mutation.
- Compound action and audit insertion failure roll back all business changes.
- Read-only AXI cannot prepare assignment; playback cannot self-confirm; kill switches work.
- Concurrent AXI messages preserve sequence/context; cleanup preserves audit references.

Use real PostgreSQL with independent connections for race tests; mocks alone insufficient.

## 12. Review boundaries
18 tables, no new feature scope. This document consolidates approved discussion; priority values, settings audit locator correction, auth-session lock placement, historical correction exception and conservative on-hold rule are proposed refinements for review, not previously approved decisions. Global lock matrix, session concurrency, exact role scopes, project transitions, token replay/CSRF, voice challenge, quota enforcement, retention scheduler, exact DDL and migration tests remain open implementation details. No production or security certification claimed.

## 13. ER diagram
See companion `05_database_erd_v1.mmd` for all 18 entities and declared FK relationships. JSONB and generic audit references are deliberately not represented as enforced foreign keys.

```mermaid
erDiagram
    USERS ||--o{ AUTH_SESSIONS : authenticates
    USERS o|--o| EMPLOYEES : links
    DEPARTMENTS ||--o{ EMPLOYEES : contains
    EMPLOYEES ||--o{ EMPLOYEE_SKILLS : possesses
    SKILLS ||--o{ EMPLOYEE_SKILLS : maps
    EMPLOYEES ||--o{ PROJECTS : leads
    USERS ||--o{ PROJECTS : creates
    PROJECTS ||--o{ PROJECT_MEMBERS : contains
    EMPLOYEES ||--o{ PROJECT_MEMBERS : joins
    USERS ||--o{ PROJECT_MEMBERS : adds
    PROJECTS ||--o{ TASKS : contains
    EMPLOYEES o|--o{ TASKS : assigned
    USERS ||--o{ TASKS : creates
    TASKS ||--o{ TASK_REQUIRED_SKILLS : requires
    SKILLS ||--o{ TASK_REQUIRED_SKILLS : maps
    TASKS ||--o{ TASK_ASSIGNMENT_HISTORY : tracks
    EMPLOYEES ||--o{ TASK_ASSIGNMENT_HISTORY : performs
    USERS ||--o{ TASK_ASSIGNMENT_HISTORY : assigns
    EMPLOYEES ||--o{ LEAVE_REQUESTS : requests
    USERS o|--o{ LEAVE_REQUESTS : reviews
    TASKS ||--o{ TIME_LOGS : records
    EMPLOYEES ||--o{ TIME_LOGS : logs
    USERS ||--o{ AXI_SESSIONS : owns
    AXI_SESSIONS ||--o{ AXI_MESSAGES : contains
    AXI_SESSIONS ||--o{ PENDING_ACTIONS : proposes
    USERS ||--o{ PENDING_ACTIONS : requests
    USERS o|--o{ PENDING_ACTIONS : confirms
    USERS o|--o{ AUDIT_LOGS : acts
    PENDING_ACTIONS o|--o{ AUDIT_LOGS : correlates
    USERS o|--o{ SYSTEM_SETTINGS : updates
```
