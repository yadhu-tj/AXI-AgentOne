# AXI handover · 17 December 2026

**Phase 11.3 has an offline implementation. Next is the Phase 11.4 workflow walkthrough.** Read [context](PROJECT_CONTEXT.md) and the [locked design](../PROJECT%20.md%20Doc/08_agentic_intelligence_and_workflow_plan_v1.1.md). The design's implementation status predates these changes.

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

## Remaining work

1. **11.3 live verification deferred.** Agree on a text budget before using fictional scenarios. Check actual tool selection, natural language quality and provider limits.
2. **11.4** Exercise briefing → follow-up → candidate comparison → assignment draft → workload/risk review. Compare one-click approval with the board and guided path.
3. **11.5** Follow the [evaluation matrix](../PROJECT%20.md%20Doc/08a_axi_text_evaluation_v1.1.md) with [fictional data](../backend/tests/axi_phase11.sql). Score 40 database, 30 controlled agent and 30 live cases separately. Five initial scenarios were attempted, including a budget-blocked case. The previous session reported 25 live conversations outstanding. No full pass rate exists. Track language failures, latency, tokens and interaction effort. Revisit voice only after separate review.

## Fresh session check

Paste this into a new session opened at the repository root.

> Read AGENTS.md and follow the linked AXI documentation. Inspect Git status, untracked files, history, code, migrations and tests without editing files, starting services or calling providers. Explain the product, trace an assignment from chat to audit, identify which decisions must survive, distinguish implemented features from plans, and list verification gaps. Point out stale documentation and propose the next test with source paths. Wait for my approval before implementation.

Check that the answer identifies the 11.3 offline boundary, preserves explicit approval, recognizes the paused voice work, distinguishes scripted coverage from live evidence and warns about local-only files. A fresh session should derive these answers from the repository alone.
