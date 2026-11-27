# S3C-2 final acceptance audit

**Technical verdict: PASS** for `dc6033cb90232f01d7cc1a41d34b2f573b1d7272` on `s3c2-runtime-diagnostics`. **Merge decision: pending** documentation approval and Production safety verification.

## Acceptance evidence

| Evidence | Result | Provenance |
|---|---|---|
| GitHub Actions S1 PostgreSQL verification #37 | PostgreSQL 16, 134 tests on each of two passes, zero skips, durable snapshots matched, workflow succeeded | Run and commit association verified by the project operator |
| Offline checks | 426 passed in the previously recorded local selection; eight snapshot timing tests passed; Ruff and Mypy passed | Earlier acceptance audit; no application changes in this review |
| Greenhouse Preview rehearsal | Boulevard task 5 succeeded, 11 unchanged, one stale, zero closed, source claim released | Previously recorded Preview evidence below |

[Run #37, verification job](https://github.com/khanuzair-f15/ATS/actions/runs/46066757675/job/140733824957)

## 1. Original Acceptance Criteria Mapped to Evidence

| # | Original Requirement (from PLAN-S3C-2.md) | Status | Evidence |
|---|-------------------------------------------|--------|----------|
| 1 | Inspect session init / pooling / readiness | ✅ Complete | Documented in `docs/S3C-2-runtime-diagnostics.md` lines 10-11, 28. Session creation is lazy, no checkout; engine has `pool_pre_ping=True`, 3s connect timeout. |
| 2 | Instrument readiness probe + runtime snapshot with structured, sanitized timing logs | ✅ Complete | `monitoring.py`: `_log_timing()` emits `runtime_timing` events; `/readyz` emits `readiness_timing` with `connect_timeout_seconds`. Tests verify sanitization (no secrets, no raw SQL). |
| 3 | Record connection acquisition time, per-query durations, cumulative elapsed, remaining deadline | ✅ Complete | `_timed_execute`/`_timed_scalar` emit both fields for the same timed execute call (success: checkout reported as zero; error: both reflect combined time). Handler logs `handler.start` with `remaining_ms=15000`. Timeout handler passes explicit `remaining_ms=0`. |
| 4 | Log failed stage, exception type, SQLSTATE (no raw messages, no secrets/auth headers) | ✅ Complete | Timeout logs `stage="handler"`, `event="timeout"`, `exception_type="TimeoutError"`, `remaining_ms=0`. SQLAlchemyError logs `sqlstate` via `_extract_sqlstate()`. Tests verify no sensitive data. |
| 5 | Investigate unnecessary sequential DB round trips | ✅ Documented | Investigation report (§30) notes six sequential queries; plausible contributor under cross-region latency but not confirmed as root cause. No consolidation done to preserve guarantees. |
| 6 | Add deterministic latency + timeout tests (offline, real-clock tiny deadline) | ✅ Complete | `tests/cloud/test_runtime_snapshot_timing.py`: 8 new tests covering fast path, slow path (0.1s deadline override), SQLAlchemyError, query errors, checkout vs query timing, sensitive data, readiness probe. |
| 7 | Recommend coordinated timeout budgets + DB region alignment from evidence | ✅ Complete | Report (§32-38) recommends: keep 15s snapshot deadline, 3s connect timeout, 8s execution, 2s failure recording, 30s lease, 60s Vercel max. Region alignment only after timing logs confirm cross-region RTT dominates. |
| 8 | Preserve auth, read-only, fencing, DB guarantees | ✅ Complete | Protected operational endpoints fail-closed on `JOBINDEX_CRON_SECRET`. Read-only snapshot. Fencing via `claim_token` in queue operations. DB guarantees unchanged (134 CI test count preserved). |

---

## 2. Live Extraction Verification (Deployment `ij0a9l27x`)

| Metric | Observed Value | Expected / Budget | Assessment |
|--------|----------------|-------------------|------------|
| Region | Sydney (`syd1`) | Aligned with Supabase | ✅ Region aligned |
| Task ID | 5 (`strategy_refresh`) | — | ✅ |
| Task State | `succeeded` | — | ✅ |
| Attempts | 1/1 | — | ✅ |
| Platform | Greenhouse | — | ✅ |
| Tenant | Boulevard | — | ✅ |
| Extraction Method | `official_api` | — | ✅ |
| Fallback | false | — | ✅ |
| External API Response | HTTP 200 | — | ✅ |
| External API Latency | 179 ms | — | ✅ |
| Backend Request Elapsed | 847 ms | < 8s execution budget | ✅ |
| Fetch Run Duration | 579 ms | — | ✅ |
| Client-Observed Duration | ~2.52 s | < 8s extraction budget | ✅ |
| Jobs Found | 11 | — | ✅ |
| Jobs Unchanged | 11 | — | ✅ |
| Jobs New | 0 | — | ✅ |
| Jobs Updated | 0 | — | ✅ |
| Jobs Stale | 1 | Expected (Lead Counsel) | ✅ |
| Jobs Closed | 0 | No premature closure | ✅ |
| Pages Fetched | 1/1 | — | ✅ |
| Listing Complete | true | — | ✅ |
| Active Canonical Occurrences | 11 | — | ✅ |
| Duplicate Source Postings | 0 | — | ✅ |
| Source Health | healthy | — | ✅ |
| Consecutive Failures | 0 | — | ✅ |
| Source Claim Token | Released | — | ✅ |
| Strategy Checkpoint | Persisted | — | ✅ |
| Queue Claim/Success Events | Committed | — | ✅ |
| Source Remains Disabled | Yes | — | ✅ |

**Overall:** Live extraction succeeded within all budgets. The missing Lead Counsel posting was correctly marked stale without premature closure.

---

## 3. Database Consistency Verification

| Check | Result | Evidence |
|-------|--------|----------|
| Fetch run outcome | `success` | Live evidence |
| `fetch_run.http_status` | **NULL** | See Observation 1 |
| Strategy attempt status | **NULL** | See Observation 1 |
| Job occurrence `last_verified_at` | **NULL** | See Observation 3 |
| Queue `completed_at` vs Fetch run `finished_at` | Queue precedes | See Observation 2 |
| Source claim token released | ✅ | Live evidence |
| Strategy checkpoint persisted | ✅ | Live evidence |
| Queue events committed | ✅ | Live evidence |
| Fencing (claim_token) | ✅ | All queue operations fenced |

---

## 4. Remaining Observations and Root Causes

### Observation 1: `fetch_run.http_status` and Strategy Attempt Status Are NULL for Successful Requests

**Evidence:** Live extraction shows HTTP 200 response (179 ms latency) but `fetch_run.http_status` is NULL. Strategy attempt status also NULL.

**Root Cause:** In `src/jobindex/connectors/strategy.py`, the `_run()` method initializes `status = None` (line 366). For successful requests, `cap.fetch(target)` returns a `ListingPage` but **does not return the HTTP status**. The status is only captured in the exception handler via `_failure()` (line 389). The `fetch_greenhouse()` function in `strategy_greenhouse.py` returns only the `ListingPage`, discarding the `httpx.Response` object that contains the status code.

**Impact:** Non-blocking. Audit trail loses HTTP status for successful extractions. The connector context logs the status internally (line 760, 782 in `context.py`) but it doesn't propagate to the strategy layer.

**Fix Required:** Modify `fetch_greenhouse()` and the `Capability.fetch` protocol to return a tuple `(ListingPage, int)` or a wrapper containing the HTTP status. Update `Attempt` creation to include the status.

### Observation 2: Queue Completion Timestamps Precede Fetch Run Completion Timestamps

**Evidence:** In `strategy_worker.py`, the `run` object (FetchRun model) is updated directly at lines 360-367 with `run.finished_at = finished` (where `finished` comes from the `_fence()` call at line 329). Then `session.flush()` at line 368 persists this. The queue task is marked succeeded at line 388-391 via `queue.mark_task_succeeded()`, which executes `MARK_TASK_SUCCEEDED_SQL` with `completed_at = now()`.

**Interpretation:** PostgreSQL `now()` is the transaction start time. A row written later in a transaction can carry an earlier timestamp than a wall-clock fence check. Queue completion time is not a database commit timestamp. Use task, attempt and fetch-run identifiers to correlate events.

### Observation 3: `job_occurrence.last_verified_at = NULL` During Listing-Based Refresh

**Evidence:** Column is nullable with no default. Not set in `greenhouse_ingestion.py`.

**Root Cause:** By design. `last_verified_at` is documented as "last successful detail fetch" (schema.md line 335). The strategy refresh only performs **listing** (not detail fetches). Detail fetches are a separate operation not executed during the controlled rehearsal.

**Impact:** Non-blocking. Intentional behavior. `last_verified_at` will be populated when detail fetches are implemented and executed.

### Observation 4: Leading Tab Character in Worker ID

**Evidence:** Audit notes "leading tab character in the worker ID" from live deployment.

**Root Cause:** Worker ID is generated in `monitoring.py` line 415-416:
```python
worker_id = str(
    body.get("worker_id") or os.environ.get("WORKER_ID", f"vercel-{uuid.uuid4().hex[:8]}")
)
```
If the `WORKER_ID` environment variable is configured in Vercel with a leading whitespace/tab character (e.g., `"\tvercel-abc123"`), it will be used verbatim.

**Impact:** Non-blocking (cosmetic). Does not affect functionality. The worker ID is used for logging and claim_token correlation only.

**Fix Required:** Add `.strip()` when reading the environment variable, or validate/clean the worker ID at ingestion.

### Observation 5: Runtime Diagnostics Endpoint Retest After Timing Fix

**Deployed Preview evidence.** The initial authenticated runtime snapshot returned HTTP 200 in 2,644 ms. The subsequent series returned HTTP 200 on **10 of 10** authenticated requests, with zero 503s or timeouts. These are operator-verified endpoint measurements. They establish successful responses during that rehearsal. They do not identify the historical 503's cause or verify Production.

**Offline evidence.** Eight timing tests passed. The previously reported 60 repetitions used a mocked session and a 0.1-second test override. The application fix preserves an explicit zero remaining budget on timeout. The original snapshot deadline was 3 seconds; this revision configures 15 seconds. The asyncpg connection timeout remains 3 seconds.

---

## Transaction and recovery boundaries

Admission commits the claim, attempt-specific fetch run and platform reservation before network access. Execution verifies the queue, source and platform tokens and lease, persists eligible postings within a savepoint, then rechecks ownership before publishing the outcome. On failure the execution transaction rolls back. A separate recorder transaction has two seconds to re-fence and record failure. If that transaction cannot complete, scoped recovery can reconcile an expired attempt. Strategy leases last 30 seconds; synthetic task recovery uses a separate 900-second threshold. See the [worker runbook](src/jobindex/cloud/README.md) for recovery prerequisites and verification.

To reproduce the offline diagnostics use `python -m pytest tests/cloud/test_runtime_snapshot_timing.py -v`. The historical 426-pass run used `python -m pytest tests/ -k "not db" -v`; the CI offline command uses the marker selection `-m "not db"`. Keep counts attached to the command that produced them.

## Production safety gate

Production settings are **unverified**. Use the Production scope of the connected Vercel project and the intended Production Supabase project. Record project identifiers and pass/fail evidence privately. Do not export variable values, connection URLs or bearer tokens.

| Variable | Purpose | Required value or safe default | Verification |
|---|---|---|---|
| `JOBINDEX_DATABASE_URL` | SQLAlchemy async database | Dedicated Production PostgreSQL asyncpg URL; local development fallback is unsuitable | Match project reference and pooler/role to the approved Production project using private settings. A healthy readiness probe alone cannot establish database identity. |
| `JOBINDEX_CRON_SECRET` | Authenticates monitoring, dispatch and maintenance | Independent high-entropy Production secret; missing/blank fails closed with 503 | Confirm restricted Production scope and secret-manager reference. After separate deployment approval verify a protected read rejects an invalid bearer with 401 and accepts the authorized one. |
| `JOBINDEX_REAL_EXTRACTION` | Permits the strategy worker to claim a real task | Explicit `0`; absent also denies | Verify effective Production deployment configuration. Unit/DB tests exercise this gate without contacting a live board. |
| `WORKER_ID` | Default worker attribution | Optional; use a stable whitespace-free Production label. Missing value generates a per-request label. | Inspect label formatting and scope; it is not an authentication factor. |
| `JOBINDEX_LOG_LEVEL` | Process logging | `INFO` | Check project setting or code default; avoid diagnostic verbosity containing request data. |
| `JOBINDEX_USER_AGENT` | Identifies outbound connector requests | For any future approved outbound use, supply a real operations contact; code default uses a placeholder | Review contact privately before enabling a connector. |
| `JOBINDEX_HTTP_TIMEOUT_S`, `JOBINDEX_MAX_CONCURRENCY_PER_HOST`, `JOBINDEX_REQUEST_JITTER_MS` | Connector context defaults | 20 seconds, 1 request, 250 ms respectively; strategy budgets can further constrain a request | Compare overrides with `settings.py` and the worker runbook. |
| `JOBINDEX_SECRET_<source_uuid_with_underscores>`, `JOBINDEX_SECRET_DIR` | Optional private connector credential resolution | Leave unset for the public Greenhouse API | Confirm the Production project does not inherit Preview-only source credentials. |

### Flag and startup review

`cloud/strategy_worker.py:enabled()` uses exact string equality with `"1"`. Missing, empty, `0`, `true` and whitespace-padded values disable real strategy execution. In `api/monitoring.py` an authenticated strategy request gets HTTP 403 before dispatch. `run_strategy_dispatch()` checks again before admission. Disabled source scheduling alone is insufficient because a manually authorized strategy task can target a disabled source. The server flag controls the strategy worker. Authenticated synthetic dispatch, scoped maintenance and separately run operator scripts have distinct controls.

Root `app.py` imports the FastAPI app. Its factory reads settings, configures logging and registers routes. The engine/session factory is lazy; startup contains no migration, scheduler installation, queue dispatch or fetch. `vercel.json` selects FastAPI and Sydney and declares no Cron entries. GitHub's verification workflow runs migration upgrade/downgrade against a localhost PostgreSQL service in CI. `supabase/cron.sql` separately installs two active minute schedules if executed; migration 0004 supplies dispatcher functionality. Neither startup nor this CI job applies that scheduling script.

### Manual checks before merge approval

1. Check Vercel's linked repository, Production branch, Git auto-deployment, ignored-build rules, build/install overrides, deployment protection and effective Production variable scope. A merge into the tracked Production branch may deploy immediately. If a deploy is unauthorized, verify the release hold before merging. [Vercel environments](https://vercel.com/docs/deployments/environments)
2. Confirm the distinct Production database project, least-privilege role and compatible Alembic revision `0007_strategy_coordination` through approved read-only evidence. A missing Production DB or schema requires a separate provisioning or migration decision.
3. Confirm Vercel schedules, active Production Supabase Cron jobs and external HTTP triggers are inactive. Inspect both dispatch and worker-trigger schedules. Record evidence with the project and timestamp. Previous Preview observations do not establish Production state.
4. Confirm explicit extraction flag `0`, credential separation and the intended region. Review the documentation diff and obtain release-owner sign-off. No write endpoint is required for this gate.

### Worktree artifacts

Keep `PLAN-S3C-2.md` as historical handoff material; it records the starting revision, constraints and diagnostic investigation. Archive it only with approval. Exclude the six transport artifacts below from the proposed documentation set. Compare them with retained history before deleting any local copy.

- `S3C-2-db-latency-fix.patch` and `S3C-2-db-latency-fix-v2.patch`: earlier monitoring, readiness, timing-test and investigation changes.
- `S3C-2-readiness-ci-fix.patch`: timing-test adjustment.
- `S3C-2-snapshot-deadline-fix.patch`: snapshot, timing-test and documentation adjustment.
- `S3C-2-timing-stability.patch` and `S3C-2-timing-stability-verified.patch`: monitoring timeout diagnostic adjustments.

### Next development phase

The blueprint explicitly orders **S3 → S4 → S5 → S6**. S4 proves the search API and minimal UI on one source. S5 depends on S4, and S6 depends on S5. The existing worker implements some S5 mechanisms early. The mutation log contains no approved change to these dependencies. S4 is accepted as the next proposed phase. Before starting it, reconcile the following blueprint exit evidence.

| S3 gate | Evidence at review | Remaining evidence |
|---|---|---|
| Two distinct employers ingested, with recorded fixtures for both | Boulevard has a verified live run. Atlas and Beacon are explicitly synthetic connector fixtures. | Supply authorized ingestion and provenance for a second real employer, plus recorded fixtures from both employers. |
| Every record has title, company, description, location, source URL and application URL | The rehearsal records aggregate counts. | Review field completeness for each employer and document upstream omissions without fabricating values. |
| Re-ingesting an identical listing creates no duplicates | PostgreSQL ingestion tests cover replay. Boulevard task 5 recorded 11 unchanged and zero duplicate source postings. | Attach employer-scoped replay evidence for the second employer to the handoff. |

Existing evidence may be supplied for these items. Any new live run requires separate authorization.

## 13. Appendix: Live Diagnostics Evidence (Verified 2026-11-28)

### Runtime Snapshot Endpoint Reliability
- Initial successful response: 2644 ms
- Subsequent reliability test: 10/10 HTTP 200 responses
- Average latency: 478.8 ms
- Average excluding first request: 248.2 ms
- Minimum latency: 239 ms
- Maximum latency: 2554 ms
- HTTP 503 errors: zero
- Timeouts: zero

### Live Extraction Evidence (Task #5)
- Platform: Greenhouse (Boulevard)
- Extraction method: `official_api`
- External API latency: 179 ms
- Backend request elapsed: 847 ms
- Fetch run duration: 579 ms
- Client-observed duration: ~2.52 s
- Jobs found: 11 active (independently verified in Supabase)
- Jobs unchanged: 11
- Stale jobs: 1 (Lead Counsel — expected)
- Premature closures: 0
- Duplicate source postings: 0
- Source health: healthy
- Consecutive failures: 0
- Source claim token: released
- Strategy checkpoint: persisted
- Queue events: committed
- Source remains disabled: yes

### Configuration Evidence
- Supabase pg_cron version: 1.6.4 installed
- Supabase cron jobs: none visible
- Vercel JobIndex schedules: none configured
- Boulevard source: disabled
- JOBINDEX_REAL_EXTRACTION: scoped to Preview branch, value=1 confirmed
- Latest env var edit: after tested deployment (distinguish saved vs effective config)
- Real extraction on tested deployment: independently verified
