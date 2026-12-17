# Phase 11 · AXI text workflows · v1.1

**Design locked · 13 December 2026 · Implementation pending**

[Previous design](08_agentic_intelligence_and_workflow_plan_v1.md) · [Evaluation plan v1.1](08a_axi_text_evaluation_v1.1.md)

**Goal.** Support five workflows in one conversation. A daily briefing identifies work, follow-ups narrow the choice, candidate evaluation explains fit, an explicit request prepares an assignment and workload or risk questions reveal the consequences. Each read must be useful even when the user never assigns anything.

| Revision from v1 | Why it matters |
|---|---|
| Let the model interpret everyday English, Malayalam and Manglish. Keep deterministic checks and a limited offline path. | A paraphrase should not require another regex. |
| Share search, ranking and individual evaluation across the board and chat. | “Who fits?” and “Would Mira fit?” need different evidence. |
| Bind compact references to verified records and displayed order. | “The second one” must still identify the same item after sorting changes. |
| Block AXI proposals for past allocation weeks until rescheduled. | Last week's spare hours cannot establish today's availability. |
| Separate database guarantees, agent integration and live conversation quality. | A scripted provider cannot establish real language performance. |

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

**Evidence boundary.** A prior isolated browser run checked 16 individual prompts against fictional tasks. It temporarily raised the test turn budget. Those checks did not validate multi-turn selection, role expansion or the new workflows. The earlier live text-provider trial hit iteration and rate limits. No current five-workflow pass rate is established. The [100-case evaluation set](08a_axi_text_evaluation_v1.1.md) is a design artifact awaiting execution.

### Baseline observations to preserve

| Observed path | What happened | Comparison for the next run |
|---|---|---|
| Initial eight text prompts | Two direct answers succeeded. The remaining six failed during the provider-limited run. | Separate unsupported language, tool loops and provider errors in the logs. |
| Revised direct lookups | All 16 selected prompts returned expected demo facts, including counts, deadlines and unknown project clarification. | Retain those lookups and add follow-ups against the same displayed results. |
| User's assignment conversation | The assistant suggested a previously mentioned name and directed the user to a form. A separate explicit selection created a proposal. | Check R01 then A01–A03. No measured click or timing baseline exists for that session. |

## 3. Who decides what

Use one coordinator inside the current FastAPI application. The model interprets language and selects one of eight native tools or responds directly. Python owns identity, authorization, calculations, proposal policy and persistence. The administrator approves each business change.

1. **Load.** Check current role, switches, session ownership and sequence. Keep the structured form and explicit code commands as compatibility paths. Send ordinary language, including “assign it to her,” through the language path before any literal name matching.
2. **Interpret.** Give the model the current IST date, concise conversation context, verified references and the same eight tool definitions on every normal model turn. Use native function calls and ordinary conversational replies. No separate JSON intent response, language classifier or prompt-dependent schema selection. The model interprets negation, corrections and hypotheticals and replies in the current language and script.
3. **Read.** Validate arguments against the tool schema, resolve authorized IDs and use shared domain services. Batch related reads in one short repeatable-read transaction. Never hold a transaction across a model or human wait. Treat titles, descriptions, conversation text and tool output as untrusted data.
4. **Choose a read or draft.** The model uses evaluate_candidates for advice and what-if questions. Only a clear current assignment request calls prepare_assignment. Ask a focused question if the request or target is unclear. Python checks the actor, session, references, action scope, eligibility, date, replay and pending state. It does not attempt to parse Malayalam or Manglish with regexes. Treat a wrong draft call on a negated or hypothetical request as a release-blocking model failure. A valid reference alone cannot establish what a sentence means.
5. **Answer.** Return compact, verified results to the model for natural phrasing. Keep quantities, dates, task identity and action status grounded in the typed result. Render critical proposal details directly from the server snapshot. When generated facts disagree, use a short grounded summary or state what could not be checked. Do not describe an uncommitted change as complete.
6. **Persist.** Save read replies and context atomically with the existing sequence check. A successful draft terminates the tool loop. Use the proposal service’s persisted message and snapshot directly, updating context in that transaction. Never append a second reply. On conflict reload before interpreting a new request. Only a separate authenticated Confirm action executes a pending proposal. Typed “yes” never substitutes for that action.

### Reference boundary

Model-facing view after one recommendation, with the authoritative UUID mapping retained on the server.

```json
{"sequence":6,"tasks":[{"ref":"T1","title":"Document subscription upgrade edge cases"}],"focus_task":"T1","candidates":[{"ref":"E1","name":"Asha Menon","task":"T1"}],"focus_employee":"E1"}
```

Bind each reference to the actor, session, source sequence, entity type and verified record. Accept references only from that view or validated reads in the current turn. Reject invented, expired, cross-session or mismatched references. Reauthorize even valid references. Use compact references throughout the model interface. Keep UUIDs and request keys server-side or in the existing client API. A compact reference can still be fabricated, so validate every lookup.

### Session data contract

Use a validated, versioned object under `AxiSession.context["workflow"]`. No migration is expected for the first iteration. Preserve unrelated context keys. Existing empty, invalid or unknown versions fall back to clarification. Store the following fields only when relevant.

| Field | Meaning |
|---|---|
| version, source_sequence, as_of | Schema version, committed assistant message sequence and timezone-aware observation time |
| project_id, focus_task_id | Verified scope and one unambiguous task, or null |
| shown_task_ids | Up to ten IDs in rendered order. Ordinals refer to this list, even if the database sort subsequently changes. |
| recommendation_task_id, shown_employee_ids, focus_employee_id | Up to three displayed candidates bound to that task. Set focus only for a single displayed candidate or a later explicit selection. |
| awaiting | Optional clarification type and bounded list of verified choices. No free-form execution instructions. |

Use [append_turn](../backend/app/modules/axi/sessions.py) with a typed result containing answer, report names and a context update. Assign a fresh JSON object so SQLAlchemy detects the change. Keep pending action IDs in their existing message metadata and read live status from the pending action table. Never cache capacity or permissions as authority.

- Explicit names and corrections supersede prior focus. Switching tasks clears candidate focus. A new topic clears incompatible references. A failed lookup cannot select an older employee.
- Re-fetch every referenced record under current permissions. A missing, inaccessible or materially changed record requires clarification or a fresh recommendation. Expire implicit references after 15 minutes of inactivity, independent of proposal expiry.
- Closed or deleted sessions cannot supply references. Never carry focus across users or conversations. On a sequence conflict discard the attempted context update.
- If two results fit “that one,” offer the displayed names. If the requested ordinal is outside the shown list, ask for a title or show another page. Never infer identity from gender or from an earlier unverified name.

**Multiple candidates.** Clear employee focus when showing multiple choices, even when one ranks first. For “her,” “him” or “avalkku,” ask which person. A name or valid ordinal can establish a new focus. A comparative request such as “the one with more time” requires a fresh comparison and clarification on ties. Never infer gender from names.

## 4. Eight native tools

Use seven read tools and one draft tool. The question mark marks an optional argument. Omission selects a documented mode. Reject unknown or incompatible fields before invoking the underlying services. Neither confirmation nor execution is a model tool.

| Native function | Behavior and internal operations |
|---|---|
| search_projects(query?, status?) | No query lists projects. A query searches by code or tokens. Return bounded matches, project references and total. |
| get_project_overview(project_ref, include_risks?) | Fetch project status, progress and deadline. Include get_project_risks by default. |
| search_tasks(task_ref?, query?, project_ref?, filters?) | A task reference alone retrieves details. Otherwise search and return ordered references and an authoritative total. Filters cover assignee, priority, status, due range and overdue work. |
| search_employees(query) | Return scoped token or code matches with compact employee references and disambiguators. |
| get_workload(week_date, employee_ref?, project_ref?) | Employee selects individual workload. Otherwise return team workload optionally scoped to project members. Reject both references together. Count allocations across projects. |
| evaluate_candidates(task_ref, employee_ref?) | Omit employee to rank candidates. Supply employee for named evaluation, including every failed condition and projected hours. Both modes are read-only. |
| get_report(kind, date?, start?, end?, employee_ref?, project_ref?) | Organization takes no filters. Daily takes an IST date and optional project. Leave and time require an inclusive range and allow an employee. Only time also accepts a project for range reports. |
| prepare_assignment(task_ref, employee_ref) | Request one pending draft. The backend derives action type and validates both records. This function cannot approve or execute. |

Use the exact report kinds organization, daily, leave and time. Return small typed results with only the fields needed for the answer. The coordinator supplies actor, session, sequence and request key outside model arguments.

**What a draft changes.** The [proposal service](../backend/app/modules/pending_actions/service.py) writes a pending action, an audit event and a chat turn. An unwanted draft can occupy the session's single pending slot. It cannot assign work or change membership. Show the verified target and any proposed membership change with Confirm and Reject. Only independent authenticated confirmation can apply those changes. A model misclassification remains possible even when every database check succeeds.

### Internal service catalog

These are typed Python contracts, not additional public HTTP endpoints. All receive server-derived actor and database scope. Reject unknown fields. Use UUIDs after lookup, ISO dates, Decimal hours and Asia/Kolkata business dates. Return an explicit empty result for zero matches and a separate unavailable result for failed reads.

The eight adapters call the fifteen read operations and one proposal operation below. Resolve references to internal UUIDs in Python. Existing report callers retain their contracts.

| Operation | Work | Inputs and authoritative output |
|---|---|---|
| get_organization_overview | Reuse | Current scoped totals by status |
| list_projects | Reuse | Optional status → project names, references and total |
| get_project_report | Reuse | Resolved project → progress and status. Include verified deadline via project lookup when needed. |
| search_projects | Add | Query → scoped matches, status, deadline and disambiguators |
| search_tasks | Extend | Project, title, assignee, status, priority, due range or overdue flag → total and ordered rows. Share direct lookup filters. |
| get_task_details | Add | Task → current status, owner, project state, requirements, estimate and due week |
| search_employees | Add | Query → verified scoped matches with active status and disambiguators |
| get_workload_report | Reuse | Employee and week → capacity, allocation and remaining hours |
| get_team_workload | Add | Week and optional project → scoped employees with cross-project allocation and overload |
| get_leave_report | Reuse | Period and optional employee → approved leave and other status totals |
| get_time_report | Extend | Period, optional project and employee → logged total, entry count and separately labeled estimates. No entries cannot establish actual effort. |
| recommend_candidates | Connect | Task → up to three ranked eligible members, conditional nonmembers separately within display limit, verified fit and projected hours |
| evaluate_candidate | Connect | Task and named employee → all eligibility reasons, missing skills, membership, due week and hours before/after even on failure. Read only. |
| get_daily_overview | Add | Date and optional project → distinct late, due-today and unassigned counts, ordered examples and capacity exceptions |
| get_project_risks | Add | Project and date → distinct counts per signal, evidence and deadlines |
| prepare_assignment | Native draft adapter | Verified task, employee, action type, session, request UUID → existing or new validated proposal or refusal. The service receives resolved IDs and server-supplied request metadata. No model-callable approval or execution. |

Retain the existing task report for period totals and compatibility. For entity search follow [ADR 012](03_architecture_decisions.md). Prefer exact codes, then case-insensitive token matching across permitted fields. “Asha” can match “Asha Menon.” A unique verified result may proceed. Multiple plausible matches require clarification with safe distinguishing details. Zero matches clear incompatible focus. Never resolve against generated prose. Return a total and a bounded sample separately.

**Coverage examples.** M10 needs employee-filtered logged hours. M01, Q05 and Q10 require project search and detail. R04 and W15 need named-person evaluation. R01 and A14 exercise ranked recommendations. A01 uses the policy gate after an explicit request.

### Workflow rules

**Daily briefing.** Interpret “pending today” as unfinished work due today, with overdue tasks separately labeled. Exclude done and cancelled work from both lists. Unassigned is a subset that can overlap either. Lead with the most actionable fact, use at most three short sentences by default and offer detail on request. Keep the ordered results consistent with what was actually named.

**Recommendations.** Reuse the board's policy. Exclude inactive employees, missing required skills and insufficient capacity. Prefer eligible current members. Show nonmembers separately only when membership is the sole obstacle. Compare projected utilization then remaining hours. Use employee code for stable display, never as evidence of superior fit. State when skills are unspecified. If nobody qualifies, explain the limiting conditions without inventing an alternative.

**Workload.** Use the task's Monday–Sunday due week. Contractual hours less approved working-day leave and buffer, floored at zero, give assignable capacity. Subtract noncancelled estimated work including completed work, excluding the task being evaluated. Preserve negative remaining hours. Logged hours do not change allocations. For overdue tasks, label the original due week and avoid claiming that historical capacity means availability today.

**Past-week rule.** When the due week ends before the current IST Monday, allow historical reporting and a separately labeled current-week availability check. Block AXI proposals and recheck the boundary at confirmation, including Sunday-to-Monday rollover. Explain that the deadline must be updated in the ERP before retrying. Never move dates silently. A task overdue within this week still follows normal eligibility. This restriction applies only to AXI. It leaves existing manual assignment rules unchanged.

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

## 6. Cost control and degraded operation

Measure the configured Groq model's actual limits and usage during authorized tests. Do not assume a fixed tokens-per-minute allowance. Reuse identical validated reads within a turn, terminate repeated calls that make no progress and prefer one aggregated report over per-person calls. Cap examples and trim irrelevant history before dropping essential clarification context. Preserve current call, timeout and context bounds. Stop on a rate-limit response and respect cooldown. No automatic retry storm.

With the provider unavailable, retain the existing limited local lookups, explicit structured proposal and code paths, and independent approval. If a question exceeds that coverage, explain the limitation. Do not guess a multilingual request or route uncertain text into the old natural assignment parser. Track fallback use separately from model success.

## 7. Implementation sequence

| Step | Deliverable | Exit evidence |
|---|---|---|
| 11.0 | Design locked. When authorized, measure the unchanged baseline before coding. | Measured board effort, current chat outcomes and blocked cases |
| 11.1 | Shared search, ranking, named evaluation, time filters and missing reads | Chat and board give consistent eligibility and capacity. Duplicate names trigger clarification. |
| 11.2 | Session state, reference binding and stale-context handling | Ordinals survive reordering. Unknown references, parallel tabs and session boundaries are safe. |
| 11.3 | Model-led multilingual interpretation, tool loop and proposal gate | Real paraphrases work. Negation and hypothetical prompts stay read-only. Provider failure has a clear fallback. |
| 11.4 | Deliver briefing, follow-ups, recommendations, assignment and workload/risk analysis together | R01 → A01 → A03 succeeds with one approval and no form navigation. |
| 11.5 | Run the [layered evaluation](08a_axi_text_evaluation_v1.1.md), existing tests, browser comparisons and build | Publish separate scores, failures, token use, latency and effort. Review before any voice work. |

**Decisions fixed for Phase 11**

1. AXI blocks past-week assignments at preparation and confirmation. Manual ERP rules stay unchanged.
2. Implicit focus expires after 15 minutes of inactivity. Pending proposals have an independent 15-minute expiry from creation.
3. Use compact references such as T1, E1 and P1. Keep authoritative IDs on the server. No UUID comparison experiment is required.
4. AXI remains admin-only. No team-lead permission changes.

The next authorized work starts with baseline measurement, then 11.1 shared services. Set a live text budget before any provider run.

Keep existing structured forms available for rollback. Disable contextual routing and ignore its versioned state if needed. Preserve pending actions, history and audit. Employee creation, bulk decisions, deployment, automated monitoring and autonomous approval remain deferred. Phase 12 voice work requires a separate decision.
