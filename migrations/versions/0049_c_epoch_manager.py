"""Track C M24 residual: epoch-manager automation (M22 section 4.2).

NUMBERING (INT-04 merge, JI-PROMPT-2026-12-11-02): authored as
provisional ``0037_c_epoch_manager`` (renumbered 0036 -> 0037 at
final assembly 2026-12-11); integrated on the candidate chain as
``0049_c_epoch_manager`` onto ``0048_c_singleton_self_canonical``
(0046/0047 are held by the B77 Retry-After quarantine and the F
worker-grant completion). Explicit-revision lineage only; never
bare ``alembic upgrade head``.

Final-assembly reconciliation (2026-12-11): the live-df base and the
candidate view use the 0048 self-canonical predicate
``(is_canonical OR (cluster_id IS NULL AND merged_into_job_id IS
NULL))`` — exactly the ``match_eligible_job`` predicate set after
0048 — instead of the bare ``is_canonical`` this migration was
authored with. A bare predicate would derive df over a narrower
base than the serving set (condemning valid epochs / refusing
valid publishes once singletons are eligible) and would hide
eligible singletons from candidate generation. The view also
exposes ``cluster_id``/``merged_into_job_id``, which the match
service's eligibility fragment references.

Closes the automation gap behind the section 30 activation-phase item
"epoch-manager section 4.2 resolution automation proof": suspect
*marking* is trigger-driven since 0045, but *resolution* (clear vs
condemn) had no automated path — ``skill_worker`` holds SELECT only
on ``skill_weights_epoch``, so resolution existed only as manual
operator UPDATEs in test harnesses. This migration adds the definer
surface the worker-side resolver
(``jobindex.skills.artifacts.epoch_manager``) drives:

- ``skill_live_df(p_dict_version)``: SQL re-derivation of the live
  serving-base df vector hash + eligible count. The base is exactly
  the ``match_eligible_job`` predicate set pinned to
  ``p_dict_version`` (provenance-current, match-eligible, open,
  canonical); the vector spans every dict-valid registry skill
  (zero-df completeness, M24 E1b) in the canonical
  ``"<skill_id>:<df>;"`` ascending form whose SHA-256 is
  ``weights.df_vector_hash`` (Python mirror verified by test).
- ``skill_epoch_resolve_suspect(p_dict_version, p_weights_epoch)``:
  the section 4.2 safety determination (S11 design section 11.5:
  hash comparison + recompute over the live base set). Weights are a
  pure function of ``(df, N)``, so a suspect epoch whose stored
  ``(df_vector_hash, eligible_job_count)`` exactly equals the live
  recomputation provably contains no revoked evidence and is cleared
  to its ``pre_suspect_status`` (to ``superseded`` when another epoch
  already holds ``current`` — the one-current index is never
  fought). Any mismatch condemns the epoch ``unsafe`` (the 0043
  retention trigger drops its artefact in the same transaction);
  grant-direction events still never auto-clear — only this
  recomputation proof clears. Idempotent: a non-suspect epoch
  returns ``not_suspect`` unchanged.
- ``skill_epoch_publish_fresh(...)``: stage + flip of a fresh epoch
  in ONE transaction, with the definer re-deriving the live df and
  refusing the publish when the worker's df hash drifts from the
  derivation (SEC-18 pattern: the worker proposes, the definer
  decides). The published row carries the *derived* hash/count, so
  the loader's df cross-check (F-S11-2) refuses any artefact whose
  df is not the post-revoke serving df. An empty eligible base
  raises: the epoch-0 sentinel serves, no epoch is published.
  Publishes serialize per dictionary on an advisory transaction
  lock; the 0043 publish guard + retention triggers remain the
  authority inside the flip.
- Candidate view (RM-C-M24RES-01, found by the item-5 snapshot
  proof): the Gate 4 match service read candidate rows from
  ``job`` directly, but ``search_reader`` holds no SELECT on
  ``job.skill_ids`` (deliberate reader-surface denial — eligible
  skills reach the reader only through views). A match pool
  running as ``search_reader`` (own ``JOBINDEX_MATCH_DATABASE_URL``,
  the least-privilege serving role) failed candidate generation
  with permission denied; owner-connection harnesses masked it.
  This migration adds the ``match_candidate_job`` security_barrier
  view (eligibility predicates enforced DB-side, no active-dict
  pin so pinned dictionaries stay servable) and grants it to
  ``search_reader``; the service reads candidates through it. The
  reader denial on ``job`` itself is unchanged (sec battery
  ``test_reader_surface_denials`` still passes).

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
disposable-DB tested locally (PG16 + PG17); hosted application needs
its own explicit approval. No extraction or publication is activated
by this schema.

Privilege posture (F, SEC-2026-12-11-01/03; INT-04 merge): this
migration creates three functions and one view AFTER the 0047
closing sweeps, so it ends with its own closing sweeps mirroring
0047 — Data API roles (anon/authenticated/service_role) revoked on
all tables/sequences/functions, and PUBLIC EXECUTE re-revoked on
every non-extension application function. Intended grants are
unchanged: ``skill_worker`` EXECUTE on the two definer functions,
no direct grant on ``skill_live_df`` (definer-internal), and
``search_reader`` SELECT on ``match_candidate_job`` (security_barrier
view over ``job``, the ``match_eligible_job`` pattern; no new
tables, so no new RLS surface). Downgrade does not restore Data API
or PUBLIC grants (0047 downgrade precedent).

Reversible: downgrade drops the view and the three functions.
Epochs resolved (cleared/condemned) or published through them stay
resolved/published after downgrade (fail-closed; resolution history
is not undone).
"""
from __future__ import annotations

from alembic import op

revision = "0049_c_epoch_manager"
down_revision = "0048_c_singleton_self_canonical"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    # --- Live serving-base df re-derivation (M22 4.2 / S11 11.5) -----
    """
    CREATE OR REPLACE FUNCTION public.skill_live_df(p_dict_version integer)
    RETURNS TABLE (df_vector_hash bytea, eligible_job_count bigint)
    LANGUAGE sql STABLE AS $$
      WITH base AS (
        SELECT j.skill_ids
          FROM public.job j
         WHERE j.skill_provenance_state = 'current'
           AND j.skill_match_eligible
           AND j.status = 'open'
           AND (j.is_canonical OR (j.cluster_id IS NULL
                                   AND j.merged_into_job_id IS NULL))
           AND j.skill_dict_version = p_dict_version
      ),
      counts AS (
        SELECT s AS skill_id, count(*) AS df
          FROM base, unnest(base.skill_ids) AS s
         GROUP BY s
      ),
      valid AS (
        SELECT r.skill_id
          FROM public.skill_id_registry r
         WHERE r.introduced_in <= p_dict_version
           AND (r.retired_in IS NULL OR r.retired_in > p_dict_version)
      )
      SELECT sha256(convert_to(
               coalesce(string_agg(
                 v.skill_id::text || ':' || coalesce(c.df, 0)::text || ';',
                 '' ORDER BY v.skill_id), ''), 'UTF8')),
             (SELECT count(*) FROM base)
        FROM valid v
        LEFT JOIN counts c ON c.skill_id = v.skill_id
    $$
    """,
    "REVOKE ALL ON FUNCTION public.skill_live_df(integer) FROM PUBLIC",
    # --- M22 4.2 suspect resolution: clear on proof, else condemn ----
    """
    CREATE OR REPLACE FUNCTION public.skill_epoch_resolve_suspect(
        p_dict_version integer, p_weights_epoch integer)
    RETURNS text LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
    DECLARE
      e public.skill_weights_epoch%ROWTYPE;
      live_hash bytea;
      live_n bigint;
      restored text;
    BEGIN
      SELECT * INTO e FROM public.skill_weights_epoch
       WHERE dict_version = p_dict_version AND weights_epoch = p_weights_epoch
       FOR UPDATE;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'skill_epoch_resolve_suspect: epoch (%, %) not found',
          p_dict_version, p_weights_epoch;
      END IF;
      IF e.status <> 'suspect' THEN
        RETURN 'not_suspect';
      END IF;
      SELECT df_vector_hash, eligible_job_count INTO live_hash, live_n
        FROM public.skill_live_df(p_dict_version);
      IF live_hash = e.df_vector_hash AND live_n = e.eligible_job_count THEN
        -- Safety proven: the epoch's weights are a pure function of
        -- (df, N) and both equal the live serving base, so no
        -- revoked evidence can be encoded in them.
        restored := coalesce(e.pre_suspect_status, 'superseded');
        IF restored NOT IN ('current', 'superseded') THEN
          restored := 'superseded';
        END IF;
        IF restored = 'current' AND EXISTS (
             SELECT 1 FROM public.skill_weights_epoch o
              WHERE o.dict_version = p_dict_version
                AND o.weights_epoch <> p_weights_epoch
                AND o.status = 'current') THEN
          restored := 'superseded';
        END IF;
        UPDATE public.skill_weights_epoch
           SET status = restored,
               pre_suspect_status = NULL,
               suspect_at = NULL,
               superseded_at = CASE
                 WHEN restored = 'superseded'
                   THEN coalesce(superseded_at, suspect_at, now())
                 ELSE NULL END
         WHERE dict_version = p_dict_version
           AND weights_epoch = p_weights_epoch;
        RETURN 'cleared_' || restored;
      END IF;
      -- Safety not provable: condemn. The 0043 retention trigger
      -- drops the artefact in this transaction; suspect_at is kept
      -- as audit evidence of when the taint was detected.
      UPDATE public.skill_weights_epoch
         SET status = 'unsafe',
             pre_suspect_status = NULL,
             unsafe_at = now(),
             unsafe_reason = 'm22_4_2_df_mismatch'
       WHERE dict_version = p_dict_version
         AND weights_epoch = p_weights_epoch;
      RETURN 'condemned_unsafe';
    END $$
    """,
    "REVOKE ALL ON FUNCTION public.skill_epoch_resolve_suspect(integer, integer)"
    " FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.skill_epoch_resolve_suspect(integer, integer)"
    " TO skill_worker",
    # --- Fresh epoch publish over the derived live df -----------------
    """
    CREATE OR REPLACE FUNCTION public.skill_epoch_publish_fresh(
        p_dict_version integer, p_weights_epoch integer,
        p_weights_artifact_sha256 text, p_df_vector_hash bytea,
        p_input_fingerprint bytea, p_permission_fingerprint bytea,
        p_trigger_kind text, p_trigger_ref text)
    RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
    SET search_path = public AS $$
    DECLARE
      live_hash bytea;
      live_n bigint;
      existing_epoch integer;
    BEGIN
      IF p_weights_artifact_sha256 IS NULL
         OR p_weights_artifact_sha256 !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'skill_epoch_publish_fresh: weights sha must be 64 lowercase hex';
      END IF;
      IF p_df_vector_hash IS NULL OR octet_length(p_df_vector_hash) <> 32
         OR p_input_fingerprint IS NULL OR octet_length(p_input_fingerprint) <> 32
         OR p_permission_fingerprint IS NULL OR octet_length(p_permission_fingerprint) <> 32 THEN
        RAISE EXCEPTION 'skill_epoch_publish_fresh: fingerprints and df hash must be 32 bytes';
      END IF;
      -- Serialize publishes per dictionary (epoch-number allocation
      -- and the one-current flip are dictionary-scoped).
      PERFORM pg_advisory_xact_lock(
        hashtext('skill_epoch_publish'), p_dict_version);
      SELECT df_vector_hash, eligible_job_count INTO live_hash, live_n
        FROM public.skill_live_df(p_dict_version);
      IF live_n < 1 THEN
        RAISE EXCEPTION 'skill_epoch_publish_fresh: empty eligible base; '
          'epoch-0 sentinel serves, no publish';
      END IF;
      IF p_df_vector_hash IS DISTINCT FROM live_hash THEN
        RAISE EXCEPTION 'skill_epoch_publish_fresh: df drift; worker df does not match '
          'the derived live df, recompute';
      END IF;
      -- Idempotent under concurrent resolvers: a current epoch already
      -- carrying exactly the derived (df, N) is the publish result.
      SELECT weights_epoch INTO existing_epoch
        FROM public.skill_weights_epoch
       WHERE dict_version = p_dict_version AND status = 'current'
         AND dropped_at IS NULL
         AND df_vector_hash = live_hash AND eligible_job_count = live_n;
      IF FOUND THEN
        RETURN existing_epoch;
      END IF;
      BEGIN
        INSERT INTO public.skill_weights_epoch (
          dict_version, weights_epoch, status, formula_version,
          input_fingerprint, permission_fingerprint, df_vector_hash,
          eligible_job_count, weights_artifact_sha256,
          weights_format_version, trigger_kind, trigger_ref)
        VALUES (
          p_dict_version, p_weights_epoch, 'building', 'idf1000_ln_v1',
          p_input_fingerprint, p_permission_fingerprint, live_hash,
          live_n, p_weights_artifact_sha256, 1,
          p_trigger_kind, p_trigger_ref);
      EXCEPTION WHEN unique_violation THEN
        RAISE EXCEPTION 'skill_epoch_publish_fresh: epoch (%, %) already exists',
          p_dict_version, p_weights_epoch;
      END;
      -- Flip in the same transaction: supersede the incumbent, then
      -- publish (0043 publish guard + retention triggers fire here).
      UPDATE public.skill_weights_epoch
         SET status = 'superseded', superseded_at = now()
       WHERE dict_version = p_dict_version AND status = 'current';
      UPDATE public.skill_weights_epoch
         SET status = 'current', superseded_at = NULL
       WHERE dict_version = p_dict_version
         AND weights_epoch = p_weights_epoch AND status = 'building';
      IF NOT FOUND THEN
        RAISE EXCEPTION 'skill_epoch_publish_fresh: flip did not land for epoch (%, %)',
          p_dict_version, p_weights_epoch;
      END IF;
      RETURN p_weights_epoch;
    END $$
    """,
    "REVOKE ALL ON FUNCTION public.skill_epoch_publish_fresh"
    "(integer, integer, text, bytea, bytea, bytea, text, text) FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.skill_epoch_publish_fresh"
    "(integer, integer, text, bytea, bytea, bytea, text, text) TO skill_worker",
    # --- Match candidate view (RM-C-M24RES-01) ------------------------
    # The Gate 4 match service read candidate rows from `job`
    # directly, but search_reader holds no SELECT on job.skill_ids
    # (deliberate reader-surface denial: the reader sees eligible
    # skills only through views, never raw job rows). A match pool
    # running as search_reader therefore failed candidate
    # generation with permission denied — masked until now by
    # owner-connection harnesses. The fix is a security_barrier
    # candidate view enforcing the eligibility predicates at the
    # database boundary (the match_eligible_job pattern), without
    # the active-dict pin: pinned superseded dictionaries must stay
    # servable for cursor sessions, so the service keeps its
    # dict_version predicate. The reader denial on job itself is
    # unchanged.
    """
    CREATE VIEW public.match_candidate_job WITH (security_barrier = true) AS
    SELECT id, sort_at, remote_status, employment_type, status, is_canonical,
           cluster_id, merged_into_job_id,
           skill_ids, skill_dict_version, skill_provenance_state,
           skill_match_eligible, job_skill_count
      FROM public.job
     WHERE skill_provenance_state = 'current' AND skill_match_eligible
       AND status = 'open'
       AND (is_canonical OR (cluster_id IS NULL
                             AND merged_into_job_id IS NULL))
    """,
    "GRANT SELECT ON public.match_candidate_job TO search_reader",
    # --- Closing sweeps (F posture, mirroring 0047) ------------------
    # 0049 creates functions + a view after 0047's sweeps; hosted
    # default ACLs could otherwise materialize Data API grants on the
    # new objects, and PostgreSQL re-merges acldefault PUBLIC EXECUTE
    # into every new function (the per-function revokes above cover
    # the three new functions; this sweep is the belt-and-braces
    # assertion of the SEC-2026-12-11-03 control at chain head).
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
    """
    DO $$
    DECLARE f record;
    BEGIN
        FOR f IN
            SELECT p.oid::regprocedure AS sig
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND NOT EXISTS (SELECT 1 FROM pg_depend d
                              WHERE d.objid = p.oid AND d.deptype = 'e')
        LOOP
            EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f.sig);
        END LOOP;
    END $$
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP VIEW IF EXISTS public.match_candidate_job",
    "DROP FUNCTION IF EXISTS public.skill_epoch_publish_fresh"
    "(integer, integer, text, bytea, bytea, bytea, text, text)",
    "DROP FUNCTION IF EXISTS public.skill_epoch_resolve_suspect(integer, integer)",
    "DROP FUNCTION IF EXISTS public.skill_live_df(integer)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
