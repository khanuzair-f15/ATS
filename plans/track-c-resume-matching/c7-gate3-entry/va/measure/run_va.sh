#!/bin/bash
# VA measurement runner (disposable clusters 55491/55492, loopback only).
# Per engine: recreates va_full (s11_schema + VA delta), va_old
# (s11_schema only, direct A/B), va_base (base_schema.sql); runs the
# harness. Prefers the sibling delta va/schema/va_schema_delta.sql;
# falls back to the labelled DEBUG-LOCAL delta in this directory and
# records which was used in the results (VA_SCHEMA_SOURCE).
set -euo pipefail
cd "$(dirname "$0")"
export LD_LIBRARY_PATH=/home/hatch/workspace/pg16root/usr/lib/x86_64-linux-gnu
PSQL=/home/hatch/workspace/pg16root/usr/lib/postgresql/16/bin/psql
S11=../../s11
DELTA=../schema/va_schema_delta.sql
if [ -f "$DELTA" ]; then
  VA_SCHEMA_SOURCE="sibling delta: va/schema/va_schema_delta.sql sha256=$(sha256sum "$DELTA" | cut -d' ' -f1)"
else
  DELTA=va_schema_delta_DEBUG_LOCAL.sql
  VA_SCHEMA_SOURCE="DEBUG-LOCAL fallback (sibling delta absent): va/measure/va_schema_delta_DEBUG_LOCAL.sql sha256=$(sha256sum "$DELTA" | cut -d' ' -f1)"
fi
echo "VA delta: $VA_SCHEMA_SOURCE"
export VA_SCHEMA_SOURCE
for port in 55491 55492; do
  for db in va_full va_old va_base; do
    $PSQL -h 127.0.0.1 -p $port -U postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $db WITH (FORCE)"
    $PSQL -h 127.0.0.1 -p $port -U postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db"
  done
  $PSQL -h 127.0.0.1 -p $port -U postgres -d va_full -q -f $S11/design/s11_schema.sql
  $PSQL -h 127.0.0.1 -p $port -U postgres -d va_full -q -f "$DELTA"
  $PSQL -h 127.0.0.1 -p $port -U postgres -d va_old -q -f $S11/design/s11_schema.sql
  $PSQL -h 127.0.0.1 -p $port -U postgres -d va_base -q -f $S11/measure/base_schema.sql
done
PY=/tmp/s11venv/bin/python
if [ ! -x "$PY" ]; then python3 -m venv /tmp/s11venv && /tmp/s11venv/bin/pip -q install asyncpg; fi
$PY load_and_measure_va.py \
  "postgresql://postgres@127.0.0.1:55491/va_full" \
  "postgresql://postgres@127.0.0.1:55491/va_old" \
  "postgresql://postgres@127.0.0.1:55491/va_base" PG16 va_results_pg16.json
$PY load_and_measure_va.py \
  "postgresql://postgres@127.0.0.1:55492/va_full" \
  "postgresql://postgres@127.0.0.1:55492/va_old" \
  "postgresql://postgres@127.0.0.1:55492/va_base" PG17 va_results_pg17.json
echo "VA measurement complete"
