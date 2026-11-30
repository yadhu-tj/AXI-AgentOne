# Project Specification: Workforce & Agentic ERP System

## 1. Executive Summary & Vision
This project is a modern, lightweight **Enterprise Resource Planning (ERP) / Professional Services Automation (PSA)** platform designed for small-to-medium digital agencies (approx. 30–100 employees). It replaces fragmented workflows (spreadsheets, messaging apps, manual tracking) with a unified system for **Employee Management, Capacity Planning, and Task Execution**.

What sets this platform apart from traditional CRUD-based management tools is an integrated **Agentic Voice AI Assistant ("Jarvis Mode")**. Rather than forcing managers and executives to navigate complex menus and forms, the AI acts as an intelligent operational co-pilot—capable of querying real-time workforce metrics, reasoning over team capacity, and executing state-changing database operations through natural voice commands with Human-in-the-Loop (HITL) safety guardrails.

---

## 2. Core User Personas & RBAC (Role-Based Access Control)

All system interactions—whether via the web dashboard or the Voice AI agent—are strictly governed by three hierarchical roles:

| Role | Capabilities & Permissions | Voice AI Scope |
| :--- | :--- | :--- |
| **Admin (Founder / HR)** | Full system access: manage employees, configure departments and weekly hour capacities, view company-wide analytics, override task states, and manage leave policies. | Unrestricted read/write access across all projects, employees, and approvals (subject to HITL confirmation). |
| **Team Lead / Manager** | Create projects, break projects into tasks, assign tasks to department members, verify/approve tasks in `In Review`, and approve/reject leave requests for direct reports. | Scoped to their department/projects: can query team workload, create/assign tasks, and approve team leaves. |
| **Employee** | Clock in/out, update daily status, view assigned tasks, log actual hours worked, move tasks up to `In Review`, and submit leave requests. | Personal scope only: can query their own schedule/tasks, log hours, update task status, and request time off. Cannot view private team metrics or approve actions. |

---

## 3. Functional Requirements: Core ERP Modules

### 3.1 Employee & Attendance Management
* **Employee Profiles:** Store name, role, department (e.g., *Backend, Frontend, Design, Marketing*), employment type, and **Weekly Hour Capacity** (e.g., `40 hrs/week` for full-time, `20 hrs/week` for part-time/interns).
* **Live Presence & Clock-In:** Simple daily `Clock-In` / `Clock-Out` tracking alongside real-time availability statuses (`Working`, `In a Meeting`, `On Break`, `On Leave`).
* **Leave Management Workflow:**
  1. Employee submits a leave request (start date, end date, reason).
  2. Assigned Team Lead receives a notification to `Approve` or `Reject`.
  3. Upon approval, the employee's availability calendar automatically updates, deducting available capacity for that week.

### 3.2 Project & Task Pipeline
* **Projects:** Defined by `Client Name`, `Project Title`, `Deadline`, `Status` (`Active`, `On Hold`, `Completed`), and assigned `Team Lead`.
* **Task Structure:** Each task belongs to a project and includes:
  * `Title` & `Description`
  * `Assignee` (Employee ID)
  * `Priority` (`Low`, `Medium`, `High`, `Urgent`)
  * `Due Date`
  * `Estimated Hours` (set by Team Lead)
  * `Actual Logged Hours` (accumulated from employee time logs)
* **State Machine Pipeline:**
  $$\text{To-Do} \longrightarrow \text{In Progress} \longrightarrow \text{In Review} \longrightarrow \text{Done}$$
  * *Gated Transition:* Regular employees can move tasks from `To-Do` $\rightarrow$ `In Progress` $\rightarrow$ `In Review`. Only a **Team Lead** or **Admin** can transition a task from `In Review` $\rightarrow$ `Done` (or reject it back to `In Progress`).

### 3.3 Smart Workload & Capacity Engine
To prevent employee burnout, the system dynamically calculates weekly utilization:
$$\text{Utilization (\%)} = \left( \frac{\sum \text{Estimated Hours of Active Tasks This Week}}{\text{Employee Weekly Capacity}} \right) \times 100$$
* **Soft-Block Warning System:** If a manager attempts to assign a 5-hour task to an employee who already has 38/40 hours allocated for the current week, the system triggers a non-blocking warning alert (*"Warning: Assigning this task puts [Employee] at 107.5% capacity for the week"*), allowing the manager to proceed intentionally or pick someone else.

### 3.4 Time Tracking & Audit Trail
* **Estimated vs. Actual Analytics:** Employees log hours spent on tasks, enabling leadership to analyze estimation accuracy across projects.
* **Immutable Activity Feed:** Every task maintains a chronological audit log recording status transitions, reassignments, hour logs, and comments with user attribution and timestamps.

---

## 4. The Flagship Feature: Agentic Voice AI ("Jarvis Mode")

### 4.1 Interaction Architecture
The Voice AI is designed as a multi-step **Tool-Calling Agent** embedded directly into the ERP interface:
1. **Speech-to-Text (STT):** Captures user voice commands via browser Web Speech API or Whisper and converts them into text.
2. **Context Injection:** Attaches the authenticated user's `user_id`, `role`, `department_id`, and current timestamp to the prompt context so RBAC is strictly enforced at the tool layer.
3. **Intent & Tool Orchestration:** The LLM parses the natural language intent and selects one or more backend ERP functions to execute.
4. **Text-to-Speech (TTS) & Visual UI Sync:** Returns a concise spoken response alongside rich interactive UI cards (tables, confirmation modals, or status badges).

### 4.2 Agent Capabilities & Toolset

#### A. Read & Analytical Queries (Immediate Execution)
The agent queries the database and summarizes answers conversationally:
* *"Who is currently clocked in on the Backend team?"* $\rightarrow$ Calls `get_active_employees(department="Backend")`
* *"What tasks are overdue on the Apollo project?"* $\rightarrow$ Calls `get_overdue_tasks(project="Apollo")`
* *"Compare estimated vs. actual hours for last month's completed tasks."* $\rightarrow$ Calls `get_project_efficiency_metrics()`

#### B. Multi-Step Agentic Reasoning
The agent chains multiple read tools together before proposing a decision:
* **Prompt:** *"We have an urgent 6-hour API bug due Friday. Find whoever has the most free capacity in Backend and assign it to them."*
* **Agent Execution Flow:**
  1. Calls `get_department_capacity(department="Backend", week="current")`.
  2. Evaluates available hours across all backend engineers and checks leave schedules.
  3. Identifies the optimal candidate (e.g., *Arjun*, currently at 24/40 hrs).
  4. Prepares a `create_and_assign_task` action payload and explains its reasoning to the user.

#### C. Mutating Actions & Human-in-the-Loop (HITL) Safety
Because voice transcription can misinterpret names or numbers, **all state-changing operations (`CREATE`, `UPDATE`, `DELETE`) require explicit confirmation**:
1. The agent parses the command and generates a structured `pending_action` object.
2. The UI displays a **Confirmation Card** detailing the exact parameters (e.g., *Task: "Fix API Bug" | Assignee: Arjun | Est: 6h | Priority: Urgent*).
3. The user confirms either by clicking **Approve** or saying *"Confirm"* / *"Yes, do it"* before the database transaction commits.

---

## 5. High-Level Technical Architecture (Suggested Stack)

* **Frontend:** React / Next.js + Tailwind CSS (Dashboard, Kanban Board, Real-time Voice Orb & Action Confirmation Cards).
* **Voice Layer:** Web Speech API (`SpeechRecognition` & `speechSynthesis`) for zero-latency browser voice interaction, with optional Whisper/ElevenLabs integration.
* **Backend API:** Python (FastAPI) handling REST endpoints, JWT authentication, and RBAC middleware.
* **Agent Orchestrator:** LLM with Native Function Calling (e.g., Gemini / OpenAI) connected to typed Python service functions representing the ERP tools.
* **Database:** PostgreSQL with relational schemas for `Users`, `Departments`, `Projects`, `Tasks`, `TimeLogs`, `Attendance`, `LeaveRequests`, and `AuditLogs`.

---

## 6. Recommended Development Roadmap

* **Phase 1: Core Database & RBAC Foundation** — Set up PostgreSQL models, JWT authentication, role permissions, and basic CRUD for Employees, Projects, and Tasks.
* **Phase 2: Workforce Logic & Dashboards** — Implement the 4-stage task pipeline, clock-in/out system, leave approval workflow, and weekly hour capacity warnings.
* **Phase 3: Agentic Tool Layer (Text-Based)** — Build the FastAPI agent router, expose ERP service methods as LLM tools, and implement the Human-in-the-Loop confirmation state.
* **Phase 4: Voice Integration ("Jarvis Mode")** — Connect Speech-to-Text input, Text-to-Speech responses, and live UI state updates when voice commands mutate database records.