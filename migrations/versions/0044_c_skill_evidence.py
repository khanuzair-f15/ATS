"""Track C skill evidence side (Gate 3a R-b, JI-PROMPT-2026-12-08-05).

Depends on R-a (``0033_c_skill_dictionary``): evidence
``skill_dict_version`` references the dictionary registry, and the
partial GIN index predicate is only meaningful once the registry
exists. PROVISIONAL NUMBERING as in R-a; the central registry
assigns permanent numbers at landing. Explicit-revision lineage
only; never bare ``alembic upgrade head``.

R-b touches the hot tables (C5 reservation text §2.2, reshaped by
S11 + VA + the Gate 3a schema duties):

- VA occurrence evidence: ``job_occurrence.skill_ids_enc`` (bytea,
  sorted IDs as LEB128 deltas; strict codec functions mirroring
  ``src/jobindex/skills/occurrence_codec.py``) plus extraction
  state columns. NULL enc = not extracted / M23-purged; empty
  bytea = success with no recognized skills.
- Derived union on ``job``: ``skill_ids`` int[] (GIN-indexed),
  provenance state/epoch/fingerprint, match eligibility, generated
  ``job_skill_count``. Eligibility implies provenance-current AND
  canonical-open at the CHECK layer.
- M23 permission basis columns on ``source`` (default
  ``restricted_no_retain``: fail closed until F permits a class).
- R1 stale-mark machinery: every eligibility-affecting mutation
  (both approval keys, M23 basis, occurrence lifecycle,
  description-hash change, dictionary flip) stale-marks affected
  jobs in the same transaction, jobs locked in id order (M17).
  ``skill_stale_mark_source`` replicates the application
  ``source_key_for`` escaping (``%`` -> ``%25``, ``-`` -> ``%2D``).
- R2 epoch enforcement: ``skill_provenance_epoch`` never decreases;
  transitions into ``current`` must CAS epoch to OLD+1; a naive
  current->stale write auto-bumps. Recompute write-back goes only
  through SECURITY DEFINER functions (expected-epoch CAS +
  active-dictionary pin inside).
- DEP-E-I7 seam: ``trg_a_job_canonical_seam`` clears eligibility,
  stale-marks and bumps the epoch in the same row write that
  closes/de-canonicalizes a job, before the eligibility CHECK
  evaluates (the CHECK is statement-boundary immediate; same
  transaction alone is insufficient). Recompute write-back clamps
  eligibility for non-servable canonical shapes.
- F-3B-2 dict-currency serving predicate in ``match_eligible_job``
  (only jobs materialized under the ACTIVE dictionary version are
  servable) and the partial GIN + stale indexes.
- F-3B-3 least-privilege ``skill_worker``: extraction-column UPDATE
  on occurrences only, no direct job UPDATE, RLS policies for the
  mf2-enabled tables; reader surface re-asserted (evidence and
  approval data stay unreachable to ``search_reader``).

Trigger ordering on ``job`` BEFORE UPDATE is alphabetical by name:
``job_first_seen_guard`` (0001) -> ``trg_a_job_canonical_seam`` ->
``trg_job_epoch_guard`` -> ``trg_job_hash_stale_mark``. The seam
bumps the epoch before the guard evaluates, so the guard does not
double-bump; the hash trigger runs last and bumps itself.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
disposable-DB tested locally (PG16 + PG17); hosted application
needs its own explicit approval. No extraction or publication is
activated by this schema.

Reversible: downgrade drops views, triggers, functions, indexes,
policies and the added columns in dependency order. Skill evidence
written after upgrade is discarded by the downgrade (the schema is
pre-activation; no production evidence exists yet).
"""
from __future__ import annotations

from alembic import op

revision = "0044_c_skill_evidence"
down_revision = "0043_c_skill_dictionary"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    # --- VA codec (strict; mirror occurrence_codec.py) -------------------
    """
    CREATE OR REPLACE FUNCTION public.skill_ids_enc_decode(p_enc bytea)
    RETURNS integer[] LANGUAGE plpgsql IMMUTABLE AS $$
    DECLARE
      result integer[] := '{}';
      current bigint := 0;
      idx integer := 0;
      n integer;
      byte_val integer;
      delta bigint;
      shift integer;
      varint_bytes integer;
    BEGIN
      IF p_enc IS NULL THEN RETURN NULL; END IF;
      n := octet_length(p_enc);
      WHILE idx < n LOOP
        delta := 0;
        shift := 0;
        varint_bytes := 0;
        LOOP
          IF idx >= n THEN
            RAISE EXCEPTION 'skill_ids_enc malformed: truncated varint at end of input';
          END IF;
          byte_val := get_byte(p_enc, idx);
          idx := idx + 1;
          varint_bytes := varint_bytes + 1;
          IF varint_bytes > 5 THEN
            RAISE EXCEPTION 'skill_ids_enc malformed: varint longer than 5 bytes overflows int32';
          END IF;
          delta := delta | ((byte_val & 127)::bigint << shift);
          shift := shift + 7;
          EXIT WHEN (byte_val & 128) = 0;
        END LOOP;
        IF varint_bytes > 1 AND delta < (1::bigint << (7 * (varint_bytes - 1))) THEN
          RAISE EXCEPTION 'skill_ids_enc malformed: non-canonical overlong varint for delta %', delta;
        END IF;
        IF delta = 0 THEN
          RAISE EXCEPTION 'skill_ids_enc malformed: zero delta (IDs must be positive and strictly increasing)';
        END IF;
        current := current + delta;
        IF current > 2147483647 THEN
          RAISE EXCEPTION 'skill_ids_enc malformed: cumulative skill_id % exceeds the int32 bound', current;
        END IF;
        result := result || current::integer;
      END LOOP;
      RETURN result;
    END $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_ids_enc_encode(p_ids integer[])
    RETURNS bytea LANGUAGE plpgsql IMMUTABLE AS $$
    DECLARE
      out bytea := '\\x'::bytea;
      previous integer := 0;
      sid integer;
      delta integer;
    BEGIN
      IF p_ids IS NULL THEN RETURN NULL; END IF;
      FOREACH sid IN ARRAY p_ids LOOP
        IF sid <= 0 THEN
          RAISE EXCEPTION 'skill_ids_enc_encode: skill_id must be positive, got %', sid;
        END IF;
        IF sid <= previous THEN
          RAISE EXCEPTION 'skill_ids_enc_encode: skill_ids must be strictly increasing, got % after %', sid, previous;
        END IF;
        delta := sid - previous;
        previous := sid;
        LOOP
          IF delta >= 128 THEN
            out := out || set_byte('\\x00'::bytea, 0, (delta & 127) | 128);
            delta := delta >> 7;
          ELSE
            out := out || set_byte('\\x00'::bytea, 0, delta);
            EXIT;
          END IF;
        END LOOP;
      END LOOP;
      RETURN out;
    END $$
    """,
    # --- occurrence evidence columns (VA final shape, no int[] stage) ----
    """
    ALTER TABLE public.job_occurrence
        ADD COLUMN skill_ids_enc bytea,
        ADD COLUMN skill_dict_version integer,
        ADD COLUMN skill_extraction_state text NOT NULL DEFAULT 'pending',
        ADD COLUMN skill_description_hash bytea,
        ADD COLUMN skill_attempts smallint NOT NULL DEFAULT 0,
        ADD COLUMN skill_next_retry_at timestamptz,
        ADD COLUMN skill_last_error_code text,
        ADD COLUMN skill_purge_required boolean NOT NULL DEFAULT false,
        ADD CONSTRAINT fk_job_occurrence_skill_dict_version FOREIGN KEY (skill_dict_version) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
        ADD CONSTRAINT ck_job_occurrence_skill_state CHECK (skill_extraction_state IN ('pending','success','success_none_recognized','failed_transient','failed_permanent','budget_deferred','unavailable_retryable','unavailable_terminal','permission_blocked','outdated')),
        ADD CONSTRAINT ck_job_occurrence_skill_hash CHECK (skill_description_hash IS NULL OR octet_length(skill_description_hash) = 16),
        ADD CONSTRAINT ck_job_occurrence_skill_attempts CHECK (skill_attempts BETWEEN 0 AND 5),
        ADD CONSTRAINT ck_job_occurrence_skill_error_code CHECK (skill_last_error_code IS NULL OR btrim(skill_last_error_code) <> ''),
        ADD CONSTRAINT ck_job_occurrence_skill_success_shape CHECK (
          (skill_extraction_state <> 'success' OR (skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) >= 1 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))
          AND (skill_extraction_state <> 'success_none_recognized' OR (skill_ids_enc IS NOT NULL AND octet_length(skill_ids_enc) = 0 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))),
        ADD CONSTRAINT ck_job_occurrence_skill_purge_shape CHECK (
          (NOT skill_purge_required OR skill_extraction_state = 'permission_blocked')
          AND (skill_extraction_state <> 'permission_blocked' OR skill_purge_required OR (skill_ids_enc IS NULL AND skill_description_hash IS NULL)))
    """,
    # --- derived union columns on job ------------------------------------
    """
    ALTER TABLE public.job
        ADD COLUMN skill_ids integer[],
        ADD COLUMN skill_dict_version integer,
        ADD COLUMN skill_provenance_state text NOT NULL DEFAULT 'stale',
        ADD COLUMN skill_provenance_epoch integer NOT NULL DEFAULT 0,
        ADD COLUMN skill_input_fingerprint bytea,
        ADD COLUMN skill_match_eligible boolean NOT NULL DEFAULT false,
        ADD COLUMN job_skill_count integer GENERATED ALWAYS AS (coalesce(cardinality(skill_ids), 0)) STORED,
        ADD CONSTRAINT fk_job_skill_dict_version FOREIGN KEY (skill_dict_version) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
        ADD CONSTRAINT ck_job_skill_provenance_state CHECK (skill_provenance_state IN ('current','stale','failed')),
        ADD CONSTRAINT ck_job_skill_provenance_epoch CHECK (skill_provenance_epoch >= 0),
        ADD CONSTRAINT ck_job_skill_fingerprint CHECK (skill_input_fingerprint IS NULL OR octet_length(skill_input_fingerprint) = 16),
        ADD CONSTRAINT ck_job_skill_current_shape CHECK (skill_provenance_state <> 'current' OR (skill_ids IS NOT NULL AND skill_dict_version IS NOT NULL AND skill_input_fingerprint IS NOT NULL)),
        ADD CONSTRAINT ck_job_skill_eligible_implies_current CHECK (NOT skill_match_eligible OR skill_provenance_state = 'current'),
        ADD CONSTRAINT ck_job_skill_eligible_implies_canonical_open CHECK (NOT skill_match_eligible OR (is_canonical AND status = 'open'))
    """,
    # --- M23 permission basis on source ----------------------------------
    """
    ALTER TABLE public.source
        ADD COLUMN skill_permission_basis text NOT NULL DEFAULT 'restricted_no_retain',
        ADD COLUMN skill_permission_evidence_ref text,
        ADD COLUMN skill_permission_updated_at timestamptz,
        ADD CONSTRAINT ck_source_skill_permission_basis CHECK (skill_permission_basis IN ('permitted','restricted_retain_no_use','restricted_no_retain')),
        ADD CONSTRAINT ck_source_skill_permission_evidence CHECK (skill_permission_basis <> 'permitted' OR (skill_permission_evidence_ref IS NOT NULL AND btrim(skill_permission_evidence_ref) <> ''))
    """,
    # --- evidence validation against the slim registry -------------------
    """
    CREATE OR REPLACE FUNCTION public.skill_ids_registry_check() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE bad integer;
    BEGIN
      IF NEW.skill_ids IS NULL OR cardinality(NEW.skill_ids) = 0 THEN RETURN NEW; END IF;
      IF NEW.skill_dict_version IS NULL THEN
        RAISE EXCEPTION 'skill_ids present without skill_dict_version';
      END IF;
      SELECT sid INTO bad FROM unnest(NEW.skill_ids) AS sid
       WHERE NOT EXISTS (SELECT 1 FROM public.skill_id_registry r
                          WHERE r.skill_id = sid
                            AND r.introduced_in <= NEW.skill_dict_version
                            AND (r.retired_in IS NULL OR r.retired_in > NEW.skill_dict_version))
       LIMIT 1;
      IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'skill_id % not valid for dict_version %', bad, NEW.skill_dict_version;
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_job_skill_ids_check
      BEFORE INSERT OR UPDATE OF skill_ids, skill_dict_version ON public.job
      FOR EACH ROW EXECUTE FUNCTION public.skill_ids_registry_check()
    """,
    """
    CREATE OR REPLACE FUNCTION public.job_occurrence_skill_ids_enc_registry_check()
    RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
      decoded integer[];
      bad integer;
    BEGIN
      IF NEW.skill_ids_enc IS NULL THEN RETURN NEW; END IF;
      decoded := public.skill_ids_enc_decode(NEW.skill_ids_enc);
      IF cardinality(decoded) = 0 THEN RETURN NEW; END IF;
      IF NEW.skill_dict_version IS NULL THEN
        RAISE EXCEPTION 'skill_ids_enc present without skill_dict_version';
      END IF;
      SELECT sid INTO bad FROM unnest(decoded) AS sid
       WHERE NOT EXISTS (SELECT 1 FROM public.skill_id_registry r
                          WHERE r.skill_id = sid
                            AND r.introduced_in <= NEW.skill_dict_version
                            AND (r.retired_in IS NULL OR r.retired_in > NEW.skill_dict_version))
       LIMIT 1;
      IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'skill_id % not valid for dict_version %', bad, NEW.skill_dict_version;
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_job_occurrence_skill_ids_enc_check
      BEFORE INSERT OR UPDATE OF skill_ids_enc, skill_dict_version ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.job_occurrence_skill_ids_enc_registry_check()
    """,
    # --- R1 stale-mark machinery (jobs locked in id order, M17) ----------
    # Stale-mark functions are SECURITY DEFINER (owner = migration role):
    # trigger-driven stale-marking is system machinery that must work for
    # every writer (skill_worker extraction writes, jobindex_worker
    # ingestion, approval recorders) without granting any of them direct
    # UPDATE on job. EXECUTE stays revoked from PUBLIC; direct calls by
    # non-owners are denied, trigger invocation is unaffected.
    """
    CREATE OR REPLACE FUNCTION public.skill_stale_mark_jobs(p_job_ids uuid[])
    RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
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
    END $$
    """,
    # source_key escaping mirrors jobindex.db.search.source_key_for:
    # platform '%' -> '%25', '-' -> '%2D', then '-' || tenant.
    """
    CREATE OR REPLACE FUNCTION public.skill_stale_mark_source(p_source_key text)
    RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
    DECLARE ids uuid[];
    BEGIN
      SELECT array_agg(DISTINCT o.job_id) INTO ids
        FROM public.job_occurrence o
        JOIN public.source s ON s.id = o.source_id
       WHERE replace(replace(s.platform_key, '%', '%25'), '-', '%2D') || '-' || s.tenant_key = p_source_key;
      IF ids IS NULL THEN RETURN 0; END IF;
      RETURN public.skill_stale_mark_jobs(ids);
    END $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_approval_stale_mark() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
    BEGIN
      PERFORM public.skill_stale_mark_source(NEW.source_key);
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_approval_stale_mark
      AFTER INSERT ON public.skill_approval_record
      FOR EACH ROW EXECUTE FUNCTION public.skill_approval_stale_mark()
    """,
    """
    CREATE TRIGGER trg_publication_approval_stale_mark
      AFTER INSERT ON public.publication_approval_record
      FOR EACH ROW EXECUTE FUNCTION public.skill_approval_stale_mark()
    """,
    """
    CREATE OR REPLACE FUNCTION public.source_permission_stale_mark() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
    BEGIN
      PERFORM public.skill_stale_mark_source(replace(replace(NEW.platform_key, '%', '%25'), '-', '%2D') || '-' || NEW.tenant_key);
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_source_permission_stale_mark
      AFTER UPDATE OF skill_permission_basis ON public.source
      FOR EACH ROW WHEN (OLD.skill_permission_basis IS DISTINCT FROM NEW.skill_permission_basis)
      EXECUTE FUNCTION public.source_permission_stale_mark()
    """,
    """
    CREATE OR REPLACE FUNCTION public.occurrence_stale_mark() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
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
    END $$
    """,
    """
    CREATE TRIGGER trg_occurrence_stale_mark_insert
      AFTER INSERT ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark()
    """,
    """
    CREATE TRIGGER trg_occurrence_stale_mark_update
      AFTER UPDATE OF is_live, skill_ids_enc, skill_dict_version,
        skill_extraction_state, skill_description_hash, skill_purge_required,
        apply_urls, job_id ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark()
    """,
    """
    CREATE TRIGGER trg_occurrence_stale_mark_delete
      AFTER DELETE ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark()
    """,
    """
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
    END $$
    """,
    """
    CREATE TRIGGER trg_job_hash_stale_mark
      BEFORE UPDATE OF description_hash ON public.job
      FOR EACH ROW EXECUTE FUNCTION public.job_hash_stale_mark()
    """,
    """
    CREATE OR REPLACE FUNCTION public.dict_flip_stale_mark() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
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
    END $$
    """,
    """
    CREATE TRIGGER trg_dict_flip_stale_mark
      AFTER UPDATE OF status ON public.skill_dictionary_version
      FOR EACH ROW EXECUTE FUNCTION public.dict_flip_stale_mark()
    """,
    # --- DEP-E-I7 seam: same-row-write eligibility clearance -------------
    """
    CREATE OR REPLACE FUNCTION public.job_canonical_seam() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT (NEW.is_canonical AND NEW.status = 'open') THEN
        NEW.skill_match_eligible := false;
        IF NEW.skill_provenance_state = 'current' THEN
          NEW.skill_provenance_state := 'stale';
          NEW.skill_provenance_epoch := OLD.skill_provenance_epoch + 1;
        END IF;
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_a_job_canonical_seam
      BEFORE UPDATE OF status, is_canonical ON public.job
      FOR EACH ROW EXECUTE FUNCTION public.job_canonical_seam()
    """,
    # --- R2 epoch enforcement --------------------------------------------
    """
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
    END $$
    """,
    """
    CREATE TRIGGER trg_job_epoch_guard
      BEFORE UPDATE ON public.job
      FOR EACH ROW EXECUTE FUNCTION public.job_epoch_guard()
    """,
    # --- serving view (F-3B-2 dict-currency predicate) + indexes ---------
    """
    CREATE VIEW public.match_eligible_job WITH (security_barrier = true) AS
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
                                 WHERE status = 'active')
    """,
    "GRANT SELECT ON public.match_eligible_job TO search_reader",
    """
    CREATE VIEW public.job_occurrence_decoded_skill_ids AS
    SELECT id, job_id, source_id, external_id, skill_extraction_state, skill_dict_version,
           public.skill_ids_enc_decode(skill_ids_enc) AS skill_ids
    FROM public.job_occurrence
    """,
    """
    CREATE INDEX job_skill_ids_gin ON public.job USING gin (skill_ids gin__int_ops)
        WHERE skill_provenance_state = 'current' AND skill_match_eligible
          AND status = 'open' AND is_canonical
    """,
    """
    CREATE INDEX job_skill_stale ON public.job (id)
        WHERE skill_provenance_state = 'stale' AND is_canonical
    """,
    # --- definer recompute write path (seam-clamped) ---------------------
    """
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
    END $$
    """,
    """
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
    END $$
    """,
    "REVOKE ALL ON FUNCTION public.skill_recompute_write(uuid, integer, integer[], integer, bytea, boolean) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_recompute_fail(uuid, integer) FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.skill_recompute_write(uuid, integer, integer[], integer, bytea, boolean) TO skill_worker",
    "GRANT EXECUTE ON FUNCTION public.skill_recompute_fail(uuid, integer) TO skill_worker",
    "REVOKE ALL ON FUNCTION public.skill_stale_mark_jobs(uuid[]) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_stale_mark_source(text) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_ids_enc_decode(bytea) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_ids_enc_encode(integer[]) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_ids_registry_check() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.job_occurrence_skill_ids_enc_registry_check() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_approval_stale_mark() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.source_permission_stale_mark() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.occurrence_stale_mark() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.job_hash_stale_mark() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.dict_flip_stale_mark() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.job_canonical_seam() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.job_epoch_guard() FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.skill_ids_enc_decode(bytea) TO skill_worker",
    "GRANT EXECUTE ON FUNCTION public.skill_ids_enc_encode(integer[]) TO skill_worker",
    # --- worker grants + RLS policies on mf2-enabled tables --------------
    """
    GRANT SELECT ON public.job, public.job_occurrence, public.source,
      public.publication_approval_record TO skill_worker
    """,
    "GRANT SELECT ON public.job_occurrence_decoded_skill_ids TO skill_worker",
    """
    GRANT UPDATE (skill_ids_enc, skill_dict_version, skill_extraction_state,
      skill_description_hash, skill_attempts, skill_next_retry_at,
      skill_last_error_code, skill_purge_required)
      ON public.job_occurrence TO skill_worker
    """,
    "CREATE POLICY job_skill_worker_select ON public.job FOR SELECT TO skill_worker USING (true)",
    "CREATE POLICY job_occurrence_skill_worker_select ON public.job_occurrence FOR SELECT TO skill_worker USING (true)",
    "CREATE POLICY job_occurrence_skill_worker_update ON public.job_occurrence FOR UPDATE TO skill_worker USING (true) WITH CHECK (true)",
    "CREATE POLICY source_skill_worker_select ON public.source FOR SELECT TO skill_worker USING (true)",
    "CREATE POLICY publication_approval_record_skill_worker_select ON public.publication_approval_record FOR SELECT TO skill_worker USING (true)",
    # Reader surface re-asserted after the new objects exist.
    "REVOKE ALL ON public.job_occurrence_decoded_skill_ids FROM PUBLIC, search_reader",
    "REVOKE ALL ON public.skill_approval_record FROM PUBLIC, search_reader",
    # Data API roles hold nothing on the new views/functions either
    # (SEC-2026-12-11-01; hosted default ACLs would otherwise grant
    # anon/authenticated/service_role at creation time, including
    # EXECUTE on the SECURITY DEFINER recompute path).
    """
    DO $$
    DECLARE r text;
    BEGIN
        FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
                EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
                EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);
            END IF;
        END LOOP;
    END $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP POLICY IF EXISTS publication_approval_record_skill_worker_select ON public.publication_approval_record",
    "DROP POLICY IF EXISTS source_skill_worker_select ON public.source",
    "DROP POLICY IF EXISTS job_occurrence_skill_worker_update ON public.job_occurrence",
    "DROP POLICY IF EXISTS job_occurrence_skill_worker_select ON public.job_occurrence",
    "DROP POLICY IF EXISTS job_skill_worker_select ON public.job",
    "DROP VIEW IF EXISTS public.job_occurrence_decoded_skill_ids",
    "DROP VIEW IF EXISTS public.match_eligible_job",
    "DROP INDEX IF EXISTS public.job_skill_stale",
    "DROP INDEX IF EXISTS public.job_skill_ids_gin",
    "DROP TRIGGER IF EXISTS trg_job_epoch_guard ON public.job",
    "DROP TRIGGER IF EXISTS trg_a_job_canonical_seam ON public.job",
    "DROP TRIGGER IF EXISTS trg_job_hash_stale_mark ON public.job",
    "DROP TRIGGER IF EXISTS trg_dict_flip_stale_mark ON public.skill_dictionary_version",
    "DROP TRIGGER IF EXISTS trg_occurrence_stale_mark_delete ON public.job_occurrence",
    "DROP TRIGGER IF EXISTS trg_occurrence_stale_mark_update ON public.job_occurrence",
    "DROP TRIGGER IF EXISTS trg_occurrence_stale_mark_insert ON public.job_occurrence",
    "DROP TRIGGER IF EXISTS trg_source_permission_stale_mark ON public.source",
    "DROP TRIGGER IF EXISTS trg_publication_approval_stale_mark ON public.publication_approval_record",
    "DROP TRIGGER IF EXISTS trg_skill_approval_stale_mark ON public.skill_approval_record",
    "DROP TRIGGER IF EXISTS trg_job_occurrence_skill_ids_enc_check ON public.job_occurrence",
    "DROP TRIGGER IF EXISTS trg_job_skill_ids_check ON public.job",
    "DROP FUNCTION IF EXISTS public.skill_recompute_write(uuid, integer, integer[], integer, bytea, boolean)",
    "DROP FUNCTION IF EXISTS public.skill_recompute_fail(uuid, integer)",
    "DROP FUNCTION IF EXISTS public.job_epoch_guard()",
    "DROP FUNCTION IF EXISTS public.job_canonical_seam()",
    "DROP FUNCTION IF EXISTS public.dict_flip_stale_mark()",
    "DROP FUNCTION IF EXISTS public.job_hash_stale_mark()",
    "DROP FUNCTION IF EXISTS public.occurrence_stale_mark()",
    "DROP FUNCTION IF EXISTS public.source_permission_stale_mark()",
    "DROP FUNCTION IF EXISTS public.skill_approval_stale_mark()",
    "DROP FUNCTION IF EXISTS public.skill_stale_mark_source(text)",
    "DROP FUNCTION IF EXISTS public.skill_stale_mark_jobs(uuid[])",
    "DROP FUNCTION IF EXISTS public.job_occurrence_skill_ids_enc_registry_check()",
    "DROP FUNCTION IF EXISTS public.skill_ids_registry_check()",
    """
    ALTER TABLE public.source
        DROP CONSTRAINT IF EXISTS ck_source_skill_permission_evidence,
        DROP CONSTRAINT IF EXISTS ck_source_skill_permission_basis,
        DROP COLUMN IF EXISTS skill_permission_updated_at,
        DROP COLUMN IF EXISTS skill_permission_evidence_ref,
        DROP COLUMN IF EXISTS skill_permission_basis
    """,
    """
    ALTER TABLE public.job
        DROP CONSTRAINT IF EXISTS ck_job_skill_eligible_implies_canonical_open,
        DROP CONSTRAINT IF EXISTS ck_job_skill_eligible_implies_current,
        DROP CONSTRAINT IF EXISTS ck_job_skill_current_shape,
        DROP CONSTRAINT IF EXISTS ck_job_skill_fingerprint,
        DROP CONSTRAINT IF EXISTS ck_job_skill_provenance_epoch,
        DROP CONSTRAINT IF EXISTS ck_job_skill_provenance_state,
        DROP CONSTRAINT IF EXISTS fk_job_skill_dict_version,
        DROP COLUMN IF EXISTS job_skill_count,
        DROP COLUMN IF EXISTS skill_match_eligible,
        DROP COLUMN IF EXISTS skill_input_fingerprint,
        DROP COLUMN IF EXISTS skill_provenance_epoch,
        DROP COLUMN IF EXISTS skill_provenance_state,
        DROP COLUMN IF EXISTS skill_dict_version,
        DROP COLUMN IF EXISTS skill_ids
    """,
    """
    ALTER TABLE public.job_occurrence
        DROP CONSTRAINT IF EXISTS ck_job_occurrence_skill_purge_shape,
        DROP CONSTRAINT IF EXISTS ck_job_occurrence_skill_success_shape,
        DROP CONSTRAINT IF EXISTS ck_job_occurrence_skill_error_code,
        DROP CONSTRAINT IF EXISTS ck_job_occurrence_skill_attempts,
        DROP CONSTRAINT IF EXISTS ck_job_occurrence_skill_hash,
        DROP CONSTRAINT IF EXISTS ck_job_occurrence_skill_state,
        DROP CONSTRAINT IF EXISTS fk_job_occurrence_skill_dict_version,
        DROP COLUMN IF EXISTS skill_purge_required,
        DROP COLUMN IF EXISTS skill_last_error_code,
        DROP COLUMN IF EXISTS skill_next_retry_at,
        DROP COLUMN IF EXISTS skill_attempts,
        DROP COLUMN IF EXISTS skill_description_hash,
        DROP COLUMN IF EXISTS skill_extraction_state,
        DROP COLUMN IF EXISTS skill_dict_version,
        DROP COLUMN IF EXISTS skill_ids_enc
    """,
    "DROP FUNCTION IF EXISTS public.skill_ids_enc_encode(integer[])",
    "DROP FUNCTION IF EXISTS public.skill_ids_enc_decode(bytea)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
