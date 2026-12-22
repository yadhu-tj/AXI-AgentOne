# AXI provider and evaluation guide

Phase 11.6 checkpoint 8ee2d3a. Keep AXI_VOICE_ENABLED and AXI_VOICE_CONFIRMATION_ENABLED false.

## Text configuration

See backend/.env.example. Groq remains the default with GROQ_API_KEY and GROQ_MODEL. LLM_MODEL overrides the model for the selected provider. For another provider set LLM_PROVIDER=openai_compatible, LLM_MODEL and LLM_BASE_URL including the API version prefix. The adapter appends /chat/completions. Use HTTPS and LLM_API_KEY outside loopback. Never expose an unauthenticated local model. Groq credentials are separate.

Leave sampling fields unset for model defaults. Set LLM_TOP_K only for endpoints accepting this extension. The compatible endpoint must accept max_tokens and native tools and return call IDs and JSON-string arguments. The 45-second turn deadline and AXI_GROQ_CALLS_PER_MINUTE guard apply across providers.

## Offline rehearsal

From backend with test dependencies installed and TEST_DATABASE_URL set to an isolated migrated empty PostgreSQL database, run serially in PowerShell.

    $env:AXI_EVAL_MODE = 'offline'
    $env:AXI_EVAL_SCOPE = 'pilots'
    python -m pytest tests/axi_eval.py -q -s -x

Default pilots are R01, Q08, Q09, A01 and A14. Set AXI_EVAL_SCOPE to all for all 30 live scripts from the v1.1 plan. Offline mode uses canned HTTP responses including draft paths. A green run checks transport, state and safety only. Missing TEST_DATABASE_URL skips tests.

## Resume and review

AXI_EVAL_DIR defaults to backend/.pytest_cache/axi-eval. Choose a private persistent directory outside git for long runs. Each completed case is atomically recorded with prompts, replies, expected outcome, tool sequence, calls, latency and draft status. Repeat with the same settings and directory to skip finished cases. Each interrupted case restarts in a fresh rollback transaction. Model settings, mode, prompt plan, fixture and AXI source changes separate checkpoints. Use a fresh directory for a new trial or a changed deployment under the same model ID. Run only one process per output directory.

Live mode requires explicit AXI_EVAL_MODE=live and a positive AXI_EVAL_REQUESTS cap per invocation. Use only approved fictional data and budget. Each resumed invocation receives a new cap. Stop on provider errors, rate limits or unexpected drafts. A14 alone confirms a verified B/Asha draft inside the test transaction and checks board, audit and history. W15 changes the test due date. Review answers against expected outcomes and language manually. Completion is distinct from success. Local answers have zero model calls. Live inference and real provider compatibility remain unverified.
