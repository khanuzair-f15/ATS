# ADR 0004 — Search implementation

- **Status:** Accepted
- **Date:** 2026-11-13
- **Affects:** S4 (API + UI), S14 (NFR measurement)

## Context

Target: ~500k active jobs, low-QPS read-heavy API, filters over keyword, company,
location, remote status, employment type, salary floor, posted date, and status.
Requirement: **p95 < 300ms** for filtered queries at that dataset size, with cursor
pagination and stable ordering.

Queries are conventional job search: free-text over approved indexed fields only —
title, company, structured location (city/region/country) and raw location
(`location_raw`) — plus exact-ish matching on company and structured filters. Restricted
employer-authored description text is excluded from both matching and relevance ranking.
There is no need for semantic ranking, vector search, faceting at scale, or per-tenant
index isolation.

## Options considered

| Option | Verdict |
|---|---|
| **Postgres FTS (`tsvector` + GIN) + `pg_trgm`** | Chosen. Native, transactional with the source data, no sync pipeline, meets the latency target with correct indexes at this size. |
| OpenSearch / Elasticsearch | Strong relevance tooling and faceting, but adds a stateful cluster, a sync pipeline, and an entire class of "index drift from source of truth" bugs. Unjustified at 500k rows and low QPS. |
| Typesense / Meilisearch | Much lighter than Elasticsearch and pleasant to operate, but still a second datastore and a sync path. A reasonable *later* upgrade if relevance tuning becomes the bottleneck. |
| SQLite FTS5 | Not applicable: Postgres already required. |

## Decision

**Postgres FTS for keyword search, `pg_trgm` for company/location matching, B-tree
indexes for structured filters, `ts_rank_cd` for ordering within a relevance sort.**

### Indexes

`search_tsv` is **defined once**, as a generated column in `docs/schema.md` §5. This
ADR records why it exists and how it is indexed; it does not redefine the column. Two
definitions of the same generated column would drift.

```sql
-- keyword (column definition lives in docs/schema.md §5)
CREATE INDEX job_search_tsv_gin ON job USING gin (search_tsv);

-- company / location fuzzy
CREATE INDEX job_company_trgm ON job USING gin (company_normalized gin_trgm_ops);
CREATE INDEX job_location_trgm ON job USING gin ((coalesce(city_raw,'') || ' ' || coalesce(region_raw,'')) gin_trgm_ops);

-- filters + keyset ordering
CREATE INDEX job_status_sort ON job (status, sort_at DESC, id DESC);
CREATE INDEX job_sort ON job (sort_at DESC, id DESC) WHERE is_canonical;
CREATE INDEX job_remote_type ON job (remote_status, employment_type) WHERE status = 'open';
CREATE INDEX job_salary_floor ON job (salary_min) WHERE salary_min IS NOT NULL;
```

`sort_at` is `GENERATED ALWAYS AS (coalesce(posted_at, first_seen_at)) STORED` and is
therefore `NOT NULL` — that is the whole point of it. Ordering on `posted_at` directly
is `NULL`-unsafe: `WHERE (posted_at, id) < ($ts, $id)` silently drops every row with a
null `posted_at`, and a `NULLS LAST` sort cannot be used as a keyset boundary.

### Query construction

- Keyword: a parameterized PostgreSQL search expression over approved fields only:
  `title`, `company`, `company_normalized`, `city`, `region`, `country_code`,
  `location_raw`. The expression combines `plainto_tsquery('english', $q)` against
  the title/company/location text columns with `pg_trgm` similarity on `location_raw`,
  OR'd together, with relevance rank computed only over matched approved fields.
  Restricted employer-authored description text (`description_text`, and the
  `search_tsv` generated column which includes it) is excluded from both matching
  and relevance ranking.
- Company: exact match on `company_normalized` first; fall back to trigram similarity
  with a floor (`similarity(...) >= 0.6`) and a bounded result set.
- Relevance ordering: rank over approved matched fields only; default ordering for the
  UI is `sort_at DESC, id DESC` because recency beats relevance in job search.
- Every filter is applied as a conjunctive `WHERE`; the primary query uses
  `EXPLAIN (ANALYZE, BUFFERS)` in CI to assert the plan uses the intended index and
  performs no sequential scan on `job` at **500k** rows.

#### Performance impact of not using `search_tsv`

The existing generated `search_tsv` column and its GIN index are **not** used for
public keyword matching until content-policy approval exists. Not using the generated
vector removes a precomputed, indexed search path, so keyword queries over title,
company and location columns may be slower than an equivalent `search_tsv` GIN lookup,
particularly for broad keyword queries at 500k rows. This is a known trade-off accepted
pending content-policy approval.

**No migration is added in this phase.** A new GIN index or generated column for
approved-field-only search is proposed only after representative benchmarking
demonstrates its necessity (see `plans/jobindex-blueprint.md` and ADR 0006 §8).
Benchmarks must use the 500,000-row protocol and compare against the p95 < 300 ms
target before any additive migration is considered.

- A valid keyword query with no approved matching field match returns HTTP 200 with
  an empty result set. Ordinary keyword searches are never rejected with 400 or 403
  merely because description-based search is unavailable.

### Pagination

Opaque cursor encoding `(sort_at, id)`; the page predicate is
`WHERE (sort_at, id) < ($sort_at, $id)` with `ORDER BY sort_at DESC, id DESC`.
This is total and `NULL`-safe because `sort_at` is `NOT NULL` by construction, and
`id` breaks ties. Offset pagination is rejected — it degrades linearly and produces
duplicates and skips as data shifts during paging.

`/v1/jobs` additionally filters `is_canonical = true`, so a merged duplicate stops
appearing without its row being deleted.

#### Amendment (ADR 0006)

Cursors are **signed and versioned** (`v1:<signed payload>`), not merely opaque.
All query-affecting decisions (filters, sort, limit) are included in the signed
cursor fingerprint. Tampered, expired, and filter-mismatched cursors are rejected
with `400 Bad Request`. Keyset pagination provides no cross-request snapshot: during
concurrent updates, closures, and canonical merges a row may move between pages,
disappear, or reappear; this is a documented limitation, not a bug.

#### Amendment (ADR 0006) — description-based search restriction

Description-based keyword search (`q`) remains subject to content-policy approval. It
must **not** silently enable matching against restricted employer-authored description
text through the existing `search_tsv` column, and ordinary keyword searches must **not**
be rejected with 400 or 403 merely because description-based search is unavailable.

- Until content-policy approval, `q` matches against approved indexed text only
  (title, company, structured location, raw location). Restricted description text is
  excluded from both matching and relevance ranking.
- A valid keyword query with no approved matching field match returns HTTP 200 with
  an empty result set. Free-text description queries are unavailable for restricted
  content; users get title/company/location matching only until approval.
- The `search_tsv` generated column and its GIN index remain defined (per
  `docs/schema.md` §5 and this ADR) but are not used to match restricted description
  text. No new index is added for restricted text; adding one awaits content-policy
  approval and a new ADR.

#### Amendment (ADR 0006) — frontend refresh polling

The frontend polls already-indexed data at a five-second UI refresh interval; it never
triggers extraction. UI polling frequency is distinct from extraction frequency. This
is a frontend behavior owned by the Next.js project and does not change the search
query contract.

### Degradation path

If the query text is empty, skip FTS entirely and serve the structured filters off
`job_status_sort`. The UI's default view must never pay for a tsquery it does not need.

## Measured triggers for revisiting

This ADR is revisited only on evidence. Any one of these justifies a new ADR:

1. p95 search latency > 300ms at 500k rows after index review, sustained over 7 days.
2. Relevance complaints that cannot be fixed by weighted `tsvector` fields or
   `ts_rank_cd` tuning (e.g. the need for synonym sets, per-field boosting beyond three
   weights, or typo-tolerant whole-document matching).
3. Need for faceted counts (company/location histograms) in the results view — FTS
   handles this poorly at scale without pre-aggregation.
4. Dataset growth beyond ~2M active jobs.

If triggered, the migration target is **Typesense** (lightest operational footprint
that solves relevance + facets), not Elasticsearch.

## Consequences

**Positive:** no index-sync pipeline; search results are always consistent with the
source tables in the same transaction; `EXPLAIN`-verifiable performance; one backup
strategy.

**Negative:** relevance tuning is coarser than a dedicated engine; no typo tolerance
on free text (trigram helps company/location only); faceted counts are expensive and
are therefore out of scope for v1.

## Reversal cost

Moderate but contained: add an indexing pipeline and a query adapter; the API contract
(`/v1/jobs`, `/v1/jobs/{id}`) does not change, so consumers are unaffected. This is why
the API contract is specified independently in `docs/openapi.yaml` rather than being
derived from the search engine.
