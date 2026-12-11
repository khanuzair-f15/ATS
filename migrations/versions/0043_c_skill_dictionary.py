"""Track C skill dictionary side (Gate 3a R-a, JI-PROMPT-2026-12-08-05).

Central reservation granted 2026-12-10. Landing order on the
integrated tree: E ``0025_storage_retention`` -> B chain
``0026``..``0032`` -> F renumbered chain (mf2 -> mf4 -> scheduler
secret -> mf1) -> this revision (R-a) -> R-b -> D coverage.
PROVISIONAL NUMBERING: revision id ``0033_c_skill_dictionary`` and
``down_revision`` ``f06_mf1_publication_policy`` are the integrated
chain positions at authoring time; the central registry assigns the
permanent number at landing (renumber + rebase, then re-run lineage
verification). Explicit-revision lineage only; never bare
``alembic upgrade head`` (retired ``0018`` terminal stays untouched).

R-a is the standalone-safe dictionary side (C5 reservation text
§2.1, reshaped by the S11 artefact-residency decision): it creates
only new tables and touches no ingestion-hot table.

- ``intarray`` extension (first GIN consumer lands in R-b).
- ``skill_dictionary_version`` registry with artefact SHA pins and
  the DB-layer DO-NOT-ACTIVATE guard (activation blocked while
  pending-review aliases or Q1/Q6 gate counts are non-zero).
- ``skill_id_registry`` slim existence registry (labels/aliases live
  in versioned artefacts; identity windows stay in PostgreSQL).
- ``skill_weights_epoch`` registry with two-epoch retention
  (publish E+2 drops E in the publish transaction; suspect epochs
  are never dropped while unresolved; publish blocked while
  unresolved suspects would leave >2 retained artefacts) and the
  M22 ``skill_epoch_cursor_state`` servability function.
- ``skill_approval_record`` append-only skill-key decisions with
  ``recorded_seq`` identity (F-C7-1: fold order is the total
  ``recorded_seq`` order).
- Publication key reconciliation (F-S11-3): F mf1 already added
  ``publication_approval_record.record_seq`` with ordering
  (decided_at, recorded_at, record_seq) and ambiguity fail-closed.
  This revision adds only the missing uniqueness guarantee on
  ``record_seq``; it does not add a second sequence column. The
  ordering divergence between the publication key (F D3 ordering)
  and the skill key (recorded_seq total order) is recorded in the
  Gate 3a authoring report for Gate 3b confirmation.
- Roles ``search_reader`` (F-owned; created NOLOGIN only if absent)
  and ``skill_worker`` (C-owned, NOLOGIN), RLS deny-by-default on
  the new tables, SELECT-only reader/worker policies.

HOSTED APPLICATION IS NOT AUTHORIZED by this migration's existence:
disposable-DB tested locally (PG16 + PG17); hosted application needs
its own explicit approval. Dictionary activation remains prohibited
by the guard above and by decision.

Reversible: downgrade drops the new tables, functions, policies and
the C-owned role; the publication ``record_seq`` unique index is
dropped (the column itself is F mf1's and stays).
"""
from __future__ import annotations

from alembic import op

revision = "0043_c_skill_dictionary"
down_revision = "0042_f06_mf1_publication_policy"
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = (
    "CREATE EXTENSION IF NOT EXISTS intarray",
    # --- dictionary version registry + current-version pointer -----------
    """
    CREATE TABLE public.skill_dictionary_version (
        dict_version integer NOT NULL,
        status text NOT NULL DEFAULT 'building',
        normalization_version smallint NOT NULL,
        esco_version text, onet_version text,
        build_manifest_sha256 text NOT NULL,
        artifact_sha256 text NOT NULL,
        id_registry_sha256 text NOT NULL,
        artifact_format_version smallint NOT NULL,
        skill_count integer NOT NULL,
        alias_count integer NOT NULL,
        mapping_count integer NOT NULL,
        pending_alias_count integer NOT NULL,
        gate_q1_count integer NOT NULL,
        gate_q6_count integer NOT NULL,
        licence_refs text[] NOT NULL DEFAULT '{}',
        created_at timestamptz NOT NULL DEFAULT now(),
        activated_at timestamptz, superseded_at timestamptz, retired_at timestamptz,
        CONSTRAINT pk_skill_dictionary_version PRIMARY KEY (dict_version),
        CONSTRAINT ck_skill_dictionary_version_positive CHECK (dict_version > 0),
        CONSTRAINT ck_skill_dictionary_version_status CHECK (status IN ('building','active','superseded','retired')),
        CONSTRAINT ck_skill_dictionary_version_manifest_hash CHECK (build_manifest_sha256 ~ '^[0-9a-f]{64}$'),
        CONSTRAINT ck_skill_dictionary_version_artifact_hash CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
        CONSTRAINT ck_skill_dictionary_version_registry_hash CHECK (id_registry_sha256 ~ '^[0-9a-f]{64}$'),
        CONSTRAINT ck_skill_dictionary_version_format CHECK (artifact_format_version >= 1),
        CONSTRAINT ck_skill_dictionary_version_counts CHECK (skill_count >= 0 AND alias_count >= 0 AND mapping_count >= 0 AND pending_alias_count >= 0 AND gate_q1_count >= 0 AND gate_q6_count >= 0),
        CONSTRAINT ck_skill_dictionary_version_active_stamp CHECK (status <> 'active' OR activated_at IS NOT NULL),
        CONSTRAINT ck_skill_dictionary_version_retired_stamp CHECK (status <> 'retired' OR retired_at IS NOT NULL)
    )
    """,
    """
    CREATE UNIQUE INDEX uq_skill_dictionary_version_one_active
        ON public.skill_dictionary_version (status) WHERE status = 'active'
    """,
    # --- slim skill-id existence registry --------------------------------
    """
    CREATE TABLE public.skill_id_registry (
        skill_id integer NOT NULL,
        introduced_in integer NOT NULL,
        retired_in integer,
        merged_into_skill_id integer,
        CONSTRAINT pk_skill_id_registry PRIMARY KEY (skill_id),
        CONSTRAINT fk_skill_id_registry_introduced_in FOREIGN KEY (introduced_in) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
        CONSTRAINT fk_skill_id_registry_retired_in FOREIGN KEY (retired_in) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
        CONSTRAINT fk_skill_id_registry_merged_into FOREIGN KEY (merged_into_skill_id) REFERENCES public.skill_id_registry(skill_id) ON DELETE RESTRICT,
        CONSTRAINT ck_skill_id_registry_id_positive CHECK (skill_id > 0),
        CONSTRAINT ck_skill_id_registry_retired_after_introduced CHECK (retired_in IS NULL OR retired_in > introduced_in),
        CONSTRAINT ck_skill_id_registry_merge_target CHECK (merged_into_skill_id IS NULL OR (merged_into_skill_id <> skill_id AND retired_in IS NOT NULL))
    )
    """,
    # --- weights epoch registry (weights bytes live in artefacts) --------
    """
    CREATE TABLE public.skill_weights_epoch (
        dict_version integer NOT NULL, weights_epoch integer NOT NULL,
        status text NOT NULL DEFAULT 'building', pre_suspect_status text,
        formula_version text NOT NULL DEFAULT 'idf1000_ln_v1',
        fingerprint_version smallint NOT NULL DEFAULT 1,
        input_fingerprint bytea NOT NULL, permission_fingerprint bytea NOT NULL,
        df_vector_hash bytea NOT NULL,
        eligible_job_count integer NOT NULL,
        weights_artifact_sha256 text,
        weights_format_version smallint,
        trigger_kind text NOT NULL, trigger_ref text,
        computed_at timestamptz NOT NULL DEFAULT now(),
        superseded_at timestamptz, suspect_at timestamptz,
        unsafe_at timestamptz, unsafe_reason text, retired_at timestamptz,
        dropped_at timestamptz,
        CONSTRAINT pk_skill_weights_epoch PRIMARY KEY (dict_version, weights_epoch),
        CONSTRAINT fk_skill_weights_epoch_dict FOREIGN KEY (dict_version) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
        CONSTRAINT ck_skill_weights_epoch_number CHECK (weights_epoch >= 0),
        CONSTRAINT ck_skill_weights_epoch_status CHECK (status IN ('building','current','superseded','suspect','unsafe')),
        CONSTRAINT ck_skill_weights_epoch_pre_suspect CHECK (pre_suspect_status IN ('current','superseded')),
        CONSTRAINT ck_skill_weights_epoch_suspect_coherent CHECK (status <> 'suspect' OR pre_suspect_status IS NOT NULL),
        CONSTRAINT ck_skill_weights_epoch_formula CHECK (formula_version = 'idf1000_ln_v1'),
        CONSTRAINT ck_skill_weights_epoch_fingerprints CHECK (octet_length(input_fingerprint) = 32 AND octet_length(permission_fingerprint) = 32 AND octet_length(df_vector_hash) = 32),
        CONSTRAINT ck_skill_weights_epoch_n CHECK (eligible_job_count >= 0),
        CONSTRAINT ck_skill_weights_epoch_trigger CHECK (trigger_kind IN ('sentinel','skill_grant','skill_revoke','metadata_revoke','m23_change','dict_activation','freshness_refresh')),
        CONSTRAINT ck_skill_weights_epoch_unsafe_stamp CHECK (status <> 'unsafe' OR unsafe_at IS NOT NULL),
        CONSTRAINT ck_skill_weights_epoch_superseded_stamp CHECK (status <> 'superseded' OR superseded_at IS NOT NULL),
        CONSTRAINT ck_skill_weights_epoch_weights_hash CHECK (weights_artifact_sha256 IS NULL OR weights_artifact_sha256 ~ '^[0-9a-f]{64}$'),
        CONSTRAINT ck_skill_weights_epoch_current_has_weights CHECK (status <> 'current' OR (weights_artifact_sha256 IS NOT NULL AND weights_format_version IS NOT NULL)),
        CONSTRAINT ck_skill_weights_epoch_dropped_not_current CHECK (dropped_at IS NULL OR status <> 'current'),
        CONSTRAINT ck_skill_weights_epoch_dropped_was_published CHECK (dropped_at IS NULL OR weights_artifact_sha256 IS NOT NULL),
        CONSTRAINT ck_skill_weights_epoch_retired_dropped CHECK (retired_at IS NULL OR dropped_at IS NOT NULL)
    )
    """,
    """
    CREATE UNIQUE INDEX uq_skill_weights_epoch_one_current
        ON public.skill_weights_epoch (dict_version) WHERE status = 'current'
    """,
    """
    CREATE INDEX ix_skill_weights_epoch_dict_status
        ON public.skill_weights_epoch (dict_version, status)
    """,
    # --- skill-key approval records (F-C7-1 recorded_seq total order) ----
    """
    CREATE TABLE public.skill_approval_record (
        id uuid NOT NULL DEFAULT gen_random_uuid(),
        recorded_seq bigint GENERATED ALWAYS AS IDENTITY,
        platform_key text NOT NULL, tenant_key text NOT NULL, source_key text NOT NULL,
        decision text NOT NULL, decided_by text NOT NULL,
        decided_at timestamptz NOT NULL DEFAULT now(),
        evidence_ref text NOT NULL, rationale text NOT NULL,
        recorded_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT pk_skill_approval_record PRIMARY KEY (id),
        CONSTRAINT uq_skill_approval_record_seq UNIQUE (recorded_seq),
        CONSTRAINT fk_skill_approval_record_platform_key FOREIGN KEY (platform_key) REFERENCES public.platform(key) ON DELETE RESTRICT,
        CONSTRAINT ck_skill_approval_record_decision_known CHECK (decision IN ('approve','revoke')),
        CONSTRAINT ck_skill_approval_record_tenant_key_nonempty CHECK (btrim(tenant_key) <> ''),
        CONSTRAINT ck_skill_approval_record_source_key_nonempty CHECK (btrim(source_key) <> ''),
        CONSTRAINT ck_skill_approval_record_decided_by_nonempty CHECK (btrim(decided_by) <> ''),
        CONSTRAINT ck_skill_approval_record_evidence_ref_nonempty CHECK (btrim(evidence_ref) <> ''),
        CONSTRAINT ck_skill_approval_record_rationale_nonempty CHECK (btrim(rationale) <> '')
    )
    """,
    """
    CREATE INDEX skill_approval_record_source_latest
        ON public.skill_approval_record (source_key, recorded_seq DESC)
    """,
    # Publication key: F mf1's record_seq gains the uniqueness guarantee
    # the fold relies on (identity alone does not forbid duplicates
    # after a manual setval). Decision-table scale; no backfill needed.
    """
    CREATE UNIQUE INDEX uq_publication_approval_record_seq
        ON public.publication_approval_record (record_seq)
    """,
    # --- guards: DO-NOT-ACTIVATE, immutability, retention ----------------
    """
    CREATE OR REPLACE FUNCTION public.skill_dictionary_version_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_dictionary_version is append-only'; END IF;
      IF TG_OP = 'INSERT' THEN
        -- No INSERT bypass: every version starts 'building'; activation
        -- is an UPDATE flip that passes the DO-NOT-ACTIVATE checks.
        IF NEW.status <> 'building' THEN
          RAISE EXCEPTION 'skill_dictionary_version rows are inserted as building (got %); activation is an UPDATE flip', NEW.status;
        END IF;
        RETURN NEW;
      END IF;
      IF NEW.status = 'active' AND OLD.status <> 'active' THEN
        IF NEW.pending_alias_count > 0 THEN
          RAISE EXCEPTION 'activation blocked: % pending-review aliases (DO NOT ACTIVATE)', NEW.pending_alias_count;
        END IF;
        IF NEW.gate_q1_count > 0 THEN RAISE EXCEPTION 'activation blocked: Q1 segregated mappings %', NEW.gate_q1_count; END IF;
        IF NEW.gate_q6_count > 0 THEN RAISE EXCEPTION 'activation blocked: Q6 ambiguous forms %', NEW.gate_q6_count; END IF;
      END IF;
      IF NEW.status = 'retired' AND OLD.status <> 'retired' THEN
        IF EXISTS (SELECT 1 FROM public.skill_weights_epoch e
                    WHERE e.dict_version = NEW.dict_version
                      AND e.status IN ('current','suspect')) THEN
          RAISE EXCEPTION 'retirement blocked: servable epochs remain for dict %', NEW.dict_version;
        END IF;
      END IF;
      IF (OLD.status, NEW.status) NOT IN (('building','active'),('building','retired'),
          ('active','superseded'),('active','retired'),('superseded','retired'),
          ('superseded','active'),
          ('building','building'),('active','active'),('superseded','superseded'),('retired','retired')) THEN
        RAISE EXCEPTION 'illegal dictionary version transition % -> %', OLD.status, NEW.status;
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_dictionary_version_guard
      BEFORE INSERT OR UPDATE OR DELETE ON public.skill_dictionary_version
      FOR EACH ROW EXECUTE FUNCTION public.skill_dictionary_version_guard()
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_id_registry_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_id_registry rows are retired, never deleted'; END IF;
      IF NEW.skill_id <> OLD.skill_id OR NEW.introduced_in <> OLD.introduced_in THEN
        RAISE EXCEPTION 'skill_id/introduced_in immutable';
      END IF;
      IF OLD.retired_in IS NOT NULL AND NEW.retired_in IS DISTINCT FROM OLD.retired_in THEN
        RAISE EXCEPTION 'retired_in is set-once';
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_id_registry_guard
      BEFORE UPDATE OR DELETE ON public.skill_id_registry
      FOR EACH ROW EXECUTE FUNCTION public.skill_id_registry_guard()
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_weights_epoch_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_weights_epoch is append-only'; END IF;
      IF TG_OP = 'INSERT' THEN
        -- No INSERT bypass: epochs start 'building' undropped; publish
        -- is an UPDATE flip through the publish guard.
        IF NEW.status <> 'building' THEN
          RAISE EXCEPTION 'skill_weights_epoch rows are inserted as building (got %); publish is an UPDATE flip', NEW.status;
        END IF;
        IF NEW.dropped_at IS NOT NULL THEN
          RAISE EXCEPTION 'skill_weights_epoch rows are inserted undropped';
        END IF;
        RETURN NEW;
      END IF;
      IF OLD.weights_artifact_sha256 IS NOT NULL
         AND NEW.weights_artifact_sha256 IS DISTINCT FROM OLD.weights_artifact_sha256 THEN
        RAISE EXCEPTION 'weights_artifact_sha256 is set-once';
      END IF;
      IF OLD.dropped_at IS NOT NULL AND NEW.dropped_at IS DISTINCT FROM OLD.dropped_at THEN
        RAISE EXCEPTION 'dropped_at is set-once: dropped epochs are never resurrected';
      END IF;
      IF NEW.status = 'current' AND OLD.status <> 'current' AND OLD.dropped_at IS NOT NULL THEN
        RAISE EXCEPTION 'epoch % is dropped (outside the 2-epoch retention window); publish a fresh epoch', OLD.weights_epoch;
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_weights_epoch_guard
      BEFORE INSERT OR UPDATE OR DELETE ON public.skill_weights_epoch
      FOR EACH ROW EXECUTE FUNCTION public.skill_weights_epoch_guard()
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_weights_epoch_publish_guard() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE
      suspect_list text;
      suspect_count integer;
      predecessor integer;
      predecessor_status text;
      retained_after integer;
    BEGIN
      IF NEW.status <> 'current' OR OLD.status <> 'building' THEN RETURN NEW; END IF;
      SELECT string_agg(e.weights_epoch::text, ', ' ORDER BY e.weights_epoch), count(*)
        INTO suspect_list, suspect_count
        FROM public.skill_weights_epoch e
       WHERE e.dict_version = NEW.dict_version
         AND e.weights_epoch <> NEW.weights_epoch
         AND e.dropped_at IS NULL
         AND e.status = 'suspect';
      SELECT e.weights_epoch, e.status INTO predecessor, predecessor_status
        FROM public.skill_weights_epoch e
       WHERE e.dict_version = NEW.dict_version
         AND e.weights_epoch <> NEW.weights_epoch
         AND e.dropped_at IS NULL
         AND e.status IN ('superseded','suspect','current')
       ORDER BY (e.status = 'suspect' AND e.pre_suspect_status = 'current') DESC,
                (e.status = 'current') DESC,
                e.superseded_at DESC NULLS LAST, e.weights_epoch DESC
       LIMIT 1;
      retained_after := 1 + suspect_count
        + CASE WHEN predecessor IS NOT NULL AND predecessor_status <> 'suspect' THEN 1 ELSE 0 END;
      IF retained_after > 2 THEN
        RAISE EXCEPTION 'publish blocked: unresolved suspect epochs [%] would leave % retained artefacts (> 2) after publishing epoch %; resolve suspects (M22 4.2) before publishing',
          suspect_list, retained_after, NEW.weights_epoch;
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_weights_epoch_publish_guard
      BEFORE UPDATE OF status ON public.skill_weights_epoch
      FOR EACH ROW EXECUTE FUNCTION public.skill_weights_epoch_publish_guard()
    """,
    """
    CREATE OR REPLACE FUNCTION public.skill_weights_epoch_retention() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE predecessor integer;
    BEGIN
      IF NEW.status = 'unsafe' AND OLD.status <> 'unsafe' THEN
        UPDATE public.skill_weights_epoch
           SET dropped_at = now()
         WHERE dict_version = NEW.dict_version AND weights_epoch = NEW.weights_epoch
           AND dropped_at IS NULL;
        RETURN NEW;
      END IF;
      IF NEW.status = 'current' AND OLD.status <> 'current' THEN
        SELECT e.weights_epoch INTO predecessor
          FROM public.skill_weights_epoch e
         WHERE e.dict_version = NEW.dict_version
           AND e.weights_epoch <> NEW.weights_epoch
           AND e.dropped_at IS NULL
           AND e.status IN ('superseded','suspect')
         ORDER BY (e.status = 'suspect' AND e.pre_suspect_status = 'current') DESC,
                  e.superseded_at DESC NULLS LAST, e.weights_epoch DESC
         LIMIT 1;
        UPDATE public.skill_weights_epoch
           SET dropped_at = now()
         WHERE dict_version = NEW.dict_version
           AND weights_epoch <> NEW.weights_epoch
           AND dropped_at IS NULL
           AND status IN ('superseded','unsafe')
           AND (predecessor IS NULL OR weights_epoch <> predecessor);
      END IF;
      RETURN NEW;
    END $$
    """,
    """
    CREATE TRIGGER trg_skill_weights_epoch_retention
      AFTER UPDATE OF status ON public.skill_weights_epoch
      FOR EACH ROW EXECUTE FUNCTION public.skill_weights_epoch_retention()
    """,
    # M22 cursor epoch servability, evaluated fresh at validation time.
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
    """
    CREATE OR REPLACE FUNCTION public.skill_approval_record_immutable() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'skill_approval_record is append-only: % is not permitted', TG_OP; END $$
    """,
    """
    CREATE TRIGGER skill_approval_record_no_update_delete
      BEFORE UPDATE OR DELETE ON public.skill_approval_record
      FOR EACH ROW EXECUTE FUNCTION public.skill_approval_record_immutable()
    """,
    # --- roles + RLS (deny by default; F owns search_reader lifecycle) ---
    """
    DO $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
        CREATE ROLE search_reader NOLOGIN;
      END IF;
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'skill_worker') THEN
        CREATE ROLE skill_worker NOLOGIN;
      END IF;
    END $$
    """,
    "ALTER TABLE public.skill_dictionary_version ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.skill_id_registry ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.skill_weights_epoch ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE public.skill_approval_record ENABLE ROW LEVEL SECURITY",
    "REVOKE ALL ON public.skill_dictionary_version, public.skill_id_registry, public.skill_weights_epoch, public.skill_approval_record FROM PUBLIC",
    """
    GRANT SELECT ON public.skill_dictionary_version, public.skill_id_registry,
      public.skill_weights_epoch TO search_reader
    """,
    "CREATE POLICY skill_dictionary_version_reader ON public.skill_dictionary_version FOR SELECT TO search_reader USING (true)",
    "CREATE POLICY skill_id_registry_reader ON public.skill_id_registry FOR SELECT TO search_reader USING (true)",
    "CREATE POLICY skill_weights_epoch_reader ON public.skill_weights_epoch FOR SELECT TO search_reader USING (true)",
    """
    GRANT SELECT ON public.skill_dictionary_version, public.skill_id_registry,
      public.skill_weights_epoch, public.skill_approval_record TO skill_worker
    """,
    "CREATE POLICY skill_dictionary_version_worker ON public.skill_dictionary_version FOR SELECT TO skill_worker USING (true)",
    "CREATE POLICY skill_id_registry_worker ON public.skill_id_registry FOR SELECT TO skill_worker USING (true)",
    "CREATE POLICY skill_weights_epoch_worker ON public.skill_weights_epoch FOR SELECT TO skill_worker USING (true)",
    "CREATE POLICY skill_approval_record_worker ON public.skill_approval_record FOR SELECT TO skill_worker USING (true)",
    "GRANT USAGE ON SCHEMA public TO skill_worker",
    "REVOKE ALL ON FUNCTION public.skill_epoch_cursor_state(integer, integer, timestamptz) FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_dictionary_version_guard() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_id_registry_guard() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_weights_epoch_guard() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_weights_epoch_publish_guard() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_weights_epoch_retention() FROM PUBLIC",
    "REVOKE ALL ON FUNCTION public.skill_approval_record_immutable() FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION public.skill_epoch_cursor_state(integer, integer, timestamptz) TO search_reader, skill_worker",
    # Data API roles hold nothing on the new objects either
    # (SEC-2026-12-11-01; hosted default ACLs would otherwise grant
    # anon/authenticated/service_role at creation time).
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
    "DROP INDEX IF EXISTS public.uq_publication_approval_record_seq",
    "DROP TRIGGER IF EXISTS skill_approval_record_no_update_delete ON public.skill_approval_record",
    "DROP TRIGGER IF EXISTS trg_skill_weights_epoch_retention ON public.skill_weights_epoch",
    "DROP TRIGGER IF EXISTS trg_skill_weights_epoch_publish_guard ON public.skill_weights_epoch",
    "DROP TRIGGER IF EXISTS trg_skill_weights_epoch_guard ON public.skill_weights_epoch",
    "DROP TRIGGER IF EXISTS trg_skill_id_registry_guard ON public.skill_id_registry",
    "DROP TRIGGER IF EXISTS trg_skill_dictionary_version_guard ON public.skill_dictionary_version",
    "DROP TABLE IF EXISTS public.skill_approval_record",
    "DROP TABLE IF EXISTS public.skill_weights_epoch",
    "DROP TABLE IF EXISTS public.skill_id_registry",
    "DROP TABLE IF EXISTS public.skill_dictionary_version",
    "DROP FUNCTION IF EXISTS public.skill_epoch_cursor_state(integer, integer, timestamptz)",
    "DROP FUNCTION IF EXISTS public.skill_weights_epoch_retention()",
    "DROP FUNCTION IF EXISTS public.skill_weights_epoch_publish_guard()",
    "DROP FUNCTION IF EXISTS public.skill_weights_epoch_guard()",
    "DROP FUNCTION IF EXISTS public.skill_id_registry_guard()",
    "DROP FUNCTION IF EXISTS public.skill_dictionary_version_guard()",
    "DROP FUNCTION IF EXISTS public.skill_approval_record_immutable()",
    # DROP OWNED clears the role's remaining privileges in this
    # database (schema USAGE, cursor-state EXECUTE, table grants on
    # R-b objects already dropped) so the role itself can go.
    """
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'skill_worker') THEN
        EXECUTE 'DROP OWNED BY skill_worker';
        BEGIN
          DROP ROLE skill_worker;
        EXCEPTION WHEN dependent_objects_still_exist THEN
          -- Roles are cluster-global: another database on a shared
          -- cluster may still reference skill_worker. Retain the
          -- NOLOGIN role; re-upgrade reuses it (CREATE guarded).
          RAISE NOTICE 'skill_worker role retained: dependent objects exist';
        END;
      END IF;
    END $$
    """,
    # intarray is dropped only when nothing depends on it (R-b's GIN
    # index is dropped by the R-b downgrade first).
    "DROP EXTENSION IF EXISTS intarray",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
