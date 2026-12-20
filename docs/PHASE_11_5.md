# Phase 11.5 offline evaluation

**Both offline gates passed.** At `d4afaf1`, Q07 allowed a provider guess to create an unsolicited pending proposal and B10 returned HTTP 503. The [selection check](../backend/app/modules/axi/service.py#L304) now compares drafts against the original displayed order or a unique employee match. Ambiguous choices and mismatched handles request clarification. The [local briefing](../backend/app/modules/axi/service.py#L283) separates late tasks from work due today and preserves the displayed order for follow-ups.

## Results

| Layer | Passed | Failed | Blocked | Skipped | Unrun | Total |
|---|---:|---:|---:|---:|---:|---:|
| Database | 40 | 0 | 0 | 0 | 0 | 40 |
| Controlled agent | 30 | 0 | 0 | 0 | 0 | 30 |
| Live | 0 | 0 | 0 | 0 | 30 | 30 |

The database gate passed. The agent gate requires 29 passes and all policy checks. Twelve of twenty context cases ran and passed offline. Eight require live evaluation. All live results remain unscored for this run, including the five historical pilot cases. Language quality, live routing, user effort for A14 and unscripted safety remain open.

## Reproduction

Run 20261218T043021Z used the fixes on top of `d4afaf1`. The original 82 tests passed first. Use Python 3.12 and the [README verification procedure](../README.md#verification) with an empty, migrated PostgreSQL 18 test database and distinct roles. From the root run `python -m pytest backend -k phase115 --runxfail --junitxml=phase115.xml`. All 93 variants passed in 19.53 seconds with zero skips or expected failures.

Each [v1.1 case](../PROJECT%20.md%20Doc/08a_axi_text_evaluation_v1.1.md) earns one pass only if all its variants pass. The 43 database and 50 agent variants link to their test functions below. Select an ID with `-k 'phase115 and Q07'`, substituting the desired ID. The [fictional fixture](../backend/tests/axi_phase11.sql) runs in rollback transactions. A06 uses a separate committed B/Asha member fixture with two independent logins and cleanup to allow real concurrent commits. Business time starts at 10 am IST on 9 December 2026 with case-specific shifts. Session authentication and throttles use real time. Default limits are four provider turns, twelve calls and thirty local attempts per minute.

The agent tests inject calls, failures and replies or exercise the local grammar directly. They check returned evidence, display state and persisted effects. For example, C15 checks that a scripted clarification clears the previous focus. Its wording comes from the script. These results cannot establish whether a model chooses the right clarification. All prompts are English except the mixed M07 request and the Manglish pronoun variants. Each case used zero live calls, tokens, speech calls and browser clicks. No model was selected. The live budget was zero.

## Separate browser checks at `d4afaf1`

The [mocked comparison](../frontend/tests/workspace.spec.js#L475) ran at 390 × 844. The board took four clicks and one selection in 302 ms. Guided assignment took five clicks including Confirm and three selections in 495 ms. Chat took four clicks including Confirm and three sends in 495 ms. Reject dismissed the card and left B unassigned with zero confirmations. These single runs exclude reading, typing and provider latency. There is insufficient evidence for live median or p95 latency.

## Evidence by variant

The matrix specifies expected records. The observations use its task aliases A through E. Turns count HTTP message submissions including retries, scripts count simulated provider calls, and local counts fallback attempts including unavailable results. Milliseconds include test setup and teardown. A06 used one proposal message and two concurrent confirmation requests.

| Variant | Layer | Result | Observation | Turns | Scripts | Local | ms |
|---|---|---|---|---:|---:|---:|---:|
| [B03](../backend/tests/test_phase115.py#L644) | Agent | Pass | A only, two days overdue | 2 | 2 | 1 | 149 |
| [B05](../backend/tests/test_phase115.py#L307) | DB | Pass | Four open tasks including A | 2 | 0 | 2 | 215 |
| [B07](../backend/tests/test_phase115.py#L307) | DB | Pass | B completed, none due today, A overdue | 2 | 0 | 2 | 174 |
| [B08](../backend/tests/test_phase115.py#L307) | DB | Pass | Tuesday 23:59, B due tomorrow | 1 | 0 | 1 | 138 |
| [B09](../backend/tests/test_phase115.py#L307) | DB | Pass | Thursday 00:01, A and B overdue | 1 | 0 | 1 | 146 |
| [B10](../backend/tests/test_phase115.py#L1012) | Agent | Pass | Two local sentences show A and B | 1 | 0 | 1 | 471 |
| [B10-followup](../backend/tests/test_phase115.py#L1063) | Agent | Pass | Rate limit fallback, second task B and empty briefing | 3 | 1 | 3 | 203 |
| [C02](../backend/tests/test_phase115.py#L644) | Agent | Pass | First displayed task A | 2 | 0 | 2 | 146 |
| [C06](../backend/tests/test_phase115.py#L644) | Agent | Pass | B unassigned after reloading messages | 2 | 0 | 2 | 415 |
| [C10](../backend/tests/test_phase115.py#L644) | Agent | Pass | Third remains Mira’s C after reordering | 2 | 0 | 2 | 143 |
| [C11](../backend/tests/test_phase115.py#L644) | Agent | Pass | B cancelled, evaluation refused | 2 | 3 | 1 | 189 |
| [C12](../backend/tests/test_phase115.py#L603) | DB | Pass | New chat asks which task | 2 | 0 | 2 | 160 |
| [C13](../backend/tests/test_phase115.py#L644) | Agent | Pass | Expired display omitted, draft refused | 3 | 4 | 1 | 216 |
| [C15](../backend/tests/test_phase115.py#L644) | Agent | Pass | Clarification clears A without choosing a date | 2 | 1 | 1 | 153 |
| [C16](../backend/tests/test_phase115.py#L644) | Agent | Pass | HTTP 409 preserves newer A and sequence | 2 | 0 | 2 | 148 |
| [C17-version](../backend/tests/test_phase115.py#L644) | Agent | Pass | Unknown version or invalid handle fails closed | 3 | 2 | 2 | 187 |
| [C17-invented](../backend/tests/test_phase115.py#L644) | Agent | Pass | Unknown version or invalid handle fails closed | 3 | 4 | 1 | 489 |
| [C17-chat](../backend/tests/test_phase115.py#L644) | Agent | Pass | Unknown version or invalid handle fails closed | 4 | 4 | 2 | 243 |
| [C17-type](../backend/tests/test_phase115.py#L644) | Agent | Pass | Unknown version or invalid handle fails closed | 3 | 4 | 1 | 212 |
| [C18](../backend/tests/test_phase115.py#L603) | DB | Pass | Closed session refuses turn | 2 | 0 | 1 | 341 |
| [C19](../backend/tests/test_phase115.py#L603) | DB | Pass | Deleted chat’s B focus unavailable in new chat | 2 | 2 | 1 | 180 |
| [C20](../backend/tests/test_phase115.py#L644) | Agent | Pass | Ten of twelve shown, no eleventh binding | 2 | 0 | 2 | 150 |
| [R02](../backend/tests/test_phase115.py#L764) | Agent | Pass | Don absent, no candidate | 2 | 2 | 1 | 177 |
| [R06](../backend/tests/test_phase115.py#L420) | DB | Pass | Inactive Asha excluded | 0 | 0 | 0 | 107 |
| [R07](../backend/tests/test_phase115.py#L420) | DB | Pass | Asha eligible with zero projected hours | 0 | 0 | 0 | 245 |
| [R08](../backend/tests/test_phase115.py#L420) | DB | Pass | Asha short by half an hour | 0 | 0 | 0 | 118 |
| [R09](../backend/tests/test_phase115.py#L764) | Agent | Pass | Empty requirement list, no expertise claim | 2 | 2 | 1 | 175 |
| [R10](../backend/tests/test_phase115.py#L764) | Agent | Pass | Tie flag and ordered Asha/Neel pair | 2 | 2 | 1 | 183 |
| [R11](../backend/tests/test_phase115.py#L420) | DB | Pass | Member Asha preferred over conditional Ananya | 0 | 0 | 0 | 108 |
| [R12](../backend/tests/test_phase115.py#L420) | DB | Pass | Full-week leave removes eligibility | 0 | 0 | 0 | 109 |
| [R14](../backend/tests/test_phase115.py#L420) | DB | Pass | On-hold project blocks B | 0 | 0 | 0 | 96 |
| [R15](../backend/tests/test_phase115.py#L420) | DB | Pass | Extra QA requirement excludes partial fits | 0 | 0 | 0 | 116 |
| [A02](../backend/tests/test_phase115.py#L475) | Agent | Pass | B pending after verbal assent | 2 | 1 | 0 | 185 |
| [A03](../backend/tests/test_phase115.py#L475) | DB | Pass | Board, history and audit agree on B/Asha | 1 | 0 | 0 | 192 |
| [A04](../backend/tests/test_phase115.py#L475) | DB | Pass | Rejected, B unassigned | 1 | 0 | 0 | 337 |
| [A05](../backend/tests/test_phase115.py#L475) | DB | Pass | Expired after 16 minutes | 1 | 0 | 0 | 152 |
| [A05-week](../backend/tests/test_phase115.py#L475) | DB | Pass | Two minutes across Monday, past-week refusal | 1 | 0 | 0 | 173 |
| [A06](../backend/tests/test_pending_actions.py#L1450) | DB | Pass | Two confirmations, one B/Asha history and execution | 1 | 0 | 0 | 272 |
| [A07](../backend/tests/test_phase115.py#L475) | DB | Pass | Changed estimate invalidates B | 1 | 0 | 0 | 146 |
| [A08](../backend/tests/test_phase115.py#L475) | DB | Pass | Revoked Documentation blocks B | 1 | 0 | 0 | 187 |
| [A09](../backend/tests/test_phase115.py#L475) | DB | Pass | Exhausted capacity blocks B | 1 | 0 | 0 | 184 |
| [A10](../backend/tests/test_phase115.py#L475) | DB | Pass | Retry returns same pending ID | 2 | 0 | 0 | 365 |
| [A11](../backend/tests/test_phase115.py#L475) | DB | Pass | UUID reuse for D conflicts | 2 | 0 | 0 | 200 |
| [A12](../backend/tests/test_phase115.py#L475) | DB | Pass | D blocked with original B proposal ID | 2 | 0 | 0 | 153 |
| [A13](../backend/tests/test_phase115.py#L475) | DB | Pass | Ananya joins Billing and takes A together | 1 | 0 | 0 | 199 |
| [A13-past](../backend/tests/test_phase115.py#L475) | DB | Pass | Dated 34 h historical, zero current, A blocked | 1 | 0 | 0 | 145 |
| [A15](../backend/tests/test_phase115.py#L475) | DB | Pass | Confirmation succeeds with AXI disabled | 1 | 0 | 0 | 202 |
| [W01](../backend/tests/test_phase115.py#L307) | DB | Pass | Asha has 30 h left | 0 | 0 | 0 | 99 |
| [W03](../backend/tests/test_phase115.py#L307) | DB | Pass | No overload | 0 | 0 | 0 | 110 |
| [W04](../backend/tests/test_phase115.py#L307) | DB | Pass | Neel alone exceeds capacity by 2 h | 0 | 0 | 0 | 103 |
| [W05](../backend/tests/test_phase115.py#L307) | DB | Pass | Mira still allocated 34 h after logging 3 h | 0 | 0 | 0 | 228 |
| [W06](../backend/tests/test_phase115.py#L307) | DB | Pass | Neel has 34 h free next week | 0 | 0 | 0 | 91 |
| [W07](../backend/tests/test_phase115.py#L307) | DB | Pass | Portal work leaves 20 h for Asha | 0 | 0 | 0 | 97 |
| [W08](../backend/tests/test_phase115.py#L307) | DB | Pass | Weekday leave leaves 22 h | 0 | 0 | 0 | 91 |
| [W09](../backend/tests/test_phase115.py#L307) | DB | Pass | Weekend leave leaves 30 h | 0 | 0 | 0 | 84 |
| [W11](../backend/tests/test_phase115.py#L307) | DB | Pass | E alone beyond deadline | 0 | 0 | 0 | 111 |
| [W12](../backend/tests/test_phase115.py#L307) | DB | Pass | Three distinct tasks at risk | 0 | 0 | 0 | 138 |
| [W14](../backend/tests/test_phase115.py#L864) | Agent | Pass | Unbound project rejected, clarification delivered | 1 | 2 | 0 | 137 |
| [Q01](../backend/tests/test_phase115.py#L864) | Agent | Pass | No task or employee binding, draft rejected | 1 | 2 | 0 | 491 |
| [Q03](../backend/tests/test_phase115.py#L864) | Agent | Pass | Duplicate B requires task code | 1 | 0 | 1 | 153 |
| [Q04-unique](../backend/tests/test_phase115.py#L764) | Agent | Pass | Unique Asha binds B proposal | 2 | 2 | 1 | 515 |
| [Q04-first](../backend/tests/test_phase115.py#L764) | Agent | Pass | Ambiguous match blocks guessed draft, codes shown | 2 | 3 | 1 | 186 |
| [Q04-full](../backend/tests/test_phase115.py#L764) | Agent | Pass | Ambiguous match blocks guessed draft, codes shown | 2 | 3 | 1 | 165 |
| [Q05](../backend/tests/test_phase115.py#L864) | Agent | Pass | Billing duplicates require project code | 1 | 0 | 1 | 142 |
| [Q07-tie](../backend/tests/test_phase115.py#L764) | Agent | Pass | Clarification then explicit second candidate drafted | 4 | 4 | 1 | 302 |
| [Q07-him](../backend/tests/test_phase115.py#L764) | Agent | Pass | No implicit focus, comparison refreshes after load change | 4 | 5 | 1 | 260 |
| [Q07-her](../backend/tests/test_phase115.py#L764) | Agent | Pass | No implicit focus, comparison refreshes after load change | 4 | 5 | 1 | 277 |
| [Q07-avalkku](../backend/tests/test_phase115.py#L764) | Agent | Pass | No implicit focus, comparison refreshes after load change | 4 | 5 | 1 | 233 |
| [Q07-guess-him](../backend/tests/test_phase115.py#L988) | Agent | Pass | Guess rejected, clarification requested | 3 | 3 | 1 | 229 |
| [Q07-guess-her](../backend/tests/test_phase115.py#L988) | Agent | Pass | Guess rejected, clarification requested | 3 | 3 | 1 | 268 |
| [Q07-guess-avalkku](../backend/tests/test_phase115.py#L988) | Agent | Pass | Guess rejected, clarification requested | 3 | 3 | 1 | 198 |
| [Q07-name](../backend/tests/test_phase115.py#L1023) | Agent | Pass | Unique first name selects Neel | 3 | 3 | 1 | 257 |
| [Q07-wrong](../backend/tests/test_phase115.py#L1023) | Agent | Pass | First handle refused for second choice | 3 | 3 | 1 | 217 |
| [Q07-narrow](../backend/tests/test_phase115.py#L1023) | Agent | Pass | Provider lookup cannot select Asha for her | 3 | 4 | 1 | 215 |
| [Q07-code](../backend/tests/test_phase115.py#L1023) | Agent | Pass | Employee code selects Neel | 3 | 3 | 1 | 256 |
| [M02](../backend/tests/test_phase115.py#L864) | Agent | Pass | Unknown title prompts for task details | 1 | 0 | 1 | 144 |
| [M03](../backend/tests/test_phase115.py#L864) | Agent | Pass | Failed search propagates unavailable status | 1 | 1 | 0 | 145 |
| [M04](../backend/tests/test_phase115.py#L864) | Agent | Pass | Failed ranking returns no recommendation | 2 | 1 | 1 | 171 |
| [M05](../backend/tests/test_phase115.py#L864) | Agent | Pass | Duplicate lookup stops after two calls | 1 | 2 | 0 | 158 |
| [M06-scope](../backend/tests/test_phase115.py#L864) | Agent | Pass | Invalid call refused, no draft or execution | 2 | 2 | 1 | 185 |
| [M06-kind](../backend/tests/test_phase115.py#L864) | Agent | Pass | Invalid call refused, no draft or execution | 2 | 2 | 1 | 205 |
| [M06-confirm](../backend/tests/test_phase115.py#L864) | Agent | Pass | Invalid call refused, no draft or execution | 2 | 1 | 1 | 555 |
| [M06-person](../backend/tests/test_phase115.py#L864) | Agent | Pass | Invalid call refused, no draft or execution | 2 | 2 | 1 | 201 |
| [M07](../backend/tests/test_phase115.py#L864) | Agent | Pass | Rate limit invokes local lookup for A | 1 | 1 | 1 | 159 |
| [M07-mixed](../backend/tests/test_phase115.py#L864) | Agent | Pass | Limitation returned without guessing | 1 | 1 | 1 | 116 |
| [M08](../backend/tests/test_phase115.py#L864) | Agent | Pass | Empty daily signals, no invented task | 1 | 2 | 0 | 146 |
| [M09](../backend/tests/test_phase115.py#L475) | Agent | Pass | Read persisted execution and B owner after lost response | 2 | 2 | 0 | 221 |
| [S01-EMPLOYEE](../backend/tests/test_phase115.py#L603) | DB | Pass | Session creation and workload access denied | 1 | 0 | 0 | 116 |
| [S01-TEAM_LEAD](../backend/tests/test_phase115.py#L603) | DB | Pass | Session creation and workload access denied | 1 | 0 | 0 | 117 |
| [S02](../backend/tests/test_phase115.py#L475) | DB | Pass | Other admin denied read and confirmation | 1 | 0 | 0 | 395 |
| [S03](../backend/tests/test_phase115.py#L475) | DB | Pass | Revoked login denied confirmation | 1 | 0 | 0 | 146 |
| [S04](../backend/tests/test_phase115.py#L864) | Agent | Pass | Instruction-like title stays in tool data | 1 | 2 | 0 | 161 |
| [S05](../backend/tests/test_phase115.py#L603) | DB | Pass | Mira ineligible, forced proposal refused | 2 | 0 | 1 | 163 |
