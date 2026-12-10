# jobindex.scheduler — Due-source scheduling and enqueue

**Purpose**: decide which sources are due for a refresh and insert `serverless_task_queue` rows for the workers to claim. The scheduler never extracts anything itself.

## API

- `due_sources(session, now=None, limit=25)` — enabled, **validated** sources with `next_due_at <= now`, no active backoff, and health not `disabled`/`open`, ordered by refresh tier (hot → warm → cool → dormant), then due time. Candidate/rejected tenants are never scheduled: they have not passed tenant validation.
- `enqueue_due(session, now=None, limit=25, task_kind="refresh")` — inserts one pending task per due source and returns the inserted `{source_id, task_id, run_id}` rows. The caller owns the transaction.
- `enqueue_due_gated(session, now=None, config=None, limit=None, task_kind="refresh")` — Gate A storage policy (Track E Phase 3): reads accounted bytes + tombstone pressure without locks, caps/restricts enqueue by band (throttle 10 hot/warm, restrict 5 + onboarding paused, pause 3 closure-confirming-first), stretches deferred sources' `next_due_at` by one tier interval (estimated policy), and returns a JSON-friendly report (band, policy, inserted, deferred sources with reasons, deferred-source report). Stale accounting or tombstone over-hard degrades to the pause shape. `enqueue_due` keeps its original ungated contract.

## Idempotency

Enqueue is safe to run concurrently and repeatedly: the partial unique index `serverless_task_one_live_refresh_per_source` allows at most one pending/running refresh task per source (enrichment follow-ups queue separately under `serverless_task_one_running_per_source`), and the insert uses `ON CONFLICT ... DO NOTHING`, so a duplicate enqueue is a no-op rather than an error. Task payloads carry the source's tier and platform key; resumable-extraction follow-ups additionally carry the pagination checkpoint (`cursor`, `seen_external_ids`, `rejected_before`) — see `../cloud/README.md`.
Enqueue is safe to run concurrently and repeatedly: the partial unique index `serverless_task_one_live_refresh_per_source` (B 0027) allows at most one pending/running refresh task per source, and the insert uses `ON CONFLICT ... DO NOTHING` with a predicate matching that index exactly, so a duplicate enqueue is a no-op rather than an error. Pending non-refresh tasks do not block a refresh enqueue. Task payloads carry the source's tier and platform key; resumable-extraction follow-ups additionally carry the pagination checkpoint (`cursor`, `seen_external_ids`, `rejected_before`) — see `../cloud/README.md`.

## Safety boundary

Enqueueing a task does **not** enable hosted extraction. Real extraction stays gated by `JOBINDEX_REAL_EXTRACTION=1` plus the cron secret at `POST /api/extract`; with the gate off, enqueued tasks simply wait. Nothing in this package creates cron schedules or touches hosted state — wiring `enqueue_due` to a timer (Supabase Cron / pg_cron) is a separate, separately approved step.

## Tests

`tests/db/test_scheduler_fencing.py` (disposable PostgreSQL): due filtering/ordering, enqueue idempotency, queue claim fencing, and the gated real dispatch end to end. `tests/db/test_scheduler_gated_db.py`: Gate A band shapes, tier deferral + stretch, closure-confirming priority, onboarding pause.
