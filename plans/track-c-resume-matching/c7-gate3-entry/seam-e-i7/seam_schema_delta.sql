-- DEP-E-I7 seam delta (E-R01 re-proof seam, E file 34 §6):
-- canonical-change hook INSIDE the persist transaction.
-- SPEC BUILD ONLY -- not a migration (central reservation pending).
-- Apply AFTER s11/design/s11_schema.sql, va/schema/va_schema_delta.sql
-- AND gate3a-duties/duties_schema.sql.
--
-- Problem: ck_job_skill_eligible_implies_canonical_open is an
-- immediate (non-deferrable) CHECK. An E persist statement that
-- closes / de-canonicalizes an eligible job violates it at that
-- statement boundary unless eligibility clears in the SAME row
-- write. "Same transaction" alone is insufficient (measured:
-- close-then-clear in one tx still aborts at the close statement).
--
-- Fix (C-owned, fires inside E's statement, no E code change):
-- a BEFORE UPDATE trigger on the canonical-shape columns that, in
-- the same row write, clears eligibility and stale-marks with an
-- epoch bump (R1+R2 composition). Trigger name sorts before
-- trg_job_epoch_guard so the guard sees the already-bumped epoch
-- and does not double-bump.
\set ON_ERROR_STOP on

CREATE OR REPLACE FUNCTION public.job_canonical_seam() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT (NEW.is_canonical AND NEW.status = 'open') THEN
    -- Canonical shape no longer servable: fail closed in this write.
    NEW.skill_match_eligible := false;
    IF NEW.skill_provenance_state = 'current' THEN
      NEW.skill_provenance_state := 'stale';
      NEW.skill_provenance_epoch := OLD.skill_provenance_epoch + 1;
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_a_job_canonical_seam
  BEFORE UPDATE OF status, is_canonical ON public.job
  FOR EACH ROW EXECUTE FUNCTION public.job_canonical_seam();

-- Recompute write-back: clamp eligibility for non-servable canonical
-- shapes instead of raising the CHECK (fail closed, clean 1-row
-- materialization; serving view excludes the job regardless).
-- Epoch CAS + active-pin behaviour unchanged from duties_schema.sql.
CREATE OR REPLACE FUNCTION public.skill_recompute_write(
    p_job_id uuid, p_expected_epoch integer, p_union integer[],
    p_dict_version integer, p_fingerprint bytea, p_eligible boolean)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public AS $$
DECLARE n integer; active_v integer; servable boolean;
BEGIN
  SELECT dict_version INTO active_v FROM public.skill_dictionary_version
   WHERE status = 'active';
  IF active_v IS NULL OR p_dict_version IS NULL OR p_dict_version <> active_v THEN
    RETURN 0;
  END IF;
  SELECT (is_canonical AND status = 'open') INTO servable
    FROM public.job WHERE id = p_job_id;
  IF servable IS NULL THEN RETURN 0; END IF;
  UPDATE public.job
     SET skill_ids = p_union,
         skill_dict_version = p_dict_version,
         skill_provenance_state = 'current',
         skill_provenance_epoch = skill_provenance_epoch + 1,
         skill_input_fingerprint = p_fingerprint,
         skill_match_eligible = p_eligible AND servable
   WHERE id = p_job_id AND skill_provenance_epoch = p_expected_epoch;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;
