"""Enrichment follow-ups (JI-PROMPT-2026-12-08-01 Gate 4, CONTRACT_V1).

Implements the contract end to end:

- ``observe_listing`` — the ingestion seam. Called inside the listing
  persist transaction with the run's observations; maintains the
  per-posting state machine (§2), applies M26 freshness triggers (§3)
  at listing-observation time, cancels follow-ups on closure, and
  enqueues ``enrichment_followup`` tasks immediately (§1) with
  (job_id, detail_revision) idempotency.
- ``claim_enrichment_batch`` — fairness-ordered claim (§5): aged
  first (30 s, matching the limiter's ``AGING_WINDOW_S``), then
  round-robin by lifetime source admissions, then FIFO. One
  in-flight task per source (M5) is preserved by the claim predicate
  plus the one-running-per-source unique index.
- ``process_enrichment_task`` — one claimed follow-up: re-checks
  eligibility, fetches detail through the existing connector detail
  path (``fetch_detail`` with ``detail_max_attempts`` retry semantics
  in the connector context) under the distributed limiter (§7),
  persists fenced by the claim token (§1), and applies the failure
  taxonomy (§8): transient failures retry with exponential backoff +
  jitter up to 4 attempts per detail_revision, permanent failures
  terminate the revision, budget/deadline stops leave attempts
  unchanged.
- ``run_enrichment_dispatch`` — claim/process loop with claim-time
  budget accounting (§4): at most 20 fetches claimed per source per
  dispatch run; the 21st eligible posting is never claimed, so its
  attempts stay unchanged.

All detail fetches admit through the same limiter domains as listing
traffic; enrichment has no separate quota or priority.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jobindex.cloud import queue
from jobindex.cloud.ratelimit import AGING_WINDOW_S, platform_caps
from jobindex.connectors.base import RawPosting, Tenant
from jobindex.connectors.context import DeadlineExceeded
from jobindex.db.enums import JobStatus, VerificationStatus
from jobindex.db.ingestion import validate_posting
from jobindex.db.models import Job, JobEnrichment, JobOccurrence, Source
from jobindex.normalize import normalize_posting

TASK_KIND = "enrichment_followup"

# Contract §4/§6 v1 values (D-5 budget; max 4 attempts per revision;
# exponential backoff base 30 s with jitter).
DETAIL_BUDGET_PER_RUN = 20
MAX_ATTEMPTS_PER_REVISION = 4
BACKOFF_BASE_S = 30.0
BACKOFF_CAP_S = 3600.0
# Contract §3 default freshness window; per-platform override via the
# quota-domain registry (platform_caps "freshness_window_days").
DEFAULT_FRESHNESS_WINDOW_DAYS = 7.0
# Budget-stop reschedule delay: the task returns to pending without
# consuming an attempt (contract §8 budget-stop row).
BUDGET_STOP_RESCHEDULE_S = 30

STATE_NEEDS_DETAIL = "needs_detail"
STATE_ENRICHED = "enriched"
STATE_STALE = "stale_detail"
STATE_TRANSIENT = "detail_unavailable_transient"
STATE_PERMANENT = "detail_unavailable_permanent"
STATE_CLOSED = "closed"

TRIGGER_INITIAL = "initial"
TRIGGER_DETAIL_CHANGE = "detail_change"
TRIGGER_FRESHNESS_EXPIRY = "freshness_expiry"
TRIGGER_REPROCESSING = "reprocessing"
TRIGGER_REACTIVATION = "source_reactivation"

_PERMANENT_HTTP_STATUSES = frozenset({401, 403, 404, 410})


class LostFence(RuntimeError):
    """The claim lease was lost mid-fetch; nothing may be written."""


@dataclass(frozen=True)
class Observation:
    """One posting as observed by a listing run's persist phase."""

    job: Job
    prev_description_hash: bytes | None
    prev_status: JobStatus | None  # None when the job is fresh


def freshness_window_days(platform_key: str) -> float:
    caps = platform_caps(platform_key)
    return float(caps.get("freshness_window_days", DEFAULT_FRESHNESS_WINDOW_DAYS))


def backoff_delay_s(attempts: int, *, rng: Callable[[], float] = random.random) -> float:
    """Exponential backoff (base 30 s) with ±50% jitter (contract §6)."""
    base = min(BACKOFF_BASE_S * (2 ** max(attempts - 1, 0)), BACKOFF_CAP_S)
    return float(base * (0.5 + rng()))


# ---------------------------------------------------------------------------
# Enqueue + cancellation (contract §1, §2 closure row)
# ---------------------------------------------------------------------------

_ENQUEUE_SQL = text(
    """
    INSERT INTO serverless_task_queue
        (source_id, run_id, task_kind, payload, max_attempts, next_claim_at)
    VALUES (:source_id, :run_id, 'enrichment_followup', :payload,
            :max_attempts, :next_claim_at)
    ON CONFLICT ((payload->>'job_id'), (payload->>'detail_revision'))
        WHERE task_kind = 'enrichment_followup' DO NOTHING
    RETURNING id
    """
)

_CANCEL_PENDING_SQL = text(
    """
    UPDATE serverless_task_queue
    SET state = 'failed', completed_at = now(),
        error_detail = :reason
    WHERE task_kind = 'enrichment_followup' AND state = 'pending'
      AND payload->>'job_id' = :job_id
    RETURNING id
    """
)


async def enqueue_followup(
    session: AsyncSession,
    *,
    source_id: UUID,
    job: Job,
    detail_revision: int,
    trigger: str,
    next_claim_at: datetime,
) -> int | None:
    """Enqueue one follow-up; duplicate (job, revision) is a no-op (§1)."""
    payload = {
        "job_id": str(job.id),
        "job_origin_identity": f"{source_id}:{job.origin_external_id}",
        "source_id": str(source_id),
        "detail_revision": detail_revision,
        "trigger": trigger,
    }
    result = await session.execute(
        _ENQUEUE_SQL,
        {
            "source_id": source_id,
            "run_id": uuid4(),
            "payload": json.dumps(payload),
            "max_attempts": MAX_ATTEMPTS_PER_REVISION,
            "next_claim_at": next_claim_at,
        },
    )
    row = result.mappings().first()
    return int(row["id"]) if row is not None else None


async def cancel_pending_followups(
    session: AsyncSession, *, job_id: UUID, reason: str
) -> int:
    """Cancel pending follow-ups for a job (closure / inline enrich)."""
    result = await session.execute(
        _CANCEL_PENDING_SQL, {"job_id": str(job_id), "reason": reason}
    )
    return len(result.mappings().all())


# ---------------------------------------------------------------------------
# Listing observation seam (contract §2 transitions, §3 triggers)
# ---------------------------------------------------------------------------


async def observe_listing(
    session: AsyncSession,
    *,
    source: Source,
    observations: list[Observation],
    closed_job_ids: list[UUID],
    now: datetime,
) -> dict[str, int]:
    """Apply enrichment state transitions for one listing run.

    Runs inside the listing persist transaction (the caller commits).
    ``observations`` covers every posting the run persisted as open;
    ``closed_job_ids`` covers postings this run closed. Returns
    transition counters for the run log.
    """
    counters = {"enqueued": 0, "enriched": 0, "stale": 0, "closed": 0, "cancelled": 0}
    if not observations and not closed_job_ids:
        return counters
    job_ids = [obs.job.id for obs in observations] + list(closed_job_ids)
    rows = {
        row.job_id: row
        for row in await session.scalars(
            select(JobEnrichment).where(JobEnrichment.job_id.in_(job_ids))
        )
    }
    window = timedelta(days=freshness_window_days(source.platform_key))

    for job_id in closed_job_ids:
        row = rows.get(job_id)
        if row is None:
            row = JobEnrichment(job_id=job_id, state=STATE_CLOSED, detail_revision=1, attempts=0)
            session.add(row)
            rows[job_id] = row
        row.state = STATE_CLOSED
        row.updated_at = now
        counters["closed"] += 1
        counters["cancelled"] += await cancel_pending_followups(
            session, job_id=job_id, reason="enrichment_cancelled:closed"
        )

    for obs in observations:
        job = obs.job
        row = rows.get(job.id)
        has_detail = job.description_hash is not None
        if row is None:
            row = JobEnrichment(
                job_id=job.id, state=STATE_NEEDS_DETAIL, detail_revision=1, attempts=0
            )
            session.add(row)
            rows[job.id] = row
            if has_detail:
                _mark_enriched(row, job, now)
                counters["enriched"] += 1
            else:
                row.last_trigger = TRIGGER_INITIAL
                if await _enqueue(session, source, job, row, TRIGGER_INITIAL, now):
                    counters["enqueued"] += 1
            continue

        if row.state == STATE_CLOSED:
            # Source re-activation (§3.4): prior permanent state does
            # not carry over; a new revision starts clean.
            row.detail_revision += 1
            row.attempts = 0
            row.next_eligible_at = None
            row.last_trigger = TRIGGER_REACTIVATION
            if has_detail:
                _mark_enriched(row, job, now)
                counters["enriched"] += 1
            else:
                row.state = STATE_NEEDS_DETAIL
                if await _enqueue(session, source, job, row, TRIGGER_REACTIVATION, now):
                    counters["enqueued"] += 1
            row.updated_at = now
            continue

        if has_detail:
            if row.state == STATE_ENRICHED:
                if job.description_hash != row.enriched_description_hash:
                    await _go_stale(
                        session, source, job, row, TRIGGER_DETAIL_CHANGE, now, counters
                    )
                elif row.enriched_at is not None and now - row.enriched_at > window:
                    await _go_stale(
                        session, source, job, row, TRIGGER_FRESHNESS_EXPIRY, now, counters
                    )
                else:
                    row.updated_at = now
            else:
                # Detail arrived with the listing (inline detail phase
                # or listing-carried description): eligible states
                # resolve to enriched; any queued follow-up is moot.
                _mark_enriched(row, job, now)
                row.last_trigger = TRIGGER_DETAIL_CHANGE
                counters["enriched"] += 1
                counters["cancelled"] += await cancel_pending_followups(
                    session, job_id=job.id, reason="enrichment_cancelled:detail_present"
                )
            continue

        # No detail after this observation.
        if row.state == STATE_ENRICHED:
            # Detail disappeared from the listing: the enriched detail
            # is invalidated (detail-only change, §3.1).
            await _go_stale(
                session, source, job, row, TRIGGER_DETAIL_CHANGE, now, counters
            )
        elif row.state in (STATE_NEEDS_DETAIL, STATE_STALE):
            # Still eligible; ensure a claimable follow-up exists
            # (idempotent — a live task makes this a no-op).
            if await _enqueue(
                session, source, job, row, row.last_trigger or TRIGGER_INITIAL, now
            ):
                counters["enqueued"] += 1
            row.updated_at = now
        elif row.state == STATE_TRANSIENT:
            if row.next_eligible_at is None or row.next_eligible_at <= now:
                if await _enqueue(
                    session, source, job, row, row.last_trigger or TRIGGER_INITIAL, now
                ):
                    counters["enqueued"] += 1
            row.updated_at = now
        # STATE_PERMANENT: terminal for this revision until a §3 trigger.
    await session.flush()
    return counters


def _mark_enriched(row: JobEnrichment, job: Job, now: datetime) -> None:
    row.state = STATE_ENRICHED
    row.enriched_at = now
    row.enriched_description_hash = job.description_hash
    row.next_eligible_at = None
    row.updated_at = now


async def _go_stale(
    session: AsyncSession,
    source: Source,
    job: Job,
    row: JobEnrichment,
    trigger: str,
    now: datetime,
    counters: dict[str, int],
) -> None:
    row.state = STATE_STALE
    row.detail_revision += 1
    row.attempts = 0
    row.next_eligible_at = None
    row.last_trigger = trigger
    row.updated_at = now
    counters["stale"] += 1
    if await _enqueue(session, source, job, row, trigger, now):
        counters["enqueued"] += 1


async def _enqueue(
    session: AsyncSession,
    source: Source,
    job: Job,
    row: JobEnrichment,
    trigger: str,
    now: datetime,
) -> bool:
    next_claim_at = (
        row.next_eligible_at
        if row.next_eligible_at and row.next_eligible_at > now
        else now
    )
    task_id = await enqueue_followup(
        session,
        source_id=source.id,
        job=job,
        detail_revision=row.detail_revision,
        trigger=trigger,
        next_claim_at=next_claim_at,
    )
    return task_id is not None


async def request_reprocessing(
    session: AsyncSession,
    *,
    source: Source,
    job_ids: list[UUID],
    now: datetime,
) -> int:
    """Authorized reprocessing (§3.3): stale-ify scoped postings.

    Operator/decision-driven (e.g. a parser fix); scoped by the
    caller to a platform/source/revision set. Closed postings are
    untouched. Returns the number of postings moved to stale_detail.
    """
    counters = {"enqueued": 0, "stale": 0}
    rows = {
        row.job_id: row
        for row in await session.scalars(
            select(JobEnrichment).where(JobEnrichment.job_id.in_(job_ids))
        )
    }
    jobs = {
        job.id: job
        for job in await session.scalars(select(Job).where(Job.id.in_(job_ids)))
    }
    moved = 0
    for job_id in job_ids:
        job = jobs.get(job_id)
        if job is None or job.status is JobStatus.CLOSED:
            continue
        row = rows.get(job_id)
        if row is None:
            row = JobEnrichment(
                job_id=job_id, state=STATE_NEEDS_DETAIL, detail_revision=1, attempts=0
            )
            session.add(row)
        if row.state == STATE_CLOSED:
            continue
        await _go_stale(session, source, job, row, TRIGGER_REPROCESSING, now, counters)
        moved += 1
    await session.flush()
    return moved


# ---------------------------------------------------------------------------
# Fairness-ordered claim (contract §5)
# ---------------------------------------------------------------------------

_CLAIM_SQL = text(
    """
    WITH candidate AS (
        SELECT q.id
        FROM serverless_task_queue q
        JOIN job_enrichment e
          ON e.job_id = (q.payload->>'job_id')::uuid
         AND e.detail_revision = (q.payload->>'detail_revision')::int
        LEFT JOIN rate_domain d
          ON d.domain_key = 'source:' || q.source_id::text
        WHERE q.state = 'pending'
          AND q.task_kind = 'enrichment_followup'
          AND q.next_claim_at <= clock_timestamp()
          AND (e.state IN ('needs_detail', 'stale_detail')
               OR (e.state = 'detail_unavailable_transient'
                   AND (e.next_eligible_at IS NULL
                        OR e.next_eligible_at <= clock_timestamp())))
          AND NOT EXISTS (
              SELECT 1 FROM serverless_task_queue r
              WHERE r.source_id = q.source_id AND r.state = 'running'
          )
          AND q.source_id <> ALL(CAST(:excluded_sources AS uuid[]))
        ORDER BY
          (q.created_at <= clock_timestamp()
               - make_interval(secs => :aging_s)) DESC,
          -- PERF-2026-12-10-05: within the aged tier, oldest first.
          -- Ordering aged tasks by lifetime admissions_total lets a
          -- low-counter source's stream indefinitely precede an
          -- older task from a high-counter source (wait bounded
          -- only by the lifetime counter gap). Fresh tasks keep
          -- round-robin by admissions_total.
          CASE WHEN q.created_at <= clock_timestamp()
               - make_interval(secs => :aging_s)
               THEN q.created_at END ASC NULLS LAST,
          COALESCE(d.admissions_total, 0) ASC,
          q.created_at ASC,
          q.id ASC
        LIMIT 1
    )
    , claimed AS (
        UPDATE serverless_task_queue q
        SET state = 'running',
            claim_token = gen_random_uuid(),
            claimed_by = :worker_id,
            claimed_at = clock_timestamp(),
            heartbeat_at = clock_timestamp(),
            attempts = q.attempts + 1
        FROM candidate c
        WHERE q.id = c.id
        RETURNING q.id, q.source_id, q.run_id, q.claim_token, q.task_kind,
                  q.payload, q.attempts, q.max_attempts
    )
    UPDATE source s
    SET claimed_task_token = c.claim_token
    FROM claimed c
    WHERE s.id = c.source_id
    RETURNING c.id, c.source_id, c.run_id, c.claim_token, c.task_kind,
              c.payload, c.attempts, c.max_attempts
    """
)

_RELEASE_SOURCE_TOKEN_SQL = text(
    """
    UPDATE source SET claimed_task_token = NULL
    WHERE id = :source_id AND claimed_task_token = :claim_token
    """
)


async def _release_source_token(
    session: AsyncSession, *, source_id: UUID, claim_token: str
) -> None:
    await session.execute(
        _RELEASE_SOURCE_TOKEN_SQL,
        {"source_id": source_id, "claim_token": claim_token},
    )


async def claim_enrichment_task(
    session: AsyncSession,
    *,
    worker_id: str,
    excluded_source_ids: list[UUID],
) -> dict[str, Any] | None:
    """Claim the single fairest eligible follow-up (one per source, M5).

    The caller commits the claim before any HTTP, exactly like the
    listing claim batch. ``excluded_source_ids`` carries the sources
    whose per-run budget is already exhausted (claim-time accounting).
    """
    result = await session.execute(
        _CLAIM_SQL,
        {
            "worker_id": worker_id,
            "aging_s": AGING_WINDOW_S,
            "excluded_sources": [str(s) for s in excluded_source_ids],
        },
    )
    row = result.mappings().first()
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Follow-up processing (contract §6-§8)
# ---------------------------------------------------------------------------

_RESCHEDULE_SQL = text(
    """
    UPDATE serverless_task_queue
    SET state = 'pending', claimed_by = NULL, claimed_at = NULL,
        heartbeat_at = NULL, attempts = attempts - 1,
        next_claim_at = now() + (:delay_s * interval '1 second')
    WHERE id = :task_id AND state = 'running' AND claim_token = :claim_token
    RETURNING id
    """
)


def _classify_failure(exc: BaseException) -> str:
    """Contract §8 taxonomy: 'permanent' | 'transient' | 'budget'."""
    if isinstance(exc, DeadlineExceeded):
        return "budget"
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code in _PERMANENT_HTTP_STATUSES:
            return "permanent"
        return "transient"
    # Parse/validation failures and transport errors are transient-class.
    return "transient"


async def process_enrichment_task(
    session: AsyncSession,
    task: dict[str, Any],
    worker_id: str,
    *,
    deadline: float,
    connector_factory: Callable[[Any], Any] | None = None,
    now: Callable[[], datetime] | None = None,
    rng: Callable[[], float] = random.random,
) -> dict[str, Any]:
    """Process one claimed follow-up end to end.

    The claim is already committed by the caller. The fetch runs with
    no transaction open; persistence happens in one short transaction
    fenced by the claim token (heartbeat re-check + fenced task
    transitions), so a reclaimed worker writes nothing.
    """
    from jobindex.cloud.worker import _real_connector

    now_fn = now or (lambda: datetime.now(UTC))
    task_id = int(task["id"])
    claim_token = str(task["claim_token"])
    payload = task.get("payload") or {}
    if isinstance(payload, str):
        payload = json.loads(payload)
    job_id = UUID(str(payload["job_id"]))
    revision = int(payload["detail_revision"])
    started_mono = time.monotonic()

    job = await session.get(Job, job_id)
    enrichment = await session.get(JobEnrichment, job_id)
    source = await session.get(Source, UUID(str(task["source_id"])))
    if job is None or enrichment is None or source is None:
        raise LostFence("follow-up target vanished before processing")
    occurrence = (
        await session.scalars(
            select(JobOccurrence).where(
                JobOccurrence.job_id == job_id,
                JobOccurrence.source_id == source.id,
            )
        )
    ).first()
    await session.commit()  # release read txn before HTTP

    def _result(outcome: str, fetched: bool) -> dict[str, Any]:
        return {
            "task_id": task_id,
            "source_id": str(source.id),
            "job_id": str(job_id),
            "outcome": outcome,
            "fetched": fetched,
            "duration_ms": int((time.monotonic() - started_mono) * 1000),
        }

    # Eligibility re-check (contract §2): closed/enriched work never
    # fetches, even if the task was claimed before the transition.
    if job.status is JobStatus.CLOSED or enrichment.state == STATE_CLOSED:
        await queue.mark_task_succeeded(
            session, task_id, claim_token=claim_token,
            result={"cancelled": "closed"},
        )
        await _release_source_token(session, source_id=source.id, claim_token=claim_token)
        await session.commit()
        return _result("cancelled_closed", fetched=False)
    if enrichment.state == STATE_ENRICHED or enrichment.detail_revision != revision:
        await queue.mark_task_succeeded(
            session, task_id, claim_token=claim_token,
            result={"cancelled": "superseded"},
        )
        await _release_source_token(session, source_id=source.id, claim_token=claim_token)
        await session.commit()
        return _result("cancelled_superseded", fetched=False)

    posting = RawPosting(
        external_id=job.origin_external_id,
        title=occurrence.title_as_posted if occurrence else job.title,
        source_url=occurrence.source_url if occurrence else source.entry_url,
        apply_urls=tuple(occurrence.apply_urls or ()) if occurrence else (),
        location_raw=occurrence.location_as_posted if occurrence else job.location_raw,
    )

    stack = None
    detailed: RawPosting | None = None
    failure: str | None = None
    failure_detail: str | None = None
    try:
        if connector_factory is not None:
            connector = connector_factory(source)
            tenant = Tenant(source.tenant_key, source.entry_url, source.discovery_url)
        else:
            connector, stack, tenant = await _real_connector(
                source, session=session, task_id=task_id, claim_token=claim_token
            )
        context = getattr(connector, "context", None)
        if context is not None:
            context.deadline = deadline
        detailed = await connector.fetch_detail(tenant, posting)
    except Exception as exc:
        if getattr(exc, "stale_worker", False):
            raise LostFence("limiter dispatch fence lost (M19)") from exc
        failure = _classify_failure(exc)
        failure_detail = type(exc).__name__
    finally:
        if stack is not None:
            await stack.aclose()

    if failure == "budget":
        # Deadline/budget stop: attempts unchanged (§8). Return the
        # task to pending without consuming the claim's attempt bump.
        rescheduled = await session.execute(
            _RESCHEDULE_SQL,
            {
                "task_id": task_id,
                "claim_token": claim_token,
                "delay_s": BUDGET_STOP_RESCHEDULE_S,
            },
        )
        if rescheduled.mappings().first() is None:
            raise LostFence("budget-stop reschedule fenced out")
        await _release_source_token(session, source_id=source.id, claim_token=claim_token)
        await session.commit()
        return _result("budget_stop", fetched=False)

    validated: RawPosting | None = None
    if detailed is not None:
        candidate, _reason = validate_posting(detailed, source.platform_key)
        if candidate is not None and candidate.external_id == job.origin_external_id:
            validated = candidate
    if failure is None and (validated is None or not validated.description_html.strip()):
        failure = "transient"  # empty/unparseable detail: transient-class (§8)
        failure_detail = "detail_empty_or_unparseable"

    # Persist transaction: fence first, then write.
    if not await queue.refresh_heartbeat(session, task_id=task_id, claim_token=claim_token):
        raise LostFence("heartbeat refresh fenced out")
    enrichment = await session.get(
        JobEnrichment, job_id, populate_existing=True, with_for_update=True
    )
    job = await session.get(Job, job_id, populate_existing=True, with_for_update=True)
    if enrichment is None or job is None or enrichment.detail_revision != revision:
        raise LostFence("follow-up superseded during fetch")
    persist_now = now_fn()

    if failure is None and validated is not None:
        _apply_detail(job, validated, source)
        # OP-A invalidation: enrichment may change dedup-relevant
        # fields (title/company/location/type); re-evaluate dedup
        # for this job inside the same fenced transaction.
        from jobindex.db.ingestion import _assign_dedup

        await _assign_dedup(session, [job])
        if occurrence is not None:
            occurrence.last_verified_at = persist_now
            occurrence.last_verification_status = VerificationStatus.OK
        enrichment.state = STATE_ENRICHED
        enrichment.enriched_at = persist_now
        enrichment.enriched_description_hash = job.description_hash
        enrichment.next_eligible_at = None
        enrichment.updated_at = persist_now
        await queue.mark_task_succeeded(
            session, task_id, claim_token=claim_token,
            result={"enriched": True, "detail_revision": revision},
        )
        await _release_source_token(session, source_id=source.id, claim_token=claim_token)
        await session.commit()
        return _result("enriched", fetched=True)

    # Failure paths (§8): the fetch happened, so budget was consumed.
    enrichment.attempts += 1
    enrichment.updated_at = persist_now
    exhausted = enrichment.attempts >= MAX_ATTEMPTS_PER_REVISION
    if failure == "permanent" or exhausted:
        enrichment.state = STATE_PERMANENT
        enrichment.next_eligible_at = None
        await queue.mark_task_failed(
            session, task_id, claim_token=claim_token,
            error_detail=f"enrichment_permanent:{failure_detail}",
        )
        await _release_source_token(session, source_id=source.id, claim_token=claim_token)
        await session.commit()
        return _result("permanent", fetched=True)

    delay_s = backoff_delay_s(enrichment.attempts, rng=rng)
    enrichment.state = STATE_TRANSIENT
    enrichment.next_eligible_at = persist_now + timedelta(seconds=delay_s)
    await queue.mark_task_failed(
        session, task_id, claim_token=claim_token,
        error_detail=f"enrichment_transient:{failure_detail}",
    )
    retried = await queue.retry_task(
        session, task_id, math.ceil(delay_s), claim_token=claim_token
    )
    if not retried:
        # Queue attempt ceiling reached first: terminal for the revision.
        enrichment.state = STATE_PERMANENT
        enrichment.next_eligible_at = None
    await _release_source_token(session, source_id=source.id, claim_token=claim_token)
    await session.commit()
    return _result("transient", fetched=True)


def _apply_detail(job: Job, detailed: RawPosting, source: Source) -> None:
    """Persist detail fields exactly as the listing persist phase does."""
    from jobindex.db.ingestion import _content_hash

    normalized = normalize_posting(
        detailed, company_fallback=source.display_name or source.tenant_key
    )
    job.title = normalized.title
    job.company = normalized.company
    job.company_normalized = normalized.company_normalized
    job.city_raw = normalized.city_raw
    job.region_raw = normalized.region_raw
    job.country_code = normalized.country_code
    job.location_raw = normalized.location_raw
    job.remote_status = normalized.remote_status
    job.employment_type = normalized.employment_type
    job.salary_min = normalized.salary_min
    job.salary_max = normalized.salary_max
    job.salary_currency = normalized.salary_currency
    job.salary_period = normalized.salary_period
    job.salary_is_estimated = normalized.salary_is_estimated
    job.posted_at = normalized.posted_at
    job.description_hash = (
        hashlib.sha256(normalized.description_text.encode("utf-8")).digest()
        if normalized.description_text
        else None
    )
    job.content_hash = _content_hash(normalized, detailed)
    job.last_changed_at = datetime.now(UTC)


# ---------------------------------------------------------------------------
# Dispatch loop with claim-time budget accounting (contract §4)
# ---------------------------------------------------------------------------


async def run_enrichment_dispatch(
    session: AsyncSession,
    worker_id: str,
    *,
    deadline: float,
    per_task_budget_s: float = 15.0,
    budget_per_source: int = DETAIL_BUDGET_PER_RUN,
    connector_factory: Callable[[Any], Any] | None = None,
    rng: Callable[[], float] = random.random,
) -> dict[str, Any]:
    """Claim and process follow-ups until budget/deadline/no-work.

    Budget accounting is at claim time: a source's counter increments
    when a task is claimed (fetches attempted, including failures,
    consume budget); sources at budget are excluded from further
    claims, so the 21st eligible posting is never claimed and its
    attempts stay unchanged.
    """
    claimed_by_source: dict[UUID, int] = {}
    processed: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        excluded = [
            source_id
            for source_id, count in claimed_by_source.items()
            if count >= budget_per_source
        ]
        task = await claim_enrichment_task(
            session, worker_id=worker_id, excluded_source_ids=excluded
        )
        if task is None:
            # No claimable work. Commit (not rollback) so the caller's
            # session objects are not expired by a rollback.
            await session.commit()
            break
        source_id = UUID(str(task["source_id"]))
        claimed_by_source[source_id] = claimed_by_source.get(source_id, 0) + 1
        await session.commit()  # claim durable before HTTP
        task_deadline = min(deadline, time.monotonic() + per_task_budget_s)
        try:
            processed.append(
                await process_enrichment_task(
                    session, task, worker_id,
                    deadline=task_deadline,
                    connector_factory=connector_factory,
                    rng=rng,
                )
            )
        except LostFence:
            await session.rollback()
            processed.append(
                {
                    "task_id": int(task["id"]),
                    "source_id": str(source_id),
                    "outcome": "fence_lost",
                    "fetched": False,
                }
            )
    return {
        "claimed": sum(claimed_by_source.values()),
        "processed": len(processed),
        "fetched": sum(1 for r in processed if r.get("fetched")),
        "enriched": sum(1 for r in processed if r["outcome"] == "enriched"),
        "by_source": {str(k): v for k, v in claimed_by_source.items()},
        "tasks": processed,
    }
