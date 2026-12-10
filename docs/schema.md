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
| `created_at` / `updated_at` | `timestamptz` | |

```sql
UNIQUE (platform_key, tenant_key);
CREATE INDEX source_due ON source (next_due_at) WHERE enabled;
ALTER TABLE source ADD CONSTRAINT config_no_secrets
  CHECK (NOT (config ?| ARRAY['token','password','secret','api_key','authorization']));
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
-- idempotent replay (review M8): a re-run cannot duplicate an identical event
ALTER TABLE change_event ADD CONSTRAINT change_event_idempotent
  UNIQUE (occurrence_id, field, new_value, fetch_run_id);
CREATE INDEX change_event_job_time ON change_event (job_id, detected_at DESC);
CREATE INDEX change_event_run ON change_event (fetch_run_id);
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
| `platform_key` | `text not null references platform(key)` | decision cannot name an unregistered platform |
| `tenant_key` | `text not null` | non-blank (CHECK) |
| `source_key` | `text not null` | computed public key (`platform-tenant`, escaped) |
| `decision` | `text not null` | `approve` or `revoke` (CHECK) |
| `decided_by` | `text not null` | non-blank (CHECK) |
| `decided_at` | `timestamptz not null default now()` | when the decision was made |
| `evidence_ref` | `text not null` | checklist/evidence reference, non-blank (CHECK) |
| `rationale` | `text not null` | non-blank (CHECK) |
| `recorded_at` | `timestamptz not null default now()` | when the row was written |

Append-only is enforced in the database: trigger
`publication_approval_record_no_update_delete` (BEFORE UPDATE OR DELETE)
raises, so history cannot be rewritten. RLS is enabled with no policies and
all privileges are revoked from PUBLIC/`anon`/`authenticated`/`search_reader`
(Data API defense in depth, as in migration 0021). Index
`publication_approval_record_source_latest (source_key, decided_at DESC,
recorded_at DESC, id DESC)` serves latest-decision lookups.

Migration 0022 is prepared and disposable-DB tested locally; applying it to
the hosted project requires separate approval.

## 16. `job_enrichment` — detail-enrichment state (Gate 4, migration 0027)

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

## 17. `ingest_generation` — durable staged-ingestion generations (migration 0030; 0031 blocking, 0032 staging bound, 0033 lone token)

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

## 18. `ingest_staged_posting` — staged postings awaiting segment persistence (migration 0030)

| Column | Type | Notes |
|---|---|---|
| `generation_id` | `uuid not null` | |
| `external_id` | `text not null` | |
| `seq` | `integer not null` | |
| `payload` | `jsonb not null` | |
| `content_hash` | `bytea not null` | |
| `state` | `text not null` | |
| `segment_no` | `integer` | |

## 19. `storage_budget_state` — Track E S-1 storage accounting singleton (E migration 0025 canonical; B58 de-duplication)

| Column | Type | Notes |
|---|---|---|
| `id` | `smallint not null` | |
| `epoch` | `bigint not null` | |
| `measured_db_bytes` | `bigint not null` | |
| `measured_at` | `timestamptz not null` | |
| `relation_bytes` | `jsonb not null` | |
| `reserved_bytes` | `bigint not null` | |
| `drift_bytes` | `bigint not null` | |
| `drift_at` | `timestamptz` | |
| `updated_at` | `timestamptz not null` | |

## 20. `storage_admission_reservation` — Track E S-1 storage reservations (E migration 0025 canonical; B58 de-duplication)

| Column | Type | Notes |
|---|---|---|
| `id` | `bigint not null` | |
| `source_id` | `uuid not null` | |
| `fetch_run_id` | `uuid` | |
| `worker_id` | `text not null` | |
| `claim_token` | `text` | |
| `state` | `text not null` | |
| `epoch` | `bigint not null` | |
| `est_new_jobs` | `integer not null` | |
| `est_new_occurrences` | `integer not null` | |
| `est_deferred` | `integer not null` | |
| `est_bytes` | `bigint not null` | |
| `actual_new_jobs` | `integer` | |
| `actual_new_occurrences` | `integer` | |
| `actual_bytes` | `bigint` | |
| `created_at` | `timestamptz not null` | |
| `expires_at` | `timestamptz not null` | |
| `committed_at` | `timestamptz` | |
| `delta_applied_at` | `timestamptz` | |
| `released_at` | `timestamptz` | |
