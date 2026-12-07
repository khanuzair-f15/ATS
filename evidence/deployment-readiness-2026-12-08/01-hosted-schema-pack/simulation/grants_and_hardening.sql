-- Simulation grant set: S1 workflow grant block (repo
-- .github/workflows/s1-postgresql-verification.yml, "Create least-privilege
-- search role for tests") followed by the G5b security hardening
-- (integration/phase_g/g5b_security_hardening.sql), verbatim except:
-- (1) the publication_approval_record guard is wrapped in a to_regclass
--     check so the same file applies at revision 0021 (table absent) and
--     at 0024; S1 runs it only at 0024.
-- Roles anon/authenticated/service_role/search_reader/search_limiter are
-- created by run_simulation.sh at cluster level (hosted: Supabase platform
-- roles + G4/G5-created runtime roles). Evidence class: simulated.

REVOKE ALL ON SCHEMA public FROM search_reader;
GRANT USAGE ON SCHEMA public TO search_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader;
GRANT SELECT (key, display_name) ON platform TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON source TO search_reader;
GRANT USAGE ON SCHEMA public TO search_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON search_rate_limit_bucket TO search_limiter;
DO $$ BEGIN
  IF to_regclass('public.publication_approval_record') IS NOT NULL THEN
    IF has_table_privilege('search_reader', 'publication_approval_record', 'SELECT') THEN
      RAISE EXCEPTION 'search_reader can read publication approval records';
    END IF;
    IF has_table_privilege('search_limiter', 'publication_approval_record', 'SELECT') THEN
      RAISE EXCEPTION 'search_limiter can read publication approval records';
    END IF;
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

-- G5b security hardening (verbatim from integration/phase_g/g5b_security_hardening.sql)
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT c.relname, c.relkind
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'S', 'f', 'p')
    LOOP
        EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', r.relname);
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon', r.relname);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM authenticated', r.relname);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE format('REVOKE ALL ON TABLE public.%I FROM service_role', r.relname);
        END IF;
        IF r.relkind IN ('r', 'p') THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.relname);
        END IF;
    END LOOP;
END $$;

DROP POLICY IF EXISTS search_reader_select ON public.job;
CREATE POLICY search_reader_select ON public.job
    FOR SELECT TO search_reader USING (true);
DROP POLICY IF EXISTS search_reader_select ON public.job_occurrence;
CREATE POLICY search_reader_select ON public.job_occurrence
    FOR SELECT TO search_reader USING (true);
DROP POLICY IF EXISTS search_reader_select ON public.source;
CREATE POLICY search_reader_select ON public.source
    FOR SELECT TO search_reader USING (true);
DROP POLICY IF EXISTS search_reader_select ON public.platform;
CREATE POLICY search_reader_select ON public.platform
    FOR SELECT TO search_reader USING (true);
DROP POLICY IF EXISTS search_limiter_all ON public.search_rate_limit_bucket;
CREATE POLICY search_limiter_all ON public.search_rate_limit_bucket
    FOR ALL TO search_limiter USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE
    ON TABLE public.search_rate_limit_bucket TO search_limiter;
GRANT USAGE ON SCHEMA public TO search_limiter;

ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM service_role;
    END IF;
END $$;
