# S3C-2 runtime diagnostics investigation

Base ee6cd35. Task 4 admission committed. The operator supplied a handled 503, one claimed event and an open fetch run. Those observations cannot distinguish a lost fence, execution error, recorder failure or ambiguous commit. No staging measurements or historical traceback are available. This implementation allows a future authorized invocation to distinguish those outcomes.

## Execution path in this revision

| File and function (line) | Timing or ownership boundary |
|---|---|
| src/jobindex/api/monitoring.py, run_extract (313) | Authenticates, parses mode, checks server flag, correlates response or sanitized 503. |
| src/jobindex/db/session.py, get_engine (25), get_session (46) | Lazy pooled async engine, pre-ping, three-second connect timeout. Creating a session does not check out a connection. |
| src/jobindex/cloud/strategy_worker.py, run_strategy_dispatch (537), _dispatch (545) | One eight-second deadline includes checkout, admission and execution. Framework setup, authentication and parsing precede this deadline. |
| src/jobindex/cloud/queue.py, claim_batch (296); strategy_worker.py, _reserve (129) | Claim, source token, platform reservation, original fetch-run insert and claimed audit all precede admission commit. Queue now() is transaction time. |
| strategy_worker.py, _limits (77), _fence (50), _finish (215) | Local lock/statement/idle limits are 0.5/2.5/8 seconds. Fence checks queue heartbeat, exact attempt/run, owner and platform lease; rows stay locked during the upstream call. |
| src/jobindex/connectors/strategy.py, run (287); strategy_greenhouse.py, fetch_greenhouse (19); context.py, request (723) | Restore trusted checkpoint, classify connector outcomes, construct and close client, time the public GET and capture status before validation. |
| src/jobindex/db/greenhouse_ingestion.py, persist_greenhouse_posts (130) | Validated inventory enters a savepoint. Job and occurrence locks, writes, constraint checks, final fence, queue outcome and execution log precede commit. |
| strategy_worker.py, _record_failure (433) | A second two-second budget covers a new transaction on the same session, checkout, fresh fence, failure writes and commit. Cancellation cleanup can itself consume time. A driver disconnect can invalidate a connection. |
| src/jobindex/runtime_trace.py, transaction | Logs body error before rollback, context exit and session state. An exception during commit leaves remote outcome uncertain. A new owner or expired lease prevents failure publication. |

Cold-start time before handler entry and server/network portions of a database round trip cannot be separated from these logs alone. The checkout has a root FastAPI entrypoint and no function-level maxDuration setting. Verify effective deployed revision and duration separately. The reported 6.54 seconds spans client and database clocks and is not a measurement of the eight-second budget consumed.

## Latency and operating decision

Root-cause investigation (this revision): the 503 is a *symptom*, not a confirmed root cause. Latency is not assumed to be the cause. The endpoint runs six sequential read-only SQL statements under a hard 15-second application deadline (`asyncio.timeout(15)`, increased from 3s based on observed Vercel runtime measurements showing first DB operation ~3865ms) and swallows both `TimeoutError` and `SQLAlchemyError` into a single opaque `{"detail": "runtime snapshot unavailable"}` with no stage, exception type, or timing information. That makes the failure mode indistinguishable from a slow checkout, a slow query, a transient pooler error, or a region round-trip (Vercel `iad1` vs Supabase pooler `ap-southeast-2`).

Instrumentation added (this revision v3):
- `src/jobindex/api/monitoring.py` — `SNAPSHOT_DEADLINE_SECONDS = 15`; each of the six queries is wrapped in `_timed_execute` / `_timed_scalar` logging connection **checkout time** separately from **query execution time**. Emits `query-start`, `query-completed`, and `query-error` events with `checkout_ms` and `db_ms` fields. On query error, the full acquire+execute time is reported as both `checkout_ms` and `db_ms` to avoid misleading zero-duration checkout. The handler logs `handler.start`, and on failure logs the exact stage, exception type, and SQLSTATE (extracted from exception, its `orig`, or cause chain) without secrets, headers, raw SQL, or raw exception messages.
- `src/jobindex/api/app.py` — `/readyz` now logs `readiness_timing` with elapsed/remaining duration, **configured connection timeout** (`connect_timeout_seconds`), and exception type on failure (exception class name only, no raw message). Distinguishes the pooler connect timeout from the end-to-end application deadline.
- `src/jobindex/db/session.py` — reviewed: production engine is a lazily created singleton with `pool_pre_ping=True` and a 3-second connect timeout; `check_database` round-trips `SELECT 1`. Creating a session does not check out a connection; acquisition happens on first use. No change required.

Sequential round-trip investigation: the snapshot issues six sequential queries before composing the response. This is a plausible contributor under cross-region latency (Vercel `iad1` → Supabase pooler `ap-southeast-2`) but is not confirmed as the root cause. No query was consolidated or removed here, to preserve read-only behavior, fencing, and the existing database guarantees/tests. Consolidation is a follow-up only if the new timing logs show query duration (not checkout or cold start) dominates.

Recommended coordinated timeout budgets (evidence-based, not a blind increase):
- Keep the 15-second application deadline for the runtime snapshot (controlled diagnostic rehearsal); it bounds operator wait.
- Keep the 3-second database connect timeout (`connect_args={"timeout": 3}`) and `pool_pre_ping=True`.
- Do not change the 8-second execution, 2-second failure-recording, 30-second worker-lease, or 60-second Vercel maximum budgets without measured percentile evidence from the new logs.
- Region alignment: evaluate moving the Supabase pooler closer to Vercel `iad1` (or vice versa) only after the timing logs confirm cross-region round-trip time dominates the snapshot; do not make an automatic region change.

Keep 8/2/30 seconds for the instrumented worker rehearsal. An ordinary admission issues eight sequential SQL statements before commit; the recorder can issue twelve. At an illustrative 180 ms per exchange these cost 1.44 s and 2.16 s respectively, before checkout or commit. This demonstrates a plausible failure mechanism; it is not observed regional latency. Collect checkout, SQL, ingestion, commit and rollback percentiles before tuning. First address repeated round trips if dominant. Budget execution plus recording plus cleanup below the available heartbeat lease, with additional cold-start/response headroom below the effective function duration.

## Evidence

The virtual-clock suite exercises checkout, admission, cumulative SQL latency, cancellation, execution expiry, recorder timeout/disconnect, lost ownership and completion with 250 ms left. Two new DB tests cover an in-flight asyncpg cancellation followed by session reuse, and expiry at the final fence after ingest writes flush. These await PostgreSQL CI.

Selected fields from actual mock executions:

```jsonl
{"invocation": "8bdc834575074bfda5b12e11392b0c1e", "stage": "task", "outcome": "succeeded", "elapsed_ms": 7750, "remaining_ms": 250, "exception_type": null, "reason": "complete"}
{"invocation": "a21579a0c9f2497a8a03674a3fdb5ec5", "stage": "execution", "outcome": "failed", "elapsed_ms": 9000, "remaining_ms": 0, "exception_type": "TimeoutError", "reason": "worker_timeout"}
{"invocation": "a21579a0c9f2497a8a03674a3fdb5ec5", "stage": "recorder", "outcome": "record_failed", "elapsed_ms": 9000, "remaining_ms": 2000, "exception_type": "OperationalError", "reason": "record_failed"}
```

New offline timing tests (`tests/cloud/test_runtime_snapshot_timing.py`, real monotonic time, fake session, no live database):
- fast queries → HTTP 200 with per-query timing logs (`handler.start`, `queue.depth` with `query-start`/`query-completed`, `checkout_ms`, `db_ms`), sanitized (no secret, no raw SQL);
- a slow query exceeding the 15s deadline (tested with 0.1s override) → HTTP 503 with `handler`/`timeout`/`TimeoutError`/`remaining_ms == 0`;
- a `SQLAlchemyError` → HTTP 503 with `handler`/`error`/`SQLAlchemyError`;
- query error logs exact failed stage (`queue.depth`), exception type, and SQLSTATE (e.g., `08006`); on error, `checkout_ms` equals `db_ms` (full acquire+execute time) to avoid misleading zero-duration checkout;
- checkout time (`checkout_ms`) distinguished from query execution time (`db_ms`) in all query events; on success `checkout_ms=0`, `db_ms`=total time;
- no sensitive data (secrets, headers, raw SQL, raw exception messages) in any log output;
- readiness probe logs `connect_timeout_seconds` separate from application deadline.

PostgreSQL CI remains pending (no live database available in this environment; DB tests skip cleanly).

## Monitoring and verification

The authenticated GET performs six read-only queries under a 15-second application deadline. Aggregate counts can scan history. Detail lists each return at most 50 rows. Event names are allowlisted; free-form detail and worker IDs are excluded. The lease view uses 30 seconds for strategy and 900 seconds for synthetic tasks. Pending tasks with consumed attempts are retry candidates. This route cannot explain an error that happened between durable writes.

Test counts:
- Local offline suite: **433 passed**, 134 DB cases deselected, five warnings (425 baseline + 8 new offline timing cases; DB count unchanged at 134).
- CI (`s1-postgresql-verification.yml`) asserts exactly 134 DB `testcase` elements per run and rejects skips; unchanged.
- Ruff and production Mypy passed (35 modules); Phase 0 retains 78 platforms.

## Preserved guarantees

Authentication (fail-closed on `JOBINDEX_CRON_SECRET`), read-only behavior, fencing, and existing database guarantees are unchanged. No passwords, database URLs, authorization headers, or raw sensitive exception messages are logged. Real extraction and Cron remain disabled; no staging modifications, no task #4 recovery, no live extraction, no deployment, no automatic region changes.

Use the task 4 operator procedure in [the cloud worker runbook](../src/jobindex/cloud/README.md#task-4-staging-procedure-separate-approval-required) after green CI. Deploy only with approval and the real flag off. Compare the job, occurrence and change-event checksums and task 3 history before and after any separately approved scoped recovery. Recovery cannot reconstruct the missed trace; use a fresh task only under separate live rehearsal approval.
