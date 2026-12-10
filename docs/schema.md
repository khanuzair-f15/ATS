# Schema

- **Status:** v2 — revised after adversarial review (see `plans/MUTATIONS.md` M-001).
  Frozen for Slice 1 once approved. Changes after S3 require a migration + mutation entry.
- **Engine:** PostgreSQL 16 (`pg_trgm`, `unaccent`, `pgcrypto`)
- **Authored as:** Postgres-native DDL intent, not ORM models (ADR 0001, reversal cost)
- **Implements:** invariants in `plans/jobindex-blueprint.md` §1

---

## 0. Corrections in v2 (what the review caught)

| Was | Now |
|---|---|
| `job` had a random UUID and no natural key | `job` carries `(origin_source_id, origin_external_id)` with a UNIQUE constraint — re-runs are idempotent by identity, not by luck |
| `UNIQUE (dedup_cluster_id)` made a merged cluster unrepresentable | `job_cluster` table + `is_canonical` + partial unique; losing jobs stay, hidden, with occurrences intact |
| Liveness guard triggered on `job` writes, which never happen on occurrence updates | Deferred constraint trigger on `job_occurrence` — the only table that can actually break the invariant |
| Absence-based closure had no start point | `job.stale_since_at` + `fetch_run.listing_complete`; the predicate is SQL, not prose |
| `fetch_run` written at completion | Written at **claim**, finalized at completion; `abandoned` outcome for crashes |
| Queue uniqueness was vacuous (`gen_random_uuid()` per insert) | Partial unique index on `source_id` for pending/running |
| No platform registry | `platform` table seeded from `docs/platforms.md`; `source.platform` is an FK |

---

## 1. Why these tables

| Table | Answers |
|---|---|
| `platform` | *What platforms exist, which class, which wave, which coverage state?* |
| `source` | *Where do we look, how often, is it healthy, how was it discovered?* |
| `job` | *What is the canonical opening?* (one row per ingested posting, pre-dedup) |
| `job_cluster` | *Which jobs are the same real-world opening?* |
| `job_occurrence` | *Where exactly did we see it, and when?* |
| `fetch_run` | *What did each attempt do?* (backing every coverage claim) |
| `change_event` | *What changed, when, from what value?* |
| `source_run_queue` | *What is scheduled next and who has it?* (ADR 0003) |

`dedup_candidate`, `dedup_rejected_edge` and `job_description_shingle` are created in S9.

---

## 2. Enums

```sql
CREATE TYPE transport_class AS ENUM
  ('api_json', 'embedded_json', 'html', 'headless', 'board_api');

CREATE TYPE platform_class AS ENUM ('C1', 'C2', 'C3', 'C4');

CREATE TYPE coverage_state AS ENUM
  ('implemented', 'tested', 'verified', 'outstanding');

CREATE TYPE refresh_tier AS ENUM ('hot', 'warm', 'cool', 'dormant');

CREATE TYPE source_health AS ENUM
  ('healthy', 'degraded', 'open', 'half_open', 'disabled');

CREATE TYPE tenant_status AS ENUM ('candidate', 'validated', 'rejected');

CREATE TYPE job_status AS ENUM ('open', 'stale', 'closed', 'unverified');

CREATE TYPE remote_status AS ENUM ('remote', 'hybrid', 'onsite', 'unknown');

CREATE TYPE employment_type AS ENUM
  ('full_time', 'part_time', 'contract', 'temporary', 'internship',
   'volunteer', 'per_diem', 'unknown');

CREATE TYPE salary_period AS ENUM ('year', 'month', 'week', 'day', 'hour', 'unknown');

CREATE TYPE fetch_outcome AS ENUM ('success', 'partial', 'failure', 'abandoned');

CREATE TYPE error_class AS ENUM
  ('none', 'transient', 'permanent', 'rate_limited', 'blocked', 'not_found', 'parse');

CREATE TYPE verification_status AS ENUM ('ok', 'not_found', 'error');

CREATE TYPE closure_evidence AS ENUM
  ('http_404', 'http_410', 'payload_marker', 'absent_from_full_listing', 'manual');
```

`unknown` is first-class everywhere. Guessing a remote status, employment type or
salary period to fill a column is a data-integrity defect.

---

## 3. `platform` (registry — seeded from `docs/platforms.md`)

Without this table, class, wave and coverage state live only in Markdown and the
coverage generator cannot be DB-backed (review finding M13).

| Column | Type | Notes |
|---|---|---|
| `key` | `text pk` | `greenhouse`, `workday`, `niceboard` |
| `strategy_token` | `uuid` | Active real worker's claim token |
| `strategy_lease_until` | `timestamptz` | Platform admission lease expiry |
| `strategy_next_at` | `timestamptz` | Earliest next platform request |
| `strategy_cooldown_until` | `timestamptz` | Shared upstream retry deadline |
| `display_name` | `text not null` | brief-exact name, e.g. `Lever.co` |
| `family` | `text not null` | `ats` / `board` |
| `class` | `platform_class not null` | C1–C4; **no EX** (ADR 0005 §A) |
| `wave` | `text not null` | `S3`,`S7`,`S8`,`S10`,`S11`,`S12`,`S13` |
| `transport` | `transport_class` | null only before a probe resolves it |
| `auth_kind` | `text not null default 'none'` | `none` / `token` / `partner` |
| `coverage_state` | `coverage_state not null default 'outstanding'` | four states, ADR 0005 §A |
| `coverage_reason` | `text` | required while `outstanding`; names the blocker and owner |
| `notes` | `text` | robots/ToS position |

```sql
ALTER TABLE platform ADD CONSTRAINT outstanding_requires_reason
  CHECK (coverage_state <> 'outstanding' OR coverage_reason IS NOT NULL);
```

`verified` is never asserted by this table alone: the coverage generator promotes a row
only when a `fetch_run` plus `job`/`job_occurrence` rows exist for a named tenant. A
migration seeds this from `docs/platforms.md`; a test asserts the table and the document
agree row-for-row, so the two cannot drift.

---

## 4. `source` — one row per **tenant**, not per platform

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid pk default gen_random_uuid()` | |
| `platform_key` | `text not null references platform(key)` | |
| `tenant_key` | `text not null` | board slug, company path, or `default` |
| `display_name` | `text` | employer name when known |
| `entry_url` | `text not null` | human-facing careers URL |
| `discovery_url` | `text` | resolved machine endpoint |
| `discovered_via` | `text not null default 'manual'` | `manual` / `sitemap` / `crawl` / `ats-slug` / `registry` |
| `tenant_status` | `tenant_status not null default 'candidate'` | |
| `transport_class` | `transport_class not null` | must equal the connector's declared class |
| `connector` | `text not null` | module implementing the Protocol |
| `refresh_tier` | `refresh_tier not null default 'warm'` | |
| `health` | `source_health not null default 'healthy'` | |
| `consecutive_failures` | `int not null default 0` | |
| `strategy_checkpoint` | `bytea` | Versioned source decision state |
| `strategy_status` | `jsonb` | Last fenced strategy report, excluding postings |
| `expected_min_jobs` | `int not null default 1` | 0-job runs are anomalous, not "healthy" |
| `last_success_at` | `timestamptz` | |
| `last_attempt_at` | `timestamptz` | |
| `next_due_at` | `timestamptz not null default now()` | **scheduling authority** (sargable) |
| `backoff_until` | `timestamptz` | circuit-breaker authority |
| `robots_note` | `text` | what robots.txt said at review time |
| `tos_note` | `text` | ToS position and reviewer |
| `rate_limit_rps` | `numeric(6,3) not null default 0.5` | |
| `max_concurrency` | `int not null default 1` | |
| `enabled` | `boolean not null default true` | |
| `config` | `jsonb not null default '{}'` | **never contains secrets** (ADR 0005) |
| `skill_permission_basis` | `text not null default 'restricted_no_retain'` | M23 basis: `permitted` / `restricted_retain_no_use` / `restricted_no_retain` (CHECK) |
| `skill_permission_evidence_ref` | `text` | required non-blank when basis is `permitted` (CHECK) |
| `skill_permission_updated_at` | `timestamptz` | last M23 basis change |
| `created_at` / `updated_at` | `timestamptz` | |

```sql
UNIQUE (platform_key, tenant_key);
CREATE INDEX source_due ON source (next_due_at) WHERE enabled;
ALTER TABLE source ADD CONSTRAINT config_no_secrets
  CHECK (NOT (config ?| ARRAY['token','password','secret','api_key','authorization']));
-- Gate 3a R-b (M23): only 'permitted' sources may feed skill matching.
ALTER TABLE source ADD CONSTRAINT ck_source_skill_permission_basis
  CHECK (skill_permission_basis IN ('permitted','restricted_retain_no_use','restricted_no_retain'));
ALTER TABLE source ADD CONSTRAINT ck_source_skill_permission_evidence
  CHECK (skill_permission_basis <> 'permitted'
         OR (skill_permission_evidence_ref IS NOT NULL AND btrim(skill_permission_evidence_ref) <> ''));
```

Secrets are resolved from the environment keyed by `source.id` (ADR 0005). A test
asserts no seeded `config` violates the check.

---

## 5. `job` — one row per ingested posting

Identity is `(origin_source_id, origin_external_id)`. A re-run upserts onto the same
row; there is no random-key race (review C1).

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid pk default gen_random_uuid()` | stable, never reused |
| `origin_source_id` | `uuid not null references source(id)` | where it was first ingested |
| `origin_external_id` | `text not null` | platform posting id |
| `title` | `text not null` | canonical title |
| `company` | `text not null` | display form |
| `company_normalized` | `text not null` | trigram matching + blocking key `B2` |
| `content_hash` | `bytea not null` | hash of normalized fields |
| `description_hash` | `bytea` | SHA-256 of description_html for change detection |
| `city_raw` | `text` | raw for display |
| `region_raw` | `text` | raw for display |
| `country_code` | `text` | `CHECK (country_code ~ '^[A-Z]{2}$')` |
| `location_raw` | `text` | as posted on the canonical occurrence |
| `remote_status` | `remote_status not null default 'unknown'` | |
| `employment_type` | `employment_type not null default 'unknown'` | |
| `salary_min` / `salary_max` | `numeric(12,2)` | normalized, nullable |
| `salary_currency` | `text` | `CHECK (~ '^[A-Z]{3}$')` |
| `salary_period` | `salary_period not null default 'unknown'` | |
| `salary_is_estimated` | `boolean not null default false` | |
| `posted_at` | `timestamptz` | nullable, source-provided |
| `first_seen_at` | `timestamptz not null default now()` | **immutable** |
| `last_checked_at` | `timestamptz` | advances only on completed fetch |
| `last_changed_at` | `timestamptz` | |
| `status` | `job_status not null default 'unverified'` | |
| `stale_since_at` | `timestamptz` | set on `open → stale`, cleared on reopen |
| `closure_evidence_kind` | `closure_evidence` | required when `closed` |
| `closure_evidence_at` | `timestamptz` | required when `closed` |
| `cluster_id` | `uuid references job_cluster(id)` | null until S9 |
| `is_canonical` | `boolean not null default true` | exactly one per cluster |
| `merged_into_job_id` | `uuid references job(id)` | set on non-canonical members |
| `dedup_prefix` | `text[]` | stored lexicographic prefix tokens for partitioned dedup (migration 0031, feature-flagged) |
| `dedup_token_count` | `integer` | title token count paired with `dedup_prefix` (migration 0031) |
| `sort_at` | `timestamptz generated always as (coalesce(posted_at, first_seen_at)) stored` | keyset pagination (review C11) |
| `search_tsv_approved` | `tsvector generated` | approved fields only; excludes description_text |
| `live_occurrence_count` | `integer not null default 0` | parent-row live-occurrence counter; maintained by liveness trigger (P12) |
| `skill_ids` | `integer[]` | derived skill-id union over eligible occurrences; null until materialized |
| `skill_dict_version` | `integer references skill_dictionary_version(dict_version)` | dictionary version the union was materialized under |
| `skill_provenance_state` | `text not null default 'stale'` | `current` / `stale` / `failed` (CHECK) |
| `skill_provenance_epoch` | `integer not null default 0` | recompute CAS fence; advances on every stale-mark |
| `skill_input_fingerprint` | `bytea` | 16-byte input fingerprint; required when `current` (CHECK) |
| `skill_match_eligible` | `boolean not null default false` | implies `current` + canonical + open (CHECK) |
| `job_skill_count` | `integer generated always as (coalesce(cardinality(skill_ids), 0)) stored` | |
| `dedup_prefix` | `text[]` | B 0031 partitioned-dedup prototype: token-prefix array for dedup candidate probes; null until materialized |
| `dedup_token_count` | `integer` | B 0031: token count paired with `dedup_prefix` |
| `created_at` / `updated_at` | `timestamptz` | |

```sql
-- identity: idempotent re-ingest
ALTER TABLE job ADD CONSTRAINT job_origin_identity
  UNIQUE (origin_source_id, origin_external_id);

-- salary sanity
ALTER TABLE job ADD CONSTRAINT salary_range_valid
  CHECK (salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max);
ALTER TABLE job ADD CONSTRAINT salary_currency_required
  CHECK ((salary_min IS NULL AND salary_max IS NULL) OR salary_currency IS NOT NULL);

-- closure evidence
ALTER TABLE job ADD CONSTRAINT closed_requires_evidence
  CHECK (status <> 'closed' OR (closure_evidence_kind IS NOT NULL
                                AND closure_evidence_at IS NOT NULL));
ALTER TABLE job ADD CONSTRAINT open_forbids_evidence
  CHECK (status <> 'open' OR (closure_evidence_kind IS NULL AND stale_since_at IS NULL));
ALTER TABLE job ADD CONSTRAINT stale_requires_since
  CHECK (status <> 'stale' OR stale_since_at IS NOT NULL);

-- canonical membership
ALTER TABLE job ADD CONSTRAINT merged_requires_cluster
  CHECK (merged_into_job_id IS NULL OR cluster_id IS NOT NULL);
ALTER TABLE job ADD CONSTRAINT canonical_cannot_be_merged
  CHECK (NOT (is_canonical AND merged_into_job_id IS NOT NULL));

-- S4-D repair Stage D: non-canonical cluster-member lookups.
CREATE INDEX job_cluster_members ON job (cluster_id)
  WHERE is_canonical = false AND cluster_id IS NOT NULL;

-- S4-D repair Stage E: raw trigram OR branches of the keyword predicate
-- (search_tsv_approved @@ q OR location_raw % q OR company % q). The existing
-- job_location_trgm/job_company_trgm indexes cover other expressions; without
-- these the whole disjunction degrades to a post-scan filter.
CREATE INDEX job_keyword_location_trgm ON job USING gin (location_raw gin_trgm_ops);
CREATE INDEX job_keyword_company_trgm ON job USING gin (company gin_trgm_ops);

-- Gate 3a R-b: skill matching reads only current, eligible, open,
-- canonical jobs (intarray GIN); the stale index feeds recompute claims.
CREATE INDEX job_skill_ids_gin ON job USING gin (skill_ids gin__int_ops)
  WHERE skill_provenance_state = 'current' AND skill_match_eligible
    AND status = 'open' AND is_canonical;
CREATE INDEX job_skill_stale ON job (id)
  WHERE skill_provenance_state = 'stale' AND is_canonical;
```

### The dedup model, stated correctly (review C2)

A cluster is **not** "one job row with a cluster id". It is:

```sql
CREATE TABLE job_cluster (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_job_id uuid NOT NULL UNIQUE REFERENCES job(id),
  dedup_version text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
```

- Every job keeps its own row and its own occurrences. Occurrences are never moved
  or deleted (invariant 5).
- Exactly one member per cluster is `is_canonical = true`; the rest carry
  `merged_into_job_id`. Enforced by:

```sql
CREATE UNIQUE INDEX job_one_canonical_per_cluster
  ON job (cluster_id) WHERE is_canonical AND cluster_id IS NOT NULL;
```

- `/v1/jobs` filters `is_canonical = true`. A merged duplicate therefore **stops
  appearing** without any row being deleted — which is what the v1 design got wrong.
- `/v1/jobs/{id}` for a canonical job returns occurrences across all cluster members.

#### Authority and write order (verification finding, `plans/MUTATIONS.md` M-002)

Three columns describe the same fact, so the design names one as authoritative:

| Column | Role |
|---|---|
| `job_cluster.canonical_job_id` | **authority** — the cluster's chosen representative |
| `job.is_canonical` | maintained denormalization, so search never joins `job_cluster` |
| `job.merged_into_job_id` | audit pointer for a losing row; never used for filtering |

Without a rule tying them together, `canonical_job_id` can point at a row whose
`is_canonical = false`. The partial unique index does not catch that (it constrains two
*canonical* rows, not zero), and the result is a cluster that exists in the table but
is invisible in `/v1/jobs` — a silently missing job, which is worse than a duplicate.
Enforced with a deferred constraint trigger, fired at commit like the liveness guard:

```sql
CREATE CONSTRAINT TRIGGER cluster_has_canonical
  AFTER INSERT OR UPDATE ON job_cluster
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_cluster_canonical();

-- assert_cluster_canonical() raises unless:
--   EXISTS (SELECT 1 FROM job WHERE id = NEW.canonical_job_id
--                             AND cluster_id = NEW.id AND is_canonical)
```

`job_cluster.canonical_job_id` and `job.cluster_id` reference each other, so neither can
be populated first. The only valid write order inside one transaction is:

1. insert the canonical `job` with `cluster_id = NULL`,
2. insert `job_cluster` with `canonical_job_id = <that job>`,
3. `UPDATE job SET cluster_id = <cluster>` for every member, including the canonical one.

Splitting this across transactions is a bug, not a style choice; the deferred trigger is
what makes the intermediate state legal instead of invisible.

### Immutability of `first_seen_at`

```sql
CREATE FUNCTION job_first_seen_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.first_seen_at <> OLD.first_seen_at THEN
    RAISE EXCEPTION 'job.first_seen_at is immutable';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER job_first_seen_guard BEFORE UPDATE ON job
  FOR EACH ROW EXECUTE FUNCTION job_first_seen_immutable();
```

---

## 6. `job_occurrence` — never deleted, never merged

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid pk` | |
| `job_id` | `uuid not null references job(id)` | |
| `source_id` | `uuid not null references source(id)` | |
| `external_id` | `text not null` | platform's posting id |
| `source_url` | `text not null` | listing as seen |
| `apply_urls` | `text[] not null default '{}'` | **all** apply targets (review m2) |
| `title_as_posted` | `text not null` | **verbatim** |
| `location_as_posted` | `text` | **verbatim** |
| `first_seen_at` | `timestamptz not null default now()` | |
| `last_seen_at` | `timestamptz not null` | last time a listing contained it |
| `last_verified_at` | `timestamptz` | last successful detail fetch |
| `last_verification_status` | `verification_status` | enum, not free text |
| `is_live` | `boolean not null default true` | guarded by deferred trigger (§8) |
| `fetch_run_id` | `uuid references fetch_run(id)` | **the fetch run that recorded this occurrence**; null for legacy rows |
| `skill_ids_enc` | `bytea` | VA delta-varint skill ids; null = not extracted or M23-purged, empty bytea = none recognized |
| `skill_dict_version` | `integer references skill_dictionary_version(dict_version)` | dictionary version the evidence was extracted under |
| `skill_extraction_state` | `text not null default 'pending'` | extraction lifecycle state (CHECK) |
| `skill_description_hash` | `bytea` | 16-byte hash of the extracted description (CHECK) |
| `skill_attempts` | `smallint not null default 0` | 0–5 (CHECK) |
| `skill_next_retry_at` | `timestamptz` | next extraction retry time |
| `skill_last_error_code` | `text` | non-blank when set (CHECK) |
| `skill_purge_required` | `boolean not null default false` | M23 purge pending; implies `permission_blocked` (CHECK) |

```sql
UNIQUE (source_id, external_id);
CREATE INDEX occurrence_job_live ON job_occurrence (job_id) WHERE is_live;
CREATE INDEX occurrence_source_stale ON job_occurrence (source_id, is_live, last_seen_at);
CREATE INDEX occurrence_next_check ON job_occurrence (source_id, last_seen_at);
CREATE INDEX occurrence_fetch_run ON job_occurrence (fetch_run_id) WHERE fetch_run_id IS NOT NULL;
-- S4-D repair Stage D: candidate hydration (unconditional — hydration must also
-- reach historical/non-live rows, unlike the partial liveness index above).
CREATE INDEX job_occurrence_job ON job_occurrence (job_id);
-- S4-D repair Stage F: ordered live-occurrence access path for the source
-- directory LATERAL window (no blocking sort per source).
CREATE INDEX occurrence_source_live_order
  ON job_occurrence (source_id, first_seen_at, id) WHERE is_live;
```

`UNIQUE (source_id, external_id)` is the pipeline's idempotency key.

**Derivation rule for `is_live`** (documented, and enforced by trigger in §8):
`is_live = (last_seen_at >= started_at of the most recent listing_complete fetch_run
for this source)`. A detail 404 sets `last_verification_status = 'not_found'` but does
**not** by itself set `is_live = false`.

**Coverage verification evidence**: A platform is `verified` only when at least one
live `job_occurrence` has a non-null `fetch_run_id` pointing to a `fetch_run` with
`outcome = 'success'`, `listing_complete = true`, `jobs_found > 0`, and
`finished_at IS NOT NULL`. The occurrence and run must have the same `source_id`.
The stored run ID identifies the recording run. A legacy row with a null link
cannot verify a run. Coverage uses the stored liveness flag and imposes no
additional time window on `last_seen_at`.

---

## 7. `fetch_run` — written at claim, finalized at completion

Review C5: writing this row at completion loses the row entirely on a crash, which is
the one case invariant 3 exists to cover.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid pk default gen_random_uuid()` | |
| `source_id` | `uuid not null references source(id)` | |
| `queue_id` | `bigint` | Queue row identifier retained after pruning |
| `attempt` | `int not null default 1` | One-based execution attempt. Pre-0005 rows keep their original run ID and are assigned 1. |
| `started_at` | `timestamptz not null default now()` | |
| `finished_at` | `timestamptz` | null while running |
| `outcome` | `fetch_outcome` | null while running; `abandoned` on crash |
| `http_status` | `int` | |
| `error_class` | `error_class not null default 'none'` | |
| `error_detail` | `text` | truncated |
| `jobs_found` | `int not null default 0` | |
| `jobs_new` | `int not null default 0` | |
| `jobs_unchanged` | `int not null default 0` | Previously known posts with no material change |
| `jobs_rejected` | `int not null default 0` | Invalid normalized posting identities in the received page |
| `jobs_updated` | `int not null default 0` | |
| `jobs_stale` | `int not null default 0` | |
| `jobs_closed` | `int not null default 0` | |
| `admission_deferred` | `int not null default 0` | postings deferred by S-1 admission control (migration 0025) |
| `deferred_admitted` | `int not null default 0` | deferred postings admitted on re-presentation (migration 0025) |
| `deferred_expired` | `int not null default 0` | deferred postings expired by vanish rule / horizon (migration 0025) |
| `deferred_overflow` | `int not null default 0` | denied identities beyond the deferred record cap, counted exactly once, never indexed (migration 0026 provisional) |
| `pages_fetched` / `pages_expected` | `int` | |
| `listing_complete` | `boolean not null default false` | **the only closure gate** |
| `duration_ms` | `int` | |
| `worker_id` | `text` | |

```sql
ALTER TABLE fetch_run ADD CONSTRAINT uq_fetch_run_queue_attempt UNIQUE (queue_id, attempt);
CREATE INDEX fetch_run_source_time ON fetch_run (source_id, started_at DESC);
CREATE INDEX fetch_run_failures ON fetch_run (source_id, started_at DESC)
  WHERE outcome IN ('failure','abandoned');
CREATE INDEX fetch_run_complete_listing ON fetch_run (source_id, started_at DESC)
  WHERE listing_complete;
```

`listing_complete` is set by the connector declaring its own completeness capability
(`Connector.completeness: 'full' | 'windowed' | 'unknown'`) and only becomes true when
every expected page returned. A connector that cannot prove completeness declares
`windowed` and is **never** eligible for absence-based closure.

---

## 8. Liveness enforcement (review C3, M5)

`is_live` is the only field whose change can violate invariant 2, so the guard lives
on the table that changes it, as a deferred constraint trigger.

```sql
CREATE FUNCTION assert_open_jobs_have_live_occurrence() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE bad record;
BEGIN
  SELECT j.id INTO bad
  FROM job j
  WHERE j.status = 'open'
    AND NOT EXISTS (SELECT 1 FROM job_occurrence o
                    WHERE o.job_id = j.id AND o.is_live)
  LIMIT 1;
  IF FOUND THEN
    RAISE EXCEPTION 'job % is open with zero live occurrences', bad.id;
  END IF;
  RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER occurrence_liveness_guard
  AFTER INSERT OR UPDATE OF is_live, job_id ON job_occurrence
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_open_jobs_have_live_occurrence();

CREATE CONSTRAINT TRIGGER job_status_liveness_guard
  AFTER INSERT OR UPDATE OF status ON job
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION assert_open_jobs_have_live_occurrence();
```

Deferred so a transaction may set liveness first and status second in either order.
The reopen path (`closed → open`) is therefore: upsert occurrence with
`is_live = true`, then set status — both in one transaction.

Note the cost: this scans `job` where `status='open'`. The partial index
`job_open_liveness ON job (id) WHERE status = 'open'` plus
`occurrence_job_live` keeps it to an index probe per statement.

---

## 9. `change_event`

| Column | Type | Notes |
|---|---|---|
| `id` | `bigserial pk` | |
| `job_id` | `uuid not null references job(id)` | |
| `occurrence_id` | `uuid references job_occurrence(id)` | null for canonical-level change |
| `fetch_run_id` | `uuid references fetch_run(id)` | provenance |
| `field` | `text not null` | |
| `old_value` / `new_value` | `text` | |
| `detected_at` | `timestamptz not null default now()` | |

```sql
-- idempotent replay (review M8): a re-run cannot duplicate an identical event.
-- Compacted in 0027 (E2): content fields change at most once per
-- (occurrence, run), so new_value leaves the content key; status
-- transitions (open->stale->closed in one run) keep it.
CREATE UNIQUE INDEX change_event_idempotent_content
  ON change_event (occurrence_id, field, fetch_run_id) WHERE field <> 'status';
CREATE UNIQUE INDEX change_event_idempotent_status
  ON change_event (occurrence_id, new_value, fetch_run_id) WHERE field = 'status';
CREATE INDEX change_event_job_time ON change_event (job_id, detected_at DESC);
-- change_event_run (fetch_run_id) dropped in 0027: no production reader.
```

No `UPDATE`/`DELETE` grants for the application role.

---

## 10. `source_run_queue`

```sql
CREATE TYPE queue_state AS ENUM
  ('pending','running','succeeded','failed','abandoned');

CREATE TABLE source_run_queue (
  id            bigserial PRIMARY KEY,
  source_id     uuid NOT NULL REFERENCES source(id) ON DELETE CASCADE,
  run_id        uuid NOT NULL DEFAULT gen_random_uuid(),
  available_at  timestamptz NOT NULL DEFAULT now(),
  claimed_at    timestamptz,
  claimed_by    text,
  heartbeat_at  timestamptz,
  attempts      int NOT NULL DEFAULT 0,
  state         queue_state NOT NULL DEFAULT 'pending',
  UNIQUE (source_id, run_id)
);

-- the real uniqueness (review C6): one live attempt per source
CREATE UNIQUE INDEX queue_one_live_per_source
  ON source_run_queue (source_id) WHERE state IN ('pending','running');

CREATE INDEX queue_pending ON source_run_queue (available_at) WHERE state = 'pending';
```

The `ON DELETE CASCADE` here only clears ephemeral queue rows. It cannot be used to
erase history: `job_occurrence.source_id` and `fetch_run.source_id` both reference
`source(id)` **without** a cascade, so a `source` row that has ever produced evidence
cannot be deleted at all (review M1). The rollback for a bad source is `enabled = false`,
never `DELETE`.

`fetch_run.queue_id` is deliberately **not** a foreign key: the queue is prunable and
`fetch_run` is the audit record that must outlive it.

### Claim (joins `source`, so `open` sources are genuinely not claimed)

```sql
UPDATE source_run_queue q
SET state = 'running', claimed_at = now(), claimed_by = $1,
    heartbeat_at = now(), attempts = q.attempts + 1
WHERE q.id = (
  SELECT q2.id
  FROM source_run_queue q2
  JOIN source s ON s.id = q2.source_id
  WHERE q2.state = 'pending'
    AND q2.available_at <= now()
    AND s.enabled
    AND s.health <> 'open'
    AND (s.backoff_until IS NULL OR s.backoff_until <= now())
  ORDER BY q2.available_at
  FOR UPDATE OF q2 SKIP LOCKED
  LIMIT 1
)
RETURNING q.*;
```

### Reclaim (specified, not implied)

```sql
WITH stale AS (
  UPDATE source_run_queue
  SET state = 'pending', claimed_by = NULL, claimed_at = NULL
  WHERE state = 'running' AND heartbeat_at < now() - interval '15 minutes'
  RETURNING id, source_id, attempts
)
UPDATE fetch_run f
SET outcome = 'abandoned', finished_at = now(),
    error_class = 'transient', error_detail = 'worker heartbeat expired'
FROM stale
WHERE f.queue_id = stale.id AND f.source_id = stale.source_id
  AND f.attempt = stale.attempts AND f.outcome IS NULL;
```

`abandoned`, not `failure` — a crash is not a network fault and must not be counted
against the source's success rate (review C5).

---

## 11. State machine: `job.status`

```
   (first ingest)
        │
        ▼
  ┌─────────────┐  detail OK      ┌────────────┐  absent from successful,
  │ unverified  │────────────────►│    open    │  complete listing
  └─────────────┘                 └─────┬──────┘──────────────┐
                                        │                     ▼
                                        │               ┌───────────┐
                                        │               │   stale   │
        positive evidence only          │               └─────┬─────┘
        (404/410/marker/absence)        ▼                     │ policy window
                                  ┌────────────┐              │ elapsed
                                  │   closed   │◄─────────────┘
                                  └─────┬──────┘
                                        │ occurrence reappears in successful listing
                                        └──────────────► open
```

| Transition | Required evidence | Gate |
|---|---|---|
| `unverified → open` | detail fetch succeeded | `is_live = true` |
| `open → stale` | absent from a **successful**, `listing_complete` fetch | sets `stale_since_at` |
| `stale → closed` | `stale_since_at` older than policy window, **or** 404/410/marker | `closure_evidence_kind` |
| `open → closed` | 404/410 on detail URL, or explicit marker | `closure_evidence_kind` |
| `closed → open` | occurrence reappears in a successful listing | `is_live = true` first |
| `* → open` **never** via | timeout, 429, 5xx, TLS, parse error, `partial` | — |

### The closure predicate, as SQL (review C4)

This is the only query allowed to close jobs. It is a database object, not Python:

```sql
-- candidates: stale past the window, whose source has since completed a full listing
SELECT j.id
FROM job j
JOIN job_occurrence o ON o.job_id = j.id AND o.is_live = false
WHERE j.status = 'stale'
  AND j.stale_since_at < now() - interval '72 hours'
  AND EXISTS (
    SELECT 1 FROM fetch_run f
    WHERE f.source_id = o.source_id
      AND f.listing_complete
      AND f.outcome = 'success'
      AND f.started_at > j.stale_since_at
  );
```

A `partial`, `abandoned`, `failure`, rate-limited or blocked run cannot satisfy
`listing_complete`, so failure-to-close is structural rather than a code convention.

---

## 12. Normalization contract

| Field group | Normalized | Raw | If unparseable |
|---|---|---|---|
| Location | `city_raw`, `region_raw`, `country_code` | `location_raw` | keys null, raw kept |
| Salary | `salary_min/max/currency/period` | — | normalized null |
| Title | `job.title` | `occurrence.title_as_posted` | both always present |
| Description | `description_text` | `description_html` | `''` allowed; never NULL (review m3) |

Employment type and remote status default to `unknown`. Inference is allowed only from
explicit markers or unambiguous phrases, and the inference is recorded in
`change_event` on first write.

---

## 13. S1 baseline table set (explicit, so the migration is not rewritten twice)

**S1 creates:** `platform`, `source`, `job`, `job_cluster`, `job_occurrence`,
`fetch_run`, `change_event`, all enums, all constraints and indexes in §2–§11.

**S2 adds:** no schema change. It adds `jobindex.cli coverage`, which reads these
tables and regenerates the `Coverage` column across the four states — `verified` is a
derived fact from S2 onward, never a hand edit.

**S5 adds:** `source_run_queue` + queue indexes + reclaim.

**S9 adds:** `dedup_candidate`, `dedup_rejected_edge`, `job_description_shingle`,
`job.cluster_id` backfill.

**Not in S1:** queue tables, dedup tables. `job.cluster_id` exists from day one
(nullable) so the canonical filter is stable from the first API call.

---

## 14. Access

- Application role: `SELECT/INSERT/UPDATE`; `DELETE` only on `source_run_queue`.
- No `UPDATE`/`DELETE` on `change_event`.
- `job_occurrence` rows are never deleted. Disabling a source is a flag, not a delete.
  (The S3 rollback instruction is corrected accordingly — see `plans/MUTATIONS.md`.)

---

## 15. `publication_approval_record` — append-only publication decisions (Phase H, migration 0022)

One row per publication decision (approve/revoke) for a source: who decided,
when, on what evidence, and why. The latest decision per `source_key` wins;
a revoke removes the source from any `PublicationPolicy` built from the
records. Keyed by stable public identity (`platform_key` + `tenant_key` →
`source_key`), not `source.id`, matching the policy's key space.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid not null default gen_random_uuid()` | primary key |
| `record_seq` | `bigint not null generated always as identity` | F mf1 fold tie-break; unique (`uq_publication_approval_record_seq`) |
| `platform_key` | `text not null references platform(key)` | decision cannot name an unregistered platform |
| `tenant_key` | `text not null` | non-blank (CHECK) |
| `source_key` | `text not null` | computed public key (`platform-tenant`, escaped) |
| `decision` | `text not null` | `approve` or `revoke` (CHECK) |
| `decided_by` | `text not null` | non-blank (CHECK) |
| `decided_at` | `timestamptz not null default now()` | when the decision was made |
| `evidence_ref` | `text not null` | checklist/evidence reference, non-blank (CHECK) |
| `rationale` | `text not null` | non-blank (CHECK) |
| `recorded_at` | `timestamptz not null default now()` | when the row was written |
| `record_seq` | `bigint not null generated always as identity` | recording-order tie-break (M-F1) |

Append-only is enforced in the database: trigger
`publication_approval_record_no_update_delete` (BEFORE UPDATE OR DELETE)
raises, so history cannot be rewritten. RLS is enabled with no policies and
all privileges are revoked from PUBLIC/`anon`/`authenticated`/`search_reader`
(Data API defense in depth, as in migration 0021). Index
`publication_approval_record_source_latest (source_key, decided_at DESC,
recorded_at DESC, record_seq DESC)` serves latest-decision lookups.

The fold orders decisions by (decided_at, recorded_at, record_seq) and
fails closed on ambiguity: conflicting decisions sharing the latest
(decided_at, recorded_at) stamp leave the source unapproved (F mf1).

Migration 0022 is prepared and disposable-DB tested locally; applying it to
the hosted project requires separate approval.

## 16. `storage_budget_state` — S-1 admission accounting singleton (migration 0025)

One row (`id = 1`): the reconciled database size at the current epoch start
plus the maintained counter of bytes charged since that measurement, so
`accounted_bytes = measured_db_bytes + reserved_bytes`. Admission
transactions lock this row `FOR UPDATE` (lock position 1 of the safeguards
design's global lock ordering), serializing admission decisions. Seeded by
migration 0025 with epoch 1 and an in-migration `pg_database_size`
measurement taken after the 0025 tables exist.

| Column | Type | Notes |
|---|---|---|
| `id` | `smallint not null` | primary key, CHECK `id = 1` (singleton) |
| `epoch` | `bigint not null default 1` | reconciliation epoch, CHECK `>= 1` |
| `measured_db_bytes` | `bigint not null` | `pg_database_size` at epoch start, CHECK `>= 0` |
| `measured_at` | `timestamptz not null` | when `measured_db_bytes` was measured |
| `relation_bytes` | `jsonb not null default '{}'` | per-relation `pg_total_relation_size` at reconcile |
| `reserved_bytes` | `bigint not null default 0` | charged bytes not yet absorbed into a measurement, CHECK `>= 0` |
| `drift_bytes` | `bigint not null default 0` | last reconciliation drift (measured − accounted), signed |
| `drift_at` | `timestamptz` | when drift was last recorded |
| `updated_at` | `timestamptz not null default now()` | |

## 17. `storage_admission_reservation` — S-1 reservation ledger (migration 0025)

One row per admission reservation: estimated bytes charged before persist,
trued up exactly once by the persist transaction (fenced `state = 'active'`
transition), with the `reserved_bytes` delta applied post-commit under the
`delta_applied_at` guard. Expiry is the backstop for workers that die
between reserve and persist. `committed_at` is set for both `committed` and
`reconciled` (reconciliation re-labels old-epoch committed rows);
`released_at` for both `released` and `expired` (the expiry sweep stamps
it). Indexes: `reservation_active_expiry (expires_at) WHERE state =
'active'`, `reservation_source_state (source_id, state)`,
`reservation_epoch_state (epoch, state)`.

| Column | Type | Notes |
|---|---|---|
| `id` | `bigint not null generated always as identity` | primary key |
| `source_id` | `uuid not null references source(id)` | admission is per source persist |
| `fetch_run_id` | `uuid references fetch_run(id)` | run that reserved, SET NULL on delete |
| `worker_id` | `text not null` | reserving worker |
| `claim_token` | `text` | queue fencing token; true-up/release must match it |
| `state` | `text not null` | `active`/`committed`/`released`/`expired`/`reconciled` (CHECK) |
| `epoch` | `bigint not null` | budget epoch at reserve time, CHECK `>= 1` |
| `est_new_jobs` | `integer not null` | CHECK `>= 0` |
| `est_new_occurrences` | `integer not null` | CHECK `>= 0` |
| `est_deferred` | `integer not null default 0` | postings this admission deferred, CHECK `>= 0` |
| `est_bytes` | `bigint not null` | charged estimate, CHECK `>= 0` |
| `actual_new_jobs` | `integer` | trued-up count, CHECK `>= 0` |
| `actual_new_occurrences` | `integer` | trued-up count, CHECK `>= 0` |
| `actual_bytes` | `bigint` | trued-up bytes, required once committed (CHECK) |
| `created_at` | `timestamptz not null default now()` | |
| `expires_at` | `timestamptz not null` | CHECK `expires_at > created_at` |
| `committed_at` | `timestamptz` | set iff state is `committed`/`reconciled` (CHECK) |
| `delta_applied_at` | `timestamptz` | post-commit counter delta applied; committed states only (CHECK) |
| `released_at` | `timestamptz` | set iff state is `released`/`expired` (CHECK) |

## 18. `job_tombstone` — S-5 tombstone kinds (migration 0025)

One row per `(origin_source_id, origin_external_id, kind)`; an identity may
hold both kinds at once and kinds are never merged. `closed_evicted` was a
job row: closure evidence kind/timestamp, `was_canonical` and
`first_seen_at` are required, deferral fields are forbidden, horizon is
3 years then field-shed. `quota_deferred` never was a job row: closure
evidence is forbidden, deferred reason + quota snapshot are required, and
rows are never shed (`shed_stage = 0`). `cluster_id` and `admitted_job_id`
deliberately have no FK — both are historical references whose targets may
legitimately be deleted. Shed consistency is constraint-enforced (stage 1
⇒ `description_hash` null; stage 2 ⇒ `cluster_id` null). Every query over
this table names its kind predicate. Indexes: `tombstone_deferred_queue
(origin_source_id, first_deferred_at) WHERE kind = 'quota_deferred' AND
state = 'active'`, `tombstone_expiry (expires_at) WHERE state = 'active'`,
`tombstone_cluster (cluster_id) WHERE kind = 'closed_evicted' AND
cluster_id IS NOT NULL`, `tombstone_kind_state (kind, state)`.

| Column | Type | Notes |
|---|---|---|
| `origin_source_id` | `uuid not null references source(id)` | primary key part |
| `origin_external_id` | `text not null` | primary key part |
| `kind` | `text not null` | primary key part; `closed_evicted`/`quota_deferred` (CHECK) |
| `state` | `text not null default 'active'` | `active`/`admitted`/`expired` (CHECK) |
| `content_hash` | `bytea not null` | posting content hash at eviction/deferral |
| `description_hash` | `bytea` | shed at stage 1 (`closed_evicted` only) |
| `cluster_id` | `uuid` | historical cluster, no FK; shed at stage 2 |
| `was_canonical` | `boolean` | required for `closed_evicted`, forbidden for `quota_deferred` (CHECK) |
| `closure_evidence_kind` | `closure_evidence` | reuses the job evidence enum; kind-conditional (CHECK) |
| `closure_evidence_at` | `timestamptz` | kind-conditional (CHECK) |
| `first_seen_at` | `timestamptz` | the job's first-seen time; required for `closed_evicted` (CHECK) |
| `change_event_count` | `integer` | forbidden for `quota_deferred` (CHECK), CHECK `>= 0` |
| `last_change_at` | `timestamptz` | last change event time before eviction |
| `first_deferred_at` | `timestamptz` | `quota_deferred` only (CHECK) |
| `last_seen_at` | `timestamptz` | `quota_deferred` only (CHECK) |
| `last_seen_run_id` | `uuid references fetch_run(id)` | run that last saw the deferred posting, SET NULL |
| `seen_count` | `integer not null default 0` | CHECK `>= 0` |
| `deferred_reason` | `text` | `source_quota`/`global_budget`/`accounting_stale` (CHECK) |
| `quota_snapshot` | `jsonb` | quota inputs at denial; required for `quota_deferred` (CHECK) |
| `admitted_job_id` | `uuid` | historical link, no FK; required once admitted (CHECK) |
| `admitted_at` | `timestamptz` | set iff state is `admitted` (CHECK) |
| `expires_at` | `timestamptz not null` | CHECK `expires_at > created_at` |
| `shed_stage` | `smallint not null default 0` | 0/1/2 (CHECK); always 0 for `quota_deferred` |
| `shed_at` | `timestamptz` | when the current shed stage was applied |
| `created_at` | `timestamptz not null default now()` | |
| `updated_at` | `timestamptz not null default now()` | |

## 19. `retention_state` — S-3 run claim + controller state (migration 0025)

One row per retention task kind (`p1_evict`/`p2_prune`/`tombstone_shed`):
the singleton claim for that kind's runs, its keyset cursor, the persisted
adaptive-controller state, and the horizon snapshot taken at run start so a
mid-run policy change cannot shift the sweep. Seeded unclaimed by migration
0025; horizons stay null until a run snapshots them. Controller bounds are
constraint-enforced (`batch_size` 25–1000, `pause_ms` 100–30000).

| Column | Type | Notes |
|---|---|---|
| `task_kind` | `text not null` | primary key; `p1_evict`/`p2_prune`/`tombstone_shed` (CHECK) |
| `run_id` | `uuid` | current run; null iff unclaimed (CHECK pair with `claim_token`) |
| `claim_token` | `text` | queue fencing token for the current run |
| `claimed_at` | `timestamptz` | |
| `lease_until` | `timestamptz` | claim lease expiry |
| `cursor_at` | `timestamptz` | keyset cursor timestamp |
| `cursor_id` | `uuid` | keyset cursor id |
| `batch_size` | `integer not null default 50` | CHECK 25–1000 |
| `ewma_ms_per_row` | `double precision` | CHECK `> 0`; null before the first batch |
| `pause_ms` | `integer not null default 250` | CHECK 100–30000 |
| `consecutive_clean` | `integer not null default 0` | CHECK `>= 0` |
| `batch_seq` | `bigint not null default 0` | batches committed by the current run, CHECK `>= 0` |
| `horizon_approved_days` | `integer` | run-start snapshot, CHECK `> 0` |
| `horizon_unapproved_days` | `integer` | run-start snapshot, CHECK `> 0` |
| `run_started_at` | `timestamptz` | |
| `updated_at` | `timestamptz not null default now()` | |

## 20. `retention_batch_log` — S-3 per-batch telemetry (migration 0025)

One row per retention batch, written inside the batch transaction so
telemetry and cursor advance commit atomically; retained 30 days (U-10e).
`est_bytes_reclaimed` is an estimate (evicted × measured marginal);
realized reclaim happens only after VACUUM. `UNIQUE (run_id, batch_seq)`
makes batch telemetry exactly-once per run.

| Column | Type | Notes |
|---|---|---|
| `id` | `bigint not null generated always as identity` | primary key |
| `task_kind` | `text not null` | `p1_evict`/`p2_prune`/`tombstone_shed` (CHECK) |
| `run_id` | `uuid not null` | |
| `batch_seq` | `bigint not null` | CHECK `>= 0`; unique with `run_id` |
| `cursor_before_at` | `timestamptz` | |
| `cursor_before_id` | `uuid` | |
| `cursor_after_at` | `timestamptz` | |
| `cursor_after_id` | `uuid` | |
| `batch_size_before` | `integer not null` | controller size entering the batch |
| `batch_size_after` | `integer not null` | controller size after observing the batch |
| `rows_selected` | `integer not null default 0` | |
| `rows_locked` | `integer not null default 0` | |
| `skipped_locked` | `integer not null default 0` | candidates skipped by SKIP LOCKED |
| `skipped_reopened` | `integer not null default 0` | candidates spared by a concurrent reopen |
| `evicted` | `integer not null default 0` | |
| `promotions` | `integer not null default 0` | canonical promotions materialized |
| `tombstones_written` | `integer not null default 0` | |
| `clusters_deleted` | `integer not null default 0` | |
| `duration_ms` | `integer not null` | CHECK `>= 0`; includes commit-time trigger cost |
| `lock_wait_ms` | `integer not null default 0` | sampled lock-wait signal (estimated) |
| `lock_timeouts` | `integer not null default 0` | |
| `pause_ms` | `integer not null default 0` | inter-batch pause after this batch |
| `ewma_ms_per_row` | `double precision` | controller EWMA after this batch |
| `est_bytes_reclaimed` | `bigint not null default 0` | estimated; realized only after VACUUM |
| `dead_tuples_job` | `bigint` | `pg_stat_user_tables.n_dead_tup` sample for `job` |
| `created_at` | `timestamptz not null default now()` | |

Migration 0025 is prepared and disposable-DB tested locally; applying it to
the hosted project requires separate approval. RLS is enabled with no
policies on all five tables and privileges are revoked from
PUBLIC/`anon`/`authenticated`/`search_reader` (migrations 0021/0022
posture).

## 21. `job_enrichment` — detail-enrichment state (Gate 4, migration 0027)

One row per job observed by enrichment observation
(`cloud/enrichment.py`, CONTRACT_V1): the six-state enrichment state
machine, the `detail_revision` idempotency component for
`enrichment_followup` tasks, bounded retry attempts with backoff, and
freshness timestamps/triggers. Absence of a row means "not yet
observed"; the next listing observation creates it.

| Column | Type | Notes |
|---|---|---|
| `job_id` | `uuid not null references job(id) on delete cascade` | primary key |
| `state` | `text not null` | needs_detail / enriched / stale_detail / detail_unavailable_transient / detail_unavailable_permanent / closed (CHECK) |
| `detail_revision` | `integer not null default 1` | incremented by each freshness trigger; part of the task idempotency key |
| `attempts` | `integer not null default 0` | fetch attempts consumed in the current revision (max 4) |
| `next_eligible_at` | `timestamptz` | transient-backoff gate; null when not backing off |
| `enriched_at` | `timestamptz` | when the current detail was enriched |
| `enriched_description_hash` | `bytea` | description hash at enrichment; detail-change trigger compares against it |
| `last_trigger` | `text` | initial / detail_change / freshness_expiry / reprocessing / source_reactivation (CHECK) |
| `created_at` | `timestamptz not null default now()` | row creation |
| `updated_at` | `timestamptz not null default now()` | last transition |

Partial index `job_enrichment_eligible (state, next_eligible_at)`
serves eligibility scans. RLS is enabled with no policies and all
privileges are revoked from PUBLIC/`anon`/`authenticated`/
`search_reader`/`search_limiter` (Data API defense in depth, as in
migrations 0021/0026). Migration 0027 also splits the task-queue
one-live index by kind (one running task per source; one live
refresh per source) and adds the enrichment idempotency index
`(payload job_id, payload detail_revision)`.

Migration 0027 is provisional-numbered, prepared and disposable-DB
tested locally; applying it to the hosted project requires separate
approval.

## 22. `ingest_generation` — durable staged-ingestion generations (migration 0030; 0031 blocking, 0032 staging bound, 0033 lone token)

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid not null` | |
| `source_id` | `uuid not null` | |
| `run_id` | `uuid` | |
| `generation_no` | `bigint not null` | |
| `state` | `text not null` | |
| `claim_token` | `uuid` | |
| `pagination_complete` | `boolean not null` | |
| `total_expected` | `integer` | |
| `pages_received` | `integer not null` | |
| `next_cursor` | `text` | |
| `seen_count` | `integer not null` | |
| `rejected_count` | `integer not null` | |
| `segments_done` | `integer not null` | |
| `postings_persisted` | `integer not null` | |
| `created_at` | `timestamptz not null` | |
| `finalized_at` | `timestamptz` | |
| `blocked_reason` | `text` | |
| `blocked_pool_size` | `integer` | |
| `blocked_attempts` | `integer not null` | |
| `next_retry_at` | `timestamptz` | |
| `reserved_bytes` | `bigint not null` | |
| `admission_requested_at` | `timestamptz` | |
| `admission_deferrals` | `integer not null` | |
| `drain_until` | `timestamptz` | |
| `last_progress_at` | `timestamptz not null` | |
| `storage_deferrals` | `integer not null` | |
| `storage_supported_max` | `integer` | |
| `storage_blocked_reason` | `text` | |
| `lone_reservation_id` | `bigint` | |
| `lone_reservation_epoch` | `bigint` | |

## 23. `ingest_staged_posting` — staged postings awaiting segment persistence (migration 0030)

| Column | Type | Notes |
|---|---|---|
| `generation_id` | `uuid not null` | |
| `external_id` | `text not null` | |
| `seq` | `integer not null` | |
| `payload` | `jsonb not null` | |
| `content_hash` | `bytea not null` | |
| `state` | `text not null` | |
| `segment_no` | `integer` | |

M-F1 (provisional 0026, Track F Phase 2 WS-A) adds `record_seq` (decision
ordering: `decided_at` primary, `recorded_at`, then `record_seq`; ambiguous
same-timestamp groups fail closed), a synthetic-tenant CHECK
(`tenant_key !~ '^__.*__$'`, NOT VALID when historical rows violate), and the
owner-rights view `publication_effective_policy` (`source_key`,
`platform_key` only; owned by NOLOGIN `publication_policy_owner`;
`security_barrier`; SELECT granted to `search_reader` on the view only —
the base table stays 42501 for search roles). Search routes load the view
per request inside the search transaction; a load failure is a fail-closed
503, never an empty policy.

---

## 24. `skill_dictionary_version` — dictionary build registry (Gate 3a R-a)

One row per skill-dictionary build. The row is the current-version pointer
instances verify against: it pins the artefact SHA-256s and the stage-time
gate counts. At most one row is `active`
(`uq_skill_dictionary_version_one_active`). Activation is blocked in the
database while `pending_alias_count`, `gate_q1_count`, or `gate_q6_count`
is non-zero (DO NOT ACTIVATE).

| Column | Type | Notes |
|---|---|---|
| `dict_version` | `integer not null` | primary key; > 0 (CHECK) |
| `status` | `text not null default 'building'` | `building` / `active` / `superseded` / `retired` (CHECK) |
| `normalization_version` | `smallint not null` | |
| `esco_version` | `text` | ESCO release the build drew from |
| `onet_version` | `text` | O*NET release the build drew from |
| `build_manifest_sha256` | `text not null` | 64-hex SHA-256 (CHECK) |
| `artifact_sha256` | `text not null` | 64-hex SHA-256 (CHECK) |
| `id_registry_sha256` | `text not null` | 64-hex SHA-256 (CHECK) |
| `artifact_format_version` | `smallint not null` | >= 1 (CHECK) |
| `skill_count` | `integer not null` | >= 0 (CHECK) |
| `alias_count` | `integer not null` | >= 0 (CHECK) |
| `mapping_count` | `integer not null` | >= 0 (CHECK) |
| `pending_alias_count` | `integer not null` | pending-review aliases; blocks activation when > 0 |
| `gate_q1_count` | `integer not null` | Q1 segregated mappings; blocks activation when > 0 |
| `gate_q6_count` | `integer not null` | Q6 ambiguous forms; blocks activation when > 0 |
| `licence_refs` | `text[] not null default '{}'` | licence references for the build inputs |
| `created_at` | `timestamptz not null default now()` | |
| `activated_at` | `timestamptz` | required when `active` (CHECK) |
| `superseded_at` | `timestamptz` | |
| `retired_at` | `timestamptz` | required when `retired` (CHECK) |

RLS is enabled deny-by-default with SELECT-only policies for
`search_reader` and `skill_worker`.

---

## 25. `skill_id_registry` — slim skill-id existence registry (Gate 3a R-a)

Labels and domains live in the dictionary artefact; identity windows and
merge targets stay in PostgreSQL so evidence arrays can be validated
against the dictionary version they were written under. Rows are retired,
never deleted; `skill_id`/`introduced_in` are immutable and `retired_in`
is set-once (trigger-enforced).

| Column | Type | Notes |
|---|---|---|
| `skill_id` | `integer not null` | primary key; > 0 (CHECK) |
| `introduced_in` | `integer not null references skill_dictionary_version(dict_version)` | first dictionary version containing the id |
| `retired_in` | `integer references skill_dictionary_version(dict_version)` | > `introduced_in` when set (CHECK) |
| `merged_into_skill_id` | `integer references skill_id_registry(skill_id)` | merge target; requires `retired_in` (CHECK) |

RLS is enabled deny-by-default with SELECT-only policies for
`search_reader` and `skill_worker`.

---

## 26. `skill_weights_epoch` — IDF weights epoch registry (Gate 3a R-a)

One row per weights computation for a dictionary version. Weights bytes
live in artefacts; the row pins their SHA-256 and the input/permission
fingerprints they were computed from. Rows are permanent audit evidence:
an epoch dropped outside the two-epoch retention window keeps its hashes
and fingerprints. At most one epoch per dictionary version is `current`
(`uq_skill_weights_epoch_one_current`).

| Column | Type | Notes |
|---|---|---|
| `dict_version` | `integer not null references skill_dictionary_version(dict_version)` | primary key (with `weights_epoch`) |
| `weights_epoch` | `integer not null` | primary key; >= 0 (CHECK) |
| `status` | `text not null default 'building'` | `building` / `current` / `superseded` / `suspect` / `unsafe` (CHECK) |
| `pre_suspect_status` | `text` | `current` / `superseded` (CHECK); required when `suspect` |
| `formula_version` | `text not null default 'idf1000_ln_v1'` | pinned formula (CHECK) |
| `fingerprint_version` | `smallint not null default 1` | |
| `input_fingerprint` | `bytea not null` | 32 bytes (CHECK) |
| `permission_fingerprint` | `bytea not null` | 32 bytes (CHECK) |
| `df_vector_hash` | `bytea not null` | 32 bytes (CHECK) |
| `eligible_job_count` | `integer not null` | N the weights were computed over; >= 0 (CHECK) |
| `weights_artifact_sha256` | `text` | 64-hex SHA-256 when set (CHECK); set-once |
| `weights_format_version` | `smallint` | |
| `trigger_kind` | `text not null` | what triggered the computation (CHECK) |
| `trigger_ref` | `text` | |
| `computed_at` | `timestamptz not null default now()` | |
| `superseded_at` | `timestamptz` | required when `superseded` (CHECK) |
| `suspect_at` | `timestamptz` | |
| `unsafe_at` | `timestamptz` | required when `unsafe` (CHECK) |
| `unsafe_reason` | `text` | |
| `retired_at` | `timestamptz` | requires `dropped_at` (CHECK) |
| `dropped_at` | `timestamptz` | artefact dropped (retention); set-once, never `current` |

RLS is enabled deny-by-default with SELECT-only policies for
`search_reader` and `skill_worker`. Index
`ix_skill_weights_epoch_dict_status (dict_version, status)` serves epoch
lookups.

---

## 27. `skill_approval_record` — append-only skill-key decisions (Gate 3a R-a)

The skill key of the two-key eligibility fold: one row per skill
approve/revoke decision for a source. The latest decision per `source_key`
by `recorded_seq` — a total order (F-C7-1) — wins; the publication key
keeps its (decided_at, recorded_at, record_seq) ordering (§15), and the
divergence is flagged for Gate 3b confirmation. Keyed by stable public
identity (`platform_key` + `tenant_key` → `source_key`), not `source.id`.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid not null default gen_random_uuid()` | primary key |
| `recorded_seq` | `bigint not null generated always as identity` | fold total order; unique (`uq_skill_approval_record_seq`) |
| `platform_key` | `text not null references platform(key)` | decision cannot name an unregistered platform |
| `tenant_key` | `text not null` | non-blank (CHECK) |
| `source_key` | `text not null` | computed public key (`platform-tenant`, escaped) |
| `decision` | `text not null` | `approve` or `revoke` (CHECK) |
| `decided_by` | `text not null` | non-blank (CHECK) |
| `decided_at` | `timestamptz not null default now()` | when the decision was made |
| `evidence_ref` | `text not null` | checklist/evidence reference, non-blank (CHECK) |
| `rationale` | `text not null` | non-blank (CHECK) |
| `recorded_at` | `timestamptz not null default now()` | when the row was written |

Append-only is enforced in the database (BEFORE UPDATE OR DELETE trigger
raises). RLS is enabled deny-by-default; `search_reader` has no access and
`skill_worker` reads SELECT-only. Index
`skill_approval_record_source_latest (source_key, recorded_seq DESC)`
serves latest-decision lookups.
