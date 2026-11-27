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

Keep 8/2/30 seconds for the instrumented rehearsal. An ordinary admission issues eight sequential SQL statements before commit. The recorder can issue twelve. At an illustrative 180 ms per exchange these cost 1.44 s and 2.16 s respectively, before checkout or commit. This demonstrates a plausible failure mechanism; it is not observed regional latency. Collect checkout, SQL, ingestion, commit and rollback percentiles before tuning. First address repeated round trips if dominant. Budget execution plus recording plus cleanup below the available heartbeat lease, with additional cold-start/response headroom below the effective function duration.

## Evidence

The virtual-clock suite exercises checkout, admission, cumulative SQL latency, cancellation, execution expiry, recorder timeout/disconnect, lost ownership and completion with 250 ms left. Two new DB tests cover an in-flight asyncpg cancellation followed by session reuse, and expiry at the final fence after ingest writes flush. These await PostgreSQL CI.

Selected fields from actual mock executions:

```jsonl
{"invocation": "8bdc834575074bfda5b12e11392b0c1e", "stage": "task", "outcome": "succeeded", "elapsed_ms": 7750, "remaining_ms": 250, "exception_type": null, "reason": "complete"}
{"invocation": "a21579a0c9f2497a8a03674a3fdb5ec5", "stage": "execution", "outcome": "failed", "elapsed_ms": 9000, "remaining_ms": 0, "exception_type": "TimeoutError", "reason": "worker_timeout"}
{"invocation": "a21579a0c9f2497a8a03674a3fdb5ec5", "stage": "recorder", "outcome": "record_failed", "elapsed_ms": 9000, "remaining_ms": 2000, "exception_type": "OperationalError", "reason": "record_failed"}
```

## Monitoring and verification

The authenticated GET performs six read-only queries under a three-second application deadline. Aggregate counts can scan history. Detail lists each return at most 50 rows. Event names are allowlisted; free-form detail and worker IDs are excluded. The lease view uses 30 seconds for strategy and 900 seconds for synthetic tasks. Pending tasks with consumed attempts are retry candidates. This route cannot explain an error that happened between durable writes.

Base collection 126, endpoint-only staged index 132, consolidated collection 134. The increase is six monitoring cases plus two worker DB cases. Seven new offline timing cases are outside tests/db. Neither 129 nor 136 corresponds to these trees. CI counts JUnit testcase elements for tests/db after each run and rejects skips; the nine full-table snapshot comparisons remain in place. Local offline suite: 425 passed, 134 DB cases deselected, five warnings. Ruff and production Mypy passed (35 modules); Phase 0 retains 78 platforms. PostgreSQL execution remains pending.

Use the task 4 operator procedure in [the cloud worker runbook](../src/jobindex/cloud/README.md#task-4-staging-procedure-separate-approval-required) after green CI. Deploy only with approval and the real flag off. Compare the job, occurrence and change-event checksums and task 3 history before and after any separately approved scoped recovery. Recovery cannot reconstruct the missed trace; use a fresh task only under separate live rehearsal approval.
