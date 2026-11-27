"""One explicitly requested real task per authenticated serverless invocation."""

from __future__ import annotations

import asyncio
import math
import os
import time
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex import runtime_trace as diag
from jobindex.cloud import queue
from jobindex.cloud.worker import backoff_seconds, tier_seconds_for
from jobindex.connectors.greenhouse import PLATFORM, discover_board
from jobindex.connectors.strategy import (
    ExtractionStrategyManager,
    Health,
    Method,
    Reason,
    Report,
    Target,
)
from jobindex.connectors.strategy_greenhouse import reviewed_capabilities
from jobindex.db.enums import ErrorClass, FetchOutcome, SourceHealth, TenantStatus
from jobindex.db.greenhouse_ingestion import persist_greenhouse_posts, validate_greenhouse_posts
from jobindex.db.models import FetchRun, Platform, Source

EXECUTION_SECONDS = 8
RECORD_SECONDS = 2
LEASE_SECONDS = 30
PLATFORM_INTERVAL = 2.0
CONFIG_VERSION = 1


def enabled() -> bool:
    return os.environ.get("JOBINDEX_REAL_EXTRACTION") == "1"


class LostClaim(RuntimeError):
    """Another owner or an expired lease makes this result unusable."""


async def _fence(session: AsyncSession, task: dict[str, Any], run_id: str, worker: str) -> datetime:
    # Lock all ownership rows and check wall time again before publishing.
    now = await session.scalar(
        text("""
        SELECT clock_timestamp() FROM serverless_task_queue q
        JOIN source s ON s.id=q.source_id JOIN platform p ON p.key=s.platform_key
        JOIN fetch_run f ON f.queue_id=q.id AND f.source_id=s.id AND f.attempt=q.attempts
        WHERE q.id=:task AND q.source_id=:source AND q.task_kind='strategy_refresh'
          AND q.state='running' AND q.claim_token=:token AND s.claimed_task_token=q.claim_token
          AND p.strategy_token=q.claim_token AND p.strategy_lease_until > clock_timestamp()
          AND q.heartbeat_at > clock_timestamp() - (:ttl * interval '1 second')
          AND f.id=:run AND f.finished_at IS NULL AND f.worker_id=:worker AND q.claimed_by=:worker
        FOR NO KEY UPDATE OF q,s,p,f"""),
        {
            "task": task["id"],
            "token": task["claim_token"],
            "source": task["source_id"],
            "run": run_id,
            "ttl": LEASE_SECONDS,
            "worker": worker,
        },
    )
    if not isinstance(now, datetime):
        raise LostClaim("Strategy claim expired or changed")
    return now


async def _limits(session: AsyncSession) -> None:
    await diag.measured(
        "limits.execute.lock", session.execute(text("SET LOCAL lock_timeout = '500ms'"))
    )
    await diag.measured(
        "limits.execute.statement", session.execute(text("SET LOCAL statement_timeout = '2500ms'"))
    )
    await diag.measured(
        "limits.execute.idle",
        session.execute(text("SET LOCAL idle_in_transaction_session_timeout = '8s'")),
    )


async def _recover(session: AsyncSession, worker: str, only_task: int | None = None) -> int:
    expired = await queue.reclaim_stale_tasks(
        session, LEASE_SECONDS, strategy=True, only_task=only_task
    )
    for task in expired:
        run_id = await queue.abandon_fetch_run(session, task["id"], worker)
        await queue.log_event(
            session,
            task["id"],
            str(task["run_id"]),
            worker,
            "abandoned",
            {"reason": "strategy_lease_expired", "fetch_run_id": run_id},
        )
        await session.execute(
            text("""UPDATE platform SET strategy_token=NULL,strategy_lease_until=NULL
            WHERE strategy_token=:token
            AND key=(SELECT platform_key FROM source WHERE id=:source)"""),
            {"token": task["claim_token"], "source": task["source_id"]},
        )
        requeued = await session.scalar(
            text("""UPDATE serverless_task_queue
            SET state='pending', claim_token=NULL, completed_at=NULL,
                next_claim_at=now()
            WHERE id=:id AND state='abandoned' AND claim_token=:token
            AND attempts < max_attempts RETURNING id"""),
            {"id": task["id"], "token": task["claim_token"]},
        )
        await queue.log_event(
            session,
            task["id"],
            str(task["run_id"]),
            worker,
            "retried" if requeued else "exhausted",
            {"fetch_run_id": run_id},
        )
    return len(expired)


async def _reserve(session: AsyncSession, worker: str) -> tuple[dict[str, Any], str] | None:
    tasks = await diag.measured(
        "reserve.claim_batch", queue.claim_batch(session, worker, 1, strategy=True)
    )
    if not tasks:
        return None
    task = tasks[0]
    diag.identify(task["id"], task["attempts"], task["run_id"])
    diag.event("task.claim", "acquired")
    token = task["claim_token"]
    await diag.measured(
        "reserve.execute",
        session.execute(
            text("""UPDATE platform p SET strategy_token=:token,
        strategy_lease_until=clock_timestamp()+(:ttl * interval '1 second'),
        strategy_next_at=clock_timestamp()+(:spacing * interval '1 second')
        FROM source s WHERE s.id=:source AND p.key=s.platform_key"""),
            {
                "source": task["source_id"],
                "ttl": LEASE_SECONDS,
                "spacing": PLATFORM_INTERVAL,
                "token": token,
            },
        ),
    )
    run_id = await diag.measured(
        "reserve.create_fetch_run_started",
        queue.create_fetch_run_started(
            session, str(task["source_id"]), task["id"], worker, str(token)
        ),
    )
    diag.identify(task["id"], task["attempts"], task["run_id"], run_id)
    await diag.measured(
        "reserve.log_event",
        queue.log_event(
            session,
            task["id"],
            str(task["run_id"]),
            worker,
            "claimed",
            {"fetch_run_id": run_id, "attempt": task["attempts"], "mode": "strategy"},
        ),
    )
    return task, run_id


def _target(source: Source) -> Target | None:
    if (
        source.platform_key != PLATFORM
        or source.connector != PLATFORM
        or source.tenant_status != TenantStatus.VALIDATED
        or source.health in (SourceHealth.OPEN, SourceHealth.DISABLED)
        or source.config.get("strategy_methods") != ["official_api"]
        or source.max_concurrency < 1
        or source.expected_min_jobs < 0
        or source.rate_limit_rps <= 0
    ):
        return None
    try:
        tenant = discover_board(source.entry_url)
    except ValueError:
        return None
    if tenant.entry_url != source.entry_url or tenant.tenant_key != source.tenant_key:
        return None
    return Target(
        source.id,
        PLATFORM,
        tenant,
        frozenset({Method.API}),
        source.expected_min_jobs,
        1 / float(source.rate_limit_rps),
    )


def _error(reason: Reason) -> ErrorClass:
    if reason == Reason.BLOCKED:
        return ErrorClass.BLOCKED
    if reason == Reason.LIMITED:
        return ErrorClass.RATE_LIMITED
    if reason in (Reason.PARSE, Reason.PARTIAL):
        return ErrorClass.PARSE
    if reason in (Reason.IDENTITY, Reason.UNSUPPORTED, Reason.HTTP):
        return ErrorClass.PERMANENT
    return ErrorClass.TRANSIENT


async def _finish(
    session: AsyncSession, worker: str, task: dict[str, Any], run_id: str
) -> dict[str, Any]:
    await _limits(session)
    db_now = await diag.measured("finish.initial_fence", _fence(session, task, run_id, worker))
    started = time.monotonic()
    source = (
        await diag.measured(
            "finish.load_source",
            session.scalars(
                select(Source)
                .where(Source.id == task["source_id"])
                .execution_options(populate_existing=True)
            ),
        )
    ).one()
    platform = (
        await diag.measured(
            "finish.load_platform",
            session.scalars(
                select(Platform)
                .where(Platform.key == source.platform_key)
                .execution_options(populate_existing=True)
            ),
        )
    ).one()
    run = (
        await diag.measured(
            "finish.load_fetch_run",
            session.scalars(
                select(FetchRun)
                .where(FetchRun.id == UUID(run_id))
                .execution_options(populate_existing=True)
            ),
        )
    ).one()
    target = _target(source)
    report: Report | None = None
    checkpoint = None
    cooldown = None
    health, reason, error = Health.UNAVAILABLE, "source_ineligible", ErrorClass.PERMANENT
    partial = False
    retryable = False
    if (
        target
        and enabled()
        and (source.backoff_until is None or source.backoff_until <= db_now)
        and (platform.strategy_cooldown_until is None or platform.strategy_cooldown_until <= db_now)
    ):
        caps = reviewed_capabilities()
        # One actual upstream call per durable task attempt. Retry streaks span invocations.
        caps[PLATFORM][Method.API] = replace(caps[PLATFORM][Method.API], attempts=1, timeout=3)
        with diag.span("checkpoint.restore"):
            manager = ExtractionStrategyManager(
                caps,
                checkpoint=source.strategy_checkpoint,
                clock=lambda: db_now.timestamp() + (time.monotonic() - started),
            )
        report = await diag.measured("finish.run", manager.run(target), db=False)
        with diag.span("checkpoint.encode"):
            checkpoint = manager.checkpoint()
        cooldown = manager.platform_cooldown_until(source.platform_key)
        health, reason = report.health, report.reason.value
        observed = report.attempts[-1].reason if report.attempts else report.reason
        error = _error(observed)
        partial = observed == Reason.PARTIAL
        retryable = observed not in (
            Reason.BLOCKED,
            Reason.IDENTITY,
            Reason.HTTP,
            Reason.UNSUPPORTED,
        )
        if report.attempts:
            run.http_status = report.attempts[-1].status
            diag.event("strategy.result", "observed", status=run.http_status, reason=observed.value)
        if report.inventory is not None:
            try:
                async with session.begin_nested():
                    with diag.span("inventory.validate"):
                        posts, rejected = validate_greenhouse_posts(
                            report.inventory, source.id, source.tenant_key
                        )
                    if rejected or len(posts) < source.expected_min_jobs:
                        raise ValueError("Rejected strategy inventory")
                    run.outcome, run.listing_complete = FetchOutcome.SUCCESS, True
                    run.jobs_found, run.pages_fetched, run.pages_expected = len(posts), 1, 1
                    await diag.measured(
                        "finish.persist_greenhouse_posts",
                        persist_greenhouse_posts(
                            session,
                            source,
                            run,
                            posts,
                            db_now + timedelta(seconds=time.monotonic() - started),
                        ),
                    )
                    await diag.measured("finish.flush", session.flush())
                    await diag.measured(
                        "inventory.constraints_immediate",
                        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE")),
                    )
                    await diag.measured(
                        "inventory.constraints_deferred",
                        session.execute(text("SET CONSTRAINTS ALL DEFERRED")),
                    )
            except (ValueError, SQLAlchemyError) as exc:
                diag.event("inventory.savepoint", "rolled_back", exc=exc, reason="ingestion_failed")
                await diag.measured("finish.refresh", session.refresh(run))
                checkpoint = None
                health, reason, error = Health.UNAVAILABLE, "ingestion_failed", ErrorClass.TRANSIENT
            else:
                error = ErrorClass.NONE
    # Recheck after HTTP and all job mutations. A failed fence rolls back this entire transaction.
    diag.event("finalization", "started")
    finished = await diag.measured("finish.final_fence", _fence(session, task, run_id, worker))
    success = error == ErrorClass.NONE
    delay = backoff_seconds(task["attempts"], 30, 3600)
    if report and report.next_retry_at:
        delay = max(delay, math.ceil(report.next_retry_at - finished.timestamp()))
    if cooldown and cooldown > finished.timestamp():
        platform.strategy_cooldown_until = datetime.fromtimestamp(cooldown, UTC)
    platform.strategy_next_at = finished + timedelta(seconds=PLATFORM_INTERVAL)
    platform.strategy_token = platform.strategy_lease_until = None
    if checkpoint is not None:
        source.strategy_checkpoint = checkpoint
    evidence = {
        "config_version": CONFIG_VERSION,
        "fetch_run_id": run_id,
        "health": health.value,
        "reason": reason,
        "strategy_run": str(report.run_id) if report else None,
        "method": report.selected if report else None,
        "fallback": report.fallback if report else False,
        "last_success_at": report.last_success_at if report else None,
        "last_successful_method": report.last_successful_method if report else None,
        "attempts": [asdict(a) for a in report.attempts] if report else [],
        "next_retry_at": report.next_retry_at if report else None,
        "request_after": finished.timestamp() + (target.interval if target else 0),
        "probe_after": dict(report.probe_after) if report else {},
    }
    if reason == "ingestion_failed":
        prior = source.strategy_status or {}
        evidence["last_success_at"] = prior.get("last_success_at")
        evidence["last_successful_method"] = prior.get("last_successful_method")
    source.strategy_status = evidence
    run.outcome = (
        FetchOutcome.SUCCESS
        if success
        else (FetchOutcome.PARTIAL if partial else FetchOutcome.FAILURE)
    )
    run.finished_at, run.error_class = finished, error
    run.error_detail = None if success else reason
    run.duration_ms = int((time.monotonic() - started) * 1000)
    await diag.measured("finish.flush", session.flush())
    await diag.measured(
        "finish.update_source_after_run",
        queue.update_source_after_run(
            session,
            str(source.id),
            str(task["claim_token"]),
            success=success,
            backoff_seconds=delay,
            tier_seconds=tier_seconds_for(source.refresh_tier),
        ),
    )
    if success and health == Health.DEGRADED:
        await diag.measured(
            "finish.execute",
            session.execute(
                text("UPDATE source SET health='degraded' WHERE id=:id"), {"id": source.id}
            ),
        )
    if success:
        await diag.measured(
            "finish.mark_task_succeeded",
            queue.mark_task_succeeded(session, task["id"], str(task["claim_token"]), evidence),
        )
    else:
        await diag.measured(
            "finish.mark_task_failed",
            queue.mark_task_failed(session, task["id"], str(task["claim_token"]), reason),
        )
    await diag.measured(
        "finish.log_event",
        queue.log_event(
            session,
            task["id"],
            str(task["run_id"]),
            worker,
            "succeeded" if success else "failed",
            evidence,
        ),
    )
    retried = False
    if not success and retryable:
        retried = await diag.measured(
            "finish.retry_task", queue.retry_task(session, task["id"], delay)
        )
        await diag.measured(
            "finish.log_event",
            queue.log_event(
                session,
                task["id"],
                str(task["run_id"]),
                worker,
                "retried" if retried else "exhausted",
                {"fetch_run_id": run_id},
            ),
        )
    return {
        "task_id": task["id"],
        "fetch_run_id": run_id,
        "success": success,
        "retried": retried,
        "reason": reason,
    }


async def _record_failure(
    session: AsyncSession,
    task: dict[str, Any],
    run_id: str,
    worker_id: str,
    started: float,
    reason: str,
    failed_stage: str,
) -> bool:
    """Publish failure only if the original attempt still owns all three leases."""
    async with asyncio.timeout(RECORD_SECONDS):
        async with diag.transaction(session, "recorder"):
            await diag.measured("recorder.acquire", session.connection())
            await _limits(session)
            await diag.measured("record_failure.fence", _fence(session, task, run_id, worker_id))
            token = str(task["claim_token"])
            await diag.measured(
                "record_failure.finalize_fetch_run",
                queue.finalize_fetch_run(
                    session,
                    run_id,
                    token,
                    outcome="failure",
                    worker_id=worker_id,
                    error_class="transient",
                    error_detail=reason,
                    duration_ms=int(1000 * (time.monotonic() - started)),
                ),
            )
            await diag.measured(
                "record_failure.execute",
                session.execute(
                    text("""
                UPDATE source SET strategy_status =
                    COALESCE(strategy_status, '{}'::jsonb) ||
                    jsonb_build_object('health','unavailable',
                        'reason',CAST(:reason AS text),
                        'fetch_run_id',CAST(:run AS text),'attempts','[]'::jsonb,
                        'fallback',false,'method',NULL)
                WHERE id=:source AND claimed_task_token=:token
            """),
                    {
                        "reason": reason,
                        "run": run_id,
                        "source": task["source_id"],
                        "token": token,
                    },
                ),
            )
            await diag.measured(
                "record_failure.update_source_after_run",
                queue.update_source_after_run(
                    session,
                    str(task["source_id"]),
                    token,
                    success=False,
                    backoff_seconds=30,
                    tier_seconds=30,
                ),
            )
            await diag.measured(
                "record_failure.execute",
                session.execute(
                    text("""
                UPDATE platform SET strategy_token=NULL, strategy_lease_until=NULL
                WHERE strategy_token=:token AND key=(
                    SELECT platform_key FROM source WHERE id=:source)
            """),
                    {"token": token, "source": task["source_id"]},
                ),
            )
            await diag.measured(
                "record_failure.mark_task_failed",
                queue.mark_task_failed(session, task["id"], token, reason),
            )
            await diag.measured(
                "record_failure.log_event",
                queue.log_event(
                    session,
                    task["id"],
                    str(task["run_id"]),
                    worker_id,
                    "failed",
                    {"reason": reason, "fetch_run_id": run_id, "stage": failed_stage},
                ),
            )
            retry = await diag.measured(
                "record_failure.retry_task",
                queue.retry_task(session, task["id"], backoff_seconds(task["attempts"], 30, 3600)),
            )
            await diag.measured(
                "record_failure.log_event",
                queue.log_event(
                    session,
                    task["id"],
                    str(task["run_id"]),
                    worker_id,
                    "retried" if retry else "exhausted",
                    {"fetch_run_id": run_id},
                ),
            )
    return retry


async def run_strategy_dispatch(session: AsyncSession, worker_id: str) -> dict[str, Any]:
    if not enabled():
        raise PermissionError("Real extraction is disabled")
    with diag.invocation(EXECUTION_SECONDS) as trace:
        with diag.span("dispatch"):
            return await _dispatch(session, worker_id, trace)


async def _dispatch(session: AsyncSession, worker_id: str, trace: diag.Trace) -> dict[str, Any]:
    deadline = trace.deadline
    async with asyncio.timeout_at(deadline):
        async with diag.transaction(session, "admission"):
            await diag.measured("db.acquire", session.connection())
            await _limits(session)
            abandoned = await diag.measured("dispatch.recover", _recover(session, worker_id))
            reservation = await diag.measured("dispatch.reserve", _reserve(session, worker_id))
    results = []
    if reservation:
        task, run_id = reservation
        diag.identify(task["id"], task["attempts"], task["run_id"], run_id)
        started = time.monotonic()
        try:
            async with asyncio.timeout_at(deadline):
                async with diag.transaction(session, "execution"):
                    await diag.measured("execution.acquire", session.connection())
                    result = await diag.measured(
                        "dispatch.finish", _finish(session, worker_id, task, run_id), db=False
                    )
        except LostClaim as exc:
            diag.event("execution", "lost_fence", exc=exc, reason="lost_claim")
            raise
        except Exception as exc:
            # The extraction transaction (including job changes) has rolled back.
            # Do not copy exception text, SQL parameters or HTTP headers into evidence.
            reason = (
                "worker_timeout"
                if isinstance(exc, TimeoutError)
                else "worker_database_error"
                if isinstance(exc, SQLAlchemyError)
                else "worker_unexpected_error"
            )
            diag.event("execution", "failed", exc=exc, reason=reason)
            failed_stage = trace.failed_stage or "execution.commit"
            trace.deadline = asyncio.get_running_loop().time() + RECORD_SECONDS
            diag.event("recorder", "started")
            try:
                retry = await _record_failure(
                    session, task, run_id, worker_id, started, reason, failed_stage
                )
            except BaseException as recorder_exc:
                code = (
                    "lost_fence"
                    if isinstance(recorder_exc, LostClaim)
                    else "timeout"
                    if isinstance(recorder_exc, TimeoutError)
                    else "cancelled"
                    if isinstance(recorder_exc, asyncio.CancelledError)
                    else "record_failed"
                )
                diag.event("recorder", code, exc=recorder_exc, reason=code)
                raise
            diag.event("recorder", "completed")
            result = {
                "task_id": task["id"],
                "fetch_run_id": run_id,
                "reason": reason,
                "success": False,
                "retried": retry,
            }
        diag.event("task", "succeeded" if result["success"] else "failed", reason=result["reason"])
        results.append(result)
    successes = sum(r["success"] for r in results)
    return {
        "claimed": len(results),
        "processed": len(results),
        "succeeded": successes,
        "failed": len(results) - successes,
        "retried": sum(r["retried"] for r in results),
        "abandoned": abandoned,
        "tasks": results,
    }


async def recover_attempt(
    session: AsyncSession,
    task_id: int,
    source_id: UUID,
    run_id: UUID,
    fetch_run_id: UUID,
    execute: bool,
) -> dict[str, Any]:
    """Preview or reclaim one exact, expired attempt. Never enter dispatch."""
    sql = """
        SELECT q.attempts, q.max_attempts FROM serverless_task_queue q
        JOIN fetch_run f ON f.queue_id=q.id AND f.source_id=q.source_id AND f.attempt=q.attempts
        WHERE q.id=:task AND q.source_id=:source AND q.run_id=:run AND f.id=:fetch
        AND q.task_kind='strategy_refresh' AND q.state='running' AND q.claim_token IS NOT NULL
        AND f.outcome IS NULL AND f.finished_at IS NULL
        AND q.heartbeat_at < now() - (:ttl * interval '1 second')
    """
    async with session.begin():
        await _limits(session)
        if execute:
            sql += " FOR UPDATE OF q SKIP LOCKED"
        row = (
            (
                await session.execute(
                    text(sql),
                    {
                        "task": task_id,
                        "source": source_id,
                        "run": run_id,
                        "fetch": fetch_run_id,
                        "ttl": LEASE_SECONDS,
                    },
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return {"eligible": False, "recovered": 0}
        count = await _recover(session, "strategy-maintenance", task_id) if execute else 0
        return {
            "eligible": True,
            "recovered": count,
            "attempt": row["attempts"],
            "disposition": "pending" if row["attempts"] < row["max_attempts"] else "abandoned",
        }
