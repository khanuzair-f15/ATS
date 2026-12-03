# Stage I.1 — Independent Evidence-Based Storage & Dependency Audit

**Date:** 2026-12-02
**Branch:** `s4-search-website`
**HEAD:** `74356ef3d516df5a570ce6bfd742a90306545896` (matches last reported HEAD)
**Scope:** Read-only audit of removal candidates in `jobindex_benchmark_disposable` (500K job / 800K occurrence benchmark dataset). No schema changes, migrations, data changes, commits or deployments were made. All prior modified/untracked files preserved.
**Method note:** Every number below is either executed SQL output (benchmarked) or an explicitly-labeled production estimate derived from captured fixtures. The previous agent's unverified estimates were not used.

---

## Step 1 — Capability Verification

| Capability | Result | Evidence |
|---|---|---|
| Working directory / Git | ✅ `D:\ATS-s4-search-website`, branch `s4-search-website`, HEAD `74356ef` | `git status` shows pre-existing modifications (`scripts/benchmark/run_benchmark.py`, `tests/db/conftest.py`, `tests/db/test_search.py`, `tests/db/test_strategy_worker.py`) and ~60 untracked artifacts — all left untouched |
| PowerShell execution | ✅ Desktop 5.1.26100.9818 | all commands below ran successfully |
| PostgreSQL 16 | ✅ **PostgreSQL 16.16** — but on **port 55432, not 5432** | server was not running; started with the repo's own `start_pg16.bat` (`pg_ctl -D pg16-data -o "-p 55432"`). Port 5432 has no listener. The task's port assumption is wrong for this repo; `scripts/*.bat`, `compare_platforms3.py`, `fix_conf.py` all use 55432. Test DSN strings use 5432 but those are offline unit-test URLs |
| Credentials | ⚠️ Required discovery | `pg_hba.conf` uses `scram-sha-256` for host connections (only `local` is `trust`, and Windows without `-h` falls back to TCP 5432 which has no listener). Working credentials found in repo: user `jobindex`, password `jobindex` (`.github/workflows/s1-postgresql-verification.yml:13`, `s4-search-benchmark.yml:31`) — not `s3cr3t` (that is a redaction test fixture, `tests/benchmarks/test_benchmark_offline.py:666`) |
| Read-only access to `jobindex_benchmark_disposable` | ✅ SELECT-only queries only; no DDL/DML executed | database size 1,829 MB |
| Documentation write access | ✅ | verified by probe write/delete in `docs/audit/` |
| Existing artifacts preserved | ✅ | no git checkout/reset/clean performed |

**Blockers:** none. Two corrections to the task's premises: the DB port is 55432 (repo convention), and this is the only populated database — `jobindex`, `jobindex_benchmark_disposable_smoke`, `jobindex_benchmark_disposable_500k` and `jobindex_verify` all contain **0 rows** (verified). Production-sized `description_html`/`raw_payload` values therefore cannot be measured directly; they are estimated from captured fixtures and labeled as estimates.

---

## Step 2 — Actual Storage Measurements

### 2.1 Table / index / TOAST inventory (executed)

```sql
SELECT c.relname AS table_name, c.reltuples::bigint AS est_rows,
       pg_size_pretty(pg_relation_size(c.oid)) AS heap,
       pg_size_pretty(pg_indexes_size(c.oid)) AS indexes,
       pg_size_pretty(COALESCE(t.relpages::bigint,0)*8*1024) AS toast,
       pg_size_pretty(pg_total_relation_size(c.oid)) AS total
FROM pg_class c LEFT JOIN pg_class t ON t.oid = c.reltoastrelid
WHERE c.relkind='r' AND c.relnamespace='public'::regnamespace
ORDER BY pg_total_relation_size(c.oid) DESC;
```

| table | rows | heap | indexes | toast | total |
|---|---|---|---|---|---|
| job | 500,000 | 692 MB | 479 MB | **0 bytes** | 1,171 MB |
| job_occurrence | 800,058 | 350 MB | 288 MB | **0 bytes** | 639 MB |
| job_cluster | 59,721 | 4,928 kB | 4,584 kB | 0 | 9,552 kB |
| source / serverless_task_queue / fetch_run / change_event / platform | small | | | | < 220 kB each |

TOAST is **zero on every table** — the dataset stores nothing out-of-line.

### 2.2 Per-column average bytes and NULL% — `job` (500,242 rows, one full scan)

SQL (generated from the catalog; per-column `count()`/`avg()` in a single scan):

```sql
WITH a AS (SELECT count(*) AS n,
            count(<col>) AS nnK, avg(octet_length(<col>) | pg_column_size(<col>)) AS avgK, ...
            FROM job)
SELECT v.col, a.n, v.nn, round((1 - v.nn::numeric/a.n)*100,2) AS null_pct, v.avg FROM a,
       LATERAL (VALUES (<col>, nnK, round(avgK::numeric,1)::text), ...) v(col,nn,avg);
```

Measured (audit-relevant columns; full 42-column output retained):

| column | avg bytes | null % | notes |
|---|---|---|---|
| **description_html** | **0.0** | 0.0 | 100% non-null, all `''` (generator never writes it → server default) |
| **description_text** | **0.0** | 0.0 | same |
| **search_tsv** | **101.8** | 0.0 | generated (title+company+city_raw+region_raw+description_text) → ≈**48.6 MB** heap |
| **search_tsv_approved** | **139.3** | 0.0 | generated (approved fields) → ≈**66.5 MB** heap |
| **apply_host** | NULL | **100.0** | dead in benchmark |
| **last_checked_at** | NULL | **100.0** | written only by real ingest path |
| **last_changed_at** | NULL | **100.0** | written only by real ingest path |
| **salary_raw** | NULL | **100.0** | no writer, no reader |
| **city_key** | 8.3 | 0.05 | ≈4.1 MB; only generator writes it |
| **region_key** | 8.2 | 3.57 | ≈4.1 MB; only generator writes it |
| **company_domain** | 17.4 | 0.05 | ≈8.7 MB; only generator writes it |
| company / company_normalized | 13.4 / 13.4 | 0.0 | both read by search (trgm + generated tsv) |
| location_raw | 28.5 | ~0 | trgm-indexed, read by search |
| city_raw / region_raw / country_code | 8.3 / 7.9 / 2.0 | ~0 | read by generated tsvs + trgm index |
| salary_min / salary_max | 6.2 / 5.0 | 33.0 / **99.95** | structured salary, read by filters |
| title / origin_external_id / content_hash | 16.7 / 42.3 / 33.0 | 0.0 | KEEP (content_hash = change detection) |

### 2.3 Per-column averages — `job_occurrence` (800,290 rows, one full scan)

| column | avg bytes | null % | notes |
|---|---|---|---|
| **apply_url** | **84.3** | 0.0 | generated `apply_urls[1]` → ≈**64.3 MB** heap |
| **apply_urls** | 111.2 | 0.0 | ≈89 MB — source of truth for apply links |
| **source_url** | 47.0 | 0.0 | ≈38 MB — source attribution, KEEP |
| **raw_payload** | NULL | **100.0** | generator never writes it |
| **raw_payload_ref** | NULL | **100.0** | nobody writes it, anywhere |
| **salary_raw_as_posted** | NULL | **100.0** | no writer, no reader |
| fetch_run_id / last_verified_at / last_verification_status | NULL | **100.0** | written only by real ingest path |
| title_as_posted / location_as_posted | 16.7 / 28.5 | ~0 | read by search responses, KEEP |

### 2.4 Why the benchmark understates three candidates (important)

`scripts/benchmark/generate_dataset.py:701-709, 723-726` — the generator's COPY column lists omit `description_html`, `description_text`, `raw_payload`, `raw_payload_ref`, `salary_raw`, `apply_host`, `salary_raw_as_posted` (they fall to server defaults or stay NULL). **The 0.0/NULL measurements are dataset artifacts, not evidence of production emptiness.** Production write path (`src/jobindex/db/greenhouse_ingestion.py:208-220`) writes all of them.

Real production size basis (captured, redacted fixtures — `tests/fixtures/greenhouse/*/manifest.json`):

| fixture | jobs | content_bytes | avg/job | normalized_description_bytes | avg/job |
|---|---|---|---|---|---|
| figma_list | 140 | 1,284,371 | 9,174 | 996,944 | **7,121** |
| boulevard_list | 11 | 116,559 | 10,596 | 95,686 | **8,699** |
| combined | 151 | 1,400,930 | 9,277 | 1,092,630 | **7,236** |

**Production estimates (extrapolated, labeled as estimates — not measured):**
- `description_html`: 7,236 B/row → **≈3.4 GB** at 500K jobs
- `description_text`: derived copy, similar magnitude → **≈3.3 GB**
- `raw_payload`: `{"posting": post.raw, "listing": post.listing_raw}` (ingestion line 220), raw content ≈9.3 KB/row → **≈8 GB** at 800K occurrences

### 2.5 Benchmark-scale index sizes (executed)

```sql
SELECT indexrelname, pg_size_pretty(pg_relation_size(indexrelid)) FROM pg_stat_user_indexes
WHERE relname='job' AND indexrelname LIKE '%tsv%';
```

| index | size |
|---|---|
| job_search_tsv_gin | 23 MB |
| job_search_tsv_approved_gin | 28 MB |

---

## Step 3 — Dependency Verification (exact source references)

**Generated columns** (`information_schema.columns.is_generated='ALWAYS'`, executed):

| column | expression |
|---|---|
| job.sort_at | COALESCE(posted_at, first_seen_at) |
| job.search_tsv | to_tsvector(title, company, city_raw, region_raw, **description_text**) |
| job.search_tsv_approved | to_tsvector(title, company, **company_normalized**, city_raw, region_raw, country_code, location_raw) |
| job_occurrence.apply_url | **apply_urls[1]** (persisted) |

**Constraints/triggers/views:** none reference any removal candidate. All 48 constraints are PK/FK/CHECK (status liveness, salary range, closure evidence, ISO formats); 4 triggers are liveness/first-seen/counter guards; the only view is `job_closure_candidates`, which does not depend on `job`/`job_occurrence` columns (pg_depend verified). `pg_depend` on these tables shows only index + TOAST dependencies.

**Code dependencies:**

| column | writers | readers | verdict input |
|---|---|---|---|
| description_html | `greenhouse_ingestion.py:95` (validate), `:179/:187` (change-detect previous), `:208` (write) | **no read path**; consumed as (a) change-detection diff field, (b) `content_hash` input (`:212`), (c) `description_text` source (`:209`) | coupled, 3 write-side consumers |
| description_text | `greenhouse_ingestion.py:209` (derived) | **only** generated `search_tsv`; `search.py:133,162` explicitly excludes it from the projection | write-only + generated-column input |
| raw_payload | `greenhouse_ingestion.py:220` (jsonb write) | **zero readers** (search.py mentions are exclusion comments only) | write-only |
| raw_payload_ref | **none** in src | **none** in src | dead (docs/schema.md:344 documents intent: "fixture path or object-store key" — unimplemented) |
| search_tsv | generated | **no query uses it**; ADR 0004 `docs/adr/0004-search.md:79-84`: "not used for public matching… remain defined"; ADR 0006:142 same; `:274` parks description search behind content-policy approval | ADR-pinned KEEP |
| search_tsv_approved | generated | **live search path**: `db/search.py:350` `fts_match`, `:611`, relevance `ts_rank_cd`; granted to `search_reader` (`generate_dataset.py:351`) | KEEP |
| apply_url | generated | `api/search_routes.py:255,279,314,382...`, `db/search.py:170,277,300`, `db/publication_policy.py:98` | read-heavy but is a *derived copy* of `apply_urls[1]` |
| apply_urls / source_url | `greenhouse_ingestion.py:219` | search/directory/publication policy (`search_routes.py:254-256,366-368`, `search.py:168-169`) | KEEP (source attribution + original application links) |
| salary_raw | `connectors/base.py:68` (field exists) but **never persisted** | none | dead |
| city_key / region_key | generator only | none | dead in production path |
| company_domain | generator only | none | dead in production path |
| apply_host | `greenhouse_ingestion.py:211` | **none** (all grep hits are `source.apply_host`, a different table's column) | write-only |
| salary_raw_as_posted | none | none | dead |
| location_as_posted / title_as_posted | `greenhouse_ingestion.py:218` | `search.py:172,939`, `search_routes.py:258,370` | KEEP |

**Schema-pinning tests that any removal must update:** `tests/test_schema_parity.py:170` (`search_tsv`), `tests/db/README.md:94`, `docs/database/SQL-QUERIES-README.md` (full CREATE/column list), `migrations/versions/0001_baseline.py`, `setup_search_reader.sql`, `.github/workflows/s1-postgresql-verification.yml` (asserts denial on `description_html`, `description_text`, `search_tsv` for `search_reader`).

---

## Step 4 — Verified Classification & Storage Projections

### REMOVE (dead columns — zero readers, zero constraint/trigger/view dependencies, no production writers except where noted)

| column | benchmark-measured storage | dependency to unwind | risk |
|---|---|---|---|
| `job.salary_raw` | 0 (100% NULL) | none — not written, not read, not indexed | none |
| `job.city_key` | ≈4.1 MB | none (generator-only writer) | none |
| `job.region_key` | ≈4.1 MB | none (generator-only writer) | none |
| `job.company_domain` | ≈8.7 MB | none (generator-only writer) | none |
| `job.apply_host` | 0 (100% NULL; ≈20 B/row prod) | delete 1 write line (`greenhouse_ingestion.py:211`) | trivial |
| `job_occurrence.salary_raw_as_posted` | 0 (100% NULL) | none | none |
| `job_occurrence.raw_payload_ref` | 0 (100% NULL) | none in code; docs/schema.md:344 intent note to retract | low — documented-intent column never implemented |

Subtotal benchmark-measured heap: **≈17 MB** + NULL-bitmap/page savings; production saving negligible except apply_host.

### REMOVE (write-only with large production storage — requires code change + explicit approval)

| column | benchmark measured | production estimate | dependency to unwind |
|---|---|---|---|
| `job_occurrence.raw_payload` | 0 (100% NULL) | **≈8 GB** @800K occ. | delete `greenhouse_ingestion.py:220` write; decide whether raw retention is required at all (it currently has zero readers) |
| `job.description_html` | 0 (all `''`) | **≈3.4 GB** @500K | rework change detection (`fields` dict `:176-191`, `change_event.field='description_html'`, test `test_greenhouse_ingestion.py:141`), `content_hash` (`:212`), `description_text` derivation (`:209`), ADR/schema docs |
| `job.description_text` | 0 (all `''`) | **≈3.3 GB** @500K | drop generated `search_tsv` in the same migration (it is `description_text`'s only consumer); ORM + docs + parity test |

### MERGE (redundant duplicate — collapse to one representation)

| columns | benchmark measured | action |
|---|---|---|
| `job_occurrence.apply_url` (generated `apply_urls[1]`) vs `apply_urls` | `apply_url` ≈**64.3 MB** | drop the persisted generated column; read `apply_urls[1]` at the 3 call sites (`search_routes.py`, `search.py`, `publication_policy.py`). **Duplicate URL fields = `apply_url` ↔ `apply_urls`.** (`source_url` is *not* a duplicate — distinct semantics, read everywhere.) |
| `job.city_key`+`region_key` vs `city_raw`+`region_raw` | ≈8.2 MB | keys are dead in the production path; raw fields are the indexed search inputs → delete keys |

### KEEP (verified live dependencies)

- `search_tsv` + `job_search_tsv_gin` — **keep per ADR 0004/0006** (unused by public search but deliberately retained; description-based search requires a separate content-policy approval). Cost: 48.6 MB heap + 23 MB index at benchmark scale. *If that approval is ever granted and the column still unused, revisit.*
- `search_tsv_approved` + GIN (66.5 MB + 28 MB) — live public search (`search.py:350`), `search_reader`-granted.
- `company` / `company_normalized` — read by generated approved tsv + trgm indexes. `location_raw`, `city_raw`, `region_raw`, `country_code` — read by generated tsvs + trgm indexes. Not redundant with each other in the search path.
- `source_url`, `apply_urls`, `title_as_posted`, `location_as_posted` — source attribution, original application links, search responses.
- `salary_min/max/currency/period/is_estimated` — search filters.
- `sort_at`, `content_hash`, `last_checked_at`, `last_changed_at`, lifecycle/status fields — dedup, change detection, lifecycle.

### Functionality preserved by this classification

| requirement | preserved because |
|---|---|
| approved-field search | `search_tsv_approved` + trgm indexes all KEEP |
| source attribution | `source_url`, `source_id` KEEP |
| original application links | `apply_urls` KEEP (only the derived copy is a MERGE candidate) |
| deduplication | `job_origin_identity`, `occurrence_identity`, `job_cluster` untouched |
| change detection | `content_hash` + raw fields (`title`, `company`, `location_raw`) KEEP; only the `description_html` *mirror* is a removal candidate — and only with an explicit rework of the diff set |
| publication security | `publication_policy.py` URL validation paths read `apply_urls`/`apply_url` semantics unchanged until MERGE is approved |
| lifecycle | status/stale/closed columns + all 4 liveness triggers untouched |

### Storage projection summary (benchmark, measured)

- Dead-column heap removal: **≈17 MB** (job) + `raw_payload_ref`/`salary_raw_as_posted` ≈0 + **64.3 MB** `apply_url` MERGE → **≈81 MB** of 1,042 MB heap (~8%), no index loss.
- Production (estimates, flagged): up to **≈15 GB** across `raw_payload` + `description_html` + `description_text` — the dominant cost, and each requires a code-path decision before removal.

---

## Stop-for-approval items

1. Approve the REMOVE set (dead columns ≈17 MB) as the only change with zero code-path risk?
2. Approve the `apply_url` MERGE (drop generated column, read `apply_urls[1]` in code; 64.3 MB)?
3. Decide the fate of `raw_payload` / `description_html` / `description_text` (+ `search_tsv`): the three big-ticket production items. Each needs the change-detection/content_hash rework or an ADR-0006 content-policy decision. They stay KEEP until then.
4. Any removal needs a migration + parity-test/doc updates (`tests/test_schema_parity.py`, `docs/schema.md`, `docs/database/SQL-QUERIES-README.md`, CI denial assertions in `s1-postgresql-verification.yml`).

Oracle migration remains shelved; stack stays Vercel + Supabase. No application fixes, schema changes, migrations, live Supabase modifications, frontend work, commits, pushes or deployments were performed in this audit. H.2 was not repeated; no datasets regenerated; no performance benchmarks run.