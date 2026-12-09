# jobindex.db — Database Layer

**Purpose**: SQLAlchemy 2.x async models, session management, and migration support for the JobIndex PostgreSQL database, plus the independent read-only search database path, publication policy, and URL security (S4).

**Responsibilities**:
- Declarative base with explicit naming convention
- All S1 table models (7 tables, 14 enums)
- Async engine and session factory (operational extraction path)
- Health check for readiness probe
- Alembic migration support
- Independent read-only search database session (`search_session.py`)
- Publication policy allowlist (`publication_policy.py`)
- Search repository read operations (`search.py`)
- Source-specific URL security validation (`url_security.py`)
- Storage retention: S-3 adaptive batch controller + P2 closed-job occurrence pruning + P1 closed-job eviction with canonical promotion, `closed_evicted` tombstones, tombstone lookup/repost rejoin at both ingestion paths, and the DEP-E-I7 canonical-change hook (`retention.py`, JI-PROMPT-2026-12-08-02 Phases 1–3; migration 0025 landed the storage schema — `storage_budget_state`, `storage_admission_reservation`, `job_tombstone`, `retention_state`, `retention_batch_log` + `fetch_run` admission counters — with ORM models and definition-level parity tests; P1 persists its claim/cursor/controller state in `retention_state` with `retention_batch_log` telemetry, P2 state remains in-memory)
- P1 `change_event` capture-and-delete (G7, authorized by Uzair 2026-12-09, Option 1 — permanent policy adoption, not hosted execution): when P1 evicts a job, the batch first captures identity/closure evidence into the `closed_evicted` tombstone (`content_hash`, `description_hash`, `cluster_id`, `was_canonical`, `closure_evidence_kind/at`, `first_seen_at`, `change_event_count`, `last_change_at`) and then deletes the job's `change_event` rows, occurrences and the job itself in the same transaction as the batch log and cursor update — capture and delete are atomic, so a timed-out or rolled-back batch leaves both the events and the job intact. Scope is strictly eligible closed jobs past the source-tiered retention horizon (approved 90 d / unapproved 30 d, rechecked under lock at delete time); live, stale-unconfirmed and recently-closed jobs are never captured. Eviction metadata and batch accounting (`retention_batch_log`: evicted, tombstones_written, change_events_deleted, est_bytes_reclaimed) are preserved, and repost-rejoin continuity is unchanged (a reposted identity rejoins via its tombstone with the original `first_seen_at`). P2 occurrence pruning keeps its unlink-and-retain behavior for surviving jobs (`occurrence_id` set NULL, event rows retained); capture-and-delete applies only where the job row itself is deleted, because `change_event.job_id` is RESTRICT NOT NULL and unlinking cannot unblock a job delete. **Audit reconstruction limitations (accepted under G7):** after capture-and-delete, the per-field change history of an evicted job is not reconstructible — only the aggregate `change_event_count` and `last_change_at` survive, so field-level before/after values, per-event `fetch_run` attribution and the event sequence are permanently lost for evicted jobs; closure reasoning survives only as `closure_evidence_kind/at`; and once a tombstone itself expires/sheds past its horizon, even the aggregate counts are gone. Reconstruction of an evicted job's audit trail therefore requires pre-eviction exports or backups, which this policy does not provide.
- S-1 admission accounting (Phase 3, Gate A): `reserve_admission` charges estimated bytes against the budget singleton before persist (budget lock position 1, reservation position 8), the persist transaction trues up exactly once, and a post-commit micro-transaction applies the delta; `reconcile_storage_budget` resets the epoch against `pg_database_size`. Admission fails closed (defers new postings as `accounting_stale`) on stale (>900 s) or drifted (>1 MiB) accounting; existing-job updates/closures are never gated. Calibrated constants: estimate 4,592 B/posting (safety 1.55, churn 256 B; measured slope 4,857.9 B/posting at 2k–4k scale, Phase 0 at-scale marginal 3,400 B/job), reservation TTL 300 s.
- E-R08 storage-aware lone-board admission (Option (a), Uzair 2026-12-09; B48 contract): Track B's staging bound (≤3 boards, ≤30 MiB effective charges) is exceeded by design above ~30,570 postings, so a lone oversized board is admitted only against E's authoritative S-1 footprint. `storage_footprint_snapshot` exposes `resident_bytes` (measured DB size at epoch start) + `outstanding_reservation_bytes` (ledger charges not yet absorbed into the measured size; reconciliation absorbs committed bytes into resident, so the two never double-count) + `measured_at`. B48 headroom = 400 MiB − (resident + outstanding + candidate projected peak); E's binding cap is stricter — remaining headroom to the 340 MiB usable budget — and both are exposed (`hard_headroom_bytes` / `usable_headroom_bytes`) so the formulas cannot drift. Normal-path cap = min(30 MiB envelope charge, usable headroom); lone-exception cap = usable headroom, always inside the 400 MiB hard budget, so the exception can never bypass the overall storage contract. `reserve_lone_board` makes check + reservation atomic in one transaction (budget lock position 1 → expiry sweep → snapshot → reservation insert position 8 → counter increment); `revalidate_lone_board` re-charges after unknown-size growth (existing charge retained on deferral, never double-charged); `release_lone_board` is fenced exactly-once. Fail-closed (`accounting_stale`) on missing snapshot, counter drift >1 MiB, or snapshot age beyond the lone bound of 120 s (provisional B48 bound; general S-1 admission keeps its 900 s bound — both stated in `retention.py`). Deferral reasons are distinct: `storage_headroom` (fits once outstanding reservations clear; retryable), `oversized_blocked` (cannot fit even cleared at the current resident size; decision carries `supported_max_postings` as the supported-size boundary), `accounting_stale`; `concurrency_deferred` remains B's staging-lock domain. Lock order: `storage_budget_state` (position 1) is taken before B's staging-bound lock (rate_reservation family, position 4) and before any staging-relation lock; B must never hold its staging-bound lock while requesting the budget lock — the committed E reservation row is the atomic token B checks under its lock, so competing workers cannot double-reserve the same headroom. Candidate peaks use B's measured charge formula (`staging_projected_peak_bytes`: max(postings×700 B, logical×1.40)×1.47; B owns the formula).
- S-4 deferred reconsideration (Phase 3, Gate B): denied new postings write `quota_deferred` tombstones and are reconsidered only on re-presentation in the accepted set (completeness gates absence-based expiry/closures only); admission is exactly-once via `job_origin_identity` + the fenced tombstone consume, oldest-first per source, with `fetch_run` counters. Vanish expiry needs a complete listing absent past `max(72 h, 2× tier interval)`. Phase 4 E-R02 bounds deferred growth: re-presentation slides `expires_at`/`last_seen_at`, so continually-presented identities never vanish/horizon-expire and pre-cap growth was unbounded. A deferred record cap on estimated tombstone bytes (default: the frozen 40 MiB hard cap; safety-factored charges 1,451 B/deferred row — Decision-4 recalibrated from measured 936 B logical / 1,119.6 B physical per row on disposable PG16 — and 596 B/closed row; finite capacity 28,906 deferred-only rows) records new rows only within the cap. Ratified semantics (Uzair, 2026-12-09): denied new postings produce a durable deferred identity record where capacity permits; otherwise explicit, exactly-once overflow accounting (durable per-run `fetch_run.deferred_overflow` counter, migration 0026 provisional; exactly-once cumulative counter in `relation_bytes._deferred_overflow` on the reservation path; artifact block with coverage/physical limitation fields). Overflowed identities are never indexed and never closure evidence; one that vanishes before re-presentation is counted but individually unrecoverable, and coverage is incomplete while overflow presentations > 0 (visible in the artifact block). Overflow accounting storage is O(1) (one counter + bounded per-reason map). Refreshes of recorded rows always succeed; persist never fails on overflow; retries/reclamation never double-count (fenced `delta_applied_at`, reconciliation carries the block forward). **Physical-reclamation limitation:** the record cap is a logical estimated-bytes bound, not a physical reclaim claim — DELETE/VACUUM create reusable space only, and physical exit past the hard cap may require approved VACUUM FULL/REINDEX-class maintenance measured before/after; no hosted destructive maintenance is authorized by this policy.
- S-2 pressure operation (Phase 3): five bands over the U-6 Option A frozen caps (soft 24 MiB / hard 40 MiB, early review at measured λ̂ ≥ 100/day, 3-year horizon until explicit policy decision); automatic responses are field-shedding (`shed_tombstone_fields`, Option D) + admission tightening only, the hard cap pauses eviction (`blocked_tombstone_budget`) and new-job admission, and unexpired `closed_evicted` rows are never deleted for budget. Review artifacts distinguish physically reclaimed bytes from reusable PostgreSQL space (incl. shed-but-unreclaimed estimated bytes from shed batch logs); λ≈115/day is a measured-cost scenario, not measured hosted traffic. Expired `closed_evicted` rows are shed to stage 2 then pruned in bounded batches (`state='expired' AND shed_stage=2` only; unexpired rows untouchable), with prune counts in the artifact. Over-soft sheds more aggressively than Pressure (stage-1 age 90 d, stage-2 age path 365 d). `run_storage_maintenance` is the cadence caller (reconcile → shed → reconcile-prune → evict; cadence-gated at 300 s or Pressure+); review artifacts persist append-only in `relation_bytes._s2.artifact_history` with a pending decision slot, bounded (Phase 4 E-R04) to the most recent 12 full records with older records folded into `_s2.artifact_summary` (counts by trigger/band, first/last timestamps, recorded decisions, SHA-256 hash chain); pressure evaluation carries the history across `_s2` replacement so reconciles never reset it. Phase 4 G4: reconciliation also prunes `retention_batch_log` at the documented 30 d retention (the pruned shed estimate is carried in `_s2.shed_unreclaimed_pruned_bytes` so the artifact total survives its evidence). Operational records (batch log, reservation ledger, deferred audit) verified inside 30 d retention arithmetic over a simulated 90 d run.

**Architecture**:
```
src/jobindex/db/
├── __init__.py       # Exports Base, all models
├── base.py           # DeclarativeBase, naming convention, column helpers
├── enums.py          # 14 StrEnum classes matching PostgreSQL enums
├── models.py         # Table models: 7 S1 (Platform, Source, Job, JobCluster, JobOccurrence, FetchRun, ChangeEvent) + PublicationApprovalRecord (0022) + 5 storage-retention (0025)
├── session.py        # Async engine, session factory, health check (operational path)
├── search_session.py # Independent read-only search engine/session (bounded pool, statement timeout, pgbouncer-safe, read-only REPEATABLE READ transactions, shared-deadline retry helper)
├── publication_policy.py # Deny-by-default publication allowlist (independently testable)
├── search.py         # Repository-level read operations for search (keyword, salary, cursor, visibility, URL validation)
├── retention.py      # S-3 adaptive batch controller + P2 occurrence pruning + P1 eviction/promotion + tombstone lookup/rejoin + invariant sweep + S-1 admission accounting + S-2 pressure operation + S-4 deferred reconsideration (JI-PROMPT-2026-12-08-02 Phases 1–3)
└── url_security.py   # Source-specific URL security validation (HTTPS required, approved hosts, no deceptive suffixes)
```

**Dependencies**:
- SQLAlchemy 2.x (async), asyncpg
- `jobindex.settings` — Database URL and search settings
- PostgreSQL 16 with extensions: `pgcrypto`, `pg_trgm`, `unaccent`

**Models** (S1 Baseline):

| Table | Purpose | Key Constraints |
|-------|---------|-----------------|
| `platform` | Registry of 78 integration targets | PK `key`, `family IN ('ats','board')`, `outstanding_requires_reason` |
| `source` | One row per tenant | PK `id`, `UNIQUE(platform_key, tenant_key)`, `config_no_secrets` |
| `job` | One row per ingested posting (pre-dedup) | PK `id`, `UNIQUE(origin_source_id, origin_external_id)`, generated `sort_at`, `search_tsv`, `search_tsv_approved` |
| `job_cluster` | Dedup cluster authority | PK `id`, `UNIQUE(canonical_job_id) REFERENCES job(id)` |
| `job_occurrence` | Where a posting was seen (pruned only for closed jobs' non-live rows by P2 retention) | PK `id`, `UNIQUE(source_id, external_id)`, `is_live` guarded by deferred trigger |
| `fetch_run` | Audit of every fetch attempt | PK `id`, `listing_complete` = only closure gate; S-4 admission counters `admission_deferred`/`deferred_admitted`/`deferred_expired` (0025) |
| `change_event` | Audit log of field changes | PK `id`, `UNIQUE(occurrence_id, field, new_value, fetch_run_id)` |
| `storage_budget_state` | S-1 admission-accounting singleton (0025) | PK `id` CHECK `id = 1`, epoch + measured/reserved bytes |
| `storage_admission_reservation` | S-1 in-flight admission ledger (0025) | identity PK, fenced true-up, `delta_applied_at` guard |
| `job_tombstone` | S-5 tombstones, two kinds never conflated (0025) | PK `(origin_source_id, origin_external_id, kind)`, kind-conditional CHECKs, no FK on `cluster_id`/`admitted_job_id` |
| `retention_state` | S-3 run claim + controller state per task kind (0025) | PK `task_kind`, batch bounds 25–1000, keyset cursor |
| `retention_batch_log` | S-3 per-batch telemetry (0025) | identity PK, `UNIQUE(run_id, batch_seq)` |

**Circular FK Resolution** (`job` ↔ `job_cluster`):
1. `job` created with `cluster_id` (no FK yet)
2. `job_cluster` created with `canonical_job_id REFERENCES job(id)`
3. `ALTER TABLE job ADD CONSTRAINT job_cluster_id_fkey FOREIGN KEY (cluster_id) REFERENCES job_cluster(id)`

**Deferred Triggers** (enforce invariants at commit):
| Trigger | Table | Purpose |
|---------|-------|---------|
| `job_first_seen_guard` | `job` (BEFORE UPDATE) | `first_seen_at` immutable |
| `occurrence_liveness_guard` | `job_occurrence` (AFTER INSERT/UPDATE) | Open job must have live occurrence |
| `job_status_liveness_guard` | `job` (AFTER INSERT/UPDATE) | Open job must have live occurrence |
| `cluster_has_canonical` | `job_cluster` (AFTER INSERT/UPDATE) | Canonical job must be in cluster and `is_canonical=true` |

**View**: `job_closure_candidates` — SQL-only closure predicate (stale > 72h + successful `listing_complete` fetch after `stale_since_at`)

**Enums** (14 PostgreSQL types):
- `transport_class`, `platform_class`, `coverage_state`, `refresh_tier`
- `source_health`, `tenant_status`, `job_status`, `remote_status`
- `employment_type`, `salary_period`, `fetch_outcome`, `error_class`
- `verification_status`, `closure_evidence`

**Interfaces** (operational path):
- `get_engine()` — Singleton async engine
- `get_session_factory()` — Singleton session factory
- `get_session()` — Async context manager for sessions
- `check_database()` — Round-trip DB health check
- `dispose_engine()` — Cleanup on shutdown

**Interfaces** (read-only search path, S4):
- `get_search_engine()` — Singleton read-only async engine (fail closed if `JOBINDEX_SEARCH_DATABASE_URL` unset)
- `get_search_session_factory()` — Singleton read-only search session factory
- `get_search_session()` — Short-lived read-only search session context manager
- `check_search_database()` — Round-trip search DB health check
- `dispose_search_engine()` — Cleanup on shutdown
- `create_test_search_engine()` / `create_test_search_session_factory()` — Test engines/factories

**Interfaces** (publication policy, S4):
- `PublicationPolicy` — Deny-by-default allowlist; `is_source_approved`, `is_occurrence_eligible`, `is_job_eligible`
- `default_policy()` — Empty allowlist (publishes nothing)

**Interfaces** (search repository, S4):
- `search_canonical_jobs()` — Parameterized keyword/structured search with keyset pagination; actual DB rank preserved losslessly; jobs without eligible application URLs excluded
- `get_canonical_job()` — Single visible canonical job (shared visibility predicate)
- `get_occurrences_for_jobs()` — Approved occurrences across cluster members (no N+1); source-specific URL validation applied
- `count_live_occurrences_for_sources()` — Bounded COUNT of eligible live occurrences per source (never fabricated)
- `list_approved_sources()` — Stable-order listing of approved sources with real occurrence counts
- `get_source_attribution()` — Approved source attribution for a single source key
- `visibility_where()` — Shared visibility predicate (listing and detail); probe shape for every sort (own + FK-exact cluster-member EXISTS branches; hashed-subplan variant removed in Q27)
- `run_readonly_with_retry()` — Shared monotonic deadline across the complete read operation (Q26/Q27): bounds zero-retry and one-retry configurations; retries re-resolve authorization on fresh sessions; statement timeouts/permission/validation errors and caller cancellation are never retried

**Interfaces** (URL security, S4):
- `parse_and_validate_url()` — Conservative parsed-URL validation (HTTPS required, approved hosts, no userinfo, no deceptive suffixes)
- `validate_application_urls()` — Validate and filter a list of application URLs
- `validate_source_url()` — Validate a single source URL
- `SourceUrlPolicy` — Source-specific URL approval policy (approved hosts, board hosts, path prefixes)
- `register_url_policy()` — Register a URL policy for an approved source (Figma/Boulevard blocked)

**Configuration**:
- `JOBINDEX_DATABASE_URL` — PostgreSQL connection string (asyncpg, operational path)
- `JOBINDEX_SEARCH_DATABASE_URL` — Independent read-only search database URL (no fallback; fail closed)
- `JOBINDEX_SEARCH_CURSOR_SECRET` — Cursor signing secret (required for signed cursors)
- `JOBINDEX_SEARCH_POOL_SIZE`, `JOBINDEX_SEARCH_MAX_OVERFLOW` — Bounded search pool (used with QueuePool)
- `JOBINDEX_SEARCH_POOL_CLASS` — Pool class: "queuepool" (default, local/dev) or "nullpool" (pgbouncer transaction mode)
- `JOBINDEX_SEARCH_CONNECT_TIMEOUT_S`, `JOBINDEX_SEARCH_STATEMENT_TIMEOUT_S` — Connection and statement timeouts

**Migrations**:
- Managed by Alembic (`migrations/` directory)
- Hand-written baseline (`0001_baseline.py`) — one statement per `op.execute()`
- Seed migration (`0002_seed_platforms.py`) — parses `docs/platforms.md`
- `0008_optimize_liveness_triggers.py` — scoped liveness validation, DELETE coverage, parent-row locking (P01/P03/P12)
- `0009_dispatcher_insert_conflict.py` — `GET DIAGNOSTICS ROW_COUNT` counting + live-task conflict handling (P59/P60)
- `0010_search_approved_vector.py` — `job.search_tsv_approved` generated tsvector + `job_search_tsv_approved_gin` GIN index for public search (P08/P22)
- `0011_parent_live_occurrence_counter.py` — parent-row `job.live_occurrence_count` counter maintained atomically by the deferred liveness trigger; prevents write skew where an open job loses its final live occurrence under REPEATABLE READ (P12)
- `0012_hydration_indexes.py` — `job_occurrence_job` (unconditional, for candidate hydration joins) and `job_cluster_members` (non-canonical cluster member lookups) (P07/P43/P45)
- `0013_source_directory_indexes.py` — `occurrence_source_live_order` (ordered live-occurrence access path for the source directory LATERAL window) (P46)
- `0014_keyword_trgm_indexes.py` — `job_keyword_location_trgm`, `job_keyword_company_trgm` (raw trigram OR branches of the keyword predicate; Stage E) (P23/P24/P30/P32)
- `0017_search_performance_indexes.py` — partial `job_search_open_canonical_gin` (open + canonical) and `job_open_liveness` predicate tightened to open AND canonical
- `0019_combined_filter_index.py` — `job_remote_type_sort` combined-filter index (Q14)

**Testing**:
- Schema parity: `tests/test_schema_parity.py` — ORM vs `docs/schema.md`, plus definition-level index parity for `job`/`job_occurrence` against lineage DDL (name, uniqueness, method, ordered keys with direction, opclasses, predicates)
- Catalog index parity: `tests/db/test_index_parity_db.py` (`@pytest.mark.db`) — ORM vs `pg_index` on a migration-built disposable DB at lineage head, plus empty index-scoped autogenerate diff
- Seed verification: `tests/db/test_platform_seed.py` (`@pytest.mark.db`)
- Search unit tests: `tests/test_publication_policy.py`, `tests/test_search_cursor.py`, `tests/test_search_models.py`
- Search DB integration tests: `tests/db/test_search.py` (`@pytest.mark.db`, skipped without PostgreSQL)
- Requires live PostgreSQL for DB tests

**Failure Handling**:
- Connection pool with `pool_pre_ping=True`
- `connect_args={"timeout": 3}` for fast failure
- Readiness probe fails fast on DB unreachable
- `config_no_secrets` CHECK prevents secret leakage

## Serverless persistence

Migration 0004 adds queue and execution auditing. Migration 0005 identifies each fetch run by queue task and attempt. Migration 0006 supports Greenhouse ingestion, and 0007 persists source strategy state and platform admission on existing rows. The workflow snapshots nine application tables. Source identity and posting ID govern ingestion; failed or incomplete inventories cannot supply closure evidence.

The application creates its async engine on demand. Importing the FastAPI app does not run Alembic. Use a disposable PostgreSQL 16 database for migration rehearsal and `python -m pytest tests/db -q`. CI repeats the suite and compares full table snapshots after each pass.

The queue claimer uses `FOR UPDATE SKIP LOCKED`. Reclamation checks lease expiry and ownership before changing attempt state. Queue SQL lives in `jobindex.cloud.queue`; the [worker runbook](../cloud/README.md) documents attempt attribution and recovery procedures.

**Known Limitations**:
- Approved-field-only keyword search now uses the indexed `job.search_tsv_approved` column and `job_search_tsv_approved_gin` GIN index (migration 0010, P08/P22); planner selection at scale remains CI-verification pending. Raw location matching at 500k rows remains an identified limitation.
- Keyset pagination is a boundary, not a point-in-time snapshot; concurrent updates, closures, and canonical merges may shift rows between pages (documented limitation, ADR 0006 §5).
- Cursors are short-lived (default 5-minute TTL) and bound to an endpoint domain; job and source cursors are never interchangeable.
- URL-aware pagination scans ordered candidates in bounded batches (`MAX_PAGINATION_BATCHES`) and continues scanning when invalid URLs remove jobs. It never silently skips an eligible job and never returns a null `next_cursor` when additional eligible results may exist. If the execution budget is exhausted before completeness can be confirmed, `search_canonical_jobs` raises `SearchServiceUnavailable` (route layer maps to HTTP 503) rather than falsely reporting completion.
- `live_occurrence_count` is omitted (`None`) from source responses: accurate per-source counts require source-specific URL eligibility evaluation, which is expensive; omission is preferred over an inaccurate count derived from `apply_urls[1] IS NOT NULL` alone (that condition does not prove URL eligibility). Null is never serialized.
- Source identity collision resistance: the public source key is `platform_key-tenant_key` (concatenated with a hyphen). Platform keys are derived by stripping all non-alphanumeric characters (`platform_key()` in `jobindex.platforms`), so they contain only [a-z0-9] and never a hyphen. The display key therefore splits unambiguously on the first hyphen even when `tenant_key` contains hyphens (e.g. `platform-a-acme` → platform=`platform`, tenant=`a-acme`). The DB also enforces `UNIQUE(platform_key, tenant_key)` on the underlying columns. Verified by adversarial regression test `test_source_key_adversarial_no_collision` in `tests/db/test_search.py`.
- Connection pooling is configurable via `JOBINDEX_SEARCH_POOL_CLASS`: "queuepool" (default) uses SQLAlchemy's QueuePool with local `pool_size`/`max_overflow` limits; "nullpool" delegates connection limiting to the infrastructure pooler (pgbouncer/Supavisor).

**Change History**:
- 2026-11-28: Added independent read-only search session (`search_session.py`), publication policy (`publication_policy.py`), and search repository (`search.py`) for S4 backend search foundation. Added search settings with fail-closed behavior. No migrations created.
- 2026-11-28 (S4-C1.1): Hardened search foundation: (1) relevance pagination now computes and preserves actual DB rank (no "0.0" placeholder) with complete rank/sort_at/id keyset boundary; (2) source-specific URL security via `url_security.py` (HTTPS required, approved hosts, no userinfo/deceptive suffixes/unapproved ports); (3) `live_occurrence_count` is now calculated via bounded query, never fabricated (Optional, omitted when not computed); (4) search sessions enforce `SET TRANSACTION READ ONLY`; (5) platform filtering uses eligible secondary occurrences via EXISTS; (6) jobs with zero eligible application URLs are excluded from pagination results. Added regression tests (`tests/test_url_security.py`, extended `tests/db/test_search.py`).
- 2026-11-28 (S4-C1.2): Fixed URL-aware pagination to scan ordered candidates in bounded batches and continue scanning when invalid URLs remove jobs, so no eligible job is silently skipped and `next_cursor` is never null while additional eligible results exist (raises `SearchServiceUnavailable`/503 if the execution budget is exhausted). Omitted `live_occurrence_count` from source responses (accurate counts require source-specific URL eligibility evaluation; omission preferred over an inaccurate count; null is never serialized). Integrated PostgreSQL 16 CI: disposable database, least-privilege `search_reader` role, write-capable seeding connection plus restricted read-only search connection, two-pass isolation gate preserved, CI fails on any skipped DB test, count derived from actual collection. Added regression tests for invalid URLs before/within/after a page boundary, an entirely-invalid batch, and company exact-matching consistency across pages.
- 2026-11-28 (S4-C1.7): Comprehensive fixture and search query repair. (1) `_seed_visible_job` now populates the mandatory `content_hash` column (deterministic SHA-256 digest, matching production hashing convention in `greenhouse_ingestion.py`) so job fixtures satisfy the `NOT NULL` constraint. (2) Fixed missing `await` on `session.execute` in `_seed_source` so platform INSERT actually executes, resolving `ForeignKeyViolation` for test-owned platforms. (3) `_seed_source` now accepts a `display_name` parameter and inserts test-owned platforms via `ON CONFLICT (key) DO NOTHING`; `_cleanup_source` removes only test-owned platforms (not seed-registered ones), preserving the 78-platform registry. (4) Fixed cartesian product in `visibility_where()`: the `live_occurrence` EXISTS subquery now joins `Source` on `JobOccurrence.source_id == Source.id`, so source-key approval is correlated to the occurrence's own source (unrelated approved sources can no longer qualify an otherwise ineligible job). (5) Added regression tests: `test_source_key_adversarial_no_collision` (source-key encoding unambiguous with dash-rich tenant keys) and `test_unrelated_approved_source_cannot_qualify_ineligible_job` (cartesian product fix). CI DB test count updated 154 → 156.
- 2026-11-28 (S4-C1.8): Search eligibility regression repair in `tests/db/test_search.py` (no production/backend changes). (1) `test_search_returns_canonical_only_no_duplicates` seeds valid live occurrences for open jobs so the deferred liveness trigger passes at commit; only the canonical job is returned. (2) Search tests that commit fixtures now supply explicit test-only URL policies (`_URL_POLICIES`) so approved source/application URLs are eligible; `get_occurrences_for_jobs` keeps deny-by-default URL validation (no policy registered → occurrence not valid) and production `SOURCE_URL_POLICIES` stays empty. (3) `test_url_aware_pagination_entire_batch_invalid` verifies the eligible primary application URL via `get_occurrences_for_jobs`/`OccurrenceRow.apply_url` (`JobRow` intentionally has no `apply_url`; application links live on occurrence records). (4) False-positive audit strengthened: salary floor returns an eligible record while excluding estimated/unknown; historical apply_url asserts the live occurrence's Computed URL; relevance pagination returns real nonempty pages; unrelated-source regression adds an unapproved source with a valid-URL occurrence that must not qualify its job. (5) Fixtures use dash-free platform keys compatible with the 78 registered dash-free keys, preserving the collision-resistant `platform_key-tenant_key` source-key contract; adversarial regression test `test_source_key_adversarial_no_collision` covers dash-rich tenant keys. DB test count unchanged at 156.

- 2026-11-28 (S4-C2.1) — Search joins occurrences through canonical cluster membership and independently checks canonical origin and occurrence approvals. Page lookahead counts live URL-eligible results. Source directory entries require a validated board URL and a live posting-specific application URL. Registered keys keep their existing spelling. In the platform segment a literal percent is encoded as %25 and a hyphen as %2D before adding the tenant separator. CI grants selected public source/platform columns and job.cluster_id. Before hosted use, audit effective privileges including memberships and PUBLIC grants, revoke any previous table-level SELECT, and test denial of source.config with the actual reader.
- 2026-11-29 (S4-D) — Greenhouse listing assessment has a partial P52 transaction-boundary correction: strict ingestion rejects caller-owned transactions, reads source snapshots through a separate session/connection, and allows HTTP only after that read is closed. Persistence re-acquires and validates the source with a row lock. Live callback evidence remains pending; legacy caller-transaction fixtures use an explicit compatibility flag.
- 2026-11-29 (S4-D) — ORM metadata now declares the existing migration-provided `job_search_tsv_gin`, `job_company_trgm`, and `job_location_trgm` indexes, closing the source-visible migration/ORM name gap without adding or changing database indexes. The static parity test passes; live catalog equivalence remains CI evidence.
- 2026-11-29 (S4-D) — Added migration `0010_search_approved_vector.py`: `job.search_tsv_approved` (generated tsvector over approved fields only, excludes `description_text`) plus `job_search_tsv_approved_gin` GIN index. Public search (`_keyword_condition`, relevance `ts_rank_cd`) now targets `search_tsv_approved`, enabling GIN index-backed `@@` matching and rank computation instead of per-candidate `to_tsvector` recomputation (P08/P22). Offline equivalence tests added to `tests/test_search_models.py`; live planner evidence pending PostgreSQL CI.
- 2026-12-01 (S4-D repair Stages B–H) — Consolidated backend performance repair:
  - Migration `0012_hydration_indexes.py`: `job_occurrence_job` (unconditional, for candidate hydration joins) and `job_cluster_members` (non-canonical cluster member lookups) (P07/P43/P45).
  - Migration `0013_source_directory_indexes.py`: `occurrence_source_live_order` (ordered live-occurrence access path for the source directory LATERAL window) (P46).
  - Migration `0014_keyword_trgm_indexes.py`: `job_keyword_location_trgm`, `job_keyword_company_trgm` (raw trigram OR branches of the keyword predicate) (P23/P24/P30/P32).
  - `search.py`: Visibility predicate split into two EXISTS branches with direct uuid-array approval comparisons; hydration resolves visible target set once via `member_map` UNION; duplicate occurrence hydration removed (route reuses repository-hydrated rows); bare boolean predicates (`is_live`, `is_canonical`) so partial index predicates are provable; LATERAL bounded candidate window per source with exact fallback.
  - `search_routes.py`: Reuses repository-hydrated occurrences (`SearchResult.occurrences`) instead of re-querying.
  - `models.py`: ORM declarations for all five new indexes; `SearchResult.occurrences` carries hydrated rows for route reuse.
  - `generate_dataset.py`: Reconciliation rewritten set-based; in-transaction `ANALYZE` fixes stale-statistics BitmapAnd root cause (42s → 158ms); env-gated in-transaction plan capture.
  - `run_benchmark.py`: Token-based keyword validator (`_validate_keyword_page`).
  - `test_benchmark_generator.py`: Env-driven admin URL (no hardcoded credentials/ports).
  - Four new DB tests for source-directory regressions: fallback beyond candidate window, no-valid-URL exclusion, cluster-member visibility, pagination order/uniqueness.
  - Benchmark evidence: 50K → 10K → 2K smoke runs on dedicated port 8001; all 17 workloads pass, 0 errors, 0 timeouts; worst p95 438ms (from 20–33s baseline).
  - 194 DB tests × 2 passes + 586 offline tests, 0 failures; snapshot equality before/after both runs; Ruff/Mypy/--check clean.
- 2026-12-03 (S4 batch Q01) — Contained the migration 0018 experimental eligibility-flag defects: removed the `use_eligibility_flag` parameter and the `Job.is_eligible` reference from `search.py`; removed the `scripts.benchmark.config` import and policy-equality activation from `search_routes.py`. Production always uses the dynamic EXISTS predicate. Migration 0018 file preserved (applied to 2 databases; recovery proposal in `q01_evidence.md`). Defects reproduced on an isolated disposable fixture (E03 uncorrelated cluster UPDATE; E04 stale verdicts), never on a full dataset.
- 2026-12-03 (S4 batch Q04) — Two exact-equivalence query-shape optimizations in `search.py`:
  1. `visibility_where` gains `hashable_subplan` (default False): the redundant `JOIN source` inside the own-occurrence EXISTS is dropped in the probe shape (`job_occurrence.source_id` is a NOT NULL FK, so `s.id = ANY(ids)` via the join is exactly equivalent to `jo.source_id = ANY(ids)`). Per-row probes via `occurrence_job_live` replace a one-time hashed subplan of ~418K eligible occurrences: newest page 1 at 500K jobs measured 415 ms → 0.1 ms at zero parallel workers. Relevance keeps `hashable_subplan=True` (the hashed materialization amortizes over ~280K probes and beats per-row probing by ~600 ms).
  2. Keyset boundaries in `_fetch_candidate_batch` switched from OR chains to row comparisons (`(sort_at, id) < (last_sort_at, last_id)`, 3-tuple form for relevance) — lexicographically identical, but the planner pushes the boundary into the sort index: deep keyset at 100K offset measured 990 ms → 0.1 ms at zero workers.
  Measured post-change (zero workers, default planner, 500K jobs): newest 0.08–0.69 ms, deep keyset 0.11–0.67 ms, relevance ~2,370 ms (rank-bound, unchanged). 780/780 tests pass.
- 2026-12-03 (S4 batch Q11/Q13) — End-to-end ASGI profiling exposed and fixed the hydration member_map index mismatch (missing `is_canonical = false` on the member UNION branch forced a 500K-row seq scan per hydration; newest page 880→132 ms) and the platform-filter join shape (`resolve_approved_source_ids` gained a `platform` filter; `_platform_condition` probes platform-scoped ids with no source join; platform page ~590 ms SQL / 1.3–1.8 s API → 0.1–0.3 ms SQL / ~110–130 ms API). Both exactly equivalence-verified (identical result id sets) with 780/780 tests green.
- 2026-12-03 (S4 batch Q14) — Migration `0019_combined_filter_index` (branch `combined_filter_index` from the accepted head 0017): `(remote_status, employment_type, sort_at DESC, id DESC) WHERE status = 'open' AND is_canonical` folds the combined-filter equality predicates into the sort-order scan. Measured at 500K jobs, zero workers: combined-filter candidate fetch 125→0–16 ms; combined API 425–625→130–254 ms. ORM parity declared in `models.py`; downgrade drops the index. Q15 RTT harness (`rtt_proxy.py`, stdlib-only, calibrated +21.49 ms/exchange) measured the 20 ms-RTT acceptance path: fast workloads p50 ~510–750 ms — the cost is ~27 wire exchanges per request under NullPool (connection setup + per-statement prepare), not SQL; pooling decision documented, not implemented. Q16 decomposition: ts_rank_cd over ~109,500 matched rows is ~99% of relevance cost (filtering is ~free, no redundant rank computation exists) — exact-semantics saturation confirmed.
- 2026-12-03 (S4 batch Q17) — Connection pooling for the read-only search path (`search_session.py`): replaced hardcoded `NullPool` with configurable pool class via `JOBINDEX_SEARCH_POOL_CLASS` ("queuepool" default, "nullpool" for pgbouncer). QueuePool uses `search_pool_size`/`search_max_overflow` (defaults 5/5) to enforce local connection limits, reducing wire exchanges from ~27/request to ~6–8/request and RTT overhead from ~580 ms to ~130–170 ms. NullPool remains available for pgbouncer transaction-mode deployments. Test engines (`create_test_search_engine`) inherit the same configuration.
- 2026-12-04 (Q25 Session A) — Search statement consolidation: candidate batch + occurrence hydration in ONE statement (set-based `member_map` CTE); statements/request 9 → 7 (5 with pre-ping off); equivalence 14/14 vs Q24. Pre-ping/recycle/retry candidates added as settings (defaults unchanged). Migration `0020_retire_0018` added (retires rejected 0018 machinery; partial states fail closed; downgrade irreversible). 784 tests.
- 2026-12-04 (Q26) — Retry safety: shared monotonic deadline (default 13 s = statement 10 s + connect 3 s), retries validated 0–1, fresh source re-resolution per attempt. Migration 0020 precision hardened; `search_reader` grants proven identical before/after. 798 tests.
- 2026-12-04 (Q27) — (1) Deadline now bounds the complete operation in every configuration: `run_readonly_with_retry(operation, first_session=...)` enforces the budget for zero-retry too, and the search route performs resolution → exact search → company fallback → occurrence fall-through as one operation on one session/authorization snapshot per attempt (Q26-R01). (2) Search transactions begin read-only at REPEATABLE READ (`_SEARCH_EXECUTION_OPTIONS`), so resolution, candidate selection and hydration share one snapshot per attempt. (3) Relevance uses a candidate-first two-statement fetch (`_fetch_relevance_batch`): narrow candidate statement (id, sort_at, cluster_id, rank) under identical conditions/keyset/order, then `member_map` hydration for exactly those ids; exact semantics preserved (equivalence 14/14 identical at 500K). Non-relevance sorts keep the Q25 single-statement fetch. (4) Visibility cluster branch is FK-exact (`source_id = ANY(...)` on the NOT NULL FK); the `hashable_subplan` variant was removed (probe shape measured better for every sort at 125K/500K). (5) Migration 0020 identifies 0018 machinery exactly (trigger tgtype/enabled/WHEN/UPDATE-OF, function body md5 + owner, exact index definitions incl. 0019's, marker base-table shape, revision-set guard, wrong-schema refusal) (Q26-R02). 811 tests; mypy strict clean.

<!-- BEGIN Track D (Phase H U-16, 2026-12-07): publication approval recording. Track B also edits this file; this section is append-only and self-contained. -->
## Publication approval recording (Phase H Track D, 2026-12-07)

Append-only recording of publication decisions (`publication_recording.py`, table `publication_approval_record`, migration `0022_publication_approval_record`, schema §15):

- `record_publication_decision(session, platform_key=…, tenant_key=…, decision=…, decided_by=…, evidence_ref=…, rationale=…, decided_at=None)` — appends one `approve`/`revoke` decision (flush only; caller commits). `source_key` is computed with the search path's escaping; blank audit fields and naive datetimes are rejected.
- `build_policy_from_records(records)` / `load_publication_policy(session)` — build a `PublicationPolicy` where the latest decision per source wins and a revoke removes the source. No records → empty allowlist (deny by default preserved).
- `list_publication_records(session, source_key=None)` — chronological audit listing.
- Rows are immutable in the database (BEFORE UPDATE OR DELETE trigger raises). Recording publishes nothing by itself: the hosted default remains `default_policy()` (empty) until migration 0022 is applied hosted and record-backed policy loading is wired in — both need separate approval. Zero approvals are recorded by this change.
<!-- END Track D -->

<!-- BEGIN Track B (Phase H EX-H0, 2026-12-07): generic ingestion engine. Append-only section. -->
## Generic ingestion engine (Phase H Track B, 2026-12-07)

`ingestion.py` is the platform-agnostic persist path for every connector except Greenhouse (which keeps `greenhouse_ingestion.py` untouched; `ingest_dispatch` routes greenhouse sources to that existing path and all others here):

- **Per-posting validation** (`validate_posting`): non-empty `external_id`/`title`, source URL must satisfy the platform's registered URL policy (`url_policies.py`), payload must be JSON-safe; unsafe apply URLs are filtered, not fatal. A rejected posting is counted (`jobs_rejected`) and never fails the listing (WS2 D2).
- **Normalization + dedup** via the C-2/C-3 contracts (`jobindex.normalize.normalize_posting`, `jobindex.dedup`): normalized fields (company, location components, remote/employment, salary, posted_at) are persisted on `job`; dedup only assigns `cluster_id`/`is_canonical`/`merged_into_job_id` and never deletes occurrences. Canonical choice uses Track C's `choose_canonical` with live-occurrence/first-seen/description-presence inputs.
- **Completeness**: `listing_complete` only when the connector is FULL, pagination exhausted without error, and any connector-reported total reconciles with discovered postings. There is no `expected_min_jobs` gate on this path, so a legitimately empty board succeeds (WS2 D3).
- **Closure**: absent occurrences go non-live and OPEN jobs go STALE only on complete runs; CLOSED additionally requires the `job_closure_candidates` view (stale > 72h + later complete run). The C-4 mass-closure guard defers closures beyond `max(10, ceil(0.5 × live_before))` unless a previous consecutive complete run already confirmed the absence (`closures_deferred` in the result).
- **Detail fetch** (WS2 D4; PERF-02/03, JI-PROMPT-2026-12-07-06): postings whose listing lacks a description get one bounded `fetch_detail` call. Ingestion runs in three phases — fetch (listing pages only, no database transaction), detail (optional enrichment), persist (all database writes, atomic as before). A monotonic task deadline bounds every phase: the detail budget is derived from remaining time minus a persistence reserve (`1.5 + 0.008n` s), the configured rate, limiter state and a per-request allowance; enrichment stops at the deadline or on HTTP 429 (Retry-After propagated), preserving all listing metadata. Counters `detail_attempted/succeeded/failed/skipped/deadline_deferred` are recorded on `IngestionResult`; a mandatory listing that cannot complete before the deadline is a resumable budget stop and closes nothing.
- **Resumability**: `IngestionResult.next_cursor` + `seen_external_ids` let the worker resume pagination from the last fully fetched page; the persist phase is atomic per task. `defer_finalize=True` leaves the fetch run's outcome unset for the worker's claim-fenced finalize.
- **URL policies** (`url_policies.py`, C-6): `register_platform_policies()` registers built-in platform policies (Greenhouse: the two hosted board hosts, HTTPS only); `platform_url_policy(key)` returns `None` (deny) for unregistered platforms. Registration is a code-level safety policy, not publication approval.
<!-- END Track B -->
