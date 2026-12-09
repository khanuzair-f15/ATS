-- S11 artefact-residency: PG-resident schema delta. SPEC BUILD ONLY --
-- not a migration; no Alembic revision is authored here (central
-- reservation pending). Disposable clusters only. Design:
-- S11_DESIGN.md (same directory). Base stubs mirror
-- gate3a-s1/build_schema.sql so the delta is reviewable standalone.
\set ON_ERROR_STOP on

CREATE EXTENSION IF NOT EXISTS intarray;
-- pg_trgm is NOT required by S11 (label trigram index removed; picker
-- is app-side over the artefact).

-- ===== base stubs (existing tables the S11 design alters) =====
CREATE TABLE public.platform (
    key text PRIMARY KEY, display_name text NOT NULL, family text NOT NULL
);
CREATE TABLE public.source (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    platform_key text NOT NULL REFERENCES public.platform(key) ON DELETE RESTRICT,
    tenant_key text NOT NULL, display_name text, entry_url text NOT NULL DEFAULT ''
);
CREATE TABLE public.job (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    origin_source_id uuid NOT NULL REFERENCES public.source(id) ON DELETE RESTRICT,
    origin_external_id text NOT NULL,
    title text NOT NULL, company text NOT NULL, company_normalized text NOT NULL,
    content_hash bytea NOT NULL, description_hash bytea,
    city_raw text, region_raw text, country_code text, location_raw text,
    remote_status text NOT NULL DEFAULT 'unknown',
    employment_type text NOT NULL DEFAULT 'unknown',
    salary_min numeric(12,2), salary_max numeric(12,2),
    salary_currency text, salary_period text NOT NULL DEFAULT 'unknown',
    salary_is_estimated boolean NOT NULL DEFAULT false,
    posted_at timestamptz, first_seen_at timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'unverified',
    is_canonical boolean NOT NULL DEFAULT true,
    sort_at timestamptz GENERATED ALWAYS AS (coalesce(posted_at, first_seen_at)) STORED,
    search_tsv_approved tsvector GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(title,'') || ' ' || coalesce(company,'') || ' ' ||
                    coalesce(company_normalized,'') || ' ' || coalesce(city_raw,'') || ' ' ||
                    coalesce(region_raw,'') || ' ' || coalesce(country_code,'') || ' ' ||
                    coalesce(location_raw,''))) STORED
);
CREATE TABLE public.job_occurrence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id uuid NOT NULL REFERENCES public.job(id) ON DELETE RESTRICT,
    source_id uuid NOT NULL REFERENCES public.source(id) ON DELETE RESTRICT,
    external_id text NOT NULL, source_url text NOT NULL DEFAULT '',
    apply_urls text[] NOT NULL DEFAULT '{}',
    title_as_posted text NOT NULL DEFAULT '',
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    is_live boolean NOT NULL DEFAULT true,
    UNIQUE (source_id, external_id)
);
-- F-S11-3 (A4): the publication key of the two-key fold carries
-- recorded_seq exactly like skill_approval_record (F-C7-1 fix
-- completed in spec). Fold order is recorded_seq (total order);
-- the (decided_at, recorded_at, id) ordering is retired for BOTH
-- keys — under tied stamps it folds same-transaction
-- approve(high UUID)+revoke(low UUID) to 'approve' (C proof 6).
-- MIGRATION-SCOPE NOTE: the production 0022 publication_approval_
-- record table is unchanged by this spec; the reserved migration
-- must add recorded_seq (identity), backfill existing rows in
-- recorded order, add the uniqueness + fold index below, and
-- switch the publication fold to recorded_seq. No migration is
-- authored here.
CREATE TABLE public.publication_approval_record (
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    recorded_seq bigint GENERATED ALWAYS AS IDENTITY,
    platform_key text NOT NULL REFERENCES public.platform(key) ON DELETE RESTRICT,
    tenant_key text NOT NULL, source_key text NOT NULL,
    decision text NOT NULL CHECK (decision IN ('approve','revoke')),
    decided_by text NOT NULL, decided_at timestamptz NOT NULL DEFAULT now(),
    evidence_ref text NOT NULL, rationale text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_publication_approval_record PRIMARY KEY (id),
    CONSTRAINT uq_publication_approval_record_seq UNIQUE (recorded_seq)
);
CREATE INDEX publication_approval_record_source_latest
    ON public.publication_approval_record (platform_key, tenant_key, source_key, recorded_seq DESC);

-- ===== dictionary version registry + current-version pointer =====
-- S11 delta vs C5: artefact SHA pins + stage-time counts/gates +
-- licence refs. This row IS the pointer instances verify against.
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
);
CREATE UNIQUE INDEX uq_skill_dictionary_version_one_active
    ON public.skill_dictionary_version (status) WHERE status = 'active';

-- ===== slim skill-id existence registry (S11 §2.8) =====
-- Labels/domains/reasons live in the artefact; identity windows and
-- merge targets stay PG-side so evidence arrays can be validated.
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
);

-- ===== weights epoch registry (weights bytes in artefacts) =====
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
    -- A2 two-epoch retention: dropped_at marks the weights artefact
    -- dropped (unservable from this commit onward; bundle removal at
    -- next deploy). The row itself is permanent audit evidence:
    -- df_vector_hash + weights_artifact_sha256 + fingerprints survive.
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
);
CREATE UNIQUE INDEX uq_skill_weights_epoch_one_current
    ON public.skill_weights_epoch (dict_version) WHERE status = 'current';
CREATE INDEX ix_skill_weights_epoch_dict_status
    ON public.skill_weights_epoch (dict_version, status);

-- ===== evidence side: unchanged from C5 =====
ALTER TABLE public.job_occurrence
    ADD COLUMN skill_ids integer[],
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
      (skill_extraction_state <> 'success' OR (skill_ids IS NOT NULL AND cardinality(skill_ids) >= 1 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))
      AND (skill_extraction_state <> 'success_none_recognized' OR (skill_ids IS NOT NULL AND cardinality(skill_ids) = 0 AND skill_dict_version IS NOT NULL AND skill_description_hash IS NOT NULL))),
    ADD CONSTRAINT ck_job_occurrence_skill_purge_shape CHECK (
      (NOT skill_purge_required OR skill_extraction_state = 'permission_blocked')
      AND (skill_extraction_state <> 'permission_blocked' OR skill_purge_required OR (skill_ids IS NULL AND skill_description_hash IS NULL)));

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
    ADD CONSTRAINT ck_job_skill_eligible_implies_canonical_open CHECK (NOT skill_match_eligible OR (is_canonical AND status = 'open'));

-- ===== approvals: C5 + F-C7-1 recorded_seq fix =====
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
);
-- Fold order is recorded_seq (total order); the C5 (decided_at,
-- recorded_at, id) ordering is retired per F-C7-1.
CREATE INDEX skill_approval_record_source_latest
    ON public.skill_approval_record (source_key, recorded_seq DESC);

ALTER TABLE public.source
    ADD COLUMN skill_permission_basis text NOT NULL DEFAULT 'restricted_no_retain',
    ADD COLUMN skill_permission_evidence_ref text,
    ADD COLUMN skill_permission_updated_at timestamptz,
    ADD CONSTRAINT ck_source_skill_permission_basis CHECK (skill_permission_basis IN ('permitted','restricted_retain_no_use','restricted_no_retain')),
    ADD CONSTRAINT ck_source_skill_permission_evidence CHECK (skill_permission_basis <> 'permitted' OR (skill_permission_evidence_ref IS NOT NULL AND btrim(skill_permission_evidence_ref) <> ''));

CREATE VIEW public.match_eligible_job WITH (security_barrier = true) AS
SELECT id, title, company, company_normalized, city_raw, region_raw,
       country_code, location_raw, remote_status, employment_type,
       salary_min, salary_max, salary_currency, salary_period,
       salary_is_estimated, posted_at, first_seen_at, sort_at,
       origin_source_id, is_canonical, status,
       skill_ids, skill_dict_version, job_skill_count
FROM public.job
WHERE skill_provenance_state = 'current' AND skill_match_eligible
  AND status = 'open' AND is_canonical;

CREATE INDEX job_skill_ids_gin ON public.job USING gin (skill_ids gin__int_ops)
    WHERE skill_provenance_state = 'current' AND skill_match_eligible
      AND status = 'open' AND is_canonical;
CREATE INDEX job_skill_stale ON public.job (id)
    WHERE skill_provenance_state = 'stale' AND is_canonical;

-- ===== triggers =====
-- Activation guard reads pinned counts (no alias/mapping tables exist).
CREATE OR REPLACE FUNCTION public.skill_dictionary_version_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_dictionary_version is append-only'; END IF;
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
  -- ('superseded','active') is the rollback flip (S11 §4.2); the
  -- activation guard above applies to it identically.
  RETURN NEW;
END $$;
CREATE TRIGGER trg_skill_dictionary_version_guard
  BEFORE UPDATE OR DELETE ON public.skill_dictionary_version
  FOR EACH ROW EXECUTE FUNCTION public.skill_dictionary_version_guard();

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
END $$;
CREATE TRIGGER trg_skill_id_registry_guard
  BEFORE UPDATE OR DELETE ON public.skill_id_registry
  FOR EACH ROW EXECUTE FUNCTION public.skill_id_registry_guard();

-- Evidence array validation against the slim registry (S11 §2.8).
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
END $$;
CREATE TRIGGER trg_job_occurrence_skill_ids_check
  BEFORE INSERT OR UPDATE OF skill_ids, skill_dict_version ON public.job_occurrence
  FOR EACH ROW EXECUTE FUNCTION public.skill_ids_registry_check();
CREATE TRIGGER trg_job_skill_ids_check
  BEFORE INSERT OR UPDATE OF skill_ids, skill_dict_version ON public.job
  FOR EACH ROW EXECUTE FUNCTION public.skill_ids_registry_check();

-- Weights SHA is set-once and immutable once the epoch leaves building.
-- A2: dropped_at is set-once and never cleared (no resurrection); a
-- dropped epoch can never become current again.
CREATE OR REPLACE FUNCTION public.skill_weights_epoch_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_weights_epoch is append-only'; END IF;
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
END $$;
CREATE TRIGGER trg_skill_weights_epoch_guard
  BEFORE UPDATE OR DELETE ON public.skill_weights_epoch
  FOR EACH ROW EXECUTE FUNCTION public.skill_weights_epoch_guard();

-- STOP-2 publish guard (A4 ruling): publish is BLOCKED pre-flip while
-- unresolved suspects would leave more than 2 retained artefacts
-- after the flip. Suspects are never dropped while unresolved (a
-- cleared epoch keeps its M22 §4.2 clearing path), so retained-after
-- = new current + every unresolved suspect + the retained
-- predecessor (when it is not itself a suspect). The guard fires on
-- the publish flip only (building -> current); rollback flips
-- (superseded -> current) keep the retained set unchanged and are
-- not guarded. A cross-row CHECK cannot express this, so a BEFORE
-- trigger is the enforcement equivalent; it mirrors
-- transitions.publish_blocking_suspects. The flip transaction
-- supersedes the old current first, but the predecessor pick also
-- treats a not-yet-superseded 'current' row as the most recent
-- superseded candidate, so the count is flip-order robust.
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
END $$;
CREATE TRIGGER trg_skill_weights_epoch_publish_guard
  BEFORE UPDATE OF status ON public.skill_weights_epoch
  FOR EACH ROW EXECUTE FUNCTION public.skill_weights_epoch_publish_guard();

-- A2 two-epoch retention, enforced in the publish transaction: when an
-- epoch becomes current, every other published epoch except the
-- retained predecessor is dropped in the same transaction (publish
-- E+2 drops E). The predecessor is the most recently superseded
-- epoch; a suspect epoch that was current when marked holds the slot
-- until M22 §4.2 resolution. An epoch turning unsafe drops its
-- artefact immediately (zero servability window). Suspect epochs are
-- never dropped while unresolved. Epoch rows are never deleted:
-- df_vector_hash, weights_artifact_sha256, fingerprints and N remain
-- as permanent audit evidence after the drop.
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
END $$;
CREATE TRIGGER trg_skill_weights_epoch_retention
  AFTER UPDATE OF status ON public.skill_weights_epoch
  FOR EACH ROW EXECUTE FUNCTION public.skill_weights_epoch_retention();

-- M22 cursor epoch state for one epoch row, evaluated at validation
-- time (freeze: expiry at validation, never sweeper-dependent).
-- Servable: current, or superseded-safe (retained, not retired,
-- superseded <= 24 h ago). Dropped/retired/expired -> 'retired'
-- (fail-closed pagination restart, never a re-score).
-- STOP-1: callers evaluate this fresh at validation time; no TTL
-- caching of servability. STOP-3: dictionary retention is part of
-- the decision (a retired dictionary retires its epochs, M22 §5.3
-- outer bound), matching Python classify_epoch_state incl. check
-- order (suspect/unsafe outrank retired/dropped/dict-retired).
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
END $$;

CREATE OR REPLACE FUNCTION public.append_only_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE TRIGGER trg_skill_approval_record_append_only
  BEFORE UPDATE OR DELETE ON public.skill_approval_record
  FOR EACH ROW EXECUTE FUNCTION public.append_only_guard();
CREATE TRIGGER trg_publication_approval_record_append_only
  BEFORE UPDATE OR DELETE ON public.publication_approval_record
  FOR EACH ROW EXECUTE FUNCTION public.append_only_guard();

-- ===== RLS + grants =====
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
    CREATE ROLE search_reader LOGIN;
  END IF;
END $$;
ALTER TABLE public.skill_dictionary_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_id_registry ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_weights_epoch ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_approval_record ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT SELECT ON public.skill_dictionary_version, public.skill_id_registry,
  public.skill_weights_epoch TO search_reader;
CREATE POLICY skill_dictionary_version_reader ON public.skill_dictionary_version FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_id_registry_reader ON public.skill_id_registry FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_weights_epoch_reader ON public.skill_weights_epoch FOR SELECT TO search_reader USING (true);
GRANT SELECT ON public.match_eligible_job TO search_reader;
GRANT SELECT (id, title, company, company_normalized, city_raw, region_raw,
  country_code, location_raw, remote_status, employment_type, salary_min,
  salary_max, salary_currency, salary_period, salary_is_estimated,
  posted_at, first_seen_at, sort_at, origin_source_id, is_canonical, status)
  ON public.job TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON public.source TO search_reader;
