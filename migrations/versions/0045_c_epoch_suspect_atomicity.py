"""Track C security remediation (Workstream E follow-up, RM-C-SEC).

PROVISIONAL NUMBERING: revision id ``0035_c_epoch_suspect_atomicity``
and ``down_revision`` ``0034_c_skill_evidence`` are authoring-time
positions; the central registry assigns the permanent number at
landing (renumber + rebase, then re-run lineage verification).
Explicit-revision lineage only; never bare ``alembic upgrade head``.

Closes the schema-layer findings from
``plans/track-c-resume-matching/c7-gate3-entry/sec-e/SECURITY_VERIFICATION_REPORT.md``:

- RM-C-SEC-01 (HIGH): epoch suspect-marking is atomic with
  revocation. A SECURITY DEFINER trigger set marks every undropped
  ``current``/``superseded`` weights epoch ``suspect``
  (``pre_suspect_status`` preserved) in the SAME transaction as any
  revoke-direction permission commit (skill/publication ``revoke``
  insert, M23 basis withdrawal from ``permitted``) or
  permission-shaped evidence removal (occurrence purge flag,
  transition to ``permission_blocked``, occurrence DELETE,
  ``source_id``/``job_id`` reassignment). ``skill_epoch_cursor_state``
  already maps ``suspect`` to unservable, so rarity weights computed
  over revoked evidence stop serving at the revoking commit, not at
  the next epoch transition. Corpus additions and non-permission
  churn (occurrence INSERT, extraction re-runs, listing expiry,
  job closure) deliberately do NOT suspect-mark: M22 §2.3 ties
  suspect to revoke-direction permission commits, and additions
  cannot leak restricted evidence through df (they only make df
  stale in the undercount direction, which the next epoch publish
  refreshes). Suspect resolution (clear vs condemn, M22 §4.2)
  remains the epoch manager's job; grant-direction events never
  auto-clear a suspect epoch.
- RM-C-SEC-17 (MEDIUM): ``source_id`` joins the occurrence
  stale-mark trigger's UPDATE OF list, so reassigning an occurrence
  to another source stale-marks its job in the same transaction.
- RM-C-SEC-18 (MEDIUM): ``skill_recompute_write`` no longer trusts
  the worker fold. The definer (a) rejects NULL, non-strictly-
  increasing (duplicated/unsorted) unions and unions larger than
  the dict-valid registry, (b) re-derives the eligible union in SQL
  from live occurrence evidence under the two-key approval fold +
  M23 basis gate, and (c) rejects any worker union that differs
  from the derived union — restricted-only and otherwise
  non-derivable unions cannot be written. ``p_fingerprint`` stays a
  worker-supplied provenance hint (16-byte shape enforced); match
  integrity no longer depends on it. Residual trust boundary: the
  worker still owns extraction (it writes ``skill_ids_enc`` under
  registry checks) and chooses when to recompute; it cannot invent
  skills, sources, or approvals.
- RM-C-SEC-16 (MEDIUM): the mixed-snapshot recompute race is closed
  definer-side. The recompute locks the job row, CAS-checks the
  epoch under that lock, and only then derives the union. Every
  stale-mark path (revoke, basis change, occurrence mutation, dict
  flip, canonical seam) funnels through an UPDATE of that same job
  row, so a concurrent revocation either commits before the lock
  (epoch moved and/or fold re-derivation sees it) or waits for the
  recompute to commit and stale-marks immediately after. A fold
  read before a revoke can no longer be paired with an epoch read
  after it. The Gate 4 worker single-snapshot contract remains good
  practice (it avoids wasted recomputes) but is no longer
  load-bearing for correctness.
- RM-C-SEC-15 (LOW): ``skill_epoch_cursor_state`` fails closed on a
  future ``superseded_at`` (``superseded_at > p_now`` maps to
  ``retired``, matching the Python ``classify_epoch_state`` clamp).

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
disposable-DB tested locally (PG16 + PG17); hosted application
needs its own explicit approval. No extraction or publication is
activated by this schema.

Reversible: downgrade restores the 0034 function bodies and the
0034 occurrence stale-mark trigger, and drops the suspect-marking
machinery. Epochs left ``suspect`` by the new triggers stay suspect
after downgrade (fail-closed; resolution is an operator action).
"""
from __future__ import annotations

from alembic import op

revision = "0045_c_epoch_suspect_atomicity"
down_revision = "0044_c_skill_evidence"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    # --- RM-C-SEC-01: atomic epoch suspect-marking -----------------------
    """
    CREATE OR REPLACE FUNCTION public.skill_epoch_suspect_mark()
    RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
    DECLARE n integer;
    BEGIN
      UPDATE public.skill_weights_epoch
         SET pre_suspect_status = status,
             status = 'suspect',
             suspect_at = now()
       WHERE status IN ('current', 'superseded')
         AND dropped_at IS NULL;
      GET DIAGNOSTICS n = ROW_COUNT;
      RETURN n;
    END $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_epoch_suspect_trigger()
    RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
    BEGIN
      PERFORM public.skill_epoch_suspect_mark();
      RETURN COALESCE(NEW, OLD);
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_approval_epoch_suspect
      AFTER INSERT ON public.skill_approval_record
      FOR EACH ROW WHEN (NEW.decision = 'revoke')
      EXECUTE FUNCTION public.skill_epoch_suspect_trigger()
    """,
    """
    CREATE TRIGGER trg_publication_approval_epoch_suspect
      AFTER INSERT ON public.publication_approval_record
      FOR EACH ROW WHEN (NEW.decision = 'revoke')
      EXECUTE FUNCTION public.skill_epoch_suspect_trigger()
    """,
    """
    CREATE TRIGGER trg_source_basis_epoch_suspect
      AFTER UPDATE OF skill_permission_basis ON public.source
      FOR EACH ROW WHEN (OLD.skill_permission_basis = 'permitted'
                         AND NEW.skill_permission_basis <> 'permitted')
      EXECUTE FUNCTION public.skill_epoch_suspect_trigger()
    """,
    """
    CREATE TRIGGER trg_occurrence_epoch_suspect_delete
      AFTER DELETE ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.skill_epoch_suspect_trigger()
    """,
    """
    CREATE TRIGGER trg_occurrence_epoch_suspect_update
      AFTER UPDATE OF skill_purge_required, skill_extraction_state,
        source_id, job_id ON public.job_occurrence
      FOR EACH ROW WHEN (
        (NOT OLD.skill_purge_required AND NEW.skill_purge_required)
        OR (OLD.skill_extraction_state <> 'permission_blocked'
            AND NEW.skill_extraction_state = 'permission_blocked')
        OR OLD.source_id IS DISTINCT FROM NEW.source_id
        OR OLD.job_id IS DISTINCT FROM NEW.job_id)
      EXECUTE FUNCTION public.skill_epoch_suspect_trigger()
    """,
    "REVOKE ALL ON FUNCTION public.skill_epoch_suspect_mark() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_epoch_suspect_trigger() FROM PUBLIC",
    # --- RM-C-SEC-17: source_id reassignment stale-marks -----------------
    "DROP TRIGGER trg_occurrence_stale_mark_update ON public.job_occurrence",
    """
    CREATE TRIGGER trg_occurrence_stale_mark_update
      AFTER UPDATE OF is_live, skill_ids_enc, skill_dict_version,
        skill_extraction_state, skill_description_hash, skill_purge_required,
        apply_urls, job_id, source_id ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark()
    """,
    # --- RM-C-SEC-15: future superseded_at fails closed ------------------
    """
    CREATE OR REPLACE FUNCTION public.skill_epoch_cursor_state(
        p_dict_version integer, p_weights_epoch integer, p_now timestamptz DEFAULT now())
    RETURNS text LANGUAGE plpgsql STABLE AS $$
    DECLARE
      e public.skill_weights_epoch%ROWTYPE;
      dict_retired boolean;
    BEGIN
      SELECT * INTO e FROM public.skill_weights_epoch
       WHERE dict_version = p_dict_version AND weights_epoch = p_weights_epoch;
      IF NOT FOUND THEN RETURN 'unknown'; END IF;
      IF e.status = 'suspect' THEN RETURN 'suspect'; END IF;
      IF e.status = 'unsafe' THEN RETURN 'unsafe'; END IF;
      SELECT (d.status = 'retired' OR d.retired_at IS NOT NULL) INTO dict_retired
        FROM public.skill_dictionary_version d
       WHERE d.dict_version = p_dict_version;
      IF e.dropped_at IS NOT NULL OR e.retired_at IS NOT NULL OR coalesce(dict_retired, true) THEN
        RETURN 'retired';
      END IF;
      IF e.status = 'current' THEN RETURN 'current'; END IF;
      IF e.status = 'superseded' THEN
        IF e.superseded_at IS NOT NULL AND e.superseded_at <= p_now
           AND p_now - e.superseded_at <= interval '24 hours' THEN
          RETURN 'superseded_safe';
        END IF;
        RETURN 'retired';
      END IF;
      RETURN 'unknown';
    END $$
    """,
    # --- RM-C-SEC-16/18: definer re-derives the eligible union -----------
    # Skill key: latest by recorded_seq (total order) is 'approve'.
    """
    CREATE OR REPLACE FUNCTION public.skill_source_skill_approved(p_source_key text)
    RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT coalesce(
        (SELECT decision = 'approve' FROM public.skill_approval_record
          WHERE source_key = p_source_key
          ORDER BY recorded_seq DESC LIMIT 1), false)
    $$
    """,
    # Publication key (F mf1): latest (decided_at, recorded_at) group
    # exists and contains no non-approve decision (ambiguity fails
    # closed, mirroring build_policy_from_records).
    """
    CREATE OR REPLACE FUNCTION public.skill_source_publication_approved(p_source_key text)
    RETURNS boolean LANGUAGE sql STABLE AS $$
      WITH latest_group AS (
        SELECT decided_at, recorded_at FROM public.publication_approval_record
         WHERE source_key = p_source_key
         ORDER BY decided_at DESC, recorded_at DESC LIMIT 1
      )
      SELECT EXISTS (SELECT 1 FROM latest_group)
         AND NOT EXISTS (
           SELECT 1 FROM public.publication_approval_record r, latest_group g
            WHERE r.source_key = p_source_key
              AND r.decided_at = g.decided_at
              AND r.recorded_at = g.recorded_at
              AND r.decision <> 'approve')
    $$
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_derive_eligible_union(
        p_job_id uuid, p_dict_version integer)
    RETURNS integer[] LANGUAGE sql STABLE AS $$
      SELECT coalesce(array_agg(DISTINCT sid ORDER BY sid), '{}'::integer[])
        FROM public.job_occurrence o
        JOIN public.source s ON s.id = o.source_id
        JOIN public.job j ON j.id = o.job_id
        JOIN public.job t ON t.id = p_job_id
        CROSS JOIN LATERAL unnest(public.skill_ids_enc_decode(o.skill_ids_enc)) AS sid
       -- Canonical union spans cluster members (RM-C-3C-05): a merge
       -- loser's eligible evidence still describes the canonical
       -- posting. Every per-occurrence eligibility predicate below
       -- applies unchanged to member occurrences.
       WHERE (o.job_id = p_job_id
              OR (t.cluster_id IS NOT NULL AND j.cluster_id = t.cluster_id))
         AND o.is_live
         AND cardinality(o.apply_urls) > 0
         AND o.skill_extraction_state IN ('success', 'success_none_recognized')
         AND o.skill_dict_version = p_dict_version
         -- Hash pin: skill_description_hash is the 16-byte prefix of
         -- the job's 32-byte sha256 description_hash (hash16).
         AND o.skill_description_hash = substring(j.description_hash from 1 for 16)
         AND s.skill_permission_basis = 'permitted'
         AND public.skill_source_skill_approved(
               replace(replace(s.platform_key, '%', '%25'), '-', '%2D') || '-' || s.tenant_key)
         AND public.skill_source_publication_approved(
               replace(replace(s.platform_key, '%', '%25'), '-', '%2D') || '-' || s.tenant_key)
    $$
    """,
    "REVOKE ALL ON FUNCTION public.skill_source_skill_approved(text) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_source_publication_approved(text) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_derive_eligible_union(uuid, integer) FROM PUBLIC",
    """
    CREATE OR REPLACE FUNCTION public.skill_recompute_write(
        p_job_id uuid, p_expected_epoch integer, p_union integer[],
        p_dict_version integer, p_fingerprint bytea, p_eligible boolean)
    RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
    DECLARE
      n integer;
      active_v integer;
      job_row public.job%ROWTYPE;
      derived integer[];
      registry_count integer;
      i integer;
    BEGIN
      SELECT dict_version INTO active_v FROM public.skill_dictionary_version
       WHERE status = 'active';
      IF active_v IS NULL OR p_dict_version IS NULL OR p_dict_version <> active_v THEN
        RETURN 0;
      END IF;
      -- Lock the job row before reading any fold input: every
      -- stale-mark path updates this row, so a concurrent revocation
      -- serializes either before this lock (CAS/derivation sees it)
      -- or after this transaction commits (stale-mark then applies).
      SELECT * INTO job_row FROM public.job WHERE id = p_job_id FOR UPDATE;
      IF NOT FOUND THEN RETURN 0; END IF;
      IF job_row.skill_provenance_epoch <> p_expected_epoch THEN RETURN 0; END IF;
      IF p_union IS NULL THEN
        RAISE EXCEPTION 'skill_recompute_write: union must not be null';
      END IF;
      IF p_fingerprint IS NULL OR octet_length(p_fingerprint) <> 16 THEN
        RAISE EXCEPTION 'skill_recompute_write: fingerprint must be 16 bytes';
      END IF;
      FOR i IN 2 .. coalesce(cardinality(p_union), 0) LOOP
        IF p_union[i] <= p_union[i - 1] THEN
          RAISE EXCEPTION 'skill_recompute_write: union must be strictly increasing (deduplicated, sorted)';
        END IF;
      END LOOP;
      SELECT count(*) INTO registry_count FROM public.skill_id_registry
       WHERE introduced_in <= p_dict_version
         AND (retired_in IS NULL OR retired_in > p_dict_version);
      IF cardinality(p_union) > registry_count THEN
        RAISE EXCEPTION 'skill_recompute_write: union cardinality % exceeds dict % registry size %',
          cardinality(p_union), p_dict_version, registry_count;
      END IF;
      derived := public.skill_derive_eligible_union(p_job_id, p_dict_version);
      IF p_union IS DISTINCT FROM derived THEN
        RAISE EXCEPTION 'skill_recompute_write: union does not match the derived eligible union';
      END IF;
      UPDATE public.job
         SET skill_ids = derived,
             skill_dict_version = p_dict_version,
             skill_provenance_state = 'current',
             skill_provenance_epoch = skill_provenance_epoch + 1,
             skill_input_fingerprint = p_fingerprint,
             skill_match_eligible = p_eligible
               AND job_row.is_canonical AND job_row.status = 'open'
               AND cardinality(derived) > 0
       WHERE id = p_job_id AND skill_provenance_epoch = p_expected_epoch;
      GET DIAGNOSTICS n = ROW_COUNT;
      RETURN n;
    END $$
    """,
    # Data API roles hold nothing on the re-created functions either
    # (SEC-2026-12-11-01; CREATE OR REPLACE preserves ACLs, and
    # hosted default ACLs would otherwise re-grant at creation).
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
    # Restore the 0034 recompute body (trusts the worker union).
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
    "DROP FUNCTION IF EXISTS public.skill_derive_eligible_union(uuid, integer)",
    "DROP FUNCTION IF EXISTS public.skill_source_publication_approved(text)",
    "DROP FUNCTION IF EXISTS public.skill_source_skill_approved(text)",
    # Restore the 0033 cursor-state body (no future-superseded clamp).
    """
    CREATE OR REPLACE FUNCTION public.skill_epoch_cursor_state(
        p_dict_version integer, p_weights_epoch integer, p_now timestamptz DEFAULT now())
    RETURNS text LANGUAGE plpgsql STABLE AS $$
    DECLARE
      e public.skill_weights_epoch%ROWTYPE;
      dict_retired boolean;
    BEGIN
      SELECT * INTO e FROM public.skill_weights_epoch
       WHERE dict_version = p_dict_version AND weights_epoch = p_weights_epoch;
      IF NOT FOUND THEN RETURN 'unknown'; END IF;
      IF e.status = 'suspect' THEN RETURN 'suspect'; END IF;
      IF e.status = 'unsafe' THEN RETURN 'unsafe'; END IF;
      SELECT (d.status = 'retired' OR d.retired_at IS NOT NULL) INTO dict_retired
        FROM public.skill_dictionary_version d
       WHERE d.dict_version = p_dict_version;
      IF e.dropped_at IS NOT NULL OR e.retired_at IS NOT NULL OR coalesce(dict_retired, true) THEN
        RETURN 'retired';
      END IF;
      IF e.status = 'current' THEN RETURN 'current'; END IF;
      IF e.status = 'superseded' THEN
        IF e.superseded_at IS NOT NULL AND p_now - e.superseded_at <= interval '24 hours' THEN
          RETURN 'superseded_safe';
        END IF;
        RETURN 'retired';
      END IF;
      RETURN 'unknown';
    END $$
    """,
    # Restore the 0034 occurrence stale-mark trigger (no source_id).
    "DROP TRIGGER IF EXISTS trg_occurrence_stale_mark_update ON public.job_occurrence",
    """
    CREATE TRIGGER trg_occurrence_stale_mark_update
      AFTER UPDATE OF is_live, skill_ids_enc, skill_dict_version,
        skill_extraction_state, skill_description_hash, skill_purge_required,
        apply_urls, job_id ON public.job_occurrence
      FOR EACH ROW EXECUTE FUNCTION public.occurrence_stale_mark()
    """,
    "DROP TRIGGER IF EXISTS trg_occurrence_epoch_suspect_update ON public.job_occurrence",
    "DROP TRIGGER IF EXISTS trg_occurrence_epoch_suspect_delete ON public.job_occurrence",
    "DROP TRIGGER IF EXISTS trg_source_basis_epoch_suspect ON public.source",
    "DROP TRIGGER IF EXISTS trg_publication_approval_epoch_suspect ON public.publication_approval_record",
    "DROP TRIGGER IF EXISTS trg_skill_approval_epoch_suspect ON public.skill_approval_record",
    "DROP FUNCTION IF EXISTS public.skill_epoch_suspect_trigger()",
    "DROP FUNCTION IF EXISTS public.skill_epoch_suspect_mark()",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
