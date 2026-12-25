#!/usr/bin/env bash
# Install InvariantGuard-Research on Linux/macOS/WSL.
#   bash scripts/install.sh            # venv + dependencies + .env + test database
#   bash scripts/install.sh --research # also start the persistent research database
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3.11}"
command -v "$PYTHON" >/dev/null 2>&1 || PYTHON=python3
"$PYTHON" - <<'PY'
import sys
if sys.version_info[:2] != (3, 11):
    sys.exit(f"Python 3.11 is required (found {sys.version.split()[0]}); set PYTHON=/path/to/python3.11")
PY
[ -d .venv ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps -e .
[ -f .env ] || cp .env.example .env
if command -v docker >/dev/null 2>&1; then
  docker compose up -d --wait postgres
  if [ "${1:-}" = "--research" ]; then
    docker compose -f compose.research.yaml up -d --wait
  fi
else
  echo "docker not found: provide PostgreSQL 16 and set DATABASE_URL in .env" >&2
fi
set -a; . ./.env; set +a
.venv/bin/python scripts/check_environment.py || true
echo "Installed. Next: bash scripts/run_tests.sh"
