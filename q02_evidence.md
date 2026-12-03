# Q02 Evidence — Verify existing repairs and restore trustworthy tests

**Date:** 2026-12-03
**Attempts:** 1

## V01/V02 verification (no rework)

- V01 (request-scoped `approved_source_ids` through hydration): verified present in `search.py` — `get_occurrences_for_jobs` accepts and uses `approved_source_ids`; route passes it once per request. Covered by `tests/db/test_search.py` hydration-batch tests.
- V02 (exact escaped source-key filtering pushed to SQL): `resolve_approved_source_ids` builds `concat(replace(replace(platform_key,'%','%25'),'-','%2D'),'-',tenant_key) IN (approved)` — matches Python `source_key_for` including percent/hyphen escaping. Adversarial-escaping tests pass (`test_source_key_adversarial_no_collision`, `test_source_key_uniqueness_no_collisions`).
- V03: no caller found previously; remains unmodified (correct).
- Empty-allowlist/unknown-source/deny-by-default: `test_visibility_deny_by_default`, `test_publication_deny_by_default` pass.

## Migration 0017 downgrade ordering — confirmed correct

`DOWNGRADE` list is in executable order (DROP partial GIN → DROP upgraded liveness → CREATE original liveness) and `downgrade()` iterates it forward. Historical defect already repaired; no changes made.

## Test-isolation repairs (E06)

1. **`tests/conftest.py` mock now env-faithful** (E06 fix): `_TestSearchSettings` is built from the actual `JOBINDEX_SEARCH_*` env values instead of returning fixed defaults; missing/empty vars still raise ValueError (fail-closed preserved).
2. **DSN safety guard** (`tests/db/conftest.py::_assert_safe_test_dsn`): rejects non-loopback hosts and protected database names (`jobindex`, `jobindex_benchmark_disposable`, `postgres`, templates) before any engine is created. First run correctly blocked 80 tests that targeted the protected `jobindex` DB — proving the guard works.
3. **Protected-DB residue check**: `check_jobindex_residue.py` verified `jobindex` has 0 rows in all tables and no test-like platform rows after historical runs (rollback isolation held).

## Clean fixture isolation (reproducible)

- `create_regression_db.py`: creates `s4_q02_regression`, applies Alembic through `0017_search_performance_indexes` (accepted head; experimental 0018 excluded — 0 `is_eligible` columns, 15 job indexes as expected).
- `setup_search_reader_grants.py`: reads the exact production grant set from `jobindex` (7 table grants, 128 column grants) and replicates least privilege, skipping only the experimental `is_eligible` column. All 194 DB tests then pass **under the restricted role** — least-privilege query verification per spec.
- Reproduction: `python create_regression_db.py && python setup_search_reader_grants.py`, then run DB tests with both `JOBINDEX_DATABASE_URL` and `JOBINDEX_SEARCH_DATABASE_URL` pointed at `s4_q02_regression`.

## Collection manifest reconciliation

| Manifest | Count | Delta |
|---|---|---|
| Previous reported (I11_COLLECTION.json) | 780 | — |
| Current collected | 780 | **0** (no added/removed/renamed) |
| Previous offline subset | 565 | all present |
| Historical 732 | unverified historically | preserved as an open gap (`historical_732_full_node_list_verified: false`); not manufactured |

Saved: `s4_q02_collection_manifest.json` (exact node IDs).

## Pre-existing benchmark test failures — root-caused and fixed

5 failures in `tests/benchmarks/test_benchmark_offline.py` predated this session (reproduced with this session's conftest changes stashed). Root cause: the previous agent updated `generate_dataset.py`'s COPY column tuple to the 0015/0016 schema (removed `company_domain`/`city_key`/`region_key`/`apply_host`, added `description_hash`) but left the test's hardcoded column indexes targeting the old 30-column order.

Fixes (test-only; generator unchanged):
- `executemany` mock: cluster_id 25→22, merged 27→24
- `eligible_count`: status 23→20, is_canonical 26→23
- Invariant assertions: full remap (status 20, stale 21, cluster 22, canonical 23, merged 24, closure kind 25, closure at 26)
- Control-row assertions: city 9→8, remote 15→12, employment 16→13, salary_min 17→14, currency 19→16, period 20→17
- `assert_columns` checks: rewritten to the 27-column order
- `test_discovery_requires_multiple_source_keys`: mock now serves the detail endpoint (discovery verifies ≥2 occurrences with apply_urls since the uncommitted harness change)

## Verification

- Full offline: `pytest -m "not db"` → **586 passed, 194 deselected** (64s)
- DB suite on disposable regression DB under search_reader: `pytest tests/db/` → **194 passed** (48s)
- Combined = 780 collected, **0 failures**
- Benchmark offline: 48 passed (was 43 + 5 failed)

## Gate check

- ✅ Focused unit/security/cursor/settings/route/DB/migration tests pass
- ✅ No hidden config (env-faithful mock; fail-closed preserved)
- ✅ Exact collection manifest (780, delta 0)
- ✅ Reproducible clean fixture isolation (disposable DB at 0017 + least-privilege grants)
- ✅ Protected/hosted DSN rejection verified by an actual block
