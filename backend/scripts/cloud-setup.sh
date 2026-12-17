#!/usr/bin/env bash
# Run during network-enabled environment setup, from a fresh Linux checkout.
set -euo pipefail
cd "$(dirname "$0")/../.."
py=${PYTHON:-python3}
"$py" -c 'import sys; assert sys.version_info >= (3, 12), "Select Python 3.12+"'
if ! command -v pg_config >/dev/null || [[ ! -x "$(pg_config --bindir)/initdb" ]]; then
  admin=()
  if (( EUID != 0 )); then admin=(sudo); fi
  "${admin[@]}" apt-get update
  "${admin[@]}" apt-get install -y postgresql postgresql-client libpq-dev
fi
"$py" -m venv .venv
.venv/bin/python -m pip install -e './backend[dev]'
if [[ ${1:-} == --frontend ]]; then
  cd frontend
  npm ci
  ./node_modules/.bin/playwright install --with-deps chromium
fi
