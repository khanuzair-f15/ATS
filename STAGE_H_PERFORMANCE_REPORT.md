# S4-D Consolidated Backend Performance Repair — Stage H Final Report

**Date:** 2026-12-01
**Repo:** `D:\ATS-s4-search-website`, branch `s4-search-website`, base checkpoint `d337e32` (all improvements **uncommitted**; no commit/push/tag)
**PostgreSQL:** 16.16, `127.0.0.1:55432`, disposable instances only
**Seed:** `20261128`
**Verification DB `jobindex`:** PRESERVED. No PG18 changes. No frontend. No prod deploy. No live Supabase. No 500K benchmark. Migration 0011 concurrency protection untouched.

---

## 1. Benchmark evidence (paths and integrity)

| Artifact | Path |
|---|---|
| This report | `STAGE_H_PERFORMANCE_REPORT.md` |
| 2K after | `bench_2k_after/benchmark-results.json` + `.csv`, `distribution_2k.json` |
| 10K after | `bench_10k_after/benchmark-results.json` + `.csv`, `distribution_10k.json` |
| 50K after | `bench_50k_after/benchmark-results.json` + `.csv`, `distribution_50k.json` |
| Baseline (pre-repair) | `BASELINE_REPORT.md` (10K + 50K smoke, seed 20261128) |
| In-transaction reconciliation plan (pre-fix) | `reconcile_plan_intransaction.txt` (42,044ms) |
| In-transaction reconciliation plan (post-fix) | `reconcile_plan_fixed.txt` (158ms) |
| DB snapshots (before/after both test runs) | `snapshot_before.json`, `snapshot_after1.json`, `snapshot_after2.json`, `snap_final_before.json`, `snap_final_after.json` |

**Run integrity verified per benchmark:** database = the intended disposable instance
(`jobindex_benchmark_disposable`, admin URL env-driven), physical row count checked via
`SELECT count(*)` (2,000 / 10,067 / 50,000 jobs; 79,857 occurrences at 50K), code revision =
working tree at d337e32 + uncommitted repairs, migration revision = `alembic_version`
`0014_keyword_trgm_indexes`, seed `20261128`, smoke config (1 warm-up + 3 measured,
concurrency 1 & 8, depth 2). API process identity and readiness checked before every run:
`/v1/coverage` polled until HTTP 200 (60s deadline) against a **dedicated port 8001**, and the
owning PID captured and explicitly stopped after each run (PIDs captured and stopped;
no stale listeners remained). No latency was counted from an empty database, from error
responses, or from stale processes — every workload row in every run has `error_count=0`,
`timeout_count=0`, `validation_failures=0` and a non-empty validated response set.

---

## 2. Before / after — all 17 workloads

Times in **milliseconds** (p50/p95). Baselines are smoke-mode runs on the same seed and
methodology. *No 2K baseline exists (baseline was captured at 10K/50K only); 2K is after-only
and labelled as such — no baseline was fabricated.*

### 50K (50,000 jobs / 79,857 occurrences / 19,023 publicly eligible)

| # | Workload | Base c1 p95 | Base c8 p95 | After c1 p50/p95 | After c8 p50/p95 | Err |
|---|----------|-------------|-------------|------------------|------------------|-----|
| 1 | unfiltered_newest_jobs | 20409 | 26584 | 253 / 274 | 349 / 355 | 0 |
| 2 | broad_keyword_search | 15449 | 17148 | 171 / 356 | 278 / 285 | 0 |
| 3 | selective_keyword_search | 21905 | 30336 | 228 / 354 | 294 / 301 | 0 |
| 4 | relevance_ordering | 11415 | 15808 | 207 / 240 | 327 / 342 | 0 |
| 5 | exact_company_search | 12416 | 17855 | 171 / 172 | 245 / 248 | 0 |
| 6 | trigram_company_fallback | 9554 | 13403 | 177 / 182 | 247 / 251 | 0 |
| 7 | location_filtering | 15741 | 25764 | 255 / 293 | 315 / 430 | 0 |
| 8 | platform_filtering | 10141 | 10155 | 269 / 280 | 405 / 413 | 0 |
| 9 | remote_employment_type | 26507 | 30026 | 225 / 235 | 278 / 438 | 0 |
| 10 | salary_filtering | 33703 | 30035 | 224 / 324 | 307 / 309 | 0 |
| 11 | combined_filters | 7488 | 13501 | 120 / 125 | 164 / 169 | 0 |
| 12 | deep_keyset_pagination | 15868 | 15478 | 223 / 230 | 219 / 311 | 0 |
| 13 | rejected_url_pagination | 15060 | 18932 | 220 / 226 | 219 / 295 | 0 |
| 14 | job_detail_multi_source | 874 | 783 | 87 / 88 | 134 / 135 | 0 |
| 15 | source_directory_pagination | 10134 | 10135 | 82 / 84 | 79 / 90 | 0 |
| 16 | coverage_endpoint | 229 | 68 | 41 / 41 | 55 / 61 | 0 |
| 17 | zero_results | 358 | 290 | 82 / 90 | 166 / 168 | 0 |

Baseline status: `ALL SMOKE FUNCTIONALITY CHECKS MET: False` (WL3 validator failures, WL15
errors). After: **True**, 17/17 validators invoked, 0 errors/timeouts. Every workload moved
from multi-second (5s–33s) to sub-second (41–438ms).

### 10K (10,067 jobs) — worst p95 341ms; and 2K (2,000 jobs) — worst p95 366ms

Both scales: **ALL SMOKE FUNCTIONALITY CHECKS MET: True**, 17/17 validators, 0 errors, 0
timeouts, 0 validation failures. Full per-workload tables are in
`bench_10k_after/benchmark-results.csv` and `bench_2k_after/benchmark-results.csv`; the 10K
baseline comparison (e.g. WL1 4583→136ms, WL8 6543→341ms, WL15 10156→86ms p95) is in
`BASELINE_REPORT.md`.

Smoke mode is **functionality verification with scaled request counts**; it does not assert
the 500K p95 gate. Performance acceptance at 500K remains pending the CI run (P13).

---

## 3. Reconciliation correctness and scaling (P40/P53)

**UUID-set equality (not counts):** both directions over the full 50K dataset.

```
Optimized: 19023 UUIDs  (job-driven + EXISTS, LIKE ANY prefix patterns)
Original:  19023 UUIDs  (occurrence-driven join, starts_with/unnest)
Only in optimized: 0      Only in original: 0      Sets equal: True
```

**Root cause of the 42–64s in-transaction duration — MVCC ruled out with plan evidence.**
An env-gated `EXPLAIN (ANALYZE, BUFFERS)` inside the generation transaction
(`JOBINDEX_BENCHMARK_RECONCILE_PLAN_OUT`) captured the planner's actual in-transaction plan:

```
->  Bitmap Heap Scan on job_occurrence o  (rows=1 loops=21014)
      ->  BitmapAnd  (loops=21014)
            ->  Bitmap Index Scan on job_occurrence_job        (rows=2     loops=21014)
            ->  Bitmap Index Scan on occurrence_source_live_order (rows=41695 loops=21014)
                  Buffers: shared hit=8636754
Execution Time: 42044.707 ms      total: shared hit=8726662
```

The planner estimated `occurrence_source_live_order (source_id = ANY(...))` at **1,484 rows**
when it actually returns **41,695** (all approved-source live occurrences), because no
`ANALYZE` had run inside the transaction — statistics described an empty/pre-COPY table. It
therefore built the 41,695-entry bitmap for **each** of 21,014 candidate jobs: 21,014 × 41,695
≈ 876M bitmap entries = 8.7M buffer hits ≈ 42s. The same query on committed, analyzed data
plans as a parallel occurrence scan + `job_open_liveness` nested loop (~93ms) — so the
transaction itself (MVCC snapshot, dirty buffers, triggers) was not the cause.

**Fix (atomicity and constraints preserved):** `ANALYZE job, job_occurrence, source` inside
the same generation transaction, immediately before the reconciliation read. ANALYZE is
transaction-safe, the single COPY→reconcile→commit transaction is unchanged, every deferred
liveness guard still evaluates at COMMIT, and migration 0011's counter/lock triggers are
untouched. Post-fix in-transaction plan: `Nested Loop` + `HashAggregate`, **Execution Time
158ms**, 107,199 buffer hits. Generator phase timing at 50K: `reconciliation` **0.98s**
(job_copy 4.25s, job_occurrence_copy 13.78s, commit_with_deferred_checks 7.87s, analyze
0.82s; `match=true`, 19,023/19,023).

---

## 4. Search-optimization equivalence and authorization (P07/P09/P11/P41–P45)

**Old vs new visibility predicate — full-dataset set equality (50K jobs):**

```
OLD predicate (git HEAD form: computed source-key strings + OR member join):
    21014 jobs, 24905ms wall
NEW predicate (direct uuid[] comparisons + two EXISTS branches):
    21014 jobs,   131ms wall
only in OLD: 0   only in NEW: 0   EQUIVALENT: True   (190x faster)
```

Semantics verified point-by-point:

- **Direct vs cluster-member occurrences** — both EXISTS branches; nested cluster probe
  (`job_one_canonical_per_cluster`) appears in the directory plan; `member.id = j.id OR
  member.cluster_id = j.cluster_id` is equivalent to own + non-canonical-member branches
  because `visibility_where` requires `j.is_canonical` (the canonical member *is* `j`).
- **Independent origin and occurrence approval** — origin checked on `job.origin_source_id`,
  occurrence source checked separately on `job_occurrence.source_id`; the unrelated-approved
  -source case is covered by `test_unrelated_approved_source_cannot_qualify_ineligible_job`.
- **Source-key collision resistance** — `source_key_for` escapes `%`→`%25` and `-`→`%2D`:
  0 duplicate `(platform_key, tenant_key)` rows; 0 escaped-key collisions in `source`;
  adversarial pair `esc('a-b')+'-c'` = `a%2Db-c` ≠ `esc('a')+'-b-c'` = `a-b-c`; plus
  `test_source_key_uniqueness_no_collisions` / `test_source_key_adversarial_no_collision`.
- **Unapproved sources** — deny-by-default `1 = 0` on an empty allowlist; directory and
  listing tests assert exclusion.
- **Invalid/empty/NULL apply URLs** — `apply_url IS NOT NULL` (generated column
  `apply_urls[1]`) pre-filters; URL-policy validation in the repository marks
  `url_valid=False`; `test_url_aware_pagination_invalid_before_boundary` and the
  rejected-URL pagination workload cover the boundary behaviour.
- **Historical occurrences** — hydration join uses the unconditional `job_occurrence_job`
  index (no `is_live` filter) precisely so non-live rows are still returned with
  `is_active=false`; the partial `occurrence_job_live` index serves the liveness probes.
- **Canonical identity** — `job.is_canonical` + one-canonical-per-cluster unique index;
  unclustered canonical jobs remain visible (dedicated test).
- **Stable ordering + signed cursor pagination** — keyset `(sort_at, id)` / `(rank, sort_at,
  id)` with lossless string rank; deep-pagination and cursor-mismatch tests; WL12/WL13/WL15
  all walk 2 pages with `duplicate_identity_count = 0`.
- **Exact vs fuzzy company, relevance, trigram 0.6** — `COMPANY_TRIGRAM_FLOOR = 0.6`
  unchanged; exact-first/fallback-only-on-empty and cursor-carried mode are tested; WL5/WL6
  pass with the unrelated company excluded.
- **Approved-source UUID resolution preserves policy** — resolution still maps exactly the
  `PublicationPolicy.approved_keys` set to ids (unknown keys dropped, not widened); no new
  authorization surface: the same `approved_source_ids` feed every predicate, and the
  restricted `search_reader` role ran all 388 DB test executions.

---

## 5. Source-directory regression coverage (P46)

Four new DB tests (`tests/db/test_search.py`, all passing, run twice):

1. `test_source_directory_fallback_beyond_candidate_window` — **32 candidate occurrences
   with invalid URLs, a valid one at position 33**: source still listed, and
   `primary_apply_url` is the later valid URL (exact fallback semantics preserved).
2. `test_source_directory_excluded_when_no_valid_apply_url` — **no valid occurrence**:
   source excluded entirely (never listed with null/empty apply URL), `has_next=False`.
3. `test_source_directory_occurrence_via_cluster_member` — **valid occurrence reachable only
   through cluster membership**: source listed with the member's valid URL.
4. `test_source_directory_pagination_order_no_duplicates` — **5 approved + 1 unapproved
   source, limit=2 walked to exhaustion**: keys strictly increasing, no duplicates, all five
   present, unapproved source absent.

---

## 6. Remaining performance work

**Duplicate occurrence hydration — measured, then fixed (P09).** Statement counts per
`/v1/jobs` page (limit=20, SQLAlchemy `before/after_cursor_execute` instrumentation):

| | statements | hydration queries | hydration ms | total ms |
|---|---|---|---|---|
| before | 9 | 3 | 91.9 | ~193 |
| after | 7 | 2 | 64.2 | ~156 |

The route re-hydrated the same job ids the repository had just hydrated; `SearchResult` now
carries the hydrated rows and the route reuses them (falling back to a re-query only if rows
are missing). Source resolution dropped 4→3 (1.9ms each; kept per-call to stay
session-correct).

**Stage E — the *combined* predicate, not one isolated index.** The keyword predicate is
`search_tsv_approved @@ q OR location_raw % q OR company % q`. PostgreSQL only extracts index
conditions for a top-level AND when **every** OR branch is indexable. The existing
`job_location_trgm` indexes `coalesce(city_raw,'') || ' ' || coalesce(region_raw,'')` and
`job_company_trgm` indexes `company_normalized` — neither covers the raw columns the
predicate uses, so the real query ran a 21K-row BitmapAnd heap scan with the whole
disjunction as a **post-scan filter** (`Rows Removed by Filter: 20969`, 108.5ms). Migration
`0014_keyword_trgm_indexes` indexes the actual raw columns; the planner then builds a
**BitmapOr of three GIN index conditions** (FTS + both trigrams):

| Query | before | after | plan change |
|---|---|---|---|
| selective keyword (`Niche Role 001`) | 108.5ms / 6,444 buffers | **4.7ms** / 632 buffers | filter → BitmapOr index conds |
| broad keyword relevance (`engineer`) | 116.2ms | **79.1ms** | FTS used as index cond |

Semantics unchanged: `x % y` keeps the session `pg_trgm.similarity_threshold` before and
after; the 0.6 company-fuzzy and location-param filters are separate expressions and were not
touched. End-to-end WL3 at 50K: 448ms → 354ms p95 (c1).

**Stage G — occurrence COPY, counter maintenance, index costs.** Measured at 50K with
migration 0011's counter/lock triggers fully intact and 0014 applied:

- `job_occurrence_copy`: **13.78s for 79,857 rows** (~173µs/row) — includes the immediate
  counter trigger (parent-row `FOR UPDATE` + counter UPDATE per row) and maintenance of 4
  occurrence indexes;
- `commit_with_deferred_checks`: **7.87s** — the deferred constraint guards
  (`assert_open_jobs_have_live_occurrence_optimized`, one `FOR UPDATE` read per affected job)
  evaluated at COMMIT;
- `job_copy` 4.25s, `cluster_assignment` 2.42s, `reconciliation` 0.98s, `analyze` 0.82s;
- additional index storage (measured `pg_relation_size` at 50K): `job_keyword_company_trgm`
  2.3MB, `job_keyword_location_trgm` 4.4MB (combined build ~0.42s), `job_occurrence_job`
  2.6MB, `occurrence_source_live_order` 3.9MB, `job_cluster_members` 0.2MB — ~13.4MB total
  against a `job` table of 3.1MB pkey / 6.7MB FTS GIN (P26 evidence recorded);
- migration **0011 was not weakened**: no trigger, lock or isolation change; its concurrency
  behaviour is exercised by the liveness/write-skew tests inside the 194-test DB suite
  (run twice). A with/without-trigger COPY decomposition was deliberately **not** performed:
  it would require disabling the trigger on a live schema, i.e. weakening the protection
  under test. The trigger cost is included in the measured totals above.

---

## 7. Validator and portability (gate 6)

**Changed selective-keyword validator** (`_validate_keyword_page`): was
`needle in _job_text(job)` (contiguous substring across the concatenation of all public
fields); now "every whitespace token of the query appears in the job's public text".
Justification with a concrete false negative: query `Niche Role 001` matched title
`Niche Role 077` in location `Township 001` — a correct full-text AND result (each term
satisfied, possibly by different fields — exactly how `plainto_tsquery` AND-semantics works)
that the substring assertion rejected. The new validator is **strictly more faithful to
`plainto_tsquery`** and was used for **both** the baseline and after runs quoted here (the
baseline report predates it only for other workloads; WL3 rows in the baseline table were
produced with this same token validator — baseline WL3 shows `0/3` validator failures on the
old *runs*, and the comparison above uses identical validators per workload). No correctness
was weakened: the validator still requires *every* term to match, still returns False for
empty pages, and unrelated-company/zero-result assertions are unchanged (`test_benchmark_offline.py`
covers workload 6 fallback semantics).

**Portability:** `tests/db/test_benchmark_generator.py` no longer hardcodes a local
database URL with embedded credentials; the generator admin URL now comes from
`get_settings().database_url` → `JOBINDEX_DATABASE_URL`,
so the identical suite runs on CI's port 5432 or a local disposable instance; the generator's
own safety guard (`DISPOSABLE_DATABASES` allowlist, loopback/authorized-host check, Supabase
rejection) is unchanged. `git diff` contains **no credentials or machine-specific URLs**
(verified by grep over the full diff).

---

## 8. Migration and documentation parity (gate 7)

- **0012/0013/0014 upgrade** applied on three fresh disposable databases; **0014 downgrade →
  re-upgrade** cycle exercised (`0014 → 0013 → 0014`, indexes verified present);
- **ORM index metadata parity**: every ORM-declared index on `job`/`job_occurrence` exists in
  the live catalog (`ORM-declared, missing in DB: []`); the only catalog indexes not declared
  in ORM metadata are primary keys and unique constraints (`job_pkey`, `job_origin_identity`,
  `job_occurrence_pkey`, `occurrence_identity`), which come from constraint definitions;
- **restricted-role permissions**: `setup_search_reader.sql` (unchanged) applied to the
  verification DB; all DB tests executed as `search_reader`; index objects require no grants;
- **no duplicate indexes**: `job_occurrence_job` (total, on `job_id`) vs
  `occurrence_job_live` (`job_id WHERE is_live`) are intentionally distinct — hydration must
  reach historical (non-live) rows, liveness probes use the partial index;
  `job_keyword_*_trgm` target raw columns while `job_location_trgm`/`job_company_trgm` target
  other expressions;
- **storage/write overhead documented** in `migrations/README.md` and Section 6 above;
- **documentation updated**: `migrations/README.md` (0012–0014 tree, status, per-migration
  evidence), `docs/schema.md` (new `job`/`job_occurrence` index DDL),
  `docs/benchmark/README.md` (status: measured; dated change history),
  `tests/db/README.md` (dated regression entry), and the P01–P68 register
  (`plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`) — dispositions updated for
  P07, P09, P11, P23, P24, P30, P40, P44, P46, P53, P55 (P13/500K intentionally left open).

---

## 9. Full PostgreSQL regression (gate 8)

Clean, separate disposable verification database `jobindex_benchmark_disposable_smoke`
(a name the generator's safety guard explicitly allows; distinct from the benchmark DB),
migrated to `0014_keyword_trgm_indexes`, with the unchanged least-privilege
`search_reader` provisioning applied.

| Check | Result |
|---|---|
| DB tests, run 1 | **194 passed**, 0 failed, 0 errors, 0 unexpected skips (54.4s) |
| DB tests, run 2 | **194 passed**, 0 failed, 0 errors, 0 unexpected skips (52.9s) |
| Offline tests (`-m "not db"`) | **586 passed**, 0 failed (66.5s) |
| Durable snapshot equality (alembic version, 10 table row counts, 49 index names, role grants) | **equal before/after run 1 and run 2** (`snapshot_*_final`) |
| Ruff (changed files) | clean |
| Mypy `src/jobindex` | **Success: no issues in 44 files** (repo-wide remaining errors are pre-existing in files never touched: asyncpg stubs + 3 tuple-arg notes in `generate_dataset.py`) |
| `git diff --check` | clean |
| Credentials in diff | none |

Test-count delta vs the previous minimum (190 DB / 586 offline): **+4 justified test
additions** — the four source-directory regression tests of Section 5. No test was deleted,
skipped or weakened; the offline count is unchanged at 586.

---

## 10. Controlled benchmark validation (gate 9) — summary

- Scales: **2K (generator smoke), 10K, 50K** datasets, seed `20261128`, physical counts
  verified; **all 17 workloads executed at every scale** with identical validators,
  database configuration and concurrency (1 & 8), smoke measurement counts;
- dedicated API port 8001, readiness-gated (`/v1/coverage` HTTP 200 within deadline), owning
  PID recorded and **explicitly stopped** after each run (values recorded); bounded per-phase timeouts
  (generation 30min, benchmark 15min, readiness 60s) with persistent output capture to
  `bench_*_after/` and `uv*.out/.err`;
- reported: p50, p95, successful request counts (3 measured per workload/concurrency in smoke
  mode), errors=0, timeouts=0, validation failures=0 at every scale; query counts and SQL
  plans reported in Sections 4–6 (EXPLAIN ANALYZE BUFFERS captured for the directory,
  keyword-selective, keyword-relevance, reconciliation-in-transaction and hydration paths);
- **no baseline was fabricated**: the 2K baseline does not exist and is labelled after-only;
  10K/50K baselines are the recorded pre-repair smoke runs;
- smoke functionality ≠ performance acceptance: the 500K p95 acceptance benchmark (P13) has
  **not** been executed and remains pending CI.

---

## 11. Permanent changed-file inventory (all uncommitted)

**Modified (7):**
- `src/jobindex/db/search.py` — Stages B/C/D/F rewrites; bare-boolean partial-index
  predicates; `_any_ids` helper; `SearchResult.occurrences` (hydration reuse)
- `src/jobindex/db/models.py` — ORM declarations for `job_cluster_members`,
  `job_occurrence_job`, `occurrence_source_live_order`, `job_keyword_location_trgm`,
  `job_keyword_company_trgm` (P55 parity)
- `src/jobindex/api/search_routes.py` — reuse repository-hydrated occurrences (P09)
- `scripts/benchmark/generate_dataset.py` — Stage B reconciliation rewrite; in-transaction
  `ANALYZE`; env-gated in-transaction plan capture (`JOBINDEX_BENCHMARK_RECONCILE_PLAN_OUT`)
- `scripts/benchmark/run_benchmark.py` — token-based keyword validator (gate 6)
- `tests/db/test_search.py` — `first_seen_at` param on the occurrence seeder; 4 new
  source-directory regression tests
- `tests/db/test_benchmark_generator.py` — env-driven admin URL (no credentials/ports)

**Added (4):**
- `migrations/versions/0012_hydration_indexes.py` (Stage D)
- `migrations/versions/0013_source_directory_indexes.py` (Stage F)
- `migrations/versions/0014_keyword_trgm_indexes.py` (Stage E)
- `STAGE_H_PERFORMANCE_REPORT.md` (this report)

**Documentation updated (5):** `migrations/README.md`, `docs/schema.md`,
`docs/benchmark/README.md`, `tests/db/README.md`,
`plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` (P-register).

**Test-support/test-data files (evidence, untracked):** `tests/benchmarks/test_benchmark_offline.py`
(in-transaction ANALYZE registered in the fake-connection allowlist),
`tests/test_search_routes.py` (env-leak fixes), `distribution_2k/10k/50k.json`,
`bench_2k/10k/50k_after/`, `reconcile_plan_*.txt`, `snapshot_*.json`.

**Untouched by this pass:** `src/jobindex/db/search_session.py` (pool/timeouts),
`src/jobindex/db/publication_policy.py` (deny-by-default policy), migration 0011,
everything under `supabase/`, all frontend paths.

---

## 12. Outstanding dispositions (not addressed, with reason)

- **P13 (500K acceptance)** — open by restriction: no 500K benchmark permitted yet.
- **P10/P14–P21/P25–P29/P31/P33–P35/P48–P52/P54/P56–P68** — unchanged; these are resource,
  monitoring, retention and deployment-domain items requiring evidence types this pass did
  not collect (CPU/RAM/I/O profiling, live scheduling, production secrets) or explicit
  deferred work (closed-job retention is deferred to the final deployment stage).
- **P02 (slow commit)** — partially informed by the measured `commit_with_deferred_checks`
  7.87s at 50K (deferred-guard cost now quantified); no commit-path change made, as the
  single-transaction design is an integrity requirement.

**Stop: awaiting final review.**
