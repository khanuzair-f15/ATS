# Serverless extraction worker

The authenticated FastAPI endpoint serves the existing synthetic dispatcher and an explicit strategy mode. Synthetic tasks continue using the Phase 5A worker. The synthetic claimer and reclaimer exclude `strategy_refresh`. Only a server configured with `JOBINDEX_REAL_EXTRACTION=1` can service that task kind. A real invocation processes at most one task and recovers at most one expired real claim. No scheduler creates real tasks.

## Production safety boundary

Only the literal environment value `1` permits strategy dispatch. Missing, empty and `0` deny an authenticated strategy request before claim. This switch does not disable synthetic dispatch, scoped maintenance or the standalone staging CLI. Keep scheduler jobs inactive and restrict bearer access. Preview approval does not authorize Production. For the environment checklist see the [acceptance audit](../../../S3C2_FINAL_ACCEPTANCE_AUDIT.md).

## Authorization and admission

The queue row supplies the source identity. The worker reads platform, canonical board URL, method approval, minimum count and rate from the source row. It accepts a validated Greenhouse tenant with the Greenhouse connector and exactly `config.strategy_methods = ["official_api"]`. Disabled/open circuit health, an active source claim, a blocked strategy, a retry deadline, or a platform cooldown prevent admission. The source's `enabled` field controls automatic scheduling independently; an approved manual strategy task can run with `enabled=false`. HTTP request and task payload fields cannot override source approval.

## Transactions and recovery

1. The first transaction claims a pending task using the existing queue claim SQL and `SKIP LOCKED`. It locks the task, source and platform, reserves the platform for the claim token, starts the exact `(queue_id, attempt)` fetch run and logs the claim. This commits before the network call.
2. The second transaction verifies the running queue token, source token, platform token and lease, worker identity, heartbeat, and unfinished fetch run. It holds these row locks during bounded extraction. Other invocations skip that platform. It restores the source checkpoint and allows one official API request with a three-second method timeout. Between-invocation retries retain the manager's qualifying failure streak.
3. A complete inventory goes directly to the shared S3B posting validator and persistence function. A savepoint covers jobs, occurrences, events, counters and deferred constraints. Rejected, incomplete or failed extraction supplies no absence evidence. A storage failure rolls back the inventory and records a failed attempt when PostgreSQL remains available.
4. A second fence precedes publication. Job writes, checkpoint and latest decision, source health, platform release/cooldown, task result, retry scheduling and execution logs commit together. A 429 or upstream deferral records the shared deadline. The platform admits one worker, with at least two seconds between calls. A slower source also has its own next-request time. Blocked sources require operator review.
5. An interrupted final transaction rolls back. A subsequent strategy invocation can abandon the unfinished run after a 30-second lease and requeue the task if attempts remain. Its next execution receives a new token and fetch-run ID. An interruption after commit leaves a terminal task or a scheduled retry. Inspect run history before enqueueing anything again. No background process is required, but recovery needs another invocation.

The function uses an eight-second invocation budget, bounded SQL waits and an idle-in-transaction timeout. Size the approved board for this budget. Oversized inventories or database unavailability can leave the attempt for lease recovery. Each worker version must retain compatible checkpoint decoding or explicitly migrate checkpoint data before rollout.

## Audit and verification

Migration `0007_strategy_coordination` adds nullable fields to existing source and platform rows. Source checkpoints carry versioned method state, failure counters and recovery deadlines. Source decisions and execution logs include configuration version, reason, attempted methods and statuses, last successful method/time, fallback usage, and the exact fetch run. Monitoring exposes the latest decision, task state and shared platform deadline. Source-level access restrictions have no global availability effect.

Use only an explicitly disposable PostgreSQL 16 database for these commands:

```powershell
python -m alembic upgrade 0021_search_rate_limit_bucket
python -m pytest -q tests/db/test_strategy_worker.py
python -m pytest -q -m "not db"
python -m ruff check src tests
python -m mypy src
```

Run the existing S1 PostgreSQL Verification workflow on the review branch. It must execute 134 cases twice with zero skips, match nine complete table snapshots after each pass, downgrade/re-upgrade migrations and verify the registry. The strategy integration tests use HTTPX MockTransport.

## Controlled staging activation (separate approval required)

1. After green CI, obtain approval for the staging migration and worker deployment with the flag off. Verify the migration head and authenticated monitoring. Keep Cron off.
2. Separately approve exactly one Boulevard source and one real fetch. Record the current tenant status, config and scheduling state for UUID `882427ad-5ea0-4b78-b084-9cb99911f68e`. Verify the Greenhouse connector and canonical URL `https://job-boards.greenhouse.io/boulevard`. Keep scheduling disabled. Set the reviewed tenant to validated and add only the approved methods key to its existing config. Leave other keys and sources intact.
3. Verify there are no other eligible pending strategy tasks. Set the staging-only flag to `1` for the approved worker. Enqueue a single `serverless_task_queue` row with that source UUID, an operator-recorded unique run UUID, `task_kind='strategy_refresh'` and `max_attempts=1` for a one-attempt rehearsal. Submit one bearer-authenticated POST to `/api/extract` with body `{"mode":"strategy"}`. Keep credentials in the existing secret store.
4. Match the returned fetch-run ID to queue ID, attempt and execution log. Check the seven ingestion counters, original URLs, occurrence attribution, source health, disabled scheduling, platform lease release and any cooldown. Do not assume the earlier public job count is still current.
5. Stop submissions and switch the staging flag off. Restore only the operator-changed source approval/config fields. Preserve fetch runs, evidence and cooldowns. After an ambiguous response inspect the saved task UUID. Use the scoped maintenance route below for a dead worker.

Rolling back application code requires first draining or quarantining every pending/running strategy task: pre-0007 workers do not distinguish the new task kind. Keep the additive schema during operational rollback. Downgrading 0007 discards checkpoint, lease and cooldown history.

## Recover one interrupted strategy attempt

Admission commits the queue claim, platform lease, started fetch run and claimed event together.
The worker has an eight-second budget through ingestion and completion. An unexpected exception
rolls back that transaction. A separate transaction has up to two seconds to record a sanitized
failure using the same worker, token, source, platform, attempt and fetch-run fence. A lost fence,
process termination, uncertain commit or unavailable database requires inspecting durable state.
HTTP 503 means the caller cannot infer the outcome. Avoid resubmitting extraction.

The deployment reported one claimed event and an open run. This bounds the last known
durable action to admission. It cannot distinguish an exception in strategy/checkpoint handling,
a failed ingestion or finalization transaction, a database disconnect, request cancellation,
or a process deadline. Adapter exceptions from context creation, HTTP and cleanup are ordinarily
classified by the manager. Proving one of those caused the 500 requires evidence of what
happened afterward. The SDK uses HTTPX HTTP/2, declared in the Python project dependencies;
the eight-second application timeout is separate from the deployed Vercel function duration.
Check the actual deployment settings, build log and request ID if available. Keep raw exception
messages, credentials, DSNs, request headers and SQL parameters out of incident reports.

With scheduling and Cron off and JOBINDEX_REAL_EXTRACTION=0, maintenance accepts a bearer-authenticated
POST to /api/maintenance/strategy/{task_id}/preview or /recover with required query parameters
source_id, run_id and fetch_run_id. Preview does not lock or mutate rows. Execution rechecks the
exact unfinished attempt, locks the expired queue row with SKIP LOCKED and reuses abandonment.
Expiration uses the queue heartbeat (30 seconds). A concurrent owner may temporarily return
eligible=false. Re-preview after that transaction finishes. Only matching owner tokens are released.
The operation preserves consumed attempts. A task with budget left becomes pending; maintenance
never starts it. An exhausted task becomes abandoned.

### Task 3 operator procedure (requires approval)

After passing PostgreSQL CI and approved deployment of this revision with real extraction off,
confirm the staging deployment identity, save the Boulevard job IDs, occurrence states and closure
event count, and review task 3 and its open run. Use existing environment-provided credentials.
Run the two PowerShell requests separately:

```powershell
$base = $env:JOBINDEX_STAGING_BASE_URL.TrimEnd('/')
$headers = @{ Authorization = "Bearer $env:JOBINDEX_CRON_SECRET" }
$ids = 'source_id=882427ad-5ea0-4b78-b084-9cb99911f68e&run_id=9d582818-8d48-49be-9545-726d793de26d&fetch_run_id=93ba8f85-4608-4946-b3b0-e7ebbd7f8c38'
Invoke-RestMethod -Method Post -Uri "$base/api/maintenance/strategy/3/preview?${ids}" -Headers $headers -MaximumRedirection 0
```

Proceed only if preview returns eligible=true, recovered=0, attempt=1 and disposition=abandoned,
and an operator explicitly authorizes this single write:

```powershell
Invoke-RestMethod -Method Post -Uri "$base/api/maintenance/strategy/3/recover?${ids}" -Headers $headers -MaximumRedirection 0
```

Expect recovered=1 and then eligible=false on a fresh preview. Verify task 3 is abandoned at
attempt 1/1, the original fetch run is finished and incomplete, the original worker attribution
is preserved, abandoned/exhausted events exist once, and the old tokens no longer own either
lease. Compare all twelve original jobs, their occurrence states and closure evidence to the
pre-recovery snapshot. Preserve any newer owner's tokens. On divergence or HTTP 503, keep the
flag off and inspect task/run/log rows by these identifiers before doing anything else.

### Rehearsal and rollback

Use the separate controlled staging activation procedure above only after recovery verification
and new approval. Use a fresh queue/run ID, one attempt and one authenticated extraction request.
Capture deployment revision, runtime duration limit, UTC request time and Vercel request ID.
Record sanitized reason, fetch run, logs, inventory counters and ownership after completion.
Compare original job identities; a changed upstream listing needs independent review.
Turn the flag off, preserve the audit and restore only the reviewed source configuration.
Rollback means stop new requests and revert application code under the default-off flag.
Keep migration 0007, the audit history and the existing jobs. No schema downgrade is needed.

## Task 4 incident investigation and runtime diagnostics

The client received the application's strategy 503. The supplied database snapshot has one
claimed event and an unfinished attempt. Admission therefore committed. Possible subsequent
paths include a failed ownership fence, cancellation or error in the execution transaction,
uncertain commit, and failure of the recorder itself. There is no upstream status or traceback
from this attempt. The 503 establishes that the handler returned, while the durable rows alone
cannot distinguish which of these paths it took.

### Clock boundaries and transactions

1. Vercel cold start, Python imports, dependency resolution, lazy engine construction,
   authentication and request parsing precede dispatch. The FastAPI dependency creates an
   AsyncSession without checking out a connection. The eight-second application deadline starts
   inside dispatch. The route reports authentication duration after a strategy request is identified.
   Handler elapsed time excludes platform startup and FastAPI dependency setup.
2. Checkout, pool pre-ping on reused connections, connection setup on new connections (asyncpg
   timeout 3 s), stale-task scan, claim and source/platform admission all spend that same eight
   seconds. On the ordinary admitted path without stale recovery there are three SET LOCALs,
   a reclaim scan, a claim, a platform update, a fetch-run insert and a log insert, then commit.
   PostgreSQL now() for claimed_at is the transaction timestamp. The separate platform lease
   uses clock_timestamp(). The reported 6.54 s client-to-claim interval spans different clocks
   and cannot measure admission time or remaining execution budget.
3. A second checkout/transaction applies lock, statement and idle limits (500 ms, 2.5 s and 8 s).
   An ownership query locks queue, source, platform and fetch run. Source/platform/run loads,
   checkpoint restoration and the three-second connector attempt follow. Locks remain held
   over the upstream GET, validation, savepoint and S3B ingestion. The second fence precedes
   the flush, source update, queue update, audit and commit. Ingestion database time includes
   grouped reads, row locks, flushes and constraint checks. Reported client-side DB timings
   include driver/network/server/lock time; they cannot distinguish these independently.
4. A body exception unwinds the transaction before the fresh recorder transaction on the
   same session. asyncio cancellation during a DB await may invalidate the connection;
   the session can acquire another after a successful unwind. The recorder must reacquire,
   apply three limits, recheck all ownership, finalize the existing run, update source/queue/
   platform and log the decision within two seconds. External cancellation propagates.
   A disconnect during commit leaves its server-side outcome ambiguous. Preview durable
   state before any further operator action.

### Reading the trace and selecting budgets

Filter Vercel runtime stdout for strategy_runtime and group by invocation. Use the last started
stage and its completion/error, DB durations, remaining_ms, and task/run IDs. IDs become known
during admission and are provisional until admission.commit completes. remaining_ms switches
to the separate recorder budget at recorder.started. Inspect execution.failed first, then the
recorder outcome and transaction status. context_unwound records the client transaction context
exit; it does not establish a remote commit result. Missing terminal logs can also mean abrupt
termination. A recorded worker failure carries the failed stage in its existing failed event.
No telemetry-only SQL is issued. Secrets, claim tokens, raw exceptions, SQL and headers are excluded.

Keep 8 s execution / 2 s recorder / 30 s lease for the diagnostic build so timing is comparable.
They are unvalidated for this geography. At an illustrative 180 ms per sequential exchange,
eight admission statements cost 1.44 s before commit and twelve recorder statements cost 2.16 s
before commit or checkout. These are sensitivity estimates, not measurements of iad1 or Sydney.
In the virtual-clock tests, 4.0 s admission plus 3.75 s execution succeeds near the boundary;
three sequential 3 s operations cross it, and a 2.1 s recorder stall exhausts its own budget.
Obtain actual distributions from a disposable regional environment before tuning. Size execution
and recorder from their end-to-end high-percentile timings, including checkout and commit,
and reserve additional time for cancellation and rollback. Both must fit inside the usable
heartbeat lease and below the effective function duration including pre-dispatch overhead.
Consider reducing sequential SQL or separately reviewing region alignment if latency dominates.
Keep the fence, per-statement limits and independent recovery. A 60 s project default is reported;
verify the deployed function details and revision. Phase G G6 sets the root `app.py`
FastAPI function `maxDuration` to 30 seconds in `vercel.json`; this is a deployment
ceiling for Preview verification, not a change to the diagnostic execution, recorder,
or lease budgets above. The checkout uses the root app.py FastAPI entrypoint, excludes
the old handler and declares HTTPX HTTP/2, asyncpg and SQLAlchemy in pyproject.toml.

### Task 4 staging procedure (separate approval required)

1. Require green PostgreSQL 16 CI on the patch, 134 cases twice, zero skips and matching nine-table
   snapshots. After deployment approval use staging only, verify revision/function duration,
   leave JOBINDEX_REAL_EXTRACTION=0, scheduling disabled and Cron off. Confirm authenticated
   monitoring. Do not invoke extraction as a deployment check.
2. Before recovery, snapshot the twelve Boulevard jobs, occurrence and change-event checksums,
   task 3 history, and task 4 attempt and lease evidence. With the staging base URL verified and
   the bearer supplied from the existing secret store, use the task 3 runbook's PowerShell
   headers and base URL and the following exact identifiers:

```powershell
$ids = 'source_id=882427ad-5ea0-4b78-b084-9cb99911f68e&run_id=683961a4-da9c-4c3d-9a49-97a58d71e9ad&fetch_run_id=45e03ad3-3d13-47a5-a6cb-3c4af91dd810'
Invoke-RestMethod -Method Post -Uri "$base/api/maintenance/strategy/4/preview?${ids}" -Headers $headers -MaximumRedirection 0
```

3. Expect eligible=true, recovered=0, attempt=1, disposition=abandoned. Stop on any discrepancy.
   Only after explicit approval for the single recovery write:

```powershell
Invoke-RestMethod -Method Post -Uri "$base/api/maintenance/strategy/4/recover?${ids}" -Headers $headers -MaximumRedirection 0
```

4. Verify recovered=1, then eligible=false on re-preview, original fetch-run ID finished and
   abandoned at 1/1, matching tokens released and exactly one abandoned/exhausted event pair.
   Compare all checksums and task 3 history. Recovery cannot recreate the missing historical
   trace. Keep the flag off. Any new live rehearsal needs separate approval, a fresh run ID and
   capture of the new invocation's logs. Roll back the application revision with the flag off
   if instrumentation causes issues; preserve migration 0007 and all audit records.

## Generic real dispatch (Phase H Track B, 2026-12-07)

`POST /api/extract` with `{"mode": "real"}` runs the generic extraction engine (`worker.run_real_dispatch`): claim a bounded batch of `refresh` tasks, resolve each source's connector through the registry, paginate with a persisted cursor checkpoint, ingest via `db.ingestion.ingest_dispatch` (Greenhouse sources route to the existing Greenhouse path), and finalize the fetch run through the claim-fenced queue SQL. It is gated exactly like strategy mode — `JOBINDEX_REAL_EXTRACTION=1` plus the cron secret — and the synthetic default dispatch is unchanged. Nothing here enables hosted extraction.

- **Budgets**: overall time budget (default 20s, API-clamped to 25s) and per-task budget (default 15s); at least one page is always fetched per task so progress is guaranteed. A budget stop mid-pagination marks the task succeeded and enqueues an idempotent follow-up task whose payload carries `cursor`, `seen_external_ids`, and `rejected_before`, so the next invocation resumes instead of restarting.
- **Transaction boundaries** (PERF-02 Track C, JI-PROMPT-2026-12-07-06): the claim batch commits before any task runs; per task, the fenced fetch-run start commits before HTTP, ingestion performs network I/O with no open database transaction, and persist + fenced finalize commit together. A crash between the two transactions leaves an outcome-NULL fetch run that the stale reclaim abandons.
- **S-1 admission** (Track E Phase 3): the real worker builds an `AdmissionContext` after the fetch-run start commits, reconciles once if accounting is stale (`ensure_fresh_accounting`), and passes the context into ingestion; the reservation commits before persist locks, the persist true-up is fenced by the claim token, and `finalize_admission` applies/releases the delta after transaction (2) resolves. Admission counts (`admission_deferred`, `deferred_admitted`, `deferred_expired`, `accounting_stale`) ride the task result and log events. The strategy worker reserves inside a savepoint of its execution transaction after inventory validation and finalizes after the execution transaction resolves. A reservation whose plan handle is lost to an ingestion raise is recovered by TTL expiry + reconciliation. The real dispatch also runs cadence-gated storage maintenance once per dispatch after the claim commit (`run_storage_maintenance`: reconcile/shed/prune/evict, bounded by the remaining dispatch budget, never fatal; summary rides the dispatch result as `storage_maintenance`).
- **Fencing**: every completion write (`finalize_fetch_run`, `mark_task_*`, `update_source_after_run`, fenced `retry_task`) matches the claim token and now reports whether it landed; a lost fence rolls back only that task and the dispatch continues with the remaining tasks (the fenced finalize already prevents publishing under a dead lease; the stale reclaim abandons the fenced-out fetch run). Ingestion defects (`ingestion_error:*`) retry the task with backoff; permanent eligibility/connector failures do not. `finalize_fetch_run` also records `jobs_unchanged`/`jobs_rejected`, and the execution-log detail carries the detail-enrichment counters.
- **Rate limits**: the connector context is built from `source.rate_limit_rps` + `source.max_concurrency`; a 429's `Retry-After` is folded into the source backoff (`backoff_until`) and the retry delay.
- **Scheduling**: `jobindex.scheduler.enqueue_due` inserts one pending task per due validated source (tier-ordered), idempotently via the one-live-per-source index. Enqueueing does not enable extraction; see `../scheduler/README.md`.

## Enrichment follow-ups (Gate 4, JI-PROMPT-2026-12-08-01)

`enrichment.py` implements CONTRACT_V1 (gate4 evidence): listing
persist (generic + Greenhouse) observes every posting into the
`job_enrichment` state machine and immediately enqueues an
`enrichment_followup` task per eligible posting, idempotent on
(job_id, detail_revision). Freshness triggers (detail-only change,
configurable expiry — 7-day default, per-platform registry override —
authorized reprocessing, source re-activation) stale-ify enriched
postings with a new revision; closure cancels pending follow-ups.
Follow-ups claim in aging + round-robin order (one in-flight per
source), fetch detail through the existing connector detail path
under the distributed limiter (no separate quota or priority), and
persist fenced by the claim token. Budgets are claim-time: at most
20 fetches claimed per source per dispatch run; transient failures
retry with jittered exponential backoff up to 4 attempts per
revision, permanent failures terminate the revision, and
budget/deadline stops consume no attempt. Schema: migration
`0027_enrichment` (provisional number; one-running-per-source +
one-live-refresh indexes preserve M5 and listing semantics).
Conformance: `tests/db/test_enrichment_db.py` (§9.1-§9.11, B-side).
Hosted behaviour is not measured.

## Distributed rate limiter (Gate 2, JI-PROMPT-2026-12-08-01)

`ratelimit.py` implements the Gate 1B Option 1A selection: per-request
PostgreSQL reservations with atomic multi-domain admission (source /
host / platform / shared quota domains; distinct rate, burst,
concurrency, daily-quota, strict-spacing and polling-floor semantics).
Pacing state persists across invocations; waits hold no connection;
dispatch revalidates pacing, cooldowns, concurrency and the task
claim fence (M19) before sending. Round-robin + aging fairness gates
admission across sources sharing a domain. Schema: migration
`0026_limiter` (final number/down_revision set at integration
reservation; landing order after Track E 0025). The real-extraction
worker builds the limiter per task; the strategy path keeps its
platform-lease pacing. Slot leasing is not implemented (fallback
requires separate selection). Hosted behaviour is not measured;
Gate 2B evidence is disposable local PostgreSQL 16 + 17.
