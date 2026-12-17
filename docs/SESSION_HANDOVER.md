# AXI handover · 18 December 2026

**Phase 11.4 passed offline workflows. Next is Phase 11.5 evaluation.** Read [context](PROJECT_CONTEXT.md) and the [locked design](../PROJECT%20.md%20Doc/08_agentic_intelligence_and_workflow_plan_v1.1.md). The design's implementation status predates these changes.

## Linux cloud handoff · 18 December 2026

Use the Phase 11.4 checkpoint on `working` (parent `92d0f50`) or a branch containing it. Verify that `backend/scripts/cloud-test.sh` and `test_phase114_connected_workflows` exist. Earlier Windows paths below are historical. The ignored environments, database, credentials and installed Chrome are unnecessary.

1. During setup with package downloads enabled, select Python 3.12 with venv support. Run `bash backend/scripts/cloud-setup.sh` from the repository root. On Debian/Ubuntu this uses installed PostgreSQL server binaries or installs them with apt as root or via sudo. Use PostgreSQL 18 for CI parity. For optional browser work select Node 24 and append `--frontend` to the setup command.
2. In the task run `bash backend/scripts/cloud-test.sh`. This checks Ruff, creates a temporary loopback PostgreSQL cluster with separate roles, migrates, checks schema drift, runs pytest and removes the cluster. Use a clean checkout without backend/.env. No Docker, shared database or API keys. Pass pytest options such as `-k phase114` for focused runs. Report skips separately. The scripts were syntax checked on Windows. Their Linux execution still needs verification.
3. Optional frontend checks run from frontend with `npm test`, `npm run build` and `npm run test:browser`. Browser tests use mocked responses. Keep network access to providers disabled.

### First task for Phase 11.5

Read AGENTS.md and the [v1.1 matrix](../PROJECT%20.md%20Doc/08a_axi_text_evaluation_v1.1.md). Verify the checkpoint and establish the test baseline. Map all 40 DB and 30 controlled agent cases to executable evidence. Implement missing offline cases using fictional fixtures, including each required variant. Score each parent once. Record failures, skips and untested claims separately. The 82 regression tests are not the 70 matrix cases. Leave the 30 live cases unscored for this run. No live providers, voice, real data or automatic approvals. Preserve the explicit Confirm boundary. Update this handover and summarize the results. Leave main and PR creation to the owner.

## Local checkpoint and dependencies

The 17 December 2026 release on `working` builds on GitHub revision `8ad923a`. The pre-11.2 checkpoint `b13c135` is local only. This update includes [memory.py](../backend/app/modules/axi/memory.py), [memory tests](../backend/tests/test_axi_memory.py), shared reads, the v1.1 plans and migration 003. Apply migrations before starting the API on a fresh checkout.

Local verification used the ignored Python 3.12 environment under `.local/venv312`, PostgreSQL 18 on port 55432 with a fresh disposable database and separate runtime and migration roles, and installed Chrome on Windows. The local wrapper `.local/tests112.ps1` is machine-specific. Follow [README verification](../README.md#verification) elsewhere. Never seed the everyday database. Keep live voice off and agree on a budget before live text tests.

## Phase 11.2 results

Session workflow state now uses the existing JSONB column. The turn transaction binds displayed IDs to the user, chat, sequence and observation time. Direct task and project lists preserve rendered order. A verified proposal records its task and employee. Follow-up task lookups refresh current data. Unknown versions, expired focus, cross-session references and stale responses cannot restore focus. The text client sends the viewed sequence and preserves the draft on conflict. Approval, retry and audit paths remain independent.

Verification on 17 December used no live providers. Before edits 57 backend tests passed. After edits 63 backend tests passed on disposable PostgreSQL, Alembic detected no pending changes and Ruff checks passed. Two frontend unit tests and 14 mocked Playwright cases passed. Vite built with lucide-react directive warnings. Playwright finished after stopping its lingering temporary Vite process on port 3092. Live speech, live text evaluation and the separate seeded demo walkthrough were skipped.

## Phase 11.3 offline work · 17 December 2026

Local changes on `working` from `281e5f1` add the [native tools](../backend/app/modules/axi/native.py), multilingual instructions, scoped lookups and contextual proposals. The server replays saved drafts by session, actor, request ID and original text. Ordinary text goes to the provider first. Limited English reads, code commands, structured drafts and independent confirmation remain available without it. The old English assignment parser was removed. No new migrations or dependencies.

Verification used the same local environment and a new disposable PostgreSQL database. All 76 backend tests passed. Alembic found no pending changes. Ruff lint and formatting passed. No frontend or browser rerun, live text, live speech or seeded workspace walkthrough. Voice stays paused.

**Evidence limits.** Scripted calls test the adapter, ambiguity handling, fallback, a hypothetical followed by a draft, retry and approval. They cannot prove live intent recognition, language quality or factual consistency. The numeral check only compares explicit numbers with returned evidence. A model could still choose a wrong valid target or request an unwanted proposal. Treat any draft call for negation or hypotheticals as a release blocker during evaluation. The 76 tests are separate from the 100 evaluation cases.

## Phase 11.4 offline walkthrough · 17 December 2026

Local changes from `working` at `92d0f50` use the existing ignored Python environment, PostgreSQL wrapper and Chrome described above. No migration or new dependency. The [connected tests](../backend/tests/test_axi.py) shift fictional records to Wednesday of the current IST week in a disposable database. Both the direct and interrupted routes use scripted tools with the default four provider turns and twelve calls per minute. The test clock advances by 61 seconds between budget windows. Local attempts have a separate limit of 30 per minute.

The briefing supplies ordered task examples. The second task was unassigned. Asha Menon was the only eligible member with 26 projected hours remaining. Team workload and organization totals preserved the selection. The proposal left the board untouched until one Confirm produced an assignment, history and audit. Project risks then showed two open unassigned tasks and identified Publish billing notes beyond the deadline.

Verification passed 82 backend tests, Alembic check, Ruff lint and formatting, two frontend unit tests and 17 mocked Playwright tests. The build passed with module directive warnings. The [browser comparison](../frontend/tests/workspace.spec.js) used a fresh signed-in overview at 390 × 844 for each path. Final run to displayed ownership follows.

| Path | Other clicks | Approval clicks | Dropdown selections | Enter sends | Elapsed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Board | 4 | 0 | 1 | 0 | 248 ms |
| Guided | 4 | 1 | 3 | 0 | 396 ms |
| Chat | 3 | 1 | 0 | 3 | 458 ms |

All routes had zero corrections. Board used one navigation. Guided and chat opened AXI and returned to Projects for verification. Automated input excludes human typing and native dropdown clicks. Timing includes mocked HTTP responses. The browser and database scenarios ran separately. These numbers do not establish a speed advantage. Live text, live speech and the seeded demo were skipped. Existing speech tests used mocks only.

## Remaining work

1. Keep voice paused. Agree on a live text budget before any provider evaluation. Check unscripted language, stale references, ambiguous choices, negation and hypothetical prompts.
2. **11.5** Follow the [evaluation matrix](../PROJECT%20.md%20Doc/08a_axi_text_evaluation_v1.1.md) with [fictional data](../backend/tests/axi_phase11.sql). Score 40 database, 30 controlled agent and 30 live cases separately. Five initial scenarios were attempted, including a budget-blocked case. The previous session reported 25 live conversations outstanding. No full pass rate exists. Track language failures, latency, tokens and interaction effort. Revisit voice only after separate review.

## Fresh session check

Paste this into a new session opened at the repository root.

> Read AGENTS.md and follow the linked AXI documentation. Inspect Git status, untracked files, history, code, migrations and tests without editing files, starting services or calling providers. Explain the product, trace an assignment from chat to audit, identify which decisions must survive, distinguish implemented features from plans, and list verification gaps. Point out stale documentation and propose the next test with source paths. Wait for my approval before implementation.

Check that the answer identifies the 11.4 offline boundary, preserves explicit approval, recognizes the paused voice work, distinguishes scripted coverage from live evidence and warns about local-only files. A fresh session should derive these answers from the repository alone.
