#!/usr/bin/env bash
# Phase 1 verification (Track E workstream B): fresh test DBs, S1-mirrored
# search-role provisioning, targeted DB test files on PG16 + PG17 bonus.
set -u
REPO=~/workspace/jobindex-q22/repo-ji02-storage
EVID=~/workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/phase1
PY=~/workspace/jobindex-q22/venv/bin/python
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
export NO_PROXY=localhost,127.0.0.1
export PYTHONPATH=$REPO/src:$REPO
export JOBINDEX_USER_AGENT="JobIndexBot/0.1 (+https://example.invalid/jobindex; contact=ops@example.invalid)"
export JOBINDEX_SEARCH_CURSOR_SECRET='<disposable-local-only>'
cd "$REPO" || exit 1

roles_sql() {  # $1=psql bin, $2=port, $3=db ; mirrors S1 workflow role step
  "$1" -h 127.0.0.1 -p "$2" -U postgres -d "$3" -v ON_ERROR_STOP=1 -q <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
    CREATE ROLE search_reader LOGIN PASSWORD '<disposable-local-only>';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_limiter') THEN
    CREATE ROLE search_limiter LOGIN PASSWORD '<disposable-local-only>';
  END IF;
END $$;
REVOKE ALL ON SCHEMA public FROM search_reader;
GRANT USAGE ON SCHEMA public TO search_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader;
GRANT SELECT (key, display_name) ON platform TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON source TO search_reader;
GRANT USAGE ON SCHEMA public TO search_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON search_rate_limit_bucket TO search_limiter;
GRANT SELECT (id, title, company, company_normalized, city_raw, region_raw,
  country_code, location_raw, remote_status, employment_type,
  salary_min, salary_max, salary_currency, salary_period,
  salary_is_estimated, posted_at, first_seen_at, sort_at,
  origin_source_id, cluster_id, is_canonical, status,
  search_tsv_approved) ON job TO search_reader;
GRANT SELECT (id, job_id, source_id, source_url, apply_urls,
  title_as_posted, location_as_posted, first_seen_at, last_seen_at,
  is_live) ON job_occurrence TO search_reader;
ALTER ROLE search_reader SET statement_timeout = '10s';
ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s';
SQL
}

guard() {  # $1=psql bin $2=port $3=db $4=dd-suffix ; fail-closed identity
  # Two separate -c calls: CREATE DATABASE cannot share a transaction block
  # with the DO guard (single -c string = one implicit transaction).
  "$1" -h 127.0.0.1 -p "$2" -U postgres -d postgres -v ON_ERROR_STOP=1 -qAtc \
    "DO \$\$ BEGIN IF current_setting('port') <> '$2' OR current_setting('data_directory') NOT LIKE '%$4' THEN RAISE EXCEPTION 'identity mismatch'; END IF; END \$\$;" && \
  "$1" -h 127.0.0.1 -p "$2" -U postgres -d postgres -v ON_ERROR_STOP=1 -qAtc \
    "CREATE DATABASE $3;"
}

# ---- PG16 ----
PSQL16=/usr/lib/postgresql/16/bin/psql
guard "$PSQL16" 55442 jobindex_retention_phase1_verify harness/pg16-fresh || exit 1
export JOBINDEX_DATABASE_URL="postgresql+asyncpg://postgres@127.0.0.1:55442/jobindex_retention_phase1_verify"
export JOBINDEX_SEARCH_DATABASE_URL="postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55442/jobindex_retention_phase1_verify"
"$PY" -m alembic upgrade 0024_s7_coverage > "$EVID/alembic_verify_pg16.log" 2>&1 || exit 1
roles_sql "$PSQL16" 55442 jobindex_retention_phase1_verify || exit 1
"$PY" -m pytest tests/db/test_retention_p2.py tests/db/test_invariants.py tests/db/test_search.py -q -p no:cacheprovider > "$EVID/verify_pg16.log" 2>&1
echo "pg16_pytest_exit=$?" >> "$EVID/verify_pg16.log"
tail -3 "$EVID/verify_pg16.log"

# ---- PG17 bonus ----
PSQL17=/usr/lib/postgresql/17/bin/psql
guard "$PSQL17" 55437 jobindex_retention_phase1_verify17 harness/pg17-fresh || exit 1
export JOBINDEX_DATABASE_URL="postgresql+asyncpg://postgres@127.0.0.1:55437/jobindex_retention_phase1_verify17"
export JOBINDEX_SEARCH_DATABASE_URL="postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55437/jobindex_retention_phase1_verify17"
"$PY" -m alembic upgrade 0024_s7_coverage > "$EVID/alembic_verify_pg17.log" 2>&1 || exit 1
roles_sql "$PSQL17" 55437 jobindex_retention_phase1_verify17 || exit 1
"$PY" -m pytest tests/db/test_retention_p2.py -q -p no:cacheprovider > "$EVID/verify_pg17.log" 2>&1
echo "pg17_pytest_exit=$?" >> "$EVID/verify_pg17.log"
tail -3 "$EVID/verify_pg17.log"
