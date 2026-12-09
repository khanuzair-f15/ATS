#!/bin/bash
# S11 measurement runner (disposable clusters 55491/55492, loopback only).
# Recreates s11_full/s11_base on each engine, applies schemas, runs the
# PG harness per engine, then the app-side measurement.
set -euo pipefail
cd "$(dirname "$0")"
export LD_LIBRARY_PATH=/home/hatch/workspace/pg16root/usr/lib/x86_64-linux-gnu
PSQL=/home/hatch/workspace/pg16root/usr/lib/postgresql/16/bin/psql
for port in 55491 55492; do
  for db in s11_full s11_base; do
    $PSQL -h 127.0.0.1 -p $port -U postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $db WITH (FORCE)"
    $PSQL -h 127.0.0.1 -p $port -U postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db"
  done
  $PSQL -h 127.0.0.1 -p $port -U postgres -d s11_full -q -f ../design/s11_schema.sql
  $PSQL -h 127.0.0.1 -p $port -U postgres -d s11_base -q -f base_schema.sql
done
PY=/tmp/s11venv/bin/python
if [ ! -x "$PY" ]; then python3 -m venv /tmp/s11venv && /tmp/s11venv/bin/pip -q install asyncpg; fi
$PY load_and_measure_s11.py \
  "postgresql://postgres@127.0.0.1:55491/s11_full" \
  "postgresql://postgres@127.0.0.1:55491/s11_base" PG16 results_pg16.json
$PY load_and_measure_s11.py \
  "postgresql://postgres@127.0.0.1:55492/s11_full" \
  "postgresql://postgres@127.0.0.1:55492/s11_base" PG17 results_pg17.json
$PY app_side_measure.py app_results.json
echo "S11 measurement complete"
