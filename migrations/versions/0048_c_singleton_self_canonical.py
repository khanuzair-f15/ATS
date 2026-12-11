"""Track C B-CAND-01 fix, route (b): singleton self-canonical semantics.

NUMBERING (INT-04 merge, JI-PROMPT-2026-12-11-02): authored as
provisional ``0036_c_singleton_self_canonical``; integrated on the
candidate chain as ``0048_c_singleton_self_canonical`` onto
``0047_worker_grant_completion`` (0046/0047 are held by the B77
Retry-After quarantine and the F worker-grant completion). The C
objects it replaces are the 0044/0045 forms — 0046/0047 do not touch
them. Explicit-revision lineage only; never bare
``alembic upgrade head``.

Defect (candidate-prep CANDIDATE_PREP_REPORT.md, B-CAND-01): the
candidate dedup partition detaches singleton groups from any cluster
(``cluster_id IS NULL``, ``is_canonical = false``), so C's inline
recompute never fired for singletons and they stayed stale/ineligible
until a segment drain. Route (b) is C-side only: a clusterless job
with no merge evidence is treated as its own singleton cluster for
recompute firing and eligibility. B/E dedup partition and
storage-admission code are untouched.

Self-canonical predicate (mirrored in
``jobindex.skills.worker.is_singleton_self_canonical``)::

    is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL)

Guardrails preserved: a known duplicate loser always carries
``merged_into_job_id`` (and a cluster, per
``ck_job_merged_requires_cluster``), so it never qualifies;
eligibility still requires the definer-derived union (two-key
approval fold + M23 ``permitted`` + live occurrence + hash pin,
unchanged in ``skill_derive_eligible_union`` — its
``o.job_id = p_job_id`` branch already covers clusterless jobs, and
cluster promotion widens the union to cluster members with set
semantics, so no double-counting). The same-row-write seam keeps its
semantics (canonical close / merge-loser transition clears
eligibility and stale-marks in-transaction); its trigger column list
widens to ``cluster_id``/``merged_into_job_id`` so a promotion write
that does not list ``is_canonical`` still clears eligibility in the
same transaction.

Changes: eligible-implies-canonical-open CHECK, ``job_canonical_seam``
function + trigger, ``skill_recompute_write`` servable clamp,
``match_eligible_job`` view, and the two C skill partial indexes
(GIN + stale) move to the self-canonical predicate. Downgrade
restores the 0044/0045 forms byte-for-byte in behaviour (the state
at ``0047_worker_grant_completion`` for these objects).

Privilege posture (F, SEC-2026-12-11-01/03): the replaced functions
keep their 0044 ACLs under CREATE OR REPLACE (PUBLIC revoked,
``skill_worker`` EXECUTE on ``skill_recompute_write``), and the
replaced view keeps its ``search_reader`` SELECT grant; the closing
statements re-assert the PUBLIC revokes and run the Data API sweep
so no hosted default-ACL grant materializes on the replaced
objects. 0049 runs the full closing sweeps at chain head.
"""

from __future__ import annotations

from alembic import op

revision = "0048_c_singleton_self_canonical"
down_revision = "0047_worker_grant_completion"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    """
    ALTER TABLE public.job
      DROP CONSTRAINT ck_job_skill_eligible_implies_canonical_open,
      ADD CONSTRAINT ck_job_skill_eligible_implies_canonical_open
        CHECK (NOT skill_match_eligible OR ((is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL)) AND status = 'open'))
    """,
    # Same-row seam: self-canonical predicate + promotion columns.
    """
    CREATE OR REPLACE FUNCTION public.job_canonical_seam() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT ((NEW.is_canonical OR (NEW.cluster_id IS NULL AND NEW.merged_into_job_id IS NULL)) AND NEW.status = 'open') THEN
        NEW.skill_match_eligible := false;
        IF NEW.skill_provenance_state = 'current' THEN
          NEW.skill_provenance_state := 'stale';
          NEW.skill_provenance_epoch := OLD.skill_provenance_epoch + 1;
        END IF;
      END IF;
      RETURN NEW;
    END $$
    """,
    "DROP TRIGGER trg_a_job_canonical_seam ON public.job",
    """
    CREATE TRIGGER trg_a_job_canonical_seam
      BEFORE UPDATE OF status, is_canonical, cluster_id, merged_into_job_id ON public.job
      FOR EACH ROW EXECUTE FUNCTION public.job_canonical_seam()
    """,
    # Definer recompute clamp: servable = canonical-or-singleton, open.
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
               AND (job_row.is_canonical OR (job_row.cluster_id IS NULL AND job_row.merged_into_job_id IS NULL))
               AND job_row.status = 'open'
               AND cardinality(derived) > 0
       WHERE id = p_job_id AND skill_provenance_epoch = p_expected_epoch;
      GET DIAGNOSTICS n = ROW_COUNT;
      RETURN n;
    END $$
    """,
    """
    CREATE OR REPLACE VIEW public.match_eligible_job WITH (security_barrier = true) AS
    SELECT id, title, company, company_normalized, city_raw, region_raw,
           country_code, location_raw, remote_status, employment_type,
           salary_min, salary_max, salary_currency, salary_period,
           salary_is_estimated, posted_at, first_seen_at, sort_at,
           origin_source_id, is_canonical, status,
           skill_ids, skill_dict_version, job_skill_count
    FROM public.job
    WHERE skill_provenance_state = 'current' AND skill_match_eligible
      AND status = 'open'
      AND (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL))
      AND skill_dict_version = (SELECT dict_version
                                  FROM public.skill_dictionary_version
                                 WHERE status = 'active')
    """,
    "DROP INDEX public.job_skill_ids_gin",
    """
    CREATE INDEX job_skill_ids_gin ON public.job USING gin (skill_ids gin__int_ops)
        WHERE skill_provenance_state = 'current' AND skill_match_eligible
          AND status = 'open'
          AND (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL))
    """,
    "DROP INDEX public.job_skill_stale",
    """
    CREATE INDEX job_skill_stale ON public.job (id)
        WHERE skill_provenance_state = 'stale'
          AND (is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS NULL))
    """,
    # F posture re-assertion on the replaced objects (0044 ACLs ride
    # CREATE OR REPLACE; explicit revokes keep the SEC-2026-12-11-03
    # per-function control true even if a replace ever re-merged the
    # acldefault PUBLIC EXECUTE). skill_worker EXECUTE on
    # skill_recompute_write (0044 grant) is untouched by PUBLIC revokes.
    "REVOKE ALL ON FUNCTION public.job_canonical_seam() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_recompute_write"
    "(uuid, integer, integer[], integer, bytea, boolean) FROM PUBLIC",
    # Data API sweep (0043-0045/0047 pattern): replaced view/function
    # objects must not pick up hosted default-ACL grants.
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
    "DROP INDEX public.job_skill_stale",
    """
    CREATE INDEX job_skill_stale ON public.job (id)
        WHERE skill_provenance_state = 'stale' AND is_canonical
    """,
    "DROP INDEX public.job_skill_ids_gin",
    """
    CREATE INDEX job_skill_ids_gin ON public.job USING gin (skill_ids gin__int_ops)
        WHERE skill_provenance_state = 'current' AND skill_match_eligible
          AND status = 'open' AND is_canonical
    """,
    """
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
                                 WHERE status = 'active')
    """,
    # Restore the 0045 recompute body (canonical-only clamp).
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
    "DROP TRIGGER trg_a_job_canonical_seam ON public.job",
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
    # Clear singleton eligibility before restoring the tighter CHECK.
    """
    UPDATE public.job SET skill_match_eligible = false,
      skill_provenance_state = CASE WHEN skill_provenance_state = 'current'
                                    THEN 'stale' ELSE skill_provenance_state END,
      skill_provenance_epoch = skill_provenance_epoch + 1
     WHERE skill_match_eligible AND NOT is_canonical
    """,
    """
    ALTER TABLE public.job
      DROP CONSTRAINT ck_job_skill_eligible_implies_canonical_open,
      ADD CONSTRAINT ck_job_skill_eligible_implies_canonical_open
        CHECK (NOT skill_match_eligible OR (is_canonical AND status = 'open'))
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
