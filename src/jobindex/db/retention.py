"""S-3 adaptive batch controller and P2 closed-job occurrence pruning.

JI-PROMPT-2026-12-08-02 Phase 1 (schema-free): implements the S-3 controller
(SAFEGUARDS_DESIGN §5.3), its telemetry shape (§5.4), and the P2 prune
(delete non-live occurrences of CLOSED jobs only; stale jobs' occurrences are
closure evidence for ``job_closure_candidates`` and are never touched).

Phase 1 state is in-memory only. ``retention_state`` / ``retention_batch_log``
persistence arrives with migration 0025 (Phase 2). A crashed run loses its
cursor; resume re-derives progress from the remaining eligible rows (pruned
rows are gone), so pruning is exactly-once by eligibility rather than by
cursor durability. Rows skipped by ``SKIP LOCKED`` fall behind the cursor and
are picked up by the next run's fresh sweep (wrap semantics).

Locking: occurrence rows are locked ``FOR UPDATE ... SKIP LOCKED`` (never
waits), then parent job rows ``FOR UPDATE`` in id order (waits, bounded by
``lock_timeout``). ``deadlock_timeout`` is raised above ``lock_timeout`` so a
contention cycle resolves as a clean prune-side timeout rollback instead of
a deadlock abort. Every batch is one short transaction with no HTTP and no
think-time (lock-short-transactions); candidate selection is keyset
pagination in PostgreSQL (data-pagination).
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# --- Controller constants ---------------------------------------------------
# All values are estimated calibration gates (SAFEGUARDS_DESIGN §5.3): starting
# points to recalibrate from Phase 1/3 measurements, not acceptance values.
BATCH_SIZE_INIT = 50
BATCH_SIZE_MIN = 25
BATCH_SIZE_MAX = 1000
TARGET_MS = 2000
PAUSE_MS_INIT = 250
PAUSE_MS_MIN = 100
PAUSE_MS_MAX = 30_000
EWMA_ALPHA = 0.3
SHRINK_DURATION_FACTOR = 1.5
GROW_DURATION_FACTOR = 0.5
LOCK_WAIT_SHRINK_MS = 500
LOCK_WAIT_CLEAN_MS = 100
GROW_CONSECUTIVE_CLEAN = 2
GROW_FACTOR = 1.5
# Estimated contention signal: each backend observed in a Lock wait at batch
# end counts as this many ms of lock_wait_ms (sampling approximation, §5.3;
# a control signal only, never an accounting input).
LOCK_WAIT_MS_PER_BACKEND = 100

DEFAULT_BUDGET_S = 20.0
DEFAULT_LOCK_TIMEOUT_MS = 2000

# Measured marginal (Track D2, disposable PG16 synthetic seed): bytes per
# occurrence. est_bytes_reclaimed is labelled estimated; realized reclaim
# needs VACUUM (monitor-vacuum-analyze).
EST_OCC_BYTES = 771

_TIMEOUT_SQLSTATES = frozenset({"55P03", "57014"})  # lock_not_available, query_canceled

Cursor = tuple[datetime, UUID]


@dataclass
class BatchController:
    """Pure S-3 adaptive batch-size controller (SAFEGUARDS_DESIGN §5.3).

    Shrink fast on timeout / slow batch / lock contention; grow slow after
    two consecutive clean batches. Bounds are enforced on every update.
    """

    batch_size: int = BATCH_SIZE_INIT
    pause_ms: int = PAUSE_MS_INIT
    consecutive_clean: int = 0
    ewma_ms_per_row: float | None = None
    target_ms: int = TARGET_MS

    def observe(
        self,
        *,
        duration_ms: float,
        rows_selected: int,
        lock_wait_ms: float,
        timed_out: bool = False,
    ) -> None:
        """Fold one batch measurement into the controller state.

        EWMA updates only when the batch selected rows: a timeout with zero
        rows selected measured lock waiting, not per-row work, so it must not
        poison the per-row estimate.
        """
        if rows_selected > 0:
            sample = duration_ms / rows_selected
            if self.ewma_ms_per_row is None:
                self.ewma_ms_per_row = sample
            else:
                self.ewma_ms_per_row = (
                    (1.0 - EWMA_ALPHA) * self.ewma_ms_per_row + EWMA_ALPHA * sample
                )
        if (
            timed_out
            or duration_ms > self.target_ms * SHRINK_DURATION_FACTOR
            or lock_wait_ms > LOCK_WAIT_SHRINK_MS
        ):
            self.batch_size = max(BATCH_SIZE_MIN, self.batch_size // 2)
            self.pause_ms = min(PAUSE_MS_MAX, self.pause_ms * 2)
            self.consecutive_clean = 0
        elif (
            duration_ms < self.target_ms * GROW_DURATION_FACTOR
            and lock_wait_ms < LOCK_WAIT_CLEAN_MS
        ):
            self.consecutive_clean += 1
            if self.consecutive_clean >= GROW_CONSECUTIVE_CLEAN:
                self.batch_size = min(
                    BATCH_SIZE_MAX, math.ceil(self.batch_size * GROW_FACTOR)
                )
                self.pause_ms = max(PAUSE_MS_MIN, self.pause_ms // 2)
                self.consecutive_clean = 0
        else:
            self.consecutive_clean = 0

    def predicted_ms(self) -> float | None:
        """Predicted next-batch duration, or None before the first measurement."""
        if self.ewma_ms_per_row is None:
            return None
        return self.ewma_ms_per_row * self.batch_size

    def should_stop(self, *, elapsed_ms: float, budget_ms: float) -> bool:
        """Invocation stop rule: do not start a batch predicted to overrun.

        With no measurement yet (EWMA unseeded) a batch always runs, so a
        fresh controller makes progress even under a tiny budget. A
        controller carrying a seeded EWMA from an earlier run stops on
        prediction alone.
        """
        predicted = self.predicted_ms()
        return predicted is not None and elapsed_ms + predicted > budget_ms

    def state(self) -> dict[str, Any]:
        return {
            "batch_size": self.batch_size,
            "pause_ms": self.pause_ms,
            "consecutive_clean": self.consecutive_clean,
            "ewma_ms_per_row": self.ewma_ms_per_row,
            "target_ms": self.target_ms,
        }


@dataclass(frozen=True)
class BatchSelection:
    """One keyset window of P2 candidates plus its locking outcome."""

    ids: list[UUID]  # occurrence ids actually locked (FOR UPDATE SKIP LOCKED)
    job_ids: list[UUID]  # distinct parent job ids of locked rows, id order
    rows_selected: int  # window size before locking
    skipped_locked: int  # window rows excluded by SKIP LOCKED
    cursor_after: Cursor | None  # last window row; None when window empty


@dataclass(frozen=True)
class DeleteResult:
    pruned: int
    change_events_unlinked: int


@dataclass
class PruneReport:
    """In-memory Phase 1 run report (telemetry shape per §5.4)."""

    batches: list[dict[str, Any]] = field(default_factory=list)
    elapsed_s: float = 0.0
    reschedule: bool = False
    scan_complete: bool = False
    cursor: Cursor | None = None
    controller_state: dict[str, Any] = field(default_factory=dict)

    @property
    def totals(self) -> dict[str, int]:
        keys = (
            "rows_selected",
            "rows_locked",
            "skipped_locked",
            "skipped_reopened",
            "pruned",
            "change_events_unlinked",
            "lock_timeouts",
            "est_bytes_reclaimed",
        )
        totals = {key: sum(int(b[key]) for b in self.batches) for key in keys}
        totals["batches"] = len(self.batches)
        return totals


_WINDOW_SQL = text(
    """
    SELECT o.id, o.job_id, o.last_seen_at
    FROM job_occurrence o
    JOIN job j ON j.id = o.job_id
    WHERE NOT o.is_live
      AND j.status = 'closed'
      AND (
        CAST(:cursor_at AS timestamptz) IS NULL
        OR (o.last_seen_at, o.id) > (CAST(:cursor_at AS timestamptz), CAST(:cursor_id AS uuid))
      )
    ORDER BY o.last_seen_at, o.id
    LIMIT :batch_size
    """
)

_LOCK_OCCURRENCES_SQL = text(
    "SELECT o.id FROM job_occurrence o WHERE o.id IN :ids ORDER BY o.id "
    "FOR UPDATE OF o SKIP LOCKED"
).bindparams(bindparam("ids", expanding=True))

_LOCK_JOBS_SQL = text(
    "SELECT id FROM job WHERE id IN :ids ORDER BY id FOR UPDATE"
).bindparams(bindparam("ids", expanding=True))

_DELETABLE_SQL = text(
    """
    SELECT o.id
    FROM job_occurrence o
    JOIN job j ON j.id = o.job_id
    WHERE o.id IN :ids AND NOT o.is_live AND j.status = 'closed'
    """
).bindparams(bindparam("ids", expanding=True))

_UNLINK_CHANGE_EVENTS_SQL = text(
    "UPDATE change_event SET occurrence_id = NULL WHERE occurrence_id IN :ids RETURNING id"
).bindparams(bindparam("ids", expanding=True))

_DELETE_SQL = text(
    """
    DELETE FROM job_occurrence o
    WHERE o.id IN :ids
      AND NOT o.is_live
      AND EXISTS (SELECT 1 FROM job j WHERE j.id = o.job_id AND j.status = 'closed')
    RETURNING o.id
    """
).bindparams(bindparam("ids", expanding=True))

_LOCK_WAIT_SQL = text(
    "SELECT count(*) FROM pg_stat_activity "
    "WHERE wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
)


async def select_batch(
    session: AsyncSession, cursor: Cursor | None, batch_size: int
) -> BatchSelection:
    """Select one keyset window of P2 candidates and lock what is lockable.

    The window is read first (no locks), then its rows are locked
    ``FOR UPDATE ... SKIP LOCKED``; the difference is ``skipped_locked``.
    The cursor advances to the last window row regardless of locking, so
    skipped rows wait for the next run's fresh sweep.
    """
    cursor_at, cursor_id = cursor if cursor is not None else (None, None)
    window = (
        await session.execute(
            _WINDOW_SQL,
            {"cursor_at": cursor_at, "cursor_id": cursor_id, "batch_size": batch_size},
        )
    ).all()
    if not window:
        return BatchSelection(
            ids=[], job_ids=[], rows_selected=0, skipped_locked=0, cursor_after=None
        )
    window_ids = [row.id for row in window]
    locked = set((await session.execute(_LOCK_OCCURRENCES_SQL, {"ids": window_ids})).scalars())
    ids = [occ_id for occ_id in window_ids if occ_id in locked]
    job_ids = sorted({row.job_id for row in window if row.id in locked})
    last = window[-1]
    return BatchSelection(
        ids=ids,
        job_ids=job_ids,
        rows_selected=len(window),
        skipped_locked=len(window) - len(ids),
        cursor_after=(last.last_seen_at, last.id),
    )


async def lock_jobs(session: AsyncSession, job_ids: list[UUID]) -> None:
    """Lock parent job rows ``FOR UPDATE`` in id order (plain: may time out).

    Holding the job rows serializes against ingestion persists and reopens
    for the delete that follows; ``lock_timeout`` bounds the wait and the
    timeout path rolls the batch back.
    """
    if not job_ids:
        return
    await session.execute(_LOCK_JOBS_SQL, {"ids": job_ids})


async def delete_batch(session: AsyncSession, selection: BatchSelection) -> DeleteResult:
    """Delete the still-eligible locked occurrences.

    Eligibility is rechecked at delete time (job still closed, occurrence
    still non-live) so a reopen that committed after selection spares its
    rows; the caller counts those as ``skipped_reopened``. ``change_event``
    rows referencing a pruned occurrence are unlinked (``occurrence_id``
    set NULL) rather than deleted: the FK is RESTRICT, and the job-level
    audit fields survive the occurrence they described.
    """
    if not selection.ids:
        return DeleteResult(pruned=0, change_events_unlinked=0)
    deletable = list(
        (await session.execute(_DELETABLE_SQL, {"ids": selection.ids})).scalars()
    )
    if not deletable:
        return DeleteResult(pruned=0, change_events_unlinked=0)
    unlinked = list(
        (await session.execute(_UNLINK_CHANGE_EVENTS_SQL, {"ids": deletable})).scalars()
    )
    deleted = list((await session.execute(_DELETE_SQL, {"ids": deletable})).scalars())
    return DeleteResult(pruned=len(deleted), change_events_unlinked=len(unlinked))


async def _lock_wait_sample(session: AsyncSession) -> tuple[int, int]:
    """Sample Lock-waiting backends; returns (backends, estimated lock_wait_ms)."""
    backends = int((await session.execute(_LOCK_WAIT_SQL)).scalar_one())
    return backends, backends * LOCK_WAIT_MS_PER_BACKEND


def _is_timeout(exc: DBAPIError) -> bool:
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate in _TIMEOUT_SQLSTATES:
        return True
    return type(orig).__name__ in {"LockNotAvailableError", "QueryCanceledError"}


async def prune_closed_job_occurrences(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    budget_s: float = DEFAULT_BUDGET_S,
    controller: BatchController | None = None,
    lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
    statement_timeout_ms: int | None = None,
    max_batches: int | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> PruneReport:
    """Prune non-live occurrences of closed jobs in adaptive batches.

    One transaction per batch. ``duration_ms`` includes the commit await
    (deferred triggers fire at COMMIT). The cursor advances only after a
    successful commit; a timeout rolls the batch back with the cursor
    unchanged and the run continues. The run ends when a window selects
    zero rows (scan complete) or when the budget stop rule / ``max_batches``
    stops it (``reschedule=True``). Inter-batch pauses count against the
    budget.
    """
    controller = controller if controller is not None else BatchController()
    report = PruneReport()
    budget_ms = budget_s * 1000.0
    started = clock()
    cursor: Cursor | None = None
    seq = 0

    while True:
        if max_batches is not None and seq >= max_batches:
            report.reschedule = True
            break
        elapsed_ms = (clock() - started) * 1000.0
        if controller.should_stop(elapsed_ms=elapsed_ms, budget_ms=budget_ms):
            report.reschedule = True
            break

        seq += 1
        cursor_before = cursor
        size_before = controller.batch_size
        selection: BatchSelection | None = None
        result = DeleteResult(pruned=0, change_events_unlinked=0)
        lock_wait_backends = 0
        lock_wait_ms = 0
        timed_out = False
        batch_started = clock()
        try:
            async with session_factory() as session:
                remaining_ms = max(1, int(budget_ms - elapsed_ms))
                stmt_ms = statement_timeout_ms if statement_timeout_ms is not None else remaining_ms
                await session.execute(text(f"SET LOCAL lock_timeout = {int(lock_timeout_ms)}"))
                await session.execute(text(f"SET LOCAL statement_timeout = {int(stmt_ms)}"))
                await session.execute(
                    text(f"SET LOCAL deadlock_timeout = {int(lock_timeout_ms) + 3000}")
                )
                selection = await select_batch(session, cursor, size_before)
                if selection.rows_selected == 0:
                    report.scan_complete = True
                    break
                await lock_jobs(session, selection.job_ids)
                result = await delete_batch(session, selection)
                lock_wait_backends, lock_wait_ms = await _lock_wait_sample(session)
                await session.commit()
        except DBAPIError as exc:
            if not _is_timeout(exc):
                raise
            timed_out = True
            lock_wait_ms = lock_timeout_ms  # estimated: waited out the lock bound
        duration_ms = (clock() - batch_started) * 1000.0

        rows_selected = selection.rows_selected if selection is not None else 0
        rows_locked = len(selection.ids) if selection is not None else 0
        controller.observe(
            duration_ms=duration_ms,
            rows_selected=rows_selected,
            lock_wait_ms=float(lock_wait_ms),
            timed_out=timed_out,
        )
        if not timed_out and selection is not None:
            cursor = selection.cursor_after
        report.batches.append(
            {
                "batch_seq": seq,
                "cursor_before": cursor_before,
                "cursor_after": cursor,
                "batch_size_before": size_before,
                "batch_size_after": controller.batch_size,
                "rows_selected": rows_selected,
                "rows_locked": rows_locked,
                "skipped_locked": selection.skipped_locked if selection is not None else 0,
                "skipped_reopened": (rows_locked - result.pruned) if not timed_out else 0,
                "pruned": result.pruned,
                "change_events_unlinked": result.change_events_unlinked,
                "duration_ms": round(duration_ms),
                "lock_wait_ms": int(lock_wait_ms),
                "lock_wait_backends": lock_wait_backends,
                "lock_timeouts": 1 if timed_out else 0,
                "pause_ms": controller.pause_ms,
                "ewma_ms_per_row": controller.ewma_ms_per_row,
                "est_bytes_reclaimed": result.pruned * EST_OCC_BYTES,
                "timed_out": timed_out,
            }
        )
        if max_batches is not None and seq >= max_batches:
            report.reschedule = True
            break
        await sleep(controller.pause_ms / 1000.0)

    report.elapsed_s = clock() - started
    report.cursor = cursor
    report.controller_state = controller.state()
    return report


_SWEEP_SQL = text(
    """
    SELECT
      (SELECT count(*) FROM job j
        WHERE j.status = 'open' AND j.is_canonical
          AND EXISTS (SELECT 1 FROM job_occurrence o
                      WHERE o.job_id = j.id AND o.is_live)) AS visible_core,
      (SELECT count(*) FROM job
        WHERE status = 'open' AND is_canonical) AS open_canonical,
      (SELECT count(*) FROM job_closure_candidates) AS closure_candidates,
      (SELECT count(*) FROM job_cluster c
        WHERE NOT EXISTS (SELECT 1 FROM job j
                          WHERE j.cluster_id = c.id AND j.is_canonical))
        AS clusters_without_canonical,
      (SELECT count(*) FROM (
          SELECT cluster_id FROM job
          WHERE is_canonical AND cluster_id IS NOT NULL
          GROUP BY cluster_id HAVING count(*) > 1) m) AS multi_canonical_clusters,
      (SELECT count(*) FROM job_occurrence o
        LEFT JOIN job j ON j.id = o.job_id WHERE j.id IS NULL) AS orphan_occurrences,
      (SELECT count(*) FROM job j
        WHERE j.merged_into_job_id IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM job m
                          WHERE m.id = j.merged_into_job_id
                            AND m.is_canonical AND m.cluster_id = j.cluster_id))
        AS dangling_merged_into,
      (SELECT count(*) FROM job j
        WHERE j.status = 'closed'
          AND EXISTS (SELECT 1 FROM job_occurrence o
                      WHERE o.job_id = j.id AND o.is_live)) AS closed_with_live_occurrence,
      (SELECT count(*) FROM job_occurrence o
        JOIN job j ON j.id = o.job_id
        WHERE NOT o.is_live AND j.status = 'closed') AS eligible_p2_remaining
    """
)


async def invariant_sweep(session: AsyncSession) -> dict[str, int]:
    """Complete-set invariant counts (D2 sweep shape) for P2 verification."""
    row = (await session.execute(_SWEEP_SQL)).one()
    return {key: int(value) for key, value in row._mapping.items()}
