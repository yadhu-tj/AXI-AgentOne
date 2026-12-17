# Phase 11 · AXI text workflows

**11.0 design review · 13 December 2026 · Proposed implementation**

**Success means an administrator can go from “What's pending today?” to a verified assignment in one conversation, with one approval click and no form navigation.** The assistant should explain its choice, remember which task was discussed and know when to ask a question. If the normal board is faster, the workflow still needs work.

This extends [the implementation plan](07_implementation_plan_v1.1.md) and retains the [master specification](01_master_specification_v2.md) approval boundary. Phase 10 correctness and regression checks still apply. Voice development and live speech calls remain paused. This review changes no application behavior.

## 1. The conversation to fix first

In the observed local chat, AXI told the user how to create Don Binoy. Later it recommended Don for a task without demonstrating that he existed or was eligible. The user had to supply a task code and select Asha manually. The result was a pending proposal. The transcript alone cannot establish whether Don exists or whether Asha ranks first.

Use this replacement interaction as the first end-to-end check. The numbers below belong to a controlled test fixture.

| Administrator | Expected AXI behavior |
|---|---|
| Add Don Binoy as a front-end developer. | Explain that employee creation is unavailable in chat. Never treat that name as an employee record. |
| What's pending today? | “One open task is due today. Document subscription upgrade edge cases is unassigned and estimated at four hours.” Save its verified ID. |
| Who should we assign for that work? | “I'd suggest Asha Menon. She's already on Billing Platform and would have 26 hours left this week.” Give this answer only when the evaluator supports it. No proposal yet. |
| Assign it to her. | Display the proposal in the conversation with task, project, employee, estimate, due date, capacity after assignment and any membership change. No dropdowns. |
| Select Confirm once. | Show the committed result and update the board. If validation fails, explain the change and offer a fresh recommendation. |

Also measure the shorter route. “Assign today's only unassigned task to the best eligible project member” may create one proposal directly when the task and top choice are unambiguous. Never auto-select across a material tie or silently expand project membership.

## 2. Audit of the current implementation

Paths refer to the working tree at review time. These are code findings and prior observations, separate from the proposed behavior below.

| Area | Evidence | Design consequence |
|---|---|---|
| Scope | [AXI router](../backend/app/modules/axi/router.py) and [reasoning service](../backend/app/modules/axi/service.py) require ADMIN. | Team lead language is a use case. Actual team lead accounts do not gain AXI access in this phase. Expanding access needs project-scoped report and tool permissions first. |
| Context | The router sends eight recent messages, truncated to 1,000 characters each. Direct task matches return prose and a tool name. [Session models](../backend/app/modules/axi/models.py) already have JSONB context and message metadata. | Prose cannot reliably identify “the second one.” Persist the exact ordered IDs shown to the user. |
| Reads | [Seven registered tools](../backend/app/modules/axi/tools.py) cover organization, project details/list, workload, tasks, leave and time. The task report returns up to five examples. The direct task path shows up to ten. | Never compute team totals from the examples. Candidate recommendations are missing from the chat tool set. |
| Decisions | [Task routes](../backend/app/modules/tasks/router.py) scope and sort candidates. [Assignment evaluation](../backend/app/modules/tasks/assignment.py) checks active status, membership, skills, leave-adjusted capacity and due-week estimates. | Extract the shared selection and sorting code. The first sorted candidate can still be ineligible. Filter before recommending. |
| Proposals | [Command parsing](../backend/app/modules/pending_actions/schemas.py) handles explicit codes and a limited assignment grammar. The router diverts recognized commands before reasoning. The model prompt redirects assignments to the form. | Resolve references before parsing “it” and “her” as literal names. Keep the existing structured and code routes working. |
| Approval | [Pending action service](../backend/app/modules/pending_actions/service.py) handles deduplication, expiry, validation and execution. [Chat UI](../frontend/src/axi.jsx) sends a request UUID and already supports Confirm and Reject. | Reuse the existing action and confirmation endpoints. Render the same action inline on narrow screens. |
| Reliability | The agent has a process-wide turn lock, six model iterations, ten tool calls, a 45-second timeout and a 24,000-byte context guard. [Settings](../backend/app/core/config.py) default to four turns and twelve provider calls per minute. | Use deterministic reads for common requests. Measure blocked turns separately from incorrect answers. Do not increase limits as a substitute for fixing repeated calls. |

**Evidence boundary.** A prior isolated browser run checked 16 individual prompts against fictional tasks. It temporarily raised the test turn budget. Those checks did not validate multi-turn selection, role expansion or the new workflows. The earlier live text-provider trial hit iteration and rate limits. No current five-workflow pass rate is established. The [100-case evaluation set](08a_axi_text_evaluation_v1.md) is a design artifact awaiting execution.

### Baseline observations to preserve

| Observed path | What happened | Comparison for the next run |
|---|---|---|
| Initial eight text prompts | Two direct answers succeeded. The remaining six failed during the provider-limited run. | Separate unsupported language, tool loops and provider errors in the logs. |
| Revised direct lookups | All 16 selected prompts returned expected demo facts, including counts, deadlines and unknown project clarification. | Retain those lookups and add follow-ups against the same displayed results. |
| User's assignment conversation | The assistant suggested a previously mentioned name and directed the user to a form. A separate explicit selection created a proposal. | Check R01 then A01–A03. No measured click or timing baseline exists for that session. |

## 3. Turn processing and state

Keep the FastAPI modular monolith, PostgreSQL and React UI. Use one bounded coordinator inside the existing AXI module. No new service, model subscription or vector store is needed for this scope.

1. Authenticate, authorize, check switches and load the owned open session, sequence and validated context. Preserve the existing explicit structured proposal path.
2. Classify the turn as a read, clarification or explicit proposal request. Resolve references using the current question and verified prior results. Negation, hypotheticals and requests for advice never create proposals. On uncertainty ask one specific question.
3. Execute a known workflow directly where possible. For unfamiliar language the model may suggest an allowlisted read intent and typed arguments. Resolve names and permissions server-side. The model cannot supply authority, eligibility, confirmation or arbitrary database operations.
4. Fetch related facts in a short, consistent reporting transaction. Release it before any model or human wait. Use typed results to render counts, names, dates and recommendation reasons. Keep tool data and employee-entered text separate from instructions.
5. For an explicit proposal, pass verified IDs through the existing proposal service. For reads, persist the reply and context in the same transaction under the existing sequence check. If another tab has advanced the chat, reload before resolving references again.
6. Only the authenticated Confirm control may execute an assignment in this text phase. Display success from the persisted outcome. A typed “yes” cannot approve a proposal.

### Proposed data contract

Use a validated, versioned object under `AxiSession.context["workflow"]`. No migration is expected for the first iteration. Preserve unrelated context keys. Existing empty, invalid or unknown versions fall back to clarification. Store the following fields only when relevant.

| Field | Meaning |
|---|---|
| version, source_sequence, as_of | Schema version, committed assistant message sequence and timezone-aware observation time |
| project_id, focus_task_id | Verified scope and one unambiguous task, or null |
| shown_task_ids | Up to ten IDs in rendered order. Ordinals refer to this list, even if the database sort subsequently changes. |
| recommendation_task_id, shown_employee_ids, focus_employee_id | Up to three displayed candidates bound to that task. A single clear recommendation may set the focus. |
| awaiting | Optional clarification type and bounded list of verified choices. No free-form execution instructions. |

Use [append_turn](../backend/app/modules/axi/sessions.py) with a typed result containing answer, report names and a context update. Assign a fresh JSON object so SQLAlchemy detects the change. Keep pending action IDs in their existing message metadata and read live status from the pending action table. Never cache capacity or permissions as authority.

- Explicit names and corrections supersede prior focus. Switching tasks clears candidate focus. A new topic clears incompatible references. A failed lookup cannot select an older employee.
- Re-fetch every referenced record under current permissions. A missing, inaccessible or materially changed record requires clarification or a fresh recommendation. Expire implicit references after 15 minutes of inactivity as an initial design choice, independent of proposal expiry.
- Closed or deleted sessions cannot supply references. Never carry focus across users or conversations. On a sequence conflict discard the attempted context update.
- If two results fit “that one,” offer the displayed names. If the requested ordinal is outside the shown list, ask for a title or show another page. Never infer identity from gender or from an earlier unverified name.

## 4. Proposed internal operations

These are typed Python contracts, not additional public HTTP endpoints. All receive server-derived actor and database scope. Reject unknown fields. Use UUIDs after lookup, ISO dates, Decimal hours and Asia/Kolkata business dates. Return an explicit empty result for zero matches and a separate unavailable result for failed reads.

| Operation | Inputs | Required result and source |
|---|---|---|
| get_daily_overview | date, optional project ID | Distinct overdue, due-today and unassigned counts plus bounded task IDs and capacity exceptions from one snapshot |
| search_tasks | optional project, status, assignee, priority, due window, overdue flag | Authoritative total and ordered rows with ID, title, project, status, owner, estimate and due date. Share filters with direct task lookups. |
| get_task_details | task ID | Current task, project state, required skills, assignment and due week |
| search_employees | exact name or code | Scoped verified IDs and display names. Return ambiguous choices or no match. |
| recommend_candidates | task ID | Up to three eligible choices, conditional membership options separately, projected hours and verified reasons. Share the board evaluator. |
| get_team_workload | week date, optional project scope | Batched employee capacity, allocated hours, remaining hours and overload. Project scope selects people. Include all their work in capacity. |
| get_project_risks | project ID, as-of date | Exact counts and example IDs for overdue work, unassigned work, open tasks past project deadline and overloaded owners |
| prepare_assignment | task ID, employee ID, action type, session ID, client request ID | Existing pending action or a typed refusal. Server-only after explicit intent. Never register execution or approval as model tools. |

### Workflow rules

**Daily briefing.** Interpret “pending today” as unfinished work due today, with overdue tasks separately labeled. Exclude done and cancelled work from both lists. Unassigned is a subset that can overlap either. Lead with the most actionable fact, use at most three short sentences by default and offer detail on request. Keep the ordered results consistent with what was actually named.

**Recommendations.** Reuse the board's policy. Exclude inactive employees, missing required skills and insufficient capacity. Prefer eligible current members. Show nonmembers separately only when membership is the sole obstacle. Compare projected utilization then remaining hours. Use employee code for stable display, never as evidence of superior fit. State when skills are unspecified. If nobody qualifies, explain the limiting conditions without inventing an alternative.

**Workload.** Use the task's Monday–Sunday due week. Contractual hours less approved working-day leave and buffer, floored at zero, give assignable capacity. Subtract noncancelled estimated work including completed work, excluding the task being evaluated. Preserve negative remaining hours. Logged hours do not change allocations. For overdue tasks, label the original due week and avoid claiming that historical capacity means availability today.

**Risk.** Count distinct tasks per signal. Show evidence and dates. Do not add overlapping counts, infer an unstored blocker, predict a delivery probability or claim someone caused a delay. When project deadlines or capacity data are unavailable, qualify the result.

**Assignment.** Check the narrower pending-action rule before offering an assignment. Only unassigned TO_DO tasks on active projects qualify. The board recommendation endpoint alone does not enforce this full restriction. Reassignment stays out of scope. Keep the existing one-pending-proposal-per-session rule and 15-minute expiry. For a nonmember, explicitly disclose the combined membership and assignment action before approval. Never override eligibility. Preserve the same client UUID for retries of the same intent. Check for replay before reinterpreting pronouns against newer context. Conflicting reuse must fail. If a response is lost, reconcile pending state before retrying. Revalidate under the existing lock order at confirmation. Commit the assignment, history, audit and action outcome together.

## 5. Failure handling and user experience

| Condition | Response and recovery |
|---|---|
| Text provider unavailable, rate limited or repeating identical calls | Stop repeated calls. Use supported local reads and explicit proposal paths. Keep pending approvals usable. Label unavailable capabilities accurately in the UI. |
| No data versus failed query | Say “No open tasks are due today” only after a successful read. On failure say which information could not be checked. |
| Candidate becomes unavailable or task changes | Do not apply the stale proposal. Explain the changed condition and offer to check again. |
| Another proposal is pending | Surface that proposal with Confirm and Reject. Do not overwrite it or quietly approve it. |
| Ambiguous, unsupported or prohibited action | Ask for the missing detail or explain the limit in plain language. Do not turn a read into a draft. |
| Duplicate confirmation or lost browser response | Reload the stored outcome. Show a single result with no repeated assignment or audit effect. |

Keep replies short. Use names unless disambiguation requires codes. Show the reason for a recommendation and the effect of approval. Keep the manual form available as a fallback. Do not ask the user to re-enter data already verified. A question can be answered without offering a new action every time.

## 6. Implementation order and release decisions

| Step | Change | Evidence required before moving on |
|---|---|---|
| 11.0 | Record audit, design, scenarios and prior observations. Capture the unmodified behavior on disposable data before the first implementation change. | Save baseline outcomes and click counts, including failures. Mark unavailable live-provider tests as blocked. |
| 11.1 | Add typed turn results and context validation in AXI. Start with task list → ordinal → owner. | Correct after reload and reordered results. No leakage across tabs, sessions or accounts. Test stale sequence rejection. |
| 11.2 | Extract shared reads and candidate service. Add the coordinator, validated tool inputs and duplicate-call termination. | Board and chat agree for identical inputs. Negative tests for unauthorized reads, fabricated IDs and provider failure. |
| 11.3 | Deliver the briefing in text. | Totals reconcile with independent fixture queries at midnight and week boundaries. |
| 11.4 | Bind recommendations to verified tasks and employee records. | Don regression passes. Explain ties, membership and no feasible candidate. |
| 11.5 | Connect contextual proposal creation and existing approval controls. | One deliberate approval click, zero form navigation, one persisted assignment. Test concurrency, rejection, expiry and recovery. |
| 11.6 | Add team capacity and evidence-based project risks. | Cross-project totals reconcile. No unsupported predictions. |
| 11.7 | Run the scenario set, PostgreSQL regressions, frontend tests, browser flows and production build. | Publish raw scores, exceptions, provider calls and measured effort against the board. |

Deliver small independent changes. Keep the existing named-command and structured-form paths covered throughout. If contextual routing regresses, revert that integration and ignore its versioned context while retaining existing pending actions. Never discard audit or assignment history during rollback.

**Deferred scope.** Voice, employee creation, bulk assignment, automated background monitoring, autonomous approvals, changes to role access and deployment are outside this phase. Revisit those only after the five text workflows meet their targets.
