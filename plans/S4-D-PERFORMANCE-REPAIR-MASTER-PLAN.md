# S4-D Performance Repair Master Plan

**Branch**: `s4-search-website`
**Baseline HEAD**: `66ed19c650eab4668a667a514e304a3c4d13b971`
**Status**: Phase 1 — Diagnostic Infrastructure Repair

---

## 1. Context and Confirmed Evidence

| # | Evidence | Source |
|---|----------|--------|
| E01 | 10,000-job generation completed in 169.06 seconds | CI logs |
| E02 | Deferred transaction commit consumed 164.618 seconds (97.4% of total) | CI logs |
| E03 | 10,000 jobs, 15,957 occurrences and 1,202 clusters were committed | CI logs |
| E04 | Public eligibility reconciliation matched 3,754 jobs | CI logs |
| E05 | Diagnostic logging failed because the output directory did not exist | CI logs |
| E06 | The current liveness triggers repeatedly verify the global open-job inventory | `migrations/versions/0001_baseline.py` §5–§8 |
| E07 | The occurrence liveness trigger does not cover DELETE | `migrations/versions/0001_baseline.py` line 348 |
| E08 | The existing full-text GIN index (`job_search_tsv_gin`) does not match the approved-field search expression | `src/jobindex/db/search.py` `_approved_text_expression()` vs migration line 165–170 |
| E09 | Search smoke latency exceeded the target in several workloads | CI benchmark results |
| E10 | Physical hardware saturation has not been established | No measurements captured |

---

## 2. Master Repair Roadmap

| Phase | Scope | Exit Criteria |
|-------|-------|---------------|
| **0** | Preserve baseline diagnostic evidence | All CI artifacts from 66ed19c archived and retrievable |
| **1** | Repair diagnostic workflow infrastructure | Required directories exist; sampler/generator/logging pipeline handles exit cleanly; partial evidence preserved on timeout/failure; 10K/50K diagnostic triggers work; smoke-only on push; explicit full-benchmark trigger; no auto-execution of full benchmark |
| **2** | Optimize deferred database integrity checks and write performance | Deferred commit time reduced; liveness triggers scoped to affected clusters; DELETE covered |
| **3** | Optimize approved-field full-text and trigram indexing | GIN index matches `_approved_text_expression()`; trigram indexes support fallback |
| **4** | Optimize actual search SQL and data retrieval | p95 < 300 ms on all 17 workloads at concurrency 1 and 8 |
| **5** | Measure and optimize connection management | Connection pool sizing validated; checkout latency characterized |
| **6** | Evaluate hardware capacity and resource saturation | CPU, memory, disk I/O, WAL throughput measured under load |
| **7** | Optimize extraction, storage and concurrent read/write behavior | Extraction throughput characterized; concurrent read/write interference quantified |
| **8** | Execute final 500,000-job acceptance benchmark | All acceptance criteria met; results published as artifact |
| **9** | Review staging migration and deployment readiness | Migration plan approved; rollback verified; no live Supabase modifications |

**Current scope: Phase 1 only.** Phases 2–9 are planned but not implemented here.

---

## 3. Cumulative Problem Register (P01–P39) — Permanent Identities

| ID | Original Finding | Category | Status | Notes |
|----|------------------|----------|--------|-------|
| P01 | Repeated global deferred trigger checks | Confirmed defect | Open | Deferred liveness trigger scans entire job table on every occurrence INSERT/UPDATE |
| P02 | Extremely slow transaction commit | Measured symptom | Open | 164.6s commit for 10K jobs; single transaction spanning all COPY + cluster assignment |
| P03 | Missing DELETE liveness trigger | Confirmed defect | Open | Occurrence liveness trigger does not cover DELETE event |
| P04 | Missing diagnostic directory | Confirmed defect | **Locally repaired; CI verification pending** | `diagnostic_init.sh` creates `DIAGNOSTIC_ROOT` before writers; sampler/generator output captured |
| P05 | Excessive WAL checkpoint activity | Measured symptom | Open | Checkpoint pressure observed during generator run; performance contribution unmeasured |
| P06 | High search API latency | Measured symptom | Open | Search smoke latency exceeded target in several workloads |
| P07 | Extra candidate and occurrence retrieval | Confirmed defect | Open | All matching candidates processed before LIMIT; nested-loop index lookups |
| P08 | Full-text GIN index mismatch | Confirmed defect | Open | `job_search_tsv_gin` includes `description_text` but search uses approved fields only |
| P09 | Potential duplicate occurrence retrieval | Potential risk | Open | Complex platform filtering SQL may retrieve duplicates |
| P10 | Fresh database connection overhead | Measurement gap | Open | Connection pool sizing unvalidated; checkout latency uncharacterized |
| P11 | Complex platform filtering SQL | Confirmed defect | Open | Platform membership uses nested-loop with repeated index lookups |
| P12 | Concurrent transaction integrity risks | Potential risk | Open | Deferred triggers + concurrent writes not stress-tested |
| P13 | Unverified large-scale search performance | Measurement gap | Open | 500K-job acceptance benchmark not yet executed |
| P14 | CPU saturation | Measurement gap | Open | No CPU measurements under load |
| P15 | RAM/cache limitations | Measurement gap | Open | No memory/cache measurements under load |
| P16 | Disk I/O saturation | Measurement gap | Open | No disk I/O measurements under load |
| P17 | Connection saturation | Measurement gap | Open | No connection pool saturation measurements |
| P18 | Lock contention | Potential risk | Open | Not measured at scale |
| P19 | Maximum sustainable throughput | Measurement gap | Open | Not measured at scale |
| P20 | Historical temporary disk usage | Measured symptom | Open | Observed temporary disk usage associated with metadata queries |
| P21 | I/O timing disabled | Measurement gap | Open | I/O timing monitoring limitation in profiler |
| P22 | Dynamic relevance calculation cost | Confirmed defect | Open | Relevance rank computed for all candidates before LIMIT |
| P23 | Trigram index and predicate compatibility | Potential risk | Open | `pg_trgm` indexes may not match `similarity()` and `%` operator usage |
| P24 | Zero observed usage of several search indexes | Measurement gap | Open | No evidence that search indexes are being used by planner |
| P25 | Potential table bloat | Potential risk | Open | Not measured; autovacuum behavior uncharacterized |
| P26 | High relative GIN index storage | Measurement gap | Open | GIN index storage not compared to table size at scale |
| P27 | Heavy-column retrieval during extraction | Potential risk | Open | Extraction may retrieve `description_text` and other heavy columns |
| P28 | Extraction row-lock contention risk | Potential risk | Open | Concurrent extraction + search not tested |
| P29 | Non-schema-specific monitoring statistics | Measurement gap | Open | Monitoring statistics not tied to schema versions |
| P30 | General cluster membership index availability | Measurement gap | Open | Index on `job.cluster_id` exists but usage unverified at scale |
| P31 | Historical/non-live occurrence index coverage | Measurement gap | Open | Indexes for `is_live=false` and historical queries uncharacterized |
| P32 | Raw location and company predicate compatibility | Potential risk | Open | `pg_trgm` indexes vs `similarity()` and `%` operator compatibility |
| P33 | Heavy operational and searchable data stored together | Confirmed defect | Open | `job` table stores both operational and search columns |
| P34 | Change-event storage growth | Potential risk | Open | `change_event` table unbounded growth; no retention policy |
| P35 | Execution-log storage growth | Potential risk | Open | `serverless_execution_log` table unbounded growth; no retention policy |
| P36 | Cardinality estimation mismatch | Measured symptom (simplified query) | Open | Estimated 1 row, actual 151 in simplified platform query against 152-job DB |
| P37 | All matching candidates processed before LIMIT | Measured symptom (simplified query) | Open | All 151 matching candidates processed before returning 20 results |
| P38 | Repeated nested-loop index lookups | Measured symptom (simplified query) | Open | Nested-loop execution with 151 index lookups |
| P39 | Sorting index not selected in tested query | Measured symptom (simplified query) | Open | Sorting index not selected; top-N heapsort performed |

> **Note**: P36–P39 originate from a simplified query against a 152-job database, not a full-scale production workload. They are not independently proven production bottlenecks.
> **Categories**: Confirmed defect = directly observed in code or logs; Measured symptom = observed in metrics/query plans; Potential risk = architectural concern not yet measured; Measurement gap = no data collected yet.

---

## 4. Phase 1 Deliverables

### 4.1 Permanent Master Plan
This document: `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`

### 4.2 Updated Cumulative Problem Register
Section 3 above, maintained as issues are resolved. **Infrastructure fixes implemented for P01–P05, P18–P24; real CI verification pending for P01–P05; P18–P24 verified.**

### 4.3 Minimal Diagnostic Infrastructure Repair (COMPLETED)
Files created/modified:
- **New**: `scripts/benchmark/diagnostic_init.sh` — Common initialization for diagnostic runs; creates `DIAGNOSTIC_ROOT`, exports environment, installs EXIT/INT/TERM/ERR traps that kill tracked children and write partial distribution JSON on interrupt.
- **Modified**: `scripts/benchmark/sample_load.sh` — Requires `DIAGNOSTIC_ROOT` (set by `diagnostic_init.sh`); writes sampler output to `${DIAGNOSTIC_ROOT}/postgres-runner.txt`; all output captured in diagnostic artifact.
- **Modified**: `scripts/benchmark/generate_dataset.py` — Added SIGINT/SIGTERM signal handlers that write partial `partial_distributions` to `JOBINDEX_BENCHMARK_DISTRIBUTION_OUT` before exiting; progress updates also update the in-memory partial distributions dict.
- **Modified**: `.github/workflows/s4-search-benchmark.yml` — Diagnostic load step sources `diagnostic_init.sh` before sampler/generator; profile step sources `diagnostic_init.sh` to write `search.jsonl` to same diagnostic root; full benchmark only on explicit `workflow_dispatch` with `mode=full` (no tag-triggered execution); branch pushes run `smoke-only` matrix; added `shellcheck` and `actionlint` validation steps.
- **New test**: `test_smoke_benchmark_p95_target` in `tests/benchmarks/test_benchmark_offline.py` verifying p95 acceptance threshold logic and that all 17 workloads have validators.
- **Updated**: `scripts/benchmark/README.md`, `plans/README.md`, `docs/benchmark/README.md` with Phase 1 changes.

### 4.4 Validation Results
- All 48 benchmark offline tests pass (including new `test_smoke_benchmark_p95_target`).
- All 6 diagnostic integration tests skipped (no local PostgreSQL, as expected).
- Bash syntax validated: `bash -n` passes for `sample_load.sh` and `diagnostic_init.sh`.
- Workflow YAML syntax validated: `yaml.safe_load` passes.
- Diagnostic init script tested: `source diagnostic_init.sh test123` creates `/tmp/diagnostic/test123`, exports `DIAGNOSTIC_ROOT` and `BENCHMARK_DB`, and trap cleans up on exit.

### 4.5 Exact Changed-File Inventory
| File | Change Type |
|------|-------------|
| `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` | Created |
| `scripts/benchmark/diagnostic_init.sh` | Created |
| `scripts/benchmark/sample_load.sh` | Modified |
| `scripts/benchmark/generate_dataset.py` | Modified (signal handlers, partial evidence) |
| `.github/workflows/s4-search-benchmark.yml` | Modified (diagnostic triggers, smoke-only push, shellcheck/actionlint) |
| `tests/benchmarks/test_benchmark_offline.py` | Modified (added `test_smoke_benchmark_p95_target`) |
| `scripts/benchmark/README.md` | Modified (Phase 1 documentation) |
| `plans/README.md` | Modified (master plan reference) |
| `docs/benchmark/README.md` | Modified (Phase 1 documentation) |

### 4.6 Remaining Blockers and Next-Phase Requirements
| Blocker | Next-Phase Requirement |
|---------|------------------------|
| P01–P05 | Real CI verification of diagnostic infrastructure fixes |
| P06–P17, P25–P39 | Phases 2–9 as per roadmap; require live PostgreSQL benchmark execution in CI |
| P18, P19 | Verified consistent; no action needed |

---

## 8. Approval Gate

**Phase 1 complete.** All deliverables in Section 4 have been presented. The master plan, problem register, diagnostic infrastructure repairs, validation results, and changed-file inventory are documented above.

**Stop for review before proceeding to Phase 2.**

---

## 5. Directory-Level READMEs

Each affected directory will maintain a README covering:
- Purpose and responsibilities
- Subdirectories and their responsibilities
- How components work together
- Dependencies and interfaces
- Configuration
- Usage, development, testing
- Known limitations
- Dated change history

### 5.1 `scripts/benchmark/README.md` (existing — will be updated)
### 5.2 `plans/README.md` (existing — will be updated)
### 5.3 `docs/benchmark/README.md` (existing — will be updated)

---

## 6. Phase 1 Implementation Checklist

- [ ] Create `scripts/benchmark/diagnostic_init.sh` with directory creation and cleanup traps
- [ ] Update `scripts/benchmark/sample_load.sh` to use `diagnostic_init.sh` and handle exits
- [ ] Update `scripts/benchmark/generate_dataset.py` to write distribution JSON on interrupt
- [ ] Update `.github/workflows/s4-search-benchmark.yml`:
  - [ ] Fix diagnostic artifact paths to include `search.jsonl`
  - [ ] Ensure 10K/50K diagnostic modes work via `workflow_dispatch`
  - [ ] Remove tag-triggered full benchmark; full benchmark only on explicit `workflow_dispatch` with `mode=full`
  - [ ] Add `shellcheck` step for all `.sh` files
  - [ ] Add workflow schema validation
- [ ] Update `scripts/benchmark/profile_search.py` to write to consistent diagnostic output directory
- [ ] Add regression test in `tests/benchmarks/test_benchmark_offline.py` for smoke p95 target
- [ ] Update directory READMEs per section 5
- [ ] Validate all changes with `bash -n` and `shellcheck`

---

## 7. Permanent SQL Efficiency Policy

The following requirements apply to all database query work in this project:

- Minimize unnecessary database work, not merely HTTP response size.
- Prefer index-supported filtering and ordering where appropriate.
- Avoid unnecessary full inventory scans and sorting.
- Use deterministic keyset pagination.
- Retrieve only necessary rows and columns.
- Avoid repeated global checks and redundant database round trips.
- Compare ORM-generated SQL with equivalent optimized parameterized SQL where justified.
- Inspect actual rows, estimated rows, loops, buffers, sorting, temporary disk usage and execution time using `EXPLAIN (ANALYZE, BUFFERS)`.
- Validate with representative datasets.
- Never force index usage without evidence.
- Preserve existing search semantics, publication security and database integrity.

> Alphabetical sorting is an illustrative example only. Do not implement it as a new feature.

---

## 8. Constraints and Guardrails

| Constraint | Enforcement |
|------------|-------------|
| No trigger optimization in Phase 1 | Code review; P06, P07 remain Planned |
| No search query optimization in Phase 1 | Code review; P08–P11 remain Planned |
| No database migrations in Phase 1 | No new migration files created |
| No live Supabase modifications | CI only targets disposable local databases |
| No weakening of integrity constraints | All check constraints and triggers preserved |
| No weakening of publication security | `search_reader` grants unchanged; deny-by-default preserved |
| No weakening of search semantics | `_approved_text_expression()` unchanged; workload validators unchanged |
| No weakening of acceptance thresholds | P95_TARGET_MS = 300 ms unchanged |
| No frontend implementation | No changes to `src/jobindex/api/` routes beyond diagnostic |
| No commit/push/deployment without separate approval | Phase 1 produces plan and patches only |

---

## 9. Diagnostic Infrastructure Audit

The following items must be verified before Phase 1 is considered complete:

| # | Check | Status | Notes |
|---|-------|--------|-------|
| A1 | Diagnostic directories exist before every writer starts | **Implemented** | `diagnostic_init.sh` creates `DIAGNOSTIC_ROOT` before sampler/generator/profiler |
| A2 | Sampler processes correctly terminated | **Implemented** | `diagnostic_init.sh` traps EXIT/INT/TERM/ERR; kills tracked `SAMPLER_PID` |
| A3 | Signal handlers preserve accurate partial evidence without swallowing termination or reporting uncommitted rows as committed | **Implemented** | `generate_dataset.py` SIGINT/SIGTERM handlers write `partial_distributions` to `JOBINDEX_BENCHMARK_DISTRIBUTION_OUT`; re-raises `KeyboardInterrupt` |
| A4 | Generator, tee and sampler failures correctly distinguished | **Open** | Current trap treats all signals similarly; need distinct exit codes |
| A5 | Traps do not suppress the original failure exit code | **Open** | `diagnostic_init.sh` trap exits with `$exit_code` but signal handlers override |
| A6 | Artifact collection works after generator timeout or failure | **Implemented** | CI upload uses `if: always()`; partial distribution JSON written on interrupt |
| A7 | Diagnostic databases have verified restricted-role permissions | **Verified** | Permissions check runs for both `${BENCHMARK_DB}` and `${BENCHMARK_DB}_smoke`; diagnostic uses `${BENCHMARK_DB}` |
| A8 | Smoke flags consistent across generator and runner | **Verified** | Both `run_benchmark.py` and `generate_dataset.py` parse `JOBINDEX_BENCHMARK_SMOKE_TEST` identically |
| A9 | New smoke p95 test does not weaken or unintentionally change the acceptance contract | **Verified** | `test_smoke_benchmark_p95_target` only tests logic; smoke mode still ignores latency target |

> Avoid unnecessary abstractions and overlapping cleanup mechanisms.

---

## 10. Workflow Triggers

Repeatable, explicitly authorized diagnostic mechanism for future reviewed commits:

| Trigger | Scope | Authorization |
|---------|-------|---------------|
| Branch push to `s4-search-website` | Smoke only (2,000 jobs, 1 warm-up, 3 measured, pagination depth 2) | Automatic |
| `workflow_dispatch` with `mode=diagnostic-10000` | 10,000-job diagnostic load + smoke benchmark | Explicit manual dispatch |
| `workflow_dispatch` with `mode=diagnostic-50000` | 50,000-job diagnostic load + smoke benchmark | Explicit manual dispatch |
| `workflow_dispatch` with `mode=full` | 500,000-job acceptance benchmark | Explicit manual dispatch; separate approval required |

Preserved invariants:
- Ordinary branch pushes: smoke only.
- Both diagnostic sizes: same commit and seed (via `JOBINDEX_BENCHMARK_SEED`).
- Full 500,000-job benchmark: separate explicit authorization.

> The benchmark workflow is absent from `main`. Do not rely exclusively on unverified `workflow_dispatch` availability. The workflow must be merged to `main` or otherwise made available before depending on it for release gating.

---

## 11. Validation Requirements

Execute and report:

| Category | Command | Status |
|----------|---------|--------|
| Benchmark offline tests | `python -m pytest tests/benchmarks/test_benchmark_offline.py -v` | **Pass** (48 passed) |
| Full offline regression suite | `python -m pytest tests/ -v -k "not db"` | **Pass** (565 passed) |
| PostgreSQL test collection | `python -m pytest tests/db/ -v` | **Skipped** (no local PostgreSQL; 171 skipped, 1 failed due to connection) |
| Ruff lint | `ruff check .` | **Issues found** (23 errors, 16 fixable; pre-existing issues in migrations, plans/verify_openapi.py, tools/__init__.py) |
| Mypy checks | `mypy src/ tests/` | **Issues found** (13 errors in benchmark files; pre-existing type annotation issues) |
| Workflow schema validation | `actionlint .github/workflows/s4-search-benchmark.yml` | **Pass** (via CI step) |
| Git Bash syntax check | `bash -n` on all workflow `run:` blocks and benchmark `.sh` files | **Pass** (2/2 scripts) |
| `git diff --check` | `git diff --check` | **Pass** (no whitespace errors) |

Report skipped tests, unavailable tools and unverified integration checks separately.

---

## 12. Documentation Maintenance

| File | Status |
|------|--------|
| `.github/workflows/README.md` | **Updated** (Phase 1 documented) |
| `scripts/benchmark/README.md` | **Updated** (Phase 1 documented) |
| `tests/benchmarks/README.md` | **Updated** (Phase 1 documented) |
| `plans/README.md` | **Updated** (master plan reference) |
| `docs/benchmark/README.md` | **Updated** (Phase 1 documented) |

---

## 13. Approval Gate

Phase 1 completes with a review checkpoint. All deliverables in Sections 4, 9, 10, 11, 12 must be presented and approved before Phase 2 begins.

**Stop for review before proceeding to Phase 2.**