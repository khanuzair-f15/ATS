# Serverless extraction worker

The authenticated FastAPI endpoint serves the existing synthetic dispatcher and an explicit strategy mode. Synthetic tasks continue using the Phase 5A worker. The synthetic claimer and reclaimer exclude `strategy_refresh`. Only a server configured with `JOBINDEX_REAL_EXTRACTION=1` can service that task kind. A real invocation processes at most one task and recovers at most one expired real claim. No scheduler creates real tasks.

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
python -m alembic upgrade head
python -m pytest -q tests/db/test_strategy_worker.py
python -m pytest -q -m "not db"
python -m ruff check src tests
python -m mypy src
```

Run the existing S1 PostgreSQL Verification workflow on the review branch. It must execute 126 cases twice with zero skips, match nine complete table snapshots after each pass, downgrade/re-upgrade migrations and verify the registry. The strategy integration tests use HTTPX MockTransport.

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
