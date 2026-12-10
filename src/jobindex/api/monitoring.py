"""Source-health monitoring API.

Read-only, authenticated endpoints that report per-source (website) scraping
visibility and aggregate health. Uses only ``source``, ``fetch_run`` and
``serverless_task_queue`` as authoritative evidence; no new tables.

Two dimensions are tracked separately:

* Health status (``source.health``): healthy / degraded / open / half_open /
  disabled — reflects the circuit-breaker state of the source.
* Active execution status: whether a source currently has a claimed task with a
  valid lease heartbeat (state='running' and heartbeat not expired). Expired
  leases are NOT counted as active scraping. A failed scrape is NOT treated as
  proof that jobs have closed.

All endpoints require the ``JOBINDEX_CRON_SECRET`` bearer token. When the secret
is missing or empty authentication is fail-closed: every protected request is
rejected, never allowed through unauthenticated.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import sys
import time
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.db.session import get_session

router = APIRouter()

# Lease TTL seconds used to decide whether a claimed task is still "active".
# Mirrors jobindex.cloud.worker.DEFAULT_LEASE_TTL_SECONDS (15 minutes).
LEASE_TTL_SECONDS = 900

# Application deadline for the runtime snapshot, in seconds.
# Increased from 3 to 15 for controlled diagnostic rehearsal based on
# observed Vercel runtime measurements showing first DB operation ~3865ms.
SNAPSHOT_DEADLINE_SECONDS = 15


def _extract_sqlstate(exc: BaseException) -> str | None:
    """Extract SQLSTATE from SQLAlchemy exception, its orig, or cause chain."""
    # Check the exception itself
    if hasattr(exc, "sqlstate") and exc.sqlstate:
        return str(exc.sqlstate)
    # Check the orig attribute (DBAPI exception)
    if hasattr(exc, "orig") and exc.orig is not None:
        orig = exc.orig
        if hasattr(orig, "sqlstate") and orig.sqlstate:
            return str(orig.sqlstate)
        # Check postgres-specific pgcode
        if hasattr(orig, "pgcode") and orig.pgcode:
            return str(orig.pgcode)
    # Check cause chain
    cause = getattr(exc, "__cause__", None)
    if cause is not None:
        return _extract_sqlstate(cause)
    # Check context chain
    context = getattr(exc, "__context__", None)
    if context is not None:
        return _extract_sqlstate(context)
    return None


def _log_timing(
    *,
    stage: str,
    event: str,
    started: float,
    deadline: float,
    duration_ms: int | None = None,
    db_ms: int | None = None,
    checkout_ms: int | None = None,
    exception_type: str | None = None,
    sqlstate: str | None = None,
    remaining_ms: int | None = None,
    http_status: int | None = None,
) -> None:
    """Emit a single structured, sanitized timing log line.

    Only scalar, operator-safe fields are logged: no passwords, database URLs,
    authorization headers, raw SQL, or raw exception messages. ``sqlstate`` is
    the PostgreSQL SQLSTATE code when available. ``checkout_ms`` is the time
    spent acquiring a connection from the pool.
    """
    now = time.monotonic()
    # Use explicit remaining_ms if provided (e.g., timeout handler passes 0),
    # otherwise calculate from deadline.
    if remaining_ms is not None:
        calculated_remaining = remaining_ms
    else:
        calculated_remaining = max(0, round((deadline - now) * 1000))
    line = {
        "event": "runtime_timing",
        "stage": stage,
        "outcome": event,
        "elapsed_ms": round((now - started) * 1000),
        "remaining_ms": calculated_remaining,
        "duration_ms": duration_ms,
        "db_ms": db_ms,
        "checkout_ms": checkout_ms,
        "exception_type": exception_type,
        "sqlstate": sqlstate,
        "http_status": http_status,
    }
    line = {k: v for k, v in line.items() if v is not None}
    try:
        print(json.dumps(line, separators=(",", ":")), file=sys.stdout, flush=True)
    except Exception:  # pragma: no cover - diagnostic sink is best effort
        return


# ---------------------------------------------------------------------------
# Authentication (fail-closed)
# ---------------------------------------------------------------------------


def _cron_secret() -> str | None:
    return os.environ.get("JOBINDEX_CRON_SECRET")


def _extract_bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth:
        return None
    if not auth.lower().startswith("bearer "):
        return None
    return auth[7:].strip()


async def require_cron_secret(request: Request) -> None:
    """Require a valid cron-secret bearer token.

    Fail-closed: if ``JOBINDEX_CRON_SECRET`` is missing or empty, or the
    presented bearer token does not match, the request is rejected. Authentication
    is never silently disabled.
    """
    secret = _cron_secret()
    if not secret or not secret.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="monitoring authentication is not configured",
        )
    token = _extract_bearer_token(request)
    # SEC-04: constant-time comparison, matching the cursor path.
    if token is None or not hmac.compare_digest(token, secret.strip()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing or invalid cron secret",
        )


# SEC-25: authenticated POST bodies are small control payloads; cap
# them before parsing so an authenticated caller cannot force
# unbounded memory use.
MAX_REQUEST_BODY_BYTES = 65_536


async def read_bounded_body(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_REQUEST_BODY_BYTES:
        raise HTTPException(
            status_code=413,
            detail="request body too large",
        )
    return body


async def _extract_session() -> AsyncSession:
    """Create the extract session; engine misconfiguration fails 503."""
    from jobindex.db.session import get_session_factory

    try:
        return get_session_factory()()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="database unavailable",
        ) from None


async def require_scheduler_or_admin(
    request: Request, session: AsyncSession | None, body: bytes
) -> str:
    """Authenticate POST /api/extract (SEC-08/SEC-36, M3).

    Accepts either an HMAC-signed scheduler request (scoped to this
    endpoint; requires both activation flags) or the administrative
    cron-secret bearer for manual operator triggers. Scheduler
    signatures are never accepted on monitoring routes. Returns the
    authentication method used. Fail-closed on every failure.
    """
    from jobindex.api.scheduler_auth import (
        SchedulerAuthError,
        load_scheduler_credentials,
        record_nonce,
        scheduler_enabled_env,
        scheduler_environment,
        scheduler_state_enabled,
        verify_signature,
    )

    if request.headers.get("x-jobindex-scheduler-signature"):
        if not scheduler_enabled_env():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="scheduler authentication is not enabled",
            )
        credentials = load_scheduler_credentials()
        if not credentials:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="scheduler authentication is not configured",
            )
        try:
            _key_id, nonce = verify_signature(
                credentials=credentials,
                environment=scheduler_environment(),
                method=request.method,
                endpoint="/api/extract",
                body=body,
                headers=dict(request.headers),
            )
            if session is None:
                raise SchedulerAuthError("scheduler session unavailable")
            if not await scheduler_state_enabled(session):
                raise SchedulerAuthError("scheduler disabled in database state")
            await record_nonce(session, nonce=nonce, body=body)
            await session.commit()
        except SchedulerAuthError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid scheduler signature",
            ) from None
        return "scheduler-signature"
    await require_cron_secret(request)
    return "admin-bearer"


# ---------------------------------------------------------------------------
# Source health row
# ---------------------------------------------------------------------------


async def _fetch_source_rows(
    session: AsyncSession,
) -> list[dict[str, Any]]:
    """Return every source enriched with health, active status and latest run."""
    # Latest fetch run per source (LATERAL) and whether a task is actively
    # claimed with a valid heartbeat.
    sql = text(
        """
        SELECT
            s.id,
            s.platform_key,
            s.tenant_key,
            s.display_name,
            s.entry_url,
            s.enabled,
            s.health,
            s.consecutive_failures,
            s.last_success_at,
            s.last_attempt_at,
            s.next_due_at,
            s.refresh_tier,
            s.rate_limit_rps,
            s.strategy_status,
            p.strategy_cooldown_until,
            (SELECT q.state FROM serverless_task_queue q WHERE q.source_id=s.id
             ORDER BY q.created_at DESC, q.id DESC LIMIT 1) AS latest_task_state,
            p.display_name AS platform_display_name,
            p.family,
            p."class" AS platform_class,
            (
                SELECT EXISTS (
                    SELECT 1
                    FROM serverless_task_queue q
                    WHERE q.source_id = s.id
                      AND q.state = 'running'
                      AND q.heartbeat_at >= clock_timestamp() - (
                          CASE WHEN q.task_kind='strategy_refresh'
                          THEN CAST(:strategy_ttl AS int) ELSE CAST(:lease_ttl AS int) END
                          * interval '1 second')
                )
            ) AS actively_scraping,
            (
                SELECT EXISTS (
                    SELECT 1
                    FROM serverless_task_queue q
                    WHERE q.source_id = s.id AND q.state = 'running'
                )
            ) AS claimed,
            fr.outcome AS latest_outcome,
            fr.started_at AS latest_started_at,
            fr.finished_at AS latest_finished_at,
            fr.jobs_found AS latest_jobs_found,
            fr.error_class AS latest_error_class,
            fr.listing_complete AS latest_listing_complete
        FROM source s
        JOIN platform p ON p.key = s.platform_key
        LEFT JOIN LATERAL (
            SELECT fr2.outcome, fr2.started_at, fr2.finished_at,
                   fr2.jobs_found, fr2.error_class, fr2.listing_complete
            FROM fetch_run fr2
            WHERE fr2.source_id = s.id
            ORDER BY fr2.started_at DESC
            LIMIT 1
        ) fr ON TRUE
        ORDER BY s.platform_key, s.tenant_key
        """
    )
    from jobindex.cloud.strategy_worker import LEASE_SECONDS

    result = await session.execute(
        sql, {"lease_ttl": LEASE_TTL_SECONDS, "strategy_ttl": LEASE_SECONDS}
    )
    return [dict(row) for row in result.mappings()]


def _iso_z(value: Any) -> str | None:
    if value is None:
        return None
    from datetime import UTC, datetime

    if hasattr(value, "tzinfo") and value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    return str(value)


def _source_summary(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": str(row["id"]),
        "platform_key": row["platform_key"],
        "platform_display_name": row["platform_display_name"],
        "family": row["family"],
        "platform_class": row["platform_class"],
        "tenant_key": row["tenant_key"],
        "display_name": row["display_name"],
        "entry_url": row["entry_url"],
        "enabled": bool(row["enabled"]),
        "health": row["health"],
        "actively_scraping": bool(row["actively_scraping"]),
        "claimed": bool(row["claimed"]),
        "strategy": row.get("strategy_status"),
        "task_state": row.get("latest_task_state"),
        "platform_cooldown_until": _iso_z(row.get("strategy_cooldown_until")),
        "consecutive_failures": int(row["consecutive_failures"] or 0),
        "latest_outcome": row["latest_outcome"],
        "latest_error_class": row["latest_error_class"],
        "latest_jobs_found": int(row["latest_jobs_found"] or 0),
        "latest_listing_complete": bool(row["latest_listing_complete"]),
        "last_attempt_at": _iso_z(row["last_attempt_at"]),
        "last_success_at": _iso_z(row["last_success_at"]),
        "next_due_at": _iso_z(row["next_due_at"]),
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/api/monitoring/summary", dependencies=[Depends(require_cron_secret)])
async def monitoring_summary(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Any:
    """Aggregate source-health counts."""
    rows = await _fetch_source_rows(session)

    total = len(rows)
    enabled = sum(1 for r in rows if r["enabled"])
    actively_scraping = sum(1 for r in rows if r["actively_scraping"])
    claimed = sum(1 for r in rows if r["claimed"])
    healthy = sum(1 for r in rows if r["health"] == "healthy")
    degraded = sum(1 for r in rows if r["health"] == "degraded")
    unavailable = sum(1 for r in rows if r["health"] in ("open", "disabled", "half_open"))
    paused = sum(1 for r in rows if not r["enabled"])
    blocked = sum(1 for r in rows if r["latest_error_class"] == "blocked")
    pending_tasks = sum(1 for r in rows if not r["claimed"] and r["enabled"])

    return {
        "total_discovered": total,
        "enabled": enabled,
        "actively_scraping": actively_scraping,
        "claimed": claimed,
        "healthy": healthy,
        "degraded": degraded,
        "unavailable": unavailable,
        "paused": paused,
        "blocked": blocked,
        "pending_tasks": pending_tasks,
    }


@router.get("/api/monitoring/sources", dependencies=[Depends(require_cron_secret)])
async def monitoring_sources(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Any:
    """List every source (website) with its health and active-execution status."""
    rows = await _fetch_source_rows(session)
    return {"sources": [_source_summary(r) for r in rows]}


@router.get("/api/monitoring/sources/{source_id}", dependencies=[Depends(require_cron_secret)])
async def monitoring_source_detail(
    source_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Any:
    """Detail for one source (website)."""
    rows = await _fetch_source_rows(session)
    for row in rows:
        if str(row["id"]) == source_id:
            return _source_summary(row)
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="source not found")


@router.get("/api/monitoring/platforms", dependencies=[Depends(require_cron_secret)])
async def monitoring_platforms(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Any:
    """Source counts grouped by platform."""
    rows = await _fetch_source_rows(session)
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row["platform_key"]
        entry = grouped.setdefault(
            key,
            {
                "platform_key": key,
                "platform_display_name": row["platform_display_name"],
                "family": row["family"],
                "platform_class": row["platform_class"],
                "cooldown_until": _iso_z(row.get("strategy_cooldown_until")),
                "sources": 0,
                "healthy": 0,
                "degraded": 0,
                "unavailable": 0,
                "actively_scraping": 0,
                "blocked": 0,
            },
        )
        entry["sources"] += 1
        if row["health"] == "healthy":
            entry["healthy"] += 1
        elif row["health"] == "degraded":
            entry["degraded"] += 1
        elif row["health"] in ("open", "disabled", "half_open"):
            entry["unavailable"] += 1
        if row["actively_scraping"]:
            entry["actively_scraping"] += 1
        if row["latest_error_class"] == "blocked":
            entry["blocked"] += 1
    return {"platforms": list(grouped.values())}


# ---------------------------------------------------------------------------
# Worker dispatch endpoint (POST /api/extract)
# ---------------------------------------------------------------------------


async def _extract_auth_gate(request: Request) -> None:
    """Session-free authentication gate for POST /api/extract.

    Runs as a route dependency before the session dependency is
    resolved. Cron-secret requests are fully authenticated here.
    Scheduler-signed requests are checked for enablement,
    credentials, and signature validity here; database state and
    nonce recording stay in ``require_scheduler_or_admin``.
    """
    if not request.headers.get("x-jobindex-scheduler-signature"):
        await require_cron_secret(request)
        return
    from jobindex.api.scheduler_auth import (
        SchedulerAuthError,
        load_scheduler_credentials,
        scheduler_enabled_env,
        scheduler_environment,
        verify_signature,
    )

    if not scheduler_enabled_env():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="scheduler authentication is not enabled",
        )
    credentials = load_scheduler_credentials()
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="scheduler authentication is not configured",
        )
    body = await read_bounded_body(request)
    try:
        verify_signature(
            credentials=credentials,
            environment=scheduler_environment(),
            method=request.method,
            endpoint="/api/extract",
            body=body,
            headers=dict(request.headers),
        )
    except SchedulerAuthError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid scheduler signature",
        ) from None


@router.post("/api/extract", dependencies=[Depends(_extract_auth_gate)])
async def run_extract(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Any:
    """Claim and process a bounded batch of extraction tasks.

    Triggered by Supabase Cron via pg_net, or directly for review. Protected by
    the cron secret; fail-closed when the secret is not configured.

    Authentication ordering: the ``_extract_auth_gate`` route
    dependency runs before the session dependency, so an
    unauthenticated request fails 401 even when the database
    engine cannot be constructed (fail-closed, never a 500).
    Direct callers pass a session explicitly; the handler never
    closes a session it does not own.
    """
    loop = asyncio.get_running_loop()
    handler_start = loop.time()
    raw_body = await read_bounded_body(request)
    await require_scheduler_or_admin(request, session, raw_body)
    authenticated = loop.time()

    from jobindex.cloud.worker import DEFAULT_BATCH_SIZE, run_dispatch

    body: dict[str, Any] = {}
    try:
        parsed = json.loads(raw_body) if raw_body else {}
        body = parsed if isinstance(parsed, dict) else {}
    except Exception:
        body = {}

    worker_id = str(
        body.get("worker_id") or os.environ.get("WORKER_ID", f"vercel-{uuid.uuid4().hex[:8]}")
    )
    try:
        batch_size = int(body.get("batch_size", DEFAULT_BATCH_SIZE))
    except (TypeError, ValueError):
        batch_size = DEFAULT_BATCH_SIZE
    batch_size = max(1, min(batch_size, 100))

    if body.get("mode") == "strategy":
        from jobindex import runtime_trace as diag
        from jobindex.cloud.strategy_worker import (
            EXECUTION_SECONDS,
            enabled,
            run_strategy_dispatch,
        )

        with diag.invocation(EXECUTION_SECONDS, started=handler_start):
            diag.event(
                "authentication",
                "accepted",
                measured_ms=round((authenticated - handler_start) * 1000),
            )
            diag.event("request.strategy", "parsed")
            if not enabled():
                raise HTTPException(status_code=403, detail="real extraction is disabled")
            try:
                result = await run_strategy_dispatch(session, worker_id)
                diag.event("request.strategy", "completed")
                return result
            except Exception as exc:
                diag.event("request.strategy", "unavailable", exc=exc, reason="inspect_attempt")
                raise HTTPException(
                    503, "strategy outcome unavailable; inspect attempt status"
                ) from None

    if body.get("mode") == "real":
        # Generic real extraction (Phase H): registry connectors + generic
        # ingestion, bounded and resumable. Gated exactly like strategy
        # mode; the synthetic default below is unchanged.
        from jobindex.cloud.worker import real_extraction_enabled, run_real_dispatch

        if not real_extraction_enabled():
            raise HTTPException(status_code=403, detail="real extraction is disabled")
        try:
            time_budget = float(body.get("time_budget_s", 20.0))
        except (TypeError, ValueError):
            time_budget = 20.0
        time_budget = max(1.0, min(time_budget, 25.0))
        return await run_real_dispatch(
            session, worker_id=worker_id, time_budget_s=time_budget, max_tasks=batch_size
        )

    result = await run_dispatch(session, worker_id=worker_id, batch_size=batch_size)
    return result
@router.get("/api/diagnostics/runtime", dependencies=[Depends(require_cron_secret)])
async def diagnostics_runtime(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Any:
    """Worker/runtime diagnostics: queue depth, active leases, retry schedule,
    platform cooldowns and recent execution log.

    Read-only and authenticated; fail-closed on ``JOBINDEX_CRON_SECRET``.
    Complements ``GET /api/monitoring/*`` (source health) by exposing the state
    of the serverless worker itself so an operator can diagnose why tasks are
    or are not being picked up and processed.

    Each query is timed and logged so an operator can see connection
    acquisition, per-query duration, cumulative elapsed time and remaining
    deadline. Failures log the exact stage, exception type and SQLSTATE without
    exposing secrets, headers, raw SQL or raw exception messages.
    """
    started = time.monotonic()
    deadline = started + SNAPSHOT_DEADLINE_SECONDS
    try:
        _log_timing(
            stage="handler.start",
            event="started",
            started=started,
            deadline=deadline,
            remaining_ms=round(SNAPSHOT_DEADLINE_SECONDS * 1000),
        )
        async with asyncio.timeout(SNAPSHOT_DEADLINE_SECONDS):
            return await _runtime_snapshot(session, started=started, deadline=deadline)
    except TimeoutError:
        _log_timing(
            stage="handler",
            event="timeout",
            started=started,
            deadline=deadline,
            exception_type="TimeoutError",
            remaining_ms=0,
        )
        raise HTTPException(503, "runtime snapshot unavailable") from None
    except SQLAlchemyError as exc:
        _log_timing(
            stage="handler",
            event="error",
            started=started,
            deadline=deadline,
            exception_type=type(exc).__name__,
            sqlstate=_extract_sqlstate(exc),
            remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
        )
        raise HTTPException(503, "runtime snapshot unavailable") from None


async def _timed_execute(
    session: AsyncSession,
    sql: Any,
    params: dict[str, Any] | None,
    *,
    stage: str,
    started: float,
    deadline: float,
) -> Any:
    """Execute one statement and log its acquisition/query timing separately.

    Emits query-start, query-completed, or query-error events with checkout
    and execution timing distinguished. When an exception occurs during
    connection acquisition, the full acquire+execute time is reported as
    both checkout_ms and db_ms to avoid misleading zero-duration checkout.
    """
    # Time the full execute call (includes connection checkout + query execution)
    execute_start = time.monotonic()
    _log_timing(
        stage=stage,
        event="query-start",
        started=started,
        deadline=deadline,
        remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
    )
    try:
        result = await session.execute(sql, params or {})
    except BaseException as exc:
        execute_ms = round((time.monotonic() - execute_start) * 1000)
        # On error, the full execute time includes connection checkout.
        # Report it as both checkout_ms and db_ms to avoid misleading zero-duration.
        _log_timing(
            stage=stage,
            event="query-error",
            started=started,
            deadline=deadline,
            duration_ms=execute_ms,
            db_ms=execute_ms,
            checkout_ms=execute_ms,
            exception_type=type(exc).__name__,
            sqlstate=_extract_sqlstate(exc),
            remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
        )
        raise
    else:
        execute_ms = round((time.monotonic() - execute_start) * 1000)
        # On success, we can't easily separate checkout from query without
        # lower-level instrumentation. Report total as db_ms, checkout as 0
        # (caller can subtract if needed).
        _log_timing(
            stage=stage,
            event="query-completed",
            started=started,
            deadline=deadline,
            duration_ms=execute_ms,
            db_ms=execute_ms,
            checkout_ms=0,
            remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
        )
        return result


async def _timed_scalar(
    session: AsyncSession,
    sql: Any,
    params: dict[str, Any] | None,
    *,
    stage: str,
    started: float,
    deadline: float,
) -> Any:
    """Execute a scalar statement and log its acquisition/query timing separately.

    Emits query-start, query-completed, or query-error events with checkout
    and execution timing distinguished. When an exception occurs during
    connection acquisition, the full acquire+execute time is reported as
    both checkout_ms and db_ms to avoid misleading zero-duration checkout.
    """
    # Time the full scalar call (includes connection checkout + query execution)
    execute_start = time.monotonic()
    _log_timing(
        stage=stage,
        event="query-start",
        started=started,
        deadline=deadline,
        remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
    )
    try:
        result = await session.scalar(sql, params or {})
    except BaseException as exc:
        execute_ms = round((time.monotonic() - execute_start) * 1000)
        # On error, the full execute time includes connection checkout.
        # Report it as both checkout_ms and db_ms to avoid misleading zero-duration.
        _log_timing(
            stage=stage,
            event="query-error",
            started=started,
            deadline=deadline,
            duration_ms=execute_ms,
            db_ms=execute_ms,
            checkout_ms=execute_ms,
            exception_type=type(exc).__name__,
            sqlstate=_extract_sqlstate(exc),
            remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
        )
        raise
    else:
        execute_ms = round((time.monotonic() - execute_start) * 1000)
        # On success, we can't easily separate checkout from query without
        # lower-level instrumentation. Report total as db_ms, checkout as 0
        # (caller can subtract if needed).
        _log_timing(
            stage=stage,
            event="query-completed",
            started=started,
            deadline=deadline,
            duration_ms=execute_ms,
            db_ms=execute_ms,
            checkout_ms=0,
            remaining_ms=max(0, round((deadline - time.monotonic()) * 1000)),
        )
        return result


async def _runtime_snapshot(
    session: AsyncSession, *, started: float, deadline: float
) -> dict[str, Any]:
    from jobindex.cloud.strategy_worker import LEASE_SECONDS

    # Queue depth by state.
    queue_rows = await _timed_execute(
        session,
        text("""
        SELECT state, count(*) AS n
        FROM serverless_task_queue
        GROUP BY state
        ORDER BY state
        """),
        None,
        stage="queue.depth",
        started=started,
        deadline=deadline,
    )
    queue_by_state = {str(row.state): int(row.n) for row in queue_rows.mappings()}

    # Active leases: running tasks whose heartbeat is still within the TTL.
    active_leases = await _timed_execute(
        session,
        text("""
        SELECT q.id AS task_id, q.source_id,
               q.attempts, q.max_attempts, q.heartbeat_at,
               extract(epoch FROM (clock_timestamp() - q.heartbeat_at)) AS heartbeat_age_seconds,
               CASE WHEN q.task_kind='strategy_refresh' THEN CAST(:ttl AS int)
                    ELSE CAST(:synthetic_ttl AS int) END
                   AS ttl_seconds
        FROM serverless_task_queue q
        WHERE q.state = 'running'
          AND q.heartbeat_at >= clock_timestamp() -
              ((CASE WHEN q.task_kind='strategy_refresh' THEN CAST(:ttl AS int)
                     ELSE CAST(:synthetic_ttl AS int) END) * interval '1 second')
        ORDER BY q.heartbeat_at DESC
        LIMIT 50
        """),
        {"ttl": LEASE_SECONDS, "synthetic_ttl": LEASE_TTL_SECONDS},
        stage="queue.active_leases",
        started=started,
        deadline=deadline,
    )
    active = [
        {
            "task_id": int(r.task_id),
            "source_id": str(r.source_id),
            "attempts": int(r.attempts),
            "max_attempts": int(r.max_attempts),
            "heartbeat_at": _iso_z(r.heartbeat_at),
            "heartbeat_age_seconds": round(float(r.heartbeat_age_seconds or 0), 1),
            "ttl_seconds": int(r.ttl_seconds),
        }
        for r in active_leases.mappings()
    ]

    # Retry schedule: failed tasks awaiting retry (attempts remain).
    retry_rows = await _timed_execute(
        session,
        text("""
        SELECT q.id AS task_id, q.source_id, q.attempts, q.max_attempts, q.next_claim_at,
               extract(epoch FROM (q.next_claim_at - clock_timestamp())) AS seconds_until_retry
        FROM serverless_task_queue q
        WHERE q.state = 'pending' AND q.attempts > 0 AND q.attempts < q.max_attempts
        ORDER BY q.next_claim_at ASC
        LIMIT 50
        """),
        None,
        stage="queue.retry_schedule",
        started=started,
        deadline=deadline,
    )
    retry_schedule = [
        {
            "task_id": int(r.task_id),
            "source_id": str(r.source_id),
            "attempts": int(r.attempts),
            "max_attempts": int(r.max_attempts),
            "next_claim_at": _iso_z(r.next_claim_at),
            "seconds_until_retry": round(float(r.seconds_until_retry or 0), 1),
        }
        for r in retry_rows.mappings()
    ]

    # Exhausted tasks (no attempts remain).
    exhausted = await _timed_scalar(
        session,
        text("""
        SELECT count(*) FROM serverless_task_queue
        WHERE state IN ('failed','abandoned') AND attempts >= max_attempts
        """),
        None,
        stage="queue.exhausted",
        started=started,
        deadline=deadline,
    )

    # Platform cooldowns / leases (strategy platforms).
    cooldown_rows = await _timed_execute(
        session,
        text("""
        SELECT left(p.key,128) AS platform_key, p.strategy_cooldown_until, p.strategy_next_at,
               COALESCE(p.strategy_lease_until > now(), false) AS lease_held
        FROM platform p
        WHERE p.strategy_cooldown_until > now()
           OR p.strategy_lease_until > now()
        ORDER BY p.key
        LIMIT 50
        """),
        None,
        stage="platform.cooldowns",
        started=started,
        deadline=deadline,
    )
    platform_cooldowns = [
        {
            "platform_key": r.platform_key,
            "cooldown_until": _iso_z(r.strategy_cooldown_until),
            "next_at": _iso_z(r.strategy_next_at),
            "lease_held": bool(r.lease_held),
        }
        for r in cooldown_rows.mappings()
    ]

    # Execution log tail.
    log_rows = await _timed_execute(
        session,
        text("""
        SELECT task_id, run_id, created_at,
               CASE WHEN event IN ('claimed','succeeded','failed','abandoned','retried','exhausted')
                    THEN event ELSE 'other' END AS event
        FROM serverless_execution_log
        ORDER BY created_at DESC
        LIMIT 50
        """),
        None,
        stage="log.tail",
        started=started,
        deadline=deadline,
    )
    execution_log_tail = [
        {
            "task_id": int(r.task_id) if r.task_id is not None else None,
            "run_id": str(r.run_id) if r.run_id is not None else None,
            "event": r.event,
            "created_at": _iso_z(r.created_at),
        }
        for r in log_rows.mappings()
    ]

    return {
        "queue": {
            "pending": int(queue_by_state.get("pending", 0)),
            "running": int(queue_by_state.get("running", 0)),
            "succeeded": int(queue_by_state.get("succeeded", 0)),
            "failed": int(queue_by_state.get("failed", 0)),
            "abandoned": int(queue_by_state.get("abandoned", 0)),
        },
        "active_leases": active,
        "retry_schedule": retry_schedule,
        "exhausted_tasks": int(exhausted or 0),
        "platform_cooldowns": platform_cooldowns,
        "execution_log_tail": execution_log_tail,
    }


@router.post(
    "/api/maintenance/strategy/{task_id}/{action}", dependencies=[Depends(require_cron_secret)]
)
async def strategy_maintenance(
    task_id: int,
    action: Literal["preview", "recover"],
    source_id: uuid.UUID,
    run_id: uuid.UUID,
    fetch_run_id: uuid.UUID,
    request: Request,
) -> Any:
    await read_bounded_body(request)  # SEC-25: cap before any processing
    from jobindex.cloud.strategy_worker import recover_attempt

    # Session created after parameter validation so a malformed
    # request fails 422 even when the engine cannot be constructed.
    session = await _extract_session()
    try:
        return await recover_attempt(
            session, task_id, source_id, run_id, fetch_run_id, execute=action == "recover"
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "maintenance unavailable; preview again") from None
    finally:
        await session.close()
