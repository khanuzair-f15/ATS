# SQL Query Inventory

**Status:** source inventory, reviewed against the current checkout on 2026-11-29.

**Scope:** JobIndex Python application, Alembic revisions 0001–0009 (including the uncommitted 0008 liveness migration and 0009 dispatcher migration), scripts, tests, Supabase Cron SQL, and directly relevant operational documentation. This document describes source; it does not apply migrations, connect to Supabase, run SQL, or assert that a database has this schema.

This is the searchable map of SQL work and its evidence. Static SQL literals are reproduced in the verbatim catalog; ORM-generated statements are separately labelled as PostgreSQL-dialect compilations. Neither is captured wire SQL or evidence that a query ran.

## Summary and counting rules

| Category | Inventory count | What is counted |
|---|---:|---|
| Static SQL-like literals (before migration 0009) | **297 globally distinct normalized literals** in **349 literal occurrences** | Historical read-only AST census of Python string constants beginning with a recognized SQL verb, whitespace-normalized only. Migration 0009 is reconciled separately below because it is a new, uncommitted source. |
| Static literals by area (before migration 0009) | `src` 48; migrations 132; scripts 31; tools 3; tests 96 | Historical per-directory counts sum to 310 because 13 normalized literals occur in more than one directory; globally deduplicated count is 297. |
| Migration 0009 reconciliation | **+2 SQL literals / +2 operation entries** | 0009 adds one upgrade function definition and one downgrade function definition. Migration operations across 0001–0009 are 140 total. |
| Migration 0010 reconciliation | **+2 SQL literals / +2 operation entries** | 0010 adds one upgrade statement pair (`ALTER TABLE ... ADD COLUMN` + `CREATE INDEX`) and one downgrade statement pair (`DROP INDEX` + `ALTER TABLE ... DROP COLUMN`). Migration operations across 0001–0010 are 142 total. |
| Migration 0011 reconciliation | **+2 SQL literals / +2 operation entries** | 0011 adds one upgrade statement pair (`ALTER TABLE ... ADD COLUMN` + backfill + triggers) and one downgrade statement pair (drop triggers + `DROP COLUMN`). Migration operations across 0001–0011 are 144 total. |
| Migration 0012 reconciliation | **+2 SQL literals / +2 operation entries** | 0012 adds two `CREATE INDEX` statements (one full `job_occurrence_job` on `job_id`, one partial `job_cluster_members` on `cluster_id WHERE is_canonical = false AND cluster_id IS NOT NULL`) and matching downgrade `DROP INDEX`. Migration operations across 0001–0012 are 146 total. |
| Migration 0013 reconciliation | **+1 SQL literal / +1 operation entry** | 0013 adds one partial index `occurrence_source_live_order` on `job_occurrence (source_id, first_seen_at, id) WHERE is_live` and matching `DROP INDEX`. Migration operations across 0001–0013 are 147 total. |
| Migration 0014 reconciliation | **+2 SQL literals / +2 operation entries** | 0014 adds two GIN indexes (`job_keyword_location_trgm` on `location_raw gin_trgm_ops`, `job_keyword_company_trgm` on `company gin_trgm_ops`) and matching `DROP INDEX`. Migration operations across 0001–0014 are 149 total. |
| Application permanent query IDs | **51 named IDs plus `APP-TEST-*`** | 7 search, 6 ingestion, 1 registration, 2 database setup, 12 queue, 10 strategy, 7 monitoring, 2 coverage, 1 script, 2 benchmark, 1 diagnostic. `APP-TEST-*` is a test-family wildcard, not an additional numeric statement count. |
| Migration operations | **140** | Upgrade plus downgrade list entries / direct `op.execute` SQL operations across 0001–0009. 0002's parameterized insert and delete each count once; migration 0009 contributes one upgrade and one downgrade function definition. |
| Explicit finite branch shapes | **6** | Two queue claim forms, newest/relevance search ordering, and the optional lock clause in strategy recovery. |
| SQLAlchemy-generated query families | **Not finitely countable from source** | Search predicates, keysets, projections, `IN` lists and unit-of-work flushes vary with inputs and mapped dirty columns. Representative compilation is included below; it is not treated as a captured execution. |
| Measured runtime plans/timings in this inventory | **0** | No database was queried for this documentation task. Benchmark code and targets are cited as measurement methods, not reported as results. |

The static census deliberately does not pretend to give a count of unique SQL plans: it does not canonicalize SQL semantics, expand f-strings or runtime-built SQL, enumerate ORM expressions, or distinguish dead/test-only strings from executed SQL. The census is reproducible with Python's AST over `src`, `migrations`, `scripts`, `tools`, and `tests`; recognized leading verbs are `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `ALTER`, `DROP`, `TRUNCATE`, `WITH`, `SET`, `SHOW`, `EXPLAIN`, `REVOKE`, `GRANT`, `ANALYZE`, and `DO`, followed by whitespace normalization. Do not compare it to PostgreSQL's `pg_stat_statements`.

## Runtime application statements

### Public search and publication

The repository returns rows as SQLAlchemy `Result`/`ScalarResult` objects; API serialization and URL-policy validation occur in Python after retrieval. Parameters below are logical types; SQLAlchemy's PostgreSQL dialect selects the concrete DBAPI types.

| ID | Source / function / environment / frequency | Purpose and SQL shape | Parameters; tables; indexes; retrieval and evidence |
|---|---|---|---|
| `APP-SEARCH-01` | `src/jobindex/db/search.py:380-435`, `_fetch_candidate_batch` called by `search_canonical_jobs`; PostgreSQL request path, once per bounded batch | Candidate page for newest sort; canonical/open/public-visibility predicates, optional filters, descending `(sort_at,id)` order and a limit. Relevance sort is a distinct SQL shape adding `ts_rank_cd` and the `(rank,sort_at,id)` keyset boundary. Keyword match and relevance ranking now target the stored `job.search_tsv_approved` (approved fields only, excludes `description_text`) instead of recomputing `to_tsvector` per candidate, enabling the `job_search_tsv_approved_gin` GIN index (P08/P22). | Query, approved source keys, optional filter values, cursor values, and batch limit; `text[]`, `uuid`, timestamps, numeric, enum/text and integer as applicable. Reads `job`, `job_occurrence`, `source`; visibility uses correlated `EXISTS`. Compatible indexes include `job_sort`, `job_status_sort`, `job_open_liveness`, `occurrence_job_live`, `job_search_tsv_approved_gin`, `job_company_trgm`, and `job_location_trgm` where predicate/operator matches. Rows via `result.all()`. No observed plan or latency. |
| `APP-SEARCH-02` | `src/jobindex/db/search.py:686-715`, `get_canonical_job`; once per detail request | Load one job by UUID, constrained by the exact shared visibility predicate. | `job_id: uuid`, approved source keys: `text[]`; reads `job`, correlated `source`, `job_occurrence`. `job_open_liveness` and `occurrence_job_live` are relevant partial indexes. `scalar_one_or_none()`. No observed plan. |
| `APP-SEARCH-03` | `src/jobindex/db/search.py:716-790`, `get_occurrences_for_jobs`; once per non-empty selected page/detail | Hydrate approved occurrences for canonical jobs and cluster members; order by canonical origin, first-seen time and occurrence ID. | `job_ids: uuid[]`, approved keys: `text[]`; reads `job`, `job_occurrence`, `source`, `platform`. Candidate indexes: `occurrence_job_live` (only when the generated predicate can use it), occurrence PK/FKs, `job_open_liveness`. `result.all()`; URL validation happens after fetching. No observed plan. |
| `APP-SEARCH-04` | `src/jobindex/db/search.py:791-849`, `count_live_occurrences_for_sources`; conditionally called for requested approved sources | Grouped count of live, URL-bearing occurrences by source key. | Approved/requested source keys: `text[]`; reads `source`, `job_occurrence`. `occurrence_job_live` may support the live filter. `result.all()`. No measured evidence. |
| `APP-SEARCH-05` | `src/jobindex/db/search.py:850-922`, `list_approved_sources`; source-directory request, streaming query | Stream approved sources and live occurrences, then validate URLs in Python; stable source-key/occurrence ordering. | Approved keys, optional platform and after-key: text; reads `source`, `platform`, `job_occurrence`, `job`. No single existing index covers every predicate/order; relevant candidates include `occurrence_job_live`, source unique key `(platform_key,tenant_key)`, and `job_one_canonical_per_cluster`. `session.stream(...yield_per=64)`, closed in `finally`. No observed plan. |
| `APP-SEARCH-06` | `src/jobindex/db/search.py:923-935`, `published_platform_count`; once when coverage/platform summary is requested | Count distinct platform keys in the allowlist and frozen platform inventory. | Approved keys and platform keys: text arrays; reads `source`. Existing source tenant uniqueness begins with `platform_key`; no runtime plan measured. `session.scalar()`. |
| `APP-SEARCH-07` | `src/jobindex/db/search.py:202-253, 294-350` | SQL expression fragments shared by the search query family: deny-by-default `1 = 0`, true no-op predicates `1 = 1`, correlated visibility and optional platform, salary, keyword/FTS/trigram and location predicates. These are not independent round trips; they alter `APP-SEARCH-01`. | Bound user filters and allowlist values; expressions reference `job`, `job_occurrence`, `source`. Existing search indexes are listed in `docs/adr/0004-search.md` and `src/jobindex/db/models.py`. No query measurements are implied. |

**Representative PostgreSQL-dialect compilation** from the actual `_fetch_candidate_batch` builder, for newest ordering, one approved source, no optional filters/cursor, batch limit 21. Compiled with SQLAlchemy's PostgreSQL dialect; `:param_N` names and post-compile `IN` placeholders are compiler output, not a captured driver statement:

```sql
SELECT job.id, job.origin_source_id, job.title, job.company,
       job.company_normalized, job.city_raw, job.region_raw,
       job.country_code, job.location_raw, job.remote_status,
       job.employment_type, job.salary_min, job.salary_max,
       job.salary_currency, job.salary_period, job.salary_is_estimated,
       job.posted_at, job.first_seen_at, job.status, job.is_canonical,
       job.sort_at, NULL AS search_rank
FROM job
WHERE job.status = :status_1
  AND job.is_canonical IS true
  AND EXISTS (
    SELECT source.id FROM source
    WHERE source.id = job.origin_source_id
      AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR),
                        :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key)
          IN (__[POSTCOMPILE_concat_2])
  )
  AND EXISTS (
    SELECT job_occurrence.id
    FROM job_occurrence
    JOIN job AS job_1 ON job_1.id = job_occurrence.job_id
    JOIN source ON job_occurrence.source_id = source.id
    WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id)
      AND job_occurrence.is_live IS true
      AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL
      AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR),
                         :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key)
          IN (__[POSTCOMPILE_concat_4])
  )
ORDER BY job.sort_at DESC, job.id DESC
LIMIT :param_1::INTEGER
```

The ORM compiler was also checked for `db.greenhouse.register_board`: it emits `INSERT INTO source (platform_key, tenant_key, entry_url, transport_class, connector, enabled) VALUES (:platform_key, :tenant_key, :entry_url, :transport_class, :connector, :enabled) ON CONFLICT ON CONSTRAINT source_tenant DO NOTHING RETURNING source.id`. The exact PostgreSQL-dialect compilation is under `APP-REG-01 register_board insert`; the actual statement builder is `src/jobindex/db/greenhouse.py:13-29`. This compile is not execution evidence. Production uses `AsyncSession` and does not expose a wire-level SQL capture in these source files.

### Ingestion and database setup

| ID | Source / function / environment / frequency | Purpose and SQL shape | Parameters; tables; indexes; retrieval and evidence |
|---|---|---|---|
| `APP-INGEST-01` | `src/jobindex/db/greenhouse_ingestion.py:138-146`, `persist_greenhouse_posts`; per ingestion transaction | Lock all jobs for the origin source: `SELECT job.<all columns> FROM job WHERE job.origin_source_id = :source_id FOR UPDATE`; the complete PostgreSQL-dialect projection appears under `APP-INGEST ORM statement 1` below. | `source.id: uuid`; reads `job`; primary/unique origin identity supports lookup. `session.scalars()`. |
| `APP-INGEST-02` | same file `:147-154`; per ingestion transaction | Lock that source's occurrences before reconciliation. | `source.id: uuid`; reads `job_occurrence`; source indexes/FK are candidates, no measured plan. `session.scalars()`. |
| `APP-INGEST-03` | same file `:223-235`; when posts are missing | Find surviving live occurrence job IDs (including aliases) before changing canonical status. | `source.id: uuid`; reads `job_occurrence`, `job`; `occurrence_job_live` is relevant. `session.scalars()`. |
| `APP-INGEST-04` | same file `:303-321`; once per candidate ingestion | Select an eligible source and acquire row lock with `FOR UPDATE SKIP LOCKED`; prevents concurrent ingestion ownership. | `source_id: uuid`, platform/connector/status/health enums, timestamps; reads `source`. Existing source PK/tenant uniqueness; no contention/latency measurement. `session.scalar()`. |
| `APP-INGEST-05` | same file `:242-247`; after flush for a complete listing | Find only closure-candidate jobs belonging to this source. | `source.id: uuid`; reads `job_closure_candidates`, `job`; view is backed by liveness/fetch-run predicates and the indexes defined in migrations. `session.scalars()`. |
| `APP-INGEST-06` | same file `:102-118, :155-221`; per accepted posting/field transition | SQLAlchemy unit-of-work inserts and updates `job`, `job_occurrence`, `fetch_run`, and `change_event`; `flush()` additionally triggers database constraints. Exact emitted column sets depend on new/dirty fields and batch state, so no single literal SQL template is asserted. | Mapped UUID, text, JSONB, timestamps, enum, boolean and numeric fields. Relevant indexes include origin identity, occurrence uniqueness/live indexes, and `change_event_idempotent`. Rows are ORM-managed; no captured SQL or timings. |
| `APP-REG-01` | `src/jobindex/db/greenhouse.py:13-30`, `register_board`; per onboarding call | PostgreSQL `INSERT ... ON CONFLICT ON CONSTRAINT source_tenant DO NOTHING RETURNING id`. If no insert row is returned, a separate `SELECT source.id WHERE platform_key=:platform AND tenant_key=:tenant` loads the existing ID. | `platform_key`, `tenant_key`, URL, transport, connector, enabled values; `text`/enum/boolean; reads/writes `source`. Uses `source_tenant`; scalar result for insert and exactly-one scalar for lookup. No measured plan. |
| `APP-DB-01` | `src/jobindex/db/session.py:52-56`; readiness check when invoked | `SELECT 1` round trip. | No parameters or tables/indexes; scalar result. No runtime timings supplied here. |
| `APP-DB-02` | `src/jobindex/db/search_session.py:88-101`; per search connection | `SET TRANSACTION READ ONLY`, followed by `SELECT 1` connection validation. | No bind parameters/tables/indexes; first is transaction setup, second is scalar check. |

### Queue, strategy worker, monitoring

The SQL is PostgreSQL-specific. The queue module executes the templates inside caller-controlled transactions; callers retrieve rows via `.mappings()`, `.first()`, or `.scalar()`. `SKIP LOCKED` and fencing tokens are source-level concurrency controls, not measured throughput claims.

| ID | Source / function / frequency | Purpose / statement | Parameters and evidence |
|---|---|---|---|
| `APP-QUEUE-01` | `src/jobindex/cloud/queue.py:43-96`, `claim_batch`; per worker claim | Atomic CTE claim for non-strategy tasks: select due pending IDs ordered by `next_claim_at,id`, lock with `FOR UPDATE ... SKIP LOCKED`, set running/token/heartbeat/attempt, then fence `source.claimed_task_token`; `RETURNING` claimed task data. | `worker_id:text`, `batch_size:int`; reads/writes queue and source; candidate indexes `serverless_task_pending`, `serverless_task_one_live_per_source`. Returns mapping rows. |
| `APP-QUEUE-02` | same function and lines; per strategy worker claim | Same claim shape, restricted to validated eligible Greenhouse strategy sources/platform lease availability, locks queue/source/platform via `FOR NO KEY UPDATE ... SKIP LOCKED`; strategy batch is capped at one. This is the second explicit fixed claim variant. | `worker_id:text`, `batch_size:int` (caller supplies 1); queue/source/platform. Existing queue pending/unique indexes; no runtime plan. |
| `APP-QUEUE-03` | `queue.py:97-110`, start each claim attempt | Insert open `fetch_run` from the currently owned running queue row and return its ID/start time. | queue/source IDs, claim token, worker ID; inserts `fetch_run`, reads/locks queue; `fetch_run_source_time` and queue PK/FK. `mappings().first()`. |
| `APP-QUEUE-04` | `queue.py:111-145`; once per completed attempt | Finalize a run only if queue attempt/token still match and run is unfinished. | outcome/error/counters/timestamps/worker; updates `fetch_run`, checks queue. Uses `fetch_run` PK and queue PK; returned ID is not consumed by wrapper. |
| `APP-QUEUE-05` | `queue.py:146-169`; once per run completion | Update source health, backoff, next-due schedule and clear ownership token, fenced on source/token. | source UUID, token UUID, success bool, backoff/tier seconds integers; writes `source`. `source_due` may support due-source scheduling, but no plan measured. |
| `APP-QUEUE-06` | `queue.py:170-195`; success or failure | Mark currently claimed task succeeded or failed, setting completion/result/error fields; claim-token fenced. | task bigint, token UUID, JSON result or error text; writes queue. Queue PK/live unique index. |
| `APP-QUEUE-07` | `queue.py:196-210`; retryable failed task | Return failed task to pending when attempts remain and compute next retry time. | task bigint, backoff seconds int; updates/returns queue ID. `serverless_task_pending`. |
| `APP-QUEUE-08` | `queue.py:211-221`; heartbeat interval | Refresh heartbeat only for a still-running task owned by token. | task bigint, token UUID; writes queue and returns ID. Queue PK. |
| `APP-QUEUE-09` | `queue.py:222-249`; worker recovery | Reclaim stale running tasks under an ordered `FOR UPDATE SKIP LOCKED` subquery; clear source ownership and return reclaimed rows. Strategy flag, optional task ID, lease TTL and limit are bound. | bool, nullable bigint, integer seconds/limit; updates queue/source; `serverless_task_pending`, live-task unique index. |
| `APP-QUEUE-10` | `queue.py:250-267`; after reclaim | Mark the matching unfinished `fetch_run` abandoned, derive duration and set worker attribution. | task bigint, worker text; updates `fetch_run`, joins queue; source indexes listed above. Returns scalar run ID. |
| `APP-QUEUE-11` | `queue.py:268-274`; lifecycle events | Insert one structured `serverless_execution_log` row. | nullable task bigint, run UUID, worker/event text, JSON detail; writes execution log. `serverless_execution_log_task/run/event` are available, depending on lookup. |
| `APP-QUEUE-12` | `queue.py:275-281`; one pending refresh task | Insert a pending refresh task and return ID. | source UUID, run UUID, JSON payload; writes queue. `serverless_task_one_live_per_source`. |
| `APP-STRATEGY-01` | `src/jobindex/cloud/strategy_worker.py:51-73`, `_fence`; before publish/record | Read wall-clock and lock ownership rows only when queue/source/platform/run and worker/token/lease/heartbeat all still match. | task/source/run/token/worker IDs and TTL; reads/locks queue/source/platform/fetch_run; PKs and `fetch_run_source_time` are relevant. `.scalar()`, raises `LostClaim` if no datetime. |
| `APP-STRATEGY-02` | same file `:77-87`; start a bounded transaction | Three transaction settings: `SET LOCAL lock_timeout='500ms'`, `statement_timeout='2500ms'`, and `idle_in_transaction_session_timeout='8s'`. | No parameters/tables/indexes; transaction-local configuration only. |
| `APP-STRATEGY-03` | same file `:104-118`; stale strategy recovery | Clear a platform strategy lease by token and source's platform, then requeue the abandoned task only if its token matches and attempts remain. | token UUID, source UUID, task ID/token; updates platform/queue and reads source. No plan evidence. |
| `APP-STRATEGY-04` | same file `:141-154`; strategy reservation | Set platform strategy token, lease deadline and spacing deadline from a task/source match. | source/token UUID, TTL/spacing numeric; writes platform, reads source. No plan evidence. |
| `APP-STRATEGY-05` | same file `:220-250`; finish path | ORM selects to refresh `Source`, `Platform`, `FetchRun` by their key; three distinct mapped selects, frequency conditional on a successful finish. | source UUID, platform text, run UUID; `.scalars()`; primary keys. |
| `APP-STRATEGY-06` | same file `:312-319`; only when enforcing inventory constraints | `SET CONSTRAINTS ALL IMMEDIATE`, followed by `SET CONSTRAINTS ALL DEFERRED`. | No parameters/tables/indexes; changes constraint timing in current transaction. |
| `APP-STRATEGY-07` | same file `:381-386`; degraded successful strategy result | Update source health by source ID. | UUID; writes source; PK. |
| `APP-STRATEGY-08` | same file `:464-482`; failure recorder | Merge a JSONB failure status into source only while source claim token matches. | reason/run/source/token; text/UUID; writes source. |
| `APP-STRATEGY-09` | same file `:495-505`; failure recorder | Clear platform lease for current token and source platform. | token/source UUID; writes platform, reads source. |
| `APP-STRATEGY-10` | same file `:625-660`; operator recovery preview or reclaim | Select attempt/max-attempts for one exact expired strategy task/run. `execute=True` appends `FOR UPDATE OF q SKIP LOCKED`; false is read-only preview. | Task/source/run/fetch-run UUIDs and TTL integer; reads queue/fetch_run. `.mappings().one_or_none()`. These are two explicit lock/no-lock forms; no execution was performed. |
| `APP-MON-01` | `src/jobindex/api/monitoring.py:170-233`, source-health endpoint; per request | Read each source/platform with latest fetch run (LATERAL), latest queue state and active/claimed flags. | strategy and synthetic lease TTL integers; reads source/platform/fetch_run/queue. Candidate indexes: `fetch_run_source_time`, queue/source state and heartbeat access paths. Returns mappings. |
| `APP-MON-02` | `monitoring.py:635-647`; runtime snapshot | Queue count by state (`GROUP BY state`). | None; reads queue; no state index is explicitly defined. Returns mapping rows. |
| `APP-MON-03` | `monitoring.py:651-681`; runtime snapshot | Active running leases, heartbeat age and per-kind TTL, top 50. | strategy/synthetic TTL integers; reads queue; `serverless_task_pending` is state-filtered to pending, so is not a direct running-lease index. Returns mappings. |
| `APP-MON-04` | `monitoring.py:687-713`; runtime snapshot | Pending tasks awaiting retry where attempts remain, ordered by next claim, top 50. | None; reads queue; `serverless_task_pending`. |
| `APP-MON-05` | `monitoring.py:717-725`; runtime snapshot | Count exhausted failed/abandoned tasks. | None; reads queue; no matching dedicated index in migration definitions. Scalar result. |
| `APP-MON-06` | `monitoring.py:728-752`; runtime snapshot | List platform cooldowns and held leases, top 50. | None; reads platform; no matching dedicated strategy-time index is defined. Returns mappings. |
| `APP-MON-07` | `monitoring.py:755-778`; runtime snapshot | Read latest 50 execution log events. | None; reads execution log; `serverless_execution_log_task` is task-leading and does not directly cover global `created_at` order. Returns mappings. |

### Coverage, scripts, generated SQL

| ID / source | SQL and purpose | Parameters, target, frequency, evidence |
|---|---|---|
| `APP-COVER-01` / `src/jobindex/cli/coverage.py:274-304` | ORM select of source/run/live-occurrence verification evidence, joined by `fetch_run_id`, filtered to successful complete positive runs; ordered for deterministic aggregation. | No user bind values; reads source/fetch_run/job_occurrence; `fetch_run_source_time`, `fetch_run_complete_listing`, and `occurrence_fetch_run` may support portions. `result.all()`, once per DB evidence collection. No measured plan. |
| `APP-COVER-02` / `coverage.py:308-322` | ORM select of unhealthy or failed sources, ordered by platform and tenant. | Reads source; source tenant unique key; once per evidence collection. |
| `APP-SCRIPT-01` / `scripts/ingest_greenhouse_once.py:72-90` | Optional `SET TRANSACTION READ ONLY`; ORM selection of the exact disabled candidate source, optionally `FOR UPDATE SKIP LOCKED` for commit mode. | Fixed configured source/platform/board, health/backoff predicates; source PK/tenant uniqueness. Read-only dry-run is default. No invocation made for this inventory. |
| `APP-BENCH-01` / `scripts/benchmark/generate_dataset.py:319-379, 550-575, 1074-1111` | Disposable benchmark setup/admin SQL: conditional role creation; REVOKE/GRANT/ALTER ROLE; guarded count checks; source insert; `COPY`/batched generation; cluster assignment update; eligibility reconciliation; ANALYZE. | asyncpg `$n` parameters (IDs, platform keys, allowlisted prefixes); target must be an explicitly disposable DB per script guards. `ANALYZE` is not run here. This source is not authorization to execute those statements. |
| `APP-BENCH-02` / `scripts/benchmark/profile_search.py:47,139-142` | Restricted-role identity check, read-only transaction, then `EXPLAIN (ANALYZE, BUFFERS)` for SELECT statements captured by SQLAlchemy `before/after_cursor_execute` during API workload requests. | Actual statement/parameter tuples are captured in-process; only executed against restricted loopback smoke DB when script guards pass. No profiler was run. |
| `APP-DIAG-01` / `scripts/benchmark/run_benchmark.py:1124-1180` | Profile collection via `SHOW server_version`, `SHOW` selected settings, `pg_total_relation_size($1::regclass)`, `pg_indexes` size query, plus three static representative EXPLAIN SELECTs (newest, company, salary). | asyncpg parameters for regclass/index values and query filters. Records errors into report; no observed measurements from this task. |
| `APP-TEST-*` / tests | Test SQL and ORM statements are source-level test operations, not production workload. Static-literal files: `tests/benchmarks/{figma_persistence,test_benchmark_offline}.py`; `tests/cli/{test_coverage,test_ingest_greenhouse_once}.py`; `tests/cloud/test_runtime_snapshot_timing.py`; `tests/connectors/{test_capture_replay,test_context,test_errors,test_greenhouse_ingestion_validation,test_logging,test_registry}.py`; `tests/db/{conftest,test_api_routes,test_benchmark_generator,test_cloud_queue,test_coverage_sync,test_diagnostics,test_greenhouse_ingestion,test_invariants,test_monitoring,test_search,test_strategy_worker}.py`. Generated ORM/query tests also include `tests/db/{test_greenhouse_once,test_greenhouse_sources,test_platform_seed}.py`, `tests/cloud/{test_worker,test_runtime_latency}.py`, `tests/connectors/test_greenhouse.py`, and `tests/test_schema_parity.py`. | Static census: 96 distinct normalized SQL-like literals in 123 occurrences. Tests exercise direct fixture SQL, ORM statements, trigger/concurrency behavior and fake DB execution. This inventory does not treat every assertion as a production query, nor infer that tests ran. Exact test intent is at the cited source; no database tests were run for this documentation-only task. |

## Schema, migrations, triggers and seed/admin operations

Migration statements are a separate category from application query templates. Counts below cover each upgrade and downgrade SQL operation from the Alembic source, including pending, uncommitted `0008_optimize_liveness_triggers.py`; they do not imply any revision has been applied. Lines cite complete source arrays/functions, which hold the complete DDL text.

| Revision / permanent IDs | Source and operation counts | Objects / purpose / retrieval |
|---|---|---|
| `MIG-0001-UP` / `MIG-0001-DOWN` | `migrations/versions/0001_baseline.py:30-405` / `:407-436`; **51 upgrade, 26 downgrade** entries | Extensions, enums, seven baseline tables, constraints/indexes, immutability/liveness/canonical triggers, closure-candidate view, reverse DDL. SQL runs once per migration revision through Alembic; no result rows. Index definitions in this revision are authoritative for initial layout. |
| `MIG-0002-UP` / `MIG-0002-DOWN` | `0002_seed_platforms.py:30-72`; **1 insert template + 1 delete template** | Batch seed of `platform` from `docs/platforms.md`, `ON CONFLICT (key) DO NOTHING`; downgrade deletes those keys. Parameters are platform fields / text array. No database was accessed. |
| `MIG-0003-UP` / `MIG-0003-DOWN` | `0003_occurrence_fetch_run.py:22-33`; **2 + 2** | Add/drop `job_occurrence.fetch_run_id` FK and partial index `occurrence_fetch_run`. |
| `MIG-0004-UP` / `MIG-0004-DOWN` | `0004_serverless_execution.py:26-160`; **12 + 12** | Queue enum/table/indexes, source claim token, execution log/indexes, dispatcher PL/pgSQL function and reverse DDL. Dispatcher selects due sources and inserts up to `batch_limit` tasks; parameter is function argument `int`, default 25. |
| `MIG-0005-UP` / `MIG-0005-DOWN` | `0005_fetch_run_attempt.py:9-28`; **4 + 3** | Add attempt counter/check, queue-attempt uniqueness and restore original uniqueness on downgrade. |
| `MIG-0006-UP` / `MIG-0006-DOWN` | `0006_greenhouse_ingestion.py:9-22`; **2 + 2** | Add/drop raw occurrence payload and fetch-run ingestion counters. |
| `MIG-0007-UP` / `MIG-0007-DOWN` | `0007_strategy_coordination.py:9-27`; **2 + 2** | Add/drop platform strategy token/lease/schedule/cooldown and source strategy checkpoint/status. |
| `MIG-0008-UP` / `MIG-0008-DOWN` | `0008_optimize_liveness_triggers.py:29-228`; **8 + 8** | Pending revision replaces global-scan liveness function with affected-job validation, row-locks affected parents, adds `DELETE` coverage and restores the former function/triggers on downgrade. Function and trigger definitions are part of the migration SQL. Uses the existing `job_open_liveness` partial index; exact performance benefit is a source rationale, not measured evidence. |
| `MIG-0009-UP` / `MIG-0009-DOWN` | `migrations/versions/0009_dispatcher_insert_conflict.py:24-116`; **1 + 1** | Upgrade replaces `dispatch_serverless_tasks(int)` with `GET DIAGNOSTICS ROW_COUNT` and live-task conflict handling. Downgrade restores the historical 0004 function shape. Pending and unapplied; live PostgreSQL behavior is not measured here. |
| `MIG-0011-UP` / `MIG-0011-DOWN` | `migrations/versions/0011_parent_live_occurrence_counter.py:29-226`; **5 + 4** | Adds parent-row `job.live_occurrence_count` counter (backfilled from live occurrences) and replaces the 0008 trigger functions with counter-maintaining versions that lock parent job rows (`FOR UPDATE`) before validating. Locking reads fetch the latest committed counter under REPEATABLE READ, preventing stale-snapshot write skew where an open job loses its final live occurrence (P12). Downgrade restores the 0008 trigger functions and drops the counter column. Pending and unapplied; live PostgreSQL behavior is not measured here. |

The 0008 row-level deferred constraint trigger's SQL behavior is sourced at `0008_optimize_liveness_triggers.py:50-179`; its function performs a query over `job` and `job_occurrence`, locks parent job rows with `FOR UPDATE`, and calls the indexed affected-ID check. The downgrade SQL is at `:188-228`. This migration is uncommitted at the inventory snapshot and must be treated as pending.

## Scheduled and manually run SQL

`supabase/cron.sql` is an operator-applied configuration file, not application runtime SQL. Its two active `cron.schedule` statements (lines 30-54) schedule:

```sql
SELECT cron.schedule(
  'jobindex-dispatch-serverless-tasks',
  '* * * * *',
  'SELECT dispatch_serverless_tasks(25);'
);
```

```sql
SELECT cron.schedule(
  'jobindex-trigger-vercel-worker',
  '* * * * *',
  $$
  SELECT net.http_post(
    'https://<vercel-project>.vercel.app/api/extract',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'Authorization', 'Bearer ' || current_setting('jobindex.cron_secret', true)
    ),
    body := '{"batch_size": 5}'::jsonb
  )
  WHERE EXISTS (
    SELECT 1
    FROM serverless_task_queue q
    WHERE (q.state = 'pending' AND q.next_claim_at <= clock_timestamp())
       OR (q.state = 'running'
           AND (q.heartbeat_at IS NULL
                OR q.heartbeat_at < clock_timestamp() - interval '15 minutes'))
  );
  $$
);
```

These are administrator-supplied statements with no bind parameters; the second contains a nested scheduled SELECT, uses `pg_net`, and has a placeholder endpoint. The exact secret setup examples (`ALTER DATABASE ... SET jobindex.cron_secret` and `SELECT pg_reload_conf()`) and `cron.job` / `cron.unschedule` examples are comments in that same file (lines 19-24, 57-59), not active statements. Do not run any of them based on this documentation.

Design SQL fragments in `docs/adr/0003-scheduling-and-queue.md` and `docs/adr/0004-search.md` are design/reference text, not additional executions. Migration source—not the older design snippets—is the authority for deployed schema objects.

## Evidence, indexes and limitations

* **Index cross-reference:** exact existing index definitions are in `migrations/versions/0001_baseline.py`, `0003_occurrence_fetch_run.py`, and `0004_serverless_execution.py`, with ORM declarations in `src/jobindex/db/models.py`. The inventory only names indexes whose columns/predicates are relevant; it does not claim the planner chooses them.
* **Performance evidence:** no `EXPLAIN`, live timing, row count, or plan was collected during this task. `docs/adr/0004-search.md`, `docs/benchmark/MEASUREMENT_METHODOLOGY.md`, `scripts/benchmark/profile_search.py`, and `scripts/benchmark/run_benchmark.py` specify measurement mechanisms/targets. Targets and source comments are not measurements. No measured values are copied into this inventory.
* **Problem IDs:** source comments identify liveness concurrency issue `P12`; other source statements do not consistently carry stable problem/issue IDs. No IDs are inferred.
* **Static-resolution limits:** the six finite branch shapes above do not bound SQLAlchemy statements that vary with optional filters, authorization allowlists, cursor position, `IN` list length, projections and ORM dirty fields. Those combinations cannot be enumerated as a finite runtime-variant count from source. Driver-side prepared SQL, actual bind values, triggers fired by a particular transaction, server plans and live frequencies cannot be established from static source. The test census similarly does not imply a particular test ran.
* **Frequency:** “per request”, “per batch”, “per run”, or “migration once” describes the call site and control flow, not observed production frequency.

## Completeness checks

1. Source census covered Python under `src`, `migrations`, `scripts`, `tools`, and `tests`; SQL under `supabase`; relevant SQL-bearing Markdown under `docs`; and the public API/database entry points. `api/extract.py` delegates to worker code and contains no direct SQL literal.
2. The pre-0009 AST literal census counted 349 SQL-like string occurrences and 297 globally distinct whitespace-normalized literals across `src` (48), `migrations` (132), `scripts` (31), `tools` (3), and `tests` (96). The per-directory counts sum to 310 because 13 literals occur in more than one directory. Migration 0009 adds 2 SQL function literals and 2 operation entries, yielding a reconciled source snapshot of 351 occurrences and 299 globally distinct literals when directory overlap and the 0009 upgrade/downgrade strings are included. Dynamic strings and ORM-generated SQL are explicitly excluded.
3. Migration operation totals were checked against declared upgrade/downgrade lists and direct execution statements for all eight revisions. Pending 0008 was included.
4. Representative search and source-registration SQLAlchemy statements were compiled locally with `sqlalchemy.dialects.postgresql.dialect()`. This did not connect to a database.
5. These counts do not claim that every literal is executed, every runtime variant is enumerated, or every test-only expression is a production query. Re-run the census after SQL source changes and update the inventory when a query family, migration, or schedule changes.

## Remaining unresolved dynamic statements

The following runtime statements remain unresolved as finite complete SQL rather than invented templates:

* Arbitrary combinations of search filter expressions and arbitrary `IN` allowlist lengths remain dynamic; the five complete compilations and the shared filter catalog are representative only.
* SQLAlchemy dirty-row flushes for `job`, `job_occurrence`, `fetch_run`, `change_event`, and source/platform/queue mappings are emitted from ORM state, so exact insert/update column lists and values cannot be enumerated without an executed unit of work.
* asyncpg benchmark and diagnostic bind values are caller-dependent even when the static SQL shape is known; no live row values or DBAPI packets were captured.
* Production trigger side effects depend on the exact migration revision applied and on the rows changed in a transaction; static definitions are complete, but runtime trigger statements are not separately captured.
* Test-generated SQL depends on fixture state and test parameters; test-only literals are preserved in the static catalog and are not inferred as production executions.

No database was queried to resolve these items, and no measured plans, timings, captured parameters, or wire SQL have been invented.

## Change history

| Date | Change | Reason |
|---|---|---|
| 2026-11-29 | Created source inventory, added migration 0008 as pending, documented static census and compile/evidence limits. | Make SQL sources discoverable without running or changing database code. |
| 2026-11-29 | S1 CI now grants `search_tsv_approved` to `search_reader` and verifies generated-vector equivalence, update behavior, and denial of `search_tsv`/`description_text`/`description_html`; migration 0010 added as pending. | Align CI role provisioning with migration 0010's approved-field-only search vector; add regression coverage for generated column semantics. |
| 2026-12-01 | Added migration 0011 (`live_occurrence_count` counter), 0012 (`job_occurrence_job` + `job_cluster_members`), 0013 (`occurrence_source_live_order`), 0014 (`job_keyword_location_trgm`, `job_keyword_company_trgm`) to reconciliation table and operation counts. | S4-D repair Stages B–H: reconciliation rewrite (P40), visibility split (P07/P11/P44), hydration indexes (P07/P43/P45), source directory LATERAL index (P46), keyword trigram indexes (P23/P24/P30/P32). |

## Verbatim SQL-like source literal catalog
The entries below supply the literal SQL text for the static census above. Each record has a permanent `RAW-SQL-NNN` ID; existing `APP-*` and `MIG-*` query-family IDs are unchanged. SQL text is preserved from the first source occurrence (outer whitespace trimmed); duplicate literals share an entry and list every discovered source location. `Static literal` means source text, not proof of execution. This catalog does not expand ORM expressions or runtime string concatenation. Named/positional markers are listed, but their host-language types are **unresolved unless an explicit cast appears in the SQL**; see the caller at each source location.

### `RAW-SQL-001` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:34` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE transport_class AS ENUM ('api_json', 'embedded_json', 'html', 'headless', 'board_api')
```

### `RAW-SQL-002` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:36` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE platform_class AS ENUM ('C1', 'C2', 'C3', 'C4')
```

### `RAW-SQL-003` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:37` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE coverage_state AS ENUM ('implemented', 'tested', 'verified', 'outstanding')
```

### `RAW-SQL-004` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:39` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE refresh_tier AS ENUM ('hot', 'warm', 'cool', 'dormant')
```

### `RAW-SQL-005` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:40` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE source_health AS ENUM ('healthy', 'degraded', 'open', 'half_open', 'disabled')
```

### `RAW-SQL-006` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:42` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE tenant_status AS ENUM ('candidate', 'validated', 'rejected')
```

### `RAW-SQL-007` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:43` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE job_status AS ENUM ('open', 'stale', 'closed', 'unverified')
```

### `RAW-SQL-008` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:44` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE remote_status AS ENUM ('remote', 'hybrid', 'onsite', 'unknown')
```

### `RAW-SQL-009` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:45` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE employment_type AS ENUM ('full_time', 'part_time', 'contract', 'temporary', 'internship', 'volunteer', 'per_diem', 'unknown')
```

### `RAW-SQL-010` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:48` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE salary_period AS ENUM ('year', 'month', 'week', 'day', 'hour', 'unknown')
```

### `RAW-SQL-011` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:50` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE fetch_outcome AS ENUM ('success', 'partial', 'failure', 'abandoned')
```

### `RAW-SQL-012` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:51` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE error_class AS ENUM ('none', 'transient', 'permanent', 'rate_limited', 'blocked', 'not_found', 'parse')
```

### `RAW-SQL-013` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:53` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE verification_status AS ENUM ('ok', 'not_found', 'error')
```

### `RAW-SQL-014` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:54` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE closure_evidence AS ENUM ('http_404', 'http_410', 'payload_marker', 'absent_from_full_listing', 'manual')
```

### `RAW-SQL-015` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:62` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE platform (
      key             text PRIMARY KEY,
      display_name    text NOT NULL,
      family          text NOT NULL,
      class           platform_class NOT NULL,
      wave            text NOT NULL,
      transport       transport_class,
      auth_kind       text NOT NULL DEFAULT 'none',
      coverage_state  coverage_state NOT NULL DEFAULT 'outstanding',
      coverage_reason text,
      notes           text,
      CONSTRAINT platform_family_known CHECK (family IN ('ats', 'board')),
      CONSTRAINT outstanding_requires_reason
        CHECK (coverage_state <> 'outstanding' OR coverage_reason IS NOT NULL)
    )
```

### `RAW-SQL-016` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:85` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE source (
      id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      platform_key          text NOT NULL REFERENCES platform(key) ON DELETE RESTRICT,
      tenant_key            text NOT NULL,
      display_name          text,
      entry_url             text NOT NULL,
      discovery_url         text,
      discovered_via        text NOT NULL DEFAULT 'manual',
      tenant_status         tenant_status NOT NULL DEFAULT 'candidate',
      transport_class       transport_class NOT NULL,
      connector             text NOT NULL,
      refresh_tier          refresh_tier NOT NULL DEFAULT 'warm',
      health                source_health NOT NULL DEFAULT 'healthy',
      consecutive_failures  int NOT NULL DEFAULT 0,
      expected_min_jobs     int NOT NULL DEFAULT 1,
      last_success_at       timestamptz,
      last_attempt_at       timestamptz,
      next_due_at           timestamptz NOT NULL DEFAULT now(),
      backoff_until         timestamptz,
      robots_note           text,
      tos_note              text,
      rate_limit_rps        numeric(6,3) NOT NULL DEFAULT 0.5,
      max_concurrency       int NOT NULL DEFAULT 1,
      enabled               boolean NOT NULL DEFAULT true,
      config                jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at            timestamptz NOT NULL DEFAULT now(),
      updated_at            timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT source_tenant UNIQUE (platform_key, tenant_key),
      CONSTRAINT config_no_secrets
        CHECK (NOT (config ?| ARRAY['token','password','secret','api_key','authorization']))
    )
```

### `RAW-SQL-017` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:118` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX source_due ON source (next_due_at) WHERE enabled
```

### `RAW-SQL-018` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:125` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE job (
      id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      origin_source_id      uuid NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
      origin_external_id    text NOT NULL,
      title                 text NOT NULL,
      company               text NOT NULL,
      company_normalized    text NOT NULL,

      description_html      text NOT NULL DEFAULT '',
      description_text      text NOT NULL DEFAULT '',
      content_hash          bytea NOT NULL,
      city_raw              text,
      region_raw            text,
      country_code          text,
      location_raw          text,
      remote_status         remote_status NOT NULL DEFAULT 'unknown',
      employment_type       employment_type NOT NULL DEFAULT 'unknown',
      salary_min            numeric(12,2),
      salary_max            numeric(12,2),
      salary_currency       text,
      salary_period         salary_period NOT NULL DEFAULT 'unknown',
      salary_is_estimated   boolean NOT NULL DEFAULT false,
      posted_at             timestamptz,
      first_seen_at         timestamptz NOT NULL DEFAULT now(),
      last_checked_at       timestamptz,
      last_changed_at       timestamptz,
      status                job_status NOT NULL DEFAULT 'unverified',
      stale_since_at        timestamptz,
      closure_evidence_kind closure_evidence,
      closure_evidence_at   timestamptz,
      cluster_id            uuid,
      is_canonical          boolean NOT NULL DEFAULT true,
      merged_into_job_id    uuid REFERENCES job(id) ON DELETE SET NULL,
      sort_at               timestamptz GENERATED ALWAYS AS
                              (coalesce(posted_at, first_seen_at)) STORED NOT NULL,
      search_tsv            tsvector GENERATED ALWAYS AS (
                              to_tsvector('english',
                                coalesce(title, '') || ' ' || coalesce(company, '') || ' ' ||
                                coalesce(city_raw, '') || ' ' || coalesce(region_raw, '') || ' ' ||
                                coalesce(description_text, ''))
                            ) STORED,
      search_tsv_approved   tsvector GENERATED ALWAYS AS (
                              to_tsvector('english',
                                coalesce(title, '') || ' ' || coalesce(company, '') || ' ' ||
                                coalesce(company_normalized, '') || ' ' || coalesce(city_raw, '') || ' ' ||
                                coalesce(region_raw, '') || ' ' || coalesce(country_code, '') || ' ' ||
                                coalesce(location_raw, ''))
                            ) STORED,
      live_occurrence_count integer NOT NULL DEFAULT 0,
      created_at            timestamptz NOT NULL DEFAULT now(),
      updated_at            timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT job_origin_identity UNIQUE (origin_source_id, origin_external_id),
      CONSTRAINT salary_range_valid
        CHECK (salary_min IS NULL OR salary_max IS NULL OR salary_min <= salary_max),
      CONSTRAINT salary_currency_required
        CHECK ((salary_min IS NULL AND salary_max IS NULL) OR salary_currency IS NOT NULL),
      CONSTRAINT salary_currency_iso4217
        CHECK (salary_currency IS NULL OR salary_currency ~ '^[A-Z]{3}$'),
      CONSTRAINT country_code_iso2
        CHECK (country_code IS NULL OR country_code ~ '^[A-Z]{2}$'),
      CONSTRAINT closed_requires_evidence
        CHECK (status <> 'closed'
               OR (closure_evidence_kind IS NOT NULL AND closure_evidence_at IS NOT NULL)),
      CONSTRAINT open_forbids_evidence
        CHECK (status <> 'open'
               OR (closure_evidence_kind IS NULL AND stale_since_at IS NULL)),
      CONSTRAINT stale_requires_since
        CHECK (status <> 'stale' OR stale_since_at IS NOT NULL),
      CONSTRAINT merged_requires_cluster
        CHECK (merged_into_job_id IS NULL OR cluster_id IS NOT NULL),
      CONSTRAINT canonical_cannot_be_merged
        CHECK (NOT (is_canonical AND merged_into_job_id IS NOT NULL))
    )
```

### `RAW-SQL-019` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:198` ((module scope))
**Bind markers:** none

```sql
CREATE UNIQUE INDEX job_one_canonical_per_cluster ON job (cluster_id) WHERE is_canonical AND cluster_id IS NOT NULL
```

### `RAW-SQL-020` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:200` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_open_liveness ON job (id) WHERE status = 'open'
```

### `RAW-SQL-021` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:202` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_search_tsv_gin ON job USING gin (search_tsv)
```

### `RAW-SQL-022` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:203` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_company_trgm ON job USING gin (company_normalized gin_trgm_ops)
```

### `RAW-SQL-023` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:204` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_location_trgm ON job USING gin ((coalesce(city_raw,'') || ' ' || coalesce(region_raw,'')) gin_trgm_ops)
```

### `RAW-SQL-024` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:206` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_status_sort ON job (status, sort_at DESC, id DESC)
```

### `RAW-SQL-025` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:207` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_sort ON job (sort_at DESC, id DESC) WHERE is_canonical
```

### `RAW-SQL-026` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:208` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_remote_type ON job (remote_status, employment_type) WHERE status = 'open'
```

### `RAW-SQL-027` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:209` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX job_salary_floor ON job (salary_min) WHERE salary_min IS NOT NULL
```

### `RAW-SQL-028` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:213` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE job_cluster (
      id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      canonical_job_id uuid NOT NULL UNIQUE REFERENCES job(id),
      dedup_version    text NOT NULL,
      created_at       timestamptz NOT NULL DEFAULT now(),
      updated_at       timestamptz NOT NULL DEFAULT now()
    )
```

### `RAW-SQL-029` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:224` ((module scope))
**Bind markers:** none

```sql
ALTER TABLE job ADD CONSTRAINT job_cluster_id_fkey FOREIGN KEY (cluster_id) REFERENCES job_cluster(id) ON DELETE SET NULL
```

### `RAW-SQL-030` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:232` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE job_occurrence (
      id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      job_id                   uuid NOT NULL REFERENCES job(id) ON DELETE RESTRICT,
      source_id                uuid NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
      external_id              text NOT NULL,
      source_url               text NOT NULL,
      apply_urls               text[] NOT NULL DEFAULT '{}'::text[],
      title_as_posted          text NOT NULL,
      location_as_posted       text,
      raw_payload              jsonb,
      first_seen_at            timestamptz NOT NULL DEFAULT now(),
      last_seen_at             timestamptz NOT NULL,
      last_verified_at         timestamptz,
      last_verification_status verification_status,
      is_live                  boolean NOT NULL DEFAULT true,
      fetch_run_id             uuid REFERENCES fetch_run(id),
      CONSTRAINT occurrence_identity UNIQUE (source_id, external_id)
    )
```

### `RAW-SQL-031` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:253` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX occurrence_job_live ON job_occurrence (job_id) WHERE is_live
```

### `RAW-SQL-032` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:254` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX occurrence_source_stale ON job_occurrence (source_id, is_live, last_seen_at)
```

### `RAW-SQL-033` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:256` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX occurrence_next_check ON job_occurrence (source_id, last_seen_at)
```

### `RAW-SQL-034` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:263` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE fetch_run (
      id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      source_id        uuid NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
      queue_id         bigint UNIQUE,
      started_at       timestamptz NOT NULL DEFAULT now(),
      finished_at      timestamptz,
      outcome          fetch_outcome,
      http_status      int,
      error_class      error_class NOT NULL DEFAULT 'none',
      error_detail     text,
      jobs_found       int NOT NULL DEFAULT 0,
      jobs_new         int NOT NULL DEFAULT 0,
      jobs_updated     int NOT NULL DEFAULT 0,
      jobs_stale       int NOT NULL DEFAULT 0,
      jobs_closed      int NOT NULL DEFAULT 0,
      pages_fetched    int,
      pages_expected   int,
      listing_complete boolean NOT NULL DEFAULT false,
      duration_ms      int,
      worker_id        text
    )
```

### `RAW-SQL-035` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:286` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX fetch_run_source_time ON fetch_run (source_id, started_at DESC)
```

### `RAW-SQL-036` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:287` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX fetch_run_failures ON fetch_run (source_id, started_at DESC) WHERE outcome IN ('failure','abandoned')
```

### `RAW-SQL-037` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:289` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX fetch_run_complete_listing ON fetch_run (source_id, started_at DESC) WHERE listing_complete
```

### `RAW-SQL-038` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:297` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE change_event (
      id            bigserial PRIMARY KEY,
      job_id        uuid NOT NULL REFERENCES job(id) ON DELETE RESTRICT,
      occurrence_id uuid REFERENCES job_occurrence(id) ON DELETE RESTRICT,
      fetch_run_id  uuid REFERENCES fetch_run(id) ON DELETE RESTRICT,
      field         text NOT NULL,
      old_value     text,
      new_value     text,
      detected_at   timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT change_event_idempotent
        UNIQUE (occurrence_id, field, new_value, fetch_run_id)
    )
```

### `RAW-SQL-039` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:311` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX change_event_job_time ON change_event (job_id, detected_at DESC)
```

### `RAW-SQL-040` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:312` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX change_event_run ON change_event (fetch_run_id)
```

### `RAW-SQL-041` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:319` ((module scope))
**Bind markers:** none

```sql
CREATE FUNCTION job_first_seen_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NEW.first_seen_at <> OLD.first_seen_at THEN
        RAISE EXCEPTION 'job.first_seen_at is immutable';
      END IF;
      RETURN NEW;
    END $$
```

### `RAW-SQL-042` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:328` ((module scope))
**Bind markers:** none

```sql
CREATE TRIGGER job_first_seen_guard BEFORE UPDATE ON job FOR EACH ROW EXECUTE FUNCTION job_first_seen_immutable()
```

### `RAW-SQL-043` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:330` ((module scope)); `migrations/versions/0008_optimize_liveness_triggers.py:196` ((module scope))
**Bind markers:** none

```sql
CREATE FUNCTION assert_open_jobs_have_live_occurrence() RETURNS trigger
    LANGUAGE plpgsql AS $$
    DECLARE bad uuid;
    BEGIN
      SELECT j.id INTO bad
      FROM job j
      WHERE j.status = 'open'
        AND NOT EXISTS (SELECT 1 FROM job_occurrence o
                        WHERE o.job_id = j.id AND o.is_live)
      LIMIT 1;
      IF bad IS NOT NULL THEN
        RAISE EXCEPTION 'job % is open with zero live occurrences', bad;
      END IF;
      RETURN NULL;
    END $$
```

### `RAW-SQL-044` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:347` ((module scope)); `migrations/versions/0008_optimize_liveness_triggers.py:213` ((module scope))
**Bind markers:** none

```sql
CREATE CONSTRAINT TRIGGER occurrence_liveness_guard AFTER INSERT OR UPDATE OF is_live, job_id ON job_occurrence DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION assert_open_jobs_have_live_occurrence()
```

### `RAW-SQL-045` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:351` ((module scope)); `migrations/versions/0008_optimize_liveness_triggers.py:219` ((module scope))
**Bind markers:** none

```sql
CREATE CONSTRAINT TRIGGER job_status_liveness_guard AFTER INSERT OR UPDATE OF status ON job DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION assert_open_jobs_have_live_occurrence()
```

### `RAW-SQL-046` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:355` ((module scope))
**Bind markers:** none

```sql
CREATE FUNCTION assert_cluster_canonical() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM job
                     WHERE id = NEW.canonical_job_id
                       AND cluster_id = NEW.id
                       AND is_canonical) THEN
        RAISE EXCEPTION
          'cluster % has no canonical job (canonical_job_id=%)', NEW.id, NEW.canonical_job_id;
      END IF;
      RETURN NULL;
    END $$
```

### `RAW-SQL-047` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:368` ((module scope))
**Bind markers:** none

```sql
CREATE CONSTRAINT TRIGGER cluster_has_canonical AFTER INSERT OR UPDATE ON job_cluster DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION assert_cluster_canonical()
```

### `RAW-SQL-048` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:373` ((module scope))
**Bind markers:** none

```sql
CREATE VIEW job_closure_candidates AS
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
      )
```

### `RAW-SQL-049` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:391` ((module scope))
**Bind markers:** none

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto
```

### `RAW-SQL-050` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:392` ((module scope))
**Bind markers:** none

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm
```

### `RAW-SQL-051` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:393` ((module scope))
**Bind markers:** none

```sql
CREATE EXTENSION IF NOT EXISTS unaccent
```

### `RAW-SQL-052` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:410` ((module scope))
**Bind markers:** none

```sql
DROP VIEW IF EXISTS job_closure_candidates
```

### `RAW-SQL-053` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:411` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS change_event
```

### `RAW-SQL-054` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:412` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS fetch_run
```

### `RAW-SQL-055` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:413` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS job_occurrence
```

### `RAW-SQL-056` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:415` ((module scope))
**Bind markers:** none

```sql
ALTER TABLE IF EXISTS job DROP CONSTRAINT IF EXISTS job_cluster_id_fkey
```

### `RAW-SQL-057` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:416` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS job_cluster
```

### `RAW-SQL-058` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:417` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS job
```

### `RAW-SQL-059` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:418` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS source
```

### `RAW-SQL-060` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:419` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS platform
```

### `RAW-SQL-061` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:420` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS assert_cluster_canonical()
```

### `RAW-SQL-062` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:421` ((module scope)); `migrations/versions/0008_optimize_liveness_triggers.py:166` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS assert_open_jobs_have_live_occurrence()
```

### `RAW-SQL-063` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:422` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS job_first_seen_immutable()
```

### `RAW-SQL-064` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:423` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS closure_evidence
```

### `RAW-SQL-065` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:424` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS verification_status
```

### `RAW-SQL-066` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:425` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS error_class
```

### `RAW-SQL-067` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:426` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS fetch_outcome
```

### `RAW-SQL-068` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:427` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS salary_period
```

### `RAW-SQL-069` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:428` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS employment_type
```

### `RAW-SQL-070` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:429` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS remote_status
```

### `RAW-SQL-071` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:430` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS job_status
```

### `RAW-SQL-072` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:431` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS tenant_status
```

### `RAW-SQL-073` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:432` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS source_health
```

### `RAW-SQL-074` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:433` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS refresh_tier
```

### `RAW-SQL-075` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:434` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS coverage_state
```

### `RAW-SQL-076` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:435` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS platform_class
```

### `RAW-SQL-077` ? static literal
**Source/function:** `migrations/versions/0001_baseline.py:436` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS transport_class
```

### `RAW-SQL-078` ? static literal
**Source/function:** `migrations/versions/0002_seed_platforms.py:32` ((module scope))
**Bind markers:** `auth_kind`, `class`, `coverage_reason`, `coverage_state`, `display_name`, `family`, `key`, `notes`, `wave`

```sql
INSERT INTO platform (
        key, display_name, family, class, wave, transport,
        auth_kind, coverage_state, coverage_reason, notes
    ) VALUES (
        :key, :display_name, :family, :class, :wave, NULL,
        :auth_kind, :coverage_state, :coverage_reason, :notes
    )
    ON CONFLICT (key) DO NOTHING
```

### `RAW-SQL-079` ? static literal
**Source/function:** `migrations/versions/0002_seed_platforms.py:71` (downgrade)
**Bind markers:** `keys`

```sql
DELETE FROM platform WHERE key = ANY(:keys)
```

### `RAW-SQL-080` ? static literal
**Source/function:** `migrations/versions/0003_occurrence_fetch_run.py:24` ((module scope))
**Bind markers:** none

```sql
ALTER TABLE job_occurrence ADD COLUMN fetch_run_id uuid REFERENCES fetch_run(id) ON DELETE SET NULL
```

### `RAW-SQL-081` ? static literal
**Source/function:** `migrations/versions/0003_occurrence_fetch_run.py:26` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX occurrence_fetch_run ON job_occurrence (fetch_run_id) WHERE fetch_run_id IS NOT NULL
```

### `RAW-SQL-082` ? static literal
**Source/function:** `migrations/versions/0003_occurrence_fetch_run.py:31` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS occurrence_fetch_run
```

### `RAW-SQL-083` ? static literal
**Source/function:** `migrations/versions/0003_occurrence_fetch_run.py:32` ((module scope))
**Bind markers:** none

```sql
ALTER TABLE job_occurrence DROP COLUMN IF EXISTS fetch_run_id
```

### `RAW-SQL-084` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:37` ((module scope))
**Bind markers:** none

```sql
CREATE TYPE serverless_task_state AS ENUM ('pending', 'running', 'succeeded', 'failed', 'abandoned')
```

### `RAW-SQL-085` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:42` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE serverless_task_queue (
      id                 bigserial PRIMARY KEY,
      source_id          uuid NOT NULL REFERENCES source(id) ON DELETE RESTRICT,
      run_id             uuid NOT NULL DEFAULT gen_random_uuid(),
      claim_token        uuid,                              -- unique per claim; fences mutations
      task_kind          text NOT NULL DEFAULT 'refresh',
      payload            jsonb NOT NULL DEFAULT '{}'::jsonb,
      state              serverless_task_state NOT NULL DEFAULT 'pending',
      claimed_by         text,
      claimed_at         timestamptz,
      heartbeat_at       timestamptz,
      attempts           int NOT NULL DEFAULT 0,
      max_attempts       int NOT NULL DEFAULT 3,
      next_claim_at      timestamptz NOT NULL DEFAULT now(),
      error_detail       text,
      result             jsonb,
      created_at         timestamptz NOT NULL DEFAULT now(),
      completed_at       timestamptz,
      CONSTRAINT serverless_task_source_run
        UNIQUE (source_id, run_id)
    )
```

### `RAW-SQL-086` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:65` ((module scope))
**Bind markers:** none

```sql
CREATE UNIQUE INDEX serverless_task_one_live_per_source ON serverless_task_queue (source_id) WHERE state IN ('pending', 'running')
```

### `RAW-SQL-087` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:67` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX serverless_task_pending ON serverless_task_queue (next_claim_at) WHERE state = 'pending'
```

### `RAW-SQL-088` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:69` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX serverless_task_source_state ON serverless_task_queue (source_id, state)
```

### `RAW-SQL-089` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:71` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX serverless_task_run ON serverless_task_queue (run_id)
```

### `RAW-SQL-090` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:78` ((module scope))
**Bind markers:** none

```sql
ALTER TABLE source ADD COLUMN claimed_task_token uuid
```

### `RAW-SQL-091` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:82` ((module scope))
**Bind markers:** none

```sql
CREATE TABLE serverless_execution_log (
      id        bigserial PRIMARY KEY,
      task_id   bigint REFERENCES serverless_task_queue(id) ON DELETE CASCADE,
      run_id    uuid NOT NULL,
      worker_id text NOT NULL,
      event     text NOT NULL,
      detail    jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at timestamptz NOT NULL DEFAULT now()
    )
```

### `RAW-SQL-092` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:93` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX serverless_execution_log_task ON serverless_execution_log (task_id, created_at DESC)
```

### `RAW-SQL-093` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:95` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX serverless_execution_log_run ON serverless_execution_log (run_id)
```

### `RAW-SQL-094` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:96` ((module scope))
**Bind markers:** none

```sql
CREATE INDEX serverless_execution_log_event ON serverless_execution_log (event, created_at DESC)
```

### `RAW-SQL-095` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:104` ((module scope))
**Bind markers:** none

```sql
CREATE OR REPLACE FUNCTION dispatch_serverless_tasks(batch_limit int DEFAULT 25)
    RETURNS int
    LANGUAGE plpgsql
    AS $$
    DECLARE inserted_count int;
    BEGIN
      WITH due_sources AS (
        SELECT s.id AS source_id,
               gen_random_uuid() AS run_id
        FROM source s
        WHERE s.enabled
          AND s.health <> 'open'
          AND (s.backoff_until IS NULL OR s.backoff_until <= now())
          AND s.next_due_at <= now()
          AND NOT EXISTS (
            SELECT 1 FROM serverless_task_queue q
            WHERE q.source_id = s.id
              AND q.state IN ('pending', 'running')
          )
        ORDER BY s.next_due_at ASC
        LIMIT batch_limit
      )
      INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
      SELECT d.source_id, d.run_id, 'refresh',
             jsonb_build_object('source_id', d.source_id::text, 'tenant_due', now()),
             now()
      FROM due_sources d
      RETURNING 1 INTO inserted_count;

      RETURN COALESCE(inserted_count, 0);
    END;
    $$;
```

### `RAW-SQL-096` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:149` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS dispatch_serverless_tasks(int)
```

### `RAW-SQL-097` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:150` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_execution_log_event
```

### `RAW-SQL-098` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:151` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_execution_log_run
```

### `RAW-SQL-099` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:152` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_execution_log_task
```

### `RAW-SQL-100` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:153` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_task_one_live_per_source
```

### `RAW-SQL-101` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:154` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_task_run
```

### `RAW-SQL-102` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:155` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_task_source_state
```

### `RAW-SQL-103` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:156` ((module scope))
**Bind markers:** none

```sql
DROP INDEX IF EXISTS serverless_task_pending
```

### `RAW-SQL-104` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:157` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS serverless_execution_log
```

### `RAW-SQL-105` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:158` ((module scope))
**Bind markers:** none

```sql
DROP TABLE IF EXISTS serverless_task_queue
```

### `RAW-SQL-106` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:159` ((module scope))
**Bind markers:** none

```sql
DROP TYPE IF EXISTS serverless_task_state
```

### `RAW-SQL-107` ? static literal
**Source/function:** `migrations/versions/0004_serverless_execution.py:160` ((module scope))
**Bind markers:** none

```sql
ALTER TABLE source DROP COLUMN IF EXISTS claimed_task_token
```

### `RAW-SQL-108` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:12` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run ADD COLUMN attempt integer NOT NULL DEFAULT 1
```

### `RAW-SQL-109` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:14` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run ADD CONSTRAINT ck_fetch_run_positive_attempt CHECK (attempt > 0)
```

### `RAW-SQL-110` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:17` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run ADD CONSTRAINT uq_fetch_run_queue_attempt UNIQUE (queue_id, attempt)
```

### `RAW-SQL-111` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:19` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run DROP CONSTRAINT fetch_run_queue_id_key
```

### `RAW-SQL-112` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:25` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run ADD CONSTRAINT fetch_run_queue_id_key UNIQUE (queue_id)
```

### `RAW-SQL-113` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:26` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run DROP CONSTRAINT uq_fetch_run_queue_attempt
```

### `RAW-SQL-114` ? static literal
**Source/function:** `migrations/versions/0005_fetch_run_attempt.py:27` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run DROP COLUMN attempt
```

### `RAW-SQL-115` ? static literal
**Source/function:** `migrations/versions/0006_greenhouse_ingestion.py:12` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE job_occurrence ADD COLUMN raw_payload jsonb
```

### `RAW-SQL-116` ? static literal
**Source/function:** `migrations/versions/0006_greenhouse_ingestion.py:14` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run ADD COLUMN jobs_unchanged integer NOT NULL DEFAULT 0, ADD COLUMN jobs_rejected integer NOT NULL DEFAULT 0
```

### `RAW-SQL-117` ? static literal
**Source/function:** `migrations/versions/0006_greenhouse_ingestion.py:20` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE fetch_run DROP COLUMN jobs_rejected, DROP COLUMN jobs_unchanged
```

### `RAW-SQL-118` ? static literal
**Source/function:** `migrations/versions/0006_greenhouse_ingestion.py:21` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE job_occurrence DROP COLUMN raw_payload
```

### `RAW-SQL-119` ? static literal
**Source/function:** `migrations/versions/0007_strategy_coordination.py:12` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE platform
        ADD COLUMN strategy_token uuid,
        ADD COLUMN strategy_lease_until timestamptz,
        ADD COLUMN strategy_next_at timestamptz,
        ADD COLUMN strategy_cooldown_until timestamptz,
        ADD CONSTRAINT ck_platform_strategy_lease_pair CHECK
            ((strategy_token IS NULL) = (strategy_lease_until IS NULL))
```

### `RAW-SQL-120` ? static literal
**Source/function:** `migrations/versions/0007_strategy_coordination.py:19` (upgrade)
**Bind markers:** none

```sql
ALTER TABLE source ADD COLUMN strategy_checkpoint bytea,
        ADD COLUMN strategy_status jsonb
```

### `RAW-SQL-121` ? static literal
**Source/function:** `migrations/versions/0007_strategy_coordination.py:24` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE source DROP COLUMN strategy_checkpoint, DROP COLUMN strategy_status
```

### `RAW-SQL-122` ? static literal
**Source/function:** `migrations/versions/0007_strategy_coordination.py:25` (downgrade)
**Bind markers:** none

```sql
ALTER TABLE platform DROP COLUMN strategy_token, DROP COLUMN strategy_lease_until,
        DROP COLUMN strategy_next_at, DROP COLUMN strategy_cooldown_until
```

### `RAW-SQL-123` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:49` ((module scope))
**Bind markers:** none

```sql
CREATE OR REPLACE FUNCTION assert_open_jobs_have_live_occurrence_optimized(
    p_job_ids uuid[]
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    bad_job uuid;
BEGIN
    IF p_job_ids IS NULL OR array_length(p_job_ids, 1) = 0 THEN
        RETURN;
    END IF;

    -- Check only the affected jobs that are open and have no live occurrences.
    -- The partial index job_open_liveness (WHERE status = 'open') makes this
    -- an indexed lookup per job_id instead of a full table scan.
    SELECT j.id INTO bad_job
    FROM job j
    WHERE j.id = ANY(p_job_ids)
      AND j.status = 'open'
      AND NOT EXISTS (
          SELECT 1 FROM job_occurrence o
          WHERE o.job_id = j.id AND o.is_live
      )
    LIMIT 1;

    IF bad_job IS NOT NULL THEN
        RAISE EXCEPTION 'job % is open with zero live occurrences', bad_job;
    END IF;
END $$;
```

### `RAW-SQL-124` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:87` ((module scope))
**Bind markers:** none

```sql
CREATE OR REPLACE FUNCTION job_occurrence_liveness_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    first_job uuid;
    second_job uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        first_job := OLD.job_id;
        second_job := NULL;
    ELSIF TG_OP = 'INSERT' THEN
        first_job := NEW.job_id;
        second_job := NULL;
    ELSIF NEW.job_id <> OLD.job_id THEN
        -- Occurrence reassignment: lock both parent jobs in consistent order.
        IF OLD.job_id < NEW.job_id THEN
            first_job := OLD.job_id;
            second_job := NEW.job_id;
        ELSE
            first_job := NEW.job_id;
            second_job := OLD.job_id;
        END IF;
    ELSE
        first_job := NEW.job_id;
        second_job := NULL;
    END IF;

    -- Serialize conflicting liveness mutations for the same job (P12).
    -- SELECT ... FOR UPDATE waits for concurrent transactions to commit,
    -- then re-reads with committed state visible under READ COMMITTED.
    IF second_job IS NULL THEN
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
    ELSE
        PERFORM id FROM job WHERE id = first_job FOR UPDATE;
        PERFORM id FROM job WHERE id = second_job FOR UPDATE;
    END IF;

    -- Validate only the affected jobs that are open with zero live occurrences.
    IF second_job IS NULL THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[first_job]);
    ELSE
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[first_job, second_job]);
    END IF;
    RETURN NULL;
END $$;
```

### `RAW-SQL-125` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:140` ((module scope))
**Bind markers:** none

```sql
CREATE OR REPLACE FUNCTION job_status_liveness_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    -- Validate only this job if it's becoming open
    IF NEW.status = 'open' THEN
        PERFORM assert_open_jobs_have_live_occurrence_optimized(ARRAY[NEW.id]);
    END IF;
    RETURN NEW;
END $$;
```

### `RAW-SQL-126` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:163` ((module scope)); `migrations/versions/0008_optimize_liveness_triggers.py:189` ((module scope))
**Bind markers:** none

```sql
DROP TRIGGER IF EXISTS occurrence_liveness_guard ON job_occurrence
```

### `RAW-SQL-127` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:164` ((module scope)); `migrations/versions/0008_optimize_liveness_triggers.py:190` ((module scope))
**Bind markers:** none

```sql
DROP TRIGGER IF EXISTS job_status_liveness_guard ON job
```

### `RAW-SQL-128` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:170` ((module scope))
**Bind markers:** none

```sql
CREATE CONSTRAINT TRIGGER occurrence_liveness_guard
    AFTER INSERT OR UPDATE OF is_live, job_id OR DELETE ON job_occurrence
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION job_occurrence_liveness_trigger()
```

### `RAW-SQL-129` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:176` ((module scope))
**Bind markers:** none

```sql
CREATE CONSTRAINT TRIGGER job_status_liveness_guard
    AFTER INSERT OR UPDATE OF status ON job
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION job_status_liveness_trigger()
```

### `RAW-SQL-130` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:192` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS job_occurrence_liveness_trigger()
```

### `RAW-SQL-131` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:193` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS job_status_liveness_trigger()
```

### `RAW-SQL-132` ? static literal
**Source/function:** `migrations/versions/0008_optimize_liveness_triggers.py:194` ((module scope))
**Bind markers:** none

```sql
DROP FUNCTION IF EXISTS assert_open_jobs_have_live_occurrence_optimized(uuid[])
```

### `RAW-SQL-133` ? static literal
**Source/function:** `scripts/benchmark/benchmark_app.py:58` (create_benchmark_app)
**Bind markers:** none

```sql
Create the benchmark API app with the approved publication policy override
    and a benchmark-only rate limiter.
```

### `RAW-SQL-134` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:319` (provision_search_reader)
**Bind markers:** none

```sql
Create the least-privilege search_reader role with column-restricted grants.

    Mirrors the CI "Create least-privilege search role for tests" step. Idempotent.
```

### `RAW-SQL-135` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:324` (provision_search_reader)
**Bind markers:** none

```sql
DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
                CREATE ROLE search_reader LOGIN PASSWORD 'search_reader';
            END IF;
        END
        $$;
```

### `RAW-SQL-136` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:334` (provision_search_reader)
**Bind markers:** none

```sql
REVOKE ALL ON SCHEMA public FROM search_reader
```

### `RAW-SQL-137` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:335` (provision_search_reader)
**Bind markers:** none

```sql
GRANT USAGE ON SCHEMA public TO search_reader
```

### `RAW-SQL-138` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:337` (provision_search_reader)
**Bind markers:** none

```sql
GRANT SELECT (key, display_name) ON platform TO search_reader
```

### `RAW-SQL-139` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:340` (provision_search_reader)
**Bind markers:** none

```sql
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON source TO search_reader
```

### `RAW-SQL-140` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:344` (provision_search_reader)
**Bind markers:** none

```sql
GRANT SELECT (
            id, title, company, company_normalized, city_raw, region_raw,
            country_code, location_raw, remote_status, employment_type,
            salary_min, salary_max, salary_currency, salary_period,
            salary_is_estimated, posted_at, first_seen_at, sort_at,
            origin_source_id, cluster_id, is_canonical, status
        ) ON job TO search_reader
```

### `RAW-SQL-141` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:355` (provision_search_reader)
**Bind markers:** none

```sql
GRANT SELECT (
            id, job_id, source_id, source_url, apply_urls, apply_url,
            title_as_posted, location_as_posted, first_seen_at, last_seen_at,
            is_live
        ) ON job_occurrence TO search_reader
```

### `RAW-SQL-142` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:364` (provision_search_reader)
**Bind markers:** none

```sql
ALTER ROLE search_reader SET statement_timeout = '10s'
```

### `RAW-SQL-143` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:365` (provision_search_reader)
**Bind markers:** none

```sql
ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s'
```

### `RAW-SQL-144` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:379` (ensure_source)
**Bind markers:** `1`, `2`, `3`, `4`, `5`

```sql
INSERT INTO source (
            id, platform_key, tenant_key, display_name, entry_url,
            transport_class, connector, tenant_status, health,
            refresh_tier, rate_limit_rps, max_concurrency, enabled, config
        )
        VALUES ($1, $2, $3, $4, $5, 'api_json', $2, 'validated', 'healthy',
                'warm', 0.5, 1, true, '{}'::jsonb)
        ON CONFLICT (platform_key, tenant_key) DO NOTHING
```

### `RAW-SQL-145` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:551` (generate); `tests/benchmarks/test_benchmark_offline.py:784` (_FakeGeneratorConnection.fetchval); `tests/db/test_benchmark_generator.py:70` (test_generator_flushes_parent_jobs_before_real_occurrence_copy); `tests/db/test_benchmark_generator.py:90` (test_generator_flushes_parent_jobs_before_real_occurrence_copy); `tests/db/test_benchmark_generator.py:119` (test_reconciliation_query_uses_efficient_plan); `tests/db/test_benchmark_generator.py:196` (test_liveness_trigger_only_scans_affected_jobs); `tests/db/test_benchmark_generator.py:274` (test_reconciliation_queries_are_equivalent)
**Bind markers:** none

```sql
SELECT count(*) FROM job
```

### `RAW-SQL-146` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:564` (generate); `tests/benchmarks/test_benchmark_offline.py:786` (_FakeGeneratorConnection.fetchval)
**Bind markers:** none

```sql
SELECT count(*) FROM platform
```

### `RAW-SQL-147` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:573` (generate)
**Bind markers:** none

```sql
SELECT key FROM platform ORDER BY key
```

### `RAW-SQL-148` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:1062` (generate)
**Bind markers:** `1`, `2`, `3`

```sql
UPDATE job SET cluster_id = $2, merged_into_job_id = $3 WHERE id = $1
```

### `RAW-SQL-149` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:1075` (generate); `tests/db/test_benchmark_generator.py:327` (test_reconciliation_queries_are_equivalent)
**Bind markers:** `1`, `2`

```sql
SELECT COUNT(DISTINCT j.id)
                FROM job_occurrence o
                JOIN job j ON j.id = o.job_id
                WHERE o.is_live
                  AND o.source_id = ANY($1::uuid[])
                  AND j.status = 'open'
                  AND j.is_canonical
                  AND j.origin_source_id = ANY($1::uuid[])
                  AND EXISTS (
                      SELECT 1 FROM unnest($2::text[]) AS prefix
                      WHERE starts_with(o.apply_urls[1], prefix)
                  )
```

### `RAW-SQL-150` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:1110` (generate); `tests/benchmarks/test_benchmark_offline.py:1160` (test_generation_flushes_jobs_before_intermediate_occurrence_batches)
**Bind markers:** none

```sql
analyze
```

### `RAW-SQL-151` ? static literal
**Source/function:** `scripts/benchmark/generate_dataset.py:1111` (generate); `tests/benchmarks/test_benchmark_offline.py:798` (_FakeGeneratorConnection.execute)
**Bind markers:** none

```sql
ANALYZE job, job_occurrence, job_cluster, source
```

### `RAW-SQL-152` ? static literal
**Source/function:** `scripts/benchmark/profile_search.py:47` (main)
**Bind markers:** none

```sql
SELECT current_user
```

### `RAW-SQL-153` ? static literal
**Source/function:** `scripts/benchmark/profile_search.py:77` (profile.executed); `tests/cloud/test_runtime_snapshot_timing.py:141` (test_runtime_snapshot_fast_returns_200_and_logs_timing); `tests/cloud/test_runtime_snapshot_timing.py:253` (test_runtime_snapshot_query_error_logs_stage_and_sqlstate); `tests/cloud/test_runtime_snapshot_timing.py:309` (test_runtime_snapshot_no_sensitive_data_in_logs)
**Bind markers:** none

```sql
SELECT
```

### `RAW-SQL-154` ? static literal
**Source/function:** `scripts/benchmark/profile_search.py:139` (profile); `scripts/ingest_greenhouse_once.py:73` (run_once); `src/jobindex/db/search_session.py:90` (get_search_session); `tests/cli/test_ingest_greenhouse_once.py:84` (test_preview_is_read_only_and_uses_shared_listing_validation)
**Bind markers:** none

```sql
SET TRANSACTION READ ONLY
```

### `RAW-SQL-155` ? static literal
**Source/function:** `scripts/benchmark/profile_search.py:141` (profile)
**Bind markers:** none

```sql
EXPLAIN (ANALYZE, BUFFERS)
```

### `RAW-SQL-156` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1124` (collect_database_profile); `tests/benchmarks/test_benchmark_offline.py:725` (test_runner_native_connection_uses_converted_dsn.FakeConnection.fetchval)
**Bind markers:** none

```sql
SHOW server_version
```

### `RAW-SQL-157` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1130` (collect_database_profile)
**Bind markers:** `1`

```sql
SELECT pg_total_relation_size($1::regclass)
```

### `RAW-SQL-158` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1139` (collect_database_profile)
**Bind markers:** none

```sql
SELECT indexname, pg_relation_size(indexname::regclass) AS size
                FROM pg_indexes WHERE schemaname = 'public'
                ORDER BY tablename, indexname
```

### `RAW-SQL-159` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1153` (collect_database_profile)
**Bind markers:** none

```sql
SHOW
```

### `RAW-SQL-160` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1160` (collect_database_profile)
**Bind markers:** none

```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT id, title, company, company_normalized, sort_at FROM job WHERE status = 'open' AND is_canonical = true ORDER BY sort_at DESC, id DESC LIMIT 20
```

### `RAW-SQL-161` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1165` (collect_database_profile)
**Bind markers:** `1`

```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT j.id, j.title, j.company FROM job j WHERE j.status = 'open' AND j.is_canonical = true AND j.company_normalized = $1 ORDER BY j.sort_at DESC, j.id DESC LIMIT 20
```

### `RAW-SQL-162` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1170` (collect_database_profile)
**Bind markers:** `1`, `2`, `3`

```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT id, title, company, salary_min, salary_currency, salary_period FROM job WHERE status = 'open' AND is_canonical = true AND salary_min IS NOT NULL AND salary_is_estimated = false AND salary_currency = $1 AND salary_period = $2 AND salary_min >= $3 ORDER BY sort_at DESC, id DESC LIMIT 20
```

### `RAW-SQL-163` ? static literal
**Source/function:** `scripts/benchmark/run_benchmark.py:1227` (collect_database_profile)
**Bind markers:** none

```sql
EXPLAIN plans:
```

### `RAW-SQL-164` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:173` (_fetch_source_rows)
**Bind markers:** `lease_ttl`, `strategy_ttl`

```sql
SELECT
            s.id,
            s.platform_key,
            s.tenant_key,
            s.display_name,
            s.entry_url,
            s.enabled,
            s.health,
            s.consecutive_failures,
            s.last_success_at,
            s.last_attempt_at,
            s.next_due_at,
            s.refresh_tier,
            s.rate_limit_rps,
            s.strategy_status,
            p.strategy_cooldown_until,
            (SELECT q.state FROM serverless_task_queue q WHERE q.source_id=s.id
             ORDER BY q.created_at DESC, q.id DESC LIMIT 1) AS latest_task_state,
            p.display_name AS platform_display_name,
            p.family,
            p."class" AS platform_class,
            (
                SELECT EXISTS (
                    SELECT 1
                    FROM serverless_task_queue q
                    WHERE q.source_id = s.id
                      AND q.state = 'running'
                      AND q.heartbeat_at >= clock_timestamp() - (
                          CASE WHEN q.task_kind='strategy_refresh'
                          THEN CAST(:strategy_ttl AS int) ELSE CAST(:lease_ttl AS int) END
                          * interval '1 second')
                )
            ) AS actively_scraping,
            (
                SELECT EXISTS (
                    SELECT 1
                    FROM serverless_task_queue q
                    WHERE q.source_id = s.id AND q.state = 'running'
                )
            ) AS claimed,
            fr.outcome AS latest_outcome,
            fr.started_at AS latest_started_at,
            fr.finished_at AS latest_finished_at,
            fr.jobs_found AS latest_jobs_found,
            fr.error_class AS latest_error_class,
            fr.listing_complete AS latest_listing_complete
        FROM source s
        JOIN platform p ON p.key = s.platform_key
        LEFT JOIN LATERAL (
            SELECT fr2.outcome, fr2.started_at, fr2.finished_at,
                   fr2.jobs_found, fr2.error_class, fr2.listing_complete
            FROM fetch_run fr2
            WHERE fr2.source_id = s.id
            ORDER BY fr2.started_at DESC
            LIMIT 1
        ) fr ON TRUE
        ORDER BY s.platform_key, s.tenant_key
```

        ### `APP-MON-02`

        **Source/function:** `src/jobindex/api/monitoring.py::_runtime_snapshot`, stage `queue.depth`; per runtime diagnostics snapshot. **Parameters:** none. **Selected columns:** state and count. **WHERE:** none. **JOIN:** none. **GROUP BY/ORDER/LIMIT:** group by state, order by state, no limit. **Tables/indexes:** `serverless_task_queue`; no state-leading declared index.

        ```sql
        SELECT state, count(*) AS n
        FROM serverless_task_queue
        GROUP BY state
        ORDER BY state
        ```

        ### `APP-MON-03`

        **Source/function:** `src/jobindex/api/monitoring.py::_runtime_snapshot`, stage `queue.active_leases`; per runtime snapshot. **Parameters:** `ttl: int`, `synthetic_ttl: int`. **Selected columns:** task/source/attempt/heartbeat/age/TTL. **WHERE:** running and heartbeat within task-kind TTL. **JOIN:** none. **ORDER/LIMIT:** heartbeat descending, limit 50. **Tables/indexes:** `serverless_task_queue`; no direct running-heartbeat index declared.

        ```sql
        SELECT q.id AS task_id,
               q.source_id,
               q.attempts,
               q.max_attempts,
               q.heartbeat_at,
               extract(epoch FROM (clock_timestamp() - q.heartbeat_at)) AS heartbeat_age_seconds,
               CASE WHEN q.task_kind = 'strategy_refresh'
                    THEN CAST(:ttl AS int)
                    ELSE CAST(:synthetic_ttl AS int)
               END AS ttl_seconds
        FROM serverless_task_queue q
        WHERE q.state = 'running'
          AND q.heartbeat_at >= clock_timestamp() -
              ((CASE WHEN q.task_kind = 'strategy_refresh'
                     THEN CAST(:ttl AS int)
                     ELSE CAST(:synthetic_ttl AS int)
               END) * interval '1 second')
        ORDER BY q.heartbeat_at DESC
        LIMIT 50
        ```

        ### `APP-MON-04`

        **Source/function:** `src/jobindex/api/monitoring.py::_runtime_snapshot`, stage `queue.retry_schedule`; per snapshot. **Parameters:** none. **Selected columns:** task/source/attempt bounds/next claim and seconds until retry. **WHERE:** pending with attempts positive and below maximum. **ORDER/LIMIT:** next claim ascending, limit 50. **Tables/indexes:** `serverless_task_pending` candidate.

        ```sql
        SELECT q.id AS task_id,
               q.source_id,
               q.attempts,
               q.max_attempts,
               q.next_claim_at,
               extract(epoch FROM (q.next_claim_at - clock_timestamp())) AS seconds_until_retry
        FROM serverless_task_queue q
        WHERE q.state = 'pending'
          AND q.attempts > 0
          AND q.attempts < q.max_attempts
        ORDER BY q.next_claim_at ASC
        LIMIT 50
        ```

        ### `APP-MON-05`

        **Source/function:** `src/jobindex/api/monitoring.py::_runtime_snapshot`, stage `queue.exhausted`; per snapshot. **Parameters:** none. **Selected columns:** count. **WHERE:** failed/abandoned and attempts at or above maximum. **Indexes:** no matching dedicated queue index declared.

        ```sql
        SELECT count(*)
        FROM serverless_task_queue
        WHERE state IN ('failed', 'abandoned')
          AND attempts >= max_attempts
        ```

        ### `APP-MON-06`

        **Source/function:** `src/jobindex/api/monitoring.py::_runtime_snapshot`, stage `platform.cooldowns`; per snapshot. **Parameters:** none. **Selected columns:** platform key/cooldown/next/lease held. **WHERE:** cooldown or lease remains in future. **ORDER/LIMIT:** platform key, limit 50. **Indexes:** no dedicated strategy-time indexes declared.

        ```sql
        SELECT left(p.key, 128) AS platform_key,
               p.strategy_cooldown_until,
               p.strategy_next_at,
               COALESCE(p.strategy_lease_until > now(), false) AS lease_held
        FROM platform p
        WHERE p.strategy_cooldown_until > now()
           OR p.strategy_lease_until > now()
        ORDER BY p.key
        LIMIT 50
        ```

        ### `APP-MON-07`

        **Source/function:** `src/jobindex/api/monitoring.py::_runtime_snapshot`, stage `log.tail`; per snapshot. **Parameters:** none. **Selected columns:** task/run/time and normalized event. **WHERE:** none. **ORDER/LIMIT:** created-at descending, limit 50. **Tables/indexes:** `serverless_execution_log`; task-leading declared index does not cover global created-at tail.

        ```sql
        SELECT task_id,
               run_id,
               created_at,
               CASE
                   WHEN event IN ('claimed','succeeded','failed','abandoned','retried','exhausted')
                   THEN event
                   ELSE 'other'
               END AS event
        FROM serverless_execution_log
        ORDER BY created_at DESC
        LIMIT 50
        ```

        ## Migration and static-literal completeness index

        The executable SQL for each migration revision is complete in the permanent `RAW-SQL-NNN` entries; those entries contain upgrade/downgrade DDL, trigger functions, constraints, indexes, role/admin and seed statements, including pending 0008. The mapping below preserves the `MIG-*` IDs and the exact source ranges:

        | Permanent MIG ID | Exact source | Complete SQL location |
        |---|---|---|
        | `MIG-0001-UP` / `MIG-0001-DOWN` | `migrations/versions/0001_baseline.py:30-436` | `RAW-SQL-001` through `RAW-SQL-077`, plus `RAW-SQL-043` through `RAW-SQL-048` trigger/view/function entries; 51 upgrade and 26 downgrade operations |
        | `MIG-0002-UP` / `MIG-0002-DOWN` | `migrations/versions/0002_seed_platforms.py:30-72` | `RAW-SQL-078` and `RAW-SQL-079` |
        | `MIG-0003-UP` / `MIG-0003-DOWN` | `migrations/versions/0003_occurrence_fetch_run.py:22-33` | `RAW-SQL-080` through `RAW-SQL-083` |
        | `MIG-0004-UP` / `MIG-0004-DOWN` | `migrations/versions/0004_serverless_execution.py:26-160` | `RAW-SQL-084` through `RAW-SQL-107` |
        | `MIG-0005-UP` / `MIG-0005-DOWN` | `migrations/versions/0005_fetch_run_attempt.py:9-28` | `RAW-SQL-108` through `RAW-SQL-114` |
        | `MIG-0006-UP` / `MIG-0006-DOWN` | `migrations/versions/0006_greenhouse_ingestion.py:9-22` | `RAW-SQL-115` through `RAW-SQL-118` |
        | `MIG-0007-UP` / `MIG-0007-DOWN` | `migrations/versions/0007_strategy_coordination.py:9-27` | `RAW-SQL-119` through `RAW-SQL-122` |
        | `MIG-0008-UP` / `MIG-0008-DOWN` | `migrations/versions/0008_optimize_liveness_triggers.py:29-228` | Pending; `RAW-SQL-123` through `RAW-SQL-132`, with the baseline trigger SQL also represented by `RAW-SQL-043` through `RAW-SQL-045` |
| `MIG-0009-UP` / `MIG-0009-DOWN` | `migrations/versions/0009_dispatcher_insert_conflict.py:24-116` | Pending; complete upgrade/downgrade function definitions are reproduced below |
| `MIG-0010-UP` / `MIG-0010-DOWN` | `migrations/versions/0010_search_approved_vector.py:29-68` | Pending; adds `job.search_tsv_approved` (approved-field-only generated tsvector) and GIN index `job_search_tsv_approved_gin`; public search targets this indexed column instead of recomputing `to_tsvector` per candidate |
| `MIG-0011-UP` / `MIG-0011-DOWN` | `migrations/versions/0011_parent_live_occurrence_counter.py` | Pending; adds `job.live_occurrence_count` counter and counter-maintaining liveness triggers; prevents write skew where an open job loses its final live occurrence (P12); downgrade restores 0008 triggers and drops the counter column |

        Each `RAW-SQL-NNN` entry carries the full SQL block and exact source location. Migration operation totals are not changed by this mapping. Pending 0008 and 0011 remain unapplied and unexecuted.

### `MIG-0009-UP`

**Source/function:** `migrations/versions/0009_dispatcher_insert_conflict.py::upgrade`.
**Parameters:** `batch_limit int DEFAULT 25`.
**Frequency:** once per migration upgrade, then dispatcher call once per due-source scheduling tick.
**Selected columns:** no result projection; returned integer is the inserted-row count.
**WHERE:** source enabled, health not open, backoff elapsed or null, next due elapsed, and no live/pending task.
**JOIN/ORDER/LIMIT:** CTE selects due sources ordered by `next_due_at`, limit `batch_limit`.
**Conflict/locking:** `ON CONFLICT (source_id) WHERE state IN ('pending','running') DO NOTHING`; no explicit locking is added.
**Relevant indexes:** `serverless_task_one_live_per_source`, `serverless_task_source_state`, source scheduling columns.

```sql
CREATE OR REPLACE FUNCTION dispatch_serverless_tasks(batch_limit int DEFAULT 25)
RETURNS int
LANGUAGE plpgsql
AS $$
DECLARE
  inserted_count int;
BEGIN
  WITH due_sources AS (
    SELECT s.id AS source_id,
           gen_random_uuid() AS run_id
    FROM source s
    WHERE s.enabled
      AND s.health <> 'open'
      AND (s.backoff_until IS NULL OR s.backoff_until <= now())
      AND s.next_due_at <= now()
      AND NOT EXISTS (
        SELECT 1
        FROM serverless_task_queue q
        WHERE q.source_id = s.id
          AND q.state IN ('pending', 'running')
      )
    ORDER BY s.next_due_at ASC
    LIMIT batch_limit
  )
  INSERT INTO serverless_task_queue
    (source_id, run_id, task_kind, payload, next_claim_at)
  SELECT d.source_id,
         d.run_id,
         'refresh',
         jsonb_build_object('source_id', d.source_id::text, 'tenant_due', now()),
         now()
  FROM due_sources d
  ON CONFLICT (source_id) WHERE state IN ('pending', 'running') DO NOTHING;

  GET DIAGNOSTICS inserted_count = ROW_COUNT;
  RETURN COALESCE(inserted_count, 0);
END;
$$;
```

### `MIG-0009-DOWN`

**Source/function:** `migrations/versions/0009_dispatcher_insert_conflict.py::downgrade`.
**Purpose:** restore the migration 0004 dispatcher shape. The historical multi-row `RETURNING` bug is retained only in downgrade for exact rollback behavior.

```sql
CREATE OR REPLACE FUNCTION dispatch_serverless_tasks(batch_limit int DEFAULT 25)
RETURNS int
LANGUAGE plpgsql
AS $$
DECLARE inserted_count int;
BEGIN
  WITH due_sources AS (
    SELECT s.id AS source_id,
           gen_random_uuid() AS run_id
    FROM source s
    WHERE s.enabled
      AND s.health <> 'open'
      AND (s.backoff_until IS NULL OR s.backoff_until <= now())
      AND s.next_due_at <= now()
      AND NOT EXISTS (
        SELECT 1 FROM serverless_task_queue q
        WHERE q.source_id = s.id
          AND q.state IN ('pending', 'running')
      )
    ORDER BY s.next_due_at ASC
    LIMIT batch_limit
  )
  INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
  SELECT d.source_id, d.run_id, 'refresh',
         jsonb_build_object('source_id', d.source_id::text, 'tenant_due', now()),
         now()
  FROM due_sources d
  RETURNING 1 INTO inserted_count;

  RETURN COALESCE(inserted_count, 0);
END;
$$;
```

### `MIG-0010-UP`

**Source/function:** `migrations/versions/0010_search_approved_vector.py::upgrade`.
**Parameters:** none.
**Frequency:** once per migration upgrade.
**Selected columns:** adds a stored generated column; no result rows.
**WHERE:** none.
**JOIN/ORDER/LIMIT:** none.
**Conflict/locking:** none; DDL only.
**Relevant indexes:** new `job_search_tsv_approved_gin` on `job (search_tsv_approved)`; existing `job_search_tsv_gin` (description-inclusive, not used by public search) is preserved.

```sql
ALTER TABLE job ADD COLUMN search_tsv_approved tsvector
GENERATED ALWAYS AS (
    to_tsvector('english',
    coalesce(title, '') || ' ' || coalesce(company, '') || ' ' ||
    coalesce(company_normalized, '') || ' ' || coalesce(city_raw, '') || ' ' ||
    coalesce(region_raw, '') || ' ' || coalesce(country_code, '') || ' ' ||
    coalesce(location_raw, ''))
) STORED

CREATE INDEX job_search_tsv_approved_gin ON job USING gin (search_tsv_approved)
```

### `MIG-0010-DOWN`

**Source/function:** `migrations/versions/0010_search_approved_vector.py::downgrade`.
**Purpose:** remove the approved-field vector column and its GIN index, restoring the pre-0010 schema. Public search reverts to recomputing `to_tsvector('english', <approved-field expression>)` per candidate.

```sql
DROP INDEX IF EXISTS job_search_tsv_approved_gin
ALTER TABLE job DROP COLUMN IF EXISTS search_tsv_approved
```

        ### `APP-COVER-01` and `APP-COVER-02`

        **Source/function:** `src/jobindex/cli/coverage.py::_collect_db_evidence`; per DB evidence collection. **Compiled result:** both source-exact SQLAlchemy compilations appear earlier under `APP-COVER-01 coverage query` and `APP-COVER-02 coverage query`. **Frequency:** once when coverage evidence is collected. **Parameters:** `FetchOutcome.SUCCESS`, `jobs_found > 0`, live true, complete true, finished not null for cover 01; `SourceHealth.OPEN/HALF_OPEN`, consecutive failures > 0 for cover 02. **Retrieval:** `.all()`.

        ### `APP-SCRIPT-01`

        **Source/function:** `scripts/ingest_greenhouse_once.py::run_once`; operator preview or commit. **Dry-run parameters:** configured source ID, Greenhouse platform/connector/tenant/entry URL, candidate status, enabled false, health exclusion, optional backoff and no claim token. **Commit lock variant:** same predicate plus `FOR UPDATE SKIP LOCKED`. **Both complete compiled SQL forms** appear earlier under `APP-SCRIPT-01 dry-run selector` and `APP-SCRIPT-01 commit selector`.

        ### `APP-BENCH-01`

        **Source/function:** `scripts/benchmark/generate_dataset.py::provision_search_reader`, `ensure_source`, `generate`, reconciliation and analysis stages. **Environment:** disposable benchmark database only. **Frequency:** benchmark setup/run only. **Complete static blocks:** all role/permission/setup statements are present in `RAW-SQL-140`-`RAW-SQL-163` and benchmark generation/reconciliation statements in `RAW-SQL-164`-`RAW-SQL-203`; exact line mappings are in those entries. **No live database or benchmark was run for this inventory.**

        Representative setup and role statements:

        ```sql
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'search_reader') THEN
                CREATE ROLE search_reader LOGIN PASSWORD 'search_reader';
            END IF;
        END
        $$;
        ```

        ```sql
        REVOKE ALL ON SCHEMA public FROM search_reader
        ```

        ```sql
        GRANT USAGE ON SCHEMA public TO search_reader
        ```

        ```sql
        ALTER ROLE search_reader
        SET statement_timeout = '10s'
        ```

        ```sql
        ALTER ROLE search_reader
        SET idle_in_transaction_session_timeout = '60s'
        ```

        Unresolved bind values include dataset UUID/key prefixes/counts and fixture text. Those values must come from the benchmark invocation; they are not inventable.

        ### `APP-BENCH-02`

        **Source/function:** `scripts/benchmark/profile_search.py::profile.executed` and `profile`; benchmark smoke workload only. **Parameters:** runtime SQL and bind tuple are captured by SQLAlchemy cursor events. **Selected columns:** workload statement selected columns. **WHERE/JOIN/ORDER/LIMIT:** those are the workload statement shapes, not one fixed statement. **Locking:** none; read-only benchmark transaction. **Execution:** never run for this documentation.

        ```sql
        SET TRANSACTION READ ONLY
        ```

        ```sql
        EXPLAIN (ANALYZE, BUFFERS)
        <captured workload SQL>
        ```

        The `<captured workload SQL>` is intentionally unresolved here because it is variable SQL captured only by runtime SQLAlchemy cursor events. The source captures it in `profile.executed`; no actual capture was made and no plan is claimed.

        ### `APP-DIAG-01`

        **Source/function:** `scripts/benchmark/run_benchmark.py::collect_database_profile`; benchmark/diagnostic invocation only. **Parameters:** table/regclass names and settings. **Complete static diagnostics:**

        ```sql
        SHOW server_version
        ```

        ```sql
        SELECT pg_total_relation_size($1::regclass)
        ```

        ```sql
        SELECT indexname, pg_relation_size(indexname::regclass) AS size
        FROM pg_indexes
        WHERE schemaname = 'public'
        ORDER BY tablename, indexname
        ```

        ```sql
        SHOW shared_buffers
        ```

        ```sql
        SHOW work_mem
        ```

        ```sql
        SHOW max_connections
        ```

        ```sql
        SHOW random_page_cost
        ```

        ```sql
        SHOW effective_cache_size
        ```

        Representative EXPLAIN statements used by the script:

        ```sql
        EXPLAIN (ANALYZE, BUFFERS)
        SELECT id, title, company, company_normalized, sort_at
        FROM job
        WHERE status = 'open' AND is_canonical = true
        ORDER BY sort_at DESC, id DESC
        LIMIT 20
        ```

        ```sql
        EXPLAIN (ANALYZE, BUFFERS)
        SELECT j.id, j.title, j.company
        FROM job j
        WHERE j.status = 'open'
          AND j.is_canonical = true
          AND j.company_normalized = $1
        ORDER BY j.sort_at DESC, j.id DESC
        LIMIT 20
        ```

        ```sql
        EXPLAIN (ANALYZE, BUFFERS)
        SELECT id, title, company, salary_min, salary_currency, salary_period
        FROM job
        WHERE status = 'open'
          AND is_canonical = true
          AND salary_min IS NOT NULL
          AND salary_is_estimated = false
          AND salary_currency = $1
          AND salary_period = $2
          AND salary_min >= $3
        ORDER BY sort_at DESC, id DESC
        LIMIT 20
        ```

        No diagnostic SQL was executed for this inventory.

        ### `APP-TEST-*`

        **Scope:** test-only fixtures and assertions under `tests/`; explicitly separate from production. **Complete test literals:** the full static set is reproduced in `RAW-SQL-NNN` entries from the test source inventory, with exact source/function locations. **ORM test statements:** source-built ORM and test fixture SQL is compiled or fixture-dependent, so exact column lists and bind values remain unresolved unless the test supplies a fixed state. **This family is not a production query count and no test database was run.**

### `RAW-SQL-165` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:637` (_runtime_snapshot)
**Bind markers:** none

```sql
SELECT state, count(*) AS n
        FROM serverless_task_queue
        GROUP BY state
        ORDER BY state
```

### `RAW-SQL-166` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:653` (_runtime_snapshot)
**Bind markers:** `synthetic_ttl`, `ttl`

```sql
SELECT q.id AS task_id, q.source_id,
               q.attempts, q.max_attempts, q.heartbeat_at,
               extract(epoch FROM (clock_timestamp() - q.heartbeat_at)) AS heartbeat_age_seconds,
               CASE WHEN q.task_kind='strategy_refresh' THEN CAST(:ttl AS int)
                    ELSE CAST(:synthetic_ttl AS int) END
                   AS ttl_seconds
        FROM serverless_task_queue q
        WHERE q.state = 'running'
          AND q.heartbeat_at >= clock_timestamp() -
              ((CASE WHEN q.task_kind='strategy_refresh' THEN CAST(:ttl AS int)
                     ELSE CAST(:synthetic_ttl AS int) END) * interval '1 second')
        ORDER BY q.heartbeat_at DESC
        LIMIT 50
```

### `RAW-SQL-167` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:689` (_runtime_snapshot)
**Bind markers:** none

```sql
SELECT q.id AS task_id, q.source_id, q.attempts, q.max_attempts, q.next_claim_at,
               extract(epoch FROM (q.next_claim_at - clock_timestamp())) AS seconds_until_retry
        FROM serverless_task_queue q
        WHERE q.state = 'pending' AND q.attempts > 0 AND q.attempts < q.max_attempts
        ORDER BY q.next_claim_at ASC
        LIMIT 50
```

### `RAW-SQL-168` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:717` (_runtime_snapshot)
**Bind markers:** none

```sql
SELECT count(*) FROM serverless_task_queue
        WHERE state IN ('failed','abandoned') AND attempts >= max_attempts
```

### `RAW-SQL-169` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:730` (_runtime_snapshot)
**Bind markers:** none

```sql
SELECT left(p.key,128) AS platform_key, p.strategy_cooldown_until, p.strategy_next_at,
               COALESCE(p.strategy_lease_until > now(), false) AS lease_held
        FROM platform p
        WHERE p.strategy_cooldown_until > now()
           OR p.strategy_lease_until > now()
        ORDER BY p.key
        LIMIT 50
```

### `RAW-SQL-170` ? static literal
**Source/function:** `src/jobindex/api/monitoring.py:757` (_runtime_snapshot)
**Bind markers:** none

```sql
SELECT task_id, run_id, created_at,
               CASE WHEN event IN ('claimed','succeeded','failed','abandoned','retried','exhausted')
                    THEN event ELSE 'other' END AS event
        FROM serverless_execution_log
        ORDER BY created_at DESC
        LIMIT 50
```

### `RAW-SQL-171` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:64` (_claim_sql)
**Bind markers:** `worker_id`

```sql
WITH claimed AS (
        UPDATE serverless_task_queue q
        SET state = 'running',
            claim_token = gen_random_uuid(),
            claimed_by = :worker_id,
            claimed_at = now(),
            heartbeat_at = now(),
            attempts = q.attempts + 1
        WHERE q.id IN (
            SELECT q2.id
            FROM serverless_task_queue q2
```

### `RAW-SQL-172` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:98` ((module scope))
**Bind markers:** `claim_token`, `queue_id`, `source_id`, `worker_id`

```sql
INSERT INTO fetch_run (
        source_id, queue_id, attempt, started_at, outcome, error_class, worker_id
    )
    SELECT q.source_id, q.id, q.attempts, now(), NULL, 'none', :worker_id
    FROM serverless_task_queue q
    WHERE q.id = :queue_id AND q.source_id = :source_id
      AND q.state = 'running' AND q.claim_token = :claim_token
    FOR UPDATE OF q
    RETURNING id, started_at
```

### `RAW-SQL-173` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:112` ((module scope))
**Bind markers:** `claim_token`, `duration_ms`, `error_class`, `error_detail`, `fetch_run_id`, `http_status`, `jobs_closed`, `jobs_found`, `jobs_new`, `jobs_stale`, `jobs_updated`, `listing_complete`, `outcome`, `pages_expected`, `pages_fetched`, `worker_id`

```sql
UPDATE fetch_run f
    SET finished_at = now(),
        outcome = :outcome,
        http_status = :http_status,
        error_class = :error_class,
        error_detail = :error_detail,
        jobs_found = :jobs_found,
        jobs_new = :jobs_new,
        jobs_updated = :jobs_updated,
        jobs_stale = :jobs_stale,
        jobs_closed = :jobs_closed,
        pages_fetched = :pages_fetched,
        pages_expected = :pages_expected,
        listing_complete = :listing_complete,
        duration_ms = :duration_ms,
        worker_id = :worker_id
    WHERE f.id = :fetch_run_id
      AND EXISTS (
          SELECT 1 FROM serverless_task_queue q
          WHERE q.id = f.queue_id
            AND q.source_id = f.source_id
            AND q.attempts = f.attempt
            AND q.state = 'running'
            AND q.claim_token = :claim_token
          FOR UPDATE OF q
      )
      AND f.outcome IS NULL
    RETURNING f.id
```

### `RAW-SQL-174` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:147` ((module scope))
**Bind markers:** `backoff_seconds`, `claim_token`, `source_id`, `success`, `tier_seconds`

```sql
UPDATE source
    SET last_attempt_at = now(),
        last_success_at = CASE WHEN :success THEN now() ELSE last_success_at END,
        consecutive_failures = CASE
            WHEN :success THEN 0
            ELSE consecutive_failures + 1
        END,
        health = CAST(CASE WHEN :success THEN 'healthy' ELSE 'degraded' END AS source_health),
        backoff_until = CASE
            WHEN :success THEN NULL
            ELSE now() + (:backoff_seconds * interval '1 second')
        END,
        next_due_at = CASE
            WHEN :success THEN now() + (:tier_seconds * interval '1 second')
            ELSE LEAST(next_due_at, now() + (:backoff_seconds * interval '1 second'))
        END,
        claimed_task_token = NULL
    WHERE id = :source_id
      AND claimed_task_token = :claim_token
```

### `RAW-SQL-175` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:171` ((module scope))
**Bind markers:** `claim_token`, `result`, `task_id`

```sql
UPDATE serverless_task_queue
    SET state = 'succeeded',
        completed_at = now(),
        result = :result,
        error_detail = NULL
    WHERE id = :task_id
      AND state = 'running'
      AND claim_token = :claim_token
```

### `RAW-SQL-176` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:184` ((module scope))
**Bind markers:** `claim_token`, `error_detail`, `task_id`

```sql
UPDATE serverless_task_queue
    SET state = 'failed',
        completed_at = now(),
        result = NULL,
        error_detail = :error_detail
    WHERE id = :task_id
      AND state = 'running'
      AND claim_token = :claim_token
```

### `RAW-SQL-177` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:197` ((module scope))
**Bind markers:** `backoff_seconds`, `task_id`

```sql
UPDATE serverless_task_queue
    SET state = 'pending',
        claimed_by = NULL,
        claimed_at = NULL,
        heartbeat_at = NULL,
        next_claim_at = now() + (:backoff_seconds * interval '1 second')
    WHERE id = :task_id
      AND state = 'failed'
      AND attempts < max_attempts
    RETURNING id
```

### `RAW-SQL-178` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:212` ((module scope))
**Bind markers:** `claim_token`, `task_id`

```sql
UPDATE serverless_task_queue
    SET heartbeat_at = now()
    WHERE id = :task_id
      AND state = 'running'
      AND claim_token = :claim_token
    RETURNING id
```

### `RAW-SQL-179` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:223` ((module scope))
**Bind markers:** `lease_ttl_seconds`, `limit`, `only_task`, `strategy`

```sql
WITH reclaimed AS (
        UPDATE serverless_task_queue
        SET state = 'abandoned',
            completed_at = CASE WHEN task_kind='strategy_refresh' THEN now() ELSE completed_at END,
            error_detail = CASE WHEN task_kind='strategy_refresh' THEN 'worker heartbeat expired'
                                ELSE error_detail END,
            claimed_by = NULL,
            claimed_at = NULL,
            heartbeat_at = NULL
        WHERE id IN (SELECT id FROM serverless_task_queue
          WHERE state = 'running' AND ((task_kind = 'strategy_refresh') = :strategy)
          AND (CAST(:only_task AS bigint) IS NULL OR id=:only_task)
          AND heartbeat_at < now() - (:lease_ttl_seconds * interval '1 second')
          ORDER BY heartbeat_at FOR UPDATE SKIP LOCKED LIMIT :limit)
        RETURNING id, source_id, run_id, claim_token, state
    ), cleared_sources AS (
        UPDATE source s
        SET claimed_task_token = NULL
        FROM reclaimed r
        WHERE s.id = r.source_id
          AND s.claimed_task_token = r.claim_token
    )
    SELECT id, source_id, run_id, state, claim_token FROM reclaimed
```

### `RAW-SQL-180` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:251` ((module scope))
**Bind markers:** `task_id`, `worker_id`

```sql
UPDATE fetch_run f
    SET outcome = 'abandoned',
        finished_at = now(),
        error_class = 'transient',
        error_detail = 'worker heartbeat expired',
        duration_ms = LEAST(2147483647,
            GREATEST(0, EXTRACT(EPOCH FROM (now()-f.started_at))*1000))::int,
        worker_id = CASE WHEN q.task_kind='strategy_refresh' THEN f.worker_id ELSE :worker_id END
    FROM serverless_task_queue q
    WHERE q.id = :task_id AND q.state = 'abandoned'
      AND f.queue_id = q.id AND f.source_id = q.source_id AND f.attempt = q.attempts
      AND f.outcome IS NULL
    RETURNING f.id
```

### `RAW-SQL-181` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:269` ((module scope)); `src/jobindex/cloud/queue.py:284` ((module scope))
**Bind markers:** `detail`, `event`, `run_id`, `task_id`, `worker_id`

```sql
INSERT INTO serverless_execution_log (task_id, run_id, worker_id, event, detail)
    VALUES (:task_id, :run_id, :worker_id, :event, :detail)
```

### `RAW-SQL-182` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:276` ((module scope))
**Bind markers:** `payload`, `run_id`, `source_id`

```sql
INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
    VALUES (:source_id, :run_id, 'refresh', :payload, now())
    RETURNING id
```

    ### `APP-STRATEGY-01`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_fence`; before publish/record. **Parameters:** `task: bigint`, `source: uuid`, `token: uuid`, `run: uuid`, `ttl: int`, `worker: text`. **Selected columns:** `clock_timestamp()` wall-clock value. **WHERE:** exact task/source kind, running state, claim token, source/platform fencing, active lease, heartbeat age, unfinished run and worker match. **JOIN:** queue/source/platform/fetch-run. **ORDER/LIMIT/locking:** `FOR NO KEY UPDATE OF q,s,p,f`; no order/limit. **Tables/indexes:** queue PK, source PK, platform PK, `fetch_run` queue/source/attempt FK access and `fetch_run_source_time` candidate. **Frequency:** once before publish/finalization and in the failure recorder.

    ```sql
    SELECT clock_timestamp()
    FROM serverless_task_queue q
    JOIN source s ON s.id = q.source_id
    JOIN platform p ON p.key = s.platform_key
    JOIN fetch_run f ON f.queue_id = q.id AND f.source_id = s.id AND f.attempt = q.attempts
    WHERE q.id = :task
      AND q.source_id = :source
      AND q.task_kind = 'strategy_refresh'
      AND q.state = 'running'
      AND q.claim_token = :token
      AND s.claimed_task_token = q.claim_token
      AND p.strategy_token = q.claim_token
      AND p.strategy_lease_until > clock_timestamp()
      AND q.heartbeat_at > clock_timestamp() - (:ttl * interval '1 second')
      AND f.id = :run
      AND f.finished_at IS NULL
      AND f.worker_id = :worker
      AND q.claimed_by = :worker
    FOR NO KEY UPDATE OF q, s, p, f
    ```

    ### `APP-STRATEGY-02`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_limits`; start of strategy transactions. **Parameters:** none. **Selected columns:** transaction settings only. **WHERE/JOIN/ORDER/LIMIT/locking/indexes:** none. **Frequency:** once per bounded strategy transaction.

    ```sql
    SET LOCAL lock_timeout = '500ms'
    ```

    ```sql
    SET LOCAL statement_timeout = '2500ms'
    ```

    ```sql
    SET LOCAL idle_in_transaction_session_timeout = '8s'
    ```

    ### `APP-STRATEGY-03`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_recover`; expired strategy recovery. **Parameters:** `token: uuid`, `source: uuid`, `id: bigint`. **Two complete statements:** clear platform lease, requeue abandoned task. **Tables/indexes:** platform/source/queue, platform/queue primary keys.

    ```sql
    UPDATE platform
    SET strategy_token = NULL,
        strategy_lease_until = NULL
    WHERE strategy_token = :token
      AND key = (
          SELECT platform_key FROM source WHERE id = :source
      )
    ```

    ```sql
    UPDATE serverless_task_queue
    SET state = 'pending',
        claim_token = NULL,
        completed_at = NULL,
        next_claim_at = now()
    WHERE id = :id
      AND state = 'abandoned'
      AND claim_token = :token
      AND attempts < max_attempts
    RETURNING id
    ```

    ### `APP-STRATEGY-04`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_reserve`; immediately after strategy claim. **Parameters:** `token: uuid`, `source: uuid`, `ttl: int`, `spacing: int`. **Selected columns:** none. **WHERE:** source ID joins platform key. **Tables/indexes:** platform/source PK and source tenant key.

    ```sql
    UPDATE platform p
    SET strategy_token = :token,
        strategy_lease_until = clock_timestamp() + (:ttl * interval '1 second'),
        strategy_next_at = clock_timestamp() + (:spacing * interval '1 second')
    FROM source s
    WHERE s.id = :source
      AND p.key = s.platform_key
    ```

    ### `APP-STRATEGY-05`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_finish`; three refresh selects. **Parameters:** source UUID, platform key text, fetch-run UUID. **Frequency:** conditional successful finish path. **Compilations:** primary-key selects from `Source`, `Platform`, and `FetchRun` are reproduced in the `APP-STRATEGY-05` section above.

    ```sql
    SELECT source.id, source.platform_key, source.tenant_key, source.display_name,
           source.entry_url, source.discovery_url, source.discovered_via,
           source.tenant_status, source.transport_class, source.connector,
           source.refresh_tier, source.health, source.consecutive_failures,
           source.expected_min_jobs, source.last_success_at, source.last_attempt_at,
           source.next_due_at, source.backoff_until, source.robots_note, source.tos_note,
           source.rate_limit_rps, source.max_concurrency, source.enabled, source.config,
           source.created_at, source.updated_at, source.strategy_checkpoint,
           source.strategy_status
    FROM source
    WHERE source.id = :id_1
    ```

    ```sql
    SELECT platform.key, platform.display_name, platform.family, platform.class,
           platform.wave, platform.transport, platform.auth_kind, platform.coverage_state,
           platform.coverage_reason, platform.notes, platform.strategy_token,
           platform.strategy_lease_until, platform.strategy_next_at,
           platform.strategy_cooldown_until
    FROM platform
    WHERE platform.key = :key_1
    ```

    ```sql
    SELECT fetch_run.id, fetch_run.source_id, fetch_run.queue_id, fetch_run.attempt,
           fetch_run.started_at, fetch_run.finished_at, fetch_run.outcome,
           fetch_run.http_status, fetch_run.error_class, fetch_run.error_detail,
           fetch_run.jobs_found, fetch_run.jobs_new, fetch_run.jobs_unchanged,
           fetch_run.jobs_rejected, fetch_run.jobs_updated, fetch_run.jobs_stale,
           fetch_run.jobs_closed, fetch_run.pages_fetched, fetch_run.pages_expected,
           fetch_run.listing_complete, fetch_run.duration_ms, fetch_run.worker_id
    FROM fetch_run
    WHERE fetch_run.id = :id_1
    ```

    ### `APP-STRATEGY-06`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_finish`; inventory savepoint constraint timing. **Parameters:** none. **Frequency:** only while enforcing inventory constraints. **Tables/indexes:** none; constraint timing applies to current transaction.

    ```sql
    SET CONSTRAINTS ALL IMMEDIATE
    ```

    ```sql
    SET CONSTRAINTS ALL DEFERRED
    ```

    ### `APP-STRATEGY-07`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_finish`; degraded success. **Parameters:** `id: uuid`. **Selected columns:** none. **WHERE:** source PK. **Tables/indexes:** `source` primary key.

    ```sql
    UPDATE source
    SET health = 'degraded'
    WHERE id = :id
    ```

    ### `APP-STRATEGY-08`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_record_failure`; JSONB failure merge. **Parameters:** `reason: text`, `run: text`, `source: uuid`, `token: uuid`. **WHERE:** source ID and claim-token fence. **Tables/indexes:** source PK.

    ```sql
    UPDATE source
    SET strategy_status =
        COALESCE(strategy_status, '{}'::jsonb) ||
        jsonb_build_object(
            'health', 'unavailable',
            'reason', CAST(:reason AS text),
            'fetch_run_id', CAST(:run AS text),
            'attempts', '[]'::jsonb,
            'fallback', false,
            'method', NULL
        )
    WHERE id = :source
      AND claimed_task_token = :token
    ```

    ### `APP-STRATEGY-09`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::_record_failure`; clear platform lease. **Parameters:** `token: uuid`, `source: uuid`. **WHERE:** platform strategy token and platform key from source.

    ```sql
    UPDATE platform
    SET strategy_token = NULL,
        strategy_lease_until = NULL
    WHERE strategy_token = :token
      AND key = (
          SELECT platform_key FROM source WHERE id = :source
      )
    ```

    ### `APP-STRATEGY-10`

    **Source/function:** `src/jobindex/cloud/strategy_worker.py::recover_attempt`; preview/reclaim exact expired strategy attempt. **Parameters:** `task: bigint`, `source: uuid`, `run: uuid`, `fetch: uuid`, `ttl: int`. **Selected columns:** `q.attempts, q.max_attempts`. **WHERE:** exact queue/run/fetch-run ownership, running strategy task, unfinished run, heartbeat expired. **JOIN:** queue/fetch-run. **ORDER/LIMIT:** none. **Lock variants:** read-only form and `FOR UPDATE OF q SKIP LOCKED` appended only for execute mode.

    ```sql
    SELECT q.attempts, q.max_attempts
    FROM serverless_task_queue q
    JOIN fetch_run f
      ON f.queue_id = q.id
     AND f.source_id = q.source_id
     AND f.attempt = q.attempts
    WHERE q.id = :task
      AND q.source_id = :source
      AND q.run_id = :run
      AND f.id = :fetch
      AND q.task_kind = 'strategy_refresh'
      AND q.state = 'running'
      AND q.claim_token IS NOT NULL
      AND f.outcome IS NULL
      AND f.finished_at IS NULL
      AND q.heartbeat_at < now() - (:ttl * interval '1 second')
    ```

    ```sql
    SELECT q.attempts, q.max_attempts
    FROM serverless_task_queue q
    JOIN fetch_run f
      ON f.queue_id = q.id
     AND f.source_id = q.source_id
     AND f.attempt = q.attempts
    WHERE q.id = :task
      AND q.source_id = :source
      AND q.run_id = :run
      AND f.id = :fetch
      AND q.task_kind = 'strategy_refresh'
      AND q.state = 'running'
      AND q.claim_token IS NOT NULL
      AND f.outcome IS NULL
      AND f.finished_at IS NULL
      AND q.heartbeat_at < now() - (:ttl * interval '1 second')
    FOR UPDATE OF q SKIP LOCKED
    ```

    ### `APP-MON-01`

    **Source/function:** `src/jobindex/api/monitoring.py::_fetch_source_rows`; per source-health endpoint and platform summary. **Parameters:** `strategy_ttl: int`, `lease_ttl: int`. **Selected columns:** source/platform identity, health, state, latest run and activity flags. **WHERE:** none at outer source list. **JOIN:** source-platform and lateral latest fetch run; correlated latest queue and active-task EXISTS subqueries. **ORDER/LIMIT:** latest queue `(created_at,id)` limit 1, latest fetch run `started_at` limit 1, source/platform order. **Indexes:** relevant existing indexes are `fetch_run_source_time` and queue/source-state access, but no planner evidence.

    ```sql
    SELECT s.id,
           s.platform_key,
           s.tenant_key,
           s.display_name,
           s.entry_url,
           s.enabled,
           s.health,
           s.consecutive_failures,
           s.last_success_at,
           s.last_attempt_at,
           s.next_due_at,
           s.refresh_tier,
           s.rate_limit_rps,
           s.strategy_status,
           p.strategy_cooldown_until,
           (SELECT q.state
            FROM serverless_task_queue q
            WHERE q.source_id = s.id
            ORDER BY q.created_at DESC, q.id DESC
            LIMIT 1) AS latest_task_state,
           p.display_name AS platform_display_name,
           p.family,
           p.class AS platform_class,
           (SELECT EXISTS (
                SELECT 1
                FROM serverless_task_queue q
                WHERE q.source_id = s.id
                  AND q.state = 'running'
                  AND q.heartbeat_at >= clock_timestamp() - (
                      CASE WHEN q.task_kind = 'strategy_refresh'
                           THEN CAST(:strategy_ttl AS int)
                           ELSE CAST(:lease_ttl AS int)
                      END * interval '1 second')
           )) AS actively_scraping,
           (SELECT EXISTS (
                SELECT 1
                FROM serverless_task_queue q
                WHERE q.source_id = s.id AND q.state = 'running'
           )) AS claimed,
           fr.outcome AS latest_outcome,
           fr.started_at AS latest_started_at,
           fr.finished_at AS latest_finished_at,
           fr.jobs_found AS latest_jobs_found,
           fr.error_class AS latest_error_class,
           fr.listing_complete AS latest_listing_complete
    FROM source s
    JOIN platform p ON p.key = s.platform_key
    LEFT JOIN LATERAL (
        SELECT fr2.outcome, fr2.started_at, fr2.finished_at,
               fr2.jobs_found, fr2.error_class, fr2.listing_complete
        FROM fetch_run fr2
        WHERE fr2.source_id = s.id
        ORDER BY fr2.started_at DESC
        LIMIT 1
    ) fr ON TRUE
    ORDER BY s.platform_key, s.tenant_key
    ```

### `RAW-SQL-183` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:395` (update_source_after_run)
**Bind markers:** none

```sql
Update source health, backoff, and next-due scheduling after a run.

    Fenced by ``claim_token`` so a stale/reclaimed worker cannot corrupt
    source state after its lease expires.
```

### `RAW-SQL-184` ? static literal
**Source/function:** `src/jobindex/cloud/queue.py:527` (insert_pending_task)
**Bind markers:** none

```sql
Insert one pending task (used by the dispatcher / tests).
```

### `RAW-SQL-185` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:53` (_fence)
**Bind markers:** `run`, `source`, `task`, `token`, `ttl`, `worker`

```sql
SELECT clock_timestamp() FROM serverless_task_queue q
        JOIN source s ON s.id=q.source_id JOIN platform p ON p.key=s.platform_key
        JOIN fetch_run f ON f.queue_id=q.id AND f.source_id=s.id AND f.attempt=q.attempts
        WHERE q.id=:task AND q.source_id=:source AND q.task_kind='strategy_refresh'
          AND q.state='running' AND q.claim_token=:token AND s.claimed_task_token=q.claim_token
          AND p.strategy_token=q.claim_token AND p.strategy_lease_until > clock_timestamp()
          AND q.heartbeat_at > clock_timestamp() - (:ttl * interval '1 second')
          AND f.id=:run AND f.finished_at IS NULL AND f.worker_id=:worker AND q.claimed_by=:worker
        FOR NO KEY UPDATE OF q,s,p,f
```

### `RAW-SQL-186` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:79` (_limits)
**Bind markers:** none

```sql
SET LOCAL lock_timeout = '500ms'
```

### `RAW-SQL-187` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:82` (_limits)
**Bind markers:** none

```sql
SET LOCAL statement_timeout = '2500ms'
```

### `RAW-SQL-188` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:86` (_limits)
**Bind markers:** none

```sql
SET LOCAL idle_in_transaction_session_timeout = '8s'
```

### `RAW-SQL-189` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:105` (_recover)
**Bind markers:** `source`, `token`

```sql
UPDATE platform SET strategy_token=NULL,strategy_lease_until=NULL
            WHERE strategy_token=:token
            AND key=(SELECT platform_key FROM source WHERE id=:source)
```

### `RAW-SQL-190` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:111` (_recover)
**Bind markers:** `id`, `token`

```sql
UPDATE serverless_task_queue
            SET state='pending', claim_token=NULL, completed_at=NULL,
                next_claim_at=now()
            WHERE id=:id AND state='abandoned' AND claim_token=:token
            AND attempts < max_attempts RETURNING id
```

### `RAW-SQL-191` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:142` (_reserve)
**Bind markers:** `source`, `spacing`, `token`, `ttl`

```sql
UPDATE platform p SET strategy_token=:token,
        strategy_lease_until=clock_timestamp()+(:ttl * interval '1 second'),
        strategy_next_at=clock_timestamp()+(:spacing * interval '1 second')
        FROM source s WHERE s.id=:source AND p.key=s.platform_key
```

### `RAW-SQL-192` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:314` (_finish); `tests/db/test_greenhouse_ingestion.py:106` (test_insert_repeat_changes_and_provenance); `tests/db/test_greenhouse_ingestion.py:163` (test_absence_requires_confirmation_and_reappearance_reopens)
**Bind markers:** none

```sql
SET CONSTRAINTS ALL IMMEDIATE
```

### `RAW-SQL-193` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:318` (_finish)
**Bind markers:** none

```sql
SET CONSTRAINTS ALL DEFERRED
```

### `RAW-SQL-194` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:384` (_finish)
**Bind markers:** `id`

```sql
UPDATE source SET health='degraded' WHERE id=:id
```

### `RAW-SQL-195` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:465` (_record_failure)
**Bind markers:** `reason`, `run`, `source`, `token`

```sql
UPDATE source SET strategy_status =
                    COALESCE(strategy_status, '{}'::jsonb) ||
                    jsonb_build_object('health','unavailable',
                        'reason',CAST(:reason AS text),
                        'fetch_run_id',CAST(:run AS text),'attempts','[]'::jsonb,
                        'fallback',false,'method',NULL)
                WHERE id=:source AND claimed_task_token=:token
```

### `RAW-SQL-196` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:496` (_record_failure)
**Bind markers:** `source`, `token`

```sql
UPDATE platform SET strategy_token=NULL, strategy_lease_until=NULL
                WHERE strategy_token=:token AND key=(
                    SELECT platform_key FROM source WHERE id=:source)
```

### `RAW-SQL-197` ? static literal
**Source/function:** `src/jobindex/cloud/strategy_worker.py:629` (recover_attempt)
**Bind markers:** `fetch`, `run`, `source`, `task`, `ttl`

```sql
SELECT q.attempts, q.max_attempts FROM serverless_task_queue q
        JOIN fetch_run f ON f.queue_id=q.id AND f.source_id=q.source_id AND f.attempt=q.attempts
        WHERE q.id=:task AND q.source_id=:source AND q.run_id=:run AND f.id=:fetch
        AND q.task_kind='strategy_refresh' AND q.state='running' AND q.claim_token IS NOT NULL
        AND f.outcome IS NULL AND f.finished_at IS NULL
        AND q.heartbeat_at < now() - (:ttl * interval '1 second')
```

### `RAW-SQL-198` ? static literal
**Source/function:** `src/jobindex/connectors/context.py:59` ((module scope)); `tests/connectors/test_logging.py:196` (TestSensitivePatterns.test_sensitive_headers_set); `tools/capture.py:60` ((module scope)); `tools/replay.py:44` ((module scope))
**Bind markers:** none

```sql
set-cookie
```

### `RAW-SQL-199` ? static literal
**Source/function:** `src/jobindex/connectors/context.py:200` (RateLimiter.configure_source)
**Bind markers:** none

```sql
Create a RateLimitConfig from source settings.
```

### `RAW-SQL-200` ? static literal
**Source/function:** `src/jobindex/connectors/context.py:421` (setup_connector_logging)
**Bind markers:** none

```sql
Set up a logger with redaction filter for connector operations.
```

### `RAW-SQL-201` ? static literal
**Source/function:** `src/jobindex/connectors/context.py:528` (create_retry_wait_strategy)
**Bind markers:** none

```sql
Create a wait strategy that respects Retry-After header for 429 responses.

    For 429 responses with valid Retry-After header, uses the server-specified delay
    (capped at max_wait). For other retryable errors, uses exponential backoff with jitter.
```

### `RAW-SQL-202` ? static literal
**Source/function:** `src/jobindex/connectors/context.py:565` (create_connector_retry_policy)
**Bind markers:** none

```sql
Create a configured tenacity AsyncRetrying object for connector operations.

    Retries on:
    - Transient network errors (timeout, connection error)
    - HTTP 5xx errors
    - HTTP 429 (rate limited) - respects Retry-After header

    Does not retry on:
    - HTTP 4xx errors (except 429)
    - Parsing errors
```

### `RAW-SQL-203` ? static literal
**Source/function:** `src/jobindex/connectors/context.py:712` (ConnectorContext.with_operation)
**Bind markers:** none

```sql
Create a log context for a specific operation.
```

### `RAW-SQL-204` ? static literal
**Source/function:** `src/jobindex/db/greenhouse_ingestion.py:244` (persist_greenhouse_posts)
**Bind markers:** `source`

```sql
SELECT c.id FROM job_closure_candidates c JOIN job j ON j.id = c.id WHERE j.origin_source_id = :source
```

### `RAW-SQL-205` ? static literal
**Source/function:** `src/jobindex/db/models.py:259` (Job); `src/jobindex/db/models.py:266` (Job); `src/jobindex/db/models.py:356` (JobOccurrence)
**Bind markers:** none

```sql
SET NULL
```

### `RAW-SQL-206` ? static literal
**Source/function:** `src/jobindex/db/search_session.py:100` (check_search_database); `src/jobindex/db/session.py:55` (check_database); `tests/benchmarks/test_benchmark_offline.py:1294` (test_benchmark_readiness_uses_restricted_search_probe); `tests/db/conftest.py:90` (db_engine); `tests/db/test_strategy_worker.py:541` (test_cancel_database_statement_then_reuse_session)
**Bind markers:** none

```sql
SELECT 1
```

### `RAW-SQL-207` ? static literal
**Source/function:** `src/jobindex/db/search_session.py:113` (create_test_search_engine)
**Bind markers:** none

```sql
Create a new search engine for testing (not stored globally).
```

### `RAW-SQL-208` ? static literal
**Source/function:** `src/jobindex/db/search_session.py:129` (create_test_search_session_factory)
**Bind markers:** none

```sql
Create a search session factory for testing.
```

### `RAW-SQL-209` ? static literal
**Source/function:** `src/jobindex/db/session.py:68` (create_test_engine)
**Bind markers:** none

```sql
Create a new engine for testing (not stored globally).
```

### `RAW-SQL-210` ? static literal
**Source/function:** `src/jobindex/db/session.py:81` (create_test_session_factory)
**Bind markers:** none

```sql
Create a session factory for testing.
```

### `RAW-SQL-211` ? static literal
**Source/function:** `tests/benchmarks/figma_persistence.py:130` (test_figma_persistence)
**Bind markers:** none

```sql
SHOW server_version_num
```

### `RAW-SQL-212` ? static literal
**Source/function:** `tests/benchmarks/figma_persistence.py:132` (test_figma_persistence)
**Bind markers:** none

```sql
CREATE DATABASE "
```

### `RAW-SQL-213` ? static literal
**Source/function:** `tests/benchmarks/figma_persistence.py:147` (test_figma_persistence)
**Bind markers:** none

```sql
DROP DATABASE "
```

### `RAW-SQL-214` ? static literal
**Source/function:** `tests/benchmarks/figma_persistence.py:149` (test_figma_persistence)
**Bind markers:** `name`

```sql
SELECT 1 FROM pg_database WHERE datname=:name
```

### `RAW-SQL-215` ? static literal
**Source/function:** `tests/benchmarks/test_benchmark_offline.py:793` (_FakeGeneratorConnection.fetch)
**Bind markers:** none

```sql
SELECT key FROM platform
```

### `RAW-SQL-216` ? static literal
**Source/function:** `tests/benchmarks/test_benchmark_offline.py:801` (_FakeGeneratorConnection.execute)
**Bind markers:** none

```sql
INSERT INTO source
```

### `RAW-SQL-217` ? static literal
**Source/function:** `tests/benchmarks/test_benchmark_offline.py:843` (_FakeGeneratorConnection.executemany)
**Bind markers:** none

```sql
UPDATE job SET cluster_id
```

### `RAW-SQL-218` ? static literal
**Source/function:** `tests/cli/test_coverage.py:673` (make_ci_payload)
**Bind markers:** none

```sql
Create a valid CI evidence payload with required provenance.
```

### `RAW-SQL-219` ? static literal
**Source/function:** `tests/connectors/test_capture_replay.py:69` (TestRedaction.test_redact_headers_set_cookie); `tests/connectors/test_capture_replay.py:71` (TestRedaction.test_redact_headers_set_cookie); `tests/connectors/test_capture_replay.py:469` (TestCaptureReplayRoundTrip.test_capture_redacts_headers_and_body); `tests/connectors/test_capture_replay.py:490` (TestCaptureReplayRoundTrip.test_capture_redacts_headers_and_body)
**Bind markers:** none

```sql
Set-Cookie
```

### `RAW-SQL-220` ? static literal
**Source/function:** `tests/connectors/test_context.py:230` (TestConnectorContextRequests.test_post_request_mocked)
**Bind markers:** none

```sql
create
```

### `RAW-SQL-221` ? static literal
**Source/function:** `tests/connectors/test_errors.py:200` (_mock_response)
**Bind markers:** none

```sql
Create a mock httpx.Response.
```

### `RAW-SQL-222` ? static literal
**Source/function:** `tests/connectors/test_errors.py:209` (_mock_request)
**Bind markers:** none

```sql
Create a mock httpx.Request.
```

### `RAW-SQL-223` ? static literal
**Source/function:** `tests/connectors/test_greenhouse_ingestion_validation.py:68` (test_literal_backslash_escape_is_valid_posting_text)
**Bind markers:** none

```sql
Explain \u0000 escapes
```

### `RAW-SQL-224` ? static literal
**Source/function:** `tests/connectors/test_logging.py:93` (TestRedactingFilter.test_redacts_set_cookie_header)
**Bind markers:** none

```sql
Set-Cookie: session=xyz789; HttpOnly
```

### `RAW-SQL-225` ? static literal
**Source/function:** `tests/connectors/test_logging.py:97` (TestRedactingFilter.test_redacts_set_cookie_header)
**Bind markers:** none

```sql
Set-Cookie: ***REDACTED***
```

### `RAW-SQL-226` ? static literal
**Source/function:** `tests/connectors/test_registry.py:54` (TestConnectorRegistry.setup_method); `tests/connectors/test_registry.py:258` (TestDecoratorRegistration.setup_method)
**Bind markers:** none

```sql
Create a fresh registry for each test.
```

### `RAW-SQL-227` ? static literal
**Source/function:** `tests/db/conftest.py:53` (db_engine)
**Bind markers:** none

```sql
Create a new async engine for each test function.

    Only runs for tests marked with @pytest.mark.db.
    Fails hard if PostgreSQL is expected (CI) but unreachable.

    Real-commit teardown may use a second connection for independent cleanup.
```

### `RAW-SQL-228` ? static literal
**Source/function:** `tests/db/conftest.py:102` (db_session)
**Bind markers:** none

```sql
Create a session for normal tests using savepoint-based isolation.

    Uses join_transaction_mode="create_savepoint" to join an outer transaction.
    The outer transaction is always rolled back, providing test isolation.
    Session commits release the savepoint but do not commit the outer transaction.
```

### `RAW-SQL-229` ? static literal
**Source/function:** `tests/db/conftest.py:152` (_ensure_platform)
**Bind markers:** none

```sql
Insert a platform row idempotently so multiple sources can share one platform.

    ``platform.key`` is the primary key, so a test that creates several sources on the
    same platform must not re-insert the platform row. ``ON CONFLICT DO NOTHING`` makes
    this safe to call repeatedly within one test transaction.
```

### `RAW-SQL-230` ? static literal
**Source/function:** `tests/db/conftest.py:160` (_ensure_platform); `tests/db/test_api_routes.py:193` (_seed_source); `tests/db/test_search.py:184` (_seed_source)
**Bind markers:** `display_name`, `key`

```sql
INSERT INTO platform (
                key, display_name, family, class, wave, transport,
                auth_kind, coverage_state, coverage_reason, notes
            )
            VALUES (
                :key, :display_name, 'ats', 'C1', 'S3', 'api_json',
                'none', 'outstanding', 'test', 'test'
            )
            ON CONFLICT (key) DO NOTHING
```

### `RAW-SQL-231` ? static literal
**Source/function:** `tests/db/test_benchmark_generator.py:91` (test_generator_flushes_parent_jobs_before_real_occurrence_copy)
**Bind markers:** none

```sql
SELECT count(*) FROM job_occurrence
```

### `RAW-SQL-232` ? static literal
**Source/function:** `tests/db/test_benchmark_generator.py:149` (test_reconciliation_query_uses_efficient_plan)
**Bind markers:** `1`, `2`

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
            SELECT COUNT(DISTINCT j.id)
            FROM job_occurrence o
            JOIN job j ON j.id = o.job_id
            WHERE o.is_live
              AND o.source_id = ANY($1::uuid[])
              AND j.status = 'open'
              AND j.is_canonical
              AND j.origin_source_id = ANY($1::uuid[])
              AND EXISTS (
                  SELECT 1 FROM unnest($2::text[]) AS prefix
                  WHERE starts_with(o.apply_urls[1], prefix)
              )
```

### `RAW-SQL-233` ? static literal
**Source/function:** `tests/db/test_benchmark_generator.py:223` (test_liveness_trigger_only_scans_affected_jobs)
**Bind markers:** none

```sql
SELECT 1 FROM pg_proc
            WHERE proname = 'assert_open_jobs_have_live_occurrence_optimized'
```

### `RAW-SQL-234` ? static literal
**Source/function:** `tests/db/test_benchmark_generator.py:232` (test_liveness_trigger_only_scans_affected_jobs)
**Bind markers:** none

```sql
SELECT 1 FROM pg_proc
            WHERE proname = 'assert_open_jobs_have_live_occurrence'
```

### `RAW-SQL-235` ? static literal
**Source/function:** `tests/db/test_benchmark_generator.py:241` (test_liveness_trigger_only_scans_affected_jobs)
**Bind markers:** none

```sql
SELECT tgname FROM pg_trigger
            WHERE tgname LIKE '%liveness%'
            ORDER BY tgname
```

### `RAW-SQL-236` ? static literal
**Source/function:** `tests/db/test_benchmark_generator.py:304` (test_reconciliation_queries_are_equivalent)
**Bind markers:** `1`, `2`

```sql
SELECT COUNT(DISTINCT j.id)
            FROM job j
            WHERE j.status = 'open'
              AND j.is_canonical
              AND j.origin_source_id = ANY($1::uuid[])
              AND EXISTS (
                  SELECT 1 FROM job_occurrence o
                  WHERE o.job_id = j.id
                    AND o.is_live
                    AND o.source_id = ANY($1::uuid[])
                    AND EXISTS (
                        SELECT 1 FROM unnest($2::text[]) AS prefix
                        WHERE starts_with(o.apply_urls[1], prefix)
                    )
              )
```

### `RAW-SQL-237` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:162` (test_stale_worker_completion_is_fenced)
**Bind markers:** `id`

```sql
SELECT state, result FROM serverless_task_queue WHERE id = :id
```

### `RAW-SQL-238` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:182` (test_lease_expiry_and_reclaim); `tests/db/test_cloud_queue.py:204` (test_retry_and_crash_recovery)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET heartbeat_at = now() - interval '1 hour' WHERE id = :id
```

### `RAW-SQL-239` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:211` (test_retry_and_crash_recovery)
**Bind markers:** `id`

```sql
SELECT outcome FROM fetch_run WHERE id = :id
```

### `RAW-SQL-240` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:223` (test_dispatch_retry_history)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET max_attempts = 2 WHERE id = :id
```

### `RAW-SQL-241` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:228` (test_dispatch_retry_history)
**Bind markers:** `id`

```sql
SELECT state, next_claim_at > now() FROM serverless_task_queue WHERE id = :id
```

### `RAW-SQL-242` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:234` (test_dispatch_retry_history)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET next_claim_at = now() WHERE id = :id
```

### `RAW-SQL-243` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:240` (test_dispatch_retry_history)
**Bind markers:** `id`

```sql
SELECT state, attempts FROM serverless_task_queue WHERE id = :id
```

### `RAW-SQL-244` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:247` (test_dispatch_retry_history)
**Bind markers:** `id`

```sql
SELECT id, attempt, outcome, worker_id FROM fetch_run WHERE queue_id = :id ORDER BY attempt
```

### `RAW-SQL-245` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:255` (test_dispatch_retry_history)
**Bind markers:** `id`

```sql
SELECT event, detail FROM serverless_execution_log WHERE task_id = :id ORDER BY id
```

### `RAW-SQL-246` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:287` (test_source_health_transitions); `tests/db/test_cloud_queue.py:310` (test_source_health_transitions)
**Bind markers:** `id`

```sql
SELECT health, consecutive_failures FROM source WHERE id=:id
```

### `RAW-SQL-247` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:401` (test_stale_worker_finalize_fetch_run_is_fenced)
**Bind markers:** `id`

```sql
SELECT id, outcome, http_status, jobs_found FROM fetch_run WHERE queue_id = :id ORDER BY attempt
```

### `RAW-SQL-248` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:442` (test_stale_worker_source_update_is_fenced)
**Bind markers:** `id`

```sql
SELECT claimed_task_token, consecutive_failures FROM source WHERE id = :id
```

### `RAW-SQL-249` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:461` (test_stale_worker_source_update_is_fenced)
**Bind markers:** `id`

```sql
SELECT health, consecutive_failures FROM source WHERE id = :id
```

### `RAW-SQL-250` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:486` (test_reclaim_does_not_clear_newer_claim_token)
**Bind markers:** `id`, `old_token`

```sql
UPDATE serverless_task_queue SET claim_token = :old_token, heartbeat_at = now() - interval '1 hour' WHERE id = :id
```

### `RAW-SQL-251` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:500` (test_reclaim_does_not_clear_newer_claim_token)
**Bind markers:** `id`

```sql
SELECT claimed_task_token FROM source WHERE id = :id
```

### `RAW-SQL-252` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:525` (test_concurrent_claim_skips_locked_task)
**Bind markers:** `id`, `source`

```sql
DELETE FROM serverless_task_queue WHERE id = :id AND source_id = :source
```

### `RAW-SQL-253` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:547` (test_dispatch_rollback_preserves_pending_attempt)
**Bind markers:** `id`

```sql
SELECT state, attempts, claim_token FROM serverless_task_queue WHERE id = :id
```

### `RAW-SQL-254` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:551` (test_dispatch_rollback_preserves_pending_attempt)
**Bind markers:** `id`

```sql
SELECT count(*) FROM fetch_run WHERE queue_id = :id
```

### `RAW-SQL-255` ? static literal
**Source/function:** `tests/db/test_cloud_queue.py:552` (test_dispatch_rollback_preserves_pending_attempt)
**Bind markers:** `id`

```sql
SELECT count(*) FROM serverless_execution_log WHERE task_id = :id
```

### `RAW-SQL-256` ? static literal
**Source/function:** `tests/db/test_coverage_sync.py:39` (coverage_platform)
**Bind markers:** none

```sql
Create a platform that cannot collide with the seeded inventory.
```

### `RAW-SQL-257` ? static literal
**Source/function:** `tests/db/test_coverage_sync.py:64` (make_source)
**Bind markers:** none

```sql
Create one tenant/source row for the test platform.
```

### `RAW-SQL-258` ? static literal
**Source/function:** `tests/db/test_coverage_sync.py:90` (make_run)
**Bind markers:** none

```sql
Create one fetch run for *source*.
```

### `RAW-SQL-259` ? static literal
**Source/function:** `tests/db/test_coverage_sync.py:118` (make_live_job)
**Bind markers:** none

```sql
Create one job plus a live occurrence for *source*.
```

### `RAW-SQL-260` ? static literal
**Source/function:** `tests/db/test_diagnostics.py:68` (_insert_task)
**Bind markers:** `attempts`, `claim_token`, `heartbeat_at`, `max_attempts`, `next_claim_at`, `run_id`, `source_id`, `state`, `task_kind`, `worker_id`

```sql
INSERT INTO serverless_task_queue
              (source_id, run_id, task_kind, state, claim_token, claimed_by,
               claimed_at, heartbeat_at, attempts, max_attempts, next_claim_at, payload)
            VALUES
              (:source_id, :run_id, :task_kind, :state, :claim_token, :worker_id,
               now(), :heartbeat_at, :attempts, :max_attempts,
               COALESCE(:next_claim_at, now()), '{}'::jsonb)
            RETURNING id
```

### `RAW-SQL-261` ? static literal
**Source/function:** `tests/db/test_diagnostics.py:99` (_insert_log)
**Bind markers:** `detail`, `event`, `run_id`, `task_id`, `worker_id`

```sql
INSERT INTO serverless_execution_log
              (task_id, run_id, worker_id, event, detail, created_at)
            VALUES
              (:task_id, :run_id, :worker_id, :event, CAST(:detail AS jsonb), now())
```

### `RAW-SQL-262` ? static literal
**Source/function:** `tests/db/test_diagnostics.py:235` (test_diagnostics_runtime_platform_cooldowns)
**Bind markers:** `key`

```sql
UPDATE platform
            SET strategy_cooldown_until = now() + interval '10 minutes',
                strategy_next_at = now() + interval '2 seconds'
            WHERE key = :key
```

### `RAW-SQL-263` ? static literal
**Source/function:** `tests/db/test_greenhouse_ingestion.py:174` (test_tenants_and_queue_ownership)
**Bind markers:** `id`, `token`

```sql
UPDATE source SET claimed_task_token = :token WHERE id = :id
```

### `RAW-SQL-264` ? static literal
**Source/function:** `tests/db/test_invariants.py:58` (test_platform)
**Bind markers:** none

```sql
Create a test platform.
```

### `RAW-SQL-265` ? static literal
**Source/function:** `tests/db/test_invariants.py:78` (test_source)
**Bind markers:** none

```sql
Create a test source (tenant).
```

### `RAW-SQL-266` ? static literal
**Source/function:** `tests/db/test_invariants.py:356` (test_occurrence_delete_triggers_liveness); `tests/db/test_invariants.py:374` (test_occurrence_delete_triggers_liveness)
**Bind markers:** none

```sql
Delete Live Job
```

### `RAW-SQL-267` ? static literal
**Source/function:** `tests/db/test_invariants.py:585` (test_liveness_only_validates_affected_jobs); `tests/db/test_invariants.py:602` (test_liveness_only_validates_affected_jobs)
**Bind markers:** none

```sql
With Occ Job
```

### `RAW-SQL-268` ? static literal
**Source/function:** `tests/db/test_invariants.py:645` (test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence.setup_data)
**Bind markers:** none

```sql
Create a platform, source, job with two live occurrences.
```

### `RAW-SQL-269` ? static literal
**Source/function:** `tests/db/test_invariants.py:648` (test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence.setup_data)
**Bind markers:** `display_name`, `key`

```sql
INSERT INTO platform (key, display_name, family, class, wave, transport,
                                      auth_kind, coverage_state, coverage_reason, notes)
                VALUES (:key, :display_name, 'ats', 'C1', 'S3', 'api_json',
                        'none', 'outstanding', 'test', 'test')
                ON CONFLICT (key) DO NOTHING
```

### `RAW-SQL-270` ? static literal
**Source/function:** `tests/db/test_invariants.py:730` (test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence); `tests/db/test_invariants.py:743` (test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence)
**Bind markers:** `id`

```sql
UPDATE job_occurrence SET is_live = false WHERE id = :id
```

### `RAW-SQL-271` ? static literal
**Source/function:** `tests/db/test_invariants.py:768` (test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence)
**Bind markers:** `jid`

```sql
SELECT count(*) FROM job_occurrence WHERE job_id = :jid AND is_live
```

### `RAW-SQL-272` ? static literal
**Source/function:** `tests/db/test_invariants.py:947` (test_closure_candidate_view_logic); `tests/db/test_invariants.py:999` (test_closure_candidate_excludes_incomplete_listing); `tests/db/test_invariants.py:1044` (test_closure_candidate_excludes_failed_fetch); `tests/db/test_invariants.py:1089` (test_closure_candidate_excludes_partial_listing); `tests/db/test_invariants.py:1134` (test_closure_candidate_excludes_fetch_before_stale)
**Bind markers:** none

```sql
SELECT id FROM job_closure_candidates
```

### `RAW-SQL-273` ? static literal
**Source/function:** `tests/db/test_monitoring.py:78` (_insert_claimed_task)
**Bind markers:** `claim_token`, `heartbeat`, `run_id`, `source_id`

```sql
INSERT INTO serverless_task_queue
              (source_id, run_id, claim_token, state, claimed_by, claimed_at,
               heartbeat_at, attempts, max_attempts, next_claim_at, payload)
            VALUES
              (:source_id, :run_id, :claim_token, 'running', 'worker-test',
               now(), :heartbeat, 1, 3, now(), '{}'::jsonb)
```

### `RAW-SQL-274` ? static literal
**Source/function:** `tests/db/test_monitoring.py:101` (_insert_fetch_run)
**Bind markers:** `error_class`, `jobs_found`, `outcome`, `source_id`

```sql
INSERT INTO fetch_run
              (source_id, queue_id, started_at, finished_at, outcome,
               error_class, jobs_found, listing_complete, worker_id)
            VALUES
              (:source_id, NULL, now(), now(), :outcome, :error_class,
               :jobs_found, true, 'worker-test')
```

### `RAW-SQL-275` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:42` (enqueue)
**Bind markers:** `source`

```sql
INSERT INTO serverless_task_queue(source_id,task_kind)
        VALUES (:source,'strategy_refresh') RETURNING id
```

### `RAW-SQL-276` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:85` (admit_again)
**Bind markers:** none

```sql
UPDATE platform SET strategy_next_at=NULL WHERE key='greenhouse'
```

### `RAW-SQL-277` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:88` (admit_again)
**Bind markers:** `id`

```sql
UPDATE source SET backoff_until=NULL, strategy_status=strategy_status-'request_after' WHERE id=:id
```

### `RAW-SQL-278` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:94` (admit_again)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET next_claim_at=now() WHERE source_id=:id
```

### `RAW-SQL-279` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:153` (test_source_block_vs_shared_cooldown)
**Bind markers:** none

```sql
SELECT extract(epoch FROM
            strategy_cooldown_until-clock_timestamp()) FROM platform WHERE key='greenhouse'
```

### `RAW-SQL-280` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:232` (test_interrupted_claim_recovery_and_stale_owner)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET
         heartbeat_at=clock_timestamp()-interval '45 seconds' WHERE id=:id
```

### `RAW-SQL-281` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:237` (test_interrupted_claim_recovery_and_stale_owner)
**Bind markers:** none

```sql
UPDATE platform SET strategy_lease_until=clock_timestamp()-interval '1 second',
                                   strategy_next_at=NULL WHERE key='greenhouse'
```

### `RAW-SQL-282` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:311` (test_independent_connections_compete_for_one_platform)
**Bind markers:** `a`, `b`

```sql
DELETE FROM serverless_task_queue WHERE source_id IN (:a,:b)
```

### `RAW-SQL-283` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:351` (test_strategy_endpoint_failure_boundary); `tests/db/test_strategy_worker.py:423` (test_exact_recovery_with_flag_off)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET max_attempts=1 WHERE id=:id
```

### `RAW-SQL-284` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:403` (test_strategy_endpoint_failure_boundary)
**Bind markers:** `sid`

```sql
SELECT claimed_task_token FROM source WHERE id = :sid
```

### `RAW-SQL-285` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:408` (test_strategy_endpoint_failure_boundary)
**Bind markers:** none

```sql
SELECT strategy_token FROM platform WHERE key='greenhouse'
```

### `RAW-SQL-286` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:412` (test_strategy_endpoint_failure_boundary)
**Bind markers:** `id`

```sql
SELECT state FROM serverless_task_queue WHERE id=:id
```

### `RAW-SQL-287` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:432` (test_exact_recovery_with_flag_off)
**Bind markers:** `id`

```sql
UPDATE serverless_task_queue SET heartbeat_at=now()-interval '1 minute' WHERE id=:id
```

### `RAW-SQL-288` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:450` (test_exact_recovery_with_flag_off)
**Bind markers:** `id`

```sql
SELECT count(*) FROM serverless_execution_log WHERE task_id=:id
```

### `RAW-SQL-289` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:463` (test_recovery_skips_competing_lock)
**Bind markers:** `id`, `token`

```sql
UPDATE serverless_task_queue SET state='running', attempts=1, max_attempts=1,
            claim_token=:token, claimed_by='fixture', claimed_at=now()-interval '1 minute',
            heartbeat_at=now()-interval '1 minute' WHERE id=:id RETURNING run_id
```

### `RAW-SQL-290` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:492` (test_recovery_skips_competing_lock)
**Bind markers:** `id`

```sql
DELETE FROM serverless_execution_log WHERE task_id=:id
```

### `RAW-SQL-291` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:496` (test_recovery_skips_competing_lock)
**Bind markers:** `id`, `sid`

```sql
DELETE FROM serverless_task_queue WHERE id=:id AND source_id=:sid
```

### `RAW-SQL-292` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:515` (test_cancel_database_statement_then_reuse_session.before_execute); `tests/db/test_strategy_worker.py:527` (test_cancel_database_statement_then_reuse_session.query)
**Bind markers:** none

```sql
SELECT pg_sleep(30)
```

### `RAW-SQL-293` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:526` (test_cancel_database_statement_then_reuse_session.query)
**Bind markers:** none

```sql
CREATE TEMP TABLE cancel_probe (id int)
```

### `RAW-SQL-294` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:539` (test_cancel_database_statement_then_reuse_session)
**Bind markers:** none

```sql
SELECT to_regclass('pg_temp.cancel_probe')
```

### `RAW-SQL-295` ? static literal
**Source/function:** `tests/db/test_strategy_worker.py:562` (test_lease_expires_at_final_fence.expire)
**Bind markers:** none

```sql
UPDATE platform SET strategy_lease_until=clock_timestamp()
                                  WHERE key='greenhouse'
```

### `RAW-SQL-296` ? static literal
**Source/function:** `tools/capture.py:264` (build_parser)
**Bind markers:** none

```sql
Show what would be captured without making request
```

### `RAW-SQL-297` ? static literal
**Source/function:** `tools/replay.py:353` (create_replay_context)
**Bind markers:** none

```sql
Create an AsyncClient configured with replay transport for a specific fixture.
```

### Catalog boundary

This literal appendix resolves statically present SQL text only. It intentionally does not rewrite string concatenation, interpolate f-strings, infer connection role, or label a statement as captured. Query execution frequency, selected result handling, actual driver types, and trigger side effects must be read from the listed function/callsite; where that cannot be established statically it remains unresolved.

## PostgreSQL-dialect ORM statement variants
The following complete parameterized SQL is compiled from `_fetch_candidate_batch` with SQLAlchemy and the PostgreSQL dialect using named binds. Filter samples are synthetic. These are compilations of source-built statements, not wire captures or executed SQL; the ORM runtime-expanding `IN` values are expanded for the listed sample allowlist.

### `APP-SEARCH-01` compiled variant 1: `newest_base`

**Function:** `src/jobindex/db/search.py::_fetch_candidate_batch` / `search_canonical_jobs`. **Execution:** one bounded batch per search loop iteration. **Parameters:** `apply_urls_1`, `concat_1`, `concat_2_1`, `concat_2_2`, `concat_3`, `concat_4_1`, `concat_4_2`, `param_1`, `replace_1`, `replace_2`, `replace_3`, `replace_4`, `replace_5`, `replace_6`, `replace_7`, `replace_8`, `status_1`. Values use declared mapped column types, SQLAlchemy-inferred expression types, and explicit types where the dialect emits them. **Tables:** job, job_occurrence, source. **Existing index candidates:** `job_open_liveness`, `job_sort`, `job_status_sort`, `occurrence_job_live`, `job_company_trgm`, `job_location_trgm`; planner use is unverified.

```sql
SELECT job.id, job.origin_source_id, job.title, job.company, job.company_normalized, job.city_raw, job.region_raw, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.status, job.is_canonical, job.sort_at, NULL AS search_rank
FROM job
WHERE job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key) IN (:concat_4_1::VARCHAR, :concat_4_2::VARCHAR))) ORDER BY job.sort_at DESC, job.id DESC
 LIMIT :param_1::INTEGER
```

### `APP-SEARCH-01` compiled variant 2: `newest_all_filters_fuzzy_company`

**Function:** `src/jobindex/db/search.py::_fetch_candidate_batch` / `search_canonical_jobs`. **Execution:** one bounded batch per search loop iteration. **Parameters:** `apply_urls_1`, `coalesce_1`, `coalesce_10`, `coalesce_2`, `coalesce_3`, `coalesce_4`, `coalesce_5`, `coalesce_6`, `coalesce_7`, `coalesce_8`, `coalesce_9`, `company_1`, `company_normalized_1`, `concat_1`, `concat_10`, `concat_11`, `concat_12_1`, `concat_12_2`, `concat_2_1`, `concat_2_2`, `concat_3`, `concat_4_1`, `concat_4_2`, `concat_5`, `concat_6`, `concat_7`, `concat_8`, `concat_9`, `employment_type_1`, `location_raw_1`, `location_raw_2`, `param_1`, `plainto_tsquery_1`, `plainto_tsquery_2`, `platform_key_1`, `posted_at_1`, `remote_status_1`, `replace_1`, `replace_10`, `replace_11`, `replace_12`, `replace_2`, `replace_3`, `replace_4`, `replace_5`, `replace_6`, `replace_7`, `replace_8`, `replace_9`, `salary_currency_1`, `salary_min_1`, `salary_period_1`, `similarity_1`, `similarity_2`, `similarity_3`, `similarity_4`, `similarity_5`, `similarity_6`, `similarity_7`, `similarity_8`, `status_1`, `status_2`, `to_tsvector_1`. Values use declared mapped column types, SQLAlchemy-inferred expression types, and explicit types where the dialect emits them. **Tables:** job, job_occurrence, source. **Existing index candidates:** `job_open_liveness`, `job_sort`, `job_status_sort`, `occurrence_job_live`, `job_company_trgm`, `job_location_trgm`; planner use is unverified.

```sql
SELECT job.id, job.origin_source_id, job.title, job.company, job.company_normalized, job.city_raw, job.region_raw, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.status, job.is_canonical, job.sort_at, NULL AS search_rank
FROM job
WHERE job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key) IN (:concat_4_1::VARCHAR, :concat_4_2::VARCHAR))) AND ((to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_5::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_6::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_7::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_8::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_9::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_10::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))) @@ plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) OR (job.location_raw % :location_raw_1::VARCHAR) OR (job.company % :company_1::VARCHAR)) AND (job.company_normalized = :company_normalized_1::VARCHAR OR similarity(job.company_normalized, :similarity_1::VARCHAR) >= :similarity_2) AND (similarity(coalesce(job.city_raw, :coalesce_8::VARCHAR), :similarity_3::VARCHAR) >= :similarity_4 OR similarity(coalesce(job.region_raw, :coalesce_9::VARCHAR), :similarity_5::VARCHAR) >= :similarity_6 OR similarity(coalesce(job.country_code, :coalesce_10::VARCHAR), :similarity_7::VARCHAR) >= :similarity_8 OR (job.location_raw % :location_raw_2::VARCHAR)) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_2 ON job_2.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_2.id = job.id OR job_2.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND source.platform_key = :platform_key_1::VARCHAR AND concat(replace(replace(source.platform_key, :replace_9::VARCHAR, :replace_10::VARCHAR), :replace_11::VARCHAR, :replace_12::VARCHAR), :concat_11::VARCHAR, source.tenant_key) IN (:concat_12_1::VARCHAR, :concat_12_2::VARCHAR))) AND job.remote_status = :remote_status_1 AND job.employment_type = :employment_type_1 AND job.salary_currency = :salary_currency_1::VARCHAR AND job.salary_period = :salary_period_1 AND job.salary_min IS NOT NULL AND job.salary_is_estimated IS false AND job.salary_min >= :salary_min_1 AND job.posted_at >= :posted_at_1::TIMESTAMP WITH TIME ZONE AND job.status = :status_2 ORDER BY job.sort_at DESC, job.id DESC
 LIMIT :param_1::INTEGER
```

### `APP-SEARCH-01` compiled variant 3: `newest_all_filters_exact_company_keyset`

**Function:** `src/jobindex/db/search.py::_fetch_candidate_batch` / `search_canonical_jobs`. **Execution:** one bounded batch per search loop iteration. **Parameters:** `apply_urls_1`, `coalesce_1`, `coalesce_10`, `coalesce_2`, `coalesce_3`, `coalesce_4`, `coalesce_5`, `coalesce_6`, `coalesce_7`, `coalesce_8`, `coalesce_9`, `company_1`, `company_normalized_1`, `concat_1`, `concat_10`, `concat_11`, `concat_12_1`, `concat_12_2`, `concat_2_1`, `concat_2_2`, `concat_3`, `concat_4_1`, `concat_4_2`, `concat_5`, `concat_6`, `concat_7`, `concat_8`, `concat_9`, `employment_type_1`, `id_1`, `location_raw_1`, `location_raw_2`, `param_1`, `plainto_tsquery_1`, `plainto_tsquery_2`, `platform_key_1`, `posted_at_1`, `remote_status_1`, `replace_1`, `replace_10`, `replace_11`, `replace_12`, `replace_2`, `replace_3`, `replace_4`, `replace_5`, `replace_6`, `replace_7`, `replace_8`, `replace_9`, `salary_currency_1`, `salary_min_1`, `salary_period_1`, `similarity_1`, `similarity_2`, `similarity_3`, `similarity_4`, `similarity_5`, `similarity_6`, `sort_at_1`, `sort_at_2`, `status_1`, `status_2`, `to_tsvector_1`. Values use declared mapped column types, SQLAlchemy-inferred expression types, and explicit types where the dialect emits them. **Tables:** job, job_occurrence, source. **Existing index candidates:** `job_open_liveness`, `job_sort`, `job_status_sort`, `occurrence_job_live`, `job_company_trgm`, `job_location_trgm`; planner use is unverified.

```sql
SELECT job.id, job.origin_source_id, job.title, job.company, job.company_normalized, job.city_raw, job.region_raw, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.status, job.is_canonical, job.sort_at, NULL AS search_rank
FROM job
WHERE job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key) IN (:concat_4_1::VARCHAR, :concat_4_2::VARCHAR))) AND ((to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_5::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_6::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_7::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_8::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_9::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_10::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))) @@ plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) OR (job.location_raw % :location_raw_1::VARCHAR) OR (job.company % :company_1::VARCHAR)) AND job.company_normalized = :company_normalized_1::VARCHAR AND (similarity(coalesce(job.city_raw, :coalesce_8::VARCHAR), :similarity_1::VARCHAR) >= :similarity_2 OR similarity(coalesce(job.region_raw, :coalesce_9::VARCHAR), :similarity_3::VARCHAR) >= :similarity_4 OR similarity(coalesce(job.country_code, :coalesce_10::VARCHAR), :similarity_5::VARCHAR) >= :similarity_6 OR (job.location_raw % :location_raw_2::VARCHAR)) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_2 ON job_2.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_2.id = job.id OR job_2.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND source.platform_key = :platform_key_1::VARCHAR AND concat(replace(replace(source.platform_key, :replace_9::VARCHAR, :replace_10::VARCHAR), :replace_11::VARCHAR, :replace_12::VARCHAR), :concat_11::VARCHAR, source.tenant_key) IN (:concat_12_1::VARCHAR, :concat_12_2::VARCHAR))) AND job.remote_status = :remote_status_1 AND job.employment_type = :employment_type_1 AND job.salary_currency = :salary_currency_1::VARCHAR AND job.salary_period = :salary_period_1 AND job.salary_min IS NOT NULL AND job.salary_is_estimated IS false AND job.salary_min >= :salary_min_1 AND job.posted_at >= :posted_at_1::TIMESTAMP WITH TIME ZONE AND job.status = :status_2 AND (job.sort_at < :sort_at_1::TIMESTAMP WITH TIME ZONE OR job.sort_at = :sort_at_2::TIMESTAMP WITH TIME ZONE AND job.id < :id_1::UUID) ORDER BY job.sort_at DESC, job.id DESC
 LIMIT :param_1::INTEGER
```

### `APP-SEARCH-01` compiled variant 4: `relevance_all_filters`

**Function:** `src/jobindex/db/search.py::_fetch_candidate_batch` / `search_canonical_jobs`. **Execution:** one bounded batch per search loop iteration. **Parameters:** `apply_urls_1`, `coalesce_1`, `coalesce_10`, `coalesce_11`, `coalesce_12`, `coalesce_13`, `coalesce_14`, `coalesce_15`, `coalesce_16`, `coalesce_17`, `coalesce_2`, `coalesce_3`, `coalesce_4`, `coalesce_5`, `coalesce_6`, `coalesce_7`, `coalesce_8`, `coalesce_9`, `company_1`, `company_normalized_1`, `concat_1`, `concat_10_1`, `concat_10_2`, `concat_11`, `concat_12`, `concat_13`, `concat_14`, `concat_15`, `concat_16`, `concat_17`, `concat_18_1`, `concat_18_2`, `concat_2`, `concat_3`, `concat_4`, `concat_5`, `concat_6`, `concat_7`, `concat_8_1`, `concat_8_2`, `concat_9`, `employment_type_1`, `location_raw_1`, `location_raw_2`, `param_1`, `plainto_tsquery_1`, `plainto_tsquery_2`, `plainto_tsquery_3`, `plainto_tsquery_4`, `platform_key_1`, `posted_at_1`, `remote_status_1`, `replace_1`, `replace_10`, `replace_11`, `replace_12`, `replace_2`, `replace_3`, `replace_4`, `replace_5`, `replace_6`, `replace_7`, `replace_8`, `replace_9`, `salary_currency_1`, `salary_min_1`, `salary_period_1`, `similarity_1`, `similarity_2`, `similarity_3`, `similarity_4`, `similarity_5`, `similarity_6`, `similarity_7`, `similarity_8`, `status_1`, `status_2`, `to_tsvector_1`, `to_tsvector_2`. Values use declared mapped column types, SQLAlchemy-inferred expression types, and explicit types where the dialect emits them. **Tables:** job, job_occurrence, source. **Existing index candidates:** `job_open_liveness`, `job_sort`, `job_status_sort`, `occurrence_job_live`, `job_company_trgm`, `job_location_trgm`; planner use is unverified.

```sql
SELECT job.id, job.origin_source_id, job.title, job.company, job.company_normalized, job.city_raw, job.region_raw, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.status, job.is_canonical, job.sort_at, ts_rank_cd(to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_1::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_2::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_3::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_4::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_5::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_6::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))), plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) AS search_rank
FROM job
WHERE job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_7::VARCHAR, source.tenant_key) IN (:concat_8_1::VARCHAR, :concat_8_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_9::VARCHAR, source.tenant_key) IN (:concat_10_1::VARCHAR, :concat_10_2::VARCHAR))) AND ((to_tsvector(:to_tsvector_2::REGCONFIG, concat(coalesce(job.title, :coalesce_8::VARCHAR), :concat_11::VARCHAR, coalesce(job.company, :coalesce_9::VARCHAR), :concat_12::VARCHAR, coalesce(job.company_normalized, :coalesce_10::VARCHAR), :concat_13::VARCHAR, coalesce(job.city_raw, :coalesce_11::VARCHAR), :concat_14::VARCHAR, coalesce(job.region_raw, :coalesce_12::VARCHAR), :concat_15::VARCHAR, coalesce(job.country_code, :coalesce_13::VARCHAR), :concat_16::VARCHAR, coalesce(job.location_raw, :coalesce_14::VARCHAR))) @@ plainto_tsquery(:plainto_tsquery_3::REGCONFIG, :plainto_tsquery_4::VARCHAR)) OR (job.location_raw % :location_raw_1::VARCHAR) OR (job.company % :company_1::VARCHAR)) AND (job.company_normalized = :company_normalized_1::VARCHAR OR similarity(job.company_normalized, :similarity_1::VARCHAR) >= :similarity_2) AND (similarity(coalesce(job.city_raw, :coalesce_15::VARCHAR), :similarity_3::VARCHAR) >= :similarity_4 OR similarity(coalesce(job.region_raw, :coalesce_16::VARCHAR), :similarity_5::VARCHAR) >= :similarity_6 OR similarity(coalesce(job.country_code, :coalesce_17::VARCHAR), :similarity_7::VARCHAR) >= :similarity_8 OR (job.location_raw % :location_raw_2::VARCHAR)) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_2 ON job_2.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_2.id = job.id OR job_2.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND source.platform_key = :platform_key_1::VARCHAR AND concat(replace(replace(source.platform_key, :replace_9::VARCHAR, :replace_10::VARCHAR), :replace_11::VARCHAR, :replace_12::VARCHAR), :concat_17::VARCHAR, source.tenant_key) IN (:concat_18_1::VARCHAR, :concat_18_2::VARCHAR))) AND job.remote_status = :remote_status_1 AND job.employment_type = :employment_type_1 AND job.salary_currency = :salary_currency_1::VARCHAR AND job.salary_period = :salary_period_1 AND job.salary_min IS NOT NULL AND job.salary_is_estimated IS false AND job.salary_min >= :salary_min_1 AND job.posted_at >= :posted_at_1::TIMESTAMP WITH TIME ZONE AND job.status = :status_2 ORDER BY search_rank DESC, job.sort_at DESC, job.id DESC
 LIMIT :param_1::INTEGER
```

### `APP-SEARCH-01` compiled variant 5: `relevance_all_filters_keyset`

**Function:** `src/jobindex/db/search.py::_fetch_candidate_batch` / `search_canonical_jobs`. **Execution:** one bounded batch per search loop iteration. **Parameters:** `apply_urls_1`, `coalesce_1`, `coalesce_10`, `coalesce_11`, `coalesce_12`, `coalesce_13`, `coalesce_14`, `coalesce_15`, `coalesce_16`, `coalesce_17`, `coalesce_2`, `coalesce_3`, `coalesce_4`, `coalesce_5`, `coalesce_6`, `coalesce_7`, `coalesce_8`, `coalesce_9`, `company_1`, `company_normalized_1`, `concat_1`, `concat_10_1`, `concat_10_2`, `concat_11`, `concat_12`, `concat_13`, `concat_14`, `concat_15`, `concat_16`, `concat_17`, `concat_18_1`, `concat_18_2`, `concat_2`, `concat_3`, `concat_4`, `concat_5`, `concat_6`, `concat_7`, `concat_8_1`, `concat_8_2`, `concat_9`, `employment_type_1`, `id_1`, `last_rank`, `location_raw_1`, `location_raw_2`, `param_1`, `plainto_tsquery_1`, `plainto_tsquery_2`, `plainto_tsquery_3`, `plainto_tsquery_4`, `platform_key_1`, `posted_at_1`, `remote_status_1`, `replace_1`, `replace_10`, `replace_11`, `replace_12`, `replace_2`, `replace_3`, `replace_4`, `replace_5`, `replace_6`, `replace_7`, `replace_8`, `replace_9`, `salary_currency_1`, `salary_min_1`, `salary_period_1`, `similarity_1`, `similarity_2`, `similarity_3`, `similarity_4`, `similarity_5`, `similarity_6`, `similarity_7`, `similarity_8`, `sort_at_1`, `sort_at_2`, `status_1`, `status_2`, `to_tsvector_1`, `to_tsvector_2`. Values use declared mapped column types, SQLAlchemy-inferred expression types, and explicit types where the dialect emits them. **Tables:** job, job_occurrence, source. **Existing index candidates:** `job_open_liveness`, `job_sort`, `job_status_sort`, `occurrence_job_live`, `job_company_trgm`, `job_location_trgm`; planner use is unverified.

```sql
SELECT job.id, job.origin_source_id, job.title, job.company, job.company_normalized, job.city_raw, job.region_raw, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.status, job.is_canonical, job.sort_at, ts_rank_cd(to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_1::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_2::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_3::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_4::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_5::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_6::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))), plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) AS search_rank
FROM job
WHERE job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_7::VARCHAR, source.tenant_key) IN (:concat_8_1::VARCHAR, :concat_8_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_9::VARCHAR, source.tenant_key) IN (:concat_10_1::VARCHAR, :concat_10_2::VARCHAR))) AND ((to_tsvector(:to_tsvector_2::REGCONFIG, concat(coalesce(job.title, :coalesce_8::VARCHAR), :concat_11::VARCHAR, coalesce(job.company, :coalesce_9::VARCHAR), :concat_12::VARCHAR, coalesce(job.company_normalized, :coalesce_10::VARCHAR), :concat_13::VARCHAR, coalesce(job.city_raw, :coalesce_11::VARCHAR), :concat_14::VARCHAR, coalesce(job.region_raw, :coalesce_12::VARCHAR), :concat_15::VARCHAR, coalesce(job.country_code, :coalesce_13::VARCHAR), :concat_16::VARCHAR, coalesce(job.location_raw, :coalesce_14::VARCHAR))) @@ plainto_tsquery(:plainto_tsquery_3::REGCONFIG, :plainto_tsquery_4::VARCHAR)) OR (job.location_raw % :location_raw_1::VARCHAR) OR (job.company % :company_1::VARCHAR)) AND (job.company_normalized = :company_normalized_1::VARCHAR OR similarity(job.company_normalized, :similarity_1::VARCHAR) >= :similarity_2) AND (similarity(coalesce(job.city_raw, :coalesce_15::VARCHAR), :similarity_3::VARCHAR) >= :similarity_4 OR similarity(coalesce(job.region_raw, :coalesce_16::VARCHAR), :similarity_5::VARCHAR) >= :similarity_6 OR similarity(coalesce(job.country_code, :coalesce_17::VARCHAR), :similarity_7::VARCHAR) >= :similarity_8 OR (job.location_raw % :location_raw_2::VARCHAR)) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_2 ON job_2.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_2.id = job.id OR job_2.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND source.platform_key = :platform_key_1::VARCHAR AND concat(replace(replace(source.platform_key, :replace_9::VARCHAR, :replace_10::VARCHAR), :replace_11::VARCHAR, :replace_12::VARCHAR), :concat_17::VARCHAR, source.tenant_key) IN (:concat_18_1::VARCHAR, :concat_18_2::VARCHAR))) AND job.remote_status = :remote_status_1 AND job.employment_type = :employment_type_1 AND job.salary_currency = :salary_currency_1::VARCHAR AND job.salary_period = :salary_period_1 AND job.salary_min IS NOT NULL AND job.salary_is_estimated IS false AND job.salary_min >= :salary_min_1 AND job.posted_at >= :posted_at_1::TIMESTAMP WITH TIME ZONE AND job.status = :status_2 AND (ts_rank_cd(to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_1::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_2::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_3::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_4::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_5::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_6::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))), plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) < :last_rank OR ts_rank_cd(to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_1::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_2::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_3::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_4::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_5::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_6::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))), plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) = :last_rank AND job.sort_at < :sort_at_1::TIMESTAMP WITH TIME ZONE OR ts_rank_cd(to_tsvector(:to_tsvector_1::REGCONFIG, concat(coalesce(job.title, :coalesce_1::VARCHAR), :concat_1::VARCHAR, coalesce(job.company, :coalesce_2::VARCHAR), :concat_2::VARCHAR, coalesce(job.company_normalized, :coalesce_3::VARCHAR), :concat_3::VARCHAR, coalesce(job.city_raw, :coalesce_4::VARCHAR), :concat_4::VARCHAR, coalesce(job.region_raw, :coalesce_5::VARCHAR), :concat_5::VARCHAR, coalesce(job.country_code, :coalesce_6::VARCHAR), :concat_6::VARCHAR, coalesce(job.location_raw, :coalesce_7::VARCHAR))), plainto_tsquery(:plainto_tsquery_1::REGCONFIG, :plainto_tsquery_2::VARCHAR)) = :last_rank AND job.sort_at = :sort_at_2::TIMESTAMP WITH TIME ZONE AND job.id < :id_1::UUID) ORDER BY search_rank DESC, job.sort_at DESC, job.id DESC
 LIMIT :param_1::INTEGER
```

### Filter variants represented

The full-filter compilations include keyword FTS/trigram, exact and similarity company branches, location similarity/operator fallback, platform membership, remote, employment type, salary floor/currency/period/non-estimated checks, posted-after, status, approved-source visibility, and both newest/relevance orderings. Keyset forms include `(sort_at,id)` and `(rank,sort_at,id)`. Arbitrary combinations and allowlist lengths are not a finite source inventory; no claim is made that these five compiled samples exhaust runtime SQL variants.

## Additional PostgreSQL-dialect ORM compilations
These statements were captured from the named SQLAlchemy source builders using fake result/session objects, then compiled with the PostgreSQL dialect. No SQL was sent to a database. Static example IDs and bound values are synthetic. For each statement, its existing `APP-*` ID is retained; compile output represents this one shape only.

### `APP-SEARCH-02 get_canonical_job`

**Exact source/function:** `src/jobindex/db/search.py::get_canonical_job`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT job.id, job.origin_source_id, job.title, job.company, job.company_normalized, job.city_raw, job.region_raw, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.status, job.is_canonical, job.sort_at
FROM job
WHERE job.id = :id_1::UUID AND job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_1.id = job.id OR job_1.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key) IN (:concat_4_1::VARCHAR, :concat_4_2::VARCHAR)))
```

### `APP-SEARCH-03 get_occurrences_for_jobs`

**Exact source/function:** `src/jobindex/db/search.py::get_occurrences_for_jobs`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT job.id, job_occurrence.id AS id_1, job_occurrence.job_id, job_occurrence.source_id, job_occurrence.source_url, job_occurrence.apply_urls, job_occurrence.apply_url, job_occurrence.title_as_posted, job_occurrence.location_as_posted, job_occurrence.first_seen_at, job_occurrence.last_seen_at, job_occurrence.is_live, source.id AS id_2, source.platform_key, source.tenant_key, source.display_name, source.entry_url, platform.key, platform.display_name AS display_name_1
FROM job JOIN job AS job_1 ON job_1.id = job.id OR job_1.cluster_id = job.cluster_id JOIN job_occurrence ON job_occurrence.job_id = job_1.id JOIN source ON job_occurrence.source_id = source.id JOIN platform ON source.platform_key = platform.key
WHERE job.id IN (:id_3_1::UUID) AND job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_2 ON job_2.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_2.id = job.id OR job_2.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key) IN (:concat_4_1::VARCHAR, :concat_4_2::VARCHAR))) AND concat(replace(replace(source.platform_key, :replace_9::VARCHAR, :replace_10::VARCHAR), :replace_11::VARCHAR, :replace_12::VARCHAR), :concat_5::VARCHAR, source.tenant_key) IN (:concat_6_1::VARCHAR, :concat_6_2::VARCHAR) ORDER BY job.id, job_occurrence.source_id = job.origin_source_id DESC, job_occurrence.first_seen_at, job_occurrence.id
```

### `APP-SEARCH-04 count_live_occurrences_for_sources`

**Exact source/function:** `src/jobindex/db/search.py::count_live_occurrences_for_sources`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) AS source_key, count(job_occurrence.id) AS cnt
FROM source JOIN job_occurrence ON job_occurrence.source_id = source.id
WHERE job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_2::VARCHAR, source.tenant_key) IN (:concat_3_1::VARCHAR) GROUP BY source_key
```

### `APP-SEARCH-05 list_approved_sources`

**Exact source/function:** `src/jobindex/db/search.py::list_approved_sources`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT source.id, source.platform_key, source.tenant_key, source.display_name, source.entry_url, platform.key, platform.display_name AS display_name_1, job_occurrence.source_url, job_occurrence.apply_urls
FROM source JOIN platform ON source.platform_key = platform.key JOIN job_occurrence ON job_occurrence.source_id = source.id JOIN job AS job_1 ON job_1.id = job_occurrence.job_id JOIN job ON job_1.id = job.id OR job_1.cluster_id = job.cluster_id
WHERE concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR) AND job_occurrence.is_live IS true AND job.status = :status_1 AND job.is_canonical IS true AND (EXISTS (SELECT source.id
FROM source
WHERE source.id = job.origin_source_id AND concat(replace(replace(source.platform_key, :replace_5::VARCHAR, :replace_6::VARCHAR), :replace_7::VARCHAR, :replace_8::VARCHAR), :concat_3::VARCHAR, source.tenant_key) IN (:concat_4_1::VARCHAR, :concat_4_2::VARCHAR))) AND (EXISTS (SELECT job_occurrence.id
FROM job_occurrence JOIN job AS job_2 ON job_2.id = job_occurrence.job_id JOIN source ON job_occurrence.source_id = source.id
WHERE (job_2.id = job.id OR job_2.cluster_id = job.cluster_id) AND job_occurrence.is_live IS true AND job_occurrence.apply_urls[:apply_urls_1::INTEGER] IS NOT NULL AND concat(replace(replace(source.platform_key, :replace_9::VARCHAR, :replace_10::VARCHAR), :replace_11::VARCHAR, :replace_12::VARCHAR), :concat_5::VARCHAR, source.tenant_key) IN (:concat_6_1::VARCHAR, :concat_6_2::VARCHAR))) ORDER BY concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key), job_occurrence.first_seen_at, job_occurrence.id
```

### `APP-SEARCH-06 published_platform_count`

**Exact source/function:** `src/jobindex/db/search.py::published_platform_count`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT count(distinct(source.platform_key)) AS count_1
FROM source
WHERE concat(replace(replace(source.platform_key, :replace_1::VARCHAR, :replace_2::VARCHAR), :replace_3::VARCHAR, :replace_4::VARCHAR), :concat_1::VARCHAR, source.tenant_key) IN (:concat_2_1::VARCHAR, :concat_2_2::VARCHAR) AND source.platform_key IN (:platform_key_1_1::VARCHAR, :platform_key_1_2::VARCHAR, :platform_key_1_3::VARCHAR, :platform_key_1_4::VARCHAR, :platform_key_1_5::VARCHAR, :platform_key_1_6::VARCHAR, :platform_key_1_7::VARCHAR, :platform_key_1_8::VARCHAR, :platform_key_1_9::VARCHAR, :platform_key_1_10::VARCHAR, :platform_key_1_11::VARCHAR, :platform_key_1_12::VARCHAR, :platform_key_1_13::VARCHAR, :platform_key_1_14::VARCHAR, :platform_key_1_15::VARCHAR, :platform_key_1_16::VARCHAR, :platform_key_1_17::VARCHAR, :platform_key_1_18::VARCHAR, :platform_key_1_19::VARCHAR, :platform_key_1_20::VARCHAR, :platform_key_1_21::VARCHAR, :platform_key_1_22::VARCHAR, :platform_key_1_23::VARCHAR, :platform_key_1_24::VARCHAR, :platform_key_1_25::VARCHAR, :platform_key_1_26::VARCHAR, :platform_key_1_27::VARCHAR, :platform_key_1_28::VARCHAR, :platform_key_1_29::VARCHAR, :platform_key_1_30::VARCHAR, :platform_key_1_31::VARCHAR, :platform_key_1_32::VARCHAR, :platform_key_1_33::VARCHAR, :platform_key_1_34::VARCHAR, :platform_key_1_35::VARCHAR, :platform_key_1_36::VARCHAR, :platform_key_1_37::VARCHAR, :platform_key_1_38::VARCHAR, :platform_key_1_39::VARCHAR, :platform_key_1_40::VARCHAR, :platform_key_1_41::VARCHAR, :platform_key_1_42::VARCHAR, :platform_key_1_43::VARCHAR, :platform_key_1_44::VARCHAR, :platform_key_1_45::VARCHAR, :platform_key_1_46::VARCHAR, :platform_key_1_47::VARCHAR, :platform_key_1_48::VARCHAR, :platform_key_1_49::VARCHAR, :platform_key_1_50::VARCHAR, :platform_key_1_51::VARCHAR, :platform_key_1_52::VARCHAR, :platform_key_1_53::VARCHAR, :platform_key_1_54::VARCHAR, :platform_key_1_55::VARCHAR, :platform_key_1_56::VARCHAR, :platform_key_1_57::VARCHAR, :platform_key_1_58::VARCHAR, :platform_key_1_59::VARCHAR, :platform_key_1_60::VARCHAR, :platform_key_1_61::VARCHAR, :platform_key_1_62::VARCHAR, :platform_key_1_63::VARCHAR, :platform_key_1_64::VARCHAR, :platform_key_1_65::VARCHAR, :platform_key_1_66::VARCHAR, :platform_key_1_67::VARCHAR, :platform_key_1_68::VARCHAR, :platform_key_1_69::VARCHAR, :platform_key_1_70::VARCHAR, :platform_key_1_71::VARCHAR, :platform_key_1_72::VARCHAR, :platform_key_1_73::VARCHAR, :platform_key_1_74::VARCHAR, :platform_key_1_75::VARCHAR, :platform_key_1_76::VARCHAR, :platform_key_1_77::VARCHAR, :platform_key_1_78::VARCHAR)
```

### `APP-REG-01 register_board insert`

**Exact source/function:** `src/jobindex/db/greenhouse.py::register_board`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
INSERT INTO source (platform_key, tenant_key, entry_url, transport_class, connector, enabled) VALUES (:platform_key::VARCHAR, :tenant_key::VARCHAR, :entry_url::VARCHAR, :transport_class, :connector::VARCHAR, :enabled) ON CONFLICT ON CONSTRAINT source_tenant DO NOTHING RETURNING source.id
```

### `APP-INGEST ORM statement 1`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::persist_greenhouse_posts`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT job.id, job.origin_source_id, job.origin_external_id, job.title, job.company, job.company_normalized, job.company_domain, job.apply_host, job.description_html, job.description_text, job.content_hash, job.city_raw, job.city_key, job.region_raw, job.region_key, job.country_code, job.location_raw, job.remote_status, job.employment_type, job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_raw, job.salary_is_estimated, job.posted_at, job.first_seen_at, job.last_checked_at, job.last_changed_at, job.status, job.stale_since_at, job.closure_evidence_kind, job.closure_evidence_at, job.cluster_id, job.is_canonical, job.merged_into_job_id, job.sort_at, job.search_tsv, job.created_at, job.updated_at
FROM job
WHERE job.origin_source_id = :origin_source_id_1::UUID FOR UPDATE
```

### `APP-INGEST ORM statement 2`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::persist_greenhouse_posts`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT job_occurrence.id, job_occurrence.job_id, job_occurrence.source_id, job_occurrence.fetch_run_id, job_occurrence.external_id, job_occurrence.source_url, job_occurrence.apply_urls, job_occurrence.apply_url, job_occurrence.title_as_posted, job_occurrence.location_as_posted, job_occurrence.salary_raw_as_posted, job_occurrence.raw_payload_ref, job_occurrence.raw_payload, job_occurrence.first_seen_at, job_occurrence.last_seen_at, job_occurrence.last_verified_at, job_occurrence.last_verification_status, job_occurrence.is_live
FROM job_occurrence
WHERE job_occurrence.source_id = :source_id_1::UUID FOR UPDATE
```

### `APP-INGEST ORM statement 3`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::persist_greenhouse_posts`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT job_occurrence.job_id
FROM job_occurrence JOIN job ON job.id = job_occurrence.job_id
WHERE job.origin_source_id = :origin_source_id_1::UUID AND job_occurrence.is_live IS true
```

### `APP-INGEST ORM statement 4`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::persist_greenhouse_posts`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT c.id FROM job_closure_candidates c JOIN job j ON j.id = c.id WHERE j.origin_source_id = :source
```

### `APP-COVER-01 coverage query`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::ingest_greenhouse`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT source.platform_key, source.tenant_key, fetch_run.id, fetch_run.started_at, fetch_run.finished_at, job_occurrence.job_id, job_occurrence.last_seen_at
FROM source JOIN fetch_run ON fetch_run.source_id = source.id JOIN job_occurrence ON job_occurrence.fetch_run_id = fetch_run.id AND job_occurrence.source_id = fetch_run.source_id
WHERE fetch_run.outcome = :outcome_1 AND fetch_run.finished_at IS NOT NULL AND fetch_run.listing_complete IS true AND fetch_run.jobs_found > :jobs_found_1::INTEGER AND job_occurrence.is_live IS true ORDER BY source.platform_key, source.tenant_key, fetch_run.started_at, job_occurrence.last_seen_at, job_occurrence.job_id
```

### `APP-COVER-02 coverage query`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::ingest_greenhouse`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT source.platform_key, source.tenant_key, source.health, source.consecutive_failures
FROM source
WHERE source.health IN (:health_1_1, :health_1_2) OR source.consecutive_failures > :consecutive_failures_1::INTEGER ORDER BY source.platform_key, source.tenant_key
```

### `APP-INGEST-04 eligible source FOR UPDATE SKIP LOCKED`

**Exact source/function:** `src/jobindex/db/greenhouse_ingestion.py::ingest_greenhouse`. **Compilation:** PostgreSQL dialect, named binds; representative parameter values were not rendered. **Execution frequency:** as described by its preserved ID above. **Returned columns:** encoded below. **Bound types:** compiled from model metadata; values remain placeholders. **Indexes:** see the existing index analysis in the corresponding `APP-*` entry; planner use is not asserted.

```sql
SELECT source.id, source.platform_key, source.tenant_key, source.display_name, source.entry_url, source.discovery_url, source.discovered_via, source.tenant_status, source.transport_class, source.connector, source.refresh_tier, source.health, source.consecutive_failures, source.expected_min_jobs, source.last_success_at, source.last_attempt_at, source.next_due_at, source.backoff_until, source.robots_note, source.tos_note, source.rate_limit_rps, source.max_concurrency, source.enabled, source.config, source.created_at, source.updated_at, source.strategy_checkpoint, source.strategy_status
FROM source
WHERE source.id = :id_1::UUID AND source.platform_key = :platform_key_1::VARCHAR AND source.connector = :connector_1::VARCHAR AND source.enabled IS true AND (source.health NOT IN (:health_1_1, :health_1_2)) AND (source.backoff_until IS NULL OR source.backoff_until <= now()) AND source.tenant_status = :tenant_status_1 AND claimed_task_token IS NULL FOR UPDATE SKIP LOCKED
```

## Complete compiled queue claim statements
The queue claim SQL is generated by `_claim_sql` and is a runtime template, not a literal string constant. The following two complete strings were compiled from `CLAIM_BATCH_SQL` and `STRATEGY_CLAIM_SQL` with SQLAlchemy?s PostgreSQL dialect. They are static compiler output, not captured driver SQL or executed queries. Bind types: `worker_id` text and `batch_size` integer; strategy caller bounds batch size to 1.

### `APP-QUEUE-01` ? refresh task claim

**Source/function:** `src/jobindex/cloud/queue.py::_claim_sql` and `claim_batch`. **Frequency:** each worker batch claim. **Tables:** serverless_task_queue, source. **Indexes:** `serverless_task_pending`, `serverless_task_one_live_per_source`; query plan not observed.

```sql
WITH claimed AS (
    UPDATE serverless_task_queue q
    SET state = 'running',
        claim_token = gen_random_uuid(),
        claimed_by = :worker_id,
        claimed_at = now(),
        heartbeat_at = now(),
        attempts = q.attempts + 1
    WHERE q.id IN (
        SELECT q2.id
        FROM serverless_task_queue q2
        WHERE q2.state = 'pending'
          AND q2.next_claim_at <= now()
          AND q2.task_kind <> 'strategy_refresh'
        ORDER BY q2.next_claim_at ASC, q2.id
        FOR UPDATE OF q2 SKIP LOCKED
        LIMIT :batch_size
    )
    RETURNING q.id, q.source_id, q.run_id, q.claim_token, q.task_kind, q.payload,
              q.attempts, q.max_attempts
)
UPDATE source s
SET claimed_task_token = c.claim_token
FROM claimed c
WHERE s.id = c.source_id
RETURNING c.id, c.source_id, c.run_id, c.claim_token, c.task_kind, c.payload,
          c.attempts, c.max_attempts
```

### `APP-QUEUE-02` ? strategy task claim

**Source/function:** `src/jobindex/cloud/queue.py::_claim_sql` and `claim_batch`. **Frequency:** each worker batch claim. **Tables:** serverless_task_queue, source, platform. **Indexes:** `serverless_task_pending`, `serverless_task_one_live_per_source`; query plan not observed.

```sql
WITH claimed AS (
    UPDATE serverless_task_queue q
    SET state = 'running',
        claim_token = gen_random_uuid(),
        claimed_by = :worker_id,
        claimed_at = now(),
        heartbeat_at = now(),
        attempts = q.attempts + 1
    WHERE q.id IN (
        SELECT q2.id
        FROM serverless_task_queue q2
        JOIN source s2 ON s2.id = q2.source_id
        JOIN platform p ON p.key = s2.platform_key
        WHERE q2.state = 'pending'
          AND q2.next_claim_at <= now()
          AND q2.task_kind = 'strategy_refresh'
          AND s2.platform_key = 'greenhouse'
          AND s2.connector = 'greenhouse'
          AND s2.tenant_status = 'validated'
          AND s2.health NOT IN ('disabled','open')
          AND s2.entry_url = 'https://job-boards.greenhouse.io/' || s2.tenant_key
          AND s2.config->'strategy_methods' = '["official_api"]'::jsonb
          AND s2.max_concurrency >= 1
          AND s2.rate_limit_rps > 0
          AND s2.expected_min_jobs >= 0
          AND s2.claimed_task_token IS NULL
          AND coalesce(s2.strategy_status->>'health','') <> 'blocked'
          AND coalesce((s2.strategy_status->>'request_after')::double precision, 0)
              <= extract(epoch FROM clock_timestamp())
          AND coalesce(s2.backoff_until, '-infinity') <= clock_timestamp()
          AND coalesce(p.strategy_next_at, '-infinity') <= clock_timestamp()
          AND coalesce(p.strategy_cooldown_until, '-infinity') <= clock_timestamp()
          AND coalesce(p.strategy_lease_until, '-infinity') <= clock_timestamp()
        ORDER BY q2.next_claim_at ASC, q2.id
        FOR NO KEY UPDATE OF q2, s2, p SKIP LOCKED
        LIMIT :batch_size
    )
    RETURNING q.id, q.source_id, q.run_id, q.claim_token, q.task_kind, q.payload,
              q.attempts, q.max_attempts
)
UPDATE source s
SET claimed_task_token = c.claim_token
FROM claimed c
WHERE s.id = c.source_id
RETURNING c.id, c.source_id, c.run_id, c.claim_token, c.task_kind, c.payload,
          c.attempts, c.max_attempts
```

## Additional compiled selectors
These statement objects reproduce the ORM expressions at the cited source callsites and were compiled locally with the PostgreSQL dialect; they were not executed. The synthetic source and IDs in the compilation values do not identify real records.

### `APP-REG-01 conflict fallback`

**Exact source/function:** `src/jobindex/db/greenhouse.py::register_board`. **Compilation:** PostgreSQL dialect, named binds. **Frequency/condition:** as described by its preserved query ID; commit selector alone adds `FOR UPDATE SKIP LOCKED`. **Selected columns/tables:** shown in SQL; reads `source`/platform/fetch_run as named by the statement. **Indexes:** primary-key or `source_tenant` unique constraint where predicate matches; no planner claim.

```sql
SELECT source.id
FROM source
WHERE source.platform_key = :platform_key_1::VARCHAR AND source.tenant_key = :tenant_key_1::VARCHAR
```

### `APP-STRATEGY-05 source refresh`

**Exact source/function:** `src/jobindex/cloud/strategy_worker.py::_finish`. **Compilation:** PostgreSQL dialect, named binds. **Frequency/condition:** as described by its preserved query ID; commit selector alone adds `FOR UPDATE SKIP LOCKED`. **Selected columns/tables:** shown in SQL; reads `source`/platform/fetch_run as named by the statement. **Indexes:** primary-key or `source_tenant` unique constraint where predicate matches; no planner claim.

```sql
SELECT source.id, source.platform_key, source.tenant_key, source.display_name, source.entry_url, source.discovery_url, source.discovered_via, source.tenant_status, source.transport_class, source.connector, source.refresh_tier, source.health, source.consecutive_failures, source.expected_min_jobs, source.last_success_at, source.last_attempt_at, source.next_due_at, source.backoff_until, source.robots_note, source.tos_note, source.rate_limit_rps, source.max_concurrency, source.enabled, source.config, source.created_at, source.updated_at, source.strategy_checkpoint, source.strategy_status
FROM source
WHERE source.id = :id_1::UUID
```

### `APP-STRATEGY-05 platform refresh`

**Exact source/function:** `src/jobindex/cloud/strategy_worker.py::_finish`. **Compilation:** PostgreSQL dialect, named binds. **Frequency/condition:** as described by its preserved query ID; commit selector alone adds `FOR UPDATE SKIP LOCKED`. **Selected columns/tables:** shown in SQL; reads `source`/platform/fetch_run as named by the statement. **Indexes:** primary-key or `source_tenant` unique constraint where predicate matches; no planner claim.

```sql
SELECT platform.key, platform.display_name, platform.family, platform.class, platform.wave, platform.transport, platform.auth_kind, platform.coverage_state, platform.coverage_reason, platform.notes, platform.strategy_token, platform.strategy_lease_until, platform.strategy_next_at, platform.strategy_cooldown_until
FROM platform
WHERE platform.key = :key_1::VARCHAR
```

### `APP-STRATEGY-05 fetch-run refresh`

**Exact source/function:** `src/jobindex/cloud/strategy_worker.py::_finish`. **Compilation:** PostgreSQL dialect, named binds. **Frequency/condition:** as described by its preserved query ID; commit selector alone adds `FOR UPDATE SKIP LOCKED`. **Selected columns/tables:** shown in SQL; reads `source`/platform/fetch_run as named by the statement. **Indexes:** primary-key or `source_tenant` unique constraint where predicate matches; no planner claim.

```sql
SELECT fetch_run.id, fetch_run.source_id, fetch_run.queue_id, fetch_run.attempt, fetch_run.started_at, fetch_run.finished_at, fetch_run.outcome, fetch_run.http_status, fetch_run.error_class, fetch_run.error_detail, fetch_run.jobs_found, fetch_run.jobs_new, fetch_run.jobs_unchanged, fetch_run.jobs_rejected, fetch_run.jobs_updated, fetch_run.jobs_stale, fetch_run.jobs_closed, fetch_run.pages_fetched, fetch_run.pages_expected, fetch_run.listing_complete, fetch_run.duration_ms, fetch_run.worker_id
FROM fetch_run
WHERE fetch_run.id = :id_1::UUID
```

### `APP-SCRIPT-01 dry-run selector`

**Exact source/function:** `scripts/ingest_greenhouse_once.py::run_once`. **Compilation:** PostgreSQL dialect, named binds. **Frequency/condition:** as described by its preserved query ID; commit selector alone adds `FOR UPDATE SKIP LOCKED`. **Selected columns/tables:** shown in SQL; reads `source`/platform/fetch_run as named by the statement. **Indexes:** primary-key or `source_tenant` unique constraint where predicate matches; no planner claim.

```sql
SELECT source.id, source.platform_key, source.tenant_key, source.display_name, source.entry_url, source.discovery_url, source.discovered_via, source.tenant_status, source.transport_class, source.connector, source.refresh_tier, source.health, source.consecutive_failures, source.expected_min_jobs, source.last_success_at, source.last_attempt_at, source.next_due_at, source.backoff_until, source.robots_note, source.tos_note, source.rate_limit_rps, source.max_concurrency, source.enabled, source.config, source.created_at, source.updated_at, source.strategy_checkpoint, source.strategy_status
FROM source
WHERE source.id = :id_1::UUID AND source.platform_key = :platform_key_1::VARCHAR AND source.connector = :connector_1::VARCHAR AND source.tenant_key = :tenant_key_1::VARCHAR AND source.entry_url = :entry_url_1::VARCHAR AND source.enabled IS false AND source.tenant_status = :tenant_status_1 AND (source.health NOT IN (__[POSTCOMPILE_health_1])) AND (source.backoff_until IS NULL OR source.backoff_until <= now()) AND claimed_task_token IS NULL
```

### `APP-SCRIPT-01 commit selector`

**Exact source/function:** `scripts/ingest_greenhouse_once.py::run_once`. **Compilation:** PostgreSQL dialect, named binds. **Frequency/condition:** as described by its preserved query ID; commit selector alone adds `FOR UPDATE SKIP LOCKED`. **Selected columns/tables:** shown in SQL; reads `source`/platform/fetch_run as named by the statement. **Indexes:** primary-key or `source_tenant` unique constraint where predicate matches; no planner claim.

```sql
SELECT source.id, source.platform_key, source.tenant_key, source.display_name, source.entry_url, source.discovery_url, source.discovered_via, source.tenant_status, source.transport_class, source.connector, source.refresh_tier, source.health, source.consecutive_failures, source.expected_min_jobs, source.last_success_at, source.last_attempt_at, source.next_due_at, source.backoff_until, source.robots_note, source.tos_note, source.rate_limit_rps, source.max_concurrency, source.enabled, source.config, source.created_at, source.updated_at, source.strategy_checkpoint, source.strategy_status
FROM source
WHERE source.id = :id_1::UUID AND source.platform_key = :platform_key_1::VARCHAR AND source.connector = :connector_1::VARCHAR AND source.tenant_key = :tenant_key_1::VARCHAR AND source.entry_url = :entry_url_1::VARCHAR AND source.enabled IS false AND source.tenant_status = :tenant_status_1 AND (source.health NOT IN (__[POSTCOMPILE_health_1])) AND (source.backoff_until IS NULL OR source.backoff_until <= now()) AND claimed_task_token IS NULL FOR UPDATE SKIP LOCKED
```

## Complete executable APP statement appendix

The entries below supplement the ORM compilations above with source-exact PostgreSQL text for application families whose earlier table only described the shape. They are static source or representative ORM output, not captured database traffic. No plan or measured timing is asserted.

### `APP-DB-01`

**Source/function:** `src/jobindex/db/session.py::check_database`; invoked by readiness paths, one round trip per check. **Parameters:** none. **Selected columns:** scalar integer 1. **WHERE/JOIN/ORDER/LIMIT/locking:** none. **Tables/indexes:** none. **Retrieval:** scalar.

```sql
SELECT 1
```

### `APP-DB-02`

**Source/function:** `src/jobindex/db/search_session.py::get_search_session`; once per search session. **Parameters:** none. **Selected columns:** scalar integer 1. **WHERE/JOIN/ORDER/LIMIT/locking:** none. **Tables/indexes:** none. **Retrieval:** scalar.

```sql
SET TRANSACTION READ ONLY
```

```sql
SELECT 1
```

### `APP-QUEUE-03`

**Source/function:** `src/jobindex/cloud/queue.py::create_fetch_run_started`; once at claim-start for each task. **Parameters:** `queue_id: bigint`, `source_id: uuid`, `worker_id: text`, `claim_token: uuid`. **Selected columns:** fetch-run `id, started_at`. **WHERE:** queue ID/source/ownership/state/token match. **JOIN/ORDER/LIMIT/locking:** `FOR UPDATE OF q`; no join/order/limit. **Tables/indexes:** `fetch_run`, `serverless_task_queue`, queue PK and fetch-run queue foreign key.

```sql
INSERT INTO fetch_run (
    source_id, queue_id, attempt, started_at, outcome, error_class, worker_id
)
SELECT q.source_id, q.id, q.attempts, now(), NULL, 'none', :worker_id
FROM serverless_task_queue q
WHERE q.id = :queue_id AND q.source_id = :source_id
  AND q.state = 'running' AND q.claim_token = :claim_token
FOR UPDATE OF q
RETURNING id, started_at
```

### `APP-QUEUE-04`

**Source/function:** `src/jobindex/cloud/queue.py::finalize_fetch_run`; once per finalized run. **Parameters:** `fetch_run_id: uuid`, `outcome`, `http_status: int/NULL`, `error_class`, `error_detail: text/NULL`, counters, `pages_*`, `listing_complete: boolean`, `duration_ms: int`, `worker_id: text`, `claim_token: uuid`. **Selected columns:** fetch-run `id`. **WHERE:** fence queue attempt/source/ID/state/token and unfinished fetch run. **JOIN/ORDER/LIMIT/locking:** `EXISTS`, correlated queue lock `FOR UPDATE OF q`; no order/limit. **Tables/indexes:** `fetch_run`, queue PK.

```sql
UPDATE fetch_run f
SET finished_at = now(),
    outcome = :outcome,
    http_status = :http_status,
    error_class = :error_class,
    error_detail = :error_detail,
    jobs_found = :jobs_found,
    jobs_new = :jobs_new,
    jobs_updated = :jobs_updated,
    jobs_stale = :jobs_stale,
    jobs_closed = :jobs_closed,
    pages_fetched = :pages_fetched,
    pages_expected = :pages_expected,
    listing_complete = :listing_complete,
    duration_ms = :duration_ms,
    worker_id = :worker_id
WHERE f.id = :fetch_run_id
  AND EXISTS (
      SELECT 1 FROM serverless_task_queue q
      WHERE q.id = f.queue_id
        AND q.source_id = f.source_id
        AND q.attempts = f.attempt
        AND q.state = 'running'
        AND q.claim_token = :claim_token
      FOR UPDATE OF q
  )
  AND f.outcome IS NULL
RETURNING f.id
```

### `APP-QUEUE-05`

**Source/function:** `src/jobindex/cloud/queue.py::update_source_after_run`; once per successful or failed run. **Parameters:** `source_id: uuid`, `claim_token: uuid`, `success: boolean`, `backoff_seconds: int`, `tier_seconds: int`. **Selected columns:** none. **WHERE:** source ID and claim-token fence. **Tables/indexes:** `source`, source primary key. **Locking:** none explicitly.

```sql
UPDATE source
SET last_attempt_at = now(),
    last_success_at = CASE WHEN :success THEN now() ELSE last_success_at END,
    consecutive_failures = CASE WHEN :success THEN 0 ELSE consecutive_failures + 1 END,
    health = CAST(CASE WHEN :success THEN 'healthy' ELSE 'degraded' END AS source_health),
    backoff_until = CASE
        WHEN :success THEN NULL
        ELSE now() + (:backoff_seconds * interval '1 second')
    END,
    next_due_at = CASE
        WHEN :success THEN now() + (:tier_seconds * interval '1 second')
        ELSE LEAST(next_due_at, now() + (:backoff_seconds * interval '1 second'))
    END,
    claimed_task_token = NULL
WHERE id = :source_id
  AND claimed_task_token = :claim_token
```

### `APP-QUEUE-06`

**Source/function:** `src/jobindex/cloud/queue.py::mark_task_succeeded` and `mark_task_failed`; one call per task outcome. **Parameters:** `task_id: bigint`, `claim_token: uuid`, `result: jsonb/NULL`, `error_detail: text/NULL`. **WHERE:** task ID, running state and token. **Tables/indexes:** queue PK and live-task uniqueness. **Locking:** none.

```sql
UPDATE serverless_task_queue
SET state = 'succeeded',
    completed_at = now(),
    result = :result,
    error_detail = NULL
WHERE id = :task_id
  AND state = 'running'
  AND claim_token = :claim_token
```

```sql
UPDATE serverless_task_queue
SET state = 'failed',
    completed_at = now(),
    result = NULL,
    error_detail = :error_detail
WHERE id = :task_id
  AND state = 'running'
  AND claim_token = :claim_token
```

### `APP-QUEUE-07`

**Source/function:** `src/jobindex/cloud/queue.py::retry_task`; once for retryable failed tasks. **Parameters:** `task_id: bigint`, `backoff_seconds: int`. **WHERE:** failed, attempts below maximum. **Selected columns:** returned `id`. **Indexes:** `serverless_task_pending`.

```sql
UPDATE serverless_task_queue
SET state = 'pending',
    claimed_by = NULL,
    claimed_at = NULL,
    heartbeat_at = NULL,
    next_claim_at = now() + (:backoff_seconds * interval '1 second')
WHERE id = :task_id
  AND state = 'failed'
  AND attempts < max_attempts
RETURNING id
```

### `APP-QUEUE-08`

**Source/function:** `src/jobindex/cloud/queue.py::refresh_heartbeat`; heartbeat interval while running. **Parameters:** `task_id: bigint`, `claim_token: uuid`. **WHERE:** running task and token. **Selected columns:** `id`.

```sql
UPDATE serverless_task_queue
SET heartbeat_at = now()
WHERE id = :task_id
  AND state = 'running'
  AND claim_token = :claim_token
RETURNING id
```

### `APP-QUEUE-09`

**Source/function:** `src/jobindex/cloud/queue.py::reclaim_stale_tasks`; worker recovery. **Parameters:** `strategy: boolean`, `only_task: bigint/NULL`, `lease_ttl_seconds: int`, `limit: int`. **Selected columns:** reclaimed ID/source/run/state/token. **WHERE:** running, task-kind matches strategy flag, optional task ID, heartbeat older than TTL. **ORDER/LIMIT:** heartbeat, limit; subquery lock. **Indexes:** `serverless_task_pending`, live unique index.

```sql
WITH reclaimed AS (
    UPDATE serverless_task_queue
    SET state = 'abandoned',
        completed_at = CASE WHEN task_kind='strategy_refresh' THEN now() ELSE completed_at END,
        error_detail = CASE WHEN task_kind='strategy_refresh' THEN 'worker heartbeat expired'
                            ELSE error_detail END,
        claimed_by = NULL,
        claimed_at = NULL,
        heartbeat_at = NULL
    WHERE id IN (
        SELECT id FROM serverless_task_queue
        WHERE state = 'running'
          AND ((task_kind = 'strategy_refresh') = :strategy)
          AND (CAST(:only_task AS bigint) IS NULL OR id = :only_task)
          AND heartbeat_at < now() - (:lease_ttl_seconds * interval '1 second')
        ORDER BY heartbeat_at
        FOR UPDATE SKIP LOCKED
        LIMIT :limit
    )
    RETURNING id, source_id, run_id, claim_token, state
), cleared_sources AS (
    UPDATE source s
    SET claimed_task_token = NULL
    FROM reclaimed r
    WHERE s.id = r.source_id
      AND s.claimed_task_token = r.claim_token
)
SELECT id, source_id, run_id, state, claim_token FROM reclaimed
```

### `APP-QUEUE-10`

**Source/function:** `src/jobindex/cloud/queue.py::abandon_fetch_run`; after stale reclaim. **Parameters:** `task_id: bigint`, `worker_id: text`. **WHERE:** abandoned queue row, queue/fetch-run/source/attempt match, unfinished run. **Tables/indexes:** queue PK, fetch-run source/time and queue/attempt indexes.

```sql
UPDATE fetch_run f
SET outcome = 'abandoned',
    finished_at = now(),
    error_class = 'transient',
    error_detail = 'worker heartbeat expired',
    duration_ms = LEAST(2147483647,
        GREATEST(0, EXTRACT(EPOCH FROM (now()-f.started_at))*1000))::int,
    worker_id = CASE WHEN q.task_kind='strategy_refresh' THEN f.worker_id ELSE :worker_id END
FROM serverless_task_queue q
WHERE q.id = :task_id AND q.state = 'abandoned'
  AND f.queue_id = q.id AND f.source_id = q.source_id AND f.attempt = q.attempts
  AND f.outcome IS NULL
RETURNING f.id
```

### `APP-QUEUE-11`

**Source/function:** `src/jobindex/cloud/queue.py::log_event`; lifecycle-event insert. **Parameters:** `task_id: bigint/NULL`, `run_id: uuid/NULL`, `worker_id: text`, `event: text`, `detail: jsonb`. **Tables/indexes:** `serverless_execution_log`, task/run/event indexes.

```sql
INSERT INTO serverless_execution_log (task_id, run_id, worker_id, event, detail)
VALUES (:task_id, :run_id, :worker_id, :event, :detail)
```

### `APP-QUEUE-12`

**Source/function:** `src/jobindex/cloud/queue.py::insert_pending_task`; queue a refresh task. **Parameters:** `source_id: uuid`, `run_id: uuid/NULL`, `payload: jsonb`. **WHERE:** none; fixed task kind `refresh`, `next_claim_at=now()`. **Selected columns:** returned `id`. **Indexes:** `serverless_task_one_live_per_source`.

```sql
INSERT INTO serverless_task_queue (source_id, run_id, task_kind, payload, next_claim_at)
VALUES (:source_id, :run_id, 'refresh', :payload, now())
RETURNING id
```
