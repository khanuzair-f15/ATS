# Q01 Evidence — Contain migration 0018 experimental defects

**Date:** 2026-12-03
**Attempts:** 1 (no corrective loop needed)
**Deadline remaining:** ~5h20m

## E01–E06 verification against current source

| ID | Finding | Current-source verification | Disposition |
|---|---|---|---|
| E01 | `use_eligibility_flag` accepted but not propagated to `visibility_where` | Confirmed: `search_canonical_jobs(..., use_eligibility_flag)` existed; all 3 `visibility_where(...)` call sites omitted the flag | **Fixed** — parameter removed from `search_canonical_jobs` and `visibility_where`; dynamic EXISTS predicate is the only path |
| E02 | `Job.is_eligible` referenced, not mapped in models.py | Confirmed: `search.py` line 307 referenced `Job.is_eligible`; `models.py` has no such column | **Fixed** — reference removed with the experimental branch; models.py unchanged (column exists only in deployed DBs via migration 0018) |
| E03 | Uncorrelated cluster UPDATE (`UPDATE job ... FROM job j` without `job.id = j.id` correlation) | Confirmed in migration 0018 lines 105–110 | **Reproduced on isolated fixture** — unrelated canonical job in a *different cluster* flipped `is_eligible False → True` after a cluster-A occurrence insert |
| E04 | Trigger coverage gaps (only occurrence DML + `source.enabled` UPDATE) | Confirmed: no trigger on job status/cluster/canonical changes, merges, backfills | **Observed on fixture** — closed canonical job that gained an approved live occurrence kept a stale stored verdict; stored flag is not authoritative for job-state changes |
| E05 | Hardcoded benchmark keys in migration; production imports `BENCHMARK_SOURCE_KEYS` | Confirmed: migration lines 39–48; `search_routes.py` line 80 import + line 551 policy-equality guard | **Fixed** — production import and flag activation removed; migration file preserved as applied history |
| E06 | Autouse test mock returns fixed settings | Confirmed in `tests/conftest.py` | **Deferred to Q02** (test isolation scope) |

## Read-only audit of 0018-carrying databases

| Database | Revision | Triggers | Rows | Stored eligible | Dynamic eligible | Drift |
|---|---|---|---|---|---|---|
| `jobindex` (protected) | 0018 | both present | 0/0/0 | 0 | 0 | 0 (no data) |
| `jobindex_benchmark_disposable` (reference) | 0018 | both present | 500,242 / 800,290 / 165 | 223,550 | 223,550 | **0 in both directions** |

**Discrepancy reconciliation (per operator instruction):** I11_CHECKPOINT.md claimed jobindex was at 0017. Direct inspection shows **both databases at 0018_task_e_eligibility_flag**. The checkpoint's preflight ran under Winsock 10013 (no DB connection); its "0017" claim was inferred from alembic CLI, not the database. Actual database state governs.

**Corruption status:** E03 is **latent, not realized** — `fetch_run` and `change_event` are both 0 on the benchmark DB, meaning no occurrence writes have fired the defective trigger since the backfill. Stored flag exactly matches the dynamic predicate. Any future write workload on this DB would corrupt unrelated canonical rows.

## Production-code changes (contained scope)

- `src/jobindex/db/search.py`: removed `use_eligibility_flag` parameter from `search_canonical_jobs` and `visibility_where`; removed `Job.is_eligible` branch; docstring notes the experiment is isolated.
- `src/jobindex/api/search_routes.py`: removed `from scripts.benchmark.config import BENCHMARK_SOURCE_KEYS` and the policy-equality flag activation.
- No migration files modified. 0018 remains in history (applied to 2 databases; deleting it would orphan their revision state).

## Fixture reproduction

`repro_0018_defects.py`: created `s4_q01_0018_defect_fixture`, applied exact 0018 function/trigger shape with minimal schema, ran the defective trigger, recorded E03/E04, **dropped the database**. Never touched a full dataset.

## Verification

- `pytest tests/test_search_routes.py tests/test_search_models.py tests/test_search_cursor.py tests/test_publication_policy.py tests/test_url_security.py` → **93 passed** (2.45s)
- `pytest tests/db/test_search.py` → **30 passed** (6.19s) against real DB — dynamic path exercised end to end
- `grep use_eligibility_flag|BENCHMARK_SOURCE_KEYS|Job.is_eligible src/` → **0 matches**

## Recovery proposals (require human decision, no automatic repair)

1. **`jobindex` (empty):** `alembic downgrade 0018→0017` is safe and cheap (drops triggers/functions/column/index; 0 rows). Recommended before any future ingestion.
2. **`jobindex_benchmark_disposable`:** downgrade would rewrite the 500K-row job table (column drop). Safe (no drift) but slow. Alternative: leave as-is while it remains a read-only reference; **must not be used for any write test** until triggers are dropped.
3. **Migration 0018 file:** preserve as-is. A corrective re-issued migration would silently repair history that other DBs interpret differently — out of scope without approval.

## Gate check

- ✅ Accepted dynamic path safe and tested (123 focused tests pass)
- ✅ Experimental path isolated (zero production references)
- ✅ No unsafe trigger in any DB used for further mutation tests (fixture dropped; benchmark DB demoted to read-only reference)
- ✅ Known effects explicitly recorded (E03 reproduced, E04 observed, drift = 0)
- ✅ No protection violation (only read-only queries on protected/reference DBs; one disposable fixture created and dropped)
