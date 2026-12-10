# Workstream D — Codebase Touchpoint Map + Disposable Harness Readiness

**Prompt:** JI-PROMPT-2026-12-08-02 (approved as amended, Option A, -02 schema first; safeguards S-1…S-6 binding) — prompt §6 phases, §8 approval record.  
**Codebase read:** `~/workspace/jobindex-q22/repo-integration` at local HEAD `42d1d16` (= `15754f5` content + checkpoint §36; remote pin candidate `e17b5633…` differs only by the S1 workflow guard 239→247). Working tree clean at read time.  
**Method:** read-only. No code edits, no DB mutations, no branch/worktree creation. One read-only command was executed against the repo (pytest collect-only, §4).  
**Skills:** @ponytail — available, read, followed. @karpathy-guidelines — available, read, followed. @supabase_postgres_best_practices — available, read, followed (references `lock-short-transactions` and `monitor-vacuum-analyze` consulted for the batching/maintenance recommendations). @supabase (platform skill) was not invoked in this read-only mapping workstream; implementation phases must invoke it per the prompt's mandatory-skill rule. No skill was unavailable.  
**Status words:** pass / fail / partial / estimated / not measured / blocked.

## Verdict summary

| Question | Verdict |
|---|---|
| Touchpoints for all -02 phases located with file:line references | **pass** |
| Track D2 report §3 procedure constraints still hold at `15754f5` | **pass** (verified item-by-item, §5; -06 touched no schema) |
| Disposable PG16 harness runnable in the current VM right now | **blocked** (PG binaries absent, server not listening; data dirs persist — §4) |
| DB-test collection re-measured | **pass** — 247 collected (collect-only, this workstream) |
| Worktree collision with other tracks | **pass** (none present; plan in §4) |
| W1–W17 validators located as a single runnable suite | **partial** (workload validators exist; no single W1–W17 module — §1.9) |

---

## 1. Touchpoint map

All paths relative to `repo-integration/`. Line numbers at `42d1d16`.

### 1.1 ORM models and tables — `src/jobindex/db/models.py` (638 lines)

| Table | Model / line | Retention-relevant facts |
|---|---|---|
| `platform` | `Platform` :78 | FK target for `source.platform_key` (RESTRICT :125) and `publication_approval_record.platform_key` (RESTRICT :597). Strategy lease columns live here (used by strategy claim, §1.3). |
| `source` | `Source` :118 | `refresh_tier` :141, `next_due_at` :155, `backoff_until` :158, `rate_limit_rps` :161, `max_concurrency` :164, `enabled` :165, `config` JSONB :166, `expected_min_jobs` :150, `health` :144, `tenant_status` :134. Index `source_due` (partial `enabled`) :183. **No quota or retained-count column exists** — Gate B needs either a computed count or a new accounting table (S-1/S-6 put accounting tables in the -02 schema). `claimed_task_token` is set by raw SQL in the queue claim (§1.3), not declared as a mapped column used by the scheduler. |
| `job_cluster` | `JobCluster` :187 | `canonical_job_id` FK `use_alter=True`, no `ondelete` → NO ACTION :193. Circular with `job.cluster_id`. |
| `job` | `Job` :202 | `origin_source_id` RESTRICT :209; identity unique `job_origin_identity` :293; `status` :249, `stale_since_at` :250, `closure_evidence_kind/at` :251; `cluster_id` FK SET NULL :252; `is_canonical` :259; `merged_into_job_id` SET NULL :260; `live_occurrence_count` :285 (trigger-maintained, migration 0011); `search_tsv_approved` computed :272. Checks: `closed_requires_evidence` :302, `open_forbids_evidence` :307, `stale_requires_since` :311, `merged_requires_cluster` :315, `canonical_cannot_be_merged` :318. Partial unique `job_one_canonical_per_cluster` :329 (immediate, not deferred — the demote-before-promote constraint). Indexes incl. `job_status_sort` :354, `job_search_tsv_approved_gin` :357, trigram GINs :358–406. |
| `job_occurrence` | `JobOccurrence` :417 | `job_id` RESTRICT :430; `source_id` RESTRICT :433; `fetch_run_id` SET NULL :438; identity unique `occurrence_identity` :461; `occurrence_job_live` partial :462; `occurrence_source_stale` :463. |
| `fetch_run` | `FetchRun` :484 | `source_id` RESTRICT :491; `queue_id` plain BigInteger, deliberately **not** an FK :495; `listing_complete` :516; `started_at` :497; counters `jobs_new/stale/closed…` :507–514. Index `fetch_run_source_time` :524. |
| `change_event` | `ChangeEvent` :540 | RESTRICT FKs to job :545, occurrence :548, fetch_run :551; idempotent unique :561. Eviction must delete change_events before occurrences/jobs. |
| `publication_approval_record` | `PublicationApprovalRecord` :573 | Append-only (trigger, migration 0022:89); decision check :613. Source-tiered horizons (U-10a) must key on approval state derived from this table via `publication_recording.load_publication_policy` (§1.6), never on `source.enabled`. |

**Tables with no ORM model (raw SQL only) — retention code must follow the same pattern or add models deliberately:**

| Table | Defined | Used |
|---|---|---|
| `serverless_task_queue` | migration `0004_serverless_execution.py:43` (partial unique `serverless_task_one_live_per_source` :66) | `cloud/queue.py` (all SQL), `scheduler/__init__.py:43`, `api/monitoring.py:190–778`, `cloud/strategy_worker.py:54` |
| `serverless_execution_log` | migration 0004:83 (`task_id … ON DELETE CASCADE` :85) | `cloud/queue.py:290` (`log_event`), `api/monitoring.py:778` |
| `search_rate_limit_bucket` | migration `0021_search_rate_limit_bucket.py:31` (RLS enabled :41) | `api/rate_limit.py:162` atomic upsert; self-cleanup DELETE :194 (bounded, once per key per window). **No retention work needed** — D2 report's "self-bounding" claim verified in code. |

Enums: `src/jobindex/db/enums.py` — `RefreshTier` :34, `SourceHealth` :41, `TenantStatus` :49, `JobStatus` :55, `FetchOutcome` :89, `ClosureEvidence` :112. New tombstone-kind / accounting enums (S-5) belong here if modelled as PG enums; a text+check column is the smaller change (ponytail: match `publication_approval_record.decision` precedent, models.py:613).

### 1.2 Scheduler — `src/jobindex/scheduler/__init__.py` (110 lines, whole file is the touchpoint)

- `_TIER_ORDER` hot→warm→cool→dormant :32–37; `DEFAULT_ENQUEUE_LIMIT = 25` :39.
- `_INSERT_TASK_SQL` :41–48 — `ON CONFLICT (source_id) WHERE state IN ('pending','running') DO NOTHING`.
- `due_sources()` :51 — filters `enabled`, `tenant_status=VALIDATED`, health not in (DISABLED, OPEN), `next_due_at <= now`, backoff elapsed :61–67; fetches `limit*4` then tier-sorts in Python :68–73. **Gate A hooks here:** the budget gate reads the cached size signal and adjusts `limit` / defers tiers by stretching `next_due_at` (the due filter already excludes future `next_due_at`, so deferral needs no new state — D2 §4 verified).
- `enqueue_due()` :76 — per-source insert, payload `{tier, platform_key}` :92. Caller owns the transaction.
- Callers: `api/monitoring.py` extract route (§1.4) and tests `tests/db/test_scheduler_fencing.py:44,60`. Scheduler does **not** write `next_due_at` itself; `queue.update_source_after_run` does (§1.3).

### 1.3 Cloud queue — `src/jobindex/cloud/queue.py` (616 lines)

- `_claim_sql()` :44 — generic claim: `FOR UPDATE OF q2 SKIP LOCKED`, orders by `next_claim_at`, sets `state='running'`, claim token, heartbeat, `attempts+1` :68–90; then `UPDATE source SET claimed_task_token = …` **unconditionally** :97–100 (the -01 finding: generic claim has no per-source exclusion — Gate C / limiter work must not assume otherwise). Strategy variant adds `FOR NO KEY UPDATE OF q2, s2, p SKIP LOCKED` plus source/platform gating :54–63.
- `claim_batch()` :309; `create_fetch_run_started()` :328 (fenced INSERT … FOR UPDATE); `finalize_fetch_run()` :351 (fenced on claim token + attempt); `update_source_after_run()` :407 (fenced; sets `next_due_at = now + tier_seconds` on success, backoff on failure, clears claim token); `mark_task_succeeded()` :435; `mark_task_failed()` :457; `retry_task()` :475 (returns task to `pending` with `next_claim_at` backoff — **this is the existing deferral mechanism Gate C reuses**); `refresh_heartbeat()` :505; `reclaim_stale_tasks()` :520; `abandon_fetch_run()` :533; `log_event()` :543; `insert_pending_task()` :564; `insert_pending_task_idempotent()` :595.
- No budget/size awareness exists anywhere in the queue today. Gate C's claim-time deferral = check cached signal in/near `claim_batch` and push `next_claim_at` forward via the `retry_task` pattern; no new task states needed.

### 1.4 Worker + deadline handling

- `src/jobindex/cloud/worker.py`: `process_task()` :120 (simulated path); `process_task_real()` :459 — transaction boundaries per PERF-02: claim committed before HTTP, ingestion transaction, per-task fenced finalize (`LostFence` :427); `run_dispatch()` :342; `run_real_dispatch()` :723; `schedule_retries()` :296; budgets `DEFAULT_TIME_BUDGET_SECONDS = 20.0` :417, `DEFAULT_PER_TASK_BUDGET_SECONDS = 15.0` :418. Vercel ceiling `maxDuration: 30` (`vercel.json`).
- `src/jobindex/cloud/strategy_worker.py` (665 lines) — Greenhouse strategy path with its own claim/lease handling (:54, :111, :630). Retention jobs must not reuse `strategy_refresh` task kind; a new `task_kind` (e.g. `retention`) rides the generic claim (condition `task_kind <> 'strategy_refresh'` already routes it correctly).
- Entry: `POST /api/extract` in `src/jobindex/api/monitoring.py:392` (`run_extract`), real-extraction gate 403s at :436/:453; `api/extract.py` is only the Vercel ASGI proxy. **A retention/maintenance job needs either a new cron-secret route beside `run_extract` or piggybacking on the dispatch batch — ponytail: one new bounded route in `monitoring.py` reusing its auth, or a `task_kind` processed inside `run_real_dispatch`; do not build a second scheduler.** Supabase Cron is the external scheduler (api/extract.py:9–11 docstring); hosted scheduling changes are out of scope for -02.
- Deadline machinery to reuse for eviction batches: `connectors/context.py` `persistence_reserve_s()` :67, `TokenBucket` :162 (`take(deadline=…)` :188 raises `DeadlineExceeded` instead of overshooting), `derive_detail_budget()` :100. Eviction batching (S-3) should use the same monotonic-deadline + reserve shape, not a new timing framework.

### 1.5 Ingestion paths

**Generic path** — `src/jobindex/db/ingestion.py` (1006 lines):
- `ingest_listing()` :338 — fetch/detail/persist phase split (PERF-02); deadline checks :398–500 area; `persistence_reserve_s(len(validated))` :460; detail deferral counters (`deadline_deferred`) :493–508.
- `load_existing()` :566 — loads live occurrences + jobs `FOR UPDATE` (locks held to commit — the large-board persistence cost -01 owns; retention must not add per-row work inside this lock window).
- `normalize_posting()` call :595 (defined `normalize/__init__.py:360`) — **the -05 skill-extraction hook point and the natural place for quota accounting to observe new identities, but the tombstone lookup itself belongs on the identity-resolution path below, not inside normalize.**
- **Unknown-identity path (tombstone lookup lands here):** identity miss creates `Job(…)` + `JobOccurrence(…)` and `session.add_all` at :608–617. The lookup must run before this insert, keyed on `(origin_source_id, origin_external_id)` (the `job_origin_identity` unique, models.py:293), and on a `closed_evicted` hit rejoin the surviving cluster instead of minting a fresh canonical; on a `quota_deferred` hit (S-4/S-5) it is the reconsideration point.
- Reopen semantics :713–716 — seen again ⇒ `status=OPEN`, `stale_since_at=None`, closure evidence cleared, occurrence `is_live=True`. Verified identical in effect to D2 §1.
- Stale/close phase :760–845 — absent live occurrences set non-live :769; open→stale :780; closure via `job_closure_candidates` query :790; **mass-closure guard** :810–833 (`threshold = max(10, ceil(0.5*live_before))`, unconfirmed closures deferred, `closures_deferred` counter).
- `_assign_dedup()` :244 — clusters touched jobs, **skips CLOSED jobs** :251; canonical chosen before cluster insert (PERF fix c3da37a, comment :280–284); demote-all-then-promote-one ordering :313–326 (same ordering constraint P1 promotion must reuse). Never deletes occurrences.
- `ingest_dispatch()` :915 — routes greenhouse to its path :930, everything else generic :995.

**Greenhouse path** — `src/jobindex/db/greenhouse_ingestion.py` (715 lines): `persist_greenhouse_posts()` :190 (unknown-identity insert :224–227; reopen :301–304; closure-candidate query :336); `assess_greenhouse_listing()` :455; `ingest_greenhouse()` :519; `_enrich_pay()` :358 (detail enrichment, deadline-deferred tail — -01 convergence item). **The tombstone lookup and quota accounting must be added to both paths or factored into one shared helper called by both** — ponytail: one helper in `db/ingestion.py` (or a new `db/retention.py` imported by both), two call sites, no duplicated logic.

**Closure view + triggers (migrations):**
- `job_closure_candidates` view — `0001_baseline.py:374`: stale AND `stale_since_at < now()-72h` AND EXISTS complete success `fetch_run` started after `stale_since_at`, **joined through a non-live occurrence** (`JOIN job_occurrence o … o.is_live=false`, fetch_run matched on `o.source_id`). Verified verbatim; P2 must never touch stale jobs' occurrences.
- Deferred constraint triggers: `cluster_has_canonical` → `assert_cluster_canonical()` 0001:356–371 (checks canonical_job_id points at a job with matching `cluster_id` and `is_canonical`); liveness guards replaced by 0008, then 0011: `job_occurrence_counter_trigger` (immediate, maintains `live_occurrence_count`) 0011:315, deferred `job_occurrence_liveness_guard` 0011:325, `job_status_liveness_guard` 0011:334; `job_first_seen_guard` 0001:328 (first_seen_at immutable — tombstone rejoin must not rewrite it on the new job row; history lives in the tombstone).
- 0018 eligibility triggers exist but 0018 is the retired branch (0020_retire_0018 guards the applied-revision set :396–400); do not build on 0018 machinery.

### 1.6 Search visibility + publication

- `visibility_where()` — `src/jobindex/db/search.py:288`: `status='open' AND is_canonical` :396, canonical origin approved (`origin_source_id = ANY(approved_ids)`) :349, AND (own eligible live occurrence :356 OR cluster member's eligible live occurrence :378 — visibility case 2, why non-canonical members are load-bearing). **P1 promotion changes results through exactly this predicate** (+509 measured); no search-code change is needed for -02, but the W-rerun (§1.9) must exercise this predicate.
- `resolve_approved_source_ids()` :218 / `resolve_approved_sources()` :257 — approval resolved per request from `PublicationPolicy`.
- `publication_policy.py`: `PublicationPolicy` :29, `is_source_approved` :47, `is_occurrence_eligible` :55, `default_policy()` :120 (deny-by-default).
- `publication_recording.py`: `record_publication_decision()` :101, `latest_decision_by_source()` :66, `load_publication_policy()` :175. Source-tiered horizons read approval state through `load_publication_policy` / `latest_decision_by_source` — reuse, do not re-derive from `source.enabled`.
- Monitoring: `api/monitoring.py` (831 lines) has queue/source read models (:190–778) but **no `pg_database_size` / per-relation size query anywhere** — the Gate A size-cache is genuinely new, small, and belongs beside the existing monitoring SQL or in the retention module; it must be a cached write (ops table) read by the scheduler, never inline sizing in `due_sources`.

### 1.7 Alembic

- `alembic.ini`: `script_location = migrations`, `prepend_sys_path = src`; URL from `JOBINDEX_DATABASE_URL` via `migrations/env.py:27`; `target_metadata = Base.metadata` env.py:29 (async online runner :55–66).
- Naming: file `NNNN_slug.py`, `revision = "NNNN_slug"`, `down_revision` = previous revision string (e.g. `0024_s7_coverage.py:23–24` → `0023_greenhouse_coverage`). Head is **0024**. Per S-6, -02 takes **0025** as a single migration: tombstone table (kinds per S-5) + storage accounting tables (S-1) + size-cache table (Gate A) in one revision. Migration style precedent: raw-DDL migrations (0004, 0021, 0022) mix `op.execute` DDL lists with guard checks (0020's revision-set guard is the fail-closed pattern to copy).
- ORM parity obligation: any new table/column/index needs the model change in `models.py` in the same change set, or `tests/test_schema_parity.py` + `tests/db/test_index_parity_db.py` fail (see §1.9). Raw-SQL-only tables (queue precedent) are exempt from ORM parity only if deliberately kept model-less — for tombstone/accounting, models are recommended (ingestion lookup is ORM-shaped; parity tests then protect the schema).

### 1.8 Directory README conventions

Every package directory carries a `README.md` (verified present: `src/jobindex/`, `db/`, `cloud/`, `scheduler/`, `api/`, `connectors/`, `normalize/`, `dedup/`, `migrations/`, `tests/`, `tests/db/`, `tests/benchmarks/`). Format (`db/README.md`): purpose, responsibilities, architecture tree, dependencies. `migrations/README.md` lists versions (stale past 0014 — -02 should refresh the listing when adding 0025). `db/README.md` architecture tree is likewise behind (lists 7 models; `PublicationApprovalRecord` and newer modules absent) — update the tree lines for any module -02 adds. New directory (if `db/retention.py` is a module, no new dir needed; if a `retention/` package is created, it needs its own README — ponytail: prefer one module `db/retention.py` + one `cloud/` task handler, no new package).

### 1.9 Tests layout

- `tests/db/conftest.py`: DSN safety guard `_assert_safe_test_dsn()` :77–103 (loopback only; protected names `jobindex`, `jobindex_benchmark_disposable`, `postgres`, templates refused — note `q26_deployment_125k` is **not** in the protected set; retention experiments must add their own explicit target check, S-6/Phase-0 discipline, and never point `JOBINDEX_DATABASE_URL` at it for write tests). `db_engine` :105 (skips locally without PG, fails in CI), `db_session` :166 (savepoint isolation, outer rollback), `db_session_commit` :194 (real commits — **required for deferred-trigger tests**: promotion ordering, liveness, eviction invariants), `committed_records` :253 (self-cleaning committed fixtures).
- Collection mechanics: S1 guard is the single env value `EXPECTED_DB_TEST_COUNT` in `.github/workflows/s1-postgresql-verification.yml:18` (still `"239"` in-repo; operator patch to 247 is the pending Gate 0 step). Re-measure command is documented at workflow :17. **Measured this workstream: 247 collected** (§4).
- Relevant existing suites: `test_invariants.py` (55 tests — canonical consistency :145, reopen path :301, occurrence-delete liveness :347, closure-view logic :1243–1514 — the eviction invariant tests extend this file's patterns), `test_ingestion_generic.py` (13), `test_greenhouse_ingestion.py`, `test_scheduler_fencing.py` (7 — due ordering :44, enqueue idempotency :60), `test_cloud_queue.py` (17), `test_search.py` (37 — relevance/keyset :599, :653), `test_index_parity_db.py` (3 — lineage head :176, catalog parity :192, autogenerate-empty :200), `test_publication_recording_db.py` (7), `test_perf_deadline.py`, `test_rate_limiter_db.py`, `test_monitoring.py`.
- **W1–W17 ranking validators: partial.** There is no single W1–W17 test module. The workloads/validators live in `tests/benchmarks/test_benchmark_offline.py` (per-workload validators with nonempty positive controls :388, approved-fields-only keyword validator :399) against the spec in `CAPACITY_AND_PERFORMANCE.md §7` (referenced `IMPLEMENTATION_CHECKPOINT.md:671`), executed at scale via `.github/workflows/s4-search-benchmark.yml`. The U-10b rerun therefore = benchmark-offline validators + `test_search.py` relevance suite on the frozen candidate locally, plus an S4 diagnostic dispatch only under its own approval (not authorized by -02). The Phase 2 gate must name this concretely; "rerun W1–W17" alone is not an executable instruction.
- Benchmark harness: `tests/benchmarks/figma_persistence.py` (S1 runs it :580 of the workflow), `test_benchmark_generator.py` in tests/db.

### 1.10 Ruff / Mypy

- `pyproject.toml`: pytest :46–50 (`testpaths=["tests"]`, `asyncio_mode="auto"`, `--strict-markers`); Ruff :56–65 (`line-length=100`); Mypy :70–73 (`strict=true`, pydantic plugin).
- Commands (S1 workflow :685–686, Makefile): `python -m ruff check src tests`; `python -m mypy src`; format `python -m ruff format src tests` (Makefile `fmt`). New code must be Mypy-strict clean (full annotations; `Any` only where surrounding code already uses it).

---

## 2. Phase plans (files, callers, tests, READMEs)

Naming: task P1/P2/P3 = prompt Phases 1/2/3. Ponytail throughout: reuse scheduler/queue/claim-fencing/deadline machinery; the only genuinely new code is the retention module, the tombstone/accounting schema, and the size-cache.

### P1 — Occurrence pruning (prompt Phase 1) + U-09 maintenance rehearsal

- **Create:** `src/jobindex/db/retention.py` — `prune_closed_occurrences(session, *, batch_size, deadline, dry_run)` selecting non-live occurrences of `status='closed'` jobs only, batched DELETE with per-batch timing + adaptive sizing hook (S-3 bounds: start 500–1000, halve on contention); returns counts + timings. A maintenance-rehearsal script under evidence (not shipped code) for the VACUUM FULL decomposition (DELETE vs VACUUM FULL reclaim measured separately, per D2 Stage 1). VACUUM FULL itself is an operator/maintenance action, never application code.
- **Modify:** nothing in ingestion/search/scheduler. Optionally a `task_kind='retention'` handler in `cloud/worker.py` beside `process_task_real` :459 if pruning runs as a queued job — recommended: yes, reusing claim fencing + heartbeat; the handler is ~30 lines delegating to `retention.py`.
- **Callers affected:** none existing (new task kind; generic claim already routes non-strategy kinds).
- **Tests:** new `tests/db/test_retention_pruning.py` (db-marked): closed-only selection (stale/open occurrences untouched — closure-candidate count invariant), invariant sweep (visible-core unchanged via `visibility_where` count), batch bound + resume, dry-run writes nothing. Extend `test_invariants.py` patterns, don't duplicate fixtures — reuse `committed_records`.
- **README:** `db/README.md` (retention module line), `cloud/README.md` (new task kind) if the handler lands.
- **Do not build:** a general "cleanup framework", stale/open pruning variants (rejected), any VACUUM scheduling code.

### P2 — Tombstone + P1 eviction + ingestion lookup (prompt Phase 2)

- **Create:**
  - Migration `migrations/versions/0025_storage_retention.py` (single revision per S-6): `job_tombstone` table — kind column distinguishing `closed_evicted` vs `quota_deferred` (S-5: text+check, `closed_evicted` requires closure kind/at + `was_canonical`, `quota_deferred` forbids closure evidence and requires deferral reason/quota snapshot), identity `(origin_source_id, origin_external_id)` unique, `content_hash`, `description_hash`, `cluster_id` (plain UUID, **no FK** — clusters die), `first_seen_at`, `evicted_at`/`deferred_at`, horizon/expiry columns; indexes: identity unique, `(kind, expires_at)`, partial on `cluster_id IS NOT NULL`. Storage accounting tables (S-1 reservation ledger + size-cache) land in this same migration (§P3) even though Phase 3 uses them.
  - ORM models in `models.py`: `JobTombstone` (+ accounting models), enums/checks mirroring the migration (parity tests enforce this).
  - `db/retention.py` additions: `evict_closed_jobs()` implementing the D2 §3 procedure verbatim — materialize promotions → demote evicted canonicals → promote survivors (reuse `_assign_dedup`'s demote-all/promote-one ordering, ingestion.py:313–326) → clear `merged_into_job_id` → delete fully-evicted clusters → `change_event` → occurrences → jobs (FK RESTRICT order), tombstone written first, adaptive batches (S-3) with resumable cursor + telemetry; `lookup_tombstone()` + rejoin logic; tombstone field-shed/expiry job (S-2 pressure responses: field-shed automatic, horizon shortening report-only).
- **Modify:**
  - `db/ingestion.py` unknown-identity path :608 — call shared lookup before `Job(...)` insert; on `closed_evicted` hit with surviving cluster: create job attached to that cluster as non-canonical member, `merged_into` set, first_seen from tombstone **not** rewritten (guard trigger forbids UPDATE; set at INSERT is the only legal route — verify in test).
  - `db/greenhouse_ingestion.py` persist path :224 — same shared call.
  - `_assign_dedup` :244 — no change needed for rejoin if the lookup pre-attaches cluster membership; verify dedup doesn't re-canonicalize wrongly (test).
  - `db/enums.py` if PG enums chosen for kind (prefer text+check; enums.py untouched then).
- **Callers affected:** both ingestion paths (behaviour change only on tombstone hit); search unchanged (promotion effect flows through `visibility_where`); `_assign_dedup` candidate query excludes CLOSED :257 — evicted jobs are gone, tombstone rejoin is the only re-entry.
- **Tests:** `tests/db/test_retention_eviction.py`: the three measured ordering constraints as regression tests (promote-before-demote fails, cluster-delete-before-merged-clear fails, materialize-first), complete-set invariant sweep (0 clusters without canonical, 0 multi-canonical, 0 orphans, 0 dangling merges), +509-style visibility delta on a fixture cluster (closed canonical over open member), repost-rejoin (D2 Stage 3 as a test case: naive vs tombstone-guided), closure lifecycle with real `fetch_run` fixtures (stale→closed→evict→repost — currently **not measured** anywhere), kind-separation checks (S-5: quota_deferred with closure evidence rejected by check constraint), horizon/tier selection (approved 90d vs unapproved 30d via `load_publication_policy`), batch adaptation bounds + resume (S-3), tombstone sub-budget pressure artifact + field-shed (S-2). Parity: `test_index_parity_db.py` + `tests/test_schema_parity.py` extended to the new tables (add to `INDEX_PARITY_TABLES`).
- **README:** `db/README.md` (models + retention), `migrations/README.md` (0025 entry + refresh stale listing), `scheduler/README.md` untouched.
- **Do not build:** partitioning, cold-storage archive, a generic "entity lifecycle" framework, FK from tombstone to job/cluster (would block eviction), any change to `job_closure_candidates`.

### P3 — Admission gates + accounting (prompt Phase 3, S-1/S-4)

- **Create:**
  - Size-cache writer in `db/retention.py` (or `api/monitoring.py` beside existing SQL): `pg_database_size` + per-relation `pg_total_relation_size` for job/occurrence/cluster/tombstone/accounting, written to the 0025 cache table with timestamp; staleness bound constant.
  - Admission accounting (S-1): reservation ledger table (0025) — atomic reserve/release via single-statement upsert (pattern: `rate_limit.py:162`), reservation expiry for dead workers, charge = estimated bytes for admitted-not-persisted postings; reconcile job comparing ledger vs measured relation sizes, drift reported. Fail closed: stale/unavailable accounting ⇒ defer (Gate A pause behaviour), never admit.
  - Gate A in `scheduler/__init__.py`: read cache, apply 320/340/360 MiB tiers (limit 25→10→5→closure-priority-only; tier deferral by `next_due_at` stretch); deferred sources returned for batch-artifact reporting (extend `enqueue_due` return or add a sibling function — ponytail: return a small dataclass from a new `enqueue_due_gated()` wrapping `due_sources`, keep `enqueue_due` signature for existing callers/tests).
  - Gate B in ingestion: per-source retained count (computed from `job` by origin + live occurrences — index `job_origin_identity` serves the count; no new counter column until measured necessary) vs quota (tier multipliers 2×/1×/0.5×/0.25× of base share); over-quota new postings → `quota_deferred` tombstone + `admission_deferred` in `IngestionResult` (ingestion.py:115 — add counter field beside `closures_deferred` :134). Listing always completes (completeness preserved).
  - S-4 reconsideration: on each complete listing, deferred identities for the source are reconsidered oldest-first; admission only on re-presentation (the unknown-identity path naturally re-presents them — the lookup distinguishes `quota_deferred` hit + quota now available ⇒ admit and delete/convert tombstone exactly once); quota-freeing events (eviction run) trigger a reconsideration sweep enqueue, not direct admission.
  - Gate C: **specified only** (claim-time deferral via `retry_task`/`next_claim_at` pattern, queue.py:475) — implementation sequenced after -01 limiter disposition (correction 8). The size-cache read helper is shared so Gate C later is a small diff.
  - Ops retention (U-10e): queue/log terminal-row prune (30d) as a retention-module function (`serverless_execution_log` CASCADEs from queue rows, migration 0004:85 — delete queue terminal rows, log follows); `fetch_run` prune implementing the stale-dependency rule (latest complete success per source + all complete successes newer than oldest retained `stale_since_at`), never flat age.
- **Modify:** `scheduler/__init__.py` (Gate A), `db/ingestion.py` + `db/greenhouse_ingestion.py` (Gate B charge points — shared helper again), `api/monitoring.py` (surface budget state + deferred lists in monitoring reads; extract route unchanged), `cloud/worker.py` only if the size-cache refresh rides dispatch (prefer: refresh at dispatch start when cache stale — one conditional call, no new cron).
- **Callers affected:** scheduler tests (`test_scheduler_fencing.py:44,60` must keep passing — Gate A defaults to normal tier when cache absent/fresh-normal; design the default so existing tests are untouched), ingestion result consumers (new counter field is additive), monitoring consumers (additive fields).
- **Tests:** `tests/db/test_admission_gates.py`: threshold transitions (320/340/360) with seeded cache rows, tier deferral + artifact listing, concurrent-admission race (two sessions reserving against one budget — exactly one wins the last slot), reservation expiry, stale-accounting fail-closed, reconciliation drift detection, quota deferral end-to-end (deferred → eviction frees quota → re-presentation admits exactly once; deferred → vanishes → expires, no phantom job, no closure fabrication), cross-source fairness order, fetch_run stale-dependency prune (stale job's qualifying run survives; orphaned old runs pruned), queue/log 30d prune. Scheduler fencing suite extended, not rewritten.
- **README:** `scheduler/README.md` (budget gate), `db/README.md` (accounting), `api/README.md` (monitoring fields), `cloud/README.md` (Gate C spec note).
- **Do not build:** a second queue, new task states, inline `pg_database_size` in the scheduler hot path, per-source counter columns before measurement, Gate C code before -01 disposition.

---

## 3. Cross-cutting reuse summary (ponytail)

Already exists and must be reused: idempotent enqueue + one-live-task index (scheduler), claim fencing + heartbeat + `next_claim_at` deferral (queue), monotonic deadline + persistence reserve (context/worker), demote/promote ordering (`_assign_dedup`), atomic-upsert accounting pattern (`rate_limit.py`), append-only record pattern (0022), DSN safety guards + savepoint/commit fixtures (conftest), index-parity machinery. Genuinely new: tombstone table + eviction procedure, size-cache + reservation ledger, Gate A/B logic, retention tests. Estimated new production code: **estimated** 600–900 lines across `db/retention.py`, models, scheduler gate, and two ingestion call sites — basis: D2 experiment SQL stages (prune/evict/rejoin) plus the queue/scheduler surfaces above; not a measured figure.

---

## 4. Disposable harness readiness

### How prior tracks ran it (patterns found)

- Local PG16 on loopback port **55432**, socket dir `~/workspace/jobindex-q22/pgrun`, data dir `~/workspace/jobindex-q22/pg16-data` (PG17: `pgrun17`/`pg17-data`); psql at `/usr/lib/postgresql/16/bin/psql` (scripts `integration/migration_matrix.sh:8`, `p2_tests.sh:6`, `run_phase_d.sh:10`).
- Runner env pattern (`integration/pg17_env.sh`, `run_ci_verify.sh`): unset proxy vars, `NO_PROXY=localhost,127.0.0.1`, `PYTHONPATH=repo-integration/src:repo-integration`, venv at `~/workspace/jobindex-q22/venv`, DSNs via `JOBINDEX_DATABASE_URL` / `JOBINDEX_SEARCH_DATABASE_URL` / `JOBINDEX_TEST_DATABASE_URL` env (values in `env.local`, not read here).
- Track D2 experiment: clone via `CREATE DATABASE trackd2_retention_exp TEMPLATE q26_deployment_125k`, stage SQL files `exp_stage0..3_*.sql` in the track-d evidence dir, clone dropped after measurement; protected DBs verified byte-identical.
- S1 CI: service `postgres:16|17` on 5432, DSN `postgresql+asyncpg://jobindex:jobindex@localhost:5432/jobindex_test_disposable` (workflow :107), migration-built DB, guard re-measure at :306–315.

### Current state — **blocked** for immediate DB work

- `/usr/lib/postgresql/` does not exist in the current VM (binaries gone, environment replaced since 2026-12-07); TCP 127.0.0.1:55432 connection refused; no server listening. Data dirs `pg16-data/` and `pg17-data/` persist on disk; last server log activity 2026-12-07 19:43. **Database list: not measured** (no server to query; D2 recorded `q26_deployment_125k` and `jobindex_benchmark_disposable` existing on 2026-12-07 — treat both as protected, never write targets).
- Readiness step for Phase 0/1 (after Gate 0): reinstall PostgreSQL 16 binaries (PGDG, as S1 workflow :62–74 does) and restart from `pg16-data`, or `initdb` a fresh disposable cluster; then verify with `pg_isready -h ~/workspace/jobindex-q22/pgrun -p 55432` and list databases read-only before any clone creation. The venv **pass** (exists, collect ran).

### Exact commands

```bash
# Environment (per integration/pg17_env.sh pattern; DSNs from env.local, disposable DB only)
Q=~/workspace/jobindex-q22
export PYTHONPATH=$Q/repo-integration/src:$Q/repo-integration
export NO_PROXY=localhost,127.0.0.1   # and unset http_proxy etc.

# DB-test collection + S1 guard re-measure (workflow :17)
python -m pytest tests/db --collect-only -q | grep -cE "tests/db/test.*::"
#   measured this workstream: 247 (repo guard still "239" until operator patch lands)

# DB tests / full suite
python -m pytest tests/db -q
python -m pytest -q
python -m pytest tests/ -v -m "not db"        # non-DB leg (S1 workflow :681)

# Lint / types (S1 workflow :685-686)
python -m ruff check src tests
python -m mypy src

# Migration to head on a disposable DB (explicit revision; retired 0018 is a separate head)
JOBINDEX_DATABASE_URL=<disposable DSN> alembic upgrade 0024_s7_coverage
# After 0025 lands: alembic upgrade 0025_storage_retention, downgrade 0024_s7_coverage, re-upgrade
```

DB tests require the target DB migration-built at the lineage head (`test_index_parity_db.py:176` fails otherwise) and pass `_assert_safe_test_dsn` (loopback + non-protected name). Use a fresh name per phase (e.g. `jobindex_retention_disposable`), never `q26_deployment_125k` as a write target; clone-from-template only for the Phase 1/2 measurement runs, mirroring D2.

### Worktree plan + collision check

- **Collision check: pass.** `git worktree list` shows only `repo-integration` at `42d1d16 [final-backend-integration]`; branches: `final-backend-integration`, `master` only. Sibling dirs `repo-q23…repo-q27` are historical snapshots, not worktrees. No other track's worktree/branch exists yet.
- **Plan (execute only after Gate 0 pin):** branch `ji-2026-12-08-02-storage-retention` off the pinned post-operator SHA `e17b5633…` (content = `15754f5` + S1 guard; local `42d1d16` differs only by checkpoint §36 docs — branch from the pin, not from 42d1d16, and let the checkpoint section land with the preservation push). Worktree path: `~/workspace/jobindex-q22/repo-ji02-storage/` via `git worktree add`. One worktree for -02; phases land as sequenced commits inside it (S-6: shared ingestion change sets re-verified against contracts landed before them; preservation push is a single queued snapshot onto the actual remote head).

---

## 5. Risks + D2-claim verification

### D2 §3 claims vs current code at `15754f5` — all **pass**

| D2 claim | Current code | Verdict |
|---|---|---|
| FK actions: occurrence→job RESTRICT, change_event RESTRICT ×3, cluster canonical NO ACTION, `cluster_id`/`merged_into` SET NULL, `fetch_run_id` SET NULL | models.py:430, :545/:548/:551, :193, :252/:260, :438 | **pass** |
| Checks `closed_requires_evidence`, `open_forbids_evidence`, `merged_requires_cluster`, `canonical_cannot_be_merged` | models.py:302–318 | **pass** |
| Deferred triggers: cluster canonical, liveness (counter-maintained), first_seen guard | 0001:328–371; 0011:315–336 | **pass** |
| Closure view joins non-live occurrence + complete success after `stale_since_at` | 0001:374–387 verbatim | **pass** |
| Reopen: seen again ⇒ OPEN, evidence cleared, occurrence live | ingestion.py:713–716; greenhouse_ingestion.py:301–304 | **pass** |
| `job_one_canonical_per_cluster` immediate unique (demote-before-promote) | models.py:329; `_assign_dedup` already demotes first :313–326 | **pass** |
| Scheduler/queue machinery for Gates A–C exists as described | scheduler:51–107; queue:44–616 | **pass** |
| `search_rate_limit_bucket` self-bounding | rate_limit.py:194 cleanup | **pass** |
| -06 changed eviction-relevant semantics | -06 commits touched ingestion/worker/context (phase split, tx boundaries, dedup insert-order fix c3da37a) but **no models/migrations** (last models change aa63f73, -05 Track A); FK/trigger/view semantics unchanged | **pass** (no contradiction found) |

One nuance D2 did not state: `_assign_dedup` skips CLOSED jobs entirely (ingestion.py:251), so a reposted evicted identity that re-enters as a fresh OPEN job *will* be dedup-clustered against surviving members by company/blocking — but D2 Stage 3 measured it minting a competing canonical/cluster risk before dedup runs; the tombstone pre-attach is still required for deterministic rejoin + history. Do not rely on `_assign_dedup` alone.

### Shared-file collision points (S-6 sequencing)

| File | -02 | -01 | -03 | -05 | Collision risk |
|---|---|---|---|---|---|
| `db/ingestion.py` | tombstone lookup :608, Gate B charge, `IngestionResult` counter | persist-deadline work (`load_existing` :566, persist phase) | connector paths via `ingest_dispatch` :915 | extraction hook after `normalize_posting` :595 | **High** — four tracks, one file; land as sequenced change sets, lookup helper in `retention.py` keeps -02's footprint to ~5 lines per path |
| `db/greenhouse_ingestion.py` | lookup :224, Gate B | enrichment convergence (`_enrich_pay` :358) | — | extraction hook :139 | **High** |
| `cloud/worker.py` | retention task handler, size-cache refresh | tx boundaries/deadline :459–723 | dispatch | — | Medium |
| `cloud/queue.py` | Gate C (deferred), retention claim | limiter claim semantics :44–100 | — | — | Medium (Gate C waits for -01) |
| `scheduler/__init__.py` | Gate A | — | onboarding pause interplay | — | Low |
| `db/models.py` + `migrations/` | 0025 (first) | conditional schema (renumbers) | coverage migrations precedent (0023/0024 pattern) | 0026 (renumbered, owns promotion→skill-recompute) | Medium — S-6 reservation record governs |
| `db/search.py` | none (W-rerun only) | — | — | match API separate | Low |
| `tests/db/conftest.py` | new fixtures reuse only | — | — | — | Low; protected-name set should gain `q26_deployment_125k` (see below) |

### Risks

1. **Harness blocked until PG16 binaries restored** (§4). Phase 1 cannot start on DB evidence until then; collect/lint/type work can proceed.
2. **`q26_deployment_125k` is not in conftest's protected set** (conftest.py:93–97) — a mistyped DSN could write to the D2 measurement DB. Mitigation: Phase 0 adds it (and `trackd2_*` names) to the protected set in the -02 change set, plus explicit target-identity check before any DELETE (prompt rule).
3. **Deferred triggers fire at COMMIT** — eviction batches must be real transactions sized so trigger validation stays cheap; `db_session_commit` fixtures are mandatory for these tests (savepoint tests would pass vacuously). S-3 adaptation must measure commit-time trigger cost, not just DELETE duration.
4. **`load_existing` FOR UPDATE lock window** (ingestion.py:566) — Gate B counting must not run inside it; count before the persist phase or from the accounting ledger.
5. **Promotion visibility delta is real product behaviour** (+509 measured) — Phase 2 gate needs the W-rerun concretely defined (§1.9 partial) before the gate can pass/fail.
6. **Snapshot-push ancestry:** preservation pushes preserve bytes, not local commits (established -06) — cross-track stacking must re-verify against the actual remote head each time (S-6), never assume local ancestry.
7. **`migrations/README.md` and `db/README.md` are stale** — small, but parity of docs is a prompt requirement; update in the same change sets.

## Skipped / not checked

- Did not start PostgreSQL or list live databases (binaries absent; starting a server was out of scope for read-only mapping) — database existence **not measured** live.
- Did not run DB tests, Ruff, or Mypy (collect-only only, 247 measured); full-suite status at `42d1d16` rests on -06 evidence (1659/0), not re-measured here.
- Did not read `strategy_worker.py` in full (claim/lease touchpoints only), `connectors/strategy*.py`, or the S4 pack internals beyond the W-validator location.
- Did not verify hosted state (prohibited; Gate 0 owns it).
- Line numbers for `ingestion.py` mid-file references (:608, :713, :790) are from offset greps at `42d1d16`; re-verify at implementation time after -01 lands its persist changes.
