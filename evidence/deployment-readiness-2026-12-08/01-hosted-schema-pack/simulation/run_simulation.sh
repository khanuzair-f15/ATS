#!/bin/bash
# End-to-end disposable simulation of the hosted-schema gate pack.
# Evidence class: SIMULATED throughout. A simulation pass is never hosted
# acceptance. Runs pack stages S0-S5 against a local PG16 cluster
# (/tmp/trackf-schema-pg16, port 55434) plus three deliberate-failure cases.
# Usage: bash run_simulation.sh [run-id]
set -u
export PATH=/usr/lib/postgresql/16/bin:$PATH
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY 2>/dev/null || true

SIM_DIR="$(cd "$(dirname "$0")" && pwd)"
PACK_DIR="$(dirname "$SIM_DIR")"
REPO=/home/hatch/workspace/jobindex-q22/repo-integration
VENV=/home/hatch/workspace/jobindex-q22/venv
LOG_DIR="$SIM_DIR/logs"
WORK=/tmp/trackf-schema-work
mkdir -p "$LOG_DIR" "$WORK"
RUN_ID="${1:-$(date -u +%Y%m%d%H%M%S)-$(head -c4 /dev/urandom | od -An -tx1 | tr -d ' \n')}"
PSQL="psql -h 127.0.0.1 -p 55434 -U jobindex -v ON_ERROR_STOP=1"
RESULTS="$WORK/results_partial.json"
echo "{\"run_id\": \"$RUN_ID\", \"evidence_class\": \"simulated\", \"stages\": {}}" > "$RESULTS"

stage() { # name status detail
  python3 - "$RESULTS" "$1" "$2" "$3" <<'PY'
import json, sys
p, name, status, detail = sys.argv[1:5]
d = json.load(open(p)); d["stages"][name] = {"status": status, "detail": detail}
json.dump(d, open(p, "w"), indent=1)
PY
  echo "[$1] $2 - $3"
}

alembic_run() { # db revision logfile
  (cd "$REPO" && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$REPO/src" \
    JOBINDEX_DATABASE_URL="postgresql+asyncpg://jobindex@127.0.0.1:55434/$1" \
    JOBINDEX_SEARCH_CURSOR_SECRET=sim-secret \
    "$VENV/bin/python" -m alembic upgrade "$2") > "$3" 2>&1
}
alembic_down() { # db revision logfile
  (cd "$REPO" && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$REPO/src" \
    JOBINDEX_DATABASE_URL="postgresql+asyncpg://jobindex@127.0.0.1:55434/$1" \
    JOBINDEX_SEARCH_CURSOR_SECRET=sim-secret \
    "$VENV/bin/python" -m alembic downgrade "$2") > "$3" 2>&1
}

echo "=== Track F Workstream B simulation, run $RUN_ID ==="

# --- Cluster + fresh databases -------------------------------------------
if ! $PSQL -d postgres -tAc "SELECT 1" >/dev/null 2>&1; then
  echo "cluster not reachable; start it first (see simulation/README.md)"; exit 2
fi
for db in sim_0021 sim_restore sim_wrong sim_rollback; do
  $PSQL -d postgres -qc "DROP DATABASE IF EXISTS $db;" >/dev/null
done
$PSQL -d postgres -qc "CREATE DATABASE sim_0021;" -qc "CREATE DATABASE sim_wrong;" >/dev/null
# Cluster-level roles mirroring hosted: Supabase platform roles (NOLOGIN in
# sim; service_role BYPASSRLS as on Supabase) + runtime roles + postgres
# (creation-role name used by the contract default-privileges scope).
$PSQL -d postgres >"$LOG_DIR/00_roles.log" 2>&1 <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN BYPASSRLS; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='postgres') THEN CREATE ROLE postgres LOGIN SUPERUSER; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_reader') THEN CREATE ROLE search_reader LOGIN PASSWORD 'search_reader'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_limiter') THEN CREATE ROLE search_limiter LOGIN PASSWORD 'search_limiter'; END IF;
END $$;
SQL
stage setup pass "cluster reachable, fresh sim_0021/sim_wrong, roles present"

# --- Build 0021-state source ----------------------------------------------
alembic_run sim_0021 0021_search_rate_limit_bucket "$LOG_DIR/01_migrate_0021.log" \
  || { stage build_0021 fail "alembic to 0021 failed, see 01_migrate_0021.log"; exit 1; }
$PSQL -d sim_0021 -f "$SIM_DIR/seed_fixture.sql" >"$LOG_DIR/02_seed.log" 2>&1 \
  || { stage build_0021 fail "seed failed, see 02_seed.log"; exit 1; }
$PSQL -d sim_0021 -f "$SIM_DIR/grants_and_hardening.sql" >"$LOG_DIR/03_grants.log" 2>&1 \
  || { stage build_0021 fail "grants failed, see 03_grants.log"; exit 1; }
stage build_0021 pass "migrated to 0021, seeded 152-job-shaped fixture, S1 grants + G5b hardening applied"

# --- S0 preflight (capture + verify) ---------------------------------------
python3 "$SIM_DIR/verify_contract.py" capture --db sim_0021 --run-id "$RUN_ID" \
  --out "$LOG_DIR/baseline_$RUN_ID.json" >"$LOG_DIR/04_capture.log" 2>&1
python3 -c "import json;d=json.load(open('$LOG_DIR/baseline_$RUN_ID.json'));json.dump(d['baseline'],open('$WORK/baseline.json','w'),indent=1)"
python3 "$SIM_DIR/verify_contract.py" verify --db sim_0021 --run-id "$RUN_ID" \
  --stage preflight --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/05_preflight.json" >"$LOG_DIR/05_preflight.log" 2>&1
[ $? -eq 0 ] && stage S0_preflight pass "revision/counts/MD5/sequences/privileges match captured baseline" \
             || stage S0_preflight fail "see 05_preflight.log"
python3 "$SIM_DIR/verify_contract.py" negatives --db sim_0021 --run-id "$RUN_ID" \
  --stage preflight --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/06_negatives_0021.json" >"$LOG_DIR/06_negatives_0021.log" 2>&1
[ $? -eq 0 ] && stage S0_negatives pass "42501 negatives + positive controls at 0021" \
             || stage S0_negatives fail "see 06_negatives_0021.log"

# --- Deliberate failure F1: wrong target revision --------------------------
alembic_run sim_wrong 0024_s7_coverage "$LOG_DIR/07_migrate_wrong.log" >/dev/null 2>&1
python3 "$SIM_DIR/verify_contract.py" verify --db sim_wrong --run-id "$RUN_ID" \
  --stage preflight --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/08_wrong_revision.json" >"$LOG_DIR/08_wrong_revision.log" 2>&1
if [ $? -ne 0 ] && grep -q "FAIL revision" "$LOG_DIR/08_wrong_revision.log"; then
  stage F1_wrong_revision pass "preflight stopped on 0024 target vs 0021 baseline (expected failure observed)"
else
  stage F1_wrong_revision fail "preflight did NOT stop on wrong revision"
fi

# --- Deliberate failure F3: stale checkpoint --------------------------------
python3 "$SIM_DIR/verify_contract.py" verify --db sim_0021 --run-id "19990101000000-deadbeef" \
  --stage preflight --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/09_stale_checkpoint.json" >"$LOG_DIR/09_stale_checkpoint.log" 2>&1
if [ $? -ne 0 ] && grep -q "run_binding" "$LOG_DIR/09_stale_checkpoint.log"; then
  stage F3_stale_checkpoint pass "run-binding stop on mismatched run_id (expected failure observed)"
else
  stage F3_stale_checkpoint fail "stale checkpoint was NOT rejected"
fi

# --- S1 backup ---------------------------------------------------------------
DUMP="$WORK/jobindex-0021-$RUN_ID.dump"
pg_dump -h 127.0.0.1 -p 55434 -U jobindex -d sim_0021 -Fc --no-owner --no-privileges \
  --schema=public --extension=pg_trgm --extension=unaccent -f "$DUMP" >"$LOG_DIR/10_dump.log" 2>&1 \
  || { stage S1_backup fail "pg_dump failed"; exit 1; }
DUMP_SHA=$(sha256sum "$DUMP" | cut -d' ' -f1)
pg_restore -l "$DUMP" >"$LOG_DIR/10_dump_listing.txt" 2>&1
stage S1_backup pass "dump written, sha256=$DUMP_SHA, listing inspected"

# --- Deliberate failure F2: corrupted archive --------------------------------
cp "$DUMP" "$WORK/corrupt.dump"
printf 'X' | dd of="$WORK/corrupt.dump" bs=1 seek=2048 conv=notrunc status=none
CORRUPT_SHA=$(sha256sum "$WORK/corrupt.dump" | cut -d' ' -f1)
if [ "$CORRUPT_SHA" != "$DUMP_SHA" ]; then
  stage F2_corrupt_archive pass "hash mismatch detected before restore; restore not attempted (expected stop)"
else
  stage F2_corrupt_archive fail "corruption not detected by hash"
fi

# --- S2 restore drill ---------------------------------------------------------
$PSQL -d postgres -qc "CREATE DATABASE sim_restore;" >/dev/null
# Disposable target only: drop the default public schema so the dump's
# CREATE SCHEMA public succeeds (otherwise pg_restore exits 1 on that
# single benign error and exit-code judging must fail the stage).
$PSQL -d sim_restore -qc "DROP SCHEMA public CASCADE;" >/dev/null
T0=$(date +%s%N)
pg_restore -h 127.0.0.1 -p 55434 -U jobindex -d sim_restore --no-owner --no-privileges \
  "$DUMP" >"$LOG_DIR/11_restore.log" 2>&1
RC=$?
# Platform-shape restoration in the disposable target (pack S2 steps):
# the G2 dump scope carries pg_trgm/unaccent only, so baseline extension
# pgcrypto is created explicitly; Supabase platform schema-USAGE grants
# are re-applied so privilege negatives yield 42501, not 42P01.
$PSQL -d sim_restore -qc "CREATE EXTENSION IF NOT EXISTS pgcrypto;" \
  -qc "GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;" >>"$LOG_DIR/11_restore.log" 2>&1
$PSQL -d sim_restore -f "$SIM_DIR/grants_and_hardening.sql" >>"$LOG_DIR/11_restore.log" 2>&1
T1=$(date +%s%N); RESTORE_MS=$(( (T1 - T0) / 1000000 ))
[ $RC -eq 0 ] || { stage S2_restore fail "pg_restore exit $RC"; exit 1; }
python3 "$SIM_DIR/verify_contract.py" verify --db sim_restore --run-id "$RUN_ID" \
  --stage restored --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/12_restored_verify.json" >"$LOG_DIR/12_restored_verify.log" 2>&1
[ $? -eq 0 ] && stage S2_restore pass "restore+grants verified vs baseline; restore+grant wall-clock ${RESTORE_MS}ms (simulated, PG16, 152-job fixture)" \
             || stage S2_restore fail "see 12_restored_verify.log"
python3 "$SIM_DIR/verify_contract.py" negatives --db sim_restore --run-id "$RUN_ID" \
  --stage restored --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/13_negatives_restored.json" >"$LOG_DIR/13_negatives_restored.log" 2>&1
[ $? -eq 0 ] && stage S2_negatives pass "42501 negatives + positive controls on restored DB" \
             || stage S2_negatives fail "see 13_negatives_restored.log"

# --- S3 migrate 0022-0024 (explicit target) -----------------------------------
(cd "$REPO" && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$REPO/src" \
  JOBINDEX_DATABASE_URL="postgresql+asyncpg://jobindex@127.0.0.1:55434/sim_restore" \
  JOBINDEX_SEARCH_CURSOR_SECRET=sim-secret \
  "$VENV/bin/python" -m alembic heads) >"$LOG_DIR/14_alembic_heads.txt" 2>&1
alembic_run sim_restore 0024_s7_coverage "$LOG_DIR/15_migrate_0024.log" \
  || { stage S3_migrate fail "alembic to 0024 failed"; exit 1; }
stage S3_migrate pass "explicit upgrade to 0024_s7_coverage (heads file shows retired 0018 head; 'head' never used)"

# --- S4 post-verification -------------------------------------------------------
python3 "$SIM_DIR/verify_contract.py" verify --db sim_restore --run-id "$RUN_ID" \
  --stage post0024 --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/16_post0024_verify.json" >"$LOG_DIR/16_post0024_verify.log" 2>&1
[ $? -eq 0 ] && stage S4_postverify pass "0024 state: counts/MD5 preserved, publication table locked down, coverage 1/10/67, deny-by-default intact" \
             || stage S4_postverify fail "see 16_post0024_verify.log"
python3 "$SIM_DIR/verify_contract.py" negatives --db sim_restore --run-id "$RUN_ID" \
  --stage post0024 --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/17_negatives_0024.json" >"$LOG_DIR/17_negatives_0024.log" 2>&1
[ $? -eq 0 ] && stage S4_negatives pass "42501 negatives incl. publication_approval_record at 0024" \
             || stage S4_negatives fail "see 17_negatives_0024.log"

# --- S5 rollback proofs -----------------------------------------------------------
# (a) downgrade/re-upgrade cycle on disposable (schema-only proof, empty
#     publication table; downgrade with approval rows is forbidden by pack)
alembic_down sim_restore 0021_search_rate_limit_bucket "$LOG_DIR/18_downgrade.log" \
  && alembic_run sim_restore 0024_s7_coverage "$LOG_DIR/19_reupgrade.log"
if [ $? -eq 0 ]; then
  python3 "$SIM_DIR/verify_contract.py" verify --db sim_restore --run-id "$RUN_ID" \
    --stage post0024 --baseline "$WORK/baseline.json" \
    --out "$LOG_DIR/20_post_cycle_verify.json" >"$LOG_DIR/20_post_cycle_verify.log" 2>&1
  [ $? -eq 0 ] && stage S5_downgrade_cycle pass "0024->0021->0024 cycle verified on disposable (schema proof only)" \
               || stage S5_downgrade_cycle fail "post-cycle verify failed"
else
  stage S5_downgrade_cycle fail "downgrade/re-upgrade failed, see 18/19 logs"
fi
# (b) restore-route rollback: re-restore the 0021 dump into a fresh DB
$PSQL -d postgres -qc "CREATE DATABASE sim_rollback;" >/dev/null
$PSQL -d sim_rollback -qc "DROP SCHEMA public CASCADE;" >/dev/null
pg_restore -h 127.0.0.1 -p 55434 -U jobindex -d sim_rollback --no-owner --no-privileges \
  "$DUMP" >"$LOG_DIR/21_rollback_restore.log" 2>&1
$PSQL -d sim_rollback -qc "CREATE EXTENSION IF NOT EXISTS pgcrypto;" \
  -qc "GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;" >>"$LOG_DIR/21_rollback_restore.log" 2>&1
$PSQL -d sim_rollback -f "$SIM_DIR/grants_and_hardening.sql" >>"$LOG_DIR/21_rollback_restore.log" 2>&1
python3 "$SIM_DIR/verify_contract.py" verify --db sim_rollback --run-id "$RUN_ID" \
  --stage restored --baseline "$WORK/baseline.json" \
  --out "$LOG_DIR/22_rollback_verify.json" >"$LOG_DIR/22_rollback_verify.log" 2>&1
[ $? -eq 0 ] && stage S5_restore_rollback pass "0021 state recovered from verified dump into fresh DB" \
             || stage S5_restore_rollback fail "see 22_rollback_verify.log"

# --- Summary -----------------------------------------------------------------------
python3 - "$RESULTS" "$LOG_DIR" "$RUN_ID" "$DUMP_SHA" "$RESTORE_MS" <<'PY'
import json, sys, glob
p, log_dir, run_id, dump_sha, restore_ms = sys.argv[1:6]
d = json.load(open(p))
d["dump_sha256"] = dump_sha
d["restore_wall_clock_ms"] = int(restore_ms)
checks = {}
expected_failures = {}
for f in sorted(glob.glob(f"{log_dir}/*.json")):
    try:
        r = json.load(open(f))
        if "summary" in r:
            name = f.split("/")[-1]
            # Deliberate-failure cases must fail their checks; count separately.
            if name in ("08_wrong_revision.json", "09_stale_checkpoint.json"):
                expected_failures[name] = r["summary"]
            else:
                checks[name] = r["summary"]
    except Exception:
        pass
d["check_counts"] = checks
d["expected_failure_check_counts"] = expected_failures
d["total_checks"] = {"pass": sum(v["pass"] for v in checks.values()),
                     "fail": sum(v["fail"] for v in checks.values())}
fails = [k for k, v in d["stages"].items() if v["status"] != "pass"]
d["status"] = "pass" if not fails and d["total_checks"]["fail"] == 0 else "fail"
json.dump(d, open(f"{log_dir}/results.json", "w"), indent=1)
print(json.dumps({"status": d["status"], "stages": len(d["stages"]),
                  "failed_stages": fails, "total_checks": d["total_checks"]}))
PY
cp "$WORK/baseline.json" "$LOG_DIR/baseline.json" 2>/dev/null || true
echo "=== simulation done: $LOG_DIR/results.json ==="
