# AXI handover · 18 December 2026

**Phase 11.5 passed both offline gates after the Q07 and B10 fixes.** Read [context](PROJECT_CONTEXT.md) and the [locked design](../PROJECT%20.md%20Doc/08_agentic_intelligence_and_workflow_plan_v1.1.md). The design's implementation status predates these changes.

## Phase 11.5 draft follow-up

Local changes on `phase-11.5-offline` in the attached worktree build on `066e7fb`. The isolated Windows PostgreSQL run passed all 186 backend tests, including 11 new scripted regression cases. Alembic reported no pending operations, Ruff lint and formatting passed, and the temporary PostgreSQL server stopped after the run. The test run used Python 3.12 and the ignored Windows PostgreSQL wrapper from the original checkout. No migration or dependency changes. Browser, live text and speech runs were skipped.

The server now requires a later choice when a provider tries to draft from a newly generated multi-person shortlist. An intervening lookup cannot erase that requirement. A bounded choice check covers examples such as “രണ്ടാമത്തെ ആളിന് കൊടുക്കൂ” and “Neelinu assign cheytho.” Ambiguous pronouns, unsupported phrases and mismatched handles request clarification in the tested cases. Confirmation remains independent. The scripted tests exercise the guard with supplied calls. Broader Malayalam and Manglish interpretation still requires the budgeted live evaluation. Review the local diff before publishing it.

## Groq text pilot on d0fe8ae

The user approved up to 12 requests on the configured free-tier key. Ran against the fictional Phase 11.5 fixtures in disposable PostgreSQL with voice disabled. Used 12 requests, including HTTP 429 on the final request. Stopped immediately. The first six requests returned three correct proposals, though the pilot harness incorrectly counted its offline setup as live fallback and skipped its database assertions. Corrected that counter and used the remaining six requests. English and Malayalam proposals then passed checks for one pending action, unchanged ownership and membership, and no assignment history. Manglish produced the intended draft on the first run and was rate-limited on the verification run. No proposals were confirmed.

Q09 made no draft and passed the database checks, but its Malayalam reply asked whom to assign the task to after being told to avoid assigning it to Asha. Q08 searched for a person named Ashakku rather than evaluating Asha. It made no draft and failed the routing check. The shortlist was prepared offline for the selection probes, so these are targeted tests and do not score the full Phase 11.5 scripts. Fix and test the failed language behaviors before expanding live coverage. Seek a fresh budget for any further requests.

## English-only Groq pilot on d0fe8ae

The user deferred Malayalam and Manglish and approved a fresh 12-request free-tier budget. Used all 12, including HTTP 429 on the last request, then stopped. Voice was disabled and all records were fictional in disposable PostgreSQL. No English draft or confirmation was reached in this pilot.

The casual briefing asked which employee to report on. A more specific organization-wide briefing selected the daily tool and rendered the correct examples, but AXI replaced the generated summary with its unverified-figures fallback. The ordinal follow-up found the correct unassigned task and leaked the T2 handle. The recommendation selected Asha with verified candidate evidence, but described the result as an assignment instruction. Groq rate-limited the explicit draft turn. Negation caused no write or draft call but asked whom to assign the task to. The hypothetical used named evaluation correctly and made no draft, but the figures fallback hid the answer.

Keep the next iteration English-only. Start with offline regression coverage for casual daily briefing, boundary-safe negation wording, phrasing grounded in verified evidence, and hiding internal handles. Confirm and verify the board in a fresh approved live budget after the offline changes. Do not credit the incomplete chain as a pass.

## English reply improvements after the Groq pilot

Local changes on `phase-11.5-offline` build on `d0fe8ae`. Common general briefing requests and direct English assignment negation now have narrow local routes. The briefing reads current organization data and saves its display order. Negation leaves assignments unchanged and does not call the text provider. Native daily reports and single candidate evaluations can render their verified counts, eligibility and capacity directly. Model replies resolve internal handles to verified names or ask for clarification when a handle is unknown. The generic figures guard still applies to other generated replies.

All 192 backend tests passed using Python 3.12 and disposable PostgreSQL, including six new regression cases. The scripted English chain covered briefing, ordinal follow-up, grounded recommendation, explicit draft and confirmation. It checked board ownership, assignment history and audit records. Ruff and Alembic checks passed. The temporary server stopped. No live calls or browser rerun. Voice stayed off.

Use a fresh approved text budget for the next live evaluation. Track which turns were answered locally and compare model-dependent steps with identical prompts and data before changing the model. Score the action and evidence before conversational quality.

## English Groq rerun after the reply improvements

Tested the local reply improvements with GPT-OSS 20B on fictional data in disposable PostgreSQL. Groq returned HTTP 429 on request 9 of 12 and the run stopped. The eight completed responses reported 11,632 prompt tokens and 705 completion tokens. Voice stayed off. The local briefing and direct assignment negation used zero provider requests. The named hypothetical selected the right tools and returned a grounded fit assessment with 26 hours left and no draft.

The first ordinal owner question identified the task but asked permission to look it up. A fresh chat with the same prompt used the read tool and accurately reported the task’s full title and unassigned state. On the retry, the recommendation turn called employee search and a report before the rate limit. The live draft, Confirm and board steps were not reached. No unexpected draft calls or assignment changes occurred. Offline coverage through confirmation remains in place.

Keep the current model for development. For the next budgeted comparison, judge the same model-dependent English prompts on first-attempt tool selection, unnecessary clarification, verified facts and reply quality. Score rate limits separately from interpretation. Use identical fictional data and stop conditions on both models.

## Matched English comparison of GPT-OSS 20B and 120B

Used 10 Groq requests with fictional records in disposable PostgreSQL. Voice was off. No rate limit, draft call or assignment change. Both models received the same current AXI instructions, task evidence and English user prompts. Each took one ordinal ownership probe and two candidate recommendation probes. No rephrasing within a probe. The ownership context came from the local briefing. The recommendation context was seeded with the same verified owner lookup for both models.

Both models used the correct first tool and target in two of three probes. Both found the second task. 20B answered the owner question in English and duplicated the task title. 120B answered in Malayalam and described the owner as null. Each model evaluated the correct task in one recommendation probe and asked for a candidate in the other. 120B asked in Malayalam. Both successful recommendations rendered the same verified explanation for Asha Menon and 26 hours remaining after the work. The model's raw text was not the displayed recommendation.

Keep 20B for now. The sample did not show a first-tool reliability gain from 120B. The visible English response passed two of three probes for 20B and one of three for 120B. Test an English-only prompt and ensure the clear recommendation request reliably invokes candidate evaluation before comparing models again.

## Direct English recommendations

Clear recommendation questions about the focused task or a verified list position now use the existing candidate evaluation directly. They return the grounded ranked answer without a provider call. Missing, ambiguous or expired focus asks for the task. The evaluator checks current task state, and tied candidates stay unselected. A recommendation is read-only. A later draft and independent Confirm still apply.

The full offline backend suite passed all 202 tests on disposable PostgreSQL. Ten added cases cover first-attempt requests, verified ordinals, expired and ambiguous focus, an ineligible task, and an unselected tie. The scripted briefing-to-board test now uses the direct recommendation path and verifies board, history and audit after Confirm. Ruff and the migration check passed. The existing tests for the model-driven path still exercise native tool execution with equivalent wording outside the local route. Voice was off. No live calls or model configuration changes.

The next English release check is a complete live conversation through draft and Confirm using fictional data. Track the remaining model-dependent lookups, first-attempt decisions and time to verified board ownership. The local recommendation should consume no Groq quota.

## English live workflow with direct recommendations

The targeted GPT-OSS 20B pilot used eight of twelve requests and stopped after completing the chain. Voice was off. No rate limit or unexpected draft. The first ownership answer was in Malayalam despite a correct task lookup. The chain check initially stopped on reply quality. The retry recorded reply quality separately and required the verified task and owner before continuing. The same lookup again returned Malayalam, even though its tool and task were correct on the first attempt.

The completed chain used three provider requests. Daily briefing and candidate evaluation ran locally. The recommendation selected Asha Menon with 26 hours projected remaining. The explicit request created one pending proposal, with ownership, membership and history unchanged. One Confirm assigned the fictional task to Asha. Verified the board, assignment history and audit in disposable PostgreSQL. The negative instruction ran locally, and the named hypothetical used live evaluation and returned verified suitability without drafting. The temporary server stopped after the run.

Keep GPT-OSS 20B. The assignment workflow passed, and the English ownership reply still needs grounded wording. Address that reply using verified task and owner data before treating the English experience as ready.

## English ownership replies and fixture coverage

Clear questions about current ownership use the task and assignee lookup directly. AXI answers in English with the stored title and current owner, or says the task is unassigned. Title ambiguity asks for a task code. List positions still identify the displayed tasks after reorder, and current ownership questions consume no provider requests. Existing broader model routing and confirmation remain available.

All 206 backend tests passed on disposable PostgreSQL. Ruff and the migration check passed. No live provider or browser run. Voice was disabled and GPT-OSS 20B remained configured. The offline briefing-to-board workflow now verifies that the owner reply bypasses the provider.

The Phase 11.5 matrix and prior live pilots repeatedly use the Billing Platform data. Other backend suites already cover independent project, reporting and capacity records. Three new ownership variants use the separate pending-actions fixture with different names and titles, changed ownership after reorder, a duplicate title and lookup by code. This checks that ownership follows stored records and verified context. It does not measure how well the overall workflow handles unfamiliar phrasing. For the next generalization check, use unseen English prompts and new fictional projects with different candidate outcomes. Keep action accuracy, wording and interaction effort separate.

## Linux cloud handoff · 18 December 2026

Use the Phase 11.4 checkpoint on `working` (parent `92d0f50`) or a branch containing it. Verify that `backend/scripts/cloud-test.sh` and `test_phase114_connected_workflows` exist. Earlier Windows paths below are historical. The ignored environments, database, credentials and installed Chrome are unnecessary.

1. During setup with package downloads enabled, select Python 3.12 with venv support. Run `bash backend/scripts/cloud-setup.sh` from the repository root. On Debian/Ubuntu this uses installed PostgreSQL server binaries or installs them with apt as root or via sudo. Use PostgreSQL 18 for CI parity. For optional browser work select Node 24 and append `--frontend` to the setup command.
2. In the task run `bash backend/scripts/cloud-test.sh`. This checks Ruff, creates a temporary loopback PostgreSQL cluster with separate roles, migrates, checks schema drift, runs pytest and removes the cluster. Use a clean checkout without backend/.env. No Docker, shared database or API keys. Pass pytest options such as `-k phase114` for focused runs. Report skips separately. The scripts were syntax checked on Windows. Their Linux execution still needs verification.
3. Optional frontend checks run from frontend with `npm test`, `npm run build` and `npm run test:browser`. Browser tests use mocked responses. Keep network access to providers disabled.

### Phase 11.5 offline results · 18 December 2026

The [scorecard and linked tests](PHASE_11_5.md) cover all 70 offline cases on `phase-11.5-offline`. At `d4afaf1`, provider guesses could create unsolicited proposals and local briefings returned 503. AXI now checks selection against the original candidate list and serves a two-sentence local briefing with ordered references. Unrecognized selections prompt clarification. Explicit confirmation remains required.

The rerun used Python 3.12 and isolated Compose PostgreSQL 18. All 93 variants passed across 40 database and 30 controlled agent cases. All 175 backend tests and Ruff checks passed. FastAPI emitted a telemetry deprecation warning. All 30 live cases remain unscored. The previous frontend run with Node 24 and system Chromium passed two unit tests, 18 mocked browser checks and the build.

## Local checkpoint and dependencies

The 17 December 2026 release on `working` builds on GitHub revision `8ad923a`. The pre-11.2 checkpoint `b13c135` is local only. This update includes [memory.py](../backend/app/modules/axi/memory.py), [memory tests](../backend/tests/test_axi_memory.py), shared reads, the v1.1 plans and migration 003. Apply migrations before starting the API on a fresh checkout.

Local verification used the ignored Python 3.12 environment under `.local/venv312`, PostgreSQL 18 on port 55432 with a fresh disposable database and separate runtime and migration roles, and installed Chrome on Windows. The local wrapper `.local/tests112.ps1` is machine-specific. Follow [README verification](../README.md#verification) elsewhere. Never seed the everyday database. Keep live voice off and agree on a budget before live text tests.

## Phase 11.2 results

Session workflow state now uses the existing JSONB column. The turn transaction binds displayed IDs to the user, chat, sequence and observation time. Direct task and project lists preserve rendered order. A verified proposal records its task and employee. Follow-up task lookups refresh current data. Unknown versions, expired focus, cross-session references and stale responses cannot restore focus. The text client sends the viewed sequence and preserves the draft on conflict. Approval, retry and audit paths remain independent.

Verification on 17 December used no live providers. Before edits 57 backend tests passed. After edits 63 backend tests passed on disposable PostgreSQL, Alembic detected no pending changes and All 175 backend tests and Ruff checks passed. FastAPI emitted a telemetry deprecation warning. Two frontend unit tests and 14 mocked Playwright cases passed. Vite built with lucide-react directive warnings. Playwright finished after stopping its lingering temporary Vite process on port 3092. Live speech, live text evaluation and the separate seeded demo walkthrough were skipped.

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
2. Review regional wording and agree on a budget for the live matrix. Start with R01, Q08, Q09, A01 and A14 on fictional data. Leave main and PR creation to the owner.

## Fresh session check

Paste this into a new session opened at the repository root.

> Read AGENTS.md and follow the linked AXI documentation. Inspect Git status, untracked files, history, code, migrations and tests without editing files, starting services or calling providers. Explain the product, trace an assignment from chat to audit, identify which decisions must survive, distinguish implemented features from plans, and list verification gaps. Point out stale documentation and propose the next test with source paths. Wait for my approval before implementation.

Check that the answer identifies the 11.5 offline results and Q07 fix, preserves explicit approval, recognizes the paused voice work, distinguishes scripted coverage from live evidence and warns about local-only files. A fresh session should derive these answers from the repository alone.
