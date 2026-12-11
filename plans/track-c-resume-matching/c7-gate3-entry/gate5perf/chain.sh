#!/bin/bash
cd "$(dirname "$0")"
PY=~/workspace/jobindex-q22/venv/bin/python
# VM restarts drop the postgres system user; recreate idempotently and
# wait until runuser exec actually works (NSS propagation lag at boot).
# Some VM images also ship /home/hatch as 2770 root:nogroup, which blocks
# postgres traversal; restore other-execute.
chmod 751 /home/hatch 2>/dev/null
if ! id postgres >/dev/null 2>&1; then
  useradd -r -s /bin/bash -d /var/lib/postgresql postgres 2>/dev/null
  mkdir -p /var/lib/postgresql && chown postgres:postgres /var/lib/postgresql
fi
for i in $(seq 1 30); do
  if runuser -u postgres -- env LD_LIBRARY_PATH=/home/hatch/workspace/pg16root/usr/lib/x86_64-linux-gnu /home/hatch/workspace/pg16root/usr/lib/postgresql/16/bin/initdb --version >/dev/null 2>&1; then
    break
  fi
  sleep 2
done
step() { echo "=== STEP $1 $(date -Is) loadavg=$(cat /proc/loadavg) ==="; }
step main16resume; $PY run_gate5.py --engine 16 --resume > main16_resume.log 2>&1; echo "rc=$?"
step main17; $PY run_gate5.py --engine 17 --resume > main17.log 2>&1; echo "rc=$?"
step supplement17; $PY supplement_direct.py --engine 17 > supplement17_run.log 2>&1; echo "rc=$?"
step merge17; $PY merge_supplement.py 17 > merge17.log 2>&1; echo "rc=$?"; cat merge17.log
step supplement16v4; $PY supplement_direct.py --engine 16 > supplement16_v4_run.log 2>&1; echo "rc=$?"; cp supplement_direct_pg16.json supplement_direct_pg16_v4.json
step app; $PY app/app_measure.py app/results.json > app_run.log 2>&1; echo "rc=$?"
step done; ls -la *.json app/results.json 2>&1
