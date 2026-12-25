#!/usr/bin/env bash
# Run the complete test suite (original tests + research tests) and keep the log.
#   bash scripts/run_tests.sh            # everything
#   bash scripts/run_tests.sh -k cascade # extra pytest arguments are passed through
set -uo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { set -a; . ./.env; set +a; }
if command -v docker >/dev/null 2>&1; then docker compose up -d --wait postgres >/dev/null; fi
mkdir -p results/tests
stamp=$(date -u +%Y%m%dT%H%M%SZ)
.venv/bin/python -m pytest -p no:cacheprovider -rfEs --junitxml="results/tests/junit_${stamp}.xml" "$@" \
  2>&1 | tee "results/tests/pytest_${stamp}.txt"
status=${PIPESTATUS[0]}
echo "log: results/tests/pytest_${stamp}.txt (exit ${status})"
exit "$status"
