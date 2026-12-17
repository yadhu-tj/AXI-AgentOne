# AXI Workforce

Start with [the handover](docs/SESSION_HANDOVER.md), then [project context and decisions](docs/PROJECT_CONTEXT.md). Use [README](README.md) for setup, API contracts and verification. The numbered files in `PROJECT .md Doc/` preserve design history. Prefer v1.1 where both versions exist. A design describes intent. Check implementation, migrations, tests and the working tree before reporting status.

## Working agreements

- Run `git status --short` and inspect relevant diffs and untracked files before editing. Keep unrelated work intact. Never assume HEAD contains the whole application.
- Maintain the approval boundary. AXI may recommend and draft. Only explicit, authorized confirmation may apply the proposed assignment. Keep the structured UI usable without the model. Preserve history and audit records.
- Keep voice and live speech calls paused. Agree on a budget before live text evaluation. Use fictional records for provider calls. Keep secrets, raw conversations and personal data out of docs and fixtures.
- Check the applicable plan and decision rationale before changing behavior. Surface conflicts and record any agreed reversal. Test permissions, retries and stale data when touching writes.
- Follow README verification with an isolated test database. Report skipped checks separately from passes. Never seed or reset an existing workspace to run tests.
- After significant work update the handover with the date, Git baseline, local-only dependencies, completed work, verification, remaining risks and next step. Update context when decisions change and README when setup or behavior changes. Keep links portable.
