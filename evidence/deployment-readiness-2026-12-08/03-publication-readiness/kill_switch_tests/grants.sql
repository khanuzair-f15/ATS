-- S1-style least-privilege grants for the disposable kill-switch DB.
-- Mirrors .github/workflows/s1-postgresql-verification.yml grant block
-- (repo HEAD 42d1d16), applied AFTER alembic upgrade to 0024_s7_coverage.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
    CREATE ROLE search_reader LOGIN PASSWORD 'search_reader';
    CREATE ROLE search_limiter LOGIN PASSWORD 'search_limiter';
  END IF;
END
$$;
REVOKE ALL ON SCHEMA public FROM search_reader;
GRANT USAGE ON SCHEMA public TO search_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader;
GRANT SELECT (key, display_name) ON platform TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON source TO search_reader;
GRANT USAGE ON SCHEMA public TO search_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON search_rate_limit_bucket TO search_limiter;
DO $$ BEGIN
  IF has_table_privilege('search_reader', 'publication_approval_record', 'SELECT') THEN
    RAISE EXCEPTION 'search_reader can read publication approval records';
  END IF;
  IF has_table_privilege('search_limiter', 'publication_approval_record', 'SELECT') THEN
    RAISE EXCEPTION 'search_limiter can read publication approval records';
  END IF;
END $$;
DO $$ BEGIN
  IF has_table_privilege('search_reader', 'search_rate_limit_bucket', 'SELECT') THEN
    RAISE EXCEPTION 'search_reader can read rate-limit bucket';
  END IF;
  IF NOT has_table_privilege('search_limiter', 'search_rate_limit_bucket', 'INSERT') THEN
    RAISE EXCEPTION 'search_limiter lacks bucket INSERT';
  END IF;
END $$;
DO $$ BEGIN
  IF has_column_privilege('search_reader', 'source', 'config', 'SELECT') THEN
    RAISE EXCEPTION 'search_reader can read private source config';
  END IF;
END $$;
GRANT SELECT (
  id, title, company, company_normalized, city_raw, region_raw,
  country_code, location_raw, remote_status, employment_type,
  salary_min, salary_max, salary_currency, salary_period,
  salary_is_estimated, posted_at, first_seen_at, sort_at,
  origin_source_id, cluster_id, is_canonical, status,
  search_tsv_approved
) ON job TO search_reader;
GRANT SELECT (
  id, job_id, source_id, source_url, apply_urls,
  title_as_posted, location_as_posted, first_seen_at, last_seen_at,
  is_live
) ON job_occurrence TO search_reader;
ALTER ROLE search_reader SET statement_timeout = '10s';
ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s';
