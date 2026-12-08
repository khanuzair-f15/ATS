"""Storage retention: S-3 controller, P2 pruning, P1 eviction, tombstones.

JI-PROMPT-2026-12-08-02. Phase 1 implemented the S-3 adaptive batch
controller (SAFEGUARDS_DESIGN §5.3) and the P2 prune (delete non-live
occurrences of CLOSED jobs only; stale jobs' occurrences are closure
evidence for ``job_closure_candidates`` and are never touched) with
in-memory run state. Phase 2 (W3) adds P1 eviction of closed jobs past
their horizon with canonical promotion and ``closed_evicted`` tombstones
(§5.2, §7), persisted ``retention_state`` claim/cursor/controller state
with ``retention_batch_log`` telemetry, and the tombstone lookup/repost
rejoin used by both ingestion paths (§7.4).

P2 runs keep in-memory state: a crashed P2 run loses its cursor and
resume re-derives progress from the remaining eligible rows (pruned rows
are gone), so pruning is exactly-once by eligibility. P1 runs claim the
``p1_evict`` row of ``retention_state`` (fenced, leased); the cursor is
per-run progress persisted atomically with each batch, and a later run's
fresh sweep re-selects whatever an interrupted run left behind (evicted
rows are gone, so eviction is exactly-once by eligibility too). Rows
skipped by ``SKIP LOCKED`` fall behind the cursor and are picked up by
the next run's fresh sweep (wrap semantics).

Locking follows the global 8-position order (design §2.1): budget state
(1, untouched here), retention state (2), jobs by id (3), clusters by id
(4), occurrences by id (5), change events by id (6), tombstones by
(source, external id, kind) (7), reservations (8, untouched here).
Candidate rows are locked ``FOR UPDATE ... SKIP LOCKED`` (never waits);
dependent rows are locked plain ``FOR UPDATE`` in id order (waits bounded
by ``lock_timeout``). ``deadlock_timeout`` is raised above
``lock_timeout`` so a contention cycle resolves as a clean timeout
rollback instead of a deadlock abort. Every batch is one short
transaction with no HTTP and no think-time (lock-short-transactions);
candidate selection is keyset pagination in PostgreSQL (data-pagination).
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.db.models import Job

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

# Measured P1 marginal reclaim (Track D2 stage 2, compacted): bytes per
# evicted job. P1 est_bytes_reclaimed is labelled estimated on this basis;
# realized reclaim needs VACUUM (design §5.4).
EST_EVICTED_JOB_BYTES = 1002

# P1 run claim lease (design §5.2: queue lease TTL 900 s). Each batch
# re-verifies the claim token and extends the lease; a lost lease aborts
# the run without further batches.
EVICT_LEASE_S = 900

# --- Storage budget / admission constants (S-1, S-2, S-4, S-5) -------------
# Single home for every storage threshold (SAFEGUARDS_DESIGN §9.5): no
# threshold is scattered across call sites. Every value carries its basis:
# measured (Track D2, disposable PG16 synthetic seed family 20261128, or
# Phase 2 W1 per-row measurement), estimated (arithmetic on measured inputs
# or a calibration gate to re-derive in Phase 3), or approved direction
# (U-10a-e defaults accepted 2026-12-08). Synthetic row widths understate
# production width, so capacities derived from them are upper bounds.

_MIB = 1024 * 1024

# Approved direction: 400 MiB hard budget, 340 MiB planning-usable (15%
# headroom). Gate A bands derive from accounted_bytes, never the raw cache.
BUDGET_HARD_BYTES = 400 * _MIB
BUDGET_USABLE_BYTES = 340 * _MIB
GATE_A_THROTTLE_BYTES = 320 * _MIB  # <=320 normal; 320-340 throttle
GATE_A_RESTRICT_BYTES = 340 * _MIB  # 340-360 restrict (hot tier only)
GATE_A_PAUSE_BYTES = 360 * _MIB  # >360 pause new-job admissions

# Admission byte estimates. EST_JOB_ROW_BYTES is estimated arithmetic on
# measured marginals (3,259.7 B/job slope - 1.600 x 771 B/occurrence).
# EST_TOMBSTONE_*_BYTES are measured (Phase 2 W1, disposable PG16,
# 10,000 representative rows per kind on the S-5 schema: closed_evicted
# 384.2 B/row all-in, quota_deferred 599.7 B/row all-in; supersedes the
# D2 287 B/row old-shape measurement and the 350 B/row planning estimate.
# Representative synthetic rows: 16-char external ids, 32 B hashes, small
# quota_snapshot jsonb; production widths may differ). SAFETY_FACTOR
# covers production row-width understatement; CHURN_ALLOWANCE_BYTES has
# no measured basis yet and is the first Phase 3 calibration target.
# Per-new-posting admission cost
# ~= (EST_JOB_ROW_BYTES + EST_OCC_BYTES) * SAFETY_FACTOR
#    + CHURN_ALLOWANCE_BYTES  (~3,624 B estimated); deferred postings are
# charged EST_TOMBSTONE_DEFERRED_BYTES so deferral is budget-visible.
EST_JOB_ROW_BYTES = 2026
EST_TOMBSTONE_CLOSED_EVICTED_BYTES = 384
EST_TOMBSTONE_DEFERRED_BYTES = 600
SAFETY_FACTOR = 1.25
CHURN_ALLOWANCE_BYTES = 128
# Skill storage reserve: 0 until the -05 schema lands, then set from the
# Track C M18 realized measurement (interim planning 174-182 B/job +
# 3-6 MiB fixed, estimated; never double-counted with the 161 B/job
# measured -03 basis).
SKILL_BYTES_PER_JOB = 0

# Reservation lifecycle (estimated calibration gates, Phase 3 re-derives):
# TTL must exceed max observed persist duration by >=3x; admission fails
# closed (defers, never admits) when accounting is stale beyond
# ACCOUNTING_STALE_AFTER_S or the reserved counter disagrees with the
# ledger sum by more than LEDGER_DRIFT_TOLERANCE_BYTES.
RESERVATION_TTL_S = 180
RECONCILE_CADENCE_S = 300
ACCOUNTING_STALE_AFTER_S = 900
LEDGER_DRIFT_TOLERANCE_BYTES = 1 * _MIB
DRIFT_WARN_BYTES = 2 * _MIB  # <=2 MiB silent reset; 2-8 MiB warning
DRIFT_REVIEW_BYTES = 8 * _MIB  # >8 MiB or >2%: retention review + recalibration
ADMISSION_LOCK_TIMEOUT_MS = 2000
ADMISSION_STATEMENT_TIMEOUT_MS = 5000

# Per-source quota multipliers (approved U-10d): base share = usable bytes
# / weighted source count, computed at admission from the validated-source
# count; the formula inputs are recorded per deferral in quota_snapshot.
QUOTA_MULTIPLIERS = {"hot": 2.0, "warm": 1.0, "cool": 0.5, "dormant": 0.25}

# S-2 tombstone sub-budget. W2 re-derivation (Phase 2, deliverable
# 13b-w2-caps.md) STOPPED AND REPORTED instead of freezing these caps:
# on the measured basis the 3-year equilibrium breaches the hard cap
# above lambda ~115/day combined (127/day closed-only maintained shed,
# 100/day unshed), and containing lambda=250/day would need a hard cap
# of ~88 MiB, so the materiality gate (hard cap >40 MiB needed at
# lambda<=250) triggered. Values below are unchanged provisionally
# for W3 pending Uzair's option decision (13b section 7); W2 recommends
# keeping 24/40 as trigger caps with the U-6 trigger below. Do not
# treat them as frozen until that decision lands.
# Measured basis (W1 costs above; Phase 0 job marginals 3,400 B/job
# as-generated, 2,725.7 REINDEX): soft cap holds ~65,500 unshed
# closed_evicted rows (~83,600 at the 300.9 B/row shed-mix average) or
# ~42,000 quota_deferred rows; hard cap ~109,200 / ~139,400 / ~69,900.
# Displacement: 24 MiB = ~7,400 jobs as-generated (~9,200 REINDEX),
# 40 MiB = ~12,300 (~15,400); shares 7.1% / 11.8% of the 340 MiB
# usable budget. Pressure bands are fractions of the soft cap:
# Watch 50-75%, Pressure 75-100%, Over soft 100%-hard, Over hard pauses
# eviction. Band-entry artifacts re-arm at HYSTERESIS_REARM_FRACTION of
# the threshold that fired. Unexpired closed_evicted tombstones are
# never deleted to meet the sub-budget; horizon shortening is a
# retention-review decision, never automatic.
TOMBSTONE_SOFT_CAP_BYTES = 24 * _MIB
TOMBSTONE_HARD_CAP_BYTES = 40 * _MIB
PRESSURE_WATCH_FRACTION = 0.50
PRESSURE_PRESSURE_FRACTION = 0.75
HYSTERESIS_REARM_FRACTION = 0.65
# U-6 early-review trigger (W2 measured basis, pending the option
# decision above): mandatory retention review when the trailing-30d
# measured eviction rate reaches this many tombstones/day. 100 is the
# conservative heap-floor hard-breach threshold (unshed 3-year
# equilibrium = 40 MiB at lambda=100/day); maintained-shed thresholds
# are 115/day combined, 127/day closed-only. Supersedes the design's
# lambda>=500/day estimate.
U6_EARLY_REVIEW_LAMBDA_PER_DAY = 100
# Field-shedding ages (estimated): stage 1 drops description_hash, stage 2
# drops a dead cluster_id. Pressure band entry lowers the stage-1 age.
# Measured realized savings (Phase 2 W1, VACUUM FULL after shed):
# stage 1 ~99 B/row all-in (21 B heap; the rest is index rebuild),
# stage 2 ~52 B/row all-in, giving shed row costs 285 / 234 B/row and
# a 300.9 B/row age-mix average at the 3-year horizon (284.2 at
# pressure ages). Reclaim is maintenance-realised: cap accounting
# (pg_total_relation_size) credits the full saving only after VACUUM
# FULL/REINDEX-class maintenance; the heap-only floor is ~21 B/row
# stage 1, under which lambda=100/day breaches the hard cap at
# equilibrium. Shed is age-gated, so at lambda>=500/day the Pressure
# band arrives before any row is shed-eligible (W2 13b section 6).
SHED_STAGE1_AGE_DAYS = 365
SHED_STAGE1_PRESSURE_AGE_DAYS = 180
SHED_STAGE2_AGE_DAYS = 730

# Horizons. Closed-job horizons and the 3-year tombstone horizon are
# approved direction (U-10a/U-10c). The deferred horizon, vanish floor,
# audit retentions, and quota pull-forward are estimated calibration
# gates aligned with U-10e ops retention (30d).
CLOSED_HORIZON_APPROVED_DAYS = 90
CLOSED_HORIZON_UNAPPROVED_DAYS = 30
TOMBSTONE_HORIZON_YEARS = 3
DEFERRED_HORIZON_DAYS = 30
DEFERRED_AUDIT_RETENTION_DAYS = 30
VANISH_MIN_AGE_HOURS = 72
QUOTA_PULL_FORWARD_S = 3600
OPS_RETENTION_DAYS = 30


class TombstoneKind(StrEnum):
    """job_tombstone.kind values (text + CHECK, mirrored here; S-5)."""

    CLOSED_EVICTED = "closed_evicted"
    QUOTA_DEFERRED = "quota_deferred"


class TombstoneState(StrEnum):
    """job_tombstone.state values (S-4/S-5 lifecycles)."""

    ACTIVE = "active"
    ADMITTED = "admitted"
    EXPIRED = "expired"


class DeferredReason(StrEnum):
    """job_tombstone.deferred_reason values (S-1 admission denials)."""

    SOURCE_QUOTA = "source_quota"
    GLOBAL_BUDGET = "global_budget"
    ACCOUNTING_STALE = "accounting_stale"


class ReservationState(StrEnum):
    """storage_admission_reservation.state values (S-1 ledger)."""

    ACTIVE = "active"
    COMMITTED = "committed"
    RELEASED = "released"
    EXPIRED = "expired"
    RECONCILED = "reconciled"


class RetentionTaskKind(StrEnum):
    """retention_state/retention_batch_log task_kind values (S-3)."""

    P1_EVICT = "p1_evict"
    P2_PRUNE = "p2_prune"
    TOMBSTONE_SHED = "tombstone_shed"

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


# --- Canonical-change hook (DEP-E-I7 trigger point) -------------------------
# Eviction is the only retention operation that changes which job is a
# cluster's canonical (promotion) or removes a cluster outright. Track C
# (resume-matching / skill recompute) subscribes here: register a hook
# once at startup and it is called once per committed canonical change,
# after the batch transaction commits, so hooks observe committed state.
# Repost rejoin never changes a canonical by construction (the reposted
# job joins as a merged member; dedup remains the canonical authority
# afterwards), so no hook fires on the ingestion path.
#
# Hooks are synchronous and must be fast and non-raising by contract; a
# raising hook is counted in the run report (``hook_errors``) and never
# rolls back or blocks eviction, which has already committed.


@dataclass(frozen=True)
class CanonicalChange:
    """One committed eviction-driven canonical change (DEP-E-I7)."""

    cluster_id: UUID
    old_canonical_job_id: UUID | None
    new_canonical_job_id: UUID | None  # None when the cluster was deleted
    reason: str  # "eviction_promotion" | "eviction_cluster_deleted"


CanonicalChangeHook = Callable[[CanonicalChange], None]

_canonical_change_hooks: list[CanonicalChangeHook] = []


def register_canonical_change_hook(hook: CanonicalChangeHook) -> None:
    """Subscribe ``hook`` to eviction canonical changes (DEP-E-I7)."""
    _canonical_change_hooks.append(hook)


def clear_canonical_change_hooks() -> None:
    """Remove every canonical-change hook (test isolation)."""
    _canonical_change_hooks.clear()


def _emit_canonical_changes(changes: list[CanonicalChange]) -> int:
    """Call hooks for committed changes; returns the hook error count."""
    errors = 0
    for change in changes:
        for hook in _canonical_change_hooks:
            try:
                hook(change)
            except Exception:  # hooks must never break eviction
                errors += 1
    return errors


# --- P1 eviction (design §5.2 + D2 stage-2 procedure) -----------------------
# Per batch, in one transaction, in global lock order:
#   retention_state (2) -> candidate jobs SKIP LOCKED (3) -> survivor jobs
#   in affected clusters (3) -> clusters (4) -> occurrences (5) ->
#   change events (6) -> tombstone upsert (7) -> deletes in FK order.
# The three measured D2 ordering constraints are load-bearing:
#   1. promotions are materialized BEFORE demoting evicted canonicals
#      (the promotion join keys on the still-canonical evicted job);
#   2. evicted canonicals are demoted BEFORE promoting survivors
#      (job_one_canonical_per_cluster is an immediate unique index);
#   3. merged_into_job_id is cleared on evicted rows BEFORE deleting
#      fully-evicted clusters (the cluster FK SET NULL on member
#      cluster_id would violate merged_requires_cluster).
# change_event handling (Phase 1 flag, decided in W3): P2 unlinks
# occurrence_id because the job survives; P1 deletes the job, and
# change_event.job_id is RESTRICT NOT NULL, so unlinking cannot work.
# P1 therefore captures change_event_count/last_change_at into the
# tombstone and deletes the evicted jobs' change events. Evidence:
# test_change_event_unlink_insufficient_for_p1.

# Never-conflate query 6 (design §7.4): eviction candidate selection
# reads ``job`` only; tombstones are never candidates. The horizon
# predicate (closure older than the source-tiered horizon) is spelled
# out in both statements below rather than interpolated.
_EVICT_WINDOW_SQL = text(
    """
    SELECT id, closure_evidence_at
    FROM job
    WHERE status = 'closed'
      AND closure_evidence_at < CAST(:now_ref AS timestamptz)
          - (CASE WHEN origin_source_id = ANY(:approved)
                  THEN CAST(:h_appr AS integer) ELSE CAST(:h_unappr AS integer) END)
            * interval '1 day'
      AND (
        CAST(:cursor_at AS timestamptz) IS NULL
        OR (closure_evidence_at, id) > (CAST(:cursor_at AS timestamptz), CAST(:cursor_id AS uuid))
      )
    ORDER BY closure_evidence_at, id
    LIMIT :batch_size
    """
).bindparams(bindparam("approved", type_=ARRAY(PG_UUID(as_uuid=True))))

_LOCK_EVICT_JOBS_SQL = text(
    "SELECT id FROM job WHERE id IN :ids ORDER BY id FOR UPDATE SKIP LOCKED"
).bindparams(bindparam("ids", expanding=True))

_RECHECK_ELIGIBLE_SQL = text(
    """
    SELECT id, cluster_id, is_canonical
    FROM job
    WHERE id IN :ids AND status = 'closed'
      AND closure_evidence_at < CAST(:now_ref AS timestamptz)
          - (CASE WHEN origin_source_id = ANY(:approved)
                  THEN CAST(:h_appr AS integer) ELSE CAST(:h_unappr AS integer) END)
            * interval '1 day'
    """
).bindparams(
    bindparam("ids", expanding=True),
    bindparam("approved", type_=ARRAY(PG_UUID(as_uuid=True))),
)

_LOCK_CLUSTER_JOBS_SQL = text(
    "SELECT id FROM job WHERE cluster_id IN :cids ORDER BY id FOR UPDATE"
).bindparams(bindparam("cids", expanding=True))

_LOCK_CLUSTERS_SQL = text(
    "SELECT id, canonical_job_id FROM job_cluster WHERE id IN :cids ORDER BY id FOR UPDATE"
).bindparams(bindparam("cids", expanding=True))

_LOCK_EVICT_OCCURRENCES_SQL = text(
    "SELECT id FROM job_occurrence WHERE job_id IN :ids ORDER BY id FOR UPDATE"
).bindparams(bindparam("ids", expanding=True))

_LOCK_EVICT_CHANGE_EVENTS_SQL = text(
    "SELECT id FROM change_event WHERE job_id IN :ids ORDER BY id FOR UPDATE"
).bindparams(bindparam("ids", expanding=True))

# Constraint 1: materialize promotions while evicted canonicals are still
# canonical. Survivor order mirrors choose_canonical's measured D2
# approximation: live first, earliest first_seen, lowest id.
_PROMO_SQL = text(
    """
    SELECT DISTINCT ON (m.cluster_id)
        m.cluster_id AS cluster_id,
        m.id AS new_canonical_id,
        c.id AS old_canonical_id
    FROM job m
    JOIN job c ON c.cluster_id = m.cluster_id AND c.is_canonical
              AND c.id = ANY(:eligible)
    WHERE m.id <> ALL(:eligible)
    ORDER BY m.cluster_id, (m.live_occurrence_count > 0) DESC, m.first_seen_at, m.id
    """
).bindparams(bindparam("eligible", type_=ARRAY(PG_UUID(as_uuid=True))))

_DEMOTE_SQL = text(
    "UPDATE job SET is_canonical = false WHERE id IN :ids AND is_canonical"
).bindparams(bindparam("ids", expanding=True))

_PROMOTE_SQL = text(
    """
    UPDATE job
    SET is_canonical = (id = :new_id),
        merged_into_job_id = CASE WHEN id = :new_id THEN NULL ELSE :new_id END
    WHERE cluster_id = :cid AND id <> ALL(:eligible)
    """
).bindparams(bindparam("eligible", type_=ARRAY(PG_UUID(as_uuid=True))))

_CLUSTER_CANONICAL_SQL = text(
    "UPDATE job_cluster SET canonical_job_id = :new_id WHERE id = :cid"
)

_CLEAR_MERGED_SQL = text(
    "UPDATE job SET merged_into_job_id = NULL "
    "WHERE id IN :ids AND merged_into_job_id IS NOT NULL"
).bindparams(bindparam("ids", expanding=True))

_TOMBSTONE_UPSERT_SQL = text(
    """
    INSERT INTO job_tombstone (
        origin_source_id, origin_external_id, kind, state,
        content_hash, description_hash, cluster_id, was_canonical,
        closure_evidence_kind, closure_evidence_at, first_seen_at,
        change_event_count, last_change_at, expires_at
    )
    SELECT j.origin_source_id, j.origin_external_id, 'closed_evicted', 'active',
        j.content_hash, j.description_hash, j.cluster_id, w.was_canonical,
        j.closure_evidence_kind, j.closure_evidence_at, j.first_seen_at,
        (SELECT count(*) FROM change_event ce WHERE ce.job_id = j.id),
        (SELECT max(ce.detected_at) FROM change_event ce WHERE ce.job_id = j.id),
        GREATEST(
            j.closure_evidence_at + make_interval(years => CAST(:horizon_years AS integer)),
            CAST(:now_ref AS timestamptz) + interval '1 day'
        )
    FROM job j
    JOIN (SELECT unnest(CAST(:ids AS uuid[])) AS id,
                 unnest(CAST(:was AS boolean[])) AS was_canonical) w ON w.id = j.id
    ORDER BY j.origin_source_id, j.origin_external_id
    ON CONFLICT (origin_source_id, origin_external_id, kind) DO UPDATE SET
        state = 'active',
        content_hash = EXCLUDED.content_hash,
        description_hash = EXCLUDED.description_hash,
        cluster_id = EXCLUDED.cluster_id,
        was_canonical = EXCLUDED.was_canonical,
        closure_evidence_kind = EXCLUDED.closure_evidence_kind,
        closure_evidence_at = EXCLUDED.closure_evidence_at,
        first_seen_at = EXCLUDED.first_seen_at,
        change_event_count = EXCLUDED.change_event_count,
        last_change_at = EXCLUDED.last_change_at,
        admitted_job_id = NULL,
        admitted_at = NULL,
        expires_at = EXCLUDED.expires_at,
        shed_stage = 0,
        shed_at = NULL,
        updated_at = now()
    RETURNING origin_external_id
    """
).bindparams(bindparam("ids", type_=ARRAY(PG_UUID(as_uuid=True))))

_DELETE_CLUSTERS_SQL = text(
    """
    DELETE FROM job_cluster
    WHERE id IN :cids
      AND NOT EXISTS (
          SELECT 1 FROM job m
          WHERE m.cluster_id = job_cluster.id AND m.id <> ALL(:eligible)
      )
    RETURNING id
    """
).bindparams(
    bindparam("cids", expanding=True),
    bindparam("eligible", type_=ARRAY(PG_UUID(as_uuid=True))),
)

_DELETE_CHANGE_EVENTS_SQL = text(
    """
    DELETE FROM change_event
    WHERE job_id IN :ids
       OR occurrence_id IN (SELECT id FROM job_occurrence WHERE job_id IN :ids)
    RETURNING id
    """
).bindparams(bindparam("ids", expanding=True))

_DELETE_OCCURRENCES_SQL = text(
    "DELETE FROM job_occurrence WHERE job_id IN :ids RETURNING id"
).bindparams(bindparam("ids", expanding=True))

_DELETE_JOBS_SQL = text("DELETE FROM job WHERE id IN :ids RETURNING id").bindparams(
    bindparam("ids", expanding=True)
)

_CLAIM_SQL = text(
    """
    UPDATE retention_state
    SET run_id = :run_id, claim_token = :token, claimed_at = :now_ref,
        lease_until = CAST(:now_ref AS timestamptz)
            + make_interval(secs => CAST(:lease_s AS double precision)),
        cursor_at = NULL, cursor_id = NULL, batch_seq = 0,
        horizon_approved_days = :h_appr, horizon_unapproved_days = :h_unappr,
        run_started_at = :now_ref, updated_at = now()
    WHERE task_kind = 'p1_evict'
      AND (lease_until IS NULL OR lease_until <= CAST(:now_ref AS timestamptz))
    RETURNING batch_size, pause_ms, consecutive_clean, ewma_ms_per_row
    """
)

_STATE_LOCK_SQL = text(
    "SELECT claim_token FROM retention_state WHERE task_kind = 'p1_evict' FOR UPDATE"
)

_STATE_UPDATE_SQL = text(
    """
    UPDATE retention_state
    SET cursor_at = :cursor_at, cursor_id = :cursor_id,
        batch_size = :batch_size, pause_ms = :pause_ms,
        consecutive_clean = :consecutive_clean,
        ewma_ms_per_row = :ewma_ms_per_row, batch_seq = :batch_seq,
        lease_until = now() + make_interval(secs => CAST(:lease_s AS double precision)),
        updated_at = now()
    WHERE task_kind = 'p1_evict' AND claim_token = :token
    """
)

_RELEASE_SQL = text(
    """
    UPDATE retention_state
    SET run_id = NULL, claim_token = NULL, lease_until = NULL, updated_at = now()
    WHERE task_kind = 'p1_evict' AND claim_token = :token
    """
)

_BATCH_LOG_SQL = text(
    """
    INSERT INTO retention_batch_log (
        task_kind, run_id, batch_seq,
        cursor_before_at, cursor_before_id, cursor_after_at, cursor_after_id,
        batch_size_before, batch_size_after,
        rows_selected, rows_locked, skipped_locked, skipped_reopened,
        evicted, promotions, tombstones_written, clusters_deleted,
        duration_ms, lock_wait_ms, lock_timeouts, pause_ms,
        ewma_ms_per_row, est_bytes_reclaimed, dead_tuples_job
    ) VALUES (
        'p1_evict', :run_id, :batch_seq,
        :cb_at, :cb_id, :ca_at, :ca_id,
        :size_before, :size_after,
        :rows_selected, :rows_locked, :skipped_locked, :skipped_reopened,
        :evicted, :promotions, :tombstones_written, :clusters_deleted,
        :duration_ms, :lock_wait_ms, :lock_timeouts, :pause_ms,
        :ewma_ms_per_row, :est_bytes_reclaimed,
        (SELECT n_dead_tup FROM pg_stat_user_tables WHERE relname = 'job')
    )
    """
)


@dataclass
class EvictReport:
    """P1 eviction run report (telemetry shape per design §5.4)."""

    batches: list[dict[str, Any]] = field(default_factory=list)
    canonical_changes: list[CanonicalChange] = field(default_factory=list)
    elapsed_s: float = 0.0
    reschedule: bool = False
    scan_complete: bool = False
    blocked: bool = False
    blocked_reason: str | None = None
    hook_errors: int = 0
    cursor: Cursor | None = None
    controller_state: dict[str, Any] = field(default_factory=dict)

    @property
    def totals(self) -> dict[str, int]:
        keys = (
            "rows_selected",
            "rows_locked",
            "skipped_locked",
            "skipped_reopened",
            "evicted",
            "promotions",
            "tombstones_written",
            "clusters_deleted",
            "change_events_deleted",
            "lock_timeouts",
            "est_bytes_reclaimed",
        )
        totals = {key: sum(int(b[key]) for b in self.batches) for key in keys}
        totals["batches"] = len(self.batches)
        return totals


@dataclass(frozen=True)
class _BatchOutcome:
    scan_complete: bool
    cursor_after: Cursor | None
    changes: list[CanonicalChange]
    stats: dict[str, Any]


async def _evict_batch(
    session: AsyncSession,
    *,
    run_id: UUID,
    token: str,
    seq: int,
    cursor: Cursor | None,
    controller: BatchController,
    now_ref: datetime,
    approved: list[UUID],
    clock: Callable[[], float],
) -> _BatchOutcome:
    """Run one eviction batch transaction body (caller commits).

    Lock order: retention_state (2) -> jobs (3) -> clusters (4) ->
    occurrences (5) -> change events (6) -> tombstones (7). Eligibility
    is rechecked under lock; a concurrent reopen spares its job
    (``skipped_reopened``). ``duration_ms`` in the batch log is measured
    at log-write time (pre-commit); the run report carries the
    commit-inclusive duration.
    """
    batch_started = clock()
    held = (await session.execute(_STATE_LOCK_SQL)).scalar_one_or_none()
    if held != token:
        raise RuntimeError("p1_evict claim lost mid-run")
    size_before = controller.batch_size
    cursor_at, cursor_id = cursor if cursor is not None else (None, None)
    params = {
        "now_ref": now_ref,
        "approved": approved,
        "h_appr": CLOSED_HORIZON_APPROVED_DAYS,
        "h_unappr": CLOSED_HORIZON_UNAPPROVED_DAYS,
    }
    window = (
        await session.execute(
            _EVICT_WINDOW_SQL,
            {**params, "cursor_at": cursor_at, "cursor_id": cursor_id,
             "batch_size": size_before},
        )
    ).all()
    if not window:
        return _BatchOutcome(
            scan_complete=True, cursor_after=cursor, changes=[], stats={}
        )
    window_ids = [row.id for row in window]
    locked = set(
        (await session.execute(_LOCK_EVICT_JOBS_SQL, {"ids": window_ids})).scalars()
    )
    locked_ids = [job_id for job_id in window_ids if job_id in locked]
    eligible_rows: list[Any] = []
    if locked_ids:
        eligible_rows = list(
            (await session.execute(_RECHECK_ELIGIBLE_SQL, {**params, "ids": locked_ids})).all()
        )
    eligible = [row.id for row in eligible_rows]
    was_canonical = {row.id: bool(row.is_canonical) for row in eligible_rows}
    cluster_ids = sorted({row.cluster_id for row in eligible_rows if row.cluster_id})
    promo_cluster_ids = sorted(
        {row.cluster_id for row in eligible_rows if row.cluster_id and row.is_canonical}
    )
    old_canonical: dict[UUID, UUID] = {}
    if promo_cluster_ids:
        await session.execute(_LOCK_CLUSTER_JOBS_SQL, {"cids": promo_cluster_ids})
    if cluster_ids:
        for row in (
            await session.execute(_LOCK_CLUSTERS_SQL, {"cids": cluster_ids})
        ).all():
            old_canonical[row.id] = row.canonical_job_id
    promotions: list[CanonicalChange] = []
    promo_rows = (
        (await session.execute(_PROMO_SQL, {"eligible": eligible})).all()
        if promo_cluster_ids
        else []
    )
    if eligible:
        await session.execute(_LOCK_EVICT_OCCURRENCES_SQL, {"ids": eligible})
        await session.execute(_LOCK_EVICT_CHANGE_EVENTS_SQL, {"ids": eligible})
        # Constraint 2: demote before promoting (immediate unique index).
        await session.execute(_DEMOTE_SQL, {"ids": eligible})
        for promo in promo_rows:
            await session.execute(
                _PROMOTE_SQL,
                {"new_id": promo.new_canonical_id, "cid": promo.cluster_id,
                 "eligible": eligible},
            )
            await session.execute(
                _CLUSTER_CANONICAL_SQL,
                {"new_id": promo.new_canonical_id, "cid": promo.cluster_id},
            )
            promotions.append(
                CanonicalChange(
                    cluster_id=promo.cluster_id,
                    old_canonical_job_id=promo.old_canonical_id,
                    new_canonical_job_id=promo.new_canonical_id,
                    reason="eviction_promotion",
                )
            )
        # Constraint 3: clear merged_into before deleting clusters.
        await session.execute(_CLEAR_MERGED_SQL, {"ids": eligible})
        tombstones = list(
            (
                await session.execute(
                    _TOMBSTONE_UPSERT_SQL,
                    {
                        "ids": eligible,
                        "was": [was_canonical[job_id] for job_id in eligible],
                        "horizon_years": TOMBSTONE_HORIZON_YEARS,
                        "now_ref": now_ref,
                    },
                )
            ).scalars()
        )
        deleted_clusters = (
            list(
                (
                    await session.execute(
                        _DELETE_CLUSTERS_SQL,
                        {"cids": cluster_ids, "eligible": eligible},
                    )
                ).scalars()
            )
            if cluster_ids
            else []
        )
        changes = list(promotions)
        for cid in deleted_clusters:
            changes.append(
                CanonicalChange(
                    cluster_id=cid,
                    old_canonical_job_id=old_canonical.get(cid),
                    new_canonical_job_id=None,
                    reason="eviction_cluster_deleted",
                )
            )
        events_deleted = list(
            (await session.execute(_DELETE_CHANGE_EVENTS_SQL, {"ids": eligible})).scalars()
        )
        await session.execute(_DELETE_OCCURRENCES_SQL, {"ids": eligible})
        deleted_jobs = list(
            (await session.execute(_DELETE_JOBS_SQL, {"ids": eligible})).scalars()
        )
        if len(deleted_jobs) != len(eligible):
            raise RuntimeError(
                f"eviction delete mismatch: {len(deleted_jobs)} != {len(eligible)}"
            )
    else:
        tombstones, deleted_clusters, events_deleted, changes = [], [], [], []
    _, lock_wait_ms = await _lock_wait_sample(session)
    duration_ms = (clock() - batch_started) * 1000.0
    controller.observe(
        duration_ms=duration_ms,
        rows_selected=len(window),
        lock_wait_ms=float(lock_wait_ms),
    )
    last = window[-1]
    cursor_after: Cursor = (last.closure_evidence_at, last.id)
    stats: dict[str, Any] = {
        "batch_seq": seq,
        "cursor_before": cursor,
        "cursor_after": cursor_after,
        "batch_size_before": size_before,
        "batch_size_after": controller.batch_size,
        "rows_selected": len(window),
        "rows_locked": len(locked_ids),
        "skipped_locked": len(window) - len(locked_ids),
        "skipped_reopened": len(locked_ids) - len(eligible),
        "evicted": len(eligible),
        "promotions": len(promotions),
        "tombstones_written": len(tombstones),
        "clusters_deleted": len(deleted_clusters),
        "change_events_deleted": len(events_deleted),
        "duration_ms": round(duration_ms),
        "lock_wait_ms": int(lock_wait_ms),
        "lock_timeouts": 0,
        "pause_ms": controller.pause_ms,
        "ewma_ms_per_row": controller.ewma_ms_per_row,
        "est_bytes_reclaimed": len(eligible) * EST_EVICTED_JOB_BYTES,
        "timed_out": False,
    }
    cb_at, cb_id = cursor if cursor is not None else (None, None)
    await session.execute(
        _BATCH_LOG_SQL,
        {
            "run_id": run_id, "batch_seq": seq,
            "cb_at": cb_at, "cb_id": cb_id,
            "ca_at": cursor_after[0], "ca_id": cursor_after[1],
            "size_before": size_before, "size_after": controller.batch_size,
            "rows_selected": stats["rows_selected"],
            "rows_locked": stats["rows_locked"],
            "skipped_locked": stats["skipped_locked"],
            "skipped_reopened": stats["skipped_reopened"],
            "evicted": stats["evicted"], "promotions": stats["promotions"],
            "tombstones_written": stats["tombstones_written"],
            "clusters_deleted": stats["clusters_deleted"],
            "duration_ms": stats["duration_ms"],
            "lock_wait_ms": stats["lock_wait_ms"], "lock_timeouts": 0,
            "pause_ms": controller.pause_ms,
            "ewma_ms_per_row": controller.ewma_ms_per_row,
            "est_bytes_reclaimed": stats["est_bytes_reclaimed"],
        },
    )
    await session.execute(
        _STATE_UPDATE_SQL,
        {
            "cursor_at": cursor_after[0], "cursor_id": cursor_after[1],
            "batch_size": controller.batch_size, "pause_ms": controller.pause_ms,
            "consecutive_clean": controller.consecutive_clean,
            "ewma_ms_per_row": controller.ewma_ms_per_row,
            "batch_seq": seq, "lease_s": EVICT_LEASE_S, "token": token,
        },
    )
    return _BatchOutcome(
        scan_complete=False, cursor_after=cursor_after, changes=changes, stats=stats
    )


async def evict_closed_jobs(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    budget_s: float = DEFAULT_BUDGET_S,
    controller: BatchController | None = None,
    approved_source_ids: Collection[UUID] | None = None,
    now: datetime | None = None,
    lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
    statement_timeout_ms: int | None = None,
    max_batches: int | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> EvictReport:
    """Evict closed jobs past their horizon in adaptive batches (P1).

    Candidates are closed jobs whose ``closure_evidence_at`` is older
    than the source-tiered horizon (approved sources 90 days, others 30
    days, U-10a; approval from the publication policy, never
    ``source.enabled``), selected by keyset cursor in PostgreSQL. Each
    batch writes ``closed_evicted`` tombstones, promotes surviving
    cluster members, deletes fully-evicted clusters, change events,
    occurrences and jobs in FK order, and persists cursor + controller
    state + batch log atomically. Canonical-change hooks (DEP-E-I7)
    fire after each batch commits.

    The run claims the ``p1_evict`` retention state; when another run
    holds a live lease this returns ``blocked`` with reason
    ``claim_held`` and evicts nothing. The run ends when a sweep selects
    zero candidates (``scan_complete``) or when the budget stop rule /
    ``max_batches`` stops it (``reschedule=True``); either way the claim
    is released and a later run resumes with a fresh sweep.
    ``approved_source_ids`` overrides policy resolution (tests);
    ``now`` pins the horizon reference time (tests).
    """
    report = EvictReport()
    budget_ms = budget_s * 1000.0
    started = clock()
    now_ref = now if now is not None else datetime.now(UTC)
    run_id = uuid4()
    token = uuid4().hex

    if approved_source_ids is None:
        from jobindex.db.publication_recording import load_publication_policy
        from jobindex.db.search import resolve_approved_source_ids

        async with session_factory() as session:
            policy = await load_publication_policy(session)
            resolved = await resolve_approved_source_ids(session, policy)
            approved = [UUID(str(sid)) for sid in resolved]
    else:
        approved = list(approved_source_ids)

    async with session_factory() as session:
        claimed = (
            await session.execute(
                _CLAIM_SQL,
                {
                    "run_id": run_id, "token": token, "now_ref": now_ref,
                    "lease_s": EVICT_LEASE_S,
                    "h_appr": CLOSED_HORIZON_APPROVED_DAYS,
                    "h_unappr": CLOSED_HORIZON_UNAPPROVED_DAYS,
                },
            )
        ).first()
        await session.commit()
    if claimed is None:
        report.blocked = True
        report.blocked_reason = "claim_held"
        report.elapsed_s = clock() - started
        return report
    if controller is None:
        controller = BatchController(
            batch_size=int(claimed.batch_size),
            pause_ms=int(claimed.pause_ms),
            consecutive_clean=int(claimed.consecutive_clean),
            ewma_ms_per_row=claimed.ewma_ms_per_row,
        )

    cursor: Cursor | None = None
    seq = 0
    try:
        while True:
            if max_batches is not None and seq >= max_batches:
                report.reschedule = True
                break
            elapsed_ms = (clock() - started) * 1000.0
            if controller.should_stop(elapsed_ms=elapsed_ms, budget_ms=budget_ms):
                report.reschedule = True
                break
            seq += 1
            outcome: _BatchOutcome | None = None
            timed_out = False
            batch_started = clock()
            try:
                async with session_factory() as session:
                    remaining_ms = max(1, int(budget_ms - elapsed_ms))
                    stmt_ms = (
                        statement_timeout_ms
                        if statement_timeout_ms is not None
                        else remaining_ms
                    )
                    await session.execute(
                        text(f"SET LOCAL lock_timeout = {int(lock_timeout_ms)}")
                    )
                    await session.execute(
                        text(f"SET LOCAL statement_timeout = {int(stmt_ms)}")
                    )
                    await session.execute(
                        text(f"SET LOCAL deadlock_timeout = {int(lock_timeout_ms) + 3000}")
                    )
                    outcome = await _evict_batch(
                        session,
                        run_id=run_id,
                        token=token,
                        seq=seq,
                        cursor=cursor,
                        controller=controller,
                        now_ref=now_ref,
                        approved=approved,
                        clock=clock,
                    )
                    await session.commit()
            except DBAPIError as exc:
                if not _is_timeout(exc):
                    raise
                timed_out = True
                seq -= 1  # rolled back: the batch_seq is not consumed
            duration_ms = (clock() - batch_started) * 1000.0
            if timed_out:
                controller.observe(
                    duration_ms=duration_ms,
                    rows_selected=0,
                    lock_wait_ms=float(lock_timeout_ms),
                    timed_out=True,
                )
                report.batches.append(
                    {
                        "batch_seq": seq + 1,
                        "cursor_before": cursor,
                        "cursor_after": cursor,
                        "batch_size_before": controller.batch_size,
                        "batch_size_after": controller.batch_size,
                        "rows_selected": 0, "rows_locked": 0,
                        "skipped_locked": 0, "skipped_reopened": 0,
                        "evicted": 0, "promotions": 0, "tombstones_written": 0,
                        "clusters_deleted": 0, "change_events_deleted": 0,
                        "duration_ms": round(duration_ms),
                        "lock_wait_ms": int(lock_timeout_ms),
                        "lock_timeouts": 1,
                        "pause_ms": controller.pause_ms,
                        "ewma_ms_per_row": controller.ewma_ms_per_row,
                        "est_bytes_reclaimed": 0,
                        "timed_out": True,
                    }
                )
            elif outcome is not None and outcome.scan_complete:
                report.scan_complete = True
                break
            elif outcome is not None:
                cursor = outcome.cursor_after
                outcome.stats["duration_ms"] = round(duration_ms)
                report.batches.append(outcome.stats)
                report.canonical_changes.extend(outcome.changes)
                report.hook_errors += _emit_canonical_changes(outcome.changes)
            if max_batches is not None and seq >= max_batches:
                report.reschedule = True
                break
            await sleep(controller.pause_ms / 1000.0)
    finally:
        async with session_factory() as session:
            await session.execute(_RELEASE_SQL, {"token": token})
            await session.commit()

    report.elapsed_s = clock() - started
    report.cursor = cursor
    report.controller_state = controller.state()
    return report


# --- Tombstone lookup, repost rejoin, never-conflate queries (§7.4) ---------
# Every statement over ``job_tombstone`` names its kind predicate; a
# kind-less tombstone query is a defect (design §7.4). The nine queries:
#   1 repost rejoin lookup        -> _REJOIN_LOOKUP_SQL (closed_evicted)
#   2 admission-state lookup      -> _ADMISSION_STATE_LOOKUP_SQL (quota_deferred)
#   3 deferred reconsideration    -> _DEFERRED_QUEUE_SQL (quota_deferred)
#   4 expiry sweeps (per kind)    -> _EXPIRE_*_SQL (one statement per kind)
#   5 pressure accounting         -> _PRESSURE_COUNTS_SQL (per kind x state)
#                                    + _TOMBSTONE_TOTAL_BYTES_SQL (storage total)
#   6 eviction candidates         -> _EVICT_WINDOW_SQL (job only, above)
#   7 closure candidacy           -> job_closure_candidates view (jobs,
#                                    occurrences, fetch runs only; verified
#                                    by test, no tombstone statement here)
#   8 dedup cluster hint          -> apply_tombstone_repost (closed_evicted
#                                    hint only, applied at job creation
#                                    before dedup; content wins afterwards)
#   9 metrics                     -> _METRICS_SQL (per kind x state x shed)
# TOMBSTONE_QUERY_SQL + NEVER_CONFLATE_QUERIES make the set enumerable:
# the lint-style test asserts each named statement carries its kind
# predicate (or, for 5/9, groups by kind) and that query 6 never touches
# job_tombstone. Behavioural conflation negatives are T-S5-08.

_REJOIN_LOOKUP_SQL = text(
    """
    SELECT origin_external_id, cluster_id, first_seen_at, was_canonical,
           closure_evidence_at, shed_stage
    FROM job_tombstone
    WHERE origin_source_id = :sid
      AND origin_external_id IN :ids
      AND kind = 'closed_evicted'
      AND state = 'active'
    """
).bindparams(bindparam("ids", expanding=True))

_ADMISSION_STATE_LOOKUP_SQL = text(
    """
    SELECT origin_external_id, first_deferred_at, deferred_reason, seen_count
    FROM job_tombstone
    WHERE origin_source_id = :sid
      AND origin_external_id IN :ids
      AND kind = 'quota_deferred'
      AND state = 'active'
    """
).bindparams(bindparam("ids", expanding=True))

_DEFERRED_QUEUE_SQL = text(
    """
    SELECT origin_external_id, first_deferred_at, deferred_reason, seen_count
    FROM job_tombstone
    WHERE origin_source_id = :sid
      AND kind = 'quota_deferred'
      AND state = 'active'
    ORDER BY first_deferred_at, origin_external_id
    LIMIT :limit
    """
)

_EXPIRE_QUOTA_DEFERRED_SQL = text(
    """
    UPDATE job_tombstone
    SET state = 'expired', updated_at = now()
    WHERE kind = 'quota_deferred'
      AND state = 'active'
      AND expires_at <= CAST(:now_ref AS timestamptz)
    RETURNING origin_external_id
    """
)

_EXPIRE_CLOSED_EVICTED_SQL = text(
    """
    UPDATE job_tombstone
    SET state = 'expired', updated_at = now()
    WHERE kind = 'closed_evicted'
      AND state = 'active'
      AND expires_at <= CAST(:now_ref AS timestamptz)
    RETURNING origin_external_id
    """
)

# Queries 5/9 group by kind instead of filtering on one: counts are per
# kind x state by construction, and the only cross-kind number anywhere
# is the explicitly-labelled storage total below.
_PRESSURE_COUNTS_SQL = text(
    """
    SELECT kind, state, count(*) AS n
    FROM job_tombstone
    GROUP BY kind, state
    ORDER BY kind, state
    """
)

_TOMBSTONE_TOTAL_BYTES_SQL = text(
    "SELECT pg_total_relation_size('job_tombstone') AS total_bytes"
)

_METRICS_SQL = text(
    """
    SELECT kind, state, shed_stage, count(*) AS n
    FROM job_tombstone
    GROUP BY kind, state, shed_stage
    ORDER BY kind, state, shed_stage
    """
)

_CONSUME_CLOSED_EVICTED_SQL = text(
    """
    UPDATE job_tombstone
    SET state = 'admitted', admitted_job_id = :job_id,
        admitted_at = CAST(:now_ref AS timestamptz), updated_at = now()
    WHERE origin_source_id = :sid
      AND origin_external_id = :ext
      AND kind = 'closed_evicted'
      AND state = 'active'
    RETURNING cluster_id, first_seen_at
    """
)

_CONSUME_QUOTA_DEFERRED_SQL = text(
    """
    UPDATE job_tombstone
    SET state = 'admitted', admitted_job_id = :job_id,
        admitted_at = CAST(:now_ref AS timestamptz), updated_at = now()
    WHERE origin_source_id = :sid
      AND origin_external_id = :ext
      AND kind = 'quota_deferred'
      AND state = 'active'
    RETURNING origin_external_id
    """
)

_LOCK_REJOIN_CLUSTERS_SQL = text(
    "SELECT id, canonical_job_id FROM job_cluster WHERE id IN :cids ORDER BY id FOR UPDATE"
).bindparams(bindparam("cids", expanding=True))

# Enumerable registry for the never-conflate lint test: query name ->
# required kind predicate, or the documented grouping/storage exception.
NEVER_CONFLATE_QUERIES: tuple[tuple[str, str], ...] = (
    ("repost_rejoin_lookup", "closed_evicted"),
    ("admission_state_lookup", "quota_deferred"),
    ("deferred_reconsideration_queue", "quota_deferred"),
    ("expiry_sweep_quota_deferred", "quota_deferred"),
    ("expiry_sweep_closed_evicted", "closed_evicted"),
    ("pressure_accounting_counts", "group_by_kind"),
    ("pressure_accounting_total_bytes", "storage_total"),
    ("eviction_candidate_selection", "job_only"),
    ("metrics_by_kind_state_shed", "group_by_kind"),
)

TOMBSTONE_QUERY_SQL: dict[str, str] = {
    "repost_rejoin_lookup": str(_REJOIN_LOOKUP_SQL),
    "admission_state_lookup": str(_ADMISSION_STATE_LOOKUP_SQL),
    "deferred_reconsideration_queue": str(_DEFERRED_QUEUE_SQL),
    "expiry_sweep_quota_deferred": str(_EXPIRE_QUOTA_DEFERRED_SQL),
    "expiry_sweep_closed_evicted": str(_EXPIRE_CLOSED_EVICTED_SQL),
    "pressure_accounting_counts": str(_PRESSURE_COUNTS_SQL),
    "pressure_accounting_total_bytes": str(_TOMBSTONE_TOTAL_BYTES_SQL),
    "eviction_candidate_selection": str(_EVICT_WINDOW_SQL),
    "metrics_by_kind_state_shed": str(_METRICS_SQL),
}


@dataclass(frozen=True)
class ClosedEvictedHit:
    """Active ``closed_evicted`` tombstone fields used at repost."""

    cluster_id: UUID | None
    first_seen_at: datetime
    was_canonical: bool
    closure_evidence_at: datetime
    shed_stage: int


@dataclass(frozen=True)
class QuotaDeferredHit:
    """Active ``quota_deferred`` tombstone fields (reconsideration)."""

    first_deferred_at: datetime
    deferred_reason: str
    seen_count: int


@dataclass(frozen=True)
class TombstoneHit:
    """Both tombstone kinds for one unknown identity (never merged)."""

    external_id: str
    closed_evicted: ClosedEvictedHit | None = None
    quota_deferred: QuotaDeferredHit | None = None


async def lookup_tombstones(
    session: AsyncSession,
    *,
    source_id: UUID,
    external_ids: Collection[str],
) -> dict[str, TombstoneHit]:
    """Probe both tombstone kinds for unknown identities (queries 1+2).

    Two kind-predicated PK-index probes: ``closed_evicted`` for the
    repost-rejoin hint and ``quota_deferred`` for admission state. Only
    ``active`` rows hit: an admitted tombstone's job already exists (the
    identity is known, so this lookup is not reached for it), and an
    expired tombstone's history is spent. Callers run this after loading
    existing jobs (lock position 3) and before loading occurrences
    (position 5), so rejoin cluster locks land at position 4.
    """
    ids = list(dict.fromkeys(external_ids))
    if not ids:
        return {}
    closed: dict[str, ClosedEvictedHit] = {}
    for row in (
        await session.execute(_REJOIN_LOOKUP_SQL, {"sid": source_id, "ids": ids})
    ).all():
        closed[row.origin_external_id] = ClosedEvictedHit(
            cluster_id=row.cluster_id,
            first_seen_at=row.first_seen_at,
            was_canonical=bool(row.was_canonical),
            closure_evidence_at=row.closure_evidence_at,
            shed_stage=int(row.shed_stage),
        )
    deferred: dict[str, QuotaDeferredHit] = {}
    for row in (
        await session.execute(_ADMISSION_STATE_LOOKUP_SQL, {"sid": source_id, "ids": ids})
    ).all():
        deferred[row.origin_external_id] = QuotaDeferredHit(
            first_deferred_at=row.first_deferred_at,
            deferred_reason=row.deferred_reason,
            seen_count=int(row.seen_count),
        )
    return {
        ext: TombstoneHit(
            external_id=ext,
            closed_evicted=closed.get(ext),
            quota_deferred=deferred.get(ext),
        )
        for ext in ids
        if ext in closed or ext in deferred
    }


async def lock_rejoin_clusters(
    session: AsyncSession, hits: Mapping[str, TombstoneHit]
) -> dict[UUID, UUID]:
    """Lock surviving rejoin clusters (position 4); returns id -> canonical.

    Clusters named by ``closed_evicted`` hits that no longer exist are
    absent from the result: the repost then starts unclustered (shed
    stage 2 / fully-evicted cluster semantics, T-S5-06). Locks are taken
    ``ORDER BY id FOR UPDATE`` so the canonical read by
    ``apply_tombstone_repost`` cannot race an eviction promotion.
    """
    cids = sorted(
        {
            hit.closed_evicted.cluster_id
            for hit in hits.values()
            if hit.closed_evicted is not None and hit.closed_evicted.cluster_id is not None
        }
    )
    if not cids:
        return {}
    return {
        row.id: row.canonical_job_id
        for row in (await session.execute(_LOCK_REJOIN_CLUSTERS_SQL, {"cids": cids})).all()
    }


@dataclass(frozen=True)
class RepostOutcome:
    """What ``apply_tombstone_repost`` did for one reposted identity."""

    rejoined_cluster_id: UUID | None
    closed_consumed: bool
    deferred_consumed: bool


async def apply_tombstone_repost(
    session: AsyncSession,
    *,
    job: Job,
    hit: TombstoneHit,
    canonical_by_cluster: Mapping[UUID, UUID],
    now: datetime,
) -> RepostOutcome:
    """Apply a tombstone hit to a freshly created job (query 8).

    ``closed_evicted`` hit: fenced-consume the tombstone (active ->
    admitted, exactly once) and attach the job to its surviving cluster
    as a non-canonical merged member. The caller sets ``first_seen_at``
    from the hit at INSERT time (the ``job_first_seen_guard`` trigger
    forbids later UPDATEs). ``quota_deferred`` hit: fenced-consume it
    as admitted — Phase 2 has no admission gating yet, so creating the
    job is the admission; Phase 3 gates creation and reuses this
    consumption. A deferred hit never supplies a cluster hint
    (T-S5-02). Tombstone writes sit at lock position 7, after the
    caller's job/occurrence locks; cluster rows were locked at
    position 4 by ``lock_rejoin_clusters``.
    """
    rejoined: UUID | None = None
    closed_consumed = False
    deferred_consumed = False
    # no_autoflush: the caller's fresh Job is pending with fields not yet
    # populated; flushing it here would violate NOT NULL constraints.
    # The tombstone updates do not depend on the job row existing
    # (admitted_job_id deliberately has no FK).
    with session.no_autoflush:
        if hit.closed_evicted is not None:
            consumed = (
                await session.execute(
                    _CONSUME_CLOSED_EVICTED_SQL,
                    {
                        "sid": job.origin_source_id,
                        "ext": hit.external_id,
                        "job_id": job.id,
                        "now_ref": now,
                    },
                )
            ).first()
            if consumed is not None:
                closed_consumed = True
                cid = consumed.cluster_id
                if cid is not None and cid in canonical_by_cluster:
                    job.cluster_id = cid
                    job.is_canonical = False
                    job.merged_into_job_id = canonical_by_cluster[cid]
                    rejoined = cid
        if hit.quota_deferred is not None:
            consumed_deferred = (
                await session.execute(
                    _CONSUME_QUOTA_DEFERRED_SQL,
                    {
                        "sid": job.origin_source_id,
                        "ext": hit.external_id,
                        "job_id": job.id,
                        "now_ref": now,
                    },
                )
            ).first()
            deferred_consumed = consumed_deferred is not None
    return RepostOutcome(
        rejoined_cluster_id=rejoined,
        closed_consumed=closed_consumed,
        deferred_consumed=deferred_consumed,
    )


async def deferred_reconsideration_queue(
    session: AsyncSession, *, source_id: UUID, limit: int = 100
) -> list[tuple[str, QuotaDeferredHit]]:
    """Active deferred identities for a source, oldest first (query 3).

    Phase 3 admission consumes this order; Phase 2 exposes and tests it.
    """
    rows = (
        await session.execute(_DEFERRED_QUEUE_SQL, {"sid": source_id, "limit": limit})
    ).all()
    return [
        (
            row.origin_external_id,
            QuotaDeferredHit(
                first_deferred_at=row.first_deferred_at,
                deferred_reason=row.deferred_reason,
                seen_count=int(row.seen_count),
            ),
        )
        for row in rows
    ]


async def expire_tombstones(
    session: AsyncSession, *, kind: TombstoneKind, now: datetime
) -> int:
    """Expire active tombstones of one kind past their horizon (query 4).

    Separate statements per kind: expiring ``quota_deferred`` rows never
    touches a ``closed_evicted`` row for the same identity (T-S5-04).
    Returns the number expired. Caller owns the transaction.
    """
    sql = (
        _EXPIRE_QUOTA_DEFERRED_SQL
        if kind is TombstoneKind.QUOTA_DEFERRED
        else _EXPIRE_CLOSED_EVICTED_SQL
    )
    rows = list((await session.execute(sql, {"now_ref": now})).scalars())
    return len(rows)


async def tombstone_pressure(session: AsyncSession) -> dict[str, Any]:
    """Per-kind counts plus the labelled storage total (query 5).

    Counts are per kind x state; ``total_bytes`` is the one cross-kind
    number and is a storage total only, never a horizon input (S-2
    responses are W2's; this is the accounting read).
    """
    counts = {
        (row.kind, row.state): int(row.n)
        for row in (await session.execute(_PRESSURE_COUNTS_SQL)).all()
    }
    total_bytes = int((await session.execute(_TOMBSTONE_TOTAL_BYTES_SQL)).scalar_one())
    return {"counts": counts, "total_bytes": total_bytes}


async def tombstone_metrics(session: AsyncSession) -> list[dict[str, Any]]:
    """Tombstone counts per kind x state x shed stage (query 9)."""
    return [
        {
            "kind": row.kind,
            "state": row.state,
            "shed_stage": int(row.shed_stage),
            "count": int(row.n),
        }
        for row in (await session.execute(_METRICS_SQL)).all()
    ]
