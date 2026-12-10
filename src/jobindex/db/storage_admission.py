"""E-R08 lone-board storage admission contract (Track E owned).

Vendored verbatim from Track E's landed S-1 contract
(repo-ji02-storage src/jobindex/db/retention.py, E file 35 §53)
so Track B consumes E's reserve/revalidate/release functions
instead of duplicating reservation logic (B49 alignment).
At integration this module is replaced by E's retention.py;
do not diverge semantics here -- contract changes land in E.

Contract summary: storage_footprint_snapshot exposes
resident_bytes + outstanding_reservation_bytes
(reconciliation-absorbed, never double-counted) +
measured_at/epoch/drift; missing snapshot -> None
(fail-closed). Headrooms: 400 MiB hard, 340 MiB usable;
lone cap = usable headroom. reserve/revalidate/release are
atomic under the budget lock (merged-order position 1).
Lone staleness bound 120 s, drift tolerance 1 MiB.
Deferrals: storage_headroom / oversized_blocked (carries
supported_max_postings) / accounting_stale.
"""
from __future__ import annotations

import math
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import bindparam, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_MIB = 1024 * 1024
TOMBSTONE_SOFT_CAP_BYTES = 24 * _MIB
TOMBSTONE_HARD_CAP_BYTES = 40 * _MIB
EST_OCC_BYTES = 771

# Approved direction: 400 MiB hard budget, 340 MiB planning-usable (15%
# headroom). Gate A bands derive from accounted_bytes, never the raw cache.
# Band thresholds (T-S1 320 / T-S2 360 MiB) freeze only at Phase 4 G5
# trigger finalization, which the E-R06 skill guard blocks until the
# Track C M18 measurement lands.
BUDGET_HARD_BYTES = 400 * _MIB
BUDGET_USABLE_BYTES = 340 * _MIB
GATE_A_THROTTLE_BYTES = 320 * _MIB  # <=320 normal; 320-340 throttle
GATE_A_RESTRICT_BYTES = 340 * _MIB  # 340-360 restrict (hot tier only)
GATE_A_PAUSE_BYTES = 360 * _MIB  # >360 pause new-job admissions

# Admission byte estimates. EST_JOB_ROW_BYTES is estimated arithmetic on
# measured marginals (3,259.7 B/job slope - 1.600 x 771 B/occurrence);
# re-derive when production row widths are measured (drift review).
# EST_TOMBSTONE_*_BYTES are measured (Phase 2 W1, disposable PG16,
# 10,000 representative rows per kind on the S-5 schema: closed_evicted
# 384.2 B/row all-in, quota_deferred 599.7 B/row all-in; supersedes the
# D2 287 B/row old-shape measurement and the 350 B/row planning estimate.
# Representative synthetic rows: 16-char external ids, 32 B hashes, small
# quota_snapshot jsonb; production widths may differ).
# EST_CHANGE_EVENT_BYTES is measured (Phase 4 E-R01 proof, disposable
# PG16 real ingestion path: field-change events 415.7 B/event,
# status-only events 286.7 B/event; Phase 3 bulk slope 290.816
# B/posting). EVENTS_PER_UPDATE is measured (E-R01 churn wave: 2.0
# events per content-changing update; 1.0 status event per new
# posting). Re-derive both if ingestion event emission changes.
# SAFETY_FACTOR covers production row-width understatement.
# Deferred postings are charged EST_TOMBSTONE_DEFERRED_BYTES so deferral
# is budget-visible. EST_TOMBSTONE_DEFERRED_BYTES is measured
# (Decision-4 E-R01 residual re-verification, disposable PG16 real
# ingestion path, n=3,000 reserve-written deferred rows: 936.0 B/row
# pg_column_size, quota_snapshot 702 B avg; physical 1,119.6 B/row
# pg_total_relation_size delta incl. indexes). It supersedes the
# 600 B Phase 2 small-snapshot synthetic basis, whose factored charge
# (930 B) understated measured physical growth by ~17% (E-R02
# safeguard 7). Re-derive if the quota_snapshot shape changes.
EST_JOB_ROW_BYTES = 2026
EST_TOMBSTONE_CLOSED_EVICTED_BYTES = 384
EST_TOMBSTONE_DEFERRED_BYTES = 936
EST_CHANGE_EVENT_BYTES = 416
EVENTS_PER_UPDATE = 2
# Phase 3 calibration (disposable PG16, evidence phase3/calibration.json):
# realized relation slope 4,857.856 B/posting at 2k-4k scale (job
# 3,964.928 + occurrence 602.112 + change_event 290.816), batch-1 slope
# 4,927.488 B/posting; Phase 0 at-scale marginal is 3,400.0 B/job
# as-generated. Phase 4 E-R01 correction: the Phase 3 marginal
# (2,026 + 771) * 1.55 + 256 = 4,592 B/posting under-covered both
# measured slopes because change_event growth had no explicit term.
# The estimate now charges EST_CHANGE_EVENT_BYTES per change event
# (1 per new posting, EVENTS_PER_UPDATE per update): current-schema
# marginal ceil((2,026 + 771 + 416) * 1.55) + 256 = 5,237 B/posting
# covers the batch-1 bulk slope with ~6.3% headroom and the E-R01
# real-path slope (3,911.7 B/posting joec at 500-1,700 scale) with
# ~34% headroom. Update churn measured 1,849.344 B/update before
# VACUUM (dead tuples, transient: plain VACUUM makes the space
# reusable and reconciliation absorbs the physical size); the 256 B
# allowance plus the change-event term cover permanent update growth,
# not the transient dead-space peak. Re-derive SAFETY_FACTOR /
# CHURN_ALLOWANCE_BYTES on drift review (>8 MiB or >2%) or when
# production widths are measured.
SAFETY_FACTOR = 1.55
CHURN_ALLOWANCE_BYTES = 256

# Gate C merged lock order (joint review PASS WITH CHANGES,
# 15-gatec-joint-review.md SHA 6141d455…; implementation sequenced
# after Gates A-B, Phase 4): storage_budget_state -> retention_state
# -> rate_domain (key order) -> rate_reservation -> job -> job_cluster
# -> job_occurrence -> change_event -> job_tombstone ->
# storage_admission_reservation. Phase 3 paths already respect the
# storage subsequence (budget 1, retention 2, jobs 3, clusters 4,
# occurrences 5, change events 6, tombstones 7, reservations 8);
# Track B rate tables slot between retention_state and job. Gate C
# rules carried into Phase 4: storage fail-closed defers new postings
# (accounting_stale) while updates/closures persist and the rate slot
# is not refunded; dispatch is not proof of claim validity at persist
# (M28 unlocked revalidation) so the fenced true-up stays; claim-time
# storage reads are advisory-only; rate tables join the reconciliation
# decomposition; the cross-system deadlock test folds into the
# combined T-S1-10/T-S3-07 test and must pass before Gate C ships.
MERGED_LOCK_ORDER = (
    "storage_budget_state",
    "retention_state",
    "rate_domain",
    "rate_reservation",
    # Persist-time claim fence (E-R05, Phase 4 G2/G3): the persist
    # transaction share-locks its serverless_task_queue row here,
    # after rate tables and before job locks, so a claim steal either
    # commits before validation (detected, persist aborts) or waits
    # for the persist commit (the new owner then takes the update
    # path). Queue-row lockers (claim/reclaim/heartbeat) never take
    # job locks, so this position introduces no cycle.
    "serverless_task_queue",
    "job",
    "job_cluster",
    "job_occurrence",
    "change_event",
    "job_tombstone",
    "storage_admission_reservation",
)
# Skill storage reserve (E-R06). SKILL_BYTES_PER_JOB is the measured
# slot: 0 means unmeasured and must never feed a capacity or trigger
# claim directly. Track C S11+VA final measurement (2026-12-09,
# disposable PG16.16+PG17.12; supersedes the S11 pre-VA set):
# fixed 0.625 MiB @2 epochs / 0.6328 MiB coexistence (PASS vs
# D-2 8 MiB, 12.8x margin); VA delta-varint s(1)=159.42/159.25
# B/job at 5.911 skills/job and 188.25/188.42 B/job at W1 density
# 8.494 (PASS both vs 200; crossing ~9.3 skills/job, linear fit).
# Planning allowances below charge the conservative measured W1
# VA figure (189 B/job = ceil of 188.42) so jobs admitted today
# reserve skill rows at the densest measured corpus; fixed
# planning uses the measured figures. SKILL_MEASURED stays False
# and the E-R06 guard stays armed: Gate 5 realized-density
# measurement on the admitted corpus is the final authority for
# the marginal ceiling before any trigger freeze.
# D-2 Option A ceilings (accepted by Uzair 2026-12-08 02:15 IST)
# remain binding and unchanged: <=200 B/job and <=8 MiB fixed.
SKILL_BYTES_PER_JOB = 0
SKILL_MEASURED = False
SKILL_PLANNING_BYTES_PER_JOB = 189
# E-R01 correction #2 (VA re-proof, 2026-12-09): measured transient
# dead-tuple bytes of one VA skill-population write pair (occurrence
# evidence UPDATE + job union UPDATE) per new posting, beyond the
# retained skill bytes already charged. Measured raw population
# cost 2,593 B/job (PG17, W1 density, n=2,000; retained 189 charged
# separately) -> transient 2,404 B/job. Charged post-multiplier
# (physical transient bytes; the safety factor covers retained
# slope variance). Re-derive at Gate 5 / E-R10 integrated run.
SKILL_TRANSIENT_BYTES_PER_JOB = 2404
SKILL_PLANNING_FIXED_BYTES_CENTRAL = int(0.625 * _MIB)
SKILL_PLANNING_FIXED_BYTES_COEXISTENCE = int(0.633 * _MIB)
SKILL_D2_PER_JOB_CEILING_BYTES = 200
SKILL_D2_FIXED_CEILING_BYTES = 8 * _MIB

# Reservation lifecycle (estimated calibration gates, Phase 3 re-derives):
# TTL must exceed max observed persist duration by >=3x; admission fails
# closed (defers, never admits) when accounting is stale beyond
# ACCOUNTING_STALE_AFTER_S or the reserved counter disagrees with the
# ledger sum by more than LEDGER_DRIFT_TOLERANCE_BYTES.
# Phase 3 calibration: persist durations (reserve->true-up) measured
# 0.41s/1.28s/8.10s/104.6s for listings of 10/100/1,000/5,000 postings
# locally; hosted persist segments are bounded by the 30s function
# ceiling + deadline reserve. TTL 300s is ~3x the largest local segment
# and 10x the hosted ceiling.
RESERVATION_TTL_S = 300
RECONCILE_CADENCE_S = 300
ACCOUNTING_STALE_AFTER_S = 900
LEDGER_DRIFT_TOLERANCE_BYTES = 1 * _MIB
# E-R08 storage-aware lone-board admission (Option (a), Uzair
# 2026-12-09 22:07 IST; B48 contract alignment). Staleness bounds,
# stated explicitly so B's read contract and E's provider agree:
# general S-1 admission fails closed when accounting is stale
# beyond ACCOUNTING_STALE_AFTER_S (900 s) or the reserved counter
# drifts from the ledger by more than LEDGER_DRIFT_TOLERANCE_BYTES
# (1 MiB). The lone-board exception path uses the stricter
# LONE_SNAPSHOT_STALE_AFTER_S (120 s, provisional B48 bound): a
# lone board may only be admitted against a snapshot at most 120 s
# old, because its single transient can consume tens of MiB.
LONE_SNAPSHOT_STALE_AFTER_S = 120
# B37 staging envelope (B-owned, measured disposable PG16): at most
# 3 concurrently admitted staged boards and at most 30 MiB of
# effective staging charges. E mirrors the charge formula only to
# project a candidate board's peak for the lone-board contract;
# B remains the formula's owner and re-derives it. Charge =
# max(postings x 700 B, logical x 1.40) x 1.47 drain factor
# (B30 physicals: 6.898 MiB peak @10k, physical/logical 1.40x;
# B43 lone peaks: 100k charge 98.234 MiB). Re-derive if B's
# measured charge basis changes.
STAGING_ENVELOPE_CHARGE_BYTES = 30 * _MIB
STAGING_BYTES_PER_POSTING = 700
STAGING_PHYSICAL_FACTOR = 1.40
STAGING_DRAIN_FACTOR = 1.47
DRIFT_WARN_BYTES = 2 * _MIB  # <=2 MiB silent reset; 2-8 MiB warning
DRIFT_REVIEW_BYTES = 8 * _MIB  # >8 MiB or >2%: retention review + recalibration
# Drift thresholds kept at Phase 3 calibration (injected drift detected
# at 0.0% error, evidence phase3/calibration_drift.json); re-derive if
# production drift distribution differs. Admission timeouts are
# estimated fail-closed bounds (design S-1: timeout defers, never
# admits); re-derive from hosted lock-wait measurements.
ADMISSION_LOCK_TIMEOUT_MS = 2000
ADMISSION_STATEMENT_TIMEOUT_MS = 5000

# PERF-2026-12-10-13: deadlock_detected (40P01) joins the timeout
# class — with the server-default deadlock_timeout below the
# admission lock_timeout, a true lock cycle aborts as 40P01 instead
# of 55P03; both are transient contention and defer identically.
_TIMEOUT_SQLSTATES = frozenset(
    {"55P03", "57014", "40P01"}
)  # lock_not_available, query_canceled, deadlock_detected


def _is_timeout(exc: DBAPIError) -> bool:
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate in _TIMEOUT_SQLSTATES:
        return True
    return type(orig).__name__ in {
        "LockNotAvailableError",
        "QueryCanceledError",
        "DeadlockDetectedError",
    }


class AdmissionConfig:
    """S-1/S-2 calibration constants (defaults = module constants).

    Admission-estimate defaults remain calibration gates until Phase
    3/4 measurement freezes them. The tombstone caps are FROZEN by
    U-6 Option A (Uzair, 2026-12-08 14:58 IST): soft 24 MiB / hard
    40 MiB, 3-year horizon until explicit policy decision, Option D
    field-shedding authorized. Cap fields remain overridable only so
    tests/calibration can exercise bands at small scales; an override
    does not change the production freeze.
    """

    usable_bytes: int = BUDGET_USABLE_BYTES
    restrict_ceiling_bytes: int = GATE_A_PAUSE_BYTES
    source_quota_bytes_override: int | None = None
    tombstone_soft_cap_bytes: int = TOMBSTONE_SOFT_CAP_BYTES
    tombstone_hard_cap_bytes: int = TOMBSTONE_HARD_CAP_BYTES
    # E-R02 deferred sub-budget: cap on estimated total tombstone
    # bytes at which a NEW quota_deferred row may still be recorded.
    # None derives the frozen hard cap. Beyond the cap, denied
    # identities that hold no active deferred row are accounted as
    # explicit overflow (counted + surfaced, recoverable on
    # re-presentation) instead of writing unbounded rows; refreshes
    # of recorded rows always succeed. Overrides exist for tests.
    deferred_record_cap_bytes: int | None = None
    reservation_ttl_s: int = RESERVATION_TTL_S
    accounting_stale_after_s: int = ACCOUNTING_STALE_AFTER_S
    ledger_drift_tolerance_bytes: int = LEDGER_DRIFT_TOLERANCE_BYTES
    # E-R08 lone-board path (Option (a)): stricter snapshot
    # staleness bound than general admission, the B37 normal
    # staging envelope charge, and the 400 MiB hard budget the
    # lone exception must never bypass. The binding lone cap is
    # remaining headroom to usable_bytes (340 MiB); the hard
    # budget is the outer safety contract (B48 headroom formula).
    lone_snapshot_stale_after_s: int = LONE_SNAPSHOT_STALE_AFTER_S
    staging_envelope_charge_bytes: int = STAGING_ENVELOPE_CHARGE_BYTES
    hard_budget_bytes: int = BUDGET_HARD_BYTES
    safety_factor: float = SAFETY_FACTOR
    churn_allowance_bytes: int = CHURN_ALLOWANCE_BYTES
    job_row_bytes: int = EST_JOB_ROW_BYTES
    occurrence_bytes: int = EST_OCC_BYTES
    deferred_tombstone_bytes: int = EST_TOMBSTONE_DEFERRED_BYTES
    change_event_bytes: int = EST_CHANGE_EVENT_BYTES
    events_per_update: int = EVENTS_PER_UPDATE
    skill_bytes_per_job: int = SKILL_BYTES_PER_JOB
    skill_fixed_bytes: int = 0
    skill_measured: bool = SKILL_MEASURED
    skill_planning_bytes_per_job: int = SKILL_PLANNING_BYTES_PER_JOB
    skill_transient_bytes_per_job: int = SKILL_TRANSIENT_BYTES_PER_JOB

    @property
    def effective_skill_bytes_per_job(self) -> int:
        """Skill bytes charged by capacity paths (E-R06).

        The measured value binds only once M18 has measured it;
        until then the conservative planning allowance binds, so an
        unmeasured zero can never understate capacity.
        """
        if self.skill_measured and self.skill_bytes_per_job > 0:
            return self.skill_bytes_per_job
        return self.skill_planning_bytes_per_job

    def __post_init__(self) -> None:
        if self.tombstone_soft_cap_bytes <= 0:
            raise ValueError("tombstone soft cap must be positive")
        if self.tombstone_hard_cap_bytes < self.tombstone_soft_cap_bytes:
            raise ValueError("tombstone hard cap must be >= soft cap")
        if self.deferred_record_cap_bytes is not None and self.deferred_record_cap_bytes <= 0:
            raise ValueError("deferred record cap must be positive")
        if self.reservation_ttl_s <= 0 or self.accounting_stale_after_s <= 0:
            raise ValueError("reservation TTL / stale bound must be positive")
        if self.lone_snapshot_stale_after_s <= 0:
            raise ValueError("lone snapshot stale bound must be positive")
        if self.staging_envelope_charge_bytes <= 0:
            raise ValueError("staging envelope charge must be positive")
        if self.hard_budget_bytes < self.usable_bytes:
            raise ValueError("hard budget must be >= usable bytes")
        if self.usable_bytes <= 0 or self.restrict_ceiling_bytes < self.usable_bytes:
            raise ValueError("budget ceilings must be positive and ordered")
        if self.skill_measured and self.skill_bytes_per_job <= 0:
            raise ValueError(
                "skill_measured requires a positive measured skill_bytes_per_job "
                "(E-R06: unmeasured zero cannot support capacity claims)"
            )
        if self.skill_planning_bytes_per_job <= 0:
            raise ValueError("skill planning allowance must be positive (E-R06)")


@dataclass(frozen=True)
class AdmissionContext:
    """Caller-supplied admission wiring for one persist invocation."""

    session_factory: async_sessionmaker[AsyncSession]
    worker_id: str
    claim_token: str | None = None
    # Queue task owning this claim; with claim_token it enables
    # persist-time claim validation (E-R05). None keeps the legacy
    # unfenced path for direct callers/tests without a queue claim.
    task_id: int | None = None
    config: AdmissionConfig = field(default_factory=AdmissionConfig)
    # Publication-approved source ids for S-2 tightening; None resolves
    # from the publication policy at reserve time.
    approved_source_ids: Collection[UUID] | None = None
    # True only when the fetch_run row is already committed and visible
    # to the reserve transaction (worker path); otherwise the
    # reservation records fetch_run_id=NULL (audit-only FK).
    fetch_run_committed: bool = False


def admission_session_factory(
    session: AsyncSession,
) -> async_sessionmaker[AsyncSession]:
    """Factory for admission micro-transactions bound like ``session``.

    Production binds are engines (own connections). Under
    savepoint-isolated test sessions the bind is a connection already
    in an outer transaction; ``create_savepoint`` keeps admission
    commit/rollback scoped to a savepoint instead of deassociating
    or rolling back the caller's outer transaction.
    """
    from sqlalchemy.ext.asyncio import AsyncConnection

    if isinstance(session.bind, AsyncConnection):
        return async_sessionmaker(
            bind=session.bind,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
    return async_sessionmaker(bind=session.bind, expire_on_commit=False)


_BUDGET_LOCK_SQL = text(
    "SELECT epoch, measured_db_bytes, measured_at, relation_bytes, reserved_bytes "
    "FROM storage_budget_state WHERE id = 1 FOR UPDATE"
)
_BUDGET_READ_SQL = text(
    "SELECT epoch, measured_db_bytes, measured_at, relation_bytes, reserved_bytes, "
    "drift_bytes, drift_at FROM storage_budget_state WHERE id = 1"
)
_SWEEP_EXPIRED_RESERVATIONS_SQL = text(
    """
    UPDATE storage_admission_reservation
    SET state = 'expired', released_at = CAST(:now_ref AS timestamptz)
    WHERE state = 'active' AND expires_at <= CAST(:now_ref AS timestamptz)
    RETURNING est_bytes
    """
)
# Expected reserved counter: active estimates plus committed rows at
# their applied value (actual once the delta micro-transaction ran,
# estimate until then). Reconciled rows are absorbed into the measured
# size and excluded.
_LEDGER_EXPECTED_SQL = text(
    """
    SELECT coalesce(sum(CASE
        WHEN state = 'active' THEN est_bytes
        WHEN delta_applied_at IS NOT NULL THEN actual_bytes
        ELSE est_bytes END), 0)
    FROM storage_admission_reservation
    WHERE epoch = :epoch AND state IN ('active', 'committed')
    """
)
# Source in-flight bytes count ACTIVE reservations only: committed
# reservations' bytes are already represented in the source's retained
# job/occurrence/deferred counts, so counting them again would
# double-charge the quota. The global ledger expected sum keeps
# committed rows until reconciliation absorbs them into measured size.
_SOURCE_INFLIGHT_SQL = text(
    """
    SELECT coalesce(sum(CASE
        WHEN state = 'active' THEN est_bytes
        WHEN delta_applied_at IS NOT NULL THEN actual_bytes
        ELSE est_bytes END), 0)
    FROM storage_admission_reservation
    WHERE epoch = :epoch AND source_id = :sid AND state = 'active'
    """
)
_PROBE_JOBS_SQL = text(
    "SELECT origin_external_id FROM job "
    "WHERE origin_source_id = :sid AND origin_external_id IN :ids"
).bindparams(bindparam("ids", expanding=True))
_PROBE_OCCURRENCES_SQL = text(
    "SELECT external_id FROM job_occurrence "
    "WHERE source_id = :sid AND external_id IN :ids"
).bindparams(bindparam("ids", expanding=True))
_PROBE_DEFERRED_SQL = text(
    """
    SELECT origin_external_id, first_deferred_at FROM job_tombstone
    WHERE origin_source_id = :sid AND origin_external_id IN :ids
      AND kind = 'quota_deferred' AND state = 'active'
    """
).bindparams(bindparam("ids", expanding=True))
_SOURCE_ROW_SQL = text(
    "SELECT refresh_tier, tenant_status FROM source WHERE id = :sid"
)
_SOURCE_COUNTS_SQL = text(
    """
    SELECT
      (SELECT count(*) FROM job WHERE origin_source_id = :sid) AS jobs,
      (SELECT count(*) FROM job_occurrence WHERE source_id = :sid) AS occurrences,
      (SELECT count(*) FROM job_tombstone
        WHERE origin_source_id = :sid
          AND kind = 'quota_deferred' AND state = 'active') AS active_deferred
    """
)
_VALIDATED_WEIGHTED_SQL = text(
    "SELECT refresh_tier, count(*) AS n FROM source "
    "WHERE tenant_status = 'validated' GROUP BY refresh_tier"
)
# E-R02 record-cap probe (never-conflate query 5 family: counts are
# per kind, never summed across kinds in SQL; the Python charge
# arithmetic is the explicitly labelled storage estimate). One
# statement = one snapshot, so a persist committing mid-probe is
# counted exactly once: either its rows are visible, or its
# reservation is still active and counted as in-flight.
_TOMBSTONE_RECORD_CAP_SQL = text(
    """
    SELECT
      (SELECT count(*) FROM job_tombstone WHERE kind = 'closed_evicted')
        AS closed_rows,
      (SELECT count(*) FROM job_tombstone WHERE kind = 'quota_deferred')
        AS deferred_rows,
      (SELECT coalesce(sum(est_deferred), 0)
         FROM storage_admission_reservation
        WHERE epoch = :epoch AND state = 'active') AS inflight_deferred
    """
)
_INSERT_RESERVATION_SQL = text(
    """
    INSERT INTO storage_admission_reservation (
        source_id, fetch_run_id, worker_id, claim_token, state, epoch,
        est_new_jobs, est_new_occurrences, est_deferred, est_bytes,
        created_at, expires_at
    ) VALUES (
        :sid, :run_id, :worker_id, :claim_token, 'active', :epoch,
        :est_jobs, :est_occ, :est_deferred, :est_bytes,
        CAST(:now_ref AS timestamptz),
        CAST(:now_ref AS timestamptz) + make_interval(secs => CAST(:ttl_s AS double precision))
    )
    RETURNING id
    """
)
_ADJUST_RESERVED_SQL = text(
    "UPDATE storage_budget_state "
    "SET reserved_bytes = reserved_bytes + :delta, updated_at = now() WHERE id = 1"
)
_TRUE_UP_SQL = text(
    """
    UPDATE storage_admission_reservation
    SET state = 'committed', committed_at = CAST(:now_ref AS timestamptz),
        actual_new_jobs = :actual_jobs, actual_new_occurrences = :actual_occ,
        actual_bytes = :actual_bytes
    WHERE id = :rid AND state = 'active'
      AND claim_token IS NOT DISTINCT FROM CAST(:claim_token AS text)
    RETURNING id
    """
)
_LOCK_RESERVATION_SQL = text(
    "SELECT state, est_bytes, actual_bytes, delta_applied_at, claim_token "
    "FROM storage_admission_reservation WHERE id = :rid FOR UPDATE"
)
_APPLY_DELTA_SQL = text(
    """
    UPDATE storage_admission_reservation
    SET delta_applied_at = CAST(:now_ref AS timestamptz)
    WHERE id = :rid AND state = 'committed' AND delta_applied_at IS NULL
      AND claim_token IS NOT DISTINCT FROM CAST(:claim_token AS text)
    RETURNING id
    """
)
_RELEASE_RESERVATION_SQL = text(
    """
    UPDATE storage_admission_reservation
    SET state = 'released', released_at = CAST(:now_ref AS timestamptz)
    WHERE id = :rid AND state = 'active'
      AND claim_token IS NOT DISTINCT FROM CAST(:claim_token AS text)
    RETURNING id
    """
)


class LoneDeferralReason(StrEnum):
    """E-R08 lone-board deferral reasons (B48 contract names)."""

    STORAGE_HEADROOM = "storage_headroom"
    OVERSIZED_BLOCKED = "oversized_blocked"
    ACCOUNTING_STALE = "accounting_stale"
    CONCURRENCY_DEFERRED = "concurrency_deferred"


def staging_projected_peak_bytes(
    postings: int, *, logical_bytes: int | None = None
) -> int:
    """Projected staging peak charge for one board (B37 formula).

    Mirrors B's measured charge: max(postings x 700 B, logical x
    1.40) x 1.47 drain factor. B owns the formula; E uses it only
    to price a candidate board against storage headroom.
    """
    if postings < 0:
        raise ValueError("postings must be nonnegative")
    base = postings * STAGING_BYTES_PER_POSTING
    if logical_bytes is not None:
        base = max(base, math.ceil(logical_bytes * STAGING_PHYSICAL_FACTOR))
    return math.ceil(base * STAGING_DRAIN_FACTOR)


@dataclass(frozen=True)
class StorageFootprintSnapshot:
    """B48 footprint interface over the S-1 accounting singleton.

    resident_bytes is the measured database size at the current
    epoch start (storage_budget_state.measured_db_bytes);
    outstanding_reservation_bytes is the ledger sum of charges
    not yet absorbed into the measured size (active unexpired
    reservations at estimate, committed reservations at their
    applied value) -- the two never double-count: reconciliation
    absorbs committed bytes into resident and excludes them from
    outstanding. measured_at is the epoch measurement time.
    """

    resident_bytes: int
    outstanding_reservation_bytes: int
    measured_at: datetime
    epoch: int
    counter_drift_bytes: int
    reliable: bool

    @property
    def accounted_bytes(self) -> int:
        return self.resident_bytes + self.outstanding_reservation_bytes

    def hard_headroom_bytes(self, config: AdmissionConfig) -> int:
        """B48 headroom basis: 400 MiB hard budget minus accounted."""
        return config.hard_budget_bytes - self.accounted_bytes

    def usable_headroom_bytes(self, config: AdmissionConfig) -> int:
        """Binding E cap basis: 340 MiB usable minus accounted."""
        return config.usable_bytes - self.accounted_bytes

    def age_s(self, now: datetime) -> float:
        return (now - self.measured_at).total_seconds()

    def stale_for_lone(self, now: datetime, config: AdmissionConfig) -> bool:
        return self.age_s(now) > config.lone_snapshot_stale_after_s

    def stale_general(self, now: datetime, config: AdmissionConfig) -> bool:
        return self.age_s(now) > config.accounting_stale_after_s


# Outstanding charges for the footprint: active reservations count
# only while unexpired (an expired reservation's bytes are
# reclaimable and the reserve path sweeps them); committed rows
# count until reconciliation absorbs them into the measured size.
_OUTSTANDING_SQL = text(
    """
    SELECT coalesce(sum(CASE
        WHEN state = 'active' THEN est_bytes
        WHEN delta_applied_at IS NOT NULL THEN actual_bytes
        ELSE est_bytes END), 0)
    FROM storage_admission_reservation
    WHERE epoch = :epoch AND (
        (state = 'active' AND expires_at > CAST(:now_ref AS timestamptz))
        OR state = 'committed')
    """
)


async def _footprint_from_budget(
    session: AsyncSession,
    budget: Any,
    *,
    config: AdmissionConfig,
    now_ref: datetime,
    reserved_override: int | None = None,
) -> StorageFootprintSnapshot:
    epoch = int(budget.epoch)
    outstanding = int(
        (
            await session.execute(
                _OUTSTANDING_SQL, {"epoch": epoch, "now_ref": now_ref}
            )
        ).scalar_one()
    )
    ledger_expected = int(
        (await session.execute(_LEDGER_EXPECTED_SQL, {"epoch": epoch})).scalar_one()
    )
    counter = (
        reserved_override
        if reserved_override is not None
        else int(budget.reserved_bytes)
    )
    drift = abs(counter - ledger_expected)
    # PERF-2026-12-10-09: resident excludes the staging relations
    # (E S-1 definition). measured_db_bytes is the whole database;
    # without the exclusion, growth revalidation double-counts a
    # partially staged lone board (its staged bytes sit in resident
    # AND in the candidate peak), falsely deferring oversized_blocked
    # while the actual database total is far below the usable cap.
    staging_bytes = int(
        (
            await session.execute(
                text(
                    "SELECT COALESCE(pg_total_relation_size("
                    "to_regclass('ingest_staged_posting')), 0)"
                    " + COALESCE(pg_total_relation_size("
                    "to_regclass('ingest_generation')), 0)"
                )
            )
        ).scalar_one()
    )
    return StorageFootprintSnapshot(
        resident_bytes=max(0, int(budget.measured_db_bytes) - staging_bytes),
        outstanding_reservation_bytes=outstanding,
        measured_at=budget.measured_at,
        epoch=epoch,
        counter_drift_bytes=drift,
        reliable=drift <= config.ledger_drift_tolerance_bytes,
    )


async def storage_footprint_snapshot(
    session: AsyncSession,
    *,
    config: AdmissionConfig | None = None,
    now: datetime | None = None,
    for_update: bool = False,
) -> StorageFootprintSnapshot | None:
    """Authoritative S-1 footprint for B48 lone-board admission.

    Returns None when the budget singleton is missing (callers
    fail closed; missing is never headroom). With
    ``for_update=True`` the budget row is locked FOR UPDATE
    (merged-order position 1) so the caller can make its check
    and reservation atomic; the plain read is advisory only.
    """
    cfg = config or AdmissionConfig()
    now_ref = now if now is not None else datetime.now(UTC)
    sql = _BUDGET_LOCK_SQL if for_update else _BUDGET_READ_SQL
    budget = (await session.execute(sql)).first()
    if budget is None:
        return None
    return await _footprint_from_budget(
        session, budget, config=cfg, now_ref=now_ref
    )


@dataclass(frozen=True)
class LoneBoardDecision:
    """One lone-board storage-admission outcome (E-R08)."""

    admitted: bool
    lone_exception: bool
    reason: LoneDeferralReason | None
    candidate_peak_bytes: int
    cap_bytes: int
    usable_headroom_bytes: int
    hard_headroom_bytes: int
    supported_max_postings: int
    snapshot_age_s: float | None


def evaluate_lone_board(
    snapshot: StorageFootprintSnapshot | None,
    *,
    candidate_peak_bytes: int,
    config: AdmissionConfig,
    now: datetime,
) -> LoneBoardDecision:
    """Pure lone-board storage decision over a footprint snapshot.

    Normal path cap = min(30 MiB envelope charge, usable
    headroom). Lone exception (candidate above the envelope):
    cap = usable headroom to 340 MiB, which is always inside
    the 400 MiB hard budget, so the exception can never bypass
    the overall storage contract. Fail-closed (accounting_stale)
    on a missing snapshot, age beyond the 120 s lone bound, or
    counter drift beyond 1 MiB. oversized_blocked means the
    candidate cannot fit even with zero outstanding reservations
    at the current resident size (persistent non-fit);
    storage_headroom means it fits in principle once outstanding
    reservations clear.
    """
    envelope = config.staging_envelope_charge_bytes
    lone_exception = candidate_peak_bytes > envelope
    if snapshot is None:
        return LoneBoardDecision(
            admitted=False, lone_exception=lone_exception,
            reason=LoneDeferralReason.ACCOUNTING_STALE,
            candidate_peak_bytes=candidate_peak_bytes, cap_bytes=0,
            usable_headroom_bytes=0, hard_headroom_bytes=0,
            supported_max_postings=0, snapshot_age_s=None,
        )
    usable_headroom = snapshot.usable_headroom_bytes(config)
    hard_headroom = snapshot.hard_headroom_bytes(config)
    age = snapshot.age_s(now)
    charge_per_posting = STAGING_BYTES_PER_POSTING * STAGING_DRAIN_FACTOR
    supported_max = max(int(usable_headroom // charge_per_posting), 0)
    cap = usable_headroom if lone_exception else min(envelope, usable_headroom)
    if not snapshot.reliable or snapshot.stale_for_lone(now, config):
        return LoneBoardDecision(
            admitted=False, lone_exception=lone_exception,
            reason=LoneDeferralReason.ACCOUNTING_STALE,
            candidate_peak_bytes=candidate_peak_bytes, cap_bytes=max(cap, 0),
            usable_headroom_bytes=usable_headroom,
            hard_headroom_bytes=hard_headroom,
            supported_max_postings=supported_max, snapshot_age_s=age,
        )
    if candidate_peak_bytes <= cap:
        return LoneBoardDecision(
            admitted=True, lone_exception=lone_exception, reason=None,
            candidate_peak_bytes=candidate_peak_bytes, cap_bytes=cap,
            usable_headroom_bytes=usable_headroom,
            hard_headroom_bytes=hard_headroom,
            supported_max_postings=supported_max, snapshot_age_s=age,
        )
    # Persistent non-fit test: would the candidate fit usable
    # headroom if every outstanding reservation cleared?
    fits_if_cleared = candidate_peak_bytes <= (
        config.usable_bytes - snapshot.resident_bytes
    )
    reason = (
        LoneDeferralReason.STORAGE_HEADROOM
        if fits_if_cleared
        else LoneDeferralReason.OVERSIZED_BLOCKED
    )
    return LoneBoardDecision(
        admitted=False, lone_exception=lone_exception, reason=reason,
        candidate_peak_bytes=candidate_peak_bytes, cap_bytes=max(cap, 0),
        usable_headroom_bytes=usable_headroom,
        hard_headroom_bytes=hard_headroom,
        supported_max_postings=supported_max, snapshot_age_s=age,
    )


@dataclass
class LoneBoardReservation:
    """Atomic lone-board check + reservation outcome."""

    decision: LoneBoardDecision
    reservation_id: int | None = None
    epoch: int | None = None
    charged_bytes: int = 0


async def _sweep_expired_locked(
    session: AsyncSession, budget: Any, *, now_ref: datetime
) -> int:
    """Lazy expiry sweep under the held budget lock (reserve parity).

    Returns the swept bytes so footprint drift is computed
    against the post-sweep counter, not the pre-sweep row value.
    """
    swept = list(
        (
            await session.execute(
                _SWEEP_EXPIRED_RESERVATIONS_SQL, {"now_ref": now_ref}
            )
        ).scalars()
    )
    swept_bytes = sum(int(v) for v in swept)
    if swept_bytes:
        await session.execute(_ADJUST_RESERVED_SQL, {"delta": -swept_bytes})
    return swept_bytes


_REFRESH_ABSORB_COMMITTED_SQL = text(
    """
    UPDATE storage_admission_reservation
    SET state = 'reconciled',
        delta_applied_at = coalesce(delta_applied_at, CAST(:now_ref AS timestamptz))
    WHERE epoch = :epoch AND state = 'committed'
    RETURNING id
    """
)
_REFRESH_CARRY_ACTIVE_SQL = text(
    "UPDATE storage_admission_reservation SET epoch = :new_epoch "
    "WHERE epoch = :epoch AND state = 'active' RETURNING id"
)
_REFRESH_UPDATE_BUDGET_SQL = text(
    """
    UPDATE storage_budget_state
    SET epoch = :new_epoch, measured_db_bytes = :measured,
        measured_at = CAST(:now_ref AS timestamptz),
        reserved_bytes = :reserved, drift_bytes = :drift,
        drift_at = CAST(:now_ref AS timestamptz), updated_at = now()
    WHERE id = 1
    """
)


async def refresh_lone_footprint(
    context: AdmissionContext,
    *,
    now: datetime | None = None,
) -> StorageFootprintSnapshot | None:
    """On-demand S-1 measurement refresh for lone admission (B55).

    E reconciles on a 300 s cadence while the lone staleness
    bound is 120 s, so between cadences lone admission would
    fail closed on accounting age alone. This is the
    measurement core of E's reconcile (E-owned; vendored with
    the B49 contract, replaced by E's retention module at
    integration): under the budget lock (position 1), re-measure
    the database size, absorb committed reservations into the
    measured size, carry active reservations to the new epoch,
    and recompute the reserved counter from the ledger. The
    120 s freshness bound is NOT relaxed -- the measurement is
    genuinely fresh. No-op (no writes) when the snapshot is
    already fresh and reliable, so concurrent workers refresh
    at most once per staleness window. The relation_bytes
    decomposition is left to E's full reconcile. Returns the
    post-refresh snapshot, or None when the budget singleton is
    missing (callers fail closed). Timeouts fail closed (None).
    """
    config = context.config
    now_ref = now if now is not None else datetime.now(UTC)
    try:
        async with context.session_factory() as session:
            await _set_admission_timeouts(session)
            budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
            if budget is None:
                await session.rollback()
                return None
            swept = await _sweep_expired_locked(session, budget, now_ref=now_ref)
            snapshot = await _footprint_from_budget(
                session, budget, config=config, now_ref=now_ref,
                reserved_override=int(budget.reserved_bytes) - swept,
            )
            if snapshot.reliable and not snapshot.stale_for_lone(now_ref, config):
                await session.commit()
                return snapshot
            epoch = int(budget.epoch)
            measured = int(
                (
                    await session.execute(
                        text("SELECT pg_database_size(current_database())")
                    )
                ).scalar_one()
            )
            await session.execute(
                _REFRESH_ABSORB_COMMITTED_SQL,
                {"epoch": epoch, "now_ref": now_ref},
            )
            await session.execute(
                _REFRESH_CARRY_ACTIVE_SQL,
                {"epoch": epoch, "new_epoch": epoch + 1},
            )
            reserved = int(
                (
                    await session.execute(
                        _LEDGER_EXPECTED_SQL, {"epoch": epoch + 1}
                    )
                ).scalar_one()
            )
            await session.execute(
                _REFRESH_UPDATE_BUDGET_SQL,
                {
                    "new_epoch": epoch + 1,
                    "measured": measured,
                    "now_ref": now_ref,
                    "reserved": reserved,
                    "drift": snapshot.counter_drift_bytes,
                },
            )
            budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
            refreshed = await _footprint_from_budget(
                session, budget, config=config, now_ref=now_ref
            )
            await session.commit()
            return refreshed
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return None


async def reserve_lone_board(
    context: AdmissionContext,
    *,
    source_id: UUID,
    candidate_postings: int,
    candidate_peak_bytes: int | None = None,
    logical_bytes: int | None = None,
    fetch_run_id: UUID | None = None,
    ttl_s: int | None = None,
    now: datetime | None = None,
) -> LoneBoardReservation:
    """Atomically check storage headroom and reserve a lone board.

    One short transaction: budget lock (position 1), expiry
    sweep, footprint snapshot from the locked row, lone-board
    evaluation, and -- only when admitted -- the reservation
    insert (position 8) plus the reserved-counter increment.
    Competing workers serialize on the budget lock and every
    active reservation counts in outstanding, so the same
    headroom cannot be reserved twice. A deferred outcome
    writes no reservation; the sweep still commits. Timeouts
    fail closed as accounting_stale with no partial writes.
    """
    config = context.config
    now_ref = now if now is not None else datetime.now(UTC)
    peak = (
        candidate_peak_bytes
        if candidate_peak_bytes is not None
        else staging_projected_peak_bytes(
            candidate_postings, logical_bytes=logical_bytes
        )
    )
    try:
        async with context.session_factory() as session:
            await _set_admission_timeouts(session)
            budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
            if budget is None:
                await session.rollback()
                return LoneBoardReservation(
                    decision=evaluate_lone_board(
                        None, candidate_peak_bytes=peak,
                        config=config, now=now_ref,
                    )
                )
            swept = await _sweep_expired_locked(session, budget, now_ref=now_ref)
            snapshot = await _footprint_from_budget(
                session, budget, config=config, now_ref=now_ref,
                reserved_override=int(budget.reserved_bytes) - swept,
            )
            decision = evaluate_lone_board(
                snapshot, candidate_peak_bytes=peak,
                config=config, now=now_ref,
            )
            if not decision.admitted:
                await session.commit()
                return LoneBoardReservation(
                    decision=decision, epoch=snapshot.epoch
                )
            reservation_id = int(
                (
                    await session.execute(
                        _INSERT_RESERVATION_SQL,
                        {
                            "sid": source_id,
                            "run_id": (
                                fetch_run_id
                                if context.fetch_run_committed
                                else None
                            ),
                            "worker_id": context.worker_id,
                            "claim_token": context.claim_token,
                            "epoch": snapshot.epoch,
                            "est_jobs": candidate_postings,
                            "est_occ": candidate_postings,
                            "est_deferred": 0,
                            "est_bytes": peak,
                            "now_ref": now_ref,
                            "ttl_s": ttl_s or config.reservation_ttl_s,
                        },
                    )
                ).scalar_one()
            )
            await session.execute(_ADJUST_RESERVED_SQL, {"delta": peak})
            await session.commit()
            return LoneBoardReservation(
                decision=decision, reservation_id=reservation_id,
                epoch=snapshot.epoch, charged_bytes=peak,
            )
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return LoneBoardReservation(
            decision=LoneBoardDecision(
                admitted=False,
                lone_exception=peak > config.staging_envelope_charge_bytes,
                reason=LoneDeferralReason.ACCOUNTING_STALE,
                candidate_peak_bytes=peak, cap_bytes=0,
                usable_headroom_bytes=0, hard_headroom_bytes=0,
                supported_max_postings=0, snapshot_age_s=None,
            )
        )


async def revalidate_lone_board(
    context: AdmissionContext,
    *,
    reservation_id: int,
    new_peak_bytes: int,
    ttl_s: int | None = None,
    now: datetime | None = None,
) -> LoneBoardReservation:
    """Re-charge a lone reservation after unknown-size growth.

    Budget lock (1) then reservation lock (8): the snapshot is
    re-read fresh (120 s lone bound) and growth is admitted only
    while the new peak fits usable headroom including this
    reservation's own existing charge. On deferral the existing
    charge is retained untouched -- the caller pauses further
    staging allocation and retries; nothing is double-charged.
    A lost/expired reservation defers as accounting_stale.
    """
    config = context.config
    now_ref = now if now is not None else datetime.now(UTC)
    try:
        async with context.session_factory() as session:
            await _set_admission_timeouts(session)
            budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
            if budget is None:
                await session.rollback()
                return LoneBoardReservation(
                    decision=evaluate_lone_board(
                        None, candidate_peak_bytes=new_peak_bytes,
                        config=config, now=now_ref,
                    ),
                    reservation_id=reservation_id,
                )
            swept = await _sweep_expired_locked(session, budget, now_ref=now_ref)
            row = (
                await session.execute(
                    _LOCK_RESERVATION_SQL, {"rid": reservation_id}
                )
            ).first()
            snapshot = await _footprint_from_budget(
                session, budget, config=config, now_ref=now_ref,
                reserved_override=int(budget.reserved_bytes) - swept,
            )
            if (
                row is None
                or str(row.state) != "active"
                or str(row.claim_token) != str(context.claim_token)
            ):
                await session.commit()
                decision = evaluate_lone_board(
                    None, candidate_peak_bytes=new_peak_bytes,
                    config=config, now=now_ref,
                )
                return LoneBoardReservation(
                    decision=decision, reservation_id=reservation_id,
                    epoch=snapshot.epoch,
                )
            own_charge = int(row.est_bytes)
            # Growth headroom: usable headroom plus this
            # reservation's own charge (already in outstanding).
            decision = evaluate_lone_board(
                snapshot, candidate_peak_bytes=new_peak_bytes,
                config=config, now=now_ref,
            )
            fits = new_peak_bytes <= own_charge + max(
                snapshot.usable_headroom_bytes(config), 0
            )
            if decision.reason is LoneDeferralReason.ACCOUNTING_STALE or not fits:
                await session.commit()
                if decision.reason is not LoneDeferralReason.ACCOUNTING_STALE:
                    fits_if_cleared = new_peak_bytes <= (
                        config.usable_bytes - snapshot.resident_bytes
                    )
                    decision = LoneBoardDecision(
                        admitted=False,
                        lone_exception=decision.lone_exception,
                        reason=(
                            LoneDeferralReason.STORAGE_HEADROOM
                            if fits_if_cleared
                            else LoneDeferralReason.OVERSIZED_BLOCKED
                        ),
                        candidate_peak_bytes=new_peak_bytes,
                        cap_bytes=own_charge
                        + max(snapshot.usable_headroom_bytes(config), 0),
                        usable_headroom_bytes=decision.usable_headroom_bytes,
                        hard_headroom_bytes=decision.hard_headroom_bytes,
                        supported_max_postings=decision.supported_max_postings,
                        snapshot_age_s=decision.snapshot_age_s,
                    )
                return LoneBoardReservation(
                    decision=decision, reservation_id=reservation_id,
                    epoch=snapshot.epoch, charged_bytes=own_charge,
                )
            delta = new_peak_bytes - own_charge
            await session.execute(
                text(
                    "UPDATE storage_admission_reservation "
                    "SET est_bytes = :peak, "
                    "expires_at = CAST(:now_ref AS timestamptz) "
                    "+ make_interval(secs => CAST(:ttl_s AS double precision)) "
                    "WHERE id = :rid AND state = 'active'"
                ),
                {
                    "peak": new_peak_bytes,
                    "now_ref": now_ref,
                    "ttl_s": ttl_s or config.reservation_ttl_s,
                    "rid": reservation_id,
                },
            )
            if delta:
                await session.execute(_ADJUST_RESERVED_SQL, {"delta": delta})
            await session.commit()
            admitted = LoneBoardDecision(
                admitted=True, lone_exception=decision.lone_exception,
                reason=None, candidate_peak_bytes=new_peak_bytes,
                cap_bytes=own_charge
                + max(snapshot.usable_headroom_bytes(config), 0),
                usable_headroom_bytes=decision.usable_headroom_bytes,
                hard_headroom_bytes=decision.hard_headroom_bytes,
                supported_max_postings=decision.supported_max_postings,
                snapshot_age_s=decision.snapshot_age_s,
            )
            return LoneBoardReservation(
                decision=admitted, reservation_id=reservation_id,
                epoch=snapshot.epoch, charged_bytes=new_peak_bytes,
            )
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return LoneBoardReservation(
            decision=LoneBoardDecision(
                admitted=False,
                lone_exception=new_peak_bytes
                > config.staging_envelope_charge_bytes,
                reason=LoneDeferralReason.ACCOUNTING_STALE,
                candidate_peak_bytes=new_peak_bytes, cap_bytes=0,
                usable_headroom_bytes=0, hard_headroom_bytes=0,
                supported_max_postings=0, snapshot_age_s=None,
            ),
            reservation_id=reservation_id,
        )


async def release_lone_board(
    context: AdmissionContext,
    *,
    reservation_id: int,
    now: datetime | None = None,
) -> bool:
    """Release a lone-board reservation (fenced, exactly-once).

    Budget lock (1) then reservation lock (8); the reserved
    counter is decremented only when the fenced release
    transition matched. Returns True when released or already
    inactive (expired/released/reconciled); False on claim-token
    mismatch.
    """
    now_ref = now if now is not None else datetime.now(UTC)
    async with context.session_factory() as session:
        await _set_admission_timeouts(session)
        budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
        if budget is None:
            await session.rollback()
            return False
        row = (
            await session.execute(
                _LOCK_RESERVATION_SQL, {"rid": reservation_id}
            )
        ).first()
        if row is None or str(row.state) != "active":
            await session.commit()
            return True
        released = (
            await session.execute(
                _RELEASE_RESERVATION_SQL,
                {
                    "rid": reservation_id,
                    "claim_token": context.claim_token,
                    "now_ref": now_ref,
                },
            )
        ).first()
        if released is None:
            await session.rollback()
            return False
        await session.execute(
            _ADJUST_RESERVED_SQL, {"delta": -int(row.est_bytes)}
        )
        await session.commit()
        return True


async def _set_admission_timeouts(session: AsyncSession) -> None:
    # PERF-2026-12-10-13: deadlock_timeout is a superuser-only GUC
    # (SUSET); the application role cannot set it on hosted
    # PostgreSQL/Supabase, so the previous SET LOCAL crashed every
    # admission call for non-superuser roles. lock_timeout +
    # statement_timeout (both USERSET) bound admission; a deadlock
    # abort (40P01) is classified with the timeouts above.
    await session.execute(text(f"SET LOCAL lock_timeout = {ADMISSION_LOCK_TIMEOUT_MS}"))
    await session.execute(
        text(f"SET LOCAL statement_timeout = {ADMISSION_STATEMENT_TIMEOUT_MS}")
    )
