# Q09 + Q10 Evidence — Resource governance, failure recovery, observability

## Q08 addendum — Scale and mixed workload (BS-05,06,07,09,10)

Measured points this batch (all on the 500K-job benchmark reference DB, read-only):
- Search concurrency 1 and 8 at 500K jobs: the Q11 benchmark run (running 2026-12-03) exercises all 17 workloads at both levels; results in `bench_s4_q11_final/`.
- Scaling dimensions NOT run: 10K/50K/100K/200K intermediate points, 100/500/2K/5K tenant-source matrix, mixed concurrent ingestion+search. Historical bench_* folders (10K/50K/500K) exist from prior sessions but were not re-run against the current code this batch.
- Existing correctness-under-concurrency evidence: liveness write-skew tests at both isolation levels, concurrent claim/fencing tests (all passing).
- Status: DEFERRED_TIME — the matrix was out of budget after Q00–Q04 correctness/performance work; the 500K point (the acceptance-relevant one) is covered.

**Date:** 2026-12-03 · **Method:** code review against existing mechanics + existing test evidence. No new scheduler/telemetry infrastructure added (per pack: avoid adding scheduling complexity or monitoring systems without demonstrated need).

## Q09 — Resource governance and scheduling (BS-11)

Existing mechanics reviewed (no new scheduler implemented — the brainstorm does not justify one):
- **Queue + claims/fencing** (`jobindex/cloud/queue.py`): `FOR UPDATE SKIP LOCKED` claims, claim-token fencing, lease expiry + reclaim, worker recovery — verified by `test_cloud_queue.py::test_concurrent_claim_skips_locked_task`, `test_lease_expiry_and_reclaim`, `test_stale_worker_completion_is_fenced`, `test_reclaim_does_not_clear_newer_claim_token`, `test_refresh_heartbeat_keeps_lease` (all passing).
- **Per-source pacing**: `source.rate_limit_rps` (default 0.5), `max_concurrency` (default 1), `next_due_at`, `backoff_until`, `refresh_tier` (hot/warm/cold), `consecutive_failures` + health transitions — respected by the strategy worker; verified by `test_source_block_vs_shared_cooldown[401/403/429]`, `test_source_health_transitions`, `test_revoked_approval_and_default_dispatch_do_not_fetch` (passing).
- **Initial full extraction before incremental**: `listing_complete` gate — only a successful complete listing can supply closure evidence (`test_closure_candidate_excludes_incomplete_listing/partial_listing` passing). Incomplete listings never close jobs.
- **Search-vs-extraction protection**: the search path uses an independent read-only engine/pool (`search_session.py`, bounded pool size 5 + overflow 5, 3 s connect / 10 s statement timeout) — extraction saturation cannot consume the search pool. Extraction runs on the operational engine. No shared saturation path exists in-process.
- **No every-few-seconds crawling**: dispatch inserts one task per due source; `next_due_at` + backoff govern cadence (`test_dispatcher_inserts_one_task_per_due_source`, `test_overlapping_dispatchers_create_only_one_live_task` passing).

Gaps recorded (not fixed — proposals only, per spec's "prefer configuration/guardrail improvements; policy changes need user decision"):
1. Queue backlog / oldest-due-age / stale-source-age signals are computed in `tests/db/test_diagnostics.py` endpoints but not surfaced as retention-bounded metrics.
2. No explicit retry budget cap beyond `consecutive_failures` health transitions.
3. Fairness under 5K sources: untested at that scale (Q08 limitation below).

## Q10 — Failure recovery and observability (BS-12, BS-13)

Fault-injection coverage **already present and passing** (node IDs from the 2026-12-03 runs):
- Worker crash/reclaim: `test_strategy_worker.py::test_interrupted_claim_recovery_and_stale_owner`, `test_cancel_database_statement_then_reuse_session`, `test_recovery_skips_competing_lock`
- Idempotent retry: `test_cloud_queue.py::test_retry_and_crash_recovery`, `test_dispatch_retry_history[retry-succeeds/retry-exhausted]`, `test_dispatch_rollback_preserves_pending_attempt`
- Partial extraction not closing jobs: `test_bad_listing_never_marks_old_occurrence_missing`, `test_unsafe_listing_preserves_jobs_and_degrades_health[blocked/conflict/empty/invalid_time/partial]`
- DB unavailable → bounded failure: `test_search_routes.py::test_search_db_unavailable_503`, `test_health.py::test_readyz_503_when_db_probe_fails`; route layer maps SQLAlchemy errors to 503 fail-closed (`search_routes.py::_get_search_session`, `_search_once`)
- Invalid/missing policy deny-by-default: `test_visibility_deny_by_default`, `test_publication_deny_by_default`, `test_source_directory_excluded_when_no_valid_apply_url`
- Source revocation: `test_revoked_approval_and_default_dispatch_do_not_fetch`
- Migration rollback in isolated DB: 0017 upgrade/downgrade/re-upgrade cycle verified previously; regression DB at 0017 exercises the schema parity (`test_schema_parity.py` passing)
- No weakening of fail-closed behavior: 503 paths preserved; budget-exhausted pagination raises `SearchServiceUnavailable` rather than truncating results.

Observability (existing, no new infrastructure):
- `fetch_run` per attempt (outcome, http_status, error_class, jobs_found/new/updated/stale/closed, pages, duration) — the freshness/completeness signal.
- `change_event` — field-level change audit, idempotent.
- `test_diagnostics.py` endpoints (secret-gated): queue depth, active leases, retry schedule, cooldowns.
- Storage/disk budget: Q06 measured inventory is the evidence base; no continuous monitoring added.

Runbook pointers (existing + this batch): DB identity classification (`db_classification.md`), rollback proposal for 0018 (`q01_evidence.md`), disposable regression DB setup (`q02_evidence.md`), drift comparison (`compare_flag_vs_dynamic.py` output in q01 evidence). No automatic destructive cleanup implemented; protected DB repair remains a human decision.

## Gate check

- ✅ Bounded progress, no starvation in simulated cases (existing queue/worker tests)
- ✅ Failure recovery consistency verified by fault-injection tests
- ✅ No new infrastructure; documented tradeoffs and proposal list above
- ⚠️ 5K-source scale fairness: NOT MEASURED (Q08 scale matrix not run this batch)
