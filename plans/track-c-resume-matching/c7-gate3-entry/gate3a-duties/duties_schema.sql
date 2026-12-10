-- Gate 3a schema duties (F-3B-1/2/3/5): spec-schema delta. SPEC
-- BUILD ONLY -- not a migration; no Alembic revision is authored
-- here (central reservation pending). Disposable clusters only.
-- Apply AFTER s11/design/s11_schema.sql AND
-- va/schema/va_schema_delta.sql.
--
-- Duties implemented (Uzair directive 2026-12-09):
--   R1 (F-3B-1): every eligibility-affecting mutation stale-marks
--     affected jobs IN THE SAME TRANSACTION (triggers below), so the
--     serving predicate excludes revoked skills from the mutation's
--     commit onward, before any recompute runs.
--   R2 (F-3B-5): every stale-mark advances skill_provenance_epoch,
--     enforced by the epoch trigger even for naive writers that set
--     'stale' without bumping; recompute write-back must CAS
--     epoch = OLD+1 exactly, so outdated recomputation cannot
--     reintroduce revoked/purged skills.
--   F-3B-2: match_eligible_job gains a dict-currency predicate
--     (skill_dict_version = active version); a dictionary flip also
--     stale-marks every job materialized under another version.
--   F-3B-3: least-privilege skill_worker role; job skill columns
--     are writable ONLY through SECURITY DEFINER recompute
--     functions (epoch CAS + active-pin check inside); reader grant
--     surface re-asserted after VA objects exist.
\set ON_ERROR_STOP on

-- ===== R1/R2: stale-mark machinery =====
-- Lock-order clause: jobs are locked in id order (frozen M17 order:
-- source/approval -> job ORDER BY id -> occurrences ORDER BY id).
-- The loop form (not a bare UPDATE ... IN) is what guarantees the
-- lock acquisition order.
CREATE OR REPLACE FUNCTION public.skill_stale_mark_jobs(p_job_ids uuid[])
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE jid uuid; n integer := 0;
BEGIN
  FOR jid IN SELECT DISTINCT x FROM unnest(p_job_ids) AS x ORDER BY x LOOP
    UPDATE public.job
       SET skill_provenance_state = 'stale',
           skill_match_eligible = false,
           skill_provenance_epoch = skill_provenance_epoch + 1
     WHERE id = jid;
    IF FOUND THEN n := n + 1; END IF;
  END LOOP;
  RETURN n;
END $$;

CREATE OR REPLACE FUNCTION public.skill_stale_mark_source(p_source_key text)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE ids uuid[];
BEGIN
  SELECT array_agg(DISTINCT o.job_id) INTO ids
    FROM public.job_occurrence o
    JOIN public.source s ON s.id = o.source_id
   WHERE s.platform_key || '-' || s.tenant_key = p_source_key;
  IF ids IS NULL THEN RETURN 0; END IF;
  RETURN public.skill_stale_mark_jobs(ids);
END $$;

-- Approval writes (both keys): any decision is eligibility-affecting
-- (revoke removes influence; grant changes the union a current
-- materialization must reflect), so both stale-mark in-tx.
CREATE OR REPLACE FUNCTION public.skill_approval_stale_mark() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM public.skill_stale_mark_source(NEW.source_key);
  RETURN NEW;
END $$;
CREATE TRIGGER trg_skill_approval_stale_mark
  AFTER INSERT ON public.skill_approval_record
  FOR EACH ROW EXECUTE FUNCTION public.skill_approval_stale_mark();
CREATE TRIGGER trg_publication_approval_stale_mark
  AFTER INSERT ON public.publication_approval_record
  FOR EACH ROW EXECUTE FUNCTION public.skill_approval_stale_mark();

-- M23 permission-basis change (either direction).
CREATE OR REPLACE FUNCTION public.source_permission_stale_mark() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM public.skill_stale_mark_source(NEW.platform_key || '-' || NEW.tenant_key);
  RETURN NEW;
END $$;
CREATE TRIGGER trg_source_permission_stale_mark
  AFTER UPDATE OF skill_permission_basis ON public.source
  FOR EACH ROW WHEN (OLD.skill_permission_basis IS DISTINCT FROM NEW.skill_permission_basis)
  EXECUTE FUNCTION public.source_permission_stale_mark();

-- Occurrence evidence lifecycle: insert / eligibility-affecting
-- update / delete stale-marks the owning job in-tx.
CREATE OR REPLACE FUNCTION public.occurrence_stale_mark() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    PERFORM public.skill_stale_mark_jobs(ARRAY[OLD.job_id]);
    RETURN OLD;
  END IF;
  PERFORM public.skill_stale_mark_jobs(ARRAY[NEW.job_id]);
  IF TG_OP = 'UPDATE' AND OLD.job_id IS DISTINCT FROM NEW.job_id THEN
    PERFORM public.skill_stale_mark_jobs(ARRAY[OLD.job_id]);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_occurrence_stale_mark_insert
  AFTER INSERT ON public.job_occurrence
  FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark();
CREATE TRIGGER trg_occurrence_stale_mark_update
  AFTER UPDATE OF is_live, skill_ids_enc, skill_dict_version,
    skill_extraction_state, skill_description_hash, skill_purge_required,
    apply_urls, job_id ON public.job_occurrence
  FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark();
CREATE TRIGGER trg_occurrence_stale_mark_delete
  AFTER DELETE ON public.job_occurrence
  FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark();

-- Job description-hash change stale-marks the job itself.
CREATE OR REPLACE FUNCTION public.job_hash_stale_mark() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.description_hash IS DISTINCT FROM OLD.description_hash
     AND NEW.skill_provenance_state = 'current' THEN
    NEW.skill_provenance_state := 'stale';
    NEW.skill_match_eligible := false;
    NEW.skill_provenance_epoch := OLD.skill_provenance_epoch + 1;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_job_hash_stale_mark
  BEFORE UPDATE OF description_hash ON public.job
  FOR EACH ROW EXECUTE FUNCTION public.job_hash_stale_mark();

-- Dictionary flip: stale-mark every job materialized under a
-- different version (the F-3B-2 currency predicate below also
-- excludes them from serving immediately; the stale-mark fences
-- in-flight pinned recomputes via the epoch bump).
CREATE OR REPLACE FUNCTION public.dict_flip_stale_mark() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE ids uuid[];
BEGIN
  IF NEW.status = 'active' AND OLD.status <> 'active' THEN
    SELECT array_agg(id) INTO ids FROM public.job
     WHERE skill_dict_version IS NOT NULL
       AND skill_dict_version <> NEW.dict_version;
    IF ids IS NOT NULL THEN
      PERFORM public.skill_stale_mark_jobs(ids);
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_dict_flip_stale_mark
  AFTER UPDATE OF status ON public.skill_dictionary_version
  FOR EACH ROW EXECUTE FUNCTION public.dict_flip_stale_mark();

-- ===== R2: epoch enforcement =====
-- (a) epoch never decreases. (b) a transition into 'current' from
-- 'stale'/'failed' must set epoch = OLD+1 exactly (the CAS token
-- moves once per materialization; a stale writer carrying an old
-- expected epoch cannot satisfy this after any intervening bump
-- when combined with the write function's expected-epoch check).
-- (c) a transition current->stale auto-bumps epoch if the writer
-- forgot (naive stale-mark cannot leave the CAS token unchanged).
CREATE OR REPLACE FUNCTION public.job_epoch_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.skill_provenance_epoch < OLD.skill_provenance_epoch THEN
    RAISE EXCEPTION 'skill_provenance_epoch must not decrease (% -> %)',
      OLD.skill_provenance_epoch, NEW.skill_provenance_epoch;
  END IF;
  IF NEW.skill_provenance_state = 'current'
     AND OLD.skill_provenance_state <> 'current'
     AND NEW.skill_provenance_epoch <> OLD.skill_provenance_epoch + 1 THEN
    RAISE EXCEPTION 'recompute write-back must CAS epoch to OLD+1 (% -> %)',
      OLD.skill_provenance_epoch, NEW.skill_provenance_epoch;
  END IF;
  IF NEW.skill_provenance_state = 'stale'
     AND OLD.skill_provenance_state = 'current'
     AND NEW.skill_provenance_epoch = OLD.skill_provenance_epoch THEN
    NEW.skill_provenance_epoch := OLD.skill_provenance_epoch + 1;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_job_epoch_guard
  BEFORE UPDATE ON public.job
  FOR EACH ROW EXECUTE FUNCTION public.job_epoch_guard();

-- ===== F-3B-2: dict-currency serving predicate =====
-- Serving fails closed across a dictionary bump even before the
-- flip stale-mark recomputes: only jobs materialized under the
-- ACTIVE dictionary version are servable. (The partial GIN index
-- predicate remains a subset of the view predicate, so index
-- usability is preserved; the currency subquery is a one-row
-- unique-index lookup.)
CREATE OR REPLACE VIEW public.match_eligible_job WITH (security_barrier = true) AS
SELECT id, title, company, company_normalized, city_raw, region_raw,
       country_code, location_raw, remote_status, employment_type,
       salary_min, salary_max, salary_currency, salary_period,
       salary_is_estimated, posted_at, first_seen_at, sort_at,
       origin_source_id, is_canonical, status,
       skill_ids, skill_dict_version, job_skill_count
FROM public.job
WHERE skill_provenance_state = 'current' AND skill_match_eligible
  AND status = 'open' AND is_canonical
  AND skill_dict_version = (SELECT dict_version
                              FROM public.skill_dictionary_version
                             WHERE status = 'active');
GRANT SELECT ON public.match_eligible_job TO search_reader;

-- ===== F-3B-3: worker role + definer write path =====
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'skill_worker') THEN
    CREATE ROLE skill_worker LOGIN;
  END IF;
END $$;

-- Recompute write-back: the ONLY path that may set a job 'current'.
-- CAS on expected epoch + active-pin check inside the function;
-- returns rows updated (0 = fenced out, fail closed).
CREATE OR REPLACE FUNCTION public.skill_recompute_write(
    p_job_id uuid, p_expected_epoch integer, p_union integer[],
    p_dict_version integer, p_fingerprint bytea, p_eligible boolean)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public AS $$
DECLARE n integer; active_v integer;
BEGIN
  SELECT dict_version INTO active_v FROM public.skill_dictionary_version
   WHERE status = 'active';
  IF active_v IS NULL OR p_dict_version IS NULL OR p_dict_version <> active_v THEN
    RETURN 0;  -- stale/absent pin: fail closed, never write mixed-version
  END IF;
  UPDATE public.job
     SET skill_ids = p_union,
         skill_dict_version = p_dict_version,
         skill_provenance_state = 'current',
         skill_provenance_epoch = skill_provenance_epoch + 1,
         skill_input_fingerprint = p_fingerprint,
         skill_match_eligible = p_eligible
   WHERE id = p_job_id AND skill_provenance_epoch = p_expected_epoch;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

CREATE OR REPLACE FUNCTION public.skill_recompute_fail(
    p_job_id uuid, p_expected_epoch integer)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public AS $$
DECLARE n integer;
BEGIN
  UPDATE public.job
     SET skill_provenance_state = 'failed',
         skill_match_eligible = false,
         skill_provenance_epoch = skill_provenance_epoch + 1
   WHERE id = p_job_id AND skill_provenance_epoch = p_expected_epoch;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

REVOKE ALL ON FUNCTION public.skill_recompute_write(uuid, integer, integer[], integer, bytea, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.skill_recompute_fail(uuid, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.skill_recompute_write(uuid, integer, integer[], integer, bytea, boolean) TO skill_worker;
GRANT EXECUTE ON FUNCTION public.skill_recompute_fail(uuid, integer) TO skill_worker;
REVOKE ALL ON FUNCTION public.skill_stale_mark_jobs(uuid[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.skill_stale_mark_source(text) FROM PUBLIC;

-- Worker reads: evidence + folds + basis (needed to compute unions);
-- worker writes: extraction columns on occurrences ONLY. No direct
-- UPDATE on job at all: materialization goes through the definer
-- functions; stale-marking is trigger-driven.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM skill_worker;
GRANT SELECT ON public.job, public.job_occurrence, public.source,
  public.skill_dictionary_version, public.skill_id_registry,
  public.skill_weights_epoch, public.skill_approval_record,
  public.publication_approval_record TO skill_worker;
GRANT SELECT ON public.job_occurrence_decoded_skill_ids TO skill_worker;
GRANT UPDATE (skill_ids_enc, skill_dict_version, skill_extraction_state,
  skill_description_hash, skill_attempts, skill_next_retry_at,
  skill_last_error_code, skill_purge_required)
  ON public.job_occurrence TO skill_worker;

-- RLS: the worker needs SELECT policies on the RLS-enabled tables
-- (grants alone return zero rows under RLS -- measured in D10).
CREATE POLICY skill_dictionary_version_worker ON public.skill_dictionary_version FOR SELECT TO skill_worker USING (true);
CREATE POLICY skill_id_registry_worker ON public.skill_id_registry FOR SELECT TO skill_worker USING (true);
CREATE POLICY skill_weights_epoch_worker ON public.skill_weights_epoch FOR SELECT TO skill_worker USING (true);
CREATE POLICY skill_approval_record_worker ON public.skill_approval_record FOR SELECT TO skill_worker USING (true);

-- Reader surface re-asserted AFTER VA objects exist (creation order
-- is not the control): decode view and evidence stay unreachable.
REVOKE ALL ON public.job_occurrence_decoded_skill_ids FROM PUBLIC, search_reader;
REVOKE ALL ON public.job_occurrence FROM PUBLIC, search_reader;
REVOKE ALL ON public.skill_approval_record FROM PUBLIC, search_reader;
REVOKE ALL ON public.publication_approval_record FROM PUBLIC, search_reader;
