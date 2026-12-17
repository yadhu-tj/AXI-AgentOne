#!/usr/bin/env bash
# No Docker, persistent database, provider credentials or Windows wrapper required.
set -euo pipefail
cd "$(dirname "$0")/../.."
bin=$(pg_config --bindir)
export PATH="$PWD/.venv/bin:$bin:$PATH"
export APP_ENVIRONMENT=test AXI_VOICE_ENABLED=false AXI_VOICE_CONFIRMATION_ENABLED=false
unset GROQ_API_KEY SARVAM_API_KEY DATABASE_URL TEST_MIGRATION_DATABASE_URL PGHOSTADDR PGSERVICE
[[ ! -f backend/.env ]] || { echo "Use a clean checkout without backend/.env"; exit 1; }
python -m ruff check backend
python -m ruff format --check backend
pg=()
if (( EUID == 0 )); then pg=(runuser -u postgres --); fi
work=$(mktemp -d /tmp/axi-test.XXXXXXXX)
if (( EUID == 0 )); then chown postgres "$work"; fi
cleanup() {
  if [[ -f "$work/db/postmaster.pid" ]]; then
    "${pg[@]}" "$bin/pg_ctl" -D "$work/db" -m fast -w stop || return 1
  fi
  rm -rf -- "$work"
}
trap cleanup EXIT
PGPORT=$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export PGPORT
export PGHOST="$work" PGUSER=postgres PGDATABASE=postgres
"${pg[@]}" "$bin/initdb" -D "$work/db" -U postgres -A trust --encoding=UTF8 --locale=C >/dev/null
# Only the private socket permits bootstrap access. TCP requires a password.
printf 'local all all trust\nhost all all 127.0.0.1/32 scram-sha-256\n' > "$work/db/pg_hba.conf"
"${pg[@]}" "$bin/pg_ctl" -D "$work/db" -l "$work/server.log" -o "-k $work -h 127.0.0.1 -p $PGPORT -c password_encryption=scram-sha-256" -w start
createdb axi_test
export PGDATABASE=axi_test
ERP_MIGRATOR_PASSWORD=$(openssl rand -hex 24)
ERP_RUNTIME_PASSWORD=$(openssl rand -hex 24)
export ERP_MIGRATOR_PASSWORD ERP_RUNTIME_PASSWORD
psql -X -q -f backend/scripts/init.sql
export MIGRATION_DATABASE_URL="postgresql+asyncpg://erp_migrator:$ERP_MIGRATOR_PASSWORD@127.0.0.1:$PGPORT/axi_test"
export TEST_DATABASE_URL="postgresql+asyncpg://erp_runtime:$ERP_RUNTIME_PASSWORD@127.0.0.1:$PGPORT/axi_test"
python -m alembic -c backend/alembic.ini upgrade head
python -m alembic -c backend/alembic.ini check
python -m pytest backend -ra "$@"
