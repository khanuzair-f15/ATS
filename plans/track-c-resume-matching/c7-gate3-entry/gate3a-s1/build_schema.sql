-- Gate 3a S1 disposable build: base-table stubs (pre-0024 shape subset)
-- + C5 SCHEMA_DESIGN DDL verbatim in effect. SPEC BUILD ONLY — not a
-- migration; no Alembic revision is authored here (central reservation
-- pending). Disposable clusters only.
\set ON_ERROR_STOP on

CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS intarray;

-- ===== base stubs (existing tables the C5 design alters) =====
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
CREATE TABLE public.publication_approval_record (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    platform_key text NOT NULL REFERENCES public.platform(key) ON DELETE RESTRICT,
    tenant_key text NOT NULL, source_key text NOT NULL,
    decision text NOT NULL CHECK (decision IN ('approve','revoke')),
    decided_by text NOT NULL, decided_at timestamptz NOT NULL DEFAULT now(),
    evidence_ref text NOT NULL, rationale text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);

-- ===== R-a: dictionary side (C5 §1.1-§1.5) =====
CREATE TABLE public.skill_dictionary_version (
    dict_version integer NOT NULL,
    status text NOT NULL DEFAULT 'building',
    normalization_version smallint NOT NULL,
    esco_version text, onet_version text,
    build_manifest_sha256 text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    activated_at timestamptz, superseded_at timestamptz, retired_at timestamptz,
    CONSTRAINT pk_skill_dictionary_version PRIMARY KEY (dict_version),
    CONSTRAINT ck_skill_dictionary_version_positive CHECK (dict_version > 0),
    CONSTRAINT ck_skill_dictionary_version_status CHECK (status IN ('building','active','superseded','retired')),
    CONSTRAINT ck_skill_dictionary_version_manifest_hash CHECK (build_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_skill_dictionary_version_active_stamp CHECK (status <> 'active' OR activated_at IS NOT NULL),
    CONSTRAINT ck_skill_dictionary_version_retired_stamp CHECK (status <> 'retired' OR retired_at IS NOT NULL)
);
CREATE UNIQUE INDEX uq_skill_dictionary_version_one_active
    ON public.skill_dictionary_version (status) WHERE status = 'active';

CREATE TABLE public.skill_dictionary (
    skill_id integer NOT NULL, introduced_in integer NOT NULL,
    retired_in integer, merged_into_skill_id integer,
    wave_introduced smallint NOT NULL,
    is_retired boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    label text NOT NULL, label_normalized text NOT NULL,
    domain text NOT NULL, retired_reason text,
    CONSTRAINT pk_skill_dictionary PRIMARY KEY (skill_id),
    CONSTRAINT fk_skill_dictionary_introduced_in FOREIGN KEY (introduced_in) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_dictionary_retired_in FOREIGN KEY (retired_in) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_dictionary_merged_into FOREIGN KEY (merged_into_skill_id) REFERENCES public.skill_dictionary(skill_id) ON DELETE RESTRICT,
    CONSTRAINT ck_skill_dictionary_id_positive CHECK (skill_id > 0),
    CONSTRAINT ck_skill_dictionary_domain CHECK (domain IN ('technology','cross_domain','other')),
    CONSTRAINT ck_skill_dictionary_retirement_coherent CHECK (is_retired = (retired_in IS NOT NULL)),
    CONSTRAINT ck_skill_dictionary_retired_after_introduced CHECK (retired_in IS NULL OR retired_in > introduced_in),
    CONSTRAINT ck_skill_dictionary_reason_coherent CHECK (is_retired = (retired_reason IS NOT NULL)),
    CONSTRAINT ck_skill_dictionary_reason_known CHECK (retired_reason IN ('merged','split','duplicate','out_of_scope','quality','other')),
    CONSTRAINT ck_skill_dictionary_merge_target CHECK (merged_into_skill_id IS NULL OR (merged_into_skill_id <> skill_id AND retired_reason = 'merged')),
    CONSTRAINT ck_skill_dictionary_labels_nonempty CHECK (btrim(label) <> '' AND btrim(label_normalized) <> '')
);
CREATE INDEX skill_dictionary_label_norm_idx ON public.skill_dictionary (label_normalized text_pattern_ops);
CREATE INDEX skill_dictionary_label_trgm_idx ON public.skill_dictionary USING gin (label_normalized gin_trgm_ops);

CREATE TABLE public.skill_label_history (
    skill_id integer NOT NULL, dict_version integer NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    old_label text NOT NULL, new_label text NOT NULL, change_reason text,
    CONSTRAINT pk_skill_label_history PRIMARY KEY (skill_id, dict_version, changed_at),
    CONSTRAINT fk_skill_label_history_skill FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary(skill_id) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_label_history_version FOREIGN KEY (dict_version) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT
);

CREATE TABLE public.skill_alias (
    alias_id integer NOT NULL GENERATED ALWAYS AS IDENTITY,
    skill_id integer NOT NULL,
    normalization_version smallint NOT NULL,
    introduced_in integer NOT NULL, retired_in integer,
    match_mode smallint NOT NULL, review_status smallint NOT NULL DEFAULT 0,
    surface_form_normalized text NOT NULL, surface_form_case text,
    context_rule_ref text,
    CONSTRAINT pk_skill_alias PRIMARY KEY (alias_id),
    CONSTRAINT fk_skill_alias_skill FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary(skill_id) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_alias_introduced_in FOREIGN KEY (introduced_in) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_alias_retired_in FOREIGN KEY (retired_in) REFERENCES public.skill_dictionary_version(dict_version) ON DELETE RESTRICT,
    CONSTRAINT ck_skill_alias_match_mode CHECK (match_mode IN (0,1,2,3)),
    CONSTRAINT ck_skill_alias_review_status CHECK (review_status IN (0,1,2)),
    CONSTRAINT ck_skill_alias_form_nonempty CHECK (btrim(surface_form_normalized) <> ''),
    CONSTRAINT ck_skill_alias_retired_after_introduced CHECK (retired_in IS NULL OR retired_in > introduced_in),
    CONSTRAINT ck_skill_alias_context_rule CHECK (match_mode <> 3 OR context_rule_ref IS NOT NULL),
    CONSTRAINT ck_skill_alias_case_form CHECK ((match_mode = 2) = (surface_form_case IS NOT NULL))
);
CREATE UNIQUE INDEX uq_skill_alias_active
    ON public.skill_alias (surface_form_normalized text_pattern_ops, skill_id)
    WHERE retired_in IS NULL;

CREATE TABLE public.skill_upstream_mapping (
    mapping_id bigint NOT NULL GENERATED ALWAYS AS IDENTITY,
    skill_id integer, include_in_seed boolean NOT NULL DEFAULT true,
    source text NOT NULL, source_version text NOT NULL,
    upstream_concept_id text, upstream_label text,
    modification_type text NOT NULL, licence text NOT NULL,
    segregation_flag text NOT NULL DEFAULT 'none',
    curation_status text NOT NULL DEFAULT 'pending_review',
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_skill_upstream_mapping PRIMARY KEY (mapping_id),
    CONSTRAINT fk_skill_upstream_mapping_skill FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary(skill_id) ON DELETE RESTRICT,
    CONSTRAINT ck_skill_upstream_mapping_source CHECK (source IN ('esco','onet','jobindex')),
    CONSTRAINT ck_skill_upstream_mapping_modification CHECK (modification_type IN ('verbatim_label','label_adapted','merged','split','alias_only','coined')),
    CONSTRAINT ck_skill_upstream_mapping_licence CHECK (licence IN ('CC-BY-4.0','CC-BY-SA-4.0','JobIndex-original')),
    CONSTRAINT ck_skill_upstream_mapping_segregation CHECK (segregation_flag IN ('none','transversal_cc_by_sa','isco08_derived','other_share_alike')),
    CONSTRAINT ck_skill_upstream_mapping_curation CHECK (curation_status IN ('accepted','rejected','pending_review')),
    CONSTRAINT ck_skill_upstream_mapping_coined_concept CHECK ((source = 'jobindex') = (upstream_concept_id IS NULL)),
    CONSTRAINT ck_skill_upstream_mapping_coined_licence CHECK ((source = 'jobindex') = (licence = 'JobIndex-original')),
    CONSTRAINT ck_skill_upstream_mapping_coined_modification CHECK (modification_type <> 'coined' OR source = 'jobindex'),
    CONSTRAINT ck_skill_upstream_mapping_segregated_excluded CHECK (segregation_flag = 'none' OR include_in_seed = false),
    CONSTRAINT ck_skill_upstream_mapping_segregated_no_skill CHECK (segregation_flag = 'none' OR skill_id IS NULL),
    CONSTRAINT ck_skill_upstream_mapping_sharealike_excluded CHECK (licence <> 'CC-BY-SA-4.0' OR include_in_seed = false),
    CONSTRAINT ck_skill_upstream_mapping_included_resolves CHECK (include_in_seed = (skill_id IS NOT NULL)),
    CONSTRAINT uq_skill_upstream_mapping_concept_skill UNIQUE NULLS NOT DISTINCT (source, source_version, upstream_concept_id, skill_id)
);
CREATE INDEX ix_skill_upstream_mapping_segregated
    ON public.skill_upstream_mapping (segregation_flag) WHERE segregation_flag <> 'none';

CREATE TABLE public.skill_weights_epoch (
    dict_version integer NOT NULL, weights_epoch integer NOT NULL,
    status text NOT NULL DEFAULT 'building', pre_suspect_status text,
    formula_version text NOT NULL DEFAULT 'idf1000_ln_v1',
    fingerprint_version smallint NOT NULL DEFAULT 1,
    input_fingerprint bytea NOT NULL, permission_fingerprint bytea NOT NULL,
    df_vector_hash bytea NOT NULL,
    eligible_job_count integer NOT NULL,
    trigger_kind text NOT NULL, trigger_ref text,
    computed_at timestamptz NOT NULL DEFAULT now(),
    superseded_at timestamptz, suspect_at timestamptz,
    unsafe_at timestamptz, unsafe_reason text, retired_at timestamptz,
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
    CONSTRAINT ck_skill_weights_epoch_superseded_stamp CHECK (status <> 'superseded' OR superseded_at IS NOT NULL)
);
CREATE UNIQUE INDEX uq_skill_weights_epoch_one_current
    ON public.skill_weights_epoch (dict_version) WHERE status = 'current';
CREATE INDEX ix_skill_weights_epoch_dict_status
    ON public.skill_weights_epoch (dict_version, status);

CREATE TABLE public.skill_weights (
    dict_version integer NOT NULL, weights_epoch integer NOT NULL,
    skill_id integer NOT NULL, df_count integer NOT NULL, weight integer NOT NULL,
    CONSTRAINT pk_skill_weights PRIMARY KEY (dict_version, weights_epoch, skill_id),
    CONSTRAINT fk_skill_weights_epoch FOREIGN KEY (dict_version, weights_epoch) REFERENCES public.skill_weights_epoch(dict_version, weights_epoch) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_weights_skill FOREIGN KEY (skill_id) REFERENCES public.skill_dictionary(skill_id) ON DELETE RESTRICT,
    CONSTRAINT ck_skill_weights_df CHECK (df_count >= 0),
    CONSTRAINT ck_skill_weights_weight CHECK (weight >= 1)
);

-- ===== R-b: evidence side (C5 §1.6-§1.10) =====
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

CREATE TABLE public.skill_approval_record (
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    platform_key text NOT NULL, tenant_key text NOT NULL, source_key text NOT NULL,
    decision text NOT NULL, decided_by text NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now(),
    evidence_ref text NOT NULL, rationale text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_skill_approval_record PRIMARY KEY (id),
    CONSTRAINT fk_skill_approval_record_platform_key FOREIGN KEY (platform_key) REFERENCES public.platform(key) ON DELETE RESTRICT,
    CONSTRAINT ck_skill_approval_record_decision_known CHECK (decision IN ('approve','revoke')),
    CONSTRAINT ck_skill_approval_record_tenant_key_nonempty CHECK (btrim(tenant_key) <> ''),
    CONSTRAINT ck_skill_approval_record_source_key_nonempty CHECK (btrim(source_key) <> ''),
    CONSTRAINT ck_skill_approval_record_decided_by_nonempty CHECK (btrim(decided_by) <> ''),
    CONSTRAINT ck_skill_approval_record_evidence_ref_nonempty CHECK (btrim(evidence_ref) <> ''),
    CONSTRAINT ck_skill_approval_record_rationale_nonempty CHECK (btrim(rationale) <> '')
);
CREATE INDEX skill_approval_record_source_latest
    ON public.skill_approval_record (source_key, decided_at DESC, recorded_at DESC, id DESC);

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

-- ===== triggers (C5 §6.2 + §1.1 activation guard) =====
CREATE OR REPLACE FUNCTION public.skill_dictionary_version_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE pending_aliases bigint; q1 bigint; q6 bigint;
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_dictionary_version is append-only'; END IF;
  IF NEW.status = 'active' AND OLD.status <> 'active' THEN
    SELECT count(*) INTO pending_aliases FROM public.skill_alias a
      JOIN public.skill_dictionary d ON d.skill_id = a.skill_id
     WHERE a.review_status = 0 AND a.retired_in IS NULL
       AND d.introduced_in <= NEW.dict_version
       AND (d.retired_in IS NULL OR d.retired_in > NEW.dict_version);
    IF pending_aliases > 0 THEN
      RAISE EXCEPTION 'activation blocked: % pending-review aliases (DO NOT ACTIVATE)', pending_aliases;
    END IF;
    SELECT count(*) INTO q1 FROM public.skill_upstream_mapping m
     WHERE m.segregation_flag <> 'none' AND m.skill_id IS NOT NULL;
    IF q1 > 0 THEN RAISE EXCEPTION 'activation blocked: Q1 segregated mappings %', q1; END IF;
    SELECT count(*) INTO q6 FROM (
      SELECT surface_form_normalized FROM public.skill_alias
       WHERE retired_in IS NULL GROUP BY 1
      HAVING count(DISTINCT skill_id) > 1 AND bool_or(match_mode <> 3)) s;
    IF q6 > 0 THEN RAISE EXCEPTION 'activation blocked: Q6 ambiguous forms %', q6; END IF;
  END IF;
  IF (OLD.status, NEW.status) NOT IN (('building','active'),('building','retired'),
      ('active','superseded'),('active','retired'),('superseded','retired'),
      ('building','building'),('active','active'),('superseded','superseded'),('retired','retired')) THEN
    RAISE EXCEPTION 'illegal dictionary version transition % -> %', OLD.status, NEW.status;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_skill_dictionary_version_guard
  BEFORE UPDATE OR DELETE ON public.skill_dictionary_version
  FOR EACH ROW EXECUTE FUNCTION public.skill_dictionary_version_guard();

CREATE OR REPLACE FUNCTION public.skill_dictionary_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_dictionary rows are retired, never deleted'; END IF;
  IF NEW.skill_id <> OLD.skill_id OR NEW.introduced_in <> OLD.introduced_in THEN
    RAISE EXCEPTION 'skill_id/introduced_in immutable';
  END IF;
  IF OLD.retired_in IS NOT NULL AND NEW.retired_in IS DISTINCT FROM OLD.retired_in THEN
    RAISE EXCEPTION 'retired_in is set-once';
  END IF;
  IF NEW.label <> OLD.label THEN
    IF NEW.label_normalized = OLD.label_normalized THEN
      RAISE EXCEPTION 'label change requires label_normalized change in same UPDATE';
    END IF;
    INSERT INTO public.skill_label_history (skill_id, dict_version, old_label, new_label)
    VALUES (OLD.skill_id,
            coalesce((SELECT dict_version FROM public.skill_dictionary_version WHERE status='building'),
                     (SELECT dict_version FROM public.skill_dictionary_version WHERE status='active'),
                     OLD.introduced_in),
            OLD.label, NEW.label);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_skill_dictionary_guard
  BEFORE UPDATE OR DELETE ON public.skill_dictionary
  FOR EACH ROW EXECUTE FUNCTION public.skill_dictionary_guard();

CREATE OR REPLACE FUNCTION public.skill_alias_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'skill_alias rows are retired, never deleted'; END IF;
  IF NEW.skill_id <> OLD.skill_id OR NEW.surface_form_normalized <> OLD.surface_form_normalized
     OR NEW.normalization_version <> OLD.normalization_version OR NEW.introduced_in <> OLD.introduced_in THEN
    RAISE EXCEPTION 'alias identity fields immutable';
  END IF;
  IF OLD.retired_in IS NOT NULL AND NEW.retired_in IS DISTINCT FROM OLD.retired_in THEN
    RAISE EXCEPTION 'retired_in is set-once';
  END IF;
  IF NEW.review_status < OLD.review_status THEN RAISE EXCEPTION 'review_status is forward-only'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_skill_alias_guard
  BEFORE UPDATE OR DELETE ON public.skill_alias
  FOR EACH ROW EXECUTE FUNCTION public.skill_alias_guard();

CREATE OR REPLACE FUNCTION public.append_only_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END $$;
CREATE TRIGGER trg_skill_label_history_append_only
  BEFORE UPDATE OR DELETE ON public.skill_label_history
  FOR EACH ROW EXECUTE FUNCTION public.append_only_guard();
CREATE TRIGGER trg_skill_approval_record_append_only
  BEFORE UPDATE OR DELETE ON public.skill_approval_record
  FOR EACH ROW EXECUTE FUNCTION public.append_only_guard();

CREATE OR REPLACE FUNCTION public.skill_weights_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN RAISE EXCEPTION 'skill_weights snapshots are immutable'; END IF;
  IF NOT EXISTS (SELECT 1 FROM public.skill_weights_epoch e
                  WHERE e.dict_version = OLD.dict_version AND e.weights_epoch = OLD.weights_epoch
                    AND (e.status = 'unsafe' OR e.retired_at IS NOT NULL)) THEN
    RAISE EXCEPTION 'skill_weights delete only on epoch purge transition';
  END IF;
  RETURN OLD;
END $$;
CREATE TRIGGER trg_skill_weights_guard
  BEFORE UPDATE OR DELETE ON public.skill_weights
  FOR EACH ROW EXECUTE FUNCTION public.skill_weights_guard();

-- ===== RLS + grants (C5 §5.1 house pattern, disposable roles) =====
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
    CREATE ROLE search_reader LOGIN;
  END IF;
END $$;
ALTER TABLE public.skill_dictionary_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_dictionary ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_label_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_alias ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_upstream_mapping ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_weights_epoch ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_weights ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.skill_approval_record ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT SELECT ON public.skill_dictionary_version, public.skill_dictionary,
  public.skill_label_history, public.skill_alias,
  public.skill_weights_epoch, public.skill_weights TO search_reader;
CREATE POLICY skill_dictionary_version_reader ON public.skill_dictionary_version FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_dictionary_reader ON public.skill_dictionary FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_label_history_reader ON public.skill_label_history FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_alias_reader ON public.skill_alias FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_weights_epoch_reader ON public.skill_weights_epoch FOR SELECT TO search_reader USING (true);
CREATE POLICY skill_weights_reader ON public.skill_weights FOR SELECT TO search_reader USING (true);
GRANT SELECT ON public.match_eligible_job TO search_reader;
-- column-level job grants mirror _SEARCH_JOB_COLUMNS discipline (no skill columns)
GRANT SELECT (id, title, company, company_normalized, city_raw, region_raw,
  country_code, location_raw, remote_status, employment_type, salary_min,
  salary_max, salary_currency, salary_period, salary_is_estimated,
  posted_at, first_seen_at, sort_at, origin_source_id, is_canonical, status)
  ON public.job TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON public.source TO search_reader;
