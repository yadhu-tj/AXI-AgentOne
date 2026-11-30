# Architecture Decision Records --- Workforce & Agentic ERP

Living decision log. Accepted means agreed project direction; provisional means tested or recommended but subject to design/operational validation; proposed means not yet approved. Record future changes as superseding entries rather than silently rewriting history.

  --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  ADR               Status            Decision                                              Alternatives and rationale / trade-offs
  ----------------- ----------------- ----------------------------------------------------- --------------------------------------------------------------------------------------------------------------------------------------------------------------
  001               Accepted          Solo portfolio MVP, fictional single agency           Commercial/multi-tenant ERP deferred to control scope.

  002               Accepted          Python + FastAPI                                      Rust considered; Python ecosystem and existing skills reduce implementation effort.

  003               Accepted          PostgreSQL                                            Relational integrity and transactions fit ERP; schema/migrations pending.

  004               Proposed          Modular monolith                                      Traditional monolith risks coupling; microservices add deployment complexity. One deployable backend with internal boundaries recommended.

  005               Provisional       Groq GPT-OSS 120B                                     Paid OpenAI/Claude conflict with budget; Gemini not preferred; native tools validated. Free quota and latency constrain usage. Provider adapter recommended.

  006               Provisional       Sarvam STT/TTS                                        Browser speech/Whisper alternatives; Malayalam mixed speech validated informally. Finite credits and imperfect TTS; text fallback.

  007               Accepted          Custom bounded Python orchestration                   LangChain/LangGraph not needed for current scope. Own loop and registry provide control but require explicit error handling.

  008               Accepted          Deterministic business services                       LLM-only ranking/validation unreliable. Python checks skills, capacity, permissions; LLM orchestrates and summarizes.

  009               Accepted          Admin-only Jarvis                                     Original all-role AI scope reduced to founder/admin use case; ordinary ERP roles retained.

  010               Accepted          Independent human approval                            Never expose confirmation as model tool. Authenticated frontend endpoint commits after revalidation; additional UX step buys safety.

  011               Accepted          ISO due-date week allocation                          Multi-week split allocation deferred; simpler model sacrifices scheduling precision. Overdue work visible and explicitly rescheduled.

  012               Accepted          Token-based workspace search                          Exact substring failed; embeddings unnecessary. PostgreSQL text matching, optional trigram; clarify ambiguity.

  013               Proposed          React/TypeScript, Tailwind, shadcn/ui                 Lean components and simple Kanban controls reduce UI effort; exact frontend dependencies pending.

  014               Accepted          Text-first with English/Malayalam/mixed support       Voice optional, push-to-talk initial direction; response language needs further validation.

  015               Accepted          Defer attendance and advanced analytics               Focus on core workforce/task/leave and agent workflows.

  016               Accepted          Agent proposals block capacity and skill violations   Validated in mock backend; manual override policy remains separate and open.

  017               Proposed          Button-only approval in V1                            Voice confirmation deferred to avoid accidental approval and playback triggers.

  018               Accepted          Zero out-of-pocket budget                             Free quotas and finite credits limit demo throughput; core ERP must remain available without AI.
  --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

## Open decisions for system design

-   HLD: confirm modular monolith and module ownership; define dependency direction.
-   Auth: JWT vs server-side sessions, password handling, session expiry and resource permission matrix.
-   Persistence: ORM/migration tooling, transaction boundaries, locking and idempotency strategy.
-   Capacity: workweek/timezone, partial leave, overlapping leave, optional buffer, completed task accounting and zero-capacity behavior.
-   Manual assignments: whether authorized managers may override overload or skill mismatch; require explicit policy and audit if allowed.
-   Pending actions: expiry, cancellation, ownership, stale-state handling and audit schema.
-   Agent: session retention, context refresh, intent separation, token budget, provider adapters and rate-limit recovery.
-   Frontend: final libraries, confirmation UX and voice fallback.
-   Deployment: verify genuinely free hosting and provider quotas; no guaranteed indefinite free operation.

## ADR template

**ID / title:**

**Status:** Proposed / Accepted / Provisional / Superseded

**Context:** Problem and constraints.

**Decision:** Selected approach.

**Alternatives:** Options considered.

**Consequences:** Benefits, costs, risks and validation needed.

**Evidence / supersedes:** Relevant specification, test or prior ADR.

## Evidence boundary

Based on original mentor specification and subsequent project discussions and reported PoC logs. No direct source-code inspection. Proposed policies are not final requirements. Companion documents: 01_master_specification_v2.md and 02_technical_feasibility.md.
