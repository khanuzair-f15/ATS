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
    await session.execute(text("SET LOCAL lock_timeout = '500ms'"))
    await session.execute(text("SET LOCAL statement_timeout = '2500ms'"))
    await session.execute(text("SET LOCAL idle_in_transaction_session_timeout = '8s'"))


async def _recover(session: AsyncSession, worker: str) -> int:
    expired = await queue.reclaim_stale_tasks(session, LEASE_SECONDS, strategy=True)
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
    tasks = await queue.claim_batch(session, worker, 1, strategy=True)
    if not tasks:
        return None
    task = tasks[0]
    token = task["claim_token"]
    await session.execute(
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
    )
    run_id = await queue.create_fetch_run_started(
        session, str(task["source_id"]), task["id"], worker, str(token)
    )
    await queue.log_event(
        session,
        task["id"],
        str(task["run_id"]),
        worker,
        "claimed",
        {"fetch_run_id": run_id, "attempt": task["attempts"], "mode": "strategy"},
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
    db_now = await _fence(session, task, run_id, worker)
    started = time.monotonic()
    source = (
        await session.scalars(
            select(Source)
            .where(Source.id == task["source_id"])
            .execution_options(populate_existing=True)
        )
    ).one()
    platform = (
        await session.scalars(
            select(Platform)
            .where(Platform.key == source.platform_key)
            .execution_options(populate_existing=True)
        )
    ).one()
    run = (
        await session.scalars(
            select(FetchRun)
            .where(FetchRun.id == UUID(run_id))
            .execution_options(populate_existing=True)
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
        manager = ExtractionStrategyManager(
            caps,
            checkpoint=source.strategy_checkpoint,
            clock=lambda: db_now.timestamp() + (time.monotonic() - started),
        )
        report = await manager.run(target)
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
        if report.inventory is not None:
            try:
                async with session.begin_nested():
                    posts, rejected = validate_greenhouse_posts(
                        report.inventory, source.id, source.tenant_key
                    )
                    if rejected or len(posts) < source.expected_min_jobs:
                        raise ValueError("Rejected strategy inventory")
                    run.outcome, run.listing_complete = FetchOutcome.SUCCESS, True
                    run.jobs_found, run.pages_fetched, run.pages_expected = len(posts), 1, 1
                    await persist_greenhouse_posts(
                        session,
                        source,
                        run,
                        posts,
                        db_now + timedelta(seconds=time.monotonic() - started),
                    )
                    await session.flush()
                    await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
                    await session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
            except (ValueError, SQLAlchemyError):
                await session.refresh(run)
                checkpoint = None
                health, reason, error = Health.UNAVAILABLE, "ingestion_failed", ErrorClass.TRANSIENT
            else:
                error = ErrorClass.NONE
    # Recheck after HTTP and all job mutations. A failed fence rolls back this entire transaction.
    finished = await _fence(session, task, run_id, worker)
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
    await session.flush()
    await queue.update_source_after_run(
        session,
        str(source.id),
        str(task["claim_token"]),
        success=success,
        backoff_seconds=delay,
        tier_seconds=tier_seconds_for(source.refresh_tier),
    )
    if success and health == Health.DEGRADED:
        await session.execute(
            text("UPDATE source SET health='degraded' WHERE id=:id"), {"id": source.id}
        )
    if success:
        await queue.mark_task_succeeded(session, task["id"], str(task["claim_token"]), evidence)
    else:
        await queue.mark_task_failed(session, task["id"], str(task["claim_token"]), reason)
    await queue.log_event(
        session,
        task["id"],
        str(task["run_id"]),
        worker,
        "succeeded" if success else "failed",
        evidence,
    )
    retried = False
    if not success and retryable:
        retried = await queue.retry_task(session, task["id"], delay)
        await queue.log_event(
            session,
            task["id"],
            str(task["run_id"]),
            worker,
            "retried" if retried else "exhausted",
            {"fetch_run_id": run_id},
        )
    return {
        "task_id": task["id"],
        "fetch_run_id": run_id,
        "success": success,
        "retried": retried,
        "reason": reason,
    }


async def run_strategy_dispatch(session: AsyncSession, worker_id: str) -> dict[str, Any]:
    if not enabled():
        raise PermissionError("Real extraction is disabled")
    async with asyncio.timeout(8):
        async with session.begin():
            await _limits(session)
            abandoned = await _recover(session, worker_id)
            reservation = await _reserve(session, worker_id)
        results = []
        if reservation:
            async with session.begin():
                results.append(await _finish(session, worker_id, *reservation))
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
