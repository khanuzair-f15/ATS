#!/bin/bash
# Track C background-perf Part 1 runner (disposable clusters 55501/55502,
# loopback only). Clusters must already be running (initdb as postgres
# user; see README.md). Recreates bg_va/bg_old per engine, applies
# s11_schema (+ VA delta on bg_va), runs the harness per engine.
set -euo pipefail
cd "$(dirname "$0")"
export LD_LIBRARY_PATH=/home/hatch/workspace/pg16root/usr/lib/x86_64-linux-gnu
PSQL=/home/hatch/workspace/pg16root/usr/lib/postgresql/16/bin/psql
S11=../s11
DELTA=../va/schema/va_schema_delta.sql
for port in 55501 55502; do
  for db in bg_va bg_old; do
    $PSQL -h 127.0.0.1 -p $port -U postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $db WITH (FORCE)"
    $PSQL -h 127.0.0.1 -p $port -U postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db"
  done
  $PSQL -h 127.0.0.1 -p $port -U postgres -d bg_va -q -f $S11/design/s11_schema.sql
  $PSQL -h 127.0.0.1 -p $port -U postgres -d bg_va -q -f "$DELTA"
  $PSQL -h 127.0.0.1 -p $port -U postgres -d bg_old -q -f $S11/design/s11_schema.sql
done
PY=/home/hatch/workspace/jobindex-q22/bgperf-venv/bin/python
if [ ! -x "$PY" ]; then python3 -m venv /home/hatch/workspace/jobindex-q22/bgperf-venv && /home/hatch/workspace/jobindex-q22/bgperf-venv/bin/pip -q install asyncpg; fi
$PY load_and_measure_bgperf.py \
  "postgresql://postgres@127.0.0.1:55501/bg_va" \
  "postgresql://postgres@127.0.0.1:55501/bg_old" PG16 bgperf_results_pg16.json
$PY load_and_measure_bgperf.py \
  "postgresql://postgres@127.0.0.1:55502/bg_va" \
  "postgresql://postgres@127.0.0.1:55502/bg_old" PG17 bgperf_results_pg17.json
echo "bgperf measurement complete"
