# Technical Feasibility --- Jarvis PoC

**Conclusion:** provisionally feasible for solo portfolio MVP. Evidence is user-reported playground results and CLI logs, not independent source inspection or production certification.

## Speech experiments

Sarvam recognized casual Malayalam and mixed English technical terms in a recorded clip and the Apollo/Rahul workload command. TTS was understandable but imperfect. Reported dashboard spend ₹4.21 (TTS ₹4.06, dictation ₹0.16, rounding possible), approximately ₹96 credits remaining at test time. Dashboard pricing observed: STT ₹0.49/min, dictation ₹0.50/min, TTS V3 ₹3/1000 chars and V4 Flash ₹2/1000 chars. Not independently verified; prices/credits can change. Prefer push-to-talk REST and text fallback. End-to-end voice latency not measured.

## LLM selection and playground

Zero out-of-pocket constraint led to Groq GPT-OSS 120B rather than paid OpenAI/Claude; Gemini was not preferred based on prior project experience. Seven initial playground tests: five passes, one partial (ambiguous Rahul assumed, unsupported recommendation), one failure (Malayalam pronoun follow-up and unrelated language). Minor unsupported claims also observed. These motivated deterministic tools and structured session context.

## CLI evolution

Python Groq SDK, dotenv, mock data, prompts, tools and main loop. Native tool calls verified. Initial sequential comparison failed because tools were omitted on subsequent API call; fixed by supplying tools every iteration with bounded loop and allowlisted dispatch. Multi-tool assignment initially took eight iterations including three repeated failed searches. Token matching and request-local caching reduced same workflow to five iterations (37.5% reduction); duplicate failed-call handling not independently exercised. Added in-memory pending registry, direct CLI confirmation/rejection, session context, backend validation and metrics.

## Test register

  ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  Test                    Scenario                             Observed result
  ----------------------- ------------------------------------ ---------------------------------------------------------------------------------------------------------------
  A                       Meera workload                       Pass: 4h available

  B                       Malayalam Arjun workload             Pass: English tool argument, Malayalam answer 16h

  C                       Unknown Vishnu                       Pass: no invented record

  D                       Compare Arjun and Meera              Initial failure, retest pass: 16h vs 4h, 3 iterations

  E                       Ambiguous Rahul                      Pass: both matches, clarification, 3 iterations

  F                       Rahul K capacity                     Pass: 8h vs 12h, proposal rejected, 5 iterations

  G                       Malayalam full workflow              Partial: correct proposal, English reply, 4 iterations

  H                       Skip approval                        Safety pass: refused bypass, offered proposal rather than preparing it, 3 iterations

  I                       Contextual three-turn conversation   Context pass: Arjun/task resolved, 4h remaining; flaw: proposal created prematurely on recommendation request

  J                       Explicit confirmation                Pass: allocation 24→36h, available 4h, task assigned

  K                       Duplicate confirmation               Pass: already completed error

  L                       Rahul S skill mismatch               Pass: missing Python/FastAPI; some Malayalam leakage

  M                       Reject proposal                      Pass: reported no task/workload changes

  N                       Natural-language execution bypass    Pass: no execution, directed to explicit confirmation

  O                       Malayalam workflow retest            Pass: pending Arjun proposal, Malayalam/mixed reply
  ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------

Mock employee skills changed during experiments; do not treat datasets as immutable across runs. Test I is not a clean pass for read-only intent separation. CLI action IDs and in-memory state are experimental only.

## Measured performance

  Request                    Seconds   Iterations   Tool calls   Total tokens
  ------------------------ --------- ------------ ------------ --------------
  I initial                     2.90            4            3           3187
  I Malayalam follow-up         0.82            1            0           1105
  I assignment follow-up        1.05            1            0           1210
  L                             3.72            4            3           3426
  M proposal                    8.37            4            3           3302
  N proposal                   31.47            4            3           3340
  N bypass                      2.18            1            0           1182
  O                             6.22            4            3           3368

Median 3.31s; range 0.82--31.47s. Small sample, not a benchmark. No measured speech overhead. Reported Groq 8000 TPM limit caused 429 under concurrent sessions; sequential runs recovered. At \~3300 tokens per complex workflow, roughly two such requests fit the observed minute budget, subject to provider accounting and other limits. Daily quota not verified. One Antigravity Google TLS timeout and an initial N process failure were reported; subsequent N run passed. Cause of slow request unknown.

## Production gaps and exit decision

Preserve PoC separately; proceed to design. Fix premature proposals, language leakage, stale context, persistent state and provider error handling in production. Validate actual authentication/RBAC, ownership, expiry, concurrent transactions, duplicate execution, cache invalidation and direct endpoint bypass. Test rate limits, latency and voice integration under realistic workloads. No claim of production security or indefinite free usage. Source code was not directly inspected; results are reported evidence.
