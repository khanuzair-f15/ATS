# tests/db — Database integration tests

**Purpose**: Verifies JobIndex search and platform-seeding behaviour against a live
disposable PostgreSQL 16 database. These tests are marked `@pytest.mark.db` and run
only when a database is reachable; they are skipped (locally) or fail (in CI) when no
database is available.

**Responsibilities**:
- Search repository integration: `search_canonical_jobs`, `get_canonical_job`,
  `get_occurrences_for_jobs`, `list_approved_sources`, `get_source_attribution`,
  `visibility_where` (tests/db/test_search.py)
- Platform seed verification: row-for-row match against docs/platforms.md
  (tests/db/test_platform_seed.py)

**Architecture**:
```
tests/db/
├── conftest.py           # Database fixtures: postgres_available, db_engine,
│                         # db_session (savepoint isolation), db_session_commit
├── test_search.py        # @pytest.mark.db — search repository integration
├── test_api_routes.py    # @pytest.mark.db — HTTP route integration tests for /v1/*
├── test_w117_promotion_gate.py # W1-W17 validators on a promotion corpus (Phase 2 W5)
├── test_retention_p2.py  # P2 occurrence pruning + S-3 controller (Phase 1)
├── test_retention_eviction.py # P1 eviction + promotion (Phase 2 W3)
├── test_tombstone_rejoin.py   # tombstone lookup/repost rejoin (Phase 2 W3)
├── test_storage_schema_db.py  # migration 0025 catalog parity + S-5 constraints (W1)
├── test_index_parity_db.py # @pytest.mark.db — ORM vs pg_index catalog parity
├── test_invariants.py    # cross-table invariant sweeps
├── test_platform_seed.py # @pytest.mark.db — row-for-row seed verification
├── test_coverage_sync.py # coverage registry vs platform seed
├── test_publication_recording_db.py # append-only publication records (0022)
├── test_ingestion_generic.py / test_greenhouse_*.py # ingestion paths
├── test_cloud_queue.py / test_scheduler_fencing.py / test_strategy_worker.py
├── test_benchmark_generator.py # S4 dataset generator guards
├── test_diagnostics.py / test_monitoring.py / test_perf_deadline.py
└── test_rate_limiter_db.py # Postgres rate-limiter bucket (0021)
```

**Fixtures** (conftest.py):
- `postgres_available` (session) — checks the configured endpoint is reachable.
- `db_engine` (function) — per-test async engine; fails hard in CI when PG is down,
  skips locally.
- `db_session` (function) — savepoint-based isolation; outer transaction always
  rolled back.
- `db_session_commit` (function) — real-commit session for seeding fixtures.

**Search test connections (S4-C1.2)**:
- Seeding (write-capable): `JOBINDEX_DATABASE_URL` via `db_session_commit`.
- Search operations (restricted read-only): `JOBINDEX_SEARCH_DATABASE_URL` via
  `search_session` (the `search_reader` role, `SET TRANSACTION READ ONLY`).
- Tests seed through `db_session_commit`, commit, run the read-only search, then
  clean up in `finally` so committed fixtures leave no trace (keeps the two-pass
  durable-isolation snapshot stable).

**Markers**:
| Marker | Description |
|--------|-------------|
| `db` | Requires live PostgreSQL; skipped locally when unavailable, fails in CI |

**Configuration**:
- `JOBINDEX_DATABASE_URL` — write-capable operational DB URL (seeding only).
- `JOBINDEX_SEARCH_DATABASE_URL` — independent read-only search DB URL (search ops
  only; fail closed if unset).
- `JOBINDEX_SEARCH_CURSOR_SECRET` — cursor signing secret.

**Usage / testing**:
```bash
# Requires a disposable PostgreSQL 16 at JOBINDEX_DATABASE_URL with migrations
# applied through 0007, plus the least-privilege search_reader role provisioned.
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55432/jobindex \
JOBINDEX_SEARCH_DATABASE_URL=postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55432/jobindex \
JOBINDEX_SEARCH_CURSOR_SECRET=test-secret \
python -m pytest tests/db -q
```

## Local PostgreSQL 16 setup (disposable)

A disposable EDB PostgreSQL 16 instance is used for all database integration tests.
It must NOT be the existing PostgreSQL 18 at `D:\PostGresSQL\data`.

### Start the instance
```bash
# Initialize the data directory (one-time)
D:\ATS-s4-search-website\pg16\pgsql\bin\initdb.exe -D D:\ATS-s4-search-website\pg16-data -U jobindex --auth=trust --encoding=UTF8 --locale=C

# Start on port 55432
D:\ATS-s4-search-website\start_pg16.bat
```

### Stop the instance
```bash
D:\ATS-s4-search-website\pg16\pgsql\bin\pg_ctl.exe -D D:\ATS-s4-search-website\pg16-data stop
```

### Configure the search_reader role
```bash
D:\ATS-s4-search-website\setup_search_reader.bat
```

This creates the `search_reader` role with `search_reader` password, grants `CONNECT`/`USAGE` on the database and `USAGE` on the `public` schema, and grants column-level `SELECT` only on approved columns of `job`, `job_occurrence`, `source`, and `platform`. All other tables (`change_event`, `fetch_run`, `serverless_execution_log`, `serverless_task_queue`, `job_cluster`) have no privileges. INSERT/UPDATE/DELETE are revoked on all tables.

**Restricted columns** (readable by search_reader):
- `job`: id, title, company, company_normalized, city_raw, region_raw, country_code, location_raw, remote_status, employment_type, salary_min, salary_max, salary_currency, salary_period, salary_is_estimated, posted_at, first_seen_at, sort_at, origin_source_id, is_canonical, status, search_tsv_approved
- `job_occurrence`: id, job_id, source_id, source_url, apply_urls, apply_url, title_as_posted, location_as_posted, first_seen_at, last_seen_at, is_live
- `source`: id, platform_key, tenant_key, display_name, entry_url
- `platform`: key, display_name

**Forbidden columns** (permission denied): `description_html`, `description_text`, `search_tsv`, `content_hash`, `live_occurrence_count`, `salary_raw`, `fetch_run_id`, `external_id`, `salary_raw_as_posted`, `raw_payload_ref`, `raw_payload`, `last_verified_at`, `last_verification_status`, and all other unlisted columns.

- 2026-11-29 (S4-C1.2 through S4-D): Consolidated backend repair. All 190 database tests pass twice with zero failures, errors, or unexpected skips. PostgreSQL 16 disposable instance replaces Supabase. search_reader role configured with column-level least-privilege grants. Greenhouse ingestion strict path runs HTTP without an active database transaction. Caller-owned transaction path preserves visibility and rollback semantics. Migration 0011 live_occurrence_counter and concurrency write-skew repair verified under READ COMMITTED and REPEATABLE READ.
- 2026-12-01 (S4-D repair Stages B–H): 194 database tests (190 prior + 4 new
  source-directory regression tests) pass twice on a clean disposable
  verification database through migration 0014, with zero failures, errors or
  unexpected skips, and database snapshot equality before/after both runs under
  the restricted `search_reader` role. New coverage: source-directory fallback
  beyond the bounded candidate window, exclusion when no valid apply URL
  exists, cluster-member visibility, pagination order/uniqueness with
  unapproved exclusion, and old-vs-new visibility predicate equivalence.
  The generator admin URL in `test_benchmark_generator.py` now comes from
  `JOBINDEX_DATABASE_URL` (no machine-specific URL or credentials), so the same
  suite runs on CI port 5432 or a local disposable instance.
- 2026-12-01 (S1 CI repair): the four generator tests now derive the guarded
  admin URL from `JOBINDEX_DATABASE_URL` with only the database *name*
  substituted for an allowed disposable one (`_guarded_admin_url()`), so the
  generator's safety guard passes against CI's `jobindex` database while the
  real I/O still flows through the rollback-only proxy wrapping the actual test
  connection. Each test asserts the generator requested exactly the guarded
  URL (as a native DSN) and was served by the proxy — no connection is ever
  opened to the substituted database. Guard rejection of non-disposable names
  during normal execution re-verified (exit 2).

```

**Known limitations**:
- Cannot run without a live PostgreSQL 16; locally skipped, in CI a missing
  database is a configuration error.
- CI derives the expected DB test count from actual collection and fails if any
  required DB test is skipped (see `.github/workflows/s1-postgresql-verification.yml`).

**Change History**:
- 2026-12-08 (JI-PROMPT-2026-12-08-02 Phase 2): tree refreshed to the actual
  file set. Storage-retention DB tests added across Phase 1-2:
  `test_retention_p2.py`, `test_storage_schema_db.py` (migration 0025),
  `test_retention_eviction.py`, `test_tombstone_rejoin.py`, and
  `test_w117_promotion_gate.py` (W5: every W1-W17 benchmark validator run
  through the public routes on a corpus exercising P1 promotion; gates the
  D2 +509 visible-jobs result-set change accepted under U-10b). DB
  collection 302 at Phase 2 closeout (S1 guard operator patch 247 -> 302
  owed at Phase 5).
- 2026-11-28 (S4-C1.2): Added `tests/db/README.md` (folder documentation policy).
  Split search seeding (write-capable `db_session_commit`) from search operations
  (restricted read-only `search_session`) so tests exercise the `search_reader`
  role. Added cleanup so committed fixtures leave no trace. Added regression tests
  for URL-aware pagination (invalid URLs before/within/after a page boundary, an
  entirely-invalid batch) and company exact-matching consistency across pages.
- 2026-11-28 (S4-C1.5): Repaired `tests/db/test_search.py` search fixtures that
  referenced `TransportClass.C1`, which does not exist
  (`AttributeError: type object 'TransportClass' has no attribute 'C1'`). The
  `Platform.platform_class` column expects `PlatformClass`
  (migration `0001_baseline.py`: `platform_class AS ENUM ('C1','C2','C3','C4')`), so
  `_seed_source` now seeds `platform_class=PlatformClass.C1`. Also made
  `_seed_visible_job` and `_seed_live_occurrence` generate unique external ids per
  seeded record (`f"ext-{job_id}"` / `f"ext-{occurrence_id}"`) instead of the shared
  `"ext-1"`, which previously violated the `job_origin_identity` and
  `occurrence_identity` unique constraints when multiple jobs/occurrences were seeded
  for one source. No production code, migrations, or enum definitions were modified;
  all test assertions and least-privilege `search_reader` controls are preserved.
- 2026-11-28 (S4-C1.6): Fixed search fixture platform duplicate-key failures and the
  newest-order `.label()` on None backend defect. `_seed_source` now inserts the
  platform with `ON CONFLICT (key) DO NOTHING` so it reuses the 78-row seed registry
  instead of conflicting with the registered Greenhouse platform; `_cleanup_source`
  only removes test-owned platforms (not seed-registered ones) to preserve the
  78-platform registry. `_fetch_candidate_batch` uses `null().label("search_rank")`
  when `rank_expr` is None (newest sort) instead of calling `.label()` on None.
  Added regression test `test_newest_order_label_none_regression`. CI DB test count
  updated from 153 to 154 in `.github/workflows/s1-postgresql-verification.yml`.
- 2026-11-28 (S4-C1.7): Comprehensive fixture and search query repair. (1)
  `_seed_visible_job` now populates the mandatory `content_hash` column with a
  deterministic SHA-256 digest (matching production hashing convention), fixing
  `NotNullViolationError` on `job.content_hash`. (2) Fixed missing `await` on
  `session.execute` in `_seed_source` so platform INSERT actually executes,
  resolving `ForeignKeyViolation` for test-owned platforms (`platform-a`,
  `platform-b`). (3) `_seed_source` accepts a `display_name` parameter;
  `_cleanup_source` removes only test-owned platforms, preserving the 78-row seed
  registry. (4) Fixed cartesian product in `visibility_where()`: the
  `live_occurrence` EXISTS subquery now joins `Source` on
  `JobOccurrence.source_id == Source.id`, preventing unrelated approved sources
  from qualifying otherwise ineligible jobs. (5) Added regression tests:
  `test_source_key_adversarial_no_collision` (source-key encoding unambiguous with
  dash-rich tenant keys) and `test_unrelated_approved_source_cannot_qualify_ineligible_job`
  (cartesian product fix). CI DB test count updated 154 → 156.
- 2026-11-28 (S4-C1.8): Search eligibility and remaining PostgreSQL regression
  repair. (1) `test_search_returns_canonical_only_no_duplicates` now seeds valid
  live occurrences for both open jobs so the deferred liveness trigger (an open
  job must have a live occurrence) passes at commit; only the designated canonical
  job is returned. (2) Every search test that commits fixtures now supplies an
  explicit test-only URL policy (`_URL_POLICIES`, keyed by source key
  `greenhouse-acme`) so approved source/application URLs are eligible;
  production URL policies remain deny-by-default and URL validation is not
  bypassed. (3) `test_url_aware_pagination_entire_batch_invalid` now verifies the
  eligible primary application URL through `get_occurrences_for_jobs` /
  `OccurrenceRow.apply_url` (application links live on occurrence records; `JobRow`
  intentionally has no `apply_url`). (4) False-positive audit: salary floor adds
  an eligible positive control plus estimated/unknown exclusions; historical
  apply_url asserts the live occurrence's Computed URL; relevance pagination
  asserts a real nonempty page; the unrelated-source regression adds an unapproved
  source carrying a valid-URL occurrence that must not qualify its job. (5)
  Fixtures use dash-free platform keys (`platforma`, `platformb`, `otherboard`,
  `unapprovedboard`), compatible with the 78 registered dash-free platform keys,
  preserving the collision-resistant `platform_key-tenant_key` source-key string
  contract. No production code, migrations, or enum changes; DB test count
  unchanged at 156.

- 2026-11-28 (S4-C2.1) — Use the disposable PostgreSQL 16 workflow to run 168 tests twice as configured. The cluster/secondary-platform case creates an independently approved source on each platform, checks denied combinations, and removes the owned cluster before its jobs. HTTP integration tests configure a test-only URL policy. The directory positive control requires a real live occurrence link distinct from the employer board. Confirm zero skips, denied private source configuration, stable database snapshots and the separate persistence benchmark.
- 2026-11-29 (S4-D.10) — Added a real PostgreSQL benchmark-generator regression at the 10,000-row occurrence flush boundary. It runs 11,000 generated jobs through actual asyncpg COPY statements so the immediate `job_occurrence_job_id_fkey` constraint is enforced, then rolls back the test-owned outer transaction; no committed fixtures or durable snapshot changes. Routine CI expected DB count raised from 171 to 172.
- 2026-11-29 (S4-D) — Added PostgreSQL 16 dispatcher regressions for zero due sources, one task per due source, existing live-task suppression, overlapping dispatch, a Greenhouse HTTP callback transaction-state regression, and READ COMMITTED/REPEATABLE READ liveness write-skew diagnostics. Current collection count is 190 DB tests; CI is updated to require that count and no unexpected skips.

- Distributed rate limiter: atomic multi-domain admission, rejection
  consumes nothing, concurrency caps, cancellation, delayed-dispatch
  re-reservation, stale-worker fencing, restart pacing, round-robin
  fairness, strict-spacing observed gaps, daily quota, cooldowns,
  pruning, redirect-hop and retry re-admission
  (tests/db/test_ratelimit_db.py; requires migration 0026_limiter)
- Migration-chain head invariants at 0033: RLS deny-by-default on
  Track B tables, zero PUBLIC privileges, 0029 partial dispatch
  index state, 0028 canonical triggers, lone-reservation FK
  (tests/db/test_migration_b63_db.py; B63 evidence in
  docs/track-b-evidence-2026-12-08/gate5/MIGRATION_VERIFICATION.md)
- 2026-12-08 (Track F Phase 2 WS-A, JI-PROMPT-2026-12-08-06) — Added
  `test_publication_wiring.py` (15 tests): record-backed publication
  acceptance with no policy overrides (revocation, cursors, clusters,
  synthetic exclusion, fail-closed 503, role isolation, view/fold
  parity). `test_api_routes.py` now approves via real
  `record_publication_decision` records. DB collection 247→262;
  S1 guard re-measurement required at preservation.
