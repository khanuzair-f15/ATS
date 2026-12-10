"""Serverless worker orchestration.

This is the core of the Phase 5A execution path. A single invocation:

1. claims a bounded batch of pending tasks (``FOR UPDATE ... SKIP LOCKED``),
2. processes each task (synthetic extraction in Phase 5A; real connectors
   remain out of scope),
3. finalizes a ``fetch_run`` per task (written at claim/start, completed at end,
   ``abandoned`` on worker crash),
4. updates source health and scheduling,
5. retries failed tasks with exponential backoff (no duplicate processing),
6. reclaims leases from crashed workers.

All database access goes through `jobindex.cloud.queue`, so this module can be
tested offline with a mocked async session. No production connector code and no
78-platform inventory changes are introduced here.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.cloud import queue

# ---------------------------------------------------------------------------
# Defaults (tunable via arguments; documented for the deployment requirements)
# ---------------------------------------------------------------------------

DEFAULT_BATCH_SIZE = 5
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_BASE_SECONDS = 30
DEFAULT_BACKOFF_CAP_SECONDS = 3600  # 1 hour
DEFAULT_LEASE_TTL_SECONDS = 900  # 15 minutes (mirrors ADR 0003 reclaim)

# Refresh tier intervals in seconds (mirrors ADR 0003).
TIER_SECONDS = {
    "hot": 6 * 3600,
    "warm": 12 * 3600,
    "cool": 24 * 3600,
    "dormant": 72 * 3600,
}

# Extraction result keys produced by an extract_fn.
EXTRACTION_OUTCOME_SUCCESS = "success"
EXTRACTION_OUTCOME_FAILURE = "failure"
EXTRACTION_OUTCOME_PARTIAL = "partial"


def utcnow() -> datetime:
    return datetime.now(UTC)


def backoff_seconds(attempts: int, base: int, cap: int) -> int:
    """Exponential backoff with a cap: base * 2^(attempts-1), capped.

    ``attempts`` is the post-claim attempt counter (1-based). Deterministic — no
    jitter — so tests can assert exact retry times. Production may add jitter.
    """
    delay = base * (2 ** (attempts - 1))
    return int(min(delay, cap))


def tier_seconds_for(tier: str) -> int:
    return TIER_SECONDS.get(tier, TIER_SECONDS["warm"])


# ---------------------------------------------------------------------------
# Extraction interface
# ---------------------------------------------------------------------------

ExtractFn = Callable[[dict[str, Any]], dict[str, Any]]


def default_extract_fn(task: dict[str, Any]) -> dict[str, Any]:
    """Synthetic extraction used by the Phase 5A proof of concept.

    Reads a deterministic job list from the task payload. Returns a result dict
    describing the extraction outcome. Real connectors (list_page / fetch_detail)
    are intentionally not implemented in Phase 5A.
    """
    payload = task.get("payload") or {}
    fail_count = int(payload.get("fail_count", 0))
    attempt = int(task.get("attempts", 1))

    if fail_count > 0 and attempt <= fail_count:
        return {
            "outcome": EXTRACTION_OUTCOME_FAILURE,
            "error_class": "transient",
            "error_detail": "simulated transient upstream failure",
            "jobs_found": 0,
            "listing_complete": False,
            "http_status": 502,
            "duration_ms": 1200,
        }

    job_count = int(payload.get("job_count", 3))
    return {
        "outcome": EXTRACTION_OUTCOME_SUCCESS,
        "error_class": "none",
        "error_detail": None,
        "jobs_found": job_count,
        "listing_complete": True,
        "http_status": 200,
        "duration_ms": 450,
        "sample_jobs": [{"external_id": f"synthetic-{i}"} for i in range(job_count)],
    }


# ---------------------------------------------------------------------------
# Per-task processing
# ---------------------------------------------------------------------------


async def process_task(
    session: AsyncSession,
    task: dict[str, Any],
    worker_id: str,
    *,
    extract_fn: ExtractFn = default_extract_fn,
    now: Callable[[], datetime] = utcnow,
) -> dict[str, Any]:
    """Process one claimed task end to end inside the caller's transaction.

    Creates a ``fetch_run`` (started), runs the extraction, finalizes the
    ``fetch_run``, updates source health/scheduling, marks the task
    succeeded/failed, and appends execution-log events.
    """
    task_id: int = int(task["id"])
    source_id: str = str(task["source_id"])
    run_id: str = str(task["run_id"])
    claim_token: str = str(task["claim_token"])
    attempts: int = int(task["attempts"])

    started_at = now()
    started_at_monotonic = time.monotonic()
    fetch_run_id = await queue.create_fetch_run_started(
        session, source_id=source_id, queue_id=task_id, worker_id=worker_id, claim_token=claim_token
    )
    await queue.log_event(
        session,
        task_id=task_id,
        run_id=run_id,
        worker_id=worker_id,
        event="claimed",
        detail={
            "attempts": attempts, "fetch_run_id": fetch_run_id, "started_at": started_at.isoformat()
        },
    )

    # Enforce a hard extraction deadline bounded by the lease TTL and the
    # Vercel function execution budget (10s on Hobby). The extraction must
    # complete well within the lease TTL so the heartbeat remains valid and
    # the function returns before the platform timeout.
    _EXTRACTION_DEADLINE_SECONDS = min(
        DEFAULT_LEASE_TTL_SECONDS / 2,  # 7.5s — well within lease TTL
        8.0,  # 8s — under Vercel Hobby's 10s function duration limit
    )

    try:
        extraction: dict[str, Any] = await asyncio.wait_for(
            asyncio.to_thread(extract_fn, task),
            timeout=_EXTRACTION_DEADLINE_SECONDS,
        )
    except TimeoutError:
        extraction = {
            "outcome": EXTRACTION_OUTCOME_FAILURE,
            "error_class": "transient",
            "error_detail": f"extraction deadline exceeded ({_EXTRACTION_DEADLINE_SECONDS}s)",
            "jobs_found": 0,
            "listing_complete": False,
            "http_status": 504,
            "duration_ms": int(_EXTRACTION_DEADLINE_SECONDS * 1000),
        }
    except Exception as exc:  # pragma: no cover - defensive; connectors raise
        extraction = {
            "outcome": EXTRACTION_OUTCOME_FAILURE,
            "error_class": "transient",
            "error_detail": f"extraction raised {type(exc).__name__}",
            "jobs_found": 0,
            "listing_complete": False,
            "http_status": None,
            "duration_ms": None,
        }

    # Refresh heartbeat after extraction before finalizing, so a slow but
    # healthy worker keeps its lease through the commit.
    await queue.refresh_heartbeat(session, task_id=task_id, claim_token=claim_token)

    duration_ms = int((time.monotonic() - started_at_monotonic) * 1000)
    outcome = extraction["outcome"]
    success = outcome == EXTRACTION_OUTCOME_SUCCESS
    error_class = extraction.get("error_class") or ("none" if success else "transient")
    http_status = extraction.get("http_status")

    # Finalize the fetch_run written at claim. Fenced by claim_token so a
    # stale/reclaimed worker cannot overwrite another worker's completed run.
    await queue.finalize_fetch_run(
        session,
        fetch_run_id=fetch_run_id,
        claim_token=claim_token,
        outcome=outcome,
        http_status=http_status,
        error_class=error_class,
        error_detail=extraction.get("error_detail"),
        jobs_found=int(extraction.get("jobs_found", 0)),
        listing_complete=bool(extraction.get("listing_complete", False)),
        duration_ms=duration_ms,
        worker_id=worker_id,
    )

    # Update source health. Fenced by claim_token so a stale/reclaimed worker
    # cannot corrupt source state after its lease expires.
    await queue.update_source_after_run(
        session,
        source_id,
        claim_token=claim_token,
        success=success,
        backoff_seconds=backoff_seconds(
            attempts, DEFAULT_BACKOFF_BASE_SECONDS, DEFAULT_BACKOFF_CAP_SECONDS
        ),
        tier_seconds=tier_seconds_for(payload_tier(task)),
    )

    if success:
        await queue.mark_task_succeeded(
            session,
            task_id,
            claim_token=claim_token,
            result={
                "jobs_found": int(extraction.get("jobs_found", 0)),
                "listing_complete": bool(extraction.get("listing_complete", False)),
                "duration_ms": duration_ms,
            },
        )
        await queue.log_event(
            session,
            task_id=task_id,
            run_id=run_id,
            worker_id=worker_id,
            event="succeeded",
            detail={
                "fetch_run_id": fetch_run_id,
                "jobs_found": int(extraction.get("jobs_found", 0)),
                "duration_ms": duration_ms,
            },
        )
    else:
        await queue.mark_task_failed(
            session,
            task_id,
            claim_token=claim_token,
            error_detail=extraction.get("error_detail"),
        )
        await queue.log_event(
            session,
            task_id=task_id,
            run_id=run_id,
            worker_id=worker_id,
            event="failed",
            detail={
                "fetch_run_id": fetch_run_id,
                "error_class": error_class,
                "error_detail": extraction.get("error_detail"),
                "attempts": attempts,
                "max_attempts": int(task["max_attempts"]),
            },
        )

    return {
        "task_id": task_id,
        "source_id": source_id,
        "run_id": run_id,
        "outcome": outcome,
        "success": success,
        "jobs_found": int(extraction.get("jobs_found", 0)),
        "duration_ms": duration_ms,
    }


def payload_tier(task: dict[str, Any]) -> str:
    payload = task.get("payload") or {}
    return str(payload.get("tier", "warm"))


# ---------------------------------------------------------------------------
# Retry scheduling
# ---------------------------------------------------------------------------


async def schedule_retries(
    session: AsyncSession,
    failed_tasks: list[dict[str, Any]],
    *,
    base_seconds: int = DEFAULT_BACKOFF_BASE_SECONDS,
    cap_seconds: int = DEFAULT_BACKOFF_CAP_SECONDS,
) -> int:
    """Return failed tasks to pending with backoff, if attempts remain.

    Returns the number of tasks re-scheduled for retry.
    """
    retried = 0
    for task in failed_tasks:
        task_id = int(task["id"])
        attempts = int(task["attempts"])
        max_attempts = int(task["max_attempts"])
        if attempts >= max_attempts:
            await queue.log_event(
                session,
                task_id=task_id,
                run_id=str(task["run_id"]),
                worker_id="scheduler",
                event="exhausted",
                detail={"attempts": attempts, "max_attempts": max_attempts},
            )
            continue
        delay = backoff_seconds(attempts, base_seconds, cap_seconds)
        rescheduled = await queue.retry_task(session, task_id, delay)
        if rescheduled:
            await queue.log_event(
                session,
                task_id=task_id,
                run_id=str(task["run_id"]),
                worker_id="scheduler",
                event="retried",
                detail={"attempts": attempts, "next_claim_in_seconds": delay},
            )
            retried += 1
    return retried


# ---------------------------------------------------------------------------
# Top-level dispatch (the serverless function's work)
# ---------------------------------------------------------------------------


async def run_dispatch(
    session: AsyncSession,
    worker_id: str,
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
    extract_fn: ExtractFn = default_extract_fn,
    now: Callable[[], datetime] = utcnow,
    reclaim_ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
) -> dict[str, Any]:
    """Claim and process one bounded batch of serverless extraction tasks.

    Runs in a single transaction so a function timeout before commit rolls
    everything back (tasks return to ``pending``). A hard kill leaves leases in
    ``running`` for ``reclaim_stale_tasks`` to recover on the next invocation.
    """
    claimed = await queue.claim_batch(session, worker_id=worker_id, batch_size=batch_size)

    processed: list[dict[str, Any]] = []
    failed_tasks: list[dict[str, Any]] = []

    for task in claimed:
        result = await process_task(
            session,
            task,
            worker_id,
            extract_fn=extract_fn,
            now=now,
        )
        processed.append(result)
        if not result["success"]:
            failed_tasks.append(task)

    reclaimed = await queue.reclaim_stale_tasks(session, lease_ttl_seconds=reclaim_ttl_seconds)
    for abandoned in reclaimed:
        await queue.abandon_fetch_run(
            session, task_id=int(abandoned["id"]), worker_id=worker_id
        )
        await queue.log_event(
            session,
            task_id=int(abandoned["id"]),
            run_id=str(abandoned["run_id"]),
            worker_id=worker_id,
            event="abandoned",
            detail={"reason": "worker heartbeat expired"},
        )

    retried = await schedule_retries(session, failed_tasks)

    await session.commit()

    return {
        "worker_id": worker_id,
        "claimed": len(claimed),
        "processed": len(processed),
        "succeeded": sum(1 for r in processed if result_success(r)),
        "failed": len(failed_tasks),
        "retried": retried,
        "abandoned": len(reclaimed),
        "tasks": processed,
    }


def result_success(result: dict[str, Any]) -> bool:
    return bool(result["success"])


# ---------------------------------------------------------------------------
# Real extraction dispatch (Phase H C-5)
#
# The synthetic dispatch above remains the default /api/extract behavior.
# Real extraction runs only when JOBINDEX_REAL_EXTRACTION=1 (the same
# gate the strategy path uses) and the caller explicitly selects it;
# nothing here enables hosted extraction by itself.
# ---------------------------------------------------------------------------

DEFAULT_TIME_BUDGET_SECONDS = 20.0
DEFAULT_PER_TASK_BUDGET_SECONDS = 15.0


def real_extraction_enabled() -> bool:
    import os

    return os.environ.get("JOBINDEX_REAL_EXTRACTION") == "1"


class LostFence(RuntimeError):
    """The claim lease was lost mid-run; results must not be published."""


async def _real_connector(
    source: Any,
    *,
    session: AsyncSession | None = None,
    task_id: int | None = None,
    claim_token: str | None = None,
    poll_initiation: bool = False,
) -> tuple[Any, Any, Any]:
    """Build (connector, exit_stack, tenant) for a source via the registry.

    With a session, the connector runs under the PostgreSQL-backed
    distributed limiter (Gate 2): admissions use independent short
    transactions on the same engine, fenced by this task's claim.
    """
    from contextlib import AsyncExitStack

    from jobindex.connectors.base import Tenant
    from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
    from jobindex.connectors.registry import get_connector

    tenant = Tenant(
        source.tenant_key,
        source.entry_url,
        source.discovery_url,
        config=dict(source.config or {}),
    )
    distributed_limiter = None
    if session is not None:
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from jobindex.cloud.ratelimit import PgRateLimiter

        distributed_limiter = PgRateLimiter(
            async_sessionmaker(bind=session.bind, expire_on_commit=False),
            source_id=str(source.id),
            platform_key=source.platform_key,
            source_rate_rps=float(source.rate_limit_rps),
            source_max_concurrency=int(source.max_concurrency),
            shared_key=(source.config or {}).get("shared_domain_key"),
            task_id=task_id,
            claim_token=claim_token,
        )
        if poll_initiation:
            # B60: a fresh listing run's first request is the poll
            # initiation — the only admission the source poll cap
            # governs. Continuations and enrichment never mark.
            distributed_limiter.mark_poll_initiation()
    config = ConnectorConfig(
        source.platform_key,
        tenant,
        str(source.id),
        rate_limit_config=RateLimitConfig(
            requests_per_second=float(source.rate_limit_rps),
            max_concurrency=int(source.max_concurrency),
        ),
        distributed_limiter=distributed_limiter,
    )
    stack = AsyncExitStack()
    context = await stack.enter_async_context(ConnectorContext(config))
    return get_connector(source.platform_key, context), stack, tenant


async def process_task_real(
    session: AsyncSession,
    task: dict[str, Any],
    worker_id: str,
    *,
    deadline: float,
    connector_factory: Callable[[Any], Any] | None = None,
) -> dict[str, Any]:
    """Process one claimed task through a real connector + generic ingestion.

    Claim -> connector via registry -> paginate with a persisted cursor
    checkpoint -> ingest -> finalize the fetch run. Bounded by
    ``deadline`` (monotonic); a budget stop mid-pagination enqueues a
    follow-up task carrying the cursor and seen-id checkpoint so the
    next invocation resumes instead of restarting.

    Transaction boundaries (PERF-2026-12-07-02, Track C): the claim
    batch is committed by the caller before any task runs. This
    function then uses two short transactions — (1) fenced fetch-run
    start + claim log, committed before any HTTP; (2) ingestion
    persist + fenced finalize, committed at the end. No transaction
    or lock is held across upstream network waits. Claim fencing is
    enforced by claim_token in every queue transition, so a lost
    lease still cannot publish: finalize raises LostFence and only
    this task's transaction rolls back. A crash between (1) and (2)
    leaves a running task with an outcome-NULL fetch run, which the
    existing stale-task reclaim abandons before retry.

    Admission (Track E Phase 3, S-1) adds two micro-transactions
    around (2): the reservation runs in its own transaction after
    (1) commits and before persist locks, and ``finalize_admission``
    applies/releases the reserved-bytes delta in its own transaction
    after (2) commits or rolls back. Neither touches claim-fenced
    rows, so fencing semantics are unchanged.
    """
    import math
    from uuid import UUID, uuid4

    from sqlalchemy import select

    from jobindex.db.enums import FetchOutcome, SourceHealth, TenantStatus
    from jobindex.db.ingestion import ingest_dispatch
    from jobindex.db.models import FetchRun, Source
    from jobindex.db.retention import (
        AdmissionContext,
        AdmissionFencedError,
        admission_session_factory,
        ensure_fresh_accounting,
        finalize_admission,
    )

    task_id = int(task["id"])
    source_id = str(task["source_id"])
    run_id = str(task["run_id"])
    claim_token = str(task["claim_token"])
    attempts = int(task["attempts"])
    payload = task.get("payload") or {}
    if isinstance(payload, str):
        import json as _json

        payload = _json.loads(payload)

    started_mono = time.monotonic()
    fetch_run_id = await queue.create_fetch_run_started(
        session, source_id=source_id, queue_id=task_id, worker_id=worker_id, claim_token=claim_token
    )
    await queue.log_event(
        session, task_id=task_id, run_id=run_id, worker_id=worker_id,
        event="claimed",
        detail={"attempts": attempts, "fetch_run_id": fetch_run_id, "mode": "real"},
    )
    run = await session.get(FetchRun, UUID(fetch_run_id))
    source = (
        await session.scalars(
            select(Source)
            .where(Source.id == UUID(source_id))
            .execution_options(populate_existing=True)
        )
    ).one()
    # Commit transaction (1): the fenced fetch-run start is durable and
    # no transaction is open during the HTTP phase below.
    await session.commit()

    # Track E Phase 3 (S-1): the admission reservation runs in its own
    # short transaction through the session factory, before persist
    # locks. fetch_run_committed=True because transaction (1) above
    # committed the fetch_run row, so the reserve transaction can see
    # it and the reservation records it (audit FK); with False the
    # reservation would store fetch_run_id=NULL. The claim token
    # fences the reservation true-up/delta/release to this claim.
    # Factory bound to this session's bind: the engine in production
    # (own connections; transaction (1) already committed), the shared
    # transaction under savepoint-isolated test sessions.
    admission_context = AdmissionContext(
        session_factory=admission_session_factory(session),
        worker_id=worker_id,
        claim_token=claim_token,
        task_id=task_id,
        fetch_run_committed=True,
    )
    # Cadence guard: reconcile once if accounting went stale so a
    # lapsed reconciler does not defer the whole run (reserve itself
    # stays fail-closed on stale accounting, T-S1-03).
    await ensure_fresh_accounting(admission_context)

    async def _finalize_admission(plan: Any, *, committed: bool) -> bool:
        """Apply/release the S-1 reservation after transaction (2) resolves.

        Runs in its own micro-transaction (budget row position 1, then
        the reservation row position 8) and never touches claim-fenced
        rows, so fencing is unchanged. A finalize failure does not
        change the already-resolved persist outcome: the delta/release
        are idempotent, and an unapplied delta or unreleased
        reservation is recovered by the reservation expiry sweep and
        ledger reconciliation (retention S-1). The outcome is flagged
        via ``admission_finalized`` instead of misreporting the task.
        """
        if plan is None:
            return True
        try:
            return await finalize_admission(admission_context, plan, committed=committed)
        except asyncio.CancelledError:
            raise
        except Exception:
            return False

    result = None
    failure_detail: str | None = None
    if (
        source.tenant_status is not TenantStatus.VALIDATED
        or source.health in (SourceHealth.DISABLED, SourceHealth.OPEN)
        or (source.backoff_until is not None and source.backoff_until > utcnow())
    ):
        failure_detail = "source_ineligible"
    else:
        stack = None
        try:
            if connector_factory is not None:
                from jobindex.connectors.base import Tenant

                connector = connector_factory(source)
                tenant = Tenant(source.tenant_key, source.entry_url, source.discovery_url)
            else:
                connector, stack, tenant = await _real_connector(
                    source, session=session, task_id=task_id, claim_token=claim_token,
                    # B60: only a fresh run (no cursor / seen-id
                    # checkpoint) initiates a poll; a budget-stop
                    # continuation resumes the same poll.
                    poll_initiation=(
                        payload.get("cursor") is None
                        and not payload.get("seen_external_ids")
                    ),
                )
            result = await ingest_dispatch(
                session,
                source=source,
                connector=connector,
                tenant=tenant,
                run=run,
                start_cursor=payload.get("cursor"),
                seen_external_ids=payload.get("seen_external_ids") or (),
                rejected_before=int(payload.get("rejected_before") or 0),
                deadline=deadline,
                defer_finalize=True,
                admission_context=admission_context,
                staged=True,
                claim_token=claim_token,
            )
        except KeyError:
            failure_detail = "no_connector_registered"
        except AdmissionFencedError as exc:
            # Persist-time claim fence (E-R05): this worker is stale.
            # Roll back the persist, release the reservation promptly
            # (Gate C finalize obligation), and surface LostFence so
            # the task is never retried by the stale worker; the new
            # claim owner re-runs the source.
            await session.rollback()
            await _finalize_admission(exc.plan, committed=False)
            raise LostFence("persist claim fenced out") from exc
        except Exception as exc:  # ingestion defect: fenced failure + retry
            await session.rollback()
            if getattr(exc, "stale_worker", False):
                raise LostFence("limiter dispatch fence lost (M19)") from exc
            # No admission plan handle exists on this path: ingestion
            # returns the plan only inside IngestionResult, and a raise
            # after reserve_admission (inside ingestion) loses it. The
            # reservation therefore stays active until the S-1 expiry
            # sweep releases it and ledger reconciliation absorbs the
            # drift; do not fabricate a plan here.
            failure_detail = f"ingestion_error:{type(exc).__name__}"
        finally:
            if stack is not None:
                await stack.aclose()

    duration_ms = int((time.monotonic() - started_mono) * 1000)
    if result is None:
        finalized = await queue.finalize_fetch_run(
            session, fetch_run_id=fetch_run_id, claim_token=claim_token,
            outcome="failure", error_class="permanent", error_detail=failure_detail,
            duration_ms=duration_ms, worker_id=worker_id,
        )
        if not finalized:
            raise LostFence("fetch run finalize fenced out")
        await queue.update_source_after_run(
            session, source_id, claim_token=claim_token, success=False,
            backoff_seconds=backoff_seconds(
                attempts, DEFAULT_BACKOFF_BASE_SECONDS, DEFAULT_BACKOFF_CAP_SECONDS
            ),
            tier_seconds=tier_seconds_for(str(source.refresh_tier)),
        )
        await queue.mark_task_failed(
            session, task_id, claim_token=claim_token, error_detail=failure_detail
        )
        # Ingestion defects (e.g. transient DB errors) retry the task
        # with backoff; permanent eligibility/connector failures do not.
        if failure_detail is not None and failure_detail.startswith("ingestion_error:"):
            await queue.retry_task(
                session,
                task_id,
                backoff_seconds(
                    attempts, DEFAULT_BACKOFF_BASE_SECONDS, DEFAULT_BACKOFF_CAP_SECONDS
                ),
                claim_token=claim_token,
            )
        await queue.log_event(
            session, task_id=task_id, run_id=run_id, worker_id=worker_id,
            event="failed",
            detail={
                "fetch_run_id": fetch_run_id,
                "error_detail": failure_detail,
                # No ingestion result: admission counts are the
                # rolled-back effective values (any reservation made
                # before an ingestion raise is expiry-swept, above).
                "admission_deferred": 0,
                "deferred_admitted": 0,
                "deferred_expired": 0,
                "deferred_overflow": 0,
                "accounting_stale": False,
            },
        )
        await session.commit()
        return {
            "task_id": task_id, "source_id": source_id, "run_id": run_id,
            "outcome": "failure", "success": False, "jobs_found": 0,
            "duration_ms": duration_ms, "resumed": False,
            "admission_deferred": 0,
            "deferred_admitted": 0,
            "deferred_expired": 0,
            "deferred_overflow": 0,
            "accounting_stale": False,
            "admission_finalized": True,
        }

    admission_plan = result.admission_plan
    admission_counts = {
        "admission_deferred": result.admission_deferred,
        "deferred_admitted": result.deferred_admitted,
        "deferred_expired": result.deferred_expired,
        "deferred_overflow": result.deferred_overflow,
        "accounting_stale": result.accounting_stale,
    }
    try:
        if not await queue.refresh_heartbeat(session, task_id=task_id, claim_token=claim_token):
            raise LostFence("heartbeat refresh fenced out")
        finalized = await queue.finalize_fetch_run(
            session,
            fetch_run_id=fetch_run_id,
            claim_token=claim_token,
            outcome=str(result.outcome),
            http_status=result.http_status,
            error_class=str(result.error_class),
            error_detail=result.error_detail,
            jobs_found=result.jobs_found,
            jobs_new=result.jobs_new,
            jobs_updated=result.jobs_updated,
            jobs_unchanged=result.jobs_unchanged,
            jobs_rejected=result.jobs_rejected,
            jobs_stale=result.jobs_stale,
            jobs_closed=result.jobs_closed,
            pages_fetched=result.pages_fetched,
            pages_expected=result.pages_expected,
            listing_complete=result.listing_complete,
            duration_ms=duration_ms,
            worker_id=worker_id,
        )
        if not finalized:
            raise LostFence("fetch run finalize fenced out")

        success = result.outcome is FetchOutcome.SUCCESS
        resumable = result.resumable
        backoff = backoff_seconds(
            attempts, DEFAULT_BACKOFF_BASE_SECONDS, DEFAULT_BACKOFF_CAP_SECONDS
        )
        if result.retry_after_seconds:
            backoff = max(backoff, math.ceil(result.retry_after_seconds))
        await queue.update_source_after_run(
            session, source_id, claim_token=claim_token, success=success or resumable,
            backoff_seconds=backoff, tier_seconds=tier_seconds_for(str(source.refresh_tier)),
        )

        resumed = False
        if success or resumable:
            await queue.mark_task_succeeded(
                session, task_id, claim_token=claim_token,
                result={
                    "jobs_found": result.jobs_found,
                    "listing_complete": result.listing_complete,
                    "duration_ms": duration_ms,
                    **admission_counts,
                },
            )
            if resumable:
                # The current task is terminal now, so the one-live-per-source
                # slot is free for the resume follow-up carrying the checkpoint.
                follow_up = await queue.insert_pending_task_idempotent(
                    session,
                    source_id,
                    str(uuid4()),
                    {
                        "tier": str(source.refresh_tier),
                        "platform_key": source.platform_key,
                        "cursor": result.next_cursor,
                        "seen_external_ids": sorted(result.seen_external_ids),
                        "rejected_before": int(payload.get("rejected_before") or 0)
                        + result.jobs_rejected,
                        "resume_of": task_id,
                    },
                )
                resumed = follow_up is not None
            await queue.log_event(
                session, task_id=task_id, run_id=run_id, worker_id=worker_id,
                event="succeeded",
                detail={
                    "fetch_run_id": fetch_run_id,
                    "jobs_found": result.jobs_found,
                    "resumed": resumed,
                    "detail_attempted": result.detail_attempted,
                    "detail_succeeded": result.detail_succeeded,
                    "detail_failed": result.detail_failed,
                    "detail_skipped": result.detail_skipped,
                    "detail_deadline_deferred": result.detail_deadline_deferred,
                    **admission_counts,
                },
            )
        else:
            await queue.mark_task_failed(
                session, task_id, claim_token=claim_token, error_detail=result.error_detail
            )
            retried = await queue.retry_task(session, task_id, backoff, claim_token=claim_token)
            await queue.log_event(
                session, task_id=task_id, run_id=run_id, worker_id=worker_id,
                event="failed",
                detail={
                    "fetch_run_id": fetch_run_id,
                    "error_class": str(result.error_class),
                    "error_detail": result.error_detail,
                    "retried": retried,
                    "detail_attempted": result.detail_attempted,
                    "detail_succeeded": result.detail_succeeded,
                    "detail_failed": result.detail_failed,
                    "detail_skipped": result.detail_skipped,
                    "detail_deadline_deferred": result.detail_deadline_deferred,
                    **admission_counts,
                },
            )

        # Commit transaction (2): persist + fenced finalize become durable
        # together; a LostFence above rolls back only this task.
        await session.commit()
    except LostFence:
        # Roll back transaction (2) before releasing the reservation:
        # the persist true-up holds the reservation row lock until the
        # rollback, and the release micro-transaction must not wait on
        # a transaction this function still owns. Fencing has already
        # decided; the rollback discards persist + finalize together.
        await session.rollback()
        await _finalize_admission(admission_plan, committed=False)
        raise
    except Exception:
        # Includes commit failures. If the commit actually landed, the
        # release is a no-op on the committed reservation (state guard)
        # and reconciliation absorbs the unapplied delta; if it rolled
        # back, the release frees the reservation promptly.
        await session.rollback()
        await _finalize_admission(admission_plan, committed=False)
        raise
    # Transaction (2) committed: apply the reserved-bytes delta in its
    # own micro-transaction (budget row position 1, then reservation 8).
    admission_finalized = await _finalize_admission(admission_plan, committed=True)
    return {
        "task_id": task_id,
        "source_id": source_id,
        "run_id": run_id,
        "outcome": str(result.outcome),
        "success": success,
        "jobs_found": result.jobs_found,
        "listing_complete": result.listing_complete,
        "duration_ms": duration_ms,
        "resumed": resumed,
        **admission_counts,
        "admission_finalized": admission_finalized,
    }


async def run_real_dispatch(
    session: AsyncSession,
    worker_id: str,
    *,
    time_budget_s: float = DEFAULT_TIME_BUDGET_SECONDS,
    per_task_budget_s: float = DEFAULT_PER_TASK_BUDGET_SECONDS,
    max_tasks: int = DEFAULT_BATCH_SIZE,
    connector_factory: Callable[[Any], Any] | None = None,
    reclaim_ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
) -> dict[str, Any]:
    """Claim and process real extraction tasks within a strict time budget.

    Raises PermissionError when real extraction is disabled. The claim
    batch is committed before any task runs (no claim locks are held
    across HTTP); each task then commits its own persist+finalize
    transaction. A lost claim fence rolls back only that task — the
    fenced finalize already prevents publishing under a lost lease —
    and the dispatch continues with the remaining tasks; the stale
    reclaim below abandons the fenced-out task's fetch run.
    """
    if not real_extraction_enabled():
        raise PermissionError("Real extraction is disabled")
    deadline = time.monotonic() + time_budget_s
    claimed = await queue.claim_batch(session, worker_id=worker_id, batch_size=max_tasks)
    await session.commit()

    # S-2 maintenance cadence (Track E Phase 3, F2): once per dispatch,
    # cadence-gated inside run_storage_maintenance (common path is two
    # reads). Runs after the claim commit so no claim locks are held;
    # bounded by the remaining dispatch budget and never fatal.
    maintenance_summary: dict[str, Any] | None = None
    remaining = deadline - time.monotonic()
    if remaining > 1.0:
        try:
            from jobindex.db.retention import (
                admission_session_factory,
                run_storage_maintenance,
            )

            maintenance = await run_storage_maintenance(
                admission_session_factory(session),
                budget_s=max(1.0, min(remaining / 2, 10.0)),
            )
            maintenance_summary = maintenance.summary()
        except Exception as exc:  # maintenance never fails dispatch
            maintenance_summary = {"error": f"{type(exc).__name__}: {exc}"}

    processed: list[dict[str, Any]] = []
    for task in claimed:
        if time.monotonic() >= deadline:
            break
        task_deadline = min(deadline, time.monotonic() + per_task_budget_s)
        try:
            processed.append(
                await process_task_real(
                    session, task, worker_id,
                    deadline=task_deadline, connector_factory=connector_factory,
                )
            )
        except LostFence:
            await session.rollback()
            processed.append(
                {
                    "task_id": int(task["id"]),
                    "source_id": str(task["source_id"]),
                    "run_id": str(task["run_id"]),
                    "outcome": "fence_lost",
                    "success": False,
                    "jobs_found": 0,
                    "duration_ms": 0,
                    "resumed": False,
                    # Persist rolled back with the lost fence (the
                    # reservation was released in process_task_real),
                    # so the effective admission counts are zero.
                    "admission_deferred": 0,
                    "deferred_admitted": 0,
                    "deferred_expired": 0,
                    "deferred_overflow": 0,
                    "accounting_stale": False,
                    "admission_finalized": True,
                }
            )

    # Gate 4: enrichment follow-ups run in the remaining budget with
    # claim-time per-source budget accounting (CONTRACT_V1 §4-§5).
    from jobindex.cloud.enrichment import run_enrichment_dispatch

    enrichment = await run_enrichment_dispatch(
        session,
        worker_id,
        deadline=deadline,
        per_task_budget_s=per_task_budget_s,
        connector_factory=connector_factory,
    )

    reclaimed = await queue.reclaim_stale_tasks(session, lease_ttl_seconds=reclaim_ttl_seconds)
    for abandoned in reclaimed:
        await queue.abandon_fetch_run(session, task_id=int(abandoned["id"]), worker_id=worker_id)
        await queue.log_event(
            session, task_id=int(abandoned["id"]), run_id=str(abandoned["run_id"]),
            worker_id=worker_id, event="abandoned", detail={"reason": "worker heartbeat expired"},
        )
    await session.commit()
    return {
        "worker_id": worker_id,
        "claimed": len(claimed),
        "processed": len(processed),
        "succeeded": sum(1 for r in processed if r["success"]),
        "failed": sum(1 for r in processed if not r["success"]),
        "resumed": sum(1 for r in processed if r.get("resumed")),
        "abandoned": len(reclaimed),
        "storage_maintenance": maintenance_summary,
        "enrichment": enrichment,
        "tasks": processed,
    }
