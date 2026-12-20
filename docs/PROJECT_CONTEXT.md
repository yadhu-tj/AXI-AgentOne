# AXI project context and decisions

AXI Workforce helps a software company decide who can take delivery work. A team lead should be able to find overdue work, compare engineers using skills and remaining hours, then see the approved owner on the board. The current AXI workflows target administrators. Keep the demo grounded in actual software projects and tasks.

## Where behavior lives

| Area | Start here | Responsibility |
| --- | --- | --- |
| React and Vite | [Workspace](../frontend/src/main.jsx), [chat](../frontend/src/axi.jsx), [draft](../frontend/src/assignment-draft.jsx) | Board and conversation entry points, structured selections and review |
| FastAPI | [Application](../backend/app/main.py), [AXI service](../backend/app/modules/axi/service.py), [tools](../backend/app/modules/axi/native.py) | Session turns, reporting and provider integration |
| Shared domain logic | [Search](../backend/app/modules/search.py), [reads](../backend/app/modules/axi/reads.py), [ranking](../backend/app/modules/tasks/recommendations.py) | Resolve records, assess candidates, workload, briefing and project risk |
| Writes | [Pending actions](../backend/app/modules/pending_actions/router.py), [assignment](../backend/app/modules/tasks/assignment.py) | Confirm or reject, recheck eligibility and record outcomes |
| PostgreSQL | [Migrations](../backend/migrations/versions/), [database design](../PROJECT%20.md%20Doc/05_database_design_v1.md) | 001 establishes the schema, 002 protects proposal snapshots, 003 adds session deletion tracking |

Use the [local setup](../README.md#local-setup) for native Python 3.12 and Docker Compose PostgreSQL. Keep migration and runtime roles separate. Use one API worker for process-local chat budgets. Check /health/ready for database readiness. The [verification guide](../README.md#verification) explains isolated database configuration. Frontend scripts run from frontend/.

## Decisions to preserve

- **Approval stays outside Groq.** A recommendation has no write authority. An explicit assignment request can create a reviewable draft, including any required membership change. Confirm or reject through the pending-action REST endpoints. Confirmation rechecks task, membership, skills and capacity and commits the assignment with history and audit. Reuse the proposal request UUID on retry. One pending proposal per session expires after 15 minutes. Deleting a chat must preserve completed assignments and audit history.
- **Text comes first.** Earlier work built Sarvam speech support. The December text review prioritized reliable project queries and follow-ups after the assistant suggested an unverified employee and struggled with Malayalam and Manglish. Retain the voice code for later review. README voice setup is optional historical capability, not permission to resume speech trials.
- **Share evidence across board and chat.** A named candidate's eligibility and a ranked shortlist answer different questions. Use shared calculations, clarify duplicate names and ties, and require rescheduling before an AXI proposal against a past allocation week.
- **Phase 11 design.** Let the model interpret multilingual phrasing through eight native tools covering sixteen operations. Avoid a growing regex router. Python validates references, permissions and effects. Hypotheticals and negation stay read-only. Keep limited offline paths and explicit forms available during provider failure. The eight-tool interface has offline coverage. Real multilingual behavior still needs evaluation.
- **Bind references to displayed results.** A user saying “the second one” means the item they saw. Keep verified task and candidate choices through compatible workload and report checks. Meter local attempts separately from provider turns. Store verified references in session scope and revalidate before use. Never infer identity from a name mentioned in prose alone. A shortlist generated during a turn needs a later user selection. A provider lookup that narrows that shortlist cannot supply the selection.

For earlier rationale see [architecture decisions](../PROJECT%20.md%20Doc/03_architecture_decisions.md) and [implementation milestones](../PROJECT%20.md%20Doc/07_implementation_plan_v1.1.md). The [Phase 11 design](../PROJECT%20.md%20Doc/08_agentic_intelligence_and_workflow_plan_v1.1.md) governs upcoming text work. The [handover](SESSION_HANDOVER.md) records progress beyond its original planning date.
