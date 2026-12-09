-- S11 measurement base DB: pre-C5 base stubs only (verbatim from
-- gate3a-s1/build_schema.sql stub section). Marginal deltas are
-- measured full-vs-base on identical corpora. Disposable only.
\set ON_ERROR_STOP on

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
