#!/usr/bin/env bash
# Recreate the disposable kill-switch database from scratch:
# fresh DB -> alembic upgrade 0024_s7_coverage -> S1-style grants.
# The PG16 cluster itself is created once (see README.md); this script
# makes each test run start from an identical, record-free state
# (publication records are append-only, so runs cannot share a DB).
set -euo pipefail
PSQL="psql -h 127.0.0.1 -p 55433 -U postgres -v ON_ERROR_STOP=1"
$PSQL -c "DROP DATABASE IF EXISTS jobindex_test_disposable WITH (FORCE);"
$PSQL -c "CREATE DATABASE jobindex_test_disposable;"
cd ~/workspace/jobindex-q22/repo-integration
JOBINDEX_DATABASE_URL="postgresql+asyncpg://postgres@127.0.0.1:55433/jobindex_test_disposable" \
  ~/workspace/jobindex-q22/venv/bin/python -m alembic upgrade 0024_s7_coverage >/dev/null
$PSQL -d jobindex_test_disposable -f \
  ~/workspace/jobindex-q22/integration/evidence/deployment-readiness-2026-12-08/03-publication-readiness/kill_switch_tests/grants.sql >/dev/null
$PSQL -d jobindex_test_disposable -t -c "SELECT version_num FROM alembic_version;"
echo SETUP_OK
