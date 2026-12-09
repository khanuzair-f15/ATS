"""Durable staged persistence (JI-PROMPT-2026-12-08-01 Phase D).

A listing generation is staged durably page by page, persisted in
adaptive segments (atomic segment + checkpoint advancement in one
transaction), and finalized only with complete-generation proof.
Segment admission uses the corrected provisional reserve (Uzair
2026-12-09): index-construction cost is charged per invocation,
never amortized across independent invocations.

Fencing: every segment/finalize transaction locks the generation
row and verifies (state active, claim_token match, generation is
the source's latest). A superseded or claim-lost generation can
never commit another segment, so stale generations cannot
overwrite newer observations.

Gate C seam: staging hands the complete listing to persistence
without pre-filtering unknown identities; finalization consults
the tombstone-lookup hook (Track E) before closure evaluation and
honours storage fail-closed deferral for new postings.
"""
from __future__ import annotations

import resource
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import String, cast, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.connectors.base import Connector, RawPosting, Tenant
from jobindex.db.enums import ErrorClass, FetchOutcome
from jobindex.db.ingestion import (
    DEDUP_VERSION,
    IngestionResult,
    _assign_dedup,
    _content_hash,
    _Counters,
    _evaluate_closures,
    _load_closure_inputs,
    _persist_accepted,
    validate_posting,
)
from jobindex.db.models import (
    FetchRun,
    IngestGeneration,
    IngestStagedPosting,
    Job,
    JobCluster,
    JobOccurrence,
    Source,
)
from jobindex.normalize import normalize_company, normalize_posting

MAX_SEGMENT = 500
RESERVE_CEILING_S = 12.0
TASK_BUDGET_S = 15.0
SEGMENT_MEMORY_BUDGET_MB = 64.0
# Provisional subsequent-operations allowance (fetch/validation/
# checkpoint/closure/finalization measured independently in
# benchmarks; re-derived on invalidation).
SUBSEQUENT_RESERVE_S = 3.0
# B36 oversized-pool blocking: bounded retry cadence for
# structurally blocked generations (exponential backoff, capped),
# so a pool that cannot fit any segment is not retried at
# scheduler frequency.
BLOCKED_BACKOFF_BASE_S = 300.0
BLOCKED_BACKOFF_CAP_S = 3600.0


def _blocked_backoff_s(attempts: int) -> float:
    return float(min(BLOCKED_BACKOFF_CAP_S, BLOCKED_BACKOFF_BASE_S * (2 ** max(0, attempts - 1))))


def _structural_block_reason(
    n_pool: int,
    duplicate_density: float,
    memory_budget_mb: float = SEGMENT_MEMORY_BUDGET_MB,
    touched_estimate: int | None = None,
) -> str | None:
    """Reason no segment can fit, or None if merely deferred.

    Structural = infeasible even for a 1-posting segment at a full
    task budget: the per-invocation index term alone (or the index
    memory estimate) exceeds its bound. The touched term uses the
    window's actual touched estimate (a zero-touched identical-
    refresh window remains feasible slightly beyond the touched
    bound, e.g. S=4 at N=18,256). Deadline-only infeasibility is
    transient and returns None.
    """
    if n_pool * 2.1 / 1024.0 > memory_budget_mb:
        return "oversized_pool_memory"
    t = 0 if touched_estimate == 0 else 1
    if reserve_s(n_pool, 1, t, duplicate_density) > RESERVE_CEILING_S:
        return "oversized_pool_reserve"
    return None

# --- Global byte-aware staging concurrency bound (B37) ---
# Envelope (Uzair Decision 3 via Track E): at most 3 concurrent
# staged boards AND a global byte budget, DB-enforced under one
# advisory lock (not per-process). Estimates derive from B30
# measurements on disposable PG16 @10,000 postings: physical peak
# 6.898 MiB (~723 B/posting; 700 used), physical/logical 1.40x,
# full-run drain transient 10.125 MiB (drain factor 1.47x peak).
# The 3x10k concurrent peak (20.77 MiB) and rapid-cycle 27.21 MiB
# measurements are observations, NOT universal bounds; the budget
# below is the enforced envelope, re-measured in B37 evidence.
STAGING_BYTES_PER_POSTING = 700
STAGING_LOGICAL_TO_PHYSICAL = 1.40
STAGING_DRAIN_FACTOR = 1.47
STAGING_BYTE_BUDGET = 30 * 1024 * 1024
STAGING_MAX_BOARDS = 3
STAGING_DRAIN_WINDOW_S = 300.0  # provisional: autovacuum reclaim horizon
STAGING_DORMANT_TTL_S = 3600.0  # provisional idle expiry
STAGING_DORMANT_MAX = 8  # global cap on idle active generations
STAGING_DEFAULT_BOARD_ESTIMATE = 10_000  # when total_expected unknown
STAGING_RETRY_AFTER_S = 60.0  # bounded deferral cadence


class StagingDeferred(Exception):
    """Staging admission deferred by the global bound.

    reason distinguishes concurrency deferral from oversized-pool
    blocking (B36 semantics): 'concurrency-deferred' here;
    'oversized-blocked' is reserved for reserve-infeasible pools.
    """

    def __init__(self, reason: str, retry_after_s: float = STAGING_RETRY_AFTER_S):
        super().__init__(reason)
        self.reason = reason
        self.retry_after_s = retry_after_s


def _estimate_charge(count_est: int, logical_bytes: int) -> int:
    """Effective reservation charge (bytes) incl. drain factor."""
    est = max(
        count_est * STAGING_BYTES_PER_POSTING,
        int(logical_bytes * STAGING_LOGICAL_TO_PHYSICAL),
    )
    return int(est * STAGING_DRAIN_FACTOR) + 1


async def _staging_lock(session: AsyncSession) -> None:
    """Serialize global admission decisions (xact-scoped)."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('jobindex:staging_bound'))")
    )


async def _db_now(session: AsyncSession) -> datetime:
    now: datetime | None = await session.scalar(select(func.clock_timestamp()))
    assert now is not None
    return now


async def _sweep_staging(
    session: AsyncSession, now: datetime, *, exclude_id: UUID | None = None
) -> dict[str, int]:
    """Release expired drains; expire dormant generations (B30 path).

    Dormant expiry follows B30 supersession semantics: the
    generation is marked superseded (fenced forever), its staged
    payloads deleted, and its reservation converts to a drain
    charge (deleted rows hold physical space until vacuum).
    Caller must hold the staging lock.
    """
    from datetime import timedelta

    released = await session.execute(
        text(
            "UPDATE ingest_generation SET reserved_bytes = 0, "
            "drain_until = NULL WHERE reserved_bytes > 0 "
            "AND state NOT IN ('staging','persisting') "
            "AND drain_until IS NOT NULL AND drain_until <= :now"
        ),
        {"now": now},
    )
    cutoff = now - timedelta(seconds=STAGING_DORMANT_TTL_S)
    dormant_q = (
        select(IngestGeneration)
        .where(
            IngestGeneration.state.in_(("staging", "persisting")),
            IngestGeneration.last_progress_at < cutoff,
        )
        .order_by(IngestGeneration.last_progress_at)
        .with_for_update(skip_locked=True)
    )
    if exclude_id is not None:
        dormant_q = dormant_q.where(IngestGeneration.id != exclude_id)
    dormant = list((await session.scalars(dormant_q)).all())
    # Global dormant cap: also expire oldest idle beyond the cap.
    idle_q = (
        select(IngestGeneration)
        .where(IngestGeneration.state.in_(("staging", "persisting")))
        .order_by(IngestGeneration.last_progress_at)
        .with_for_update(skip_locked=True)
    )
    if exclude_id is not None:
        idle_q = idle_q.where(IngestGeneration.id != exclude_id)
    idle = (await session.scalars(idle_q)).all()
    seen_ids = {g.id for g in dormant}
    excess = max(0, len(idle) - (STAGING_MAX_BOARDS + STAGING_DORMANT_MAX))
    for gen in idle[:excess]:
        if gen.id not in seen_ids:
            dormant.append(gen)
            seen_ids.add(gen.id)
    drain_until = now + timedelta(seconds=STAGING_DRAIN_WINDOW_S)
    for gen in dormant:
        gen.state = "superseded"
        gen.admission_requested_at = None
        if gen.reserved_bytes > 0:
            gen.drain_until = drain_until
        await session.execute(
            text("DELETE FROM ingest_staged_posting WHERE generation_id = :g"),
            {"g": gen.id},
        )
    await session.flush()
    return {
        "drains_released": int(getattr(released, "rowcount", 0) or 0),
        "expired": len(dormant),
    }


async def expire_dormant_generations(
    factory: async_sessionmaker[AsyncSession],
) -> dict[str, int]:
    """Ops/test entry: run the staging sweep in its own transaction."""
    async with factory() as session:
        async with session.begin():
            await _staging_lock(session)
            now = await _db_now(session)
            return await _sweep_staging(session, now)


async def _admit_staging(
    session: AsyncSession,
    gen: IngestGeneration,
    *,
    count_est: int,
    logical_bytes: int,
    now: datetime,
) -> None:
    """Enforce the global bound for gen's (grown) reservation.

    Idempotent per generation: the charge is recomputed from the
    board estimate and stored on the generation row, so retries
    and claim reclamation never double-reserve. Raises
    StagingDeferred (caller stamps the queue position in a fresh
    transaction, since this transaction rolls back).
    Caller must hold the staging lock and the generation row lock.
    """
    await _sweep_staging(session, now, exclude_id=gen.id)
    charge_new = _estimate_charge(count_est, logical_bytes)
    rows = (
        await session.execute(
            text(
                "SELECT "
                "COALESCE(SUM(reserved_bytes) FILTER ("
                "  WHERE state IN ('staging','persisting')), 0) AS active_charge, "
                "COALESCE(SUM(reserved_bytes) FILTER ("
                "  WHERE state NOT IN ('staging','persisting') "
                "  AND drain_until > :now), 0) AS drain_charge, "
                "COUNT(*) FILTER (WHERE state IN ('staging','persisting') "
                "  AND reserved_bytes > 0) AS boards "
                "FROM ingest_generation WHERE id != :gid"
            ),
            {"now": now, "gid": gen.id},
        )
    ).one()
    active_charge = int(rows.active_charge or 0)
    drain_charge = int(rows.drain_charge or 0)
    boards = int(rows.boards or 0)
    total_after = active_charge + drain_charge + charge_new
    admitted = gen.reserved_bytes > 0
    if admitted:
        if total_after <= STAGING_BYTE_BUDGET:
            gen.reserved_bytes = charge_new
            gen.admission_requested_at = None
            return
        # Progress backstop: the oldest admitted board may grow
        # past the envelope (bounded by its own board transient);
        # otherwise two admitted boards could stall each other.
        oldest = await session.scalar(
            select(IngestGeneration.id)
            .where(
                IngestGeneration.state.in_(("staging", "persisting")),
                IngestGeneration.reserved_bytes > 0,
            )
            .order_by(IngestGeneration.created_at, IngestGeneration.id)
            .limit(1)
        )
        if oldest == gen.id:
            gen.reserved_bytes = charge_new
            gen.admission_requested_at = None
            return
        raise StagingDeferred("concurrency-deferred")
    # Initial admission: FIFO among unadmitted generations.
    effective_request = gen.admission_requested_at or now
    older_waiting = await session.scalar(
        select(func.count())
        .select_from(IngestGeneration)
        .where(
            IngestGeneration.id != gen.id,
            IngestGeneration.state.in_(("staging", "persisting")),
            IngestGeneration.reserved_bytes == 0,
            IngestGeneration.admission_requested_at.is_not(None),
            IngestGeneration.admission_requested_at < effective_request,
        )
    )
    if int(older_waiting or 0) > 0:
        raise StagingDeferred("concurrency-deferred")
    if boards >= STAGING_MAX_BOARDS:
        raise StagingDeferred("concurrency-deferred")
    if total_after <= STAGING_BYTE_BUDGET or (active_charge + drain_charge) == 0:
        # Lone-board admission: a single board larger than the
        # envelope still progresses on an empty system; the peak
        # is then that board's own transient (reported for E G5).
        gen.reserved_bytes = charge_new
        gen.admission_requested_at = None
        return
    raise StagingDeferred("concurrency-deferred")


def reserve_s(
    n_pool: int, segment: int, touched: int, duplicate_density: float = 0.0
) -> float:
    """Corrected provisional reserve (Uzair 2026-12-09) + Phase D
    re-derivation (B20, reported for approval).

    Base: R = 1.25 x (1.0 + 0.0045 S + 0.00047 N + T (0.005 +
    0.0000006 N)); N is the same-company cross-source candidate-
    pool cardinality, not the board size. Index construction
    (0.00047 N) is charged per invocation.

    B20 validation invalidated the touched coefficient for
    duplicate-dense pools (worst segment 17.2 s > 15 s budget at
    density ~0.995; a density multiplier alone still left 24.1 s
    mid-run segments). Scoring cost scales with matched candidate
    pairs: pairs_per_touched ~= N / distinct_titles. Re-derived:
    touched term += 0.001 x pairs_per_touched (fitted worst-case
    excess ~10.9 s over ~12,640 pairs, rounded up). Normal pools
    (pairs ~1) are unchanged; median measured/reserve was 0.18.
    """
    pairs_per_touched = (
        n_pool / max(1.0, n_pool * (1.0 - min(max(duplicate_density, 0.0), 1.0)))
        if n_pool > 0
        else 1.0
    )
    return 1.25 * (
        1.0
        + 0.0045 * segment
        + 0.00047 * n_pool
        + touched * (0.005 + 0.0000006 * n_pool + 0.001 * pairs_per_touched)
    )


def choose_segment_size(
    n_pool: int,
    *,
    touched_estimate: int | None,
    remaining_s: float,
    subsequent_s: float = SUBSEQUENT_RESERVE_S,
    memory_budget_mb: float = SEGMENT_MEMORY_BUDGET_MB,
    avg_payload_kb: float = 8.0,
    duplicate_density: float = 0.0,
) -> int | None:
    """Largest feasible segment <= MAX_SEGMENT, or None to defer.

    Feasibility: reserve <= 12 s ceiling, reserve fits the actual
    remaining deadline after reserving subsequent-operations time,
    and estimated segment memory (payloads + pool index ~2.1 KB/job
    measured B15) fits the memory budget.
    """
    budget = min(RESERVE_CEILING_S, remaining_s - subsequent_s)
    if budget <= 0:
        return None
    index_mb = n_pool * 2.1 / 1024.0
    if index_mb > memory_budget_mb:
        return None
    per_posting_mb = avg_payload_kb / 1024.0 + 0.004
    mem_cap = int((memory_budget_mb - index_mb) / max(per_posting_mb, 1e-9))
    cap = max(0, min(MAX_SEGMENT, mem_cap))
    for s in range(cap, 0, -1):
        t = touched_estimate if touched_estimate is not None else s
        t = min(t, s)
        if reserve_s(n_pool, s, t, duplicate_density) <= budget:
            return s
    return None


async def _pool_duplicate_density(session: AsyncSession, generation_id: UUID) -> float:
    """1 - distinct titles / pool jobs over staged companies (B20)."""
    companies = (
        await session.scalars(
            select(func.distinct(IngestStagedPosting.payload["company_raw"].astext)).where(
                IngestStagedPosting.generation_id == generation_id
            )
        )
    ).all()
    named = [c for c in companies if c]
    if not named:
        return 0.0
    normalized_names = {normalize_company(c) for c in named}
    row = (
        await session.execute(
            select(
                func.count().label("total"),
                func.count(func.distinct(Job.title)).label("distinct_titles"),
            )
            .select_from(Job)
            .where(Job.company_normalized.in_(normalized_names))
        )
    ).one()
    # Include staged titles: early segments face a small persisted
    # pool but the full staged listing determines scoring density.
    staged = (
        await session.execute(
            select(
                func.count().label("total"),
                func.count(
                    func.distinct(IngestStagedPosting.payload["title"].astext)
                ).label("distinct_titles"),
            )
            .select_from(IngestStagedPosting)
            .where(IngestStagedPosting.generation_id == generation_id)
        )
    ).one()
    total = int(row.total or 0) + int(staged.total or 0)
    if total <= 1:
        return 0.0
    distinct = int(row.distinct_titles or 0) + int(staged.distinct_titles or 0)
    return max(0.0, 1.0 - (distinct / total))


def _posting_payload(posting: RawPosting) -> dict[str, Any]:
    return {
        "external_id": posting.external_id,
        "title": posting.title,
        "source_url": posting.source_url,
        "apply_urls": list(posting.apply_urls),
        "description_html": posting.description_html,
        "location_raw": posting.location_raw,
        "salary_raw": posting.salary_raw,
        "posted_at_raw": posting.posted_at_raw,
        "raw": posting.raw,
        "company_raw": posting.company_raw,
        "employment_type_raw": posting.employment_type_raw,
        "remote_raw": posting.remote_raw,
        "updated_at_raw": posting.updated_at_raw,
    }


def _payload_posting(payload: dict[str, Any]) -> RawPosting:
    return RawPosting(
        external_id=str(payload["external_id"]),
        title=str(payload["title"]),
        source_url=str(payload["source_url"]),
        apply_urls=tuple(payload.get("apply_urls") or ()),
        description_html=str(payload.get("description_html") or ""),
        location_raw=payload.get("location_raw"),
        salary_raw=payload.get("salary_raw"),
        posted_at_raw=payload.get("posted_at_raw"),
        raw=dict(payload.get("raw") or {}),
        company_raw=payload.get("company_raw"),
        employment_type_raw=payload.get("employment_type_raw"),
        remote_raw=payload.get("remote_raw"),
        updated_at_raw=payload.get("updated_at_raw"),
    )


class GenerationFenced(Exception):
    """The generation lost its fence (superseded or claim lost)."""


@dataclass
class SegmentResult:
    state: str  # persisted | deferred | blocked | finalized | fenced | incomplete
    segment_size: int = 0
    reserve_s: float = 0.0
    n_pool: int = 0
    # B36: partitioned admission estimate (fetched candidate rows);
    # equals n_pool on the default path.
    n_eff: int = 0
    touched: int = 0
    persisted_total: int = 0
    segments_done: int = 0
    duration_s: float = 0.0
    peak_rss_mb: float = 0.0
    detail: str = ""
    # B36 blocking record surface: retained staged payloads held by
    # a blocked/deferred generation (coverage limitation exposure).
    retained_staged: int = 0
    retained_bytes: int = 0
    # B36: actual candidate rows materialized by partitioned dedup.
    dedup_fetched: int = 0
    counters: _Counters = field(default_factory=_Counters)


async def create_generation(
    session: AsyncSession,
    *,
    source: Source,
    run: FetchRun,
    claim_token: UUID | None,
) -> IngestGeneration:
    """Create a generation, superseding older active ones (fencing)."""
    await _staging_lock(session)
    now = await _db_now(session)
    superseded_ids = (
        await session.scalars(
            select(IngestGeneration.id).where(
                IngestGeneration.source_id == source.id,
                IngestGeneration.state.in_(("staging", "persisting")),
            )
        )
    ).all()
    from datetime import timedelta

    await session.execute(
        update(IngestGeneration)
        .where(IngestGeneration.id.in_(superseded_ids))
        .values(
            state="superseded",
            admission_requested_at=None,
            # Deleted staged rows hold physical space until vacuum:
            # the reservation converts to a drain charge (B37).
            drain_until=now + timedelta(seconds=STAGING_DRAIN_WINDOW_S),
        )
    )
    if superseded_ids:
        # Bounded cleanup (B30): a superseded generation is fenced
        # forever (_lock_generation rejects it), so its staged
        # payloads can never be resumed or finalized. Delete them
        # here so abandoned generations cannot accumulate staging
        # storage across repeated supersessions. The generation
        # rows remain as the durable audit/fencing record.
        await session.execute(
            text(
                "DELETE FROM ingest_staged_posting "
                "WHERE generation_id = ANY(:ids)"
            ),
            {"ids": list(superseded_ids)},
        )
    next_no = (
        await session.scalar(
            select(func.coalesce(func.max(IngestGeneration.generation_no), 0)).where(
                IngestGeneration.source_id == source.id
            )
        )
        or 0
    ) + 1
    generation = IngestGeneration(
        id=uuid4(),
        source_id=source.id,
        run_id=run.id,
        generation_no=int(next_no),
        state="staging",
        claim_token=claim_token,
    )
    session.add(generation)
    await session.flush()
    return generation


async def stage_postings(
    session: AsyncSession,
    *,
    generation: IngestGeneration,
    postings: list[RawPosting],
    source: Source,
    next_cursor: str | None,
    pagination_complete: bool,
    total_expected: int | None,
    rejected_delta: int = 0,
) -> int:
    """Durably stage one fetched page (idempotent by external_id).

    Global staging admission (B37) is enforced before any row is
    added: the generation's byte reservation is (re)computed from
    the board estimate (total_expected when known, refined by
    actual payload sizes) under the global advisory lock. Raises
    StagingDeferred when the envelope cannot admit this page.
    """
    import json as _json

    await _staging_lock(session)
    gen = await session.scalar(
        select(IngestGeneration)
        .where(IngestGeneration.id == generation.id)
        .with_for_update()
    )
    assert gen is not None
    if gen.state not in ("staging", "persisting"):
        raise GenerationFenced(f"generation state {gen.state}")
    now = await _db_now(session)
    existing_ids = set(
        (
            await session.scalars(
                select(IngestStagedPosting.external_id).where(
                    IngestStagedPosting.generation_id == gen.id
                )
            )
        ).all()
    )
    new_postings = [p for p in postings if p.external_id not in existing_ids]
    existing_logical = int(
        await session.scalar(
            text(
                "SELECT COALESCE(SUM(pg_column_size(payload)), 0) "
                "FROM ingest_staged_posting WHERE generation_id = :g"
            ),
            {"g": gen.id},
        )
        or 0
    )
    new_logical = sum(
        len(_json.dumps(_posting_payload(p), default=str)) for p in new_postings
    )
    seen_after = gen.seen_count + len(new_postings)
    effective_total = total_expected if total_expected is not None else gen.total_expected
    if effective_total is not None:
        count_est = max(int(effective_total), seen_after)
    elif pagination_complete:
        count_est = seen_after
    else:
        count_est = max(seen_after, STAGING_DEFAULT_BOARD_ESTIMATE)
    await _admit_staging(
        session,
        gen,
        count_est=count_est,
        logical_bytes=existing_logical + new_logical,
        now=now,
    )
    seq = gen.seen_count
    added = 0
    for posting in new_postings:
        normalized = normalize_posting(
            posting, company_fallback=source.display_name or source.tenant_key
        )
        session.add(
            IngestStagedPosting(
                generation_id=gen.id,
                external_id=posting.external_id,
                seq=seq,
                payload=_posting_payload(posting),
                content_hash=_content_hash(normalized, posting),
                state="staged",
            )
        )
        seq += 1
        added += 1
    gen.seen_count = seq
    gen.rejected_count += rejected_delta
    gen.pages_received += 1
    gen.next_cursor = next_cursor
    gen.pagination_complete = pagination_complete
    gen.last_progress_at = now
    if total_expected is not None:
        gen.total_expected = total_expected
    await session.flush()
    return added


async def _candidate_pool_size(session: AsyncSession, generation_id: UUID) -> int:
    """Same-company cross-source pool cardinality for staged rows."""
    companies = (
        await session.scalars(
            select(func.distinct(IngestStagedPosting.payload["company_raw"].astext)).where(
                IngestStagedPosting.generation_id == generation_id
            )
        )
    ).all()
    # Pool measured on normalized company of existing jobs matching
    # staged companies (fallback: staged count when no company data).
    staged_count = (
        await session.scalar(
            select(func.count())
            .select_from(IngestStagedPosting)
            .where(IngestStagedPosting.generation_id == generation_id)
        )
        or 0
    )
    named = [c for c in companies if c]
    if not named:
        return int(staged_count)

    normalized_names = {normalize_company(c) for c in named}
    pool = (
        await session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.company_normalized.in_(normalized_names))
        )
        or 0
    )
    return max(int(pool), int(staged_count))


async def _lock_generation(
    session: AsyncSession, generation_id: UUID, claim_token: UUID | None
) -> IngestGeneration:
    gen = await session.scalar(
        select(IngestGeneration)
        .where(IngestGeneration.id == generation_id)
        .with_for_update()
    )
    if gen is None:
        raise GenerationFenced("generation missing")
    if gen.state not in ("staging", "persisting"):
        raise GenerationFenced(f"generation state {gen.state}")
    if claim_token is not None and gen.claim_token != claim_token:
        raise GenerationFenced("claim token mismatch")
    latest = await session.scalar(
        select(func.max(IngestGeneration.generation_no)).where(
            IngestGeneration.source_id == gen.source_id
        )
    )
    if int(latest or 0) != int(gen.generation_no):
        raise GenerationFenced("superseded by newer generation")
    return gen


TombstoneLookup = Callable[[AsyncSession, Source, set[str]], Awaitable[set[str]]]
StorageAdmission = Callable[[AsyncSession, Source, int], Awaitable[bool]]


async def _retained_staged(session: AsyncSession, generation_id: UUID) -> tuple[int, int]:
    """(count, payload bytes) of staged rows still held (B36)."""
    row = (
        await session.execute(
            select(
                func.count().label("n"),
                func.coalesce(
                    func.sum(func.octet_length(cast(IngestStagedPosting.payload, String))),
                    0,
                ).label("bytes"),
            )
            .select_from(IngestStagedPosting)
            .where(
                IngestStagedPosting.generation_id == generation_id,
                IngestStagedPosting.state == "staged",
            )
        )
    ).one()
    return int(row.n or 0), int(row.bytes or 0)


async def generation_status(
    session: AsyncSession, generation_id: UUID
) -> dict[str, Any] | None:
    """Operator/scheduler view of a generation (B36 blocking surface).

    Exposes the oversized-pool coverage limitation explicitly:
    blocked generations report their reason, pool size, bounded
    retry time and retained staged payloads. A blocked generation
    is never finalized and never evaluates closures.
    """
    gen = await session.get(IngestGeneration, generation_id)
    if gen is None:
        return None
    retained_n, retained_bytes = await _retained_staged(session, generation_id)
    return {
        "generation_id": str(gen.id),
        "source_id": str(gen.source_id),
        "generation_no": gen.generation_no,
        "state": gen.state,
        "blocked": gen.blocked_reason is not None,
        "blocked_reason": gen.blocked_reason,
        "blocked_pool_size": gen.blocked_pool_size,
        "blocked_attempts": gen.blocked_attempts,
        "next_retry_at": gen.next_retry_at.isoformat() if gen.next_retry_at else None,
        "coverage_limited": gen.blocked_reason is not None,
        "retained_staged": retained_n,
        "retained_bytes": retained_bytes,
        "postings_persisted": gen.postings_persisted,
        "segments_done": gen.segments_done,
        "pagination_complete": gen.pagination_complete,
    }


async def persist_next_segment(
    factory: async_sessionmaker[AsyncSession],
    *,
    generation_id: UUID,
    claim_token: UUID | None,
    deadline: float | None,
    subsequent_s: float = SUBSEQUENT_RESERVE_S,
    tombstone_lookup: TombstoneLookup | None = None,
    storage_admission: StorageAdmission | None = None,
    defer_finalize: bool = False,
    partitioned_dedup: bool = False,
) -> SegmentResult:
    """Persist one adaptive segment atomically; finalize when proven.

    One call = one independent invocation's persistence unit. The
    segment transaction locks the generation (fencing), locks the
    segment's job rows in id order (merged lock order: generation
    is ingestion-local state locked before job rows, consistent
    with rate_domain -> rate_reservation -> job ordering since no
    limiter rows are touched here), upserts, dedups touched jobs,
    and advances the checkpoint in the same commit.
    """
    started = time.monotonic()
    result = SegmentResult(state="deferred")
    async with factory() as session:
        async with session.begin():
            try:
                gen = await _lock_generation(session, generation_id, claim_token)
            except GenerationFenced as exc:
                result.state = "fenced"
                result.detail = str(exc)
                return result
            source = await session.get(Source, gen.source_id)
            run = await session.get(FetchRun, gen.run_id) if gen.run_id else None
            assert source is not None and run is not None
            # B36: bounded retry cadence — a structurally blocked
            # generation returns immediately until next_retry_at,
            # without re-running admission at scheduler frequency.
            if (
                gen.blocked_reason is not None
                and gen.next_retry_at is not None
                and datetime.now(UTC) < gen.next_retry_at
            ):
                result.state = "blocked"
                result.detail = (
                    f"oversized pool blocked ({gen.blocked_reason}); "
                    f"next retry at {gen.next_retry_at.isoformat()}"
                )
                result.n_pool = gen.blocked_pool_size or 0
                result.n_eff = result.n_pool
                result.retained_staged, result.retained_bytes = await _retained_staged(
                    session, gen.id
                )
                return result
            # B36 partitioned mode orders the candidate window by
            # title so segments are partition-local (few prefix
            # partitions per segment -> small fetched candidate
            # sets). Row-state checkpointing makes segment order
            # within a generation immaterial to correctness.
            window_order = (
                (IngestStagedPosting.payload["title"].astext, IngestStagedPosting.seq)
                if partitioned_dedup
                else (IngestStagedPosting.seq,)
            )
            pending = (
                await session.scalars(
                    select(IngestStagedPosting)
                    .where(
                        IngestStagedPosting.generation_id == gen.id,
                        IngestStagedPosting.state == "staged",
                    )
                    .order_by(*window_order)
                    .limit(MAX_SEGMENT)
                )
            ).all()
            if not pending:
                if gen.pagination_complete:
                    return await _finalize_locked(
                        session,
                        gen=gen,
                        source=source,
                        run=run,
                        result=result,
                        started=started,
                        tombstone_lookup=tombstone_lookup,
                        storage_admission=storage_admission,
                        defer_finalize=defer_finalize,
                    )
                result.state = "incomplete"
                result.detail = "pagination incomplete; nothing staged"
                return result
            n_pool = await _candidate_pool_size(session, gen.id)
            # Exact touched estimate for the candidate window:
            # staged hashes differing from existing job hashes.
            window_ids = [p.external_id for p in pending]
            existing_hashes = {
                row.origin_external_id: row.content_hash
                for row in (
                    await session.scalars(
                        select(Job).where(
                            Job.origin_source_id == source.id,
                            Job.origin_external_id.in_(window_ids),
                        )
                    )
                ).all()
            }
            touched_est = sum(
                1
                for p in pending
                if existing_hashes.get(p.external_id) != p.content_hash
            )
            remaining = (deadline - time.monotonic()) if deadline else TASK_BUDGET_S
            density = await _pool_duplicate_density(session, gen.id)
            # B36 partitioned admission: the index term prices the
            # fetched candidate set (N_eff), estimated per candidate
            # segment size by a GIN-backed COUNT over that segment's
            # prefix tokens with the exact token-count bound (a
            # smaller segment touches fewer partitions). The
            # default path prices the whole pool (N_eff = N).
            n_eff = n_pool
            size: int | None = None
            if partitioned_dedup:
                from jobindex.db.dedup_partitioned import (
                    _count_bounds,
                    estimate_partition_rows,
                )
                from jobindex.dedup import prefix_tokens, title_tokens

                fallback_company = normalize_company(
                    source.display_name or source.tenant_key
                )
                window: list[tuple[set[str], int, str, bool]] = []
                for row in pending:
                    title = str(row.payload.get("title") or "")
                    company_raw = row.payload.get("company_raw")
                    window.append(
                        (
                            set(prefix_tokens(title)),
                            len(title_tokens(title)),
                            normalize_company(str(company_raw))
                            if company_raw
                            else fallback_company,
                            existing_hashes.get(row.external_id) != row.content_hash,
                        )
                    )
                cap = min(MAX_SEGMENT, len(window))
                candidates = [s for s in (cap, 250, 125, 60, 30, 15, 7, 3, 1) if 0 < s <= cap]

                async def _estimate(s_try: int) -> tuple[int, int]:
                    toks_s: set[str] = set()
                    sizes_s: set[int] = set()
                    companies_s: set[str] = set()
                    t_s = 0
                    for pfx, tcount, comp, is_touched in window[:s_try]:
                        toks_s.update(pfx)
                        if tcount:
                            sizes_s.add(tcount)
                        companies_s.add(comp)
                        t_s += 1 if is_touched else 0
                    bounds_s = _count_bounds(sizes_s, 0.85) if sizes_s else None
                    n_s = await estimate_partition_rows(
                        session, companies_s, toks_s, bounds_s
                    )
                    return max(n_s, s_try), t_s

                for s_try in candidates:
                    n_eff_s, t_s = await _estimate(s_try)
                    chosen = choose_segment_size(
                        n_eff_s,
                        touched_estimate=t_s,
                        remaining_s=remaining,
                        subsequent_s=subsequent_s,
                        duplicate_density=density,
                    )
                    n_eff = n_eff_s
                    if chosen is None:
                        continue
                    size = min(chosen, s_try)
                    # Fixed-point refinement: N_eff was priced for
                    # the coarse window; re-price at the chosen
                    # size (growing when the refined estimate
                    # allows) so segments are charged only for
                    # partitions they actually touch. Growth can
                    # oscillate (a larger size touches more
                    # partitions), so the last feasible size is
                    # retained if a grown size proves infeasible.
                    feasible_size, feasible_n = size, n_eff_s
                    for _ in range(4):
                        n_ref, t_ref = await _estimate(size)
                        chosen_ref = choose_segment_size(
                            n_ref,
                            touched_estimate=t_ref,
                            remaining_s=remaining,
                            subsequent_s=subsequent_s,
                            duplicate_density=density,
                        )
                        if chosen_ref is None:
                            size, n_eff = feasible_size, feasible_n
                            break
                        feasible_size, feasible_n = size, n_ref
                        n_eff = n_ref
                        if chosen_ref == size:
                            break
                        size = min(chosen_ref, cap)
                    else:
                        size, n_eff = feasible_size, feasible_n
                    break
            else:
                size = choose_segment_size(
                    n_eff,
                    touched_estimate=touched_est,
                    remaining_s=remaining,
                    subsequent_s=subsequent_s,
                    duplicate_density=density,
                )
            result.n_pool = n_pool
            result.n_eff = n_eff
            if size is None:
                result.reserve_s = reserve_s(n_eff, 1, 1)
                result.retained_staged, result.retained_bytes = await _retained_staged(
                    session, gen.id
                )
                # A live worker retrying at bounded cadence (incl.
                # B36 oversized-pool blocking) is progress for
                # dormant-expiry purposes: its reservation is held
                # deliberately, not abandoned (B37).
                gen.last_progress_at = datetime.now(UTC)
                block_reason = _structural_block_reason(
                    n_eff, density, touched_estimate=touched_est
                )
                if block_reason is not None:
                    # Structural oversized-pool block: record it,
                    # bound the retry cadence, keep staged payloads
                    # accounted, and never finalize (closure
                    # protection: finalization requires zero staged
                    # rows, and blocked generations hold theirs).
                    gen.blocked_attempts += 1
                    gen.blocked_reason = block_reason
                    gen.blocked_pool_size = n_pool
                    gen.next_retry_at = datetime.now(UTC) + timedelta(
                        seconds=_blocked_backoff_s(gen.blocked_attempts)
                    )
                    result.state = "blocked"
                    result.detail = (
                        f"oversized pool blocked ({block_reason}); "
                        f"N={n_pool} N_eff={n_eff}; next retry at "
                        f"{gen.next_retry_at.isoformat()}"
                    )
                else:
                    result.state = "deferred"
                    result.detail = "no feasible segment fits reserve/deadline/memory"
                return result
            segment = pending[:size]
            seg_touched = sum(
                1
                for p in segment
                if existing_hashes.get(p.external_id) != p.content_hash
            )
            result.segment_size = size
            result.touched = seg_touched
            result.reserve_s = reserve_s(n_eff, size, seg_touched, density)
            # Storage admission (Gate C): fail-closed defers NEW
            # postings; updates/closures persist. New = no existing job.
            new_ids = {
                p.external_id for p in segment if p.external_id not in existing_hashes
            }
            defer_new = False
            if storage_admission is not None and new_ids:
                defer_new = not await storage_admission(session, source, len(new_ids))
            seg_ids = [p.external_id for p in segment]
            # B29: dedup company advisory before segment job locks.
            from jobindex.db.ingestion import _lock_dedup_companies

            await _lock_dedup_companies(
                session,
                {
                    normalize_posting(
                        _payload_posting(row.payload),
                        company_fallback=source.display_name or source.tenant_key,
                    ).company_normalized
                    for row in segment
                },
            )
            jobs = {
                j.origin_external_id: j
                for j in (
                    await session.scalars(
                        select(Job)
                        .where(
                            Job.origin_source_id == source.id,
                            Job.origin_external_id.in_(seg_ids),
                        )
                        .order_by(Job.id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                ).all()
            }
            occurrences = {
                o.external_id: o
                for o in (
                    await session.scalars(
                        select(JobOccurrence)
                        .where(
                            JobOccurrence.source_id == source.id,
                            JobOccurrence.external_id.in_(seg_ids),
                        )
                        .order_by(JobOccurrence.id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                ).all()
            }
            counters = _Counters()
            pending_events: list[Any] = []
            observations: list[Any] = []
            accepted: list[tuple[RawPosting, bool]] = []
            persisted_rows: list[IngestStagedPosting] = []
            for row in segment:
                if defer_new and row.external_id in new_ids:
                    continue  # stays staged; retried when admission opens
                accepted.append((_payload_posting(row.payload), False))
                persisted_rows.append(row)
            touched, version_check = await _persist_accepted(
                session,
                source=source,
                run=run,
                accepted=accepted,
                jobs=jobs,
                occurrences=occurrences,
                counters=counters,
                pending_events=pending_events,
                enrichment_observations=observations,
            )
            if version_check:
                stale = set(
                    await session.scalars(
                        select(JobCluster.id).where(
                            JobCluster.id.in_([j.cluster_id for j in version_check]),
                            JobCluster.dedup_version != DEDUP_VERSION,
                        )
                    )
                )
                touched.extend(j for j in version_check if j.cluster_id in stale)
            dedup_stats = await _assign_dedup(
                session, touched, partitioned=partitioned_dedup
            )
            if dedup_stats:
                result.dedup_fetched = int(dedup_stats.get("fetched_rows", 0))
            from jobindex.cloud.enrichment import observe_listing

            await observe_listing(
                session,
                source=source,
                observations=observations,
                closed_job_ids=[],
                now=datetime.now(UTC),
            )
            seg_no = gen.segments_done + 1
            for row in persisted_rows:
                row.state = "persisted"
                row.segment_no = seg_no
            gen.segments_done = seg_no
            gen.postings_persisted += len(persisted_rows)
            gen.state = "persisting"
            # A feasible segment clears any oversized-pool block.
            gen.blocked_reason = None
            gen.blocked_pool_size = None
            gen.blocked_attempts = 0
            gen.next_retry_at = None
            gen.last_progress_at = datetime.now(UTC)
            run.jobs_new += counters.new
            run.jobs_updated += counters.updated
            run.jobs_unchanged += counters.unchanged
            result.counters = counters
            result.persisted_total = gen.postings_persisted
            result.segments_done = gen.segments_done
            result.state = "persisted"
            if defer_new and len(persisted_rows) < len(segment):
                result.detail = "storage admission deferred new postings"
            # Finalize in the same invocation when proof is complete.
            remaining_staged = (
                await session.scalar(
                    select(func.count())
                    .select_from(IngestStagedPosting)
                    .where(
                        IngestStagedPosting.generation_id == gen.id,
                        IngestStagedPosting.state == "staged",
                    )
                )
                or 0
            )
            if remaining_staged == 0 and gen.pagination_complete:
                return await _finalize_locked(
                    session,
                    gen=gen,
                    source=source,
                    run=run,
                    result=result,
                    started=started,
                    tombstone_lookup=tombstone_lookup,
                    storage_admission=storage_admission,
                    defer_finalize=defer_finalize,
                )
    result.duration_s = time.monotonic() - started
    result.peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    return result


async def _finalize_locked(
    session: AsyncSession,
    *,
    gen: IngestGeneration,
    source: Source,
    run: FetchRun,
    result: SegmentResult,
    started: float,
    tombstone_lookup: TombstoneLookup | None,
    storage_admission: StorageAdmission | None,
    defer_finalize: bool = False,
) -> SegmentResult:
    """Complete-generation proof + closure evaluation + cleanup.

    Proof: pagination_complete AND every staged row persisted AND
    seen+rejected reconciles with total_expected when known.
    Closure evaluation runs only under proof; the tombstone seam
    (Track E) is consulted for absent identities before closure.
    """
    staged_total = int(
        await session.scalar(
            select(func.count())
            .select_from(IngestStagedPosting)
            .where(IngestStagedPosting.generation_id == gen.id)
        )
        or 0
    )
    pending = (
        await session.scalar(
            select(func.count())
            .select_from(IngestStagedPosting)
            .where(
                IngestStagedPosting.generation_id == gen.id,
                IngestStagedPosting.state == "staged",
            )
        )
        or 0
    )
    # B36 closure protection: a blocked generation never
    # finalizes and never evaluates closures (defense in depth —
    # blocked generations hold staged rows, so pending > 0 already
    # defeats proof; the explicit term keeps the guarantee if
    # staged rows are ever administratively removed).
    proof = bool(
        gen.pagination_complete
        and pending == 0
        and staged_total >= 0
        and gen.blocked_reason is None
    )
    if proof and gen.total_expected is not None:
        proof = (gen.seen_count + gen.rejected_count) == gen.total_expected
    if not proof:
        result.state = "incomplete"
        result.detail = "complete-generation proof not established"
        return result
    seen = set(
        (
            await session.scalars(
                select(IngestStagedPosting.external_id).where(
                    IngestStagedPosting.generation_id == gen.id
                )
            )
        ).all()
    )
    # Column-light closure inputs (B33): the previous whole-board
    # ORM load cost ~40 MB of finalize memory at N=10,000 (B28).
    # Same rows locked FOR UPDATE in the same order; only the
    # columns closure evaluation needs are materialized.
    jobs, occurrences = await _load_closure_inputs(session, source)
    absent_ids = {
        k for k, o in occurrences.items() if k not in seen and o.is_live
    }
    tombstoned: set[str] = set()
    if tombstone_lookup is not None and absent_ids:
        tombstoned = await tombstone_lookup(session, source, absent_ids)
    live_before = sum(1 for o in occurrences.values() if o.is_live)
    counters = _Counters()
    pending_events: list[Any] = []
    closed_ids: list[Any] = []
    # Tombstoned identities are excluded from closure evaluation:
    # they are treated as seen for absence purposes (E owns their
    # lifecycle); all other absences follow the standard guard.
    effective_seen = seen | tombstoned
    await _evaluate_closures(
        session,
        source=source,
        run=run,
        jobs=jobs,
        occurrences=occurrences,
        seen=effective_seen,
        live_before=live_before,
        counters=counters,
        pending_events=pending_events,
        enrichment_closed_ids=closed_ids,
    )
    from jobindex.cloud.enrichment import observe_listing

    await observe_listing(
        session,
        source=source,
        observations=[],
        closed_job_ids=closed_ids,
        now=datetime.now(UTC),
    )
    run.jobs_stale += counters.stale
    run.jobs_closed += counters.closed
    run.listing_complete = True
    run.outcome = FetchOutcome.SUCCESS
    run.error_class = ErrorClass.NONE
    if defer_finalize:
        # Worker claim-fenced finalize owns outcome (requires NULL);
        # closure evaluation already consumed the provisional SUCCESS.
        run.outcome = None
    run.jobs_found = gen.seen_count + gen.rejected_count
    run.jobs_rejected = gen.rejected_count
    run.pages_fetched = gen.pages_received
    run.pages_expected = gen.pages_received
    run.finished_at = None if defer_finalize else datetime.now(UTC)
    gen.state = "finalized"
    gen.finalized_at = datetime.now(UTC)
    # B37 drain accounting: deleted rows hold physical space until
    # vacuum, so the reservation converts to a drain charge sized
    # from the actual staged payloads (not the upfront estimate).
    from datetime import timedelta

    actual_logical = int(
        await session.scalar(
            text(
                "SELECT COALESCE(SUM(pg_column_size(payload)), 0) "
                "FROM ingest_staged_posting WHERE generation_id = :g"
            ),
            {"g": gen.id},
        )
        or 0
    )
    gen.reserved_bytes = _estimate_charge(staged_total, actual_logical)
    gen.drain_until = datetime.now(UTC) + timedelta(seconds=STAGING_DRAIN_WINDOW_S)
    gen.admission_requested_at = None
    gen.last_progress_at = datetime.now(UTC)
    # Cleanup: staged payloads are transient; delete at finalization
    # so staging storage is bounded by one generation's listing.
    await session.execute(
        text("DELETE FROM ingest_staged_posting WHERE generation_id = :g"),
        {"g": gen.id},
    )
    result.state = "finalized"
    # Preserve segment persist counters; add closure counters.
    result.counters.stale += counters.stale
    result.counters.closed += counters.closed
    result.counters.closures_deferred += counters.closures_deferred
    result.persisted_total = gen.postings_persisted
    result.segments_done = gen.segments_done
    result.duration_s = time.monotonic() - started
    result.peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    return result


async def staged_ingest(
    factory: async_sessionmaker[AsyncSession],
    *,
    source: Source,
    connector: Connector,
    tenant: Tenant | None = None,
    run: FetchRun,
    claim_token: UUID | None = None,
    deadline: float | None = None,
    tombstone_lookup: TombstoneLookup | None = None,
    storage_admission: StorageAdmission | None = None,
    defer_finalize: bool = False,
    partitioned_dedup: bool = False,
) -> IngestionResult:
    """Full staged ingestion: fetch+stage pages, then segment loop.

    Returns a resumable IngestionResult when the deadline or the
    reserve defers remaining segments; the generation row is the
    durable continuation state (next_cursor + staged rows).
    """
    tenant = tenant or Tenant(source.tenant_key, source.entry_url, source.discovery_url)
    context = getattr(connector, "context", None)
    if context is not None and deadline is not None:
        context.deadline = deadline
    async with factory() as session:
        async with session.begin():
            # Resume an active generation (durable continuation after
            # worker termination / deadline deferral) instead of
            # restarting the listing.
            active = await session.scalar(
                select(IngestGeneration)
                .where(
                    IngestGeneration.source_id == source.id,
                    IngestGeneration.state.in_(("staging", "persisting")),
                )
                .order_by(IngestGeneration.generation_no.desc())
                .limit(1)
            )
            if active is not None:
                active.run_id = run.id
                active.claim_token = claim_token
                # Claim reclamation counts as progress; the existing
                # reservation carries over (no double-reserve, B37).
                active.last_progress_at = datetime.now(UTC)
                gen_id = active.id
                cursor = active.next_cursor
                discovered = set(
                    (
                        await session.scalars(
                            select(IngestStagedPosting.external_id).where(
                                IngestStagedPosting.generation_id == gen_id
                            )
                        )
                    ).all()
                )
            else:
                generation = await create_generation(
                    session, source=source, run=run, claim_token=claim_token
                )
                gen_id = generation.id
                cursor = None
                discovered = set()
    counters = _Counters()
    error_class = ErrorClass.NONE
    error_detail: str | None = None
    staging_retry_after: float | None = None
    exhausted = False
    while True:
        if deadline is not None and time.monotonic() >= deadline and counters.found:
            break
        try:
            page = await connector.list_page(tenant, cursor)
        except Exception as exc:  # incomplete generation never closes
            error_class = ErrorClass.TRANSIENT
            error_detail = type(exc).__name__
            break
        validated: list[RawPosting] = []
        rejected = 0
        for raw in page.postings:
            counters.found += 1
            posting, _reason = validate_posting(raw, source.platform_key)
            if posting is None or posting.external_id in discovered:
                rejected += 1
                continue
            discovered.add(posting.external_id)
            validated.append(posting)
        complete = bool(page.is_last or page.next_cursor is None)
        try:
            async with factory() as session:
                async with session.begin():
                    gen = await session.get(IngestGeneration, gen_id)
                    assert gen is not None
                    await stage_postings(
                        session,
                        generation=gen,
                        postings=validated,
                        source=source,
                        next_cursor=None if complete else page.next_cursor,
                        pagination_complete=complete,
                        total_expected=page.total_expected,
                        rejected_delta=rejected,
                    )
        except StagingDeferred as deferred:
            # Stamp the FIFO queue position in a fresh transaction
            # (the staging transaction rolled back). Bounded
            # cadence: retry_after_s, distinct from oversized-pool
            # blocking (B36).
            async with factory() as session:
                async with session.begin():
                    await session.execute(
                        text(
                            "UPDATE ingest_generation SET "
                            "admission_requested_at = COALESCE("
                            "admission_requested_at, clock_timestamp()), "
                            "admission_deferrals = admission_deferrals + 1 "
                            "WHERE id = :g"
                        ),
                        {"g": gen_id},
                    )
            error_class = ErrorClass.TRANSIENT
            error_detail = deferred.reason
            staging_retry_after = deferred.retry_after_s
            break
        if complete:
            exhausted = True
            break
        if page.next_cursor == cursor:
            error_class = ErrorClass.PARSE
            error_detail = "pagination cursor did not advance"
            break
        cursor = page.next_cursor
    listing_complete = False
    outcome = FetchOutcome.PARTIAL
    total_new = total_updated = total_unchanged = 0
    while True:
        seg = await persist_next_segment(
            factory,
            generation_id=gen_id,
            claim_token=claim_token,
            deadline=deadline,
            tombstone_lookup=tombstone_lookup,
            storage_admission=storage_admission,
            defer_finalize=defer_finalize,
            partitioned_dedup=partitioned_dedup,
        )
        total_new += seg.counters.new
        total_updated += seg.counters.updated
        total_unchanged += seg.counters.unchanged
        if seg.state == "finalized":
            listing_complete = True
            outcome = FetchOutcome.SUCCESS
            break
        if seg.state in ("deferred", "blocked", "fenced", "incomplete"):
            if error_class is ErrorClass.NONE:
                error_class = ErrorClass.TRANSIENT
                error_detail = seg.detail or seg.state
            break
    async with factory() as session:
        gen = await session.get(IngestGeneration, gen_id)
        next_cursor = gen.next_cursor if gen else None
        seen_ids = frozenset(discovered)
    return IngestionResult(
        fetch_run_id=run.id,
        outcome=outcome,
        listing_complete=listing_complete,
        jobs_found=counters.found,
        jobs_new=total_new,
        jobs_updated=total_updated,
        jobs_unchanged=total_unchanged,
        jobs_rejected=counters.rejected,
        jobs_stale=0,
        jobs_closed=0,
        pages_fetched=gen.pages_received if gen else 0,
        pages_expected=gen.pages_received if gen and exhausted else None,
        next_cursor=next_cursor,
        seen_external_ids=seen_ids,
        error_class=error_class,
        error_detail=error_detail,
        http_status=None,
        retry_after_seconds=staging_retry_after,
        closures_deferred=0,
        detail_fetches=0,
        detail_attempted=0,
        detail_succeeded=0,
        detail_failed=0,
        detail_skipped=0,
        detail_deadline_deferred=0,
    )
