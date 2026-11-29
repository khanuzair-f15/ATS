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
└── test_platform_seed.py # @pytest.mark.db — row-for-row seed verification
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
JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex:jobindex@localhost:5432/jobindex \
JOBINDEX_SEARCH_DATABASE_URL=postgresql+asyncpg://search_reader:search_reader@localhost:5432/jobindex \
JOBINDEX_SEARCH_CURSOR_SECRET=test-secret \
python -m pytest tests/db -q
```

**Known limitations**:
- Cannot run without a live PostgreSQL 16; locally skipped, in CI a missing
  database is a configuration error.
- CI derives the expected DB test count from actual collection and fails if any
  required DB test is skipped (see `.github/workflows/s1-postgresql-verification.yml`).

**Change History**:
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
- 2026-11-29 (S4-D) — Added PostgreSQL 16 dispatcher regressions for zero due sources, one task per due source, existing live-task suppression, overlapping dispatch, a Greenhouse HTTP callback transaction-state regression, and READ COMMITTED/REPEATABLE READ liveness write-skew diagnostics. Current collection count is 187 DB tests; CI is updated to require that count and no unexpected skips.
