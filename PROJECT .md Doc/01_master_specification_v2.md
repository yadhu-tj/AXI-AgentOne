# Workforce & Agentic ERP --- Master Specification V2

**Status:** MVP requirements baseline; open decisions explicitly marked. **Purpose:** solo portfolio project, not a commercial deployment.

## 1. Vision

Build a lightweight ERP/PSA for a fictional digital agency of 30--100 employees. Replace fragmented workforce and task tracking with a unified dashboard and an admin-only operational assistant, Jarvis. The assistant answers questions and proposes actions in English, Malayalam or mixed language. The ERP must work independently of AI availability.

## 2. Scope

  --------------------------------------------------------------------------------------------------------------------
  Included                                                    Deferred
  ----------------------------------------------------------- --------------------------------------------------------
  Employees, departments, skill tags, weekly capacity         Live attendance, clock-in/out and presence

  Projects, tasks, basic Kanban and manual hour logging       Advanced time analytics and integrations

  Leave submission and approval                               Custom leave policies and multi-company support

  Capacity calculations, audit history, basic reports         Multi-week task allocation and advanced scheduling

  Admin-only text agent, voice input/output, approval cards   Autonomous execution, streaming voice as a requirement
  --------------------------------------------------------------------------------------------------------------------

Use fictional data for demonstrations. No out-of-pocket API spending; voice may become unavailable when existing credits expire.

## 3. Roles and authorization

-   Admin: company-wide workforce, projects, task management, leave oversight and Jarvis access.
-   Team lead: manage assigned projects and permitted team members, review tasks and approve/reject direct-report leave.
-   Employee: view own assignments, log hours, submit leave, move own tasks through permitted stages.
-   All permissions enforced by backend using authenticated identity, never model-supplied identity. Team leads and employees cannot invoke Jarvis. Exact resource permission matrix to be designed.

## 4. Core domain requirements

Employee profiles include name, role, department, employment type, weekly capacity and technical skills. Projects include client, title, deadline, lead and Active/On Hold/Completed status. Tasks include project, title, description, optional assignee, priority, due date, estimated hours, required skills and actual logged hours. Assignment is distinct from task lifecycle status.

Task lifecycle: To-Do → In Progress → In Review → Done. Employees may advance their own tasks up to review; only authorized lead/admin may approve Done or return review to In Progress. Reject invalid transitions on the server. Log status changes, assignments, time logs and relevant administrative actions with actor and timestamp. Audit records must not be editable through ordinary application operations.

Leave requests include dates and reason, with pending/approved/rejected status. Approved leave reduces capacity for affected weeks; pending/rejected leave does not. Define workdays, partial leave, overlap and timezone rules during design.

## 5. Capacity and assignment

Use ISO week of task due date for allocation; do not split estimates across weeks in V1. Overdue tasks remain visible and require explicit rescheduling rather than silently moving allocation. Calculate effective capacity = configured weekly hours minus approved leave hours (and optional operational buffer if adopted). Available hours = effective capacity minus allocated estimated hours of active tasks due in that week. Utilization = allocated/effective capacity × 100; handle zero capacity explicitly. Actual time logs remain separate from estimates. Exact treatment of completed tasks and historical reporting to be settled in design.

Jarvis recommendations use deterministic Python eligibility and ranking, checking required skills, capacity and task availability. Never invent qualifications. Agent proposals block insufficient capacity or missing required skills. Manual manager override policy remains open: original specification allows overload with warning; proposed V2 permits explicit manual override for overload and skill mismatch, subject to approval of this policy. Do not implement override until settled.

## 6. Jarvis functional requirements

Admin-only assistant supports text first and optional push-to-talk voice. Read-only questions include overdue tasks, workload, project status and basic estimated/actual summaries. Search workspace by token-based, case-insensitive matching across permitted fields, with entity type filtering; clarify multiple matches. Use stable IDs and authoritative tool results. Recommendations are read-only unless user explicitly requests a proposal. Multi-step example: locate Apollo authentication task, retrieve requirements, rank eligible employees, propose assignment. Context supports pronouns and follow-ups but refresh live data before decisions. Respond in user's language; avoid unrelated languages. Visual results and concise spoken summaries complement one another.

## 7. Human approval

Agent tools may read data or prepare proposals; never execute business mutations. Pending action stores unique ID, actor, operation, validated parameters, status and timestamps. Frontend calls authenticated independent confirmation endpoint (proposed POST /api/pending-actions/{id}/confirm); reject/cancel separately. Confirmation must verify ownership/permission, pending status, current task availability, skills and capacity, then atomically update records and audit history. Duplicate confirmation must not execute twice. Stale proposals must fail safely. Expiry policy to be designed. Button-only confirmation is proposed for V1; voice approval deferred unless independently safe. Natural-language messages and model output cannot authorize execution.

## 8. Technology direction

Python/FastAPI, PostgreSQL, custom Python tool orchestration, Groq GPT-OSS 120B and Sarvam STT/TTS (provisionally validated). React/TypeScript, Tailwind and shadcn/ui proposed. Modular monolith proposed for HLD. Provider adapters, bounded tool loop (PoC eight iterations), request-local caching, duplicate proposal prevention, rate-limit handling and text fallback. PostgreSQL text matching initially; optional trigram later. No vector database or agent framework required. Authentication mechanism, ORM, migrations and deployment remain design decisions.

## 9. Acceptance criteria

-   Each role can perform only authorized operations; direct API requests cannot bypass RBAC.
-   Employee, project and task CRUD works with valid relationships; invalid state transitions rejected.
-   Approved leave and due-date changes correctly affect weekly capacity; overdue tasks remain visible.
-   Basic hour logging and audit history reflect committed changes.
-   Jarvis finds tasks, resolves ambiguous names, answers workload questions and recommends eligible employees in English/Malayalam/mixed input.
-   Read-only requests never create proposals; assignment requests create pending actions without changing task/workload.
-   Explicit authenticated confirmation commits once; rejection, duplicate, stale, unauthorized and natural-language bypass attempts do not mutate records.
-   Provider failures and exhausted credits leave core ERP usable; text fallback available when voice fails.
-   Demo uses fictional data, documented setup and no required paid service.

## 10. Roadmap and risks

Finalize open policies → HLD → database/LLD → API and agent contracts → security design → core ERP → text agent → voice/UI → tests/deployment. Risks: scope creep, hallucination, stale context, quota, latency, transcription errors and concurrent updates. Mitigate through deterministic services, independent approval, bounded calls, transaction revalidation, clear UI and graceful fallback. See companion feasibility report and ADR log. Original mentor specification remains unchanged.
