# S4-D Performance Repair Master Plan

**Branch**: `s4-search-website`
**Baseline HEAD**: `5b68e6e6c26cf0357125adcb374e597bd4bcccfb`
**Current HEAD**: `5b68e6e6c26cf0357125adcb374e597bd4bcccfb`
**Status**: Consolidated backend finalization; the former separate future roadmap is superseded

---

## 0. Consolidated Authorization and Roadmap Disposition

The former multi-phase roadmap in this file is **superseded for future execution**. It remains
historical evidence and its completed or locally repaired milestones are preserved. Database
integrity, dispatcher correctness, search, extraction, connections, schema/storage, monitoring,
security and validation are now one consolidated implementation initiative.

The authorized implementation boundary is:

- preserve Vercel + Supabase/PostgreSQL architecture and the approved search contract;
- use the existing `s4-search-website` checkout and preserve dirty/untracked changes;
- add or correct migrations without rewriting historical applied revisions;
- do not modify live Supabase, activate scheduling, publish sources, commit, push, tag or deploy;
- do not execute the 500K acceptance benchmark or fabricate performance evidence;
- distinguish confirmed defects, measurements, locally repaired changes and unresolved evidence.

No report or measurement is claimed for P41-P43 or P52-P68 unless repository evidence is cited.

### Consolidated implementation checkpoint: migration 0009

**Locally implemented:** migration `0009_dispatcher_insert_conflict.py` replaces the
scalar `RETURNING 1 INTO inserted_count` implementation from migration 0004 with
`GET DIAGNOSTICS ROW_COUNT` and `ON CONFLICT (source_id) WHERE state IN ('pending','running') DO NOTHING`.

**Local validation:** focused migration tests pass (4/4), scoped Ruff passes, Alembic
head is `0009_dispatcher_insert_conflict`, and `git diff --check` is clean.

**Not yet evidenced:** live PostgreSQL zero/one/multiple due-source behavior,
overlapping dispatcher transactions, migration upgrade/downgrade/re-upgrade, and actual
inserted-row counts. PostgreSQL execution remains unavailable locally.

### Permanent changed files for this consolidated implementation turn

- `migrations/versions/0008_optimize_liveness_triggers.py` — deterministic old/new
  parent-row lock order corrected while the revision remained pending/unapplied
- `migrations/versions/0009_dispatcher_insert_conflict.py` — new migration
- `migrations/README.md` — revision/status documentation reconciled through 0009
- `tests/test_dispatcher_migration.py` — static migration 0008/0009 regression tests
- `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` — consolidated roadmap/status
- `plans/README.md` — superseded roadmap terminology reconciled
- `docs/database/SQL-QUERIES-README.md` — migration 0009 SQL/count reconciliation

### Pre-existing dirty/untracked state retained

The initial Git status already contained the benchmark, migration 0008, SQL inventory,
plan/report, and Node/package changes listed in the actual final status. This
implementation turn made a surgical lock-order correction to pre-existing migration 0008,
plus documented updates to the master plan, SQL inventory and component READMEs identified
above. Migration
`0009_dispatcher_insert_conflict.py` is the only new migration file from this turn.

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

## 2. Historical Phase Roadmap (Superseded; Not a Future Execution Plan)

The table below records the old work breakdown only. It is not an authorized sequence for
continued implementation; the superseding instruction requires one consolidated initiative.

| Historical phase | Historical scope | Historical exit criteria |
|-------|-------|---------------|
| **0** | Preserve baseline diagnostic evidence | All CI artifacts from 66ed19c archived and retrievable |
| **1** | Repair diagnostic workflow infrastructure | Required directories exist; sampler/generator/logging pipeline handles exit cleanly; partial evidence preserved on timeout/failure; 10K/50K diagnostic triggers work; smoke-only on push; explicit full-benchmark trigger; no auto-execution of full benchmark |
| **2** | Optimize deferred database integrity checks and write performance | Deferred commit time reduced; liveness triggers scoped to affected job IDs with parent-row locking; DELETE covered; write-skew prevented; reconciliation query optimized |
| **3** | Optimize approved-field full-text and trigram indexing | GIN index matches `_approved_text_expression()`; trigram indexes support fallback |
| **4** | Optimize actual search SQL and data retrieval | p95 < 300 ms on all 17 workloads at concurrency 1 and 8 |
| **5** | Measure and optimize connection management | Connection pool sizing validated; checkout latency characterized |
| **6** | Evaluate hardware capacity and resource saturation | CPU, memory, disk I/O, WAL throughput measured under load |
| **7** | Optimize extraction, storage and concurrent read/write behavior | Extraction throughput characterized; concurrent read/write interference quantified |
| **8** | Execute final 500,000-job acceptance benchmark | All acceptance criteria met; results published as artifact |
| **9** | Review staging migration and deployment readiness | Migration plan approved; rollback verified; no live Supabase modifications |

---

## 3. Cumulative Problem Register (P01–P68) — Permanent Identities

| ID | Original Finding | Category | Status | Notes |
|----|------------------|----------|--------|-------|
| P01 | Repeated global deferred trigger checks | Confirmed defect | **Locally implemented; CI verification pending** | Migration 0008 replaces global scan with indexed validation of affected job IDs only; live upgrade/downgrade and concurrency evidence remains pending |
| P02 | Extremely slow transaction commit | Measured symptom | Open | 164.6s commit for 10K jobs; single transaction spanning all COPY + cluster assignment |
| P03 | Missing DELETE liveness trigger | Confirmed defect | **Locally implemented; CI verification pending** | Migration 0008 adds DELETE coverage; live trigger behavior remains pending |
| P04 | Missing diagnostic directory | Confirmed defect | **Locally repaired; CI verification pending** | `diagnostic_init.sh` creates `DIAGNOSTIC_ROOT` before writers; sampler/generator output captured |
| P05 | Excessive WAL checkpoint activity | Measured symptom | Open | Checkpoint pressure observed during generator run; performance contribution unmeasured |
| P06 | High search API latency | Measured symptom | Open | Search smoke latency exceeded target in several workloads |
| P07 | Extra candidate and occurrence retrieval | Confirmed defect | **Locally repaired; live PostgreSQL evidence** | Visibility reworked into two EXISTS branches (own + non-canonical cluster member) and hydration resolves the visible target set once via `member_map` UNION (`job_pkey` + `job_cluster_members`); measured: candidate batch uses `job_sort`/`job_origin_identity` BitmapAnd and per-job `occurrence_job_live` probes (EXPLAIN captured at 50K); directory 1.4–3.4ms raw SQL |
| P08 | Full-text GIN index mismatch | Confirmed defect | **Locally implemented; CI verification pending** | Migration 0010 adds `job.search_tsv_approved` (approved fields only, excludes `description_text`) and matching GIN index `job_search_tsv_approved_gin`; public search now targets `search_tsv_approved` so `@@` matching and `ts_rank_cd` can use the index. Live planner selection remains unverified |
| P09 | Potential duplicate occurrence retrieval | Potential risk | **Locally repaired; measured** | The API route re-hydrated the same job ids the repository had just hydrated inside its pagination batch loop. `SearchResult` now carries the hydrated rows so the route reuses them; per `/v1/jobs` page: 9 → 7 statements, 3 → 2 hydration queries, ~28ms saved; SQLAlchemy event-count evidence |
| P10 | Fresh database connection overhead | Measurement gap | Open | Connection pool sizing unvalidated; checkout latency uncharacterized |
| P11 | Complex platform filtering SQL | Confirmed defect | **Locally repaired; equivalence + plan evidence** | The OR cluster-membership join is split into two indexed EXISTS branches and source approval uses direct `source.id = ANY(uuid[])` comparisons. Old vs new visibility predicates proven set-equal over all 50K jobs (21,014 both directions, 0 diff); OLD 24.9s wall vs NEW 131ms |
| P12 | Concurrent transaction integrity risks | Confirmed defect | **Locally implemented; CI verification pending** | Migration 0011 adds parent-row `live_occurrence_count` counter maintained atomically under the deferred liveness trigger; prevents stale-snapshot write skew where an open job loses its final live occurrence under REPEATABLE READ; READ COMMITTED, REPEATABLE READ and SERIALIZABLE preserved; deferred validation and independent-job concurrency preserved; live independent-connection and isolation-level behavior is unverified |
| P13 | Unverified large-scale search performance | Measurement gap | Open | 500K-job acceptance benchmark not yet executed |
| P14 | CPU saturation | Measurement gap | Open | No CPU measurements under load |
| P15 | RAM/cache limitations | Measurement gap | Open | No memory/cache measurements under load |
| P16 | Disk I/O saturation | Measurement gap | Open | No disk I/O measurements under load |
| P17 | Connection saturation | Measurement gap | Open | No connection pool saturation measurements |
| P18 | Lock contention | Potential risk | Open | Not measured at scale |
| P19 | Maximum sustainable throughput | Measurement gap | Open | Not measured at scale |
| P20 | Historical temporary disk usage | Measured symptom | Open | Observed temporary disk usage associated with metadata queries |
| P21 | I/O timing disabled | Measurement gap | Open | I/O timing monitoring limitation in profiler |
| P22 | Dynamic relevance calculation cost | Confirmed defect | **Locally implemented; CI verification pending** | Relevance rank now computed from stored `job.search_tsv_approved` (`ts_rank_cd(search_tsv_approved, tsquery)`) instead of recomputing `to_tsvector('english', <approved expression>)` per candidate; actual before/after plan evidence pending PostgreSQL execution |
| P23 | Trigram index and predicate compatibility | Potential risk | **Locally repaired; measured** | The keyword OR branches compare raw `location_raw`/`company`, which the existing `job_location_trgm` (`coalesce(city||region)`) and `job_company_trgm` (`company_normalized`) indexes do not cover — the whole disjunction was a post-scan filter. Migration `0014_keyword_trgm_indexes` indexes the actual raw columns; selective keyword 108ms → 4.7ms (BitmapOr of three GIN index conditions), broad relevance 116ms → 79ms; semantics unchanged (`%` keeps the session threshold) |
| P24 | Zero observed usage of several search indexes | Measurement gap | **Measured** | EXPLAIN (ANALYZE, BUFFERS) at 50K shows: `job_search_tsv_approved_gin` as a BitmapOr index condition for keyword search; `job_sort`/`job_origin_identity`/`job_remote_type` BitmapAnd for candidate batches; `occurrence_source_live_order` + `job_one_canonical_per_cluster` for the directory; `job_cluster_members` for visibility; `occurrence_job_live` for liveness probes; `job_open_liveness` for reconciliation |
| P25 | Potential table bloat | Potential risk | Open | Not measured; autovacuum behavior uncharacterized |
| P26 | High relative GIN index storage | Measurement gap | Open | GIN index storage not compared to table size at scale |
| P27 | Heavy-column retrieval during extraction | Potential risk | Open | Extraction may retrieve `description_text` and other heavy columns |
| P28 | Extraction row-lock contention risk | Potential risk | Open | Concurrent extraction + search not tested |
| P29 | Non-schema-specific monitoring statistics | Measurement gap | Open | Monitoring statistics not tied to schema versions |
| P30 | General cluster membership index availability | Measurement gap | **Locally repaired; measured** | Migration 0012 adds `job_cluster_members (cluster_id) WHERE is_canonical = false AND cluster_id IS NOT NULL`, declared in ORM metadata and used by the visibility cluster EXISTS and hydration member_map (EXPLAIN captured at 50K) |
| P31 | Historical/non-live occurrence index coverage | Measurement gap | Open | Indexes for `is_live=false` and historical queries uncharacterized |
| P32 | Raw location and company predicate compatibility | Potential risk | Open | `pg_trgm` indexes vs `similarity()` and `%` operator compatibility |
| P33 | Heavy operational and searchable data stored together | Confirmed defect | Open | `job` table stores both operational and search columns |
| P34 | Change-event storage growth | Potential risk | Open | `change_event` table unbounded growth; no retention policy |
| P35 | Execution-log storage growth | Potential risk | Open | `serverless_execution_log` table unbounded growth; no retention policy |
| P36 | Cardinality estimation mismatch | Measured symptom (simplified query) | Open | Estimated 1 row, actual 151 in simplified platform query against 152-job DB |
| P37 | All matching candidates processed before LIMIT | Measured symptom (simplified query) | Open | All 151 matching candidates processed before returning 20 results |
| P38 | Repeated nested-loop index lookups | Measured symptom (simplified query) | Open | Nested-loop execution with 151 index lookups |
| P39 | Sorting index not selected in tested query | Measured symptom (simplified query) | Open | Sorting index not selected; top-N heapsort performed |
| P40 | Poor reconciliation scaling | Measured symptom | **Locally repaired; root-caused with in-transaction plan evidence** | Root cause was NOT MVCC: with stale statistics (no ANALYZE inside the generation transaction) the planner estimated `occurrence_source_live_order (source_id = ANY(...))` at ~1.5k rows when it returns ~41.7k, so it built that bitmap for every candidate job — BitmapAnd, 8,726,662 shared-buffer hits, 42,044ms at 50K. Captured via env-gated `EXPLAIN (ANALYZE, BUFFERS)` inside the generation transaction (`JOBINDEX_BENCHMARK_RECONCILE_PLAN_OUT`). Fix: `ANALYZE job, job_occurrence, source` inside the same transaction before reconciling (atomicity and all constraints preserved; migration 0011 untouched) → same query 158ms, phase `reconciliation` 0.98s at 50K; UUID-set equality with the original query verified (19,023 both directions) |
| P41 | Expensive OR-based cluster membership joins | Potential risk | Open | Source shows cluster membership joins and correlated visibility checks; live-plan/cardinality evidence remains unavailable |
| P42 | Excessive repeated buffer accesses during search | Measured symptom (reported baseline) | Open | Reported approximately 2.08 million shared-buffer accesses; original artifact still needs verification |
| P43 | Repeated visibility evaluation during occurrence hydration | Potential risk | Open | Repeated URL/publication and occurrence visibility evaluation is source-identifiable; cost plan is unavailable |
| P44 | Computed source-key approval predicates | Potential risk | **Locally repaired; measured** | Approval now compares `origin_source_id`/`source_id` directly against one bound uuid array (`= ANY`, single parameter) instead of per-row `concat(replace(replace(platform_key,…)))` key strings. Source-key escaping proven injective (0 escaped-key collisions in `source`; adversarial `a-b`/`b-c` pair distinct); old-vs-new predicate set equality over 50K jobs |
| P45 | Variable-length SQL IN-list overhead | Potential risk | Open | Dynamic IN lists are source-identifiable; representative plans and cardinality evidence are unavailable |
| P46 | Source-directory retrieval scaling | Potential risk | **Locally repaired; measured at 50K** | LATERAL bounded candidate window per source (`_SOURCE_CANDIDATE_WINDOW = 32`) ordered through migration 0013's `occurrence_source_live_order`, nested identity-visibility EXISTS, generated-column `apply_url` predicate, and an exact per-source fallback when the window saturates without a valid URL. `/v1/sources` p95 10.1s (errors at concurrency 8) → 85ms, 0 errors; raw directory query 1.4–3.4ms. Regression tests cover the 32-invalid-then-valid fallback, no-valid-URL exclusion, cluster-member visibility, pagination order/uniqueness and unapproved exclusion |
| P47 | Relevance cursor floating-point precision | Potential risk | **Locally repaired; PostgreSQL precision verification pending** | Relevance cursor ranks remain lossless strings and keyset binding now casts the bound rank as PostgreSQL `FLOAT` instead of converting through Python `float`; live tie/pagination equivalence remains pending |
| P48 | Queue and monitoring index coverage | Potential risk | Open | Queue/latest-task/lease/exhausted/monitoring predicates lack matching evidence for several declared indexes |
| P49 | Cron-secret access permissions | Potential risk | **Locally repaired; production configuration pending** | Authentication rejects missing/empty/wrong cron secrets offline; database and production secret permissions are not activated or live-verified |
| P50 | Unnecessary scheduled worker invocations | Potential risk | **Locally repaired; live scheduling verification pending** | `supabase/cron.sql` guards `pg_net.http_post` with due-pending or stale-running queue existence; live cron invocation/cost remains unmeasured |
| P51 | Repeated targeted trigger executions and locking | Confirmed defect | **Locally implemented; CI verification pending** | Migration 0008 scopes liveness validation and adds explicit parent locks; PostgreSQL 16 tests now cover overlapping deactivation under READ COMMITTED and REPEATABLE READ, but live stale-snapshot behavior remains unverified |
| P52 | External HTTP operations inside database transactions | Potential risk | **Partial/blocked; caller transaction-safe split only** | HTTP is outside strict ingestion transactions and source snapshots are independent, but live callback-transaction evidence and caller migration semantics remain pending |
| P53 | Closure-candidate query scalability | Measured symptom (reported baseline) | **Locally repaired; measured at 50K** | Reported 41.770s at 50K was the reconciliation inside the generation transaction; root-caused to stale in-transaction statistics (P40) and fixed with an in-transaction ANALYZE: 42,044ms → 158ms (same query, same transaction), generator phase `reconciliation` 0.98s |
| P54 | Unbounded source-monitoring retrieval | Potential risk | Open | `_fetch_source_rows` retrieves and enriches source rows without a verified row cap; scale impact is unmeasured |
| P55 | Migration—ORM index parity | Potential risk | **Locally repaired; catalog verified** | ORM now declares all repair indexes: `job_cluster_members`, `job_occurrence_job`, `occurrence_source_live_order` (Stages D/F) and `job_keyword_location_trgm`, `job_keyword_company_trgm` (Stage E), plus the previously declared `job_search_tsv_gin`, `job_company_trgm`, `job_location_trgm`. Live catalog check: every ORM-declared index exists in the DB (diff empty); only PK/unique-constraint indexes are intentionally undeclared |
| P56 | Operational connection pooling and timeout policy | Measurement gap | Open | Operational/public search pooling and statement/lock/idle timeout behavior is not live-measured |
| P57 | High first-DB-operation latency on Vercel | Measurement gap | Open | Vercel region, cold/warm session and first-operation latency remain unmeasured |
| P58 | Incorrect migration downgrade function signature | Confirmed defect | **Locally repaired; CI verification pending** | Migration 0008 downgrade drops `assert_open_jobs_have_live_occurrence_optimized(uuid[])`; static signature regression passes |
| P59 | Multi-row dispatcher `RETURNING` failure | Confirmed defect | **Locally repaired; live PostgreSQL pending** | Migration 0009 replaces scalar `RETURNING 1 INTO inserted_count` with `GET DIAGNOSTICS ROW_COUNT` |
| P60 | Concurrent dispatcher insertion conflicts | Potential risk | Open | Migration 0009 adds live-task conflict handling; overlapping dispatch correctness requires PostgreSQL 16 |
| P61 | Large change-event values in unique B-tree indexes | Potential risk | Open | Large idempotency/change-event values and index write amplification require catalog/size evidence |
| P62 | Nullable change-event idempotency keys | Potential risk | Open | Nullable idempotency-key behavior and uniqueness semantics require live PostgreSQL verification |
| P63 | Transaction-start timestamps used for heartbeats | Potential risk | **Locally repaired; live lease verification pending** | Queue claim and heartbeat refresh now use `clock_timestamp()` instead of transaction-start `now()`; live heartbeat timing and reclaim evidence remains pending |
| P64 | `SET CONSTRAINTS ALL IMMEDIATE` executing unrelated deferred checks | Potential risk | Open | Global constraint execution side effects require migration/test evidence; no live PG verification |
| P65 | Migration DDL blocking concurrent writes | Potential risk | Open | Migration lock behavior and deployment concurrency require PostgreSQL 16 lock/DDL evidence |
| P66 | SQL inventory accuracy | Measurement gap | **Locally improved; remaining unresolved templates explicit** | SQL inventory was expanded and reconciled, but dynamic variants and captured runtime evidence remain incomplete until PG/observability data exists |
| P67 | Missing cron authentication configuration | Potential risk | **Locally repaired; production activation pending** | Offline auth fail-closes on missing/empty/wrong secret; production secret and placeholder endpoint are not configured or activated |
| P68 | Redundant transaction-setup database round trips | Potential risk | Open | Operational session setup and transaction boundaries remain unmeasured for setup-round-trip overhead |

> **Note**: P36–P39 originate from a simplified query against a 152-job database, not a full-scale production workload. They are not independently proven production bottlenecks.
> **Categories**: Confirmed defect = directly observed in code or logs; Measured symptom = observed in metrics/query plans; Potential risk = architectural concern not yet measured; Measurement gap = no data collected yet.

### Q27 register update (2026-12-04)

Historical rows above are preserved; this block records measured
Q22–Q27 dispositions. Evidence: Q27 phase evidence files and
`EVIDENCE_INVENTORY.md`.

| ID | Disposition | Evidence |
|----|-------------|----------|
| P10 (connection overhead) | Measured; adoption pending | A/B/C × RTT matrix: NullPool connect cost ~20 ms first-statement delay locally; C saves ~90–190 ms conc1 p95 vs B at 20 ms RTT. Production default unchanged pending approval. |
| P13 (large-scale performance) | Measured; gate FAIL | 500K acceptance target executed in VM across Q22–Q27: p95 <300 ms NOT MET; hosted NOT MEASURED; Session B unauthorized. |
| P14/P15/P17/P19 (CPU/RAM/connection/throughput) | Measured in VM | Sampler: conc8 CPU-bound (load1 max 4.51 on ~1.5 cores, waits overwhelmingly CPU, min available memory 203 MB); sustainable throughput 2.4–15.6 rps by workload (VM). Hosted capacity NOT MEASURED. |
| P24/P26 (index usage/storage) | Measured | Full index inventory at 125K/500K; redundancy review with control drops (8–87× sensitivity); safe-drop set identified, adoption pending (`INDEX_JUSTIFICATION.md` Q27 addendum). |
| P25 (table bloat) | Measured | REINDEX −89.93 MiB at 125K; churn: indexed-text updates 0 HOT, non-indexed 69–73% HOT at fillfactor 80; vacuum reclaims for reuse without shrinking files. |
| P56 (pooling/timeout policy) | Measured; adoption pending | Pooling A/B/C measured incl. PgBouncer transaction mode (REPEATABLE READ + read-only enforcement survive pooling); Supavisor unverified; connection budget estimated. |
| P41/P43 (cluster joins, repeated visibility) | Locally repaired; measured | Probe-shape visibility for all sorts; FK-exact cluster branch; candidate-first relevance fetch; equivalence 14/14 identical. |
| Q22-P7 (synthetic rank degeneracy) | Open (data property) | All exact `ts_rank_cd` scores = 0.1 on synthetic data; ordering degenerates to newest-first; deterministic via sort_at/id. Not a code defect; relevance quality on real text NOT MEASURED. |
| Q22-P8 (retire 0018) | Completed | Migration 0020 hardened (exact machinery identification, fail-closed partial states, irreversible downgrade); matrix 44/44, P2 42/42. Hosted 0018 presence UNKNOWN until checklist run. |
| Q26-P1 (storage overage) | Mitigated; adoption pending | 435.56 MiB as-generated FAIL; maintained clone 322–346 MiB measured; compacted floor 238.12 MiB; capacity ~145–165K ESTIMATED. |
| Q26-P2 (relevance JIT cost) | Largely resolved; gate FAIL | Candidate-first fetch: warm candidate statement 175–192 ms @125K (JIT no longer dominant); HTTP gate still FAIL in VM; cold first-request timeout stands. |
| Q26-P3 (platform cache-bound cost) | Partially improved | FK-exact probe: platform relevance warm 1,995 → 1,505 ms @125K; platform remains slowest non-relevance workload (per-row EXISTS probes). |
| Q26-P4 (conc8 relevance timeouts) | Partially resolved | Errors 37–41/50 → 0–5/50; conc8 p95 ~9.6–10.9 s remains (VM CPU queueing, sampler-verified). |
| Q26-R01 (complete-route deadline) | Resolved | Shared deadline bounds zero-retry and one-retry paths incl. fallback/fall-through; route-level tests; fault injection on final code. |
| Q26-R02 (migration classification) | Resolved | Exact trigger/function/index/marker identification; PE–PO refusal cases; grants preserved. |
| Q26-R03 (checklist equivalence) | Resolved | SQL count relabelled visibility upper bound; gap measured (4,721 @125K); generator gap reconciled (cluster-member branch). |
| Q26-R04 (benchmark percentiles) | Resolved | Inclusive percentiles; max_in_flight; raw samples; acceptance labelling; 0 out-of-range in live output. |
| Q26-R05..R07 (documentation) | Resolved | Superseded Q25 refs marked; patch counts corrected (21/15); manifest self-reference root-caused; Q27 manifests self-excluding and verified. |

---

## 4. Historical Phase 1 Evidence

### 4.1 Permanent Master Plan
This document: `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`

### 4.2 Updated Cumulative Problem Register
**Historical report snapshot only (2026-11-29).** The old report claimed P18–P24
verified and P01–P05/CI pending. Those claims are not consolidated-current evidence:
the permanent register in Section 3 remains authoritative, and P18–P24 must remain
open or pending according to their listed dispositions until live/CI evidence is
available. P44–P51 remain source-grounded potential risks, not confirmed defects.

### 4.3 Minimal Diagnostic Infrastructure Repair (COMPLETED)
Files created/modified:
- **New**: `scripts/benchmark/diagnostic_init.sh` — Common initialization for diagnostic runs; creates `DIAGNOSTIC_ROOT`, exports environment, installs EXIT/INT/TERM/ERR traps that kill tracked children and write partial distribution JSON on interrupt.
- **Modified**: `scripts/benchmark/sample_load.sh` — Requires `DIAGNOSTIC_ROOT` (set by `diagnostic_init.sh`); writes sampler output to `${DIAGNOSTIC_ROOT}/postgres-runner.txt`; all output captured in diagnostic artifact.
- **Modified**: `scripts/benchmark/generate_dataset.py` — Added SIGINT/SIGTERM signal handlers that write partial `partial_distributions` to `JOBINDEX_BENCHMARK_DISTRIBUTION_OUT` before exiting; progress updates also update the in-memory partial distributions dict.
- **Modified**: `.github/workflows/s4-search-benchmark.yml` — Diagnostic load step sources `diagnostic_init.sh` before sampler/generator; profile step sources `diagnostic_init.sh` to write `search.jsonl` to same diagnostic root; full benchmark only on explicit `workflow_dispatch` with `mode=full` (no tag-triggered execution); branch pushes run `smoke-only` matrix; added `shellcheck` and `actionlint` validation steps.
- **New test**: `test_smoke_benchmark_p95_target` in `tests/benchmarks/test_benchmark_offline.py` verifying p95 acceptance threshold logic and that all 17 workloads have validators.
- **Updated**: `scripts/benchmark/README.md`, `plans/README.md`, `docs/benchmark/README.md` with Phase 1 changes.

### 4.4 Historical Validation Results
- **Claimed at the time, not verified now:** all 48 benchmark offline tests were reported passing.
- Historical report: all 6 diagnostic integration tests were skipped because local PostgreSQL was unavailable.
- Historical report: Bash syntax, workflow YAML loading and `diagnostic_init.sh` source behavior passed.
- These values come from the old handover/plan snapshot dated 2026-11-29; they do not supersede the current recheck or live-DB blockers.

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

### 4.6 Historical Remaining-Blocker Snapshot
**Superseded by the consolidated workstream assessment.** The table below records what
the old report named as next-phase work; it is not current sequencing or authorization.

| Historical blocker | Historical next-phase text |
|---------|------------------------|
| P01–P05 | Real CI verification of diagnostic infrastructure fixes |
| P01, P03 | Old report said locally repaired; CI verification was still pending with no local PostgreSQL |
| P02 | Old report said locally repaired; CI verification was still pending |
| P04 | Old report said locally repaired; CI verification was still pending |
| P05 | Old report recorded a measurement gap; it was not an addressed finding |
| P06–P17, P25–P39 | Historical text referred to old Phases 3–9; the superseding instruction makes these one consolidated initiative and requires live PostgreSQL benchmark execution in CI |
| P18, P19 | Verified consistent; no action needed |

---

## 5. Historical Phase 2 Evidence

### 5.1 Migration: `0008_optimize_liveness_triggers`
Replaces the global-scan liveness trigger with efficient indexed validation:
- New function `assert_open_jobs_have_live_occurrence_optimized(p_job_ids uuid[])` validates only affected job IDs using `job_open_liveness` partial index.
- Adds DELETE coverage for `job_occurrence` through row-level deferred constraint triggers.
- Preserves `DEFERRABLE INITIALLY DEFERRED` semantics for final-state validation.
- Downgrade restores original behavior.

### 5.2 Optimized Reconciliation Query (`generate_dataset.py`)
- Rewritten to start from `job_occurrence` (filtered by `is_live`) and join to `job`.
- Uses `occurrence_job_live` partial index (is_live filter) and `job_open_liveness` partial index (status = 'open').
- Eliminates nested subquery over full job table.

### 5.3 Regression Tests (`tests/db/test_invariants.py`, `tests/db/test_benchmark_generator.py`)
- `test_occurrence_delete_triggers_liveness` — DELETE triggers liveness validation (P03).
- `test_multiple_occurrence_changes_batch_validated` — batch validation via statement trigger.
- `test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence` — write-skew prevention with two independent connections (P12).
- `test_liveness_only_validates_affected_jobs` — trigger does not global-scan (P01).
- `test_reconciliation_query_uses_efficient_plan` — EXPLAIN plan uses partial indexes (P40).
- `test_reconciliation_queries_are_equivalent` — original vs optimized query produce identical results (P40).
- `test_liveness_trigger_only_scans_affected_jobs` — optimized function exists, old function dropped, triggers present.

### 5.4 Historical Validation Results
The following counts are reproduced from old reports dated 2026-11-29 and are
**claimed-at-the-time**, not current consolidated-suite results.

| Validation | Command | Status |
|------------|---------|--------|
| Benchmark offline tests | `python -m pytest tests/benchmarks/test_benchmark_offline.py -q` | **Historical Phase 2 report: 48 passed** |
| Full offline regression suite | `python -m pytest tests/ -m "not db" -q` | **Historical Phase 2 report: 575 passed** |
| PostgreSQL test collection | `python -m pytest tests/ -m "db" --collect-only -q` | **180 collected** |
| Scoped Ruff | `ruff check src tests scripts/benchmark migrations` | **All clean** |
| Workflow YAML validation | `python -c "import yaml; yaml.safe_load(...)"` | **Valid** |
| Git Bash syntax | `validate_workflow.py` | **25 blocks OK** |
| `git diff --check` | `git diff --check` | **Clean** |

> PostgreSQL integration tests (marked `@pytest.mark.db`) require live PostgreSQL 16 service container — cannot run locally on Windows dev machine without Docker/PostgreSQL. Migration upgrade/downgrade and trigger behavior require CI execution.

---

## 8. Historical Approval Gate

This gate belonged to the superseded phase sequence. It is preserved as history only.
It does not mean the consolidated initiative is complete or that the next workstream
is approved without evidence.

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

## 6. Historical Phase 1 Implementation Checklist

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

## 9. Historical Diagnostic Infrastructure Audit

The following items belong to the historical diagnostic phase and are not a current
separate execution phase:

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

## 10. Historical Workflow Triggers

Historical repeatable diagnostic mechanism, retained as evidence:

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

## 11. Consolidated Validation Status

The table distinguishes old report claims from current rechecks:

| Category | Command | Status |
|----------|---------|--------|
| Benchmark offline tests | `python -m pytest tests/benchmarks/test_benchmark_offline.py -v` | **Historical evidence: 48 passed**; current recheck combined with dispatcher tests produced 49 passed and 1 `MemoryError` in the 10K fake-generator test |
| Worktree offline recheck | `PYTHONPATH=src python -m pytest tests/benchmarks/test_benchmark_offline.py tests/test_dispatcher_migration.py -q` | **Current recheck: 52 passed** |
| Broad offline recheck | `PYTHONPATH=src python -m pytest tests -m "not db" -q` | **Current recheck: 584 passed, 187 deselected** |
| Full offline regression suite | `python -m pytest tests/ -v -k "not db"` | **Historical `S4-D.12-HANDOVER-REPORT.md` claim** (565 passed); not rerun in the current consolidation |
| PostgreSQL test collection | `python -m pytest tests/db/ -v` | **Historical/unavailable**; no local PostgreSQL execution, with old report showing skips/failure to connect |
| Ruff lint | `ruff check .` | **Historical report: issues found** (23 errors, 16 fixable); current scoped Ruff passed for migration/test files only |
| Mypy checks | `mypy src/ tests/` | **Historical report: issues found**; not rerun in the current consolidation |
| Workflow schema validation | `actionlint .github/workflows/s4-search-benchmark.yml` | **Historical report: pass via CI step**; actionlint was not rerun locally |
| Git Bash syntax check | `bash -n` on all workflow `run:` blocks and benchmark `.sh` files | **Historical report: pass**; not rerun in the current consolidation |
| `git diff --check` | `git diff --check` | **Current pass** (no whitespace errors) |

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

## 14. Consolidated Workstream Assessment

This section is a source-evidence assessment, not a claim that live performance or
concurrency gates passed.

| Workstream | P IDs | Evidence established | Safe local change / disposition | Live blocker |
|---|---|---|---|---|
| A Database integrity and writes | P01-P05, P12, P40 | Migration 0008 source exists; 0008 trigger/test changes are present; reconciliation query source/test changes are present; migration 0011 adds parent-row `live_occurrence_count` counter and counter-maintaining liveness triggers completing P12 | P01/P03/P12/P40 remain locally implemented and CI pending; migration 0011 lock order and counter maintenance are explicit | Upgrade/downgrade/re-upgrade, independent-connection concurrency, READ COMMITTED/REPEATABLE READ behavior and commit timing require PostgreSQL 16 |
| B Search and indexes | P06-P11, P22-P24, P30-P32, P36-P39, P59-P63 | Search source, inventory, simplified query evidence and known GIN/trigram/cluster risks | No index/query change without actual plan evidence; P06-P11/P22-P24/P30-P32/P36-P39/P59-P63 remain open | 17-workload execution, JSON plans, actual/estimated rows, loops, buffers and p95 at concurrency 1/8 |
| C Extraction and reconciliation | P27-P28, P33, P52, P56-P58 | ORM and raw reconciliation source, closure view and transaction boundaries are identifiable | HTTP transaction boundary is partial/blocked; no extraction column or lock reduction is claimed complete | Live transaction-duration, lock-contention, reconciliation equivalence and 10K/50K/500K measurements |
| D Dispatcher, queue and worker | P50, P53-P54 | Migration 0004 scalar count defect and cron scheduling are source-identifiable | Migration 0009 and static cron guard are locally prepared; P50/P53/P54 remain live-evidence pending | Zero/one/multiple due source, overlap, unique-index conflicts and exact row-count behavior |
| E Connections/resources | P10, P14-P21, P64, P68 | Session implementations and measurement code exist; no live resource evidence | No pool or timeout change from static code alone | Pool checkout, setup round trips, network, cold/warm latency, CPU/RAM/I/O/WAL/checkpoints and saturation |
| F Schema/storage/integrity | P25-P26, P34-P35, P55, P65-P66 | Migration definitions, change-event and execution-log models exist | Migration/ORM parity remains unverified; no retention/storage change until volume and evidence justify it | Table/index bloat, write amplification, autovacuum, cardinality, migration catalog and retention approval |
| G Monitoring/security | P29, P44-P49, P51, P67 | Source SQL and cron-secret/placeholder configuration are identifiable | No live schedule activation or publication; P44-P49/P51/P67 remain open or potential-risk | Monitoring cardinality, authentication/secret configuration, cron activation and live row-count evidence |

## 15. Missing Reports and Artifacts

No repository or local artifact was found for the following required evidence:
- complete P01-P68 findings/report that separately identifies all original P41-P68 findings;
- both named SQL performance investigation reports if distinct files exist outside the current checkout;
- 10K/50K result archives with PostgreSQL JSON plans and resource measurements;
- 500K benchmark artifacts;
- live `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` JSON for the search and reconciliation workstreams;
- local PostgreSQL 16 execution, CI workflow execution, or live Supabase evidence.

P41-P43 and P52-P68 entries do not invent missing findings; P41-P43 remain measurement gaps,
and P52-P68 are statused from the source scope or explicit known defects.

## 16. Consolidated Deliverables Status

| Deliverable | Status |
|---|---|
| 1 Consolidated master plan | Available in this file; old phases are historical/superseded |
| 2 P01-P68 register | Available; every permanent ID has a disposition, but many remain open or CI/measurement pending |
| 3 Backend implementation summary | Migration 0008 lock-order correction and migration 0009 dispatcher repair are source-implemented only |
| 4 Database migration inventory | Revisions 0001-0009 are inventoried; 0008/0009 are pending and unapplied |
| 5 SQL before/after inventory | Migration 0009 before/after SQL is in the SQL inventory; search/extraction/queue no unsafe optimization was claimed |
| 6 Index additions/removals | None added or removed; evidence is insufficient |
| 7 Correctness/concurrency evidence | Static migration tests exist; live independent-connection evidence is absent |
| 8 Regression test results | Focused migration tests pass; broader benchmark recheck reported 49 passes and 1 fake 10K `MemoryError` |
| 9 CI validation instructions | Historical workflow evidence retained; no CI workflow was run |
| 10 Performance comparisons | None established; no live EXPLAIN/latency evidence |
| 11 Remaining unresolved problems/blockers | Documented in this section and P register |
| 12 Permanent changed-file inventory | This-turn and pre-existing sections are maintained |
| 13 Temporary files that must not be committed | `node_modules/`, baseline/current test text, reports and plan artifacts remain untracked pre-existing state; no new temporary artifacts were created by this work |

---

## 13. Consolidated Current-Status and Review Gate

The consolidated initiative is **not complete**. Implemented and locally validated:
- migration `0009_dispatcher_insert_conflict.py`;
- focused static migration tests;
- consolidated P01-P68 register and SQL inventory reconciliation.

Blocked or unverified because no local PostgreSQL/CI evidence exists:
- migration 0008/0009 upgrade, downgrade and re-upgrade;
- independent-connection concurrency and isolation-level behavior;
- search/index plan comparisons and 17-workload benchmark;
- extraction and reconciliation before/after plans;
- dispatcher zero/one/multiple overlapping execution;
- connection, storage, monitoring and security measurements.

The benchmark recheck also reported one 10K fake-generator `MemoryError`; no performance
or search conclusions are drawn from that failure.

**Stop for consolidated review; no commit, push, tag, deployment or live database activation.**
## Final Integration register update (2026-12-04, Phases A–F)

- Q27-R01/R02 (deadline/session ownership): **resolved by verification + documentation.** No leak/reuse/unbounded path found; deadline bounds cancellation initiation (cancel-propagation tail measured ~0.7 s beyond a 1 s budget on a JIT-heavy statement); injected-session close is post-response and bounded by `command_timeout`. Regression tests added (backend release after deadline cancel).
- Q27-R03 (authorization consistency): **resolved by verification.** REPEATABLE READ snapshot semantics proven by test: revocation applies at the snapshot boundary; retries re-resolve. Fail-closed preserved; no eligibility architecture introduced.
- Q27-R11 (benchmark classification): **fixed.** `acceptance_eligible` requires actual `max_in_flight >= concurrency`; verdict + exit code require eligibility in full-protocol runs.
- Q27-R18/R19/R20 (migration identification): **fixed.** 0020 fails closed on 0018-named objects failing exact identification, duplicate trigger names, function overloads, and invalid/not-ready/not-live indexes; marker DDL/DML and column drop schema-qualified; empty revision set with machinery refused. P2 54/54, matrix 44/44.
- Q27-R04–R10, R12–R17, R21, R22: dispositions restored 2026-12-04 from
  Uzair's Phase G brief (investigations not restarted; unresolved items stay
  open):
  - R04 synthetic rank degeneracy limits equivalence evidence — **documented
    limitation** (Q22-P7 stands; equivalence proven on synthetic data only).
  - R05 500K relevance below acceptance — **open, pending Session B**.
  - R06 storage maintenance sustainability/locking — **adoption deferred**.
  - R07 ORM/migration index-definition drift — **resolve if storage adoption
    is approved** (drift inventoried in Q27 Phase F).
  - R08 estimated maintained capacity — **hosted evidence now bounded**: Phase G hosted corpus is 152 jobs (G1–G7); the 125K/500K capacity estimates remain synthetic-basis and NOT MEASURED hosted (Session B pending).
  - R09 matrix count 88 vs 44 — **reconciled from evidence**: both preserved
    matrix logs (`q27_migration_matrix.log`, `..._final.log`) record
    PASS=44 FAIL=0 per run; the Phase C "88 PASS" summed two 44-check runs.
    Authoritative per-run count: 44/44.
  - R10 Ruff — **14 CI-scope findings fixed** (commit `15dbbc2d3892`); 19
    remain outside CI scope (scripts/migrations).
  - R12 VM measurements are not guaranteed upper bounds for hosted
    performance — **open**; G7 hosted diagnostics (cold 825.3 ms, warm
    median 412.2 ms via VM proxy) are diagnostic only and do not bound
    hosted acceptance, which remains NOT MEASURED.
  - R13 connection-pool capacity — **measured at G7 load (B4)**: limiter
    session-pooler peak 2/15, total backends peak 23/60, drained after;
    >15-concurrent exhaustion not induced hosted; pooling adoption still
    requires its own measured decision.
  - R14 rank materialization benefit unproven — **deferred**.
  - R15 patch application preflight — **previously reported verified**
    (clean-apply + full-tree checks, Q27 Phase I).
  - R16 complete baseline/candidate identity — **previously reported
    verified** (580d0ba baseline, 286-file manifest, Q27 Phase A/I).
  - R17 disposable database identity verification — **evidence preserved**
    (Q27 Phase A DB identity checks).
  - R21 PostgreSQL version difference — **addressed** by the PG17.12
    rehearsal (Phase C, 32/32).
  - R22 hosted database still on revision 0007 — **addressed by Phase G**
    migration (in progress).
- Phase G correction round (2026-12-05, independent pack review): G2/G4
  execution packs corrected — structured run-bound stage results (latest
  PASS per stage, same run ID), unique run binding for dump/restore/
  rehearsal/checkpoint, explicit pg_trgm/unaccent extension selection
  (schema-only dumps omit EXTENSION entries — found in regression),
  restricted Windows ACLs, verify-full TLS with session-pooler fallback,
  protected recovery metadata, exact sequence states, full-table
  fingerprints, catalog-based privilege checks, definition-hash checks,
  per-mutation local identity re-verification, single-transaction restore
  with ICU limitation reporting. G4: three-part authorization gate
  (checkpoint + reviewed-evidence authorization file + typed confirmation),
  GrantsOnly fixed to require revision 0021, SQL-literal-safe password
  handling with charset validation, SQLSTATE 42501 negative tests,
  transactional grants, maintenance verification, Dxtm hardening kept as
  separately reviewed G5b. All 12 mandated regression scenarios pass
  cloud-executed (pwsh 7/Linux + disposable PG17); PS 5.1 parse-checked;
  Windows execution pending operator evidence. G5b fixes: service_role
  revocation + default-privilege coverage, all-relation iteration (view
  `job_closure_candidates` retained grants under the fixed list).
  Limiter engine prepared-statement gap found in G6 preflight (no
  `prepared_statement_cache_size=0`) — **decided 2026-12-05: session-mode
  pooler for the limiter, no code change**; the verified patch is a
  deferred candidate requiring Supavisor transaction-mode compatibility
  testing; pinned SHA `955c54f2…` preserved; G7 verifies session-pooler
  utilization/concurrency/exhaustion/latency/fail-closed. Connectivity
  corrections (same date, operator-verified): pooler host is
  `aws-1-ap-southeast-2.pooler.supabase.com` (aws-0 was wrong), CA cert
  `prod-ca-2021.crt` with verify-full (client leg PASS, TLSv1.3);
  pooler-to-database backend TLS is plaintext (`pg_stat_ssl=false`) —
  limitation documented in the G3 plan, resolution = Supabase SSL
  Enforcement (restart + separate authorization), never marked PASS.
  asyncpg verify-full proven via `?ssl=verify-full` + `PGSSLROOTCERT`.
  Operator G2 run `20261205023246-d18a101d` (backup SHA-256
  `ab4ad970…`, restore succeeded) exposed two verification defects, both
  fixed 2026-12-05: (1) row-text fingerprints are session-timezone
  dependent — all fingerprint queries now set `timezone='UTC'`
  deterministically (reproduced + fixed on disposable PG17 with
  Asia/Kolkata session); (2) occurrence identity value `92bedbaa…`
  belonged to the G1 apply_urls formula while scripts compute the
  source_id formula — standardized on source_id with value
  `aea2828e…`. Cross-script audit (25 findings) corrections applied:
  0019 index name `job_remote_type_sort`, collect-all G2-04 diagnostics,
  resumable stages + `G2-07-resume.ps1` for the current run, evidence
  reviewer integrated (112 checks; review ≠ authorization), shared
  `verification_contract.json`, G4 maintenance/sequence/extension
  additions, collector filename/shape fixes. Integrated simulated
  G2→review PASS and G3–G8 simulation PASS (labelled simulated; not
  hosted evidence). G2 remains pending resumed operator evidence. G6 decisions recorded
  2026-12-06 (configuration decisions only, NOT execution authorization):
  B1 = bundle the official Supabase CA certificate in the repo with
  `PGSSLROOTCERT`, retaining full verify-full (chain + hostname); B2 =
  `maxDuration: 30` (verified applicable: `vercel.json` framework
  fastapi, entrypoint `app.py`, regions `syd1`; config shape
  `"functions": { "app.py": { "maxDuration": 30 } }`). Apply neither
  until G4 completes, G5/G5b passes and Uzair explicitly authorizes the
  consolidated G6 push; record the resulting deployment SHA separately
  from the G2/G4 migration SHA `955c54f2…`. G7 must distinguish
  client-to-pooler TLS verification from pooler-to-database TLS;
  `pg_stat_ssl=true` is NOT required as evidence of client-side
  certificate verification. Deferred limiter patch and all
  authorization boundaries preserved. Hold at the G2 checkpoint until
  operator Windows evidence returns. **G2 PASS 2026-12-06** (operator
  G2-01…06; cloud evidence review 127/127 PASS; G3 gate PASS 11/11
  twice). **Alembic credential defect resolved under
  JI-PROMPT-2026-12-06-02 Option A:** `migrations/env.py` ConfigParser
  interpolation rejected percent-encoded passwords; fix escapes `%` as
  `%%` at `set_main_option` (tested online + offline, ordinary and
  percent-encoded passwords; migration files/behavior unchanged; G2
  evidence unaffected and preserved against `a39a513e…`). Corrected
  candidate pinned after byte-exact verification; G4 execution still
  requires separate explicit authorization and G3 revalidation at the
  migration window. **CORRUPTION INCIDENT 2026-12-06:**
  operator G2-04 PASS; G2-05 FAIL — the pinned candidate
  `955c54f2…` is REJECTED: all 10 Phase G push files are stored on
  GitHub as Base64 text (root cause: `call-tool push_files` with a
  Base64-assembled payload instead of the `push-files` CLI; post-push
  SHA mismatch rationalized instead of treated as a stop), and
  `tests/db/conftest.py` was never pushed (remote = baseline blob).
  27 other audited files byte-identical. Corrective 11-file push
  prepared, NOT pushed (awaiting approval); replacement pinned-SHA
  procedure + fresh-remote-checkout verification defined in
  `integration/phase_g/CORRUPTION_ROOT_CAUSE.md`. G2-01…G2-04 evidence,
  backup, restored DB, run ID and failed clone preserved; G2-05 resume
  verifies clone revision/integrity before reuse. G4 remains BLOCKED.
  **CORRUPTION-CORRECTION COMPLETION 2026-12-06:** investigation
  finalized; replacement candidate = workflow-reconciled tree `6256ea8` plus completion-docs commits; exact candidate HEAD pinned in `manifests/full_tree_manifest.json` (`generated_for_commit`), regenerated at final local HEAD before any push. Test counts reconciled
  by collection on the corrected candidate (DB 205 = S1 gate, total
  819). Byte-exact manifests + hard-fail verifier prepared
  (`integration/phase_g/manifests/`); consolidated corrective push
  procedure written (`CORRECTIVE_PUSH_PROCEDURE.md`) — `push-files`
  CLI only, post-push blob-equality gate, mismatch = hard stop.
  S1/S4 workflow corrections at 6256ea8 (0021 target, gate 205,
  artifact PG-version names, `search_limiter` grants, limiter local
  mode documented); held in the manual push kit (S1 blob
  `fc655375…`, S4 blob `58c2bf50…`). Verification contract:
  `pinned_commit` null until the approved corrective push + Step 4
  gate pass; scripts and evidence reviewer refuse rejected SHAs and
  refuse to run unpinned. G2-05 resume verifies clone revision
  (reuse at 0021 with identity checks; re-clone from preserved
  restore if partial; backup/restore never repeated). The earlier
  "record deployment SHA separately from migration SHA 955c54f2"
  wording is superseded: 955c54f2 is rejected; the G6 deployment SHA
  is recorded separately from the replacement pinned SHA once
  established. Remaining approvals, in order: (1) corrective push
  approval (single pending decision), (2) replacement-SHA pinning
  after Step 4 PASS, (3) G2-05 resume on Windows, (4) G4
  authorization file + typed phrase. B1/B2 decisions remain
  unapplied. G4 remains BLOCKED.
  **PROCEDURE CORRECTIONS 2026-12-06:** six post-inspection defects
  corrected (record: `integration/phase_g/PROCEDURE_CORRECTIONS_2026-12-06.md`):
  Gate A/Gate B split (intermediate tree verified with held workflows
  at recorded remote blobs; complete equivalence only at Gate B);
  intermediate SHA recorded, never pinned — `pinned_commit` set only
  after Gate B; G2-05 automatic clone drop replaced by a fail-closed
  BLOCKED gate (rebuild needs `-AuthorizeCloneRebuild` + typed
  confirmation; baseline integrity verified before reuse); verifier
  is blob-based (`ls-tree`/`cat-file`) with unexpected/missing/mode
  detection, self-test proven; workflow push moved to clean checkout
  `D:\ATS-phase-g-clean`, superseded checksums removed; Vercel
  exclusion verified read-only (production impossible from this
  branch, 50/50 deployments CANCELED, SSO + fail-closed envs;
  mandatory post-push deployment check added). Approvals now:
  (1) corrective push, (2) Gate A record, (3) manual workflow push,
  (4) Gate B pin, (5) G2-05 resume, (6) G4 authorization. G4 remains
  BLOCKED.
- Phase C: PostgreSQL 17.12 populated rehearsal 0007 → 0020 **PASS 32/32** (preservation checksums, backup restore, reader search).
- Phase D: full suite **815 passed**, Mypy strict clean, Ruff 33 inherited (0 new). Session B acceptance remains **not met** (VM) / **not measured** (hosted).
- Integration branch `final-backend-integration` carries the Q27 checkpoint (30/32 files; 2 workflow files blocked by GitHub App Workflows permission) and the Phase B safety commit. See `IMPLEMENTATION_CHECKPOINT.md` and `HOSTED_DEPLOYMENT_PLAN.md`.

  **G4 COMPLETE + G5b / G5-AC v2 2026-12-06:** hosted migration
  0007 → `0021_search_rate_limit_bucket` executed by the operator
  (run `20261205023246-d18a101d`, pin `6ea14e12…`); roles created,
  transactional grants, five identity checksums preserved, 42501
  negatives PASS — **R22 resolved** (hosted revision is 0021; the
  "addressed by Phase G migration (in progress)" wording is
  superseded). G5 pre-hardening 43/50 with exactly the 7 expected
  exposure FAILs (evidence preserved `a8f59c6e…`, reconciled, zero
  discrepancies); G5 runner reconciled STRENGTHENED (49 → 50, fifth
  MD5, no weakening). Measured: unrestricted default privileges 48 =
  12 postgres-owned + 36 supabase_admin-owned platform defaults;
  `postgres` cannot alter the platform scope. **Option 2 approved:**
  acceptance contract G5-AC-2026-12-06-v2 scopes
  `default_privileges` to JobIndex creation roles (`postgres`,
  global + `public`); the 36 platform defaults are a documented
  platform limitation retained as a diagnostic (they bind only
  supabase_admin-created objects; no JobIndex object is one);
  existing-object exposure checks unrescoped. Regression proof:
  `integration/evidence/g5_scope_regression.json` SHA-256
  `04394aed…` — PASS (schema/global/sequence negatives each FAIL
  49/1). G5b (`544cc32a…`) executed atomically
  2026-12-06T17:01:15Z–17:01:18Z, committed, exit 0; final G5
  **PASS 50/50 under v2**, evidence
  `g5_post_hardening_result.json` SHA-256 `ad616f03…`. G6 (B1/B2 +
  secret envs + explicit Preview deployment) still requires separate
  authorization; B3 backend-TLS limitation unchanged.

  **G6 COMPLETE + G7 EXECUTED 2026-12-06:** deployment candidate
  `becb9657…` pushed (9/9 blobs verified; B1 CA bundle
  `70072358…` + `includeFiles`, B2 `maxDuration 30`); Preview
  deployment `dpl_5diF58S8RrzRy8rcmmMuMDM8FLLP` READY (explicit API
  creation; guard left enabled); secret envs operator-entered,
  extraction disabled — **G6 PASS**. G7 Route B (token header-only,
  revoked + verified 302 after): checker **22 PASS / 1 FAIL /
  4 BLOCKED** (`g7_hosted_result.json` SHA-256 `cfb3b0ea…`). The FAIL
  is a measured checker-environment artifact: VM egress-proxy IP
  rotation spread 161 counted requests over 151 limiter keys (max
  key count 2), so no key reached 60/min; single-connection probe
  proved exact enforcement (429 at request 61, `Retry-After`,
  bucket count 65, `g7_limiter_probe.json` `10ba35f3…`). Checker
  JSON preserved unmodified; FAIL disposition rests with Uzair.
  `supabase_connection_count` BLOCKED closed by companion evidence
  (backends 14→23→18 of 60; limiter session-pooler peak 2/15,
  drained to 0 — **B4 measured adequate at G7 load**, exhaustion
  not induced hosted, fail-closed on backend loss remains
  disposable-verified). Three publication BLOCKEDs preserved for
  Phase H. **B3 unchanged** (client-to-pooler verify-full proven;
  pooler-to-database leg plaintext, SSL Enforcement unauthorized).
  Diagnostic timings: cold 825.3 ms, warm median 412.2 ms (via VM
  proxy; diagnostic only). Next: G8 closeout; production promotion
  remains unauthorized.
