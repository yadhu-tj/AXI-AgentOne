# Workforce ERP

Workforce ERP is a single-organization ERP with a FastAPI backend and PostgreSQL.
The backend foundation includes the first database migration and health endpoints.
See the [implementation plan](PROJECT%20.md%20Doc/07_implementation_plan_v1.1.md) for milestone scopes.

## Local setup

Install Python 3.12 and Docker with Compose. Run these commands from the repository
root in PowerShell.

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -e './backend[dev]'
Copy-Item .env.example .env
Copy-Item backend/.env.example backend/.env
```

Set three distinct passwords in the root `.env`. In `backend/.env`, configure
`DATABASE_URL` for `erp_runtime` and `MIGRATION_DATABASE_URL` for `erp_migrator`
using the corresponding passwords and the same database name and port. Use random
hexadecimal passwords or percent-encode special characters in the URLs. Both
files are ignored by Git.

```powershell
docker compose up -d --wait postgres
& $python -m alembic -c backend/alembic.ini upgrade head
& $python -m uvicorn app.main:create_app --factory --reload --reload-dir backend/app
```

`GET /health/live` checks the API process. `GET /health/ready` uses runtime
credentials to query the migrated schema and returns 503 when the check fails.

Docker runs `backend/scripts/init.sql` on the first startup of an empty data
volume. To provision a native PostgreSQL database or an existing Compose
volume, first create the target database if needed and set
`ERP_MIGRATOR_PASSWORD` and `ERP_RUNTIME_PASSWORD` in the environment of the
process running `psql`. Then run
`psql -X -U postgres -d workforce_erp -f backend/scripts/init.sql` as the
bootstrap administrator before running Alembic. Add the host and port for your
server. Provisioning updates the two login passwords, so reuse the current
values when provisioning another database on the same server. Managed
PostgreSQL needs equivalent role grants and permission to install `btree_gist`.
Provide the migration URL to the migration process and the runtime URL to the API.

## Verification

The local checks use the same commands as GitHub Actions.

```powershell
& $python -m ruff check backend
& $python -m ruff format --check backend
& $python -m alembic -c backend/alembic.ini check
& $python -m pytest backend
```

For the full test suite, use a separate PostgreSQL database. For example, set
`POSTGRES_DB=workforce_erp_test` and `POSTGRES_PORT=55433` in a separate Compose
environment file and start it with
`docker compose --env-file .env.test -p workforce-erp-test up -d --wait postgres`.
Set `MIGRATION_DATABASE_URL` to the test migrator URL and
`TEST_DATABASE_URL` to the test runtime URL, then run `alembic upgrade head`
with the configuration above before running Pytest. Use a separate database and
credentials for demos as well. Integration tests skip when `TEST_DATABASE_URL`
is unset.

Migration 001 scopes proposal deduplication to an AXI session and client request
UUID. Milestone 07 will define how the API accepts and reuses that UUID.
