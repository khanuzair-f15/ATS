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
by ``lock_timeout``). ``deadlock_timeout`` is a SUSET GUC and cannot be
raised by non-superuser app roles, so a contention cycle aborts as 40P01;
40P01 is classified with lock/statement timeouts (fail-closed deferral,
transaction already rolled back, no partial charge). Every batch is one short
transaction with no HTTP and no think-time (lock-short-transactions);
candidate selection is keyset pagination in PostgreSQL (data-pagination).
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import time
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Text, bindparam, text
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

# E-R07 runtime stop: a batch loop ends (reschedule=True) after this many
# consecutive lock/statement-timeout batches, and always ends once elapsed
# reaches the budget. Without these bounds a timeout-only run never seeds
# the controller EWMA (observe skips zero-row samples), so the predictive
# should_stop never fires and the run retries past its budget and lease.
# Calibration gate: re-derive from hosted lock-wait measurements.
MAX_CONSECUTIVE_TIMEOUTS = 5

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
# Skill storage reserve (E-R06). Track C Gate 5 final measurement
# (2026-12-10, disposable PG16.16+PG17.12, migrated schema on the
# integrated chain; supersedes the S11+VA set; file 56):
# fixed 0.711 MiB @2 epochs / 0.719 MiB coexistence (PASS vs
# D-2 8 MiB, 11.3x margin); s(1)=163.84 B/job worst at density
# 5.916 and 187.37/182.26 at W1 density 8.497 (PASS both vs 200);
# packed full-eligibility W1 worst 193.92 B/job (PASS vs 200).
# D-E-25 binds the 200 ceiling at realized density ("realized
# >200 fails (4) regardless"); D-2 makes admitted-corpus density
# the final authority. Sensitivity density 12.013 measures
# 215.22/216.01 (fail) — above every realized-density basis, so
# the freeze carries a density guard instead of a silent pass:
# the charge escalates with measured corpus density on C's fit
# (slope 8.43 B/job per skill/job, packed-basis offset) and
# fails closed (stop-and-decide) once the conditioned charge
# would exceed the 200 ceiling, at density ~9.43 skills/job.
# The 1.63 B/job headroom under the prior 189 charge is NOT
# spent: the frozen charge is 194 = ceil of the packed W1 worst
# 193.92. E-R06 disarmed 2026-12-11 via
# assert_trigger_constants_freezable on this measured set
# (file 56); hosted density remains not measured and the guard
# re-arms automatically if measured density breaches the cap.
# D-2 Option A ceilings (accepted by Uzair 2026-12-08 02:15 IST)
# remain binding and unchanged: <=200 B/job and <=8 MiB fixed.
SKILL_BYTES_PER_JOB = 194
SKILL_MEASURED = True
SKILL_PLANNING_BYTES_PER_JOB = 194
# Density guard (file 56): charge(d) = max(194, ceil(120.48 +
# 8.43*d)); the fit is C's three-density linear fit (s(1)=200 at
# ~10.21 on the eligibility basis) shifted to the packed basis
# (+6.55 B/job at W1). Above SKILL_DENSITY_CEILING the
# conditioned charge exceeds 200 and admission of new skill
# population must fail closed pending a stop-and-decide.
SKILL_DENSITY_CHARGE_INTERCEPT = 120.48
SKILL_DENSITY_CHARGE_SLOPE = 8.43
SKILL_DENSITY_CEILING = 9.43
SKILL_DENSITY_W1 = 8.497
# E-R01 correction #2 (VA re-proof, 2026-12-09): measured transient
# dead-tuple bytes of one VA skill-population write pair (occurrence
# evidence UPDATE + job union UPDATE) per new posting, beyond the
# retained skill bytes already charged. Measured raw population
# cost 2,593 B/job (PG17, W1 density, n=2,000; retained 189 charged
# separately) -> transient 2,404 B/job. Charged post-multiplier
# (physical transient bytes; the safety factor covers retained
# slope variance). Re-derive at Gate 5 / E-R10 integrated run.
SKILL_TRANSIENT_BYTES_PER_JOB = 2404
SKILL_PLANNING_FIXED_BYTES_CENTRAL = int(0.711 * _MIB)
SKILL_PLANNING_FIXED_BYTES_COEXISTENCE = int(0.719 * _MIB)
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
# Integration safeguards (section 57): full reconciliation carries
# its OWN freshness clock, separate from the lone-path measurement
# clock. refresh_lone_footprint advances measured_at/epoch but
# never the full-reconcile marker, so repeated on-demand refreshes
# cannot indefinitely postpone pressure evaluation, pruning, or
# the per-relation decomposition. Bound = 12 missed 300 s
# cadences (estimated calibration gate; re-derive from hosted
# cadence adherence). At the bound, general and lone admission
# fail closed (accounting_stale) until a full reconciliation
# runs; the reconciliation itself is never gated by its own
# staleness (it is the remedy).
FULL_RECONCILE_STALE_AFTER_S = 3600
# Combined-operations accounting (section 57): maintenance
# workspace W and prefix-index backfill transients reserve
# through the same budget ledger as admission/staging, so
# individually affordable operations cannot jointly exceed the
# budget. W measured 11.85 MiB largest index @105k, ~15 MiB
# conservative at 1.6 occ/job (file 36 section 2.1). Backfill
# transient ~435 B/job until maintenance (B55, estimated).
MAINTENANCE_WORKSPACE_BYTES = 15 * _MIB
PREFIX_BACKFILL_TRANSIENT_BYTES_PER_JOB = 435
STORAGE_OPERATION_TTL_S = 3600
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

# Per-source quota multipliers (approved U-10d): base share = usable bytes
# / weighted source count, computed at admission from the validated-source
# count; the formula inputs are recorded per deferral in quota_snapshot.
QUOTA_MULTIPLIERS = {"hot": 2.0, "warm": 1.0, "cool": 0.5, "dormant": 0.25}

# S-2 tombstone sub-budget. U-6 RESOLVED 2026-12-08 14:58 IST: Uzair
# approved Option A. The caps below are FROZEN at soft 24 MiB / hard
# 40 MiB; the 3-year tombstone horizon stands until an explicit policy
# decision; Option D field-shedding is the authorized complementary
# mechanism (Options B/C not adopted). W2's lambda ~115/day hard-breach
# figure is a scenario derived from measured per-row costs, NOT
# measured hosted traffic (hosted extraction has never run). Early
# policy review triggers at measured lambda_hat >=100/day (below).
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
# U-6 early-review trigger (Option A, frozen): mandatory retention
# review when the trailing-30d measured eviction rate (lambda_hat)
# reaches this many tombstones/day. 100 is the conservative heap-floor
# hard-breach threshold on measured costs (unshed 3-year equilibrium =
# 40 MiB at lambda=100/day); maintained-shed scenario thresholds are
# 115/day combined, 127/day closed-only. These are cost scenarios, not
# measured hosted inflow.
U6_EARLY_REVIEW_LAMBDA_PER_DAY = 100
# Growth-monitoring surfacing thresholds (estimated policy gates):
# sudden growth = 7d eviction rate at/above the early-review rate and
# at least twice the 30d rate; projected soft-cap arrival within this
# many days surfaces a review before the band is reached.
SUDDEN_GROWTH_MULTIPLIER = 2.0
PROJECTED_SOFT_REVIEW_DAYS = 30.0
PROJECTED_HARD_REVIEW_DAYS = 90.0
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
# F3 (E4 audit): Over-soft sheds incrementally more aggressively than
# Pressure (design §4.3 "all eligible stages"): stage-1 age drops to
# 90d and the stage-2 age path to 365d. Cluster-dead stage 2 is
# age-independent at every band. Expired rows are shed-eligible at
# any age so the F1 prune gate (expired AND shed_stage=2) is reachable.
SHED_STAGE1_OVER_SOFT_AGE_DAYS = 90
SHED_STAGE2_AGE_DAYS = 730
SHED_STAGE2_OVER_SOFT_AGE_DAYS = 365
# F1 (E4 audit): expired closed_evicted prune batching (design §1063).
# Batch bounds are estimated operational gates (bounded maintenance
# work per cycle); re-derive from hosted prune-duration measurements.
EXPIRED_PRUNE_BATCH_SIZE = 1000
EXPIRED_PRUNE_MAX_BATCHES = 10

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

# Refresh-tier intervals (seconds) mirror cloud.worker.TIER_SECONDS / ADR
# 0003. Retention keeps its own copy so the DB layer does not import the
# cloud worker (which imports ingestion, which imports this module).
REFRESH_TIER_SECONDS = {
    "hot": 6 * 3600,
    "warm": 12 * 3600,
    "cool": 24 * 3600,
    "dormant": 72 * 3600,
}

# S-2 admission tightening under tombstone pressure (estimated factor,
# design §4.3): Pressure tightens unapproved sources only; Over soft
# extends the same factor to approved sources. Over hard pauses new-job
# admission outright (Gate A pause semantics).
PRESSURE_TIGHTENING_FACTOR = 0.75

# S-2 review cadence while at Pressure or above (design §4.5;
# estimated policy gate, re-derive with the U-6 growth review).
PRESSURE_REVIEW_INTERVAL_DAYS = 30

# Bounded artifact-history retention (E-R04, Phase 4): the JSONB
# history in relation_bytes._s2 keeps the most recent full artifacts
# (12 monthly reviews ~= one year at Pressure+); older records fold
# into a rolling summary (counts by trigger/band, first/last
# timestamps, recorded decisions, SHA-256 hash chain over pruned
# records) so the singleton budget row stays O(1) instead of growing
# one full artifact per trigger forever. The newest record — and its
# pending decision slot — is never pruned.
ARTIFACT_HISTORY_KEEP = 12
ARTIFACT_SUMMARY_DECISIONS_KEEP = 12

# Jobs displaced per MiB of tombstones at the REINDEX-maintained rate:
# measured Phase 0 marginal 2,725.7 B/job ~= 385 jobs/MiB. This
# supersedes design §4.5's 405 jobs/MiB (D2 maintained rate) on the
# Phase 0 measured basis; the artifact states the basis it uses.
JOBS_DISPLACED_PER_MIB_REINDEX = 385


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


class GateABand(StrEnum):
    NORMAL = "normal"
    THROTTLE = "throttle"
    RESTRICT = "restrict"
    PAUSE = "pause"


class PressureBand(StrEnum):
    NORMAL = "normal"
    WATCH = "watch"
    PRESSURE = "pressure"
    OVER_SOFT = "over_soft"
    OVER_HARD = "over_hard"

# lock_not_available, query_canceled, deadlock_detected
_TIMEOUT_SQLSTATES = frozenset({"55P03", "57014", "40P01"})
# 40P01 is classified with timeouts (B73 mirror): deadlock_timeout is a
# SUSET GUC, so non-superuser app roles cannot raise it above lock_timeout;
# a contention cycle therefore aborts as 40P01. The transaction is already
# rolled back by PostgreSQL, so treating it as a timeout preserves
# fail-closed deferral with no partial charge (exactly-once intact).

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
    # E-R07: why a rescheduled run stopped ("budget_exhausted",
    # "consecutive_lock_timeouts", "max_batches"); None on scan_complete.
    stop_reason: str | None = None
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
    consecutive_timeouts = 0

    while True:
        if max_batches is not None and seq >= max_batches:
            report.reschedule = True
            report.stop_reason = "max_batches"
            break
        elapsed_ms = (clock() - started) * 1000.0
        # E-R07 hard stop: elapsed >= budget ends the run even when the
        # EWMA never seeded (timeout-only runs), where the predictive
        # should_stop alone would retry forever.
        if elapsed_ms >= budget_ms or controller.should_stop(
            elapsed_ms=elapsed_ms, budget_ms=budget_ms
        ):
            report.reschedule = True
            report.stop_reason = "budget_exhausted"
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
                stmt_ms = (
                        statement_timeout_ms
                        if statement_timeout_ms is not None
                        else remaining_ms
                    )
                await session.execute(text(f"SET LOCAL lock_timeout = {int(lock_timeout_ms)}"))
                await session.execute(text(f"SET LOCAL statement_timeout = {int(stmt_ms)}"))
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
        consecutive_timeouts = consecutive_timeouts + 1 if timed_out else 0
        if consecutive_timeouts >= MAX_CONSECUTIVE_TIMEOUTS:
            report.reschedule = True
            report.stop_reason = "consecutive_lock_timeouts"
            break
        if max_batches is not None and seq >= max_batches:
            report.reschedule = True
            report.stop_reason = "max_batches"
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
    # E-R07: why a rescheduled run stopped; None on scan_complete/blocked.
    stop_reason: str | None = None
    scan_complete: bool = False
    blocked: bool = False
    blocked_reason: str | None = None
    hook_errors: int = 0
    cursor: Cursor | None = None
    controller_state: dict[str, Any] = field(default_factory=dict)
    pressure_band: PressureBand = PressureBand.NORMAL
    deferred_sources_scheduled: int = 0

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
    storage_config: AdmissionConfig | None = None,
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
    ``claim_held`` and evicts nothing. Over the S-2 tombstone hard cap
    eviction pauses with ``blocked_tombstone_budget`` and deletes no
    unexpired ``closed_evicted`` row (design §4.3). A run that evicts
    pulls ``next_due_at`` forward for sources with active deferrals
    (S-4 quota-freeing trigger). The run ends when a sweep selects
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

    cfg = storage_config if storage_config is not None else AdmissionConfig()
    async with session_factory() as session:
        pressure = await tombstone_pressure(session)
        report.pressure_band = pressure_band(int(pressure["total_bytes"]), cfg)
    if report.pressure_band is PressureBand.OVER_HARD:
        report.blocked = True
        report.blocked_reason = "blocked_tombstone_budget"
        report.reschedule = True
        report.elapsed_s = clock() - started
        return report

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
    # E-R07: attempts counts every batch try (seq alone cannot bound the
    # loop: a rolled-back timeout batch decrements seq so the persisted
    # batch_seq is not consumed). consecutive_timeouts caps retrying
    # under persistent lock contention.
    attempts = 0
    consecutive_timeouts = 0
    try:
        while True:
            if max_batches is not None and attempts >= max_batches:
                report.reschedule = True
                report.stop_reason = "max_batches"
                break
            elapsed_ms = (clock() - started) * 1000.0
            # E-R07 hard stop: see prune_closed_job_occurrences.
            if elapsed_ms >= budget_ms or controller.should_stop(
                elapsed_ms=elapsed_ms, budget_ms=budget_ms
            ):
                report.reschedule = True
                report.stop_reason = "budget_exhausted"
                break
            if seq >= 1:
                async with session_factory() as session:
                    pressure = await tombstone_pressure(session)
                    report.pressure_band = pressure_band(int(pressure["total_bytes"]), cfg)
                if report.pressure_band is PressureBand.OVER_HARD:
                    report.blocked = True
                    report.blocked_reason = "blocked_tombstone_budget"
                    report.reschedule = True
                    break
            seq += 1
            attempts += 1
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
            consecutive_timeouts = consecutive_timeouts + 1 if timed_out else 0
            if consecutive_timeouts >= MAX_CONSECUTIVE_TIMEOUTS:
                report.reschedule = True
                report.stop_reason = "consecutive_lock_timeouts"
                break
            if max_batches is not None and attempts >= max_batches:
                report.reschedule = True
                report.stop_reason = "max_batches"
                break
            await sleep(controller.pause_ms / 1000.0)
    finally:
        async with session_factory() as session:
            await session.execute(_RELEASE_SQL, {"token": token})
            await session.commit()

    if report.totals["evicted"] > 0:
        async with session_factory() as session:
            scheduled = await schedule_deferred_reconsideration(session, now=now_ref)
            await session.commit()
        report.deferred_sources_scheduled = len(scheduled)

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
_TOMBSTONE_STORAGE_SQL = text(
    """
    SELECT pg_total_relation_size('job_tombstone') AS physical_total_bytes,
           pg_relation_size('job_tombstone') AS heap_bytes,
           pg_indexes_size('job_tombstone') AS indexes_bytes,
           pg_total_relation_size('job_tombstone')
             - pg_relation_size('job_tombstone')
             - pg_indexes_size('job_tombstone') AS toast_and_other_bytes,
           coalesce((SELECT n_dead_tup FROM pg_stat_user_tables
                     WHERE relname = 'job_tombstone'), 0) AS dead_tuples,
           coalesce((SELECT n_live_tup FROM pg_stat_user_tables
                     WHERE relname = 'job_tombstone'), 0) AS live_tuples
    """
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
        admitted_at = CAST(:now_ref AS timestamptz),
        content_hash = coalesce(CAST(:content_hash AS bytea), content_hash),
        description_hash = CASE WHEN CAST(:has_hashes AS boolean)
            THEN CAST(:description_hash AS bytea) ELSE description_hash END,
        last_seen_at = CAST(:now_ref AS timestamptz),
        last_seen_run_id = CAST(:run_id AS uuid),
        seen_count = seen_count + 1,
        updated_at = now()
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
    content_hash: bytes | None = None,
    description_hash: bytes | None = None,
    fetch_run_id: UUID | None = None,
) -> RepostOutcome:
    """Apply a tombstone hit to a freshly created job (query 8).

    ``closed_evicted`` hit: fenced-consume the tombstone (active ->
    admitted, exactly once) and attach the job to its surviving cluster
    as a non-canonical merged member. The caller sets ``first_seen_at``
    from the hit at INSERT time (the ``job_first_seen_guard`` trigger
    forbids later UPDATEs). ``quota_deferred`` hit: fenced-consume it
    as admitted (Phase 3 gates creation before this point; reaching
    here with a deferred hit means admission granted). Fresh hashes
    from the re-presentation update the deferred row at admission
    (T-S4-07). A deferred hit never supplies a cluster hint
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
                        "content_hash": content_hash,
                        "description_hash": description_hash,
                        "has_hashes": content_hash is not None,
                        "run_id": fetch_run_id,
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


async def tombstone_storage_breakdown(session: AsyncSession) -> dict[str, Any]:
    """Physical vs reusable tombstone storage (U-6 reporting rule).

    ``physical_total_bytes`` is pg_total_relation_size: bytes the
    relation occupies on disk, including dead space PostgreSQL can
    reuse internally. Field-shedding and ordinary VACUUM create
    reusable space inside the relation; they do not by themselves
    return bytes to the filesystem. Physically reclaimed bytes are
    therefore reported only from a before/after physical measurement
    around VACUUM FULL/REINDEX-class maintenance, never inferred
    from shed row counts. Reusable bytes inside the relation are not
    measured here (that needs pgstattuple-class inspection); dead
    tuples are a statistics estimate, labelled as such.
    """
    row = (await session.execute(_TOMBSTONE_STORAGE_SQL)).one()
    return {
        "physical_total_bytes": {"value": int(row.physical_total_bytes), "label": "measured"},
        "heap_bytes": {"value": int(row.heap_bytes), "label": "measured"},
        "indexes_bytes": {"value": int(row.indexes_bytes), "label": "measured"},
        "toast_and_other_bytes": {"value": int(row.toast_and_other_bytes), "label": "measured"},
        "dead_tuples": {"value": int(row.dead_tuples), "label": "estimated"},
        "live_tuples": {"value": int(row.live_tuples), "label": "estimated"},
        "reusable_within_relation_bytes": {"value": None, "label": "not measured"},
        "physically_reclaimed_bytes": {"value": None, "label": "not measured"},
        "basis": (
            "pg_total_relation_size is physical occupancy incl. reusable dead space; "
            "shedding/VACUUM create reusable space first, physical reclaim requires "
            "VACUUM FULL/REINDEX-class maintenance measured before/after"
        ),
    }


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


# --- Phase 3: S-1 admission accounting, S-4 reconsideration, S-2 pressure --
# Design §3/§4/§6. Admission is three transactions by construction:
# reserve (budget row lock position 1, then reservation position 8),
# persist (existing transaction; true-up touches only the reservation
# row at position 8), and a post-commit micro-transaction applying the
# reserved_bytes delta (position 1 then 8). The persist transaction
# therefore never locks position 1 while holding job locks. Callers own
# the persist commit and must call finalize_admission() afterwards:
# committed=True applies the delta, committed=False releases.


@dataclass(frozen=True)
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
    # Full-reconciliation freshness bound (section 57): separate
    # clock from measured_at; refreshes never advance it.
    full_reconcile_stale_after_s: int = FULL_RECONCILE_STALE_AFTER_S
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
    skill_fixed_bytes: int = SKILL_PLANNING_FIXED_BYTES_CENTRAL
    skill_measured: bool = SKILL_MEASURED
    skill_planning_bytes_per_job: int = SKILL_PLANNING_BYTES_PER_JOB
    skill_transient_bytes_per_job: int = SKILL_TRANSIENT_BYTES_PER_JOB
    # Measured admitted-corpus skill density (skills/job). W1
    # 8.497 is the densest realized-density basis Gate 5 measured;
    # hosted density is not measured, so the W1 basis binds until
    # a hosted measurement replaces it (file 56).
    skill_density_per_job: float = SKILL_DENSITY_W1

    @property
    def effective_skill_bytes_per_job(self) -> int:
        """Skill bytes charged by capacity paths (E-R06).

        The measured value binds only once M18 has measured it;
        until then the conservative planning allowance binds, so an
        unmeasured zero can never understate capacity. Once
        measured, the density guard escalates the charge with
        measured corpus density (file 56); above
        SKILL_DENSITY_CEILING the conditioned charge exceeds the
        D-2 ceiling and assert_trigger_constants_freezable fails
        closed (stop-and-decide).
        """
        if self.skill_measured and self.skill_bytes_per_job > 0:
            return max(
                self.skill_bytes_per_job,
                skill_density_charge_bytes(self.skill_density_per_job),
            )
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
        if self.full_reconcile_stale_after_s <= 0:
            raise ValueError("full-reconcile stale bound must be positive")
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


@dataclass(frozen=True)
class AdmissionDecision:
    external_id: str
    admitted: bool
    reason: DeferredReason | None = None
    deferred_representation: bool = False
    first_deferred_at: datetime | None = None
    # E-R02: denied identity beyond the deferred record cap. No
    # tombstone row is written; the denial is counted as explicit
    # overflow at finalize and the identity stays recoverable via
    # re-presentation while the source keeps listing it.
    overflow: bool = False
    # True when job/occurrence identities disagree: persist rejects or
    # raises exactly as before admission existed; never deferred.
    identity_mismatch: bool = False


@dataclass
class AdmissionPlan:
    """One persist invocation's admission decision + reservation."""

    source_id: UUID
    fetch_run_id: UUID | None
    worker_id: str
    claim_token: str | None
    config: AdmissionConfig
    task_id: int | None = None
    decisions: dict[str, AdmissionDecision] = field(default_factory=dict)
    reservation_id: int | None = None
    epoch: int | None = None
    accounted_before_bytes: int = 0
    band: GateABand = GateABand.NORMAL
    accounting_stale: bool = False
    probe_failed: bool = False
    est_new_jobs: int = 0
    est_new_occurrences: int = 0
    est_deferred: int = 0
    est_bytes: int = 0
    accepted_count: int = 0
    source_retained_est_bytes: int = 0
    source_inflight_bytes: int = 0
    source_quota_bytes: int = 0
    global_ceiling_bytes: int = 0
    source_count_ms: float = 0.0
    pressure_band: PressureBand = PressureBand.NORMAL
    tombstone_bytes: int = 0
    quota_snapshot: dict[str, Any] = field(default_factory=dict)
    reserved_monotonic: float | None = None
    persist_duration_ms: float | None = None
    actual_new_jobs: int | None = None
    actual_new_occurrences: int | None = None
    actual_deferred: int | None = None
    actual_bytes: int | None = None
    # E-R02 deferred sub-budget accounting for this plan.
    deferred_overflow: int = 0
    actual_deferred_overflow: int | None = None
    tombstone_est_bytes: int = 0
    deferred_record_cap_bytes: int = 0

    def decision_for(self, external_id: str, *, is_existing: bool) -> AdmissionDecision:
        """Admission outcome for one accepted posting.

        Existing jobs (updates/reopens) are never gated. Unknown
        identities follow the reserved decision; when the probe failed
        (fail-closed), unknown identities defer as accounting_stale.
        """
        if is_existing:
            return AdmissionDecision(external_id=external_id, admitted=True)
        decision = self.decisions.get(external_id)
        if decision is not None:
            return decision
        if self.probe_failed or self.accounting_stale:
            # E-R01 residual fix: an identity the reserve probe never
            # saw cannot be cap-checked or reservation-charged on a
            # fail-closed plan, so it overflows (counted, no row)
            # instead of writing an uncharged deferred tombstone.
            # Probed refreshes keep their recorded decision above.
            return AdmissionDecision(
                external_id=external_id,
                admitted=False,
                reason=DeferredReason.ACCOUNTING_STALE,
                overflow=True,
            )
        return AdmissionDecision(external_id=external_id, admitted=True)

    @property
    def deferred_external_ids(self) -> list[str]:
        return [d.external_id for d in self.decisions.values() if not d.admitted
                and not d.identity_mismatch]

    @property
    def overflow_external_ids(self) -> list[str]:
        return [d.external_id for d in self.decisions.values() if d.overflow]


def estimate_admission_bytes(
    *,
    new_jobs: int,
    new_occurrences: int,
    deferred: int,
    accepted_count: int,
    config: AdmissionConfig,
) -> int:
    """Estimated charged bytes (design §3.4; Phase 4 E-R01/E-R06).

    Charges job + effective skill + occurrence per new posting, the
    measured change-event cost per event (1 status event per new
    posting, ``events_per_update`` per non-deferred update;
    deferred postings write a tombstone instead), the measured
    tombstone cost per deferred posting, the safety factor on the
    sum, the churn allowance per accepted posting, and the measured
    VA skill-population transient per new posting (E-R01
    correction #2: extraction UPDATE dead tuples consume physical
    budget until vacuum; retained skill bytes are charged in the
    raw sum, the transient post-multiplier).
    """
    updates = max(accepted_count - deferred - new_jobs, 0)
    event_count = new_jobs + updates * config.events_per_update
    raw = (
        new_jobs * (config.job_row_bytes + config.effective_skill_bytes_per_job)
        + new_occurrences * config.occurrence_bytes
        + deferred * config.deferred_tombstone_bytes
        + event_count * config.change_event_bytes
    )
    return (
        math.ceil(raw * config.safety_factor)
        + accepted_count * config.churn_allowance_bytes
        + new_jobs * config.skill_transient_bytes_per_job
    )


def skill_density_charge_bytes(density: float) -> int:
    """Density-conditioned skill charge (file 56 density guard).

    C Gate 5 three-density fit (slope 8.43 B/job per skill/job)
    on the packed full-eligibility basis, floored at the frozen
    194 B/job charge. Exceeds the D-2 200 ceiling above density
    ~9.43 skills/job, where the freeze guard fails closed.
    """
    if density <= 0:
        raise ValueError("skill density must be positive")
    fitted = math.ceil(
        SKILL_DENSITY_CHARGE_INTERCEPT + SKILL_DENSITY_CHARGE_SLOPE * density
    )
    return max(SKILL_PLANNING_BYTES_PER_JOB, fitted)


def skill_planning_reserve_bytes(jobs: int, *, coexistence: bool = False) -> int:
    """Conservative skill planning reserve (E-R06, Gate 5 frozen).

    Variable part at the frozen 194 B/job charge (ceil of C Gate 5
    packed W1 worst 193.92 B/job; eligibility-basis W1 worst
    187.37) plus the Gate 5 measured fixed overhead (0.711 MiB
    central / 0.719 MiB coexistence). D-2 ceilings stay binding;
    the density guard (skill_density_charge_bytes) escalates the
    charge if measured corpus density rises above the W1 basis.
    """
    fixed = (
        SKILL_PLANNING_FIXED_BYTES_COEXISTENCE
        if coexistence
        else SKILL_PLANNING_FIXED_BYTES_CENTRAL
    )
    return jobs * SKILL_PLANNING_BYTES_PER_JOB + fixed


def assert_trigger_constants_freezable(config: AdmissionConfig | None = None) -> None:
    """Hard guard (E-R06): trigger constants cannot freeze unmeasured.

    Raises while the Gate 5 realized-density measured set is
    unlanded (S11+VA disposable set passes D-2; admitted-corpus
    density remains final authority) or the measured skill costs
    breach the binding D-2
    ceilings (stop-and-decide). Callers finalizing trigger
    constants (G5) must pass this guard first;
    ``trigger_constants_frozen`` stays False everywhere until it
    passes.
    """
    cfg = config if config is not None else AdmissionConfig()
    if not cfg.skill_measured or cfg.skill_bytes_per_job <= 0:
        raise RuntimeError(
            "trigger constants blocked: Gate 5 realized-density "
            "skill bytes unmeasured (S11+VA disposable set passes "
            "D-2; E-R08/E-R10 also open); planning allowance binds "
            "capacity paths but cannot support trigger finalization"
        )
    if cfg.skill_bytes_per_job > SKILL_D2_PER_JOB_CEILING_BYTES:
        raise RuntimeError(
            "trigger constants blocked: measured skill bytes per job "
            f"{cfg.skill_bytes_per_job} B exceeds D-2 ceiling "
            f"{SKILL_D2_PER_JOB_CEILING_BYTES} B (stop-and-decide)"
        )
    density_charge = skill_density_charge_bytes(cfg.skill_density_per_job)
    if density_charge > SKILL_D2_PER_JOB_CEILING_BYTES:
        raise RuntimeError(
            "trigger constants blocked: density-conditioned skill "
            f"charge {density_charge} B at measured density "
            f"{cfg.skill_density_per_job} skills/job exceeds D-2 "
            f"ceiling {SKILL_D2_PER_JOB_CEILING_BYTES} B "
            "(density guard, stop-and-decide)"
        )
    if cfg.skill_fixed_bytes > SKILL_D2_FIXED_CEILING_BYTES:
        raise RuntimeError(
            "trigger constants blocked: measured skill fixed overhead "
            f"{cfg.skill_fixed_bytes} B exceeds D-2 fixed ceiling "
            f"{SKILL_D2_FIXED_CEILING_BYTES} B (stop-and-decide)"
        )


def _admitted_marginal_bytes(config: AdmissionConfig) -> int:
    return estimate_admission_bytes(
        new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=config
    )


# E-R02 sub-budget charges. Cap accounting uses safety-factored
# per-row charges. Decision-4 re-measurement on disposable PG16
# (real ingestion path, n=3,000) showed reserve-written deferred
# rows at 936.0 B logical (pg_column_size) and 1,119.6 B/row
# physical (pg_total_relation_size delta incl. indexes), above the
# Phase 4 factored charge of 930 B (600 x 1.55, from the Phase 2
# small-snapshot synthetic basis). The charge now derives from the
# measured logical width: ceil(936 x 1.55) = 1,451 B, covering
# measured physical growth with ~30% margin (E-R02 safeguard 7:
# record cap conservative vs measured physical growth). Finite
# capacity at the frozen 40 MiB hard cap is floor(40 MiB / 1,451)
# = 28,906 deferred-only rows. The closed charge applies the same
# factor to the measured 384 B all-in basis (596 B). Churn
# allowance is excluded: it prices transient dead space, not
# retained rows.
def _deferred_row_charge(config: AdmissionConfig) -> int:
    return math.ceil(config.deferred_tombstone_bytes * config.safety_factor)


def _closed_row_charge(config: AdmissionConfig) -> int:
    return math.ceil(EST_TOMBSTONE_CLOSED_EVICTED_BYTES * config.safety_factor)


def tombstone_estimated_bytes(
    *, closed_rows: int, deferred_rows: int, inflight_deferred: int,
    config: AdmissionConfig,
) -> int:
    """Estimated retained tombstone bytes for the E-R02 record cap."""
    return (
        closed_rows * _closed_row_charge(config)
        + (deferred_rows + inflight_deferred) * _deferred_row_charge(config)
    )


def deferred_record_cap(config: AdmissionConfig) -> int:
    """Estimated-bytes ceiling for recording a new deferred row."""
    if config.deferred_record_cap_bytes is not None:
        return config.deferred_record_cap_bytes
    return config.tombstone_hard_cap_bytes


def gate_a_band(accounted_bytes: int) -> GateABand:
    if accounted_bytes <= GATE_A_THROTTLE_BYTES:
        return GateABand.NORMAL
    if accounted_bytes <= GATE_A_RESTRICT_BYTES:
        return GateABand.THROTTLE
    if accounted_bytes <= GATE_A_PAUSE_BYTES:
        return GateABand.RESTRICT
    return GateABand.PAUSE


def gate_a_ceiling(band: GateABand, tier: str, config: AdmissionConfig) -> int | None:
    """New-job accounted ceiling for the band; None = admit no new jobs."""
    if band in (GateABand.NORMAL, GateABand.THROTTLE):
        return config.usable_bytes
    if band is GateABand.RESTRICT:
        return config.restrict_ceiling_bytes if tier == "hot" else None
    return None


def pressure_band(total_bytes: int, config: AdmissionConfig) -> PressureBand:
    soft = config.tombstone_soft_cap_bytes
    if total_bytes > config.tombstone_hard_cap_bytes:
        return PressureBand.OVER_HARD
    if total_bytes >= soft:
        return PressureBand.OVER_SOFT
    if total_bytes >= soft * PRESSURE_PRESSURE_FRACTION:
        return PressureBand.PRESSURE
    if total_bytes >= soft * PRESSURE_WATCH_FRACTION:
        return PressureBand.WATCH
    return PressureBand.NORMAL


def pressure_tightening_factor(band: PressureBand, *, approved: bool) -> float:
    if band is PressureBand.PRESSURE:
        return 1.0 if approved else PRESSURE_TIGHTENING_FACTOR
    if band is PressureBand.OVER_SOFT:
        return PRESSURE_TIGHTENING_FACTOR
    return 1.0


def drift_level(drift_bytes: int, accounted_bytes: int, config: AdmissionConfig) -> str:
    """Reconciliation drift classification (design §3.6)."""
    magnitude = abs(drift_bytes)
    if magnitude > DRIFT_REVIEW_BYTES or (
        accounted_bytes > 0 and magnitude > 0.02 * accounted_bytes
    ):
        return "review"
    if magnitude > DRIFT_WARN_BYTES:
        return "warning"
    return "silent"


def vanish_threshold_s(tier: str) -> int:
    """Deferred vanish floor: max(72h, 2 x refresh interval), estimated."""
    return max(VANISH_MIN_AGE_HOURS * 3600, 2 * REFRESH_TIER_SECONDS.get(tier, 12 * 3600))


def scheduler_enqueue_policy(
    *,
    accounted_bytes: int,
    accounting_stale: bool,
    tombstone_over_hard: bool,
) -> dict[str, Any]:
    """Gate A scheduler policy from accounted bytes (D2 §4, S-1 inputs).

    Returns the enqueue limit cap, allowed tiers, whether closure-
    confirming sources take priority, and whether new-source onboarding
    is paused. Stale accounting or tombstone over-hard degrades to the
    pause shape: closure-confirming runs (which free space via P1) and
    hot refresh still enqueue.
    """
    band = gate_a_band(accounted_bytes)
    if accounting_stale or tombstone_over_hard:
        band = GateABand.PAUSE
    if band is GateABand.NORMAL:
        return {"band": band, "limit_cap": None, "allowed_tiers": None,
                "closure_priority": False, "onboarding_paused": False}
    if band is GateABand.THROTTLE:
        return {"band": band, "limit_cap": 10,
                "allowed_tiers": {"hot", "warm"},
                "closure_priority": False, "onboarding_paused": False}
    if band is GateABand.RESTRICT:
        return {"band": band, "limit_cap": 5,
                "allowed_tiers": {"hot", "warm"},
                "closure_priority": False, "onboarding_paused": True}
    return {"band": band, "limit_cap": 3,
            "allowed_tiers": {"hot"},
            "closure_priority": True, "onboarding_paused": True}



class AdmissionFencedError(RuntimeError):
    """Persist aborted by claim fencing; carries the plan to finalize.

    Raised when persist-time claim validation fails or the fenced
    true-up matches 0 rows. The caller must roll back its persist
    transaction and call ``finalize_admission(..., committed=False)``
    with ``plan`` so the reservation is released promptly instead of
    waiting for the TTL sweep (Gate C joint-flow obligation).
    """

    def __init__(self, message: str, plan: AdmissionPlan | None = None) -> None:
        super().__init__(message)
        self.plan = plan


_CLAIM_FENCE_SQL = text(
    "SELECT state, claim_token FROM serverless_task_queue "
    "WHERE id = :task_id FOR SHARE"
)


async def validate_persist_claim(
    session: AsyncSession,
    *,
    task_id: int | None,
    claim_token: str | None,
) -> bool:
    """Persist-time claim validation (E-R05 fencing fix, Phase 4 G2).

    The reservation true-up fences only on the token stored on the
    reservation row, so a claim stolen after reserve would otherwise
    still true up and commit. This re-reads the live queue claim at
    the merged-order position before job locks and share-locks the
    queue row for the rest of the persist transaction: a steal that
    committed before validation is detected (token/state mismatch),
    and a steal attempted after validation blocks on the share lock
    until the persist commits, after which the new owner re-runs and
    takes the update path (exactly-once via job_origin_identity).

    Returns True when no queue claim is in play (legacy/direct
    callers with task_id or claim_token None). Callers must abort
    (rollback + finalize_admission(committed=False)) on False.
    """
    if task_id is None or claim_token is None:
        return True
    row = (
        await session.execute(_CLAIM_FENCE_SQL, {"task_id": task_id})
    ).first()
    if row is None:
        return False
    return str(row.state) == "running" and str(row.claim_token) == str(claim_token)


@dataclass(frozen=True)
class AdvisoryStorageBand:
    """Claim-time advisory storage read (Gate C: never authoritative)."""

    band: GateABand
    accounted_bytes: int
    reserved_bytes: int
    accounting_stale: bool
    epoch: int


async def advisory_storage_band(
    session: AsyncSession,
    *,
    config: AdmissionConfig | None = None,
    now: datetime | None = None,
) -> AdvisoryStorageBand | None:
    """Read-only storage band for claim-time hints (no locks taken).

    Plain SELECT on the budget singleton (no FOR UPDATE): it never
    blocks or is blocked by a reserve transaction. The authoritative
    admission decision remains the post-fetch ``reserve_admission``;
    this value may be stale the instant it is read and must not gate
    dispatch. Returns None when the budget row is missing (callers
    treat that as unknown, not as headroom).
    """
    cfg = config or AdmissionConfig()
    now_ref = now if now is not None else datetime.now(UTC)
    budget = (await session.execute(_BUDGET_READ_SQL)).first()
    if budget is None:
        return None
    accounted = resident_bytes(budget) + int(budget.reserved_bytes)
    stale = (now_ref - budget.measured_at).total_seconds() > cfg.accounting_stale_after_s
    # Section 57: stale full-reconciliation evidence also reads
    # as accounting_stale here, so the scheduler degrades to the
    # PAUSE shape (closure-confirming runs still enqueue) until
    # a full reconciliation stamps fresh evidence.
    stale = stale or full_reconcile_stale(budget, now_ref, cfg)
    return AdvisoryStorageBand(
        band=gate_a_band(accounted),
        accounted_bytes=accounted,
        reserved_bytes=int(budget.reserved_bytes),
        accounting_stale=stale,
        epoch=int(budget.epoch),
    )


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


# --- E-R08: storage-aware lone-board admission (Option (a)) ----------------
# B37 bounds normal staging (<=3 boards, <=30 MiB effective charges)
# but a lone board above ~30,570 postings exceeds the envelope by
# design, and B43 measured that staging admission never consulted
# the resident corpus: at a 362.4 MiB corpus a 100k lone board
# peaks the database near 445 MiB, bypassing the 400 MiB contract.
# Option (a) closes that with E's authoritative S-1 footprint:
# the lone exception is admitted only against remaining headroom
# to the 340 MiB usable budget (the 400 MiB hard budget is the
# outer safety contract and is never bypassed), with the check
# and the reservation atomic under the budget lock.
#
# B48 read contract (B reads, E provides): storage_footprint_snapshot
# exposes resident_bytes + outstanding_reservation_bytes +
# measured_at; B48 headroom = 400 MiB - (resident + outstanding +
# candidate projected peak). E's binding admission cap is stricter:
# remaining headroom to usable_bytes (340 MiB). Both are exposed
# below (hard_headroom_bytes / usable_headroom_bytes) so the two
# formulas cannot drift apart silently.
#
# Lock order (Gate C merged order): storage_budget_state is
# position 1 and is taken FIRST, before B's staging-bound lock
# (which slots with the rate_reservation family, position 4) and
# before any staging-relation lock. B must never hold its
# staging-bound lock while requesting the budget lock. The atomic
# token across the two locks is the E reservation row: E commits
# the reservation under the budget lock; B then admits staging
# rows under its staging-bound lock only for an active E
# reservation, so competing workers cannot double-reserve the
# same headroom (outstanding includes every active reservation).
#
# Deferral semantics (distinct, B48): storage_headroom = the
# board fits the lone cap in principle but current headroom
# (resident + outstanding) is insufficient; retry when headroom
# frees. oversized_blocked = the board cannot fit even if every
# outstanding reservation cleared at the current resident size;
# persistent non-fit, reported with supported_max_postings as
# the supported-size boundary. accounting_stale = fail-closed on
# missing/stale (>120 s lone bound)/drifted (>1 MiB) accounting.
# concurrency_deferred stays B's staging-lock domain (3-board
# limit); E never returns it.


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


# --- Integration safeguards: separate full-reconcile clock +
# shared operation reservations (section 57) --------------------
# Full-reconciliation evidence (pressure evaluation, pruning,
# per-relation decomposition) is stamped only by
# reconcile_storage_budget in relation_bytes._full_reconcile.
# refresh_lone_footprint never writes that marker, so the
# full-reconcile clock cannot be postponed by refreshes.
# Bootstrap fallback: a budget row written before section 57 has
# no marker; its full-reconcile age is then measured from
# measured_at (the pre-57 conflated clock) until the first full
# reconciliation stamps the marker. The fallback never applies
# once a marker exists.
#
# Storage-operation reservations (REINDEX maintenance workspace,
# prefix-index backfill transient) live in
# relation_bytes._op_reservations under the budget lock and are
# charged to reserved_bytes, so admission, staging, backfill and
# maintenance all draw on one accounted figure. They survive
# epoch resets: refresh leaves relation_bytes values intact
# (sweeping only expired ops), reconciliation carries the list
# forward like _deferred_overflow. Expiry is the crash backstop:
# a dead operation's bytes return to headroom exactly once, when
# the sweep removes its entry and decrements the counter in the
# same transaction.


def _relation_bytes_dict(budget: Any) -> dict[str, Any]:
    raw = getattr(budget, "relation_bytes", None)
    return dict(raw) if isinstance(raw, dict) else {}


# --- Resident semantics (section 59, B64 defect -09) ---------------
# measured_db_bytes is the physical pg_database_size at the epoch
# measurement instant, which INCLUDES staging-relation bytes for
# any partially staged board. Staged bytes are charged through
# reservations (lone: E ledger; normal: B envelope), so counting
# them in resident as well double-counts and wedges growth
# revalidation (B64: 100k board stuck at 98,000 staged postings).
# Every measurement (reconcile, refresh) therefore records the
# staging bytes measured at the same instant in
# relation_bytes._staging_bytes_at_measurement, and resident is
# always measured minus that figure: staging physical bytes are
# counted exactly once, via their charge. A budget row without
# the marker predates section 59 (or was seeded without a real
# measurement): its resident basis is inexact, accounted falls
# back to the conservative physical total (never understates),
# and the lone path fails closed until the next measurement
# stamps the marker (refresh on accounting_stale does exactly
# that, so liveness is restored through the B55 flow).


def staging_bytes_at_measurement(budget: Any) -> int | None:
    """Staging bytes excluded from resident, or None pre-marker."""
    raw = _relation_bytes_dict(budget).get("_staging_bytes_at_measurement")
    try:
        return max(int(raw), 0) if raw is not None else None
    except (TypeError, ValueError):
        return None


def resident_bytes(budget: Any) -> int:
    """Resident (non-staging) bytes at the epoch measurement.

    Exact when the staging marker exists; legacy rows without it
    fall back to the physical total, which overstates resident
    by any staged bytes present at measurement (conservative:
    headroom is understated, never overstated).
    """
    measured = int(budget.measured_db_bytes)
    staging = staging_bytes_at_measurement(budget)
    if staging is None:
        return measured
    return max(measured - staging, 0)


async def _measure_staging_bytes(session: AsyncSession) -> int:
    """Live staging-relation bytes (0 when relations are absent)."""
    rows = (
        await session.execute(
            _RELATION_SIZES_SQL, {"names": list(STAGING_RELATION_NAMES)}
        )
    ).all()
    return sum(int(row.bytes) for row in rows)


def full_reconcile_at(budget: Any) -> datetime | None:
    """Last full-reconciliation stamp, or None pre-marker (bootstrap)."""
    marker = _relation_bytes_dict(budget).get("_full_reconcile")
    if isinstance(marker, dict) and marker.get("at"):
        try:
            return datetime.fromisoformat(str(marker["at"]))
        except ValueError:
            return None
    return None


def full_reconcile_age_s(budget: Any, now: datetime) -> float:
    """Age of full-reconciliation evidence (bootstrap: measured_at)."""
    stamp = full_reconcile_at(budget)
    if stamp is None:
        stamp = budget.measured_at
    return (now - stamp).total_seconds()


def full_reconcile_stale(budget: Any, now: datetime, config: AdmissionConfig) -> bool:
    return full_reconcile_age_s(budget, now) > config.full_reconcile_stale_after_s


def _op_reservations(budget: Any) -> list[dict[str, Any]]:
    raw = _relation_bytes_dict(budget).get("_op_reservations")
    if not isinstance(raw, list):
        return []
    return [dict(op) for op in raw if isinstance(op, dict)]


def _op_active(op: dict[str, Any], now: datetime) -> bool:
    try:
        expires = datetime.fromisoformat(str(op["expires_at"]))
        return int(op["bytes"]) > 0 and expires > now
    except (KeyError, TypeError, ValueError):
        return False


def op_reservation_bytes(budget: Any, now: datetime) -> int:
    """Active storage-operation reservation bytes (expiry-aware)."""
    return sum(
        int(op["bytes"]) for op in _op_reservations(budget) if _op_active(op, now)
    )


def _sweep_op_reservations(
    budget: Any, now: datetime
) -> tuple[list[dict[str, Any]], int]:
    """Split op reservations into (kept active, swept bytes).

    Pure: callers persist the kept list and decrement
    reserved_bytes by the swept bytes in the same transaction,
    so an expired operation's bytes return exactly once.
    Malformed entries are swept at zero charge (they were never
    counted by op_reservation_bytes).
    """
    kept: list[dict[str, Any]] = []
    swept = 0
    for op in _op_reservations(budget):
        if _op_active(op, now):
            kept.append(op)
        else:
            try:
                swept += max(int(op.get("bytes") or 0), 0)
            except (TypeError, ValueError):
                pass
    return kept, swept


def prefix_backfill_transient_bytes(jobs: int) -> int:
    """Prefix-index backfill transient charge (B55, estimated)."""
    if jobs < 0:
        raise ValueError("jobs must be nonnegative")
    return jobs * PREFIX_BACKFILL_TRANSIENT_BYTES_PER_JOB


@dataclass(frozen=True)
class StorageFootprintSnapshot:
    """B48 footprint interface over the S-1 accounting singleton.

    resident_bytes is the non-staging database size at the
    current epoch start: measured_db_bytes (physical
    pg_database_size) minus staging-relation bytes measured at
    the same instant (section 59) -- staged bytes are charged
    through reservations, so resident + outstanding counts
    staging physical bytes exactly once. outstanding is the
    ledger sum of charges not yet absorbed into the measured
    size (active unexpired reservations at estimate, committed
    reservations at their applied value); reconciliation absorbs
    committed bytes into resident and excludes them from
    outstanding. measured_at is the epoch measurement time.
    staging_bytes_excluded is the staging figure subtracted;
    resident_basis_exact is False for pre-marker rows, whose
    resident falls back to the physical total (conservative
    overstatement; the lone path fails closed on it).
    """

    resident_bytes: int
    outstanding_reservation_bytes: int
    measured_at: datetime
    epoch: int
    counter_drift_bytes: int
    reliable: bool
    staging_bytes_excluded: int = 0
    resident_basis_exact: bool = True
    # Separate full-reconciliation clock (section 57): when the
    # last full reconcile stamped its evidence, and its age at
    # snapshot time. Refreshes advance measured_at only.
    full_reconcile_at: datetime | None = None
    full_reconcile_age_s: float | None = None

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

    def full_reconcile_stale(self, config: AdmissionConfig) -> bool:
        """Full-reconcile evidence past its bound (section 57).

        A snapshot without reconcile-age evidence (constructed
        outside _footprint_from_budget) is treated as stale:
        missing evidence is never freshness.
        """
        if self.full_reconcile_age_s is None:
            return True
        return self.full_reconcile_age_s > config.full_reconcile_stale_after_s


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
    # Storage-operation reservations share the ledger (section
    # 57): they count in outstanding and in the expected counter,
    # so the drift check stays exact with ops in flight.
    op_bytes = op_reservation_bytes(budget, now_ref)
    outstanding += op_bytes
    ledger_expected += op_bytes
    counter = (
        reserved_override
        if reserved_override is not None
        else int(budget.reserved_bytes)
    )
    drift = abs(counter - ledger_expected)
    staging = staging_bytes_at_measurement(budget)
    return StorageFootprintSnapshot(
        resident_bytes=resident_bytes(budget),
        outstanding_reservation_bytes=outstanding,
        measured_at=budget.measured_at,
        epoch=epoch,
        counter_drift_bytes=drift,
        reliable=drift <= config.ledger_drift_tolerance_bytes,
        staging_bytes_excluded=staging or 0,
        resident_basis_exact=staging is not None,
        full_reconcile_at=full_reconcile_at(budget),
        full_reconcile_age_s=full_reconcile_age_s(budget, now_ref),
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
    if (
        not snapshot.reliable
        or not snapshot.resident_basis_exact
        or snapshot.stale_for_lone(now, config)
        or snapshot.full_reconcile_stale(config)
    ):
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

    Sweeps expired admission reservations and expired storage-
    operation reservations (section 57) in the caller's
    transaction, decrementing the counter once for both.
    Returns the total swept bytes so footprint drift is computed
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
    kept_ops, swept_op_bytes = _sweep_op_reservations(budget, now_ref)
    if swept_op_bytes or len(kept_ops) != len(_op_reservations(budget)):
        relation_bytes = _relation_bytes_dict(budget)
        relation_bytes["_op_reservations"] = kept_ops
        await session.execute(
            text(
                "UPDATE storage_budget_state "
                "SET relation_bytes = CAST(:rb AS jsonb), updated_at = now() "
                "WHERE id = 1"
            ),
            {"rb": _json_dumps(relation_bytes)},
        )
    swept_bytes += swept_op_bytes
    if swept_bytes:
        await session.execute(_ADJUST_RESERVED_SQL, {"delta": -swept_bytes})
    return swept_bytes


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


# Refresh updates only the measurement fields. relation_bytes is
# deliberately untouched: the per-relation decomposition is the
# full reconciliation's duty, and a refresh must not present a
# stale decomposition as current-epoch evidence.
_UPDATE_BUDGET_REFRESHED_SQL = text(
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
    """On-demand genuine re-measurement for the lone path (B55).

    The 120 s lone staleness bound is stricter than the 300 s
    reconciliation cadence, so between reconciliations the lone
    path would fail closed on age alone. B55 resolves this
    without relaxing freshness: on an accounting_stale deferral
    B calls this entry point once and retries the reservation.
    The refresh is a real measurement, never a timestamp touch:
    under the budget lock (merged-order position 1) it sweeps
    expired reservations, re-measures pg_database_size, absorbs
    committed reservations into the measured resident size
    (state -> reconciled), carries active reservations to the
    new epoch, and recomputes the reserved counter from the
    ledger -- the epoch-reset core of reconcile_storage_budget
    without pressure evaluation, artifacts, pruning, or the
    relation_bytes decomposition (full-reconcile duties; a
    refresh does not fake them).

    Coalescing: callers serialize on the budget lock, and a
    caller that finds the snapshot already fresh for the lone
    bound and reliable returns it without re-measuring, so at
    most one genuine refresh runs per staleness window. A
    missing budget singleton or a lock/statement timeout
    returns None (fail closed; no fabricated freshness) and
    writes nothing beyond the expiry sweep on the fresh path.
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
            if (
                not snapshot.stale_for_lone(now_ref, config)
                and snapshot.reliable
                and snapshot.resident_basis_exact
            ):
                await session.commit()
                return snapshot
            epoch_before = int(budget.epoch)
            ledger_expected = int(
                (
                    await session.execute(
                        _LEDGER_EXPECTED_SQL, {"epoch": epoch_before}
                    )
                ).scalar_one()
            )
            accounted_before = resident_bytes(budget) + ledger_expected
            measured = int((await session.execute(_DB_SIZE_SQL)).scalar_one())
            # Section 59: staging bytes at this same measurement
            # instant leave resident (charged via reservations);
            # drift is computed on the resident basis both sides.
            staging_now = await _measure_staging_bytes(session)
            resident_after = max(measured - staging_now, 0)
            drift = resident_after - accounted_before
            epoch_after = epoch_before + 1
            await session.execute(
                _RECONCILE_COMMITTED_SQL,
                {"epoch": epoch_before, "now_ref": now_ref},
            )
            await session.execute(
                _CARRY_ACTIVE_SQL,
                {"epoch": epoch_before, "new_epoch": epoch_after},
            )
            reserved_after = int(
                (
                    await session.execute(
                        _LEDGER_EXPECTED_SQL, {"epoch": epoch_after}
                    )
                ).scalar_one()
            )
            # Operation reservations survive the epoch reset
            # (section 57): expired ops sweep here, active ops
            # keep their charge in the recomputed counter. The
            # relation_bytes rewrite changes only the ops list;
            # decomposition and the full-reconcile marker keep
            # their values (a refresh never advances that clock).
            kept_ops, _swept_op_bytes = _sweep_op_reservations(budget, now_ref)
            op_bytes = sum(int(op["bytes"]) for op in kept_ops)
            reserved_after += op_bytes
            # Section 59: stamp the staging figure measured above
            # so resident excludes it from this epoch on. This is
            # measurement metadata at the refresh's own instant,
            # not decomposition evidence: per-relation values and
            # the full-reconcile marker keep their values.
            relation_bytes = _relation_bytes_dict(budget)
            relation_bytes["_op_reservations"] = kept_ops
            relation_bytes["_staging_bytes_at_measurement"] = staging_now
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET relation_bytes = CAST(:rb AS jsonb), "
                    "updated_at = now() WHERE id = 1"
                ),
                {"rb": _json_dumps(relation_bytes)},
            )
            await session.execute(
                _UPDATE_BUDGET_REFRESHED_SQL,
                {
                    "new_epoch": epoch_after,
                    "measured": measured,
                    "now_ref": now_ref,
                    "reserved": reserved_after,
                    "drift": drift,
                },
            )
            await session.commit()
            return StorageFootprintSnapshot(
                resident_bytes=resident_after,
                outstanding_reservation_bytes=reserved_after,
                measured_at=now_ref,
                epoch=epoch_after,
                counter_drift_bytes=0,
                reliable=True,
                staging_bytes_excluded=staging_now,
                resident_basis_exact=True,
                full_reconcile_at=full_reconcile_at(budget),
                full_reconcile_age_s=full_reconcile_age_s(budget, now_ref),
            )
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return None


@dataclass(frozen=True)
class StorageOperationReservation:
    """One combined-budget operation reservation outcome."""

    admitted: bool
    reservation_id: str | None
    kind: str
    charged_bytes: int
    accounted_after_bytes: int
    limit_bytes: int
    reason: str | None


# Growth operations (prefix backfill) draw on the usable budget
# like admission; maintenance workspace is borrowed against the
# hard budget and returned by reclamation, so it checks the
# hard ceiling (the 348 MiB trigger arithmetic already keeps
# staging at its floor during maintenance windows).
_MAINTENANCE_OPERATION_KINDS = frozenset({"reindex_maintenance"})


async def reserve_storage_operation(
    context: AdmissionContext,
    *,
    kind: str,
    bytes: int,
    ttl_s: int = STORAGE_OPERATION_TTL_S,
    now: datetime | None = None,
) -> StorageOperationReservation:
    """Reserve bytes for a storage operation in the shared ledger.

    Atomic under the budget lock (merged-order position 1):
    expired reservations and operations sweep first, then the
    operation is admitted only if the combined accounted figure
    (resident + admission/staging reservations + operation
    reservations + this charge) stays within its limit -- usable
    bytes for growth operations, the hard budget for maintenance
    workspace. Individually affordable operations therefore
    cannot jointly exceed the budget. A missing budget row or a
    timeout defers (admitted=False, reason accounting_stale);
    nothing is charged on deferral.
    """
    if bytes <= 0:
        raise ValueError("operation bytes must be positive")
    if ttl_s <= 0:
        raise ValueError("operation TTL must be positive")
    config = context.config
    now_ref = now if now is not None else datetime.now(UTC)
    limit = (
        config.hard_budget_bytes
        if kind in _MAINTENANCE_OPERATION_KINDS
        else config.usable_bytes
    )
    try:
        async with context.session_factory() as session:
            await _set_admission_timeouts(session)
            budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
            if budget is None:
                await session.rollback()
                return StorageOperationReservation(
                    admitted=False, reservation_id=None, kind=kind,
                    charged_bytes=0, accounted_after_bytes=0,
                    limit_bytes=limit, reason="accounting_stale",
                )
            # The sweep covers reservations + operations and
            # already decremented the counter; kept_ops is the
            # post-sweep active set.
            swept = await _sweep_expired_locked(session, budget, now_ref=now_ref)
            kept_ops = [
                op for op in _op_reservations(budget) if _op_active(op, now_ref)
            ]
            accounted = (
                resident_bytes(budget) + int(budget.reserved_bytes) - swept
            )
            if accounted + bytes > limit:
                await session.commit()
                return StorageOperationReservation(
                    admitted=False, reservation_id=None, kind=kind,
                    charged_bytes=0, accounted_after_bytes=accounted,
                    limit_bytes=limit, reason="storage_headroom",
                )
            reservation_id = uuid4().hex
            kept_ops.append(
                {
                    "id": reservation_id,
                    "kind": kind,
                    "bytes": int(bytes),
                    "created_at": now_ref.isoformat(),
                    "expires_at": (now_ref + timedelta(seconds=ttl_s)).isoformat(),
                    "worker_id": context.worker_id,
                }
            )
            relation_bytes = _relation_bytes_dict(budget)
            relation_bytes["_op_reservations"] = kept_ops
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET relation_bytes = CAST(:rb AS jsonb), updated_at = now() "
                    "WHERE id = 1"
                ),
                {"rb": _json_dumps(relation_bytes)},
            )
            await session.execute(
                _ADJUST_RESERVED_SQL, {"delta": int(bytes)}
            )
            await session.commit()
            return StorageOperationReservation(
                admitted=True, reservation_id=reservation_id, kind=kind,
                charged_bytes=int(bytes),
                accounted_after_bytes=accounted + int(bytes),
                limit_bytes=limit, reason=None,
            )
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return StorageOperationReservation(
            admitted=False, reservation_id=None, kind=kind,
            charged_bytes=0, accounted_after_bytes=0,
            limit_bytes=limit, reason="accounting_stale",
        )


async def release_storage_operation(
    context: AdmissionContext,
    *,
    reservation_id: str,
    now: datetime | None = None,
) -> bool:
    """Release an operation reservation exactly once (fenced by id).

    Returns False when the id is unknown or already released /
    swept (its bytes already returned); the counter decrements
    only on the release that removes the entry.
    """
    now_ref = now if now is not None else datetime.now(UTC)
    try:
        async with context.session_factory() as session:
            await _set_admission_timeouts(session)
            budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
            if budget is None:
                await session.rollback()
                return False
            kept_ops, swept_op_bytes = _sweep_op_reservations(budget, now_ref)
            released_bytes = 0
            remaining: list[dict[str, Any]] = []
            for op in kept_ops:
                if str(op.get("id")) == reservation_id and not released_bytes:
                    released_bytes = int(op["bytes"])
                else:
                    remaining.append(op)
            if not released_bytes and not swept_op_bytes:
                await session.rollback()
                return False
            relation_bytes = _relation_bytes_dict(budget)
            relation_bytes["_op_reservations"] = remaining
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET relation_bytes = CAST(:rb AS jsonb), updated_at = now() "
                    "WHERE id = 1"
                ),
                {"rb": _json_dumps(relation_bytes)},
            )
            await session.execute(
                _ADJUST_RESERVED_SQL,
                {"delta": -(released_bytes + swept_op_bytes)},
            )
            await session.commit()
            return bool(released_bytes)
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return False


async def _set_admission_timeouts(session: AsyncSession) -> None:
    await session.execute(text(f"SET LOCAL lock_timeout = {ADMISSION_LOCK_TIMEOUT_MS}"))
    await session.execute(
        text(f"SET LOCAL statement_timeout = {ADMISSION_STATEMENT_TIMEOUT_MS}")
    )


async def _resolve_approved_source_ids(
    session: AsyncSession, context: AdmissionContext
) -> set[UUID]:
    if context.approved_source_ids is not None:
        return {UUID(str(sid)) for sid in context.approved_source_ids}
    from jobindex.db.publication_recording import load_publication_policy
    from jobindex.db.search import resolve_approved_source_ids

    policy = await load_publication_policy(session)
    resolved = await resolve_approved_source_ids(session, policy)
    return {UUID(str(sid)) for sid in resolved}


def _fail_closed_plan(
    context: AdmissionContext,
    *,
    source_id: UUID,
    fetch_run_id: UUID | None,
    external_ids: list[str],
    existing_jobs: set[str],
    existing_occurrences: set[str],
    deferred: dict[str, datetime],
    probe_failed: bool,
) -> AdmissionPlan:
    decisions: dict[str, AdmissionDecision] = {}
    overflow_count = 0
    for ext in external_ids:
        if ext in existing_jobs:
            continue
        mismatch = ext in existing_occurrences
        # E-R02: without a budget row / live accounting the record
        # cap cannot be probed, so brand-new identities overflow
        # (per-run surfaced; cumulative accounting resumes with
        # accounting itself). Refreshes of recorded rows still
        # write: they cannot grow the table.
        overflow = not mismatch and ext not in deferred
        if overflow:
            overflow_count += 1
        decisions[ext] = AdmissionDecision(
            external_id=ext,
            admitted=False,
            reason=None if mismatch else DeferredReason.ACCOUNTING_STALE,
            deferred_representation=ext in deferred,
            first_deferred_at=deferred.get(ext),
            identity_mismatch=mismatch,
            overflow=overflow,
        )
    return AdmissionPlan(
        source_id=source_id,
        fetch_run_id=fetch_run_id,
        worker_id=context.worker_id,
        claim_token=context.claim_token,
        task_id=context.task_id,
        config=context.config,
        decisions=decisions,
        accounting_stale=True,
        probe_failed=probe_failed,
        accepted_count=len(external_ids),
        deferred_overflow=overflow_count,
        deferred_record_cap_bytes=deferred_record_cap(context.config),
    )


async def reserve_admission(
    context: AdmissionContext,
    *,
    source_id: UUID,
    fetch_run_id: UUID | None,
    external_ids: Collection[str],
    now: datetime | None = None,
    session: AsyncSession | None = None,
) -> AdmissionPlan:
    """Reserve admission bytes and decide the admitted set (design §3.4).

    Default mode runs in its own short transaction: existence/quota
    probes first (no locks), then the budget-row lock (position 1),
    lazy expiry sweep, fail-closed checks, decision, reservation
    insert (position 8) and the reserved-counter increment, then
    commit. Fail-closed outcomes (missing/stale/corrupt accounting,
    timeout) defer every new posting as ``accounting_stale``; updates
    and closures are never gated by the returned plan.

    With ``session`` (strategy worker), the same body runs inside a
    savepoint of the caller's transaction: the budget lock is then
    held until the caller's transaction resolves, which is acceptable
    for the short, deadline-bounded strategy execution and keeps the
    reservation atomic with the fence that owns the persist.
    """
    config = context.config
    now_ref = now if now is not None else datetime.now(UTC)
    ordered_ids = list(dict.fromkeys(external_ids))
    if not ordered_ids:
        return AdmissionPlan(
            source_id=source_id,
            fetch_run_id=fetch_run_id,
            worker_id=context.worker_id,
            claim_token=context.claim_token,
            task_id=context.task_id,
            config=config,
            accepted_count=0,
        )
    if session is not None:
        savepoint = await session.begin_nested()
        plan, rollback = await _reserve_admission_txn(
            context, session, source_id=source_id, fetch_run_id=fetch_run_id,
            ordered_ids=ordered_ids, now_ref=now_ref,
        )
        if rollback:
            await savepoint.rollback()
        else:
            await savepoint.commit()
        return plan
    async with context.session_factory() as own_session:
        plan, rollback = await _reserve_admission_txn(
            context, own_session, source_id=source_id, fetch_run_id=fetch_run_id,
            ordered_ids=ordered_ids, now_ref=now_ref,
        )
        if rollback:
            await own_session.rollback()
        else:
            await own_session.commit()
        return plan


async def _reserve_admission_txn(
    context: AdmissionContext,
    session: AsyncSession,
    *,
    source_id: UUID,
    fetch_run_id: UUID | None,
    ordered_ids: list[str],
    now_ref: datetime,
) -> tuple[AdmissionPlan, bool]:
    """Reserve body on a caller-managed session; returns (plan, rollback).

    Never commits: the wrapper commits its own session or releases the
    savepoint. ``rollback`` is True when the transaction/savepoint must
    roll back (missing budget row, timeout) so fail-closed plans carry
    no partial writes.
    """
    config = context.config
    existing_jobs: set[str] = set()
    existing_occurrences: set[str] = set()
    deferred: dict[str, datetime] = {}
    try:
        await _set_admission_timeouts(session)
        source_row = (
            await session.execute(_SOURCE_ROW_SQL, {"sid": source_id})
        ).first()
        if source_row is None:
            raise ValueError(f"admission source {source_id} does not exist")
        tier = str(source_row.refresh_tier)
        existing_jobs = set(
            (await session.execute(
                _PROBE_JOBS_SQL, {"sid": source_id, "ids": ordered_ids}
            )).scalars()
        )
        existing_occurrences = set(
            (await session.execute(
                _PROBE_OCCURRENCES_SQL, {"sid": source_id, "ids": ordered_ids}
            )).scalars()
        )
        deferred = {
            row.origin_external_id: row.first_deferred_at
            for row in (
                await session.execute(
                    _PROBE_DEFERRED_SQL, {"sid": source_id, "ids": ordered_ids}
                )
            ).all()
        }
        count_started = time.monotonic()
        counts = (
            await session.execute(_SOURCE_COUNTS_SQL, {"sid": source_id})
        ).one()
        source_count_ms = (time.monotonic() - count_started) * 1000.0
        weighted = 0.0
        for row in (await session.execute(_VALIDATED_WEIGHTED_SQL)).all():
            weighted += QUOTA_MULTIPLIERS.get(str(row.refresh_tier), 1.0) * int(row.n)
        approved_ids = await _resolve_approved_source_ids(session, context)
        pressure = await tombstone_pressure(session)
        tombstone_bytes = int(pressure["total_bytes"])
        p_band = pressure_band(tombstone_bytes, config)

        budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
        if budget is None:
            return (
                _fail_closed_plan(
                    context, source_id=source_id, fetch_run_id=fetch_run_id,
                    external_ids=ordered_ids, existing_jobs=existing_jobs,
                    existing_occurrences=existing_occurrences, deferred=deferred,
                    probe_failed=False,
                ),
                True,
            )
        swept = list(
            (
                await session.execute(
                    _SWEEP_EXPIRED_RESERVATIONS_SQL, {"now_ref": now_ref}
                )
            ).scalars()
        )
        swept_bytes = sum(int(v) for v in swept)
        epoch = int(budget.epoch)
        ledger_expected = int(
            (await session.execute(_LEDGER_EXPECTED_SQL, {"epoch": epoch})).scalar_one()
        )
        # Storage-operation reservations (section 57) share the
        # counter: sweep expired ops in this transaction and
        # count active ops in the expected sum, so combined
        # admission + backfill + maintenance charges stay exact.
        kept_ops, swept_op_bytes = _sweep_op_reservations(budget, now_ref)
        if swept_op_bytes or len(kept_ops) != len(_op_reservations(budget)):
            relation_bytes = _relation_bytes_dict(budget)
            relation_bytes["_op_reservations"] = kept_ops
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET relation_bytes = CAST(:rb AS jsonb), updated_at = now() "
                    "WHERE id = 1"
                ),
                {"rb": _json_dumps(relation_bytes)},
            )
        op_bytes = sum(int(op["bytes"]) for op in kept_ops)
        ledger_expected += op_bytes
        swept_bytes += swept_op_bytes
        reserved_bytes = int(budget.reserved_bytes) - swept_bytes
        counter_drift = abs(reserved_bytes - ledger_expected)
        if reserved_bytes < 0:
            # Counter corruption severe enough to violate the
            # non-negative CHECK on decrement: repair the counter
            # to the ledger sum so admission can fail closed
            # cleanly instead of crashing (drift is still recorded
            # and this admission still defers).
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET reserved_bytes = :v, "
                    "updated_at = now() WHERE id = 1"
                ),
                {"v": ledger_expected},
            )
            reserved_bytes = ledger_expected
        elif swept_bytes:
            await session.execute(_ADJUST_RESERVED_SQL, {"delta": -swept_bytes})
        measured_at = budget.measured_at
        stale = (now_ref - measured_at).total_seconds() > config.accounting_stale_after_s
        # Separate full-reconcile clock (section 57): refreshes
        # advance measured_at but never this clock, so stale
        # pressure/pruning/decomposition evidence fails closed
        # here even when the measurement clock looks fresh.
        reconcile_stale = full_reconcile_stale(budget, now_ref, config)
        fail_closed = (
            stale
            or reconcile_stale
            or counter_drift > config.ledger_drift_tolerance_bytes
        )
        accounted = resident_bytes(budget) + reserved_bytes
        band = gate_a_band(accounted)
        ceiling = gate_a_ceiling(band, tier, config)
        if p_band is PressureBand.OVER_HARD:
            ceiling = None
        source_inflight = int(
            (
                await session.execute(
                    _SOURCE_INFLIGHT_SQL, {"epoch": epoch, "sid": source_id}
                )
            ).scalar_one()
        )
        # Retained bytes use the same conservative basis as the
        # admission estimate (E-R01): safety factor over job +
        # effective skill + occurrence + one change event per
        # retained job + deferred tombstones. The pre-Phase-4 raw
        # sum (no safety factor, no event term, unmeasured-zero
        # skill) understated retained bytes and let the source
        # quota bind late. Churn is per-run transient and is not
        # charged on retained stock.
        source_retained_est = math.ceil(
            (
                int(counts.jobs)
                * (
                    config.job_row_bytes
                    + config.effective_skill_bytes_per_job
                    + config.change_event_bytes
                )
                + int(counts.occurrences) * config.occurrence_bytes
                + int(counts.active_deferred) * config.deferred_tombstone_bytes
            )
            * config.safety_factor
        )
        multiplier = QUOTA_MULTIPLIERS.get(tier, 1.0)
        if config.source_quota_bytes_override is not None:
            quota = config.source_quota_bytes_override
            base_share = quota / multiplier if multiplier else float(quota)
        else:
            weighted = max(weighted, multiplier)
            base_share = config.usable_bytes / weighted
            quota = int(base_share * multiplier)
        tightening = pressure_tightening_factor(
            p_band, approved=source_id in approved_ids
        )
        quota = int(quota * tightening)

        new_ids = [ext for ext in ordered_ids if ext not in existing_jobs]
        mismatches = {ext for ext in new_ids if ext in existing_occurrences}
        deferred_order = sorted(
            (ext for ext in new_ids if ext in deferred and ext not in mismatches),
            key=lambda ext: (deferred[ext], ext),
        )
        brand_new = [
            ext for ext in new_ids if ext not in deferred and ext not in mismatches
        ]
        marginal = _admitted_marginal_bytes(config)
        global_available = (ceiling - accounted) if ceiling is not None else 0
        source_available = quota - source_retained_est - source_inflight
        decisions: dict[str, AdmissionDecision] = {}
        admitted_est = 0
        admitted_count = 0
        recorded_deferred = 0
        overflow_count = 0
        # E-R02 record-cap probe under the budget lock (position 1
        # held; plain reads take no row locks). Estimated retained
        # tombstone bytes include in-flight reserved deferred rows
        # so concurrent reserves cannot jointly overshoot the cap.
        cap_row = (
            await session.execute(_TOMBSTONE_RECORD_CAP_SQL, {"epoch": epoch})
        ).one()
        record_cap = deferred_record_cap(config)
        tombstone_est = tombstone_estimated_bytes(
            closed_rows=int(cap_row.closed_rows),
            deferred_rows=int(cap_row.deferred_rows),
            inflight_deferred=int(cap_row.inflight_deferred),
            config=config,
        )
        tombstone_est_before = tombstone_est
        deferred_charge = _deferred_row_charge(config)
        # The Gate A ceiling and the source quota bind admitted job
        # bytes. Deferred tombstone charges are still charged to
        # the reservation (budget-visible in reserved_bytes) and
        # count in future source-retained estimates, but they do
        # not block admission. E-R02 bounds deferred growth itself:
        # a refresh of a recorded row always succeeds (no growth),
        # a new row is recorded only while estimated tombstone
        # bytes stay within the record cap (default: the frozen
        # hard cap), and beyond the cap the denial is explicit
        # overflow accounting instead of an unbounded row write.
        # Persist never fails on overflow (T-S2-03 intent kept:
        # the write succeeds as row or as accounted overflow).
        for ext in deferred_order + brand_new:
            is_deferred = ext in deferred
            if fail_closed:
                admitted = False
                reason = DeferredReason.ACCOUNTING_STALE
            else:
                global_ok = (
                    ceiling is not None and admitted_est + marginal <= global_available
                )
                source_ok = admitted_est + marginal <= source_available
                admitted = global_ok and source_ok
                reason = (
                    DeferredReason.GLOBAL_BUDGET
                    if (not global_ok and (source_ok or global_available <= source_available))
                    else DeferredReason.SOURCE_QUOTA
                )
            if admitted:
                admitted_est += marginal
                admitted_count += 1
                decisions[ext] = AdmissionDecision(
                    external_id=ext, admitted=True,
                    deferred_representation=is_deferred,
                    first_deferred_at=deferred.get(ext),
                )
                continue
            overflow = False
            if is_deferred:
                recorded_deferred += 1
            elif tombstone_est + deferred_charge <= record_cap:
                tombstone_est += deferred_charge
                recorded_deferred += 1
            else:
                overflow = True
                overflow_count += 1
            decisions[ext] = AdmissionDecision(
                external_id=ext, admitted=False, reason=reason,
                deferred_representation=is_deferred,
                first_deferred_at=deferred.get(ext),
                overflow=overflow,
            )
        for ext in mismatches:
            decisions[ext] = AdmissionDecision(
                external_id=ext, admitted=False, identity_mismatch=True,
                deferred_representation=ext in deferred,
                first_deferred_at=deferred.get(ext),
            )
        deferred_count = recorded_deferred
        est_bytes = estimate_admission_bytes(
            new_jobs=admitted_count,
            new_occurrences=admitted_count,
            deferred=deferred_count,
            accepted_count=len(ordered_ids),
            config=config,
        )
        reservation_id = int(
            (
                await session.execute(
                    _INSERT_RESERVATION_SQL,
                    {
                        "sid": source_id,
                        "run_id": fetch_run_id if context.fetch_run_committed else None,
                        "worker_id": context.worker_id,
                        "claim_token": context.claim_token,
                        "epoch": epoch,
                        "est_jobs": admitted_count,
                        "est_occ": admitted_count,
                        "est_deferred": deferred_count,
                        "est_bytes": est_bytes,
                        "now_ref": now_ref,
                        "ttl_s": config.reservation_ttl_s,
                    },
                )
            ).scalar_one()
        )
        await session.execute(_ADJUST_RESERVED_SQL, {"delta": est_bytes})
        plan = AdmissionPlan(
            source_id=source_id,
            fetch_run_id=fetch_run_id,
            worker_id=context.worker_id,
            claim_token=context.claim_token,
            task_id=context.task_id,
            config=config,
            decisions=decisions,
            reservation_id=reservation_id,
            epoch=epoch,
            accounted_before_bytes=accounted,
            band=band,
            accounting_stale=fail_closed,
            est_new_jobs=admitted_count,
            est_new_occurrences=admitted_count,
            est_deferred=deferred_count,
            est_bytes=est_bytes,
            accepted_count=len(ordered_ids),
            source_retained_est_bytes=source_retained_est,
            source_inflight_bytes=source_inflight,
            source_quota_bytes=quota,
            global_ceiling_bytes=ceiling if ceiling is not None else accounted,
            source_count_ms=source_count_ms,
            pressure_band=p_band,
            tombstone_bytes=tombstone_bytes,
            deferred_overflow=overflow_count,
            tombstone_est_bytes=tombstone_est,
            deferred_record_cap_bytes=record_cap,
            quota_snapshot={
                "tier": tier,
                "multiplier": multiplier,
                "base_share_bytes": int(base_share),
                "weighted_source_count": weighted,
                "quota_bytes": quota,
                "tightening_factor": tightening,
                "approved_source": source_id in approved_ids,
                "accounted_bytes": accounted,
                "band": str(band),
                "pressure_band": str(p_band),
                "tombstone_bytes": tombstone_bytes,
                "tombstone_caps_frozen": True,
                "u6_option": "A",
                "source_retained_est_bytes": source_retained_est,
                "source_inflight_bytes": source_inflight,
                "counter_drift_bytes": counter_drift,
                "accounting_stale": fail_closed,
                "deferred_record_cap_bytes": record_cap,
                "tombstone_est_bytes_before": tombstone_est_before,
                "deferred_row_charge_bytes": deferred_charge,
                "deferred_overflow": overflow_count,
            },
            reserved_monotonic=time.monotonic(),
        )
        return plan, False
    except DBAPIError as exc:
        if not _is_timeout(exc):
            raise
        return (
            _fail_closed_plan(
                context, source_id=source_id, fetch_run_id=fetch_run_id,
                external_ids=ordered_ids, existing_jobs=existing_jobs,
                existing_occurrences=existing_occurrences, deferred=deferred,
                probe_failed=not existing_jobs and not existing_occurrences and not deferred,
            ),
            True,
        )



async def true_up_reservation(
    session: AsyncSession,
    plan: AdmissionPlan,
    *,
    actual_new_jobs: int,
    actual_new_occurrences: int,
    actual_deferred: int,
    accepted_count: int,
    actual_deferred_overflow: int = 0,
    now: datetime | None = None,
) -> bool:
    """Fenced exactly-once true-up inside the persist transaction.

    Touches only the reservation row (lock position 8). Returns False
    when the reservation is no longer active (expired/released/already
    trued up) or the claim token does not match; persist integration
    treats False as a persist abort so unaccounted jobs never commit.
    """
    if plan.reservation_id is None:
        return True
    now_ref = now if now is not None else datetime.now(UTC)
    actual_bytes = estimate_admission_bytes(
        new_jobs=actual_new_jobs,
        new_occurrences=actual_new_occurrences,
        deferred=actual_deferred,
        accepted_count=accepted_count,
        config=plan.config,
    )
    row = (
        await session.execute(
            _TRUE_UP_SQL,
            {
                "rid": plan.reservation_id,
                "claim_token": plan.claim_token,
                "now_ref": now_ref,
                "actual_jobs": actual_new_jobs,
                "actual_occ": actual_new_occurrences,
                "actual_bytes": actual_bytes,
            },
        )
    ).first()
    if row is None:
        return False
    plan.actual_new_jobs = actual_new_jobs
    plan.actual_new_occurrences = actual_new_occurrences
    plan.actual_deferred = actual_deferred
    plan.actual_deferred_overflow = actual_deferred_overflow
    plan.actual_bytes = actual_bytes
    if plan.reserved_monotonic is not None:
        plan.persist_duration_ms = (time.monotonic() - plan.reserved_monotonic) * 1000.0
    return True


async def apply_reservation_delta(
    context: AdmissionContext, plan: AdmissionPlan, *, now: datetime | None = None
) -> bool:
    """Post-commit micro-transaction: apply actual-est to reserved_bytes.

    Idempotent via ``delta_applied_at``; locks budget (1) then the
    reservation (8). Returns True when the delta is applied or was
    already applied/absorbed by reconciliation.
    """
    if plan.reservation_id is None:
        return True
    now_ref = now if now is not None else datetime.now(UTC)
    async with context.session_factory() as session:
        await _set_admission_timeouts(session)
        await session.execute(_BUDGET_LOCK_SQL)
        row = (
            await session.execute(_LOCK_RESERVATION_SQL, {"rid": plan.reservation_id})
        ).first()
        if row is None:
            await session.rollback()
            return False
        if row.delta_applied_at is not None or row.state == "reconciled":
            await session.commit()
            return True
        if row.state != "committed":
            await session.rollback()
            return False
        applied = (
            await session.execute(
                _APPLY_DELTA_SQL,
                {"rid": plan.reservation_id, "claim_token": plan.claim_token,
                 "now_ref": now_ref},
            )
        ).first()
        if applied is None:
            await session.rollback()
            return False
        delta = int(row.actual_bytes) - int(row.est_bytes)
        if delta:
            await session.execute(_ADJUST_RESERVED_SQL, {"delta": delta})
        overflow = (
            plan.actual_deferred_overflow
            if plan.actual_deferred_overflow is not None
            else plan.deferred_overflow
        )
        if overflow:
            # E-R02 explicit overflow accounting, exactly once with
            # the fenced delta application: cumulative presentations
            # in budget state (O(1) storage), reserve-attributed
            # reason breakdown. Reconciliation carries the block
            # forward; artifacts surface it.
            budget = (
                await session.execute(
                    text(
                        "SELECT relation_bytes FROM storage_budget_state "
                        "WHERE id = 1 FOR UPDATE"
                    )
                )
            ).first()
            relation_bytes: dict[str, Any] = {}
            if budget is not None and isinstance(budget.relation_bytes, dict):
                relation_bytes = dict(budget.relation_bytes)
            block = dict(relation_bytes.get("_deferred_overflow") or {})
            by_reason = dict(block.get("by_reason") or {})
            for decision in plan.decisions.values():
                if decision.overflow and decision.reason is not None:
                    key = str(decision.reason)
                    by_reason[key] = int(by_reason.get(key) or 0) + 1
            block["presentations"] = int(block.get("presentations") or 0) + int(overflow)
            block["by_reason"] = by_reason
            block.setdefault("first_at", now_ref.isoformat())
            block["last_at"] = now_ref.isoformat()
            block["record_cap_bytes"] = plan.deferred_record_cap_bytes
            relation_bytes["_deferred_overflow"] = block
            await session.execute(
                text(
                    "UPDATE storage_budget_state "
                    "SET relation_bytes = CAST(:rb AS jsonb), updated_at = now() "
                    "WHERE id = 1"
                ),
                {"rb": _json_dumps(relation_bytes)},
            )
        await session.commit()
        return True


async def release_reservation(
    context: AdmissionContext, plan: AdmissionPlan, *, now: datetime | None = None
) -> bool:
    """Release an active reservation after a persist rollback/failure."""
    if plan.reservation_id is None:
        return True
    now_ref = now if now is not None else datetime.now(UTC)
    async with context.session_factory() as session:
        await _set_admission_timeouts(session)
        await session.execute(_BUDGET_LOCK_SQL)
        row = (
            await session.execute(_LOCK_RESERVATION_SQL, {"rid": plan.reservation_id})
        ).first()
        if row is None or row.state != "active":
            await session.rollback()
            return row is not None and row.state in ("released", "expired")
        released = (
            await session.execute(
                _RELEASE_RESERVATION_SQL,
                {"rid": plan.reservation_id, "claim_token": plan.claim_token,
                 "now_ref": now_ref},
            )
        ).first()
        if released is None:
            await session.rollback()
            return False
        await session.execute(_ADJUST_RESERVED_SQL, {"delta": -int(row.est_bytes)})
        await session.commit()
        return True


async def ensure_fresh_accounting(
    context: AdmissionContext,
    *,
    now: datetime | None = None,
    session: AsyncSession | None = None,
) -> bool:
    """Reconcile once when accounting is stale; True when fresh after.

    Worker entry points call this before ingestion so a lapsed
    reconciliation cadence self-heals (epoch reset, design §3.6)
    instead of deferring a whole run. Direct reserve_admission calls
    keep the fail-closed stale semantics (T-S1-03): this helper is an
    operational cadence guard, not an admission bypass. A missing
    budget row stays fail-closed (returns False; reserve defers).
    """
    now_ref = now if now is not None else datetime.now(UTC)
    if session is not None:
        budget = (await session.execute(_BUDGET_READ_SQL)).first()
    else:
        async with context.session_factory() as own_session:
            budget = (await own_session.execute(_BUDGET_READ_SQL)).first()
    if budget is None:
        return False
    stale = (now_ref - budget.measured_at).total_seconds() > context.config.accounting_stale_after_s
    if not stale:
        return True
    await reconcile_storage_budget(
        context.session_factory, config=context.config, now=now_ref, session=session
    )
    return True


async def finalize_admission(
    context: AdmissionContext,
    plan: AdmissionPlan | None,
    *,
    committed: bool,
    now: datetime | None = None,
) -> bool:
    """Caller hook after the persist transaction resolves.

    ``plan=None`` (no reservation was made, e.g. a claim fence on an
    empty listing) is a no-op success.
    """
    if plan is None:
        return True
    if committed:
        return await apply_reservation_delta(context, plan, now=now)
    return await release_reservation(context, plan, now=now)


# --- S-4 deferred lifecycle (design §6) -------------------------------------

_RECORD_DEFERRED_SQL = text(
    """
    INSERT INTO job_tombstone (
        origin_source_id, origin_external_id, kind, state,
        content_hash, description_hash,
        first_deferred_at, last_seen_at, last_seen_run_id, seen_count,
        deferred_reason, quota_snapshot, expires_at
    ) VALUES (
        :sid, :ext, 'quota_deferred', 'active',
        :content_hash, :description_hash,
        CAST(:now_ref AS timestamptz), CAST(:now_ref AS timestamptz),
        CAST(:run_id AS uuid), 1,
        :reason, CAST(:quota_snapshot AS jsonb),
        CAST(:now_ref AS timestamptz)
            + make_interval(days => CAST(:horizon_days AS integer))
    )
    ON CONFLICT (origin_source_id, origin_external_id, kind) DO UPDATE SET
        state = 'active',
        content_hash = EXCLUDED.content_hash,
        description_hash = EXCLUDED.description_hash,
        first_deferred_at = CASE WHEN job_tombstone.state = 'active'
            THEN job_tombstone.first_deferred_at ELSE EXCLUDED.first_deferred_at END,
        last_seen_at = EXCLUDED.last_seen_at,
        last_seen_run_id = EXCLUDED.last_seen_run_id,
        seen_count = CASE WHEN job_tombstone.state = 'active'
            THEN job_tombstone.seen_count + 1 ELSE 1 END,
        deferred_reason = EXCLUDED.deferred_reason,
        quota_snapshot = EXCLUDED.quota_snapshot,
        admitted_job_id = NULL,
        admitted_at = NULL,
        cluster_id = NULL,
        expires_at = EXCLUDED.expires_at,
        updated_at = now()
    RETURNING origin_external_id
    """
)

_EXPIRE_VANISH_SQL = text(
    """
    UPDATE job_tombstone
    SET state = 'expired', updated_at = now()
    WHERE origin_source_id = :sid
      AND kind = 'quota_deferred'
      AND state = 'active'
      AND NOT (origin_external_id = ANY(CAST(:seen AS text[])))
      AND last_seen_at < CAST(:now_ref AS timestamptz)
          - make_interval(secs => CAST(:threshold_s AS double precision))
    RETURNING origin_external_id
    """
).bindparams(bindparam("seen", type_=ARRAY(Text())))

_SCHEDULE_DEFERRED_ALL_SQL = text(
    """
    UPDATE source
    SET next_due_at = LEAST(next_due_at, CAST(:due AS timestamptz))
    WHERE EXISTS (
        SELECT 1 FROM job_tombstone t
        WHERE t.origin_source_id = source.id
          AND t.kind = 'quota_deferred' AND t.state = 'active'
    )
    RETURNING id
    """
)
_SCHEDULE_DEFERRED_SOME_SQL = text(
    """
    UPDATE source
    SET next_due_at = LEAST(next_due_at, CAST(:due AS timestamptz))
    WHERE id IN :ids
      AND EXISTS (
        SELECT 1 FROM job_tombstone t
        WHERE t.origin_source_id = source.id
          AND t.kind = 'quota_deferred' AND t.state = 'active'
      )
    RETURNING id
    """
).bindparams(bindparam("ids", expanding=True))

_DEFERRED_REPORT_SQL = text(
    """
    SELECT origin_source_id, deferred_reason, count(*) AS n,
           min(first_deferred_at) AS oldest_first_deferred_at
    FROM job_tombstone
    WHERE kind = 'quota_deferred' AND state = 'active'
    GROUP BY origin_source_id, deferred_reason
    ORDER BY origin_source_id, deferred_reason
    """
)


async def record_deferred_posting(
    session: AsyncSession,
    *,
    plan: AdmissionPlan,
    external_id: str,
    content_hash: bytes,
    description_hash: bytes | None,
    fetch_run_id: UUID | None,
    now: datetime,
) -> None:
    """Write/refresh the quota_deferred tombstone for a denied posting.

    Runs inside the persist transaction at lock position 7. A denied
    re-presentation of an evicted identity writes only this row; the
    closed_evicted row is untouched (T-S4-08). Re-deferral preserves
    first_deferred_at (oldest-first fairness) and refreshes the
    reason/snapshot/horizon.
    """
    decision = plan.decision_for(external_id, is_existing=False)
    if decision.overflow:
        # E-R02: beyond the record cap the denial is overflow
        # accounting (counted at finalize), never a row write.
        return
    reason = decision.reason or DeferredReason.GLOBAL_BUDGET
    snapshot = dict(plan.quota_snapshot)
    snapshot["deferred_reason"] = str(reason)
    await session.execute(
        _RECORD_DEFERRED_SQL,
        {
            "sid": plan.source_id,
            "ext": external_id,
            "content_hash": content_hash,
            "description_hash": description_hash,
            "now_ref": now,
            "run_id": fetch_run_id,
            "reason": str(reason),
            "quota_snapshot": _json_dumps(snapshot),
            "horizon_days": DEFERRED_HORIZON_DAYS,
        },
    )


def _json_dumps(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


async def expire_deferred_for_complete_listing(
    session: AsyncSession,
    *,
    source_id: UUID,
    seen_external_ids: Collection[str],
    refresh_tier: str,
    now: datetime,
) -> int:
    """Vanish-rule expiry on a complete listing (design §6.4).

    Callers invoke this only for provably complete listings; absence
    from an incomplete listing expires nothing (T-S4-03). Returns the
    number expired in this run (fetch_run deferred_expired counter).
    """
    rows = list(
        (
            await session.execute(
                _EXPIRE_VANISH_SQL,
                {
                    "sid": source_id,
                    "seen": list(seen_external_ids),
                    "now_ref": now,
                    "threshold_s": vanish_threshold_s(refresh_tier),
                },
            )
        ).scalars()
    )
    return len(rows)


async def schedule_deferred_reconsideration(
    session: AsyncSession,
    *,
    source_ids: Collection[UUID] | None = None,
    now: datetime | None = None,
) -> list[UUID]:
    """Pull next_due_at forward for sources with active deferrals.

    Quota-freeing events (eviction commit, reconciliation reset, quota
    increase) schedule reconsideration; they never admit directly —
    admission requires re-presentation with fresh content (T-S4-04).
    """
    now_ref = now if now is not None else datetime.now(UTC)
    due = now_ref + timedelta(seconds=QUOTA_PULL_FORWARD_S)
    if source_ids is None:
        rows = list((await session.execute(_SCHEDULE_DEFERRED_ALL_SQL, {"due": due})).scalars())
    else:
        ids = list(source_ids)
        if not ids:
            return []
        rows = list(
            (await session.execute(_SCHEDULE_DEFERRED_SOME_SQL, {"due": due, "ids": ids})).scalars()
        )
    return [UUID(str(row)) for row in rows]


async def deferred_source_report(
    session: AsyncSession, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Active deferrals by source x reason for batch artifacts (S-4 §6.5)."""
    now_ref = now if now is not None else datetime.now(UTC)
    report: list[dict[str, Any]] = []
    for row in (await session.execute(_DEFERRED_REPORT_SQL)).all():
        oldest = row.oldest_first_deferred_at
        report.append(
            {
                "source_id": str(row.origin_source_id),
                "deferred_reason": row.deferred_reason,
                "active_deferred": int(row.n),
                "oldest_first_deferred_at": oldest.isoformat() if oldest else None,
                "oldest_deferred_age_s": (
                    (now_ref - oldest).total_seconds() if oldest else None
                ),
            }
        )
    return report


# --- S-2 pressure operation + reconciliation (design §4, §3.6) -------------

_RELATION_NAMES = (
    "job",
    "job_occurrence",
    "job_cluster",
    "job_tombstone",
    "storage_admission_reservation",
    "serverless_task_queue",
    "serverless_execution_log",
    "fetch_run",
    "change_event",
    # Gate C G3 (joint review Q5): decompose limiter drift instead of
    # lumping rate tables into the remainder. Guarded when absent
    # (pre-0026 schemas): _RELATION_SIZES_SQL only returns existing
    # relations and the reconcile body zero-fills missing names.
    "rate_domain",
    "rate_reservation",
    "rate_waiter",
    # B staging relations (section 59, B64 defect -09): decomposed
    # so resident accounting can exclude staged bytes, which are
    # charged through reservations instead. Guarded when absent
    # (pre-staging schemas zero-fill via _RELATION_SIZES_SQL).
    "ingest_staged_posting",
    "ingest_generation",
)
# Staging relations whose physical bytes are charged through
# reservations, never counted in resident (section 59).
STAGING_RELATION_NAMES = ("ingest_staged_posting", "ingest_generation")
_DB_SIZE_SQL = text("SELECT pg_database_size(current_database())")
_RELATION_SIZES_SQL = text(
    """
    SELECT relname, pg_total_relation_size(oid) AS bytes
    FROM pg_class
    WHERE relnamespace = 'public'::regnamespace AND relname = ANY(CAST(:names AS text[]))
    """
).bindparams(bindparam("names", type_=ARRAY(Text())))
_RECONCILE_COMMITTED_SQL = text(
    """
    UPDATE storage_admission_reservation
    SET state = 'reconciled',
        delta_applied_at = coalesce(delta_applied_at, CAST(:now_ref AS timestamptz))
    WHERE epoch = :epoch AND state = 'committed'
    RETURNING id
    """
)
_CARRY_ACTIVE_SQL = text(
    "UPDATE storage_admission_reservation SET epoch = :new_epoch "
    "WHERE epoch = :epoch AND state = 'active' RETURNING id"
)
_PRUNE_RESERVATIONS_SQL = text(
    """
    DELETE FROM storage_admission_reservation
    WHERE state IN ('reconciled', 'released', 'expired')
      AND coalesce(released_at, committed_at, created_at)
          < CAST(:now_ref AS timestamptz) - make_interval(days => CAST(:days AS integer))
    RETURNING id
    """
)
_PRUNE_DEFERRED_AUDIT_SQL = text(
    """
    DELETE FROM job_tombstone
    WHERE kind = 'quota_deferred'
      AND ((state = 'admitted' AND admitted_at < CAST(:cutoff AS timestamptz))
           OR (state = 'expired' AND updated_at < CAST(:cutoff AS timestamptz)))
    RETURNING origin_external_id
    """
)
# G4: retention_batch_log carries a documented 30 d retention
# (models.RetentionBatchLog) that no prune implemented. The CTE
# aggregates in one statement so the shed est_bytes_reclaimed of
# pruned rows can be carried into budget state: the artifact's
# shed-unreclaimed figure must not silently shrink when its
# batch-log evidence ages out.
_PRUNE_BATCH_LOG_SQL = text(
    """
    WITH del AS (
        DELETE FROM retention_batch_log
        WHERE created_at < CAST(:now_ref AS timestamptz)
            - make_interval(days => CAST(:days AS integer))
        RETURNING task_kind, est_bytes_reclaimed
    )
    SELECT count(*) AS pruned,
           coalesce(sum(est_bytes_reclaimed)
               FILTER (WHERE task_kind = 'tombstone_shed'), 0)
               AS shed_est_pruned
    FROM del
    """
)
_UPDATE_BUDGET_RECONCILED_SQL = text(
    """
    UPDATE storage_budget_state
    SET epoch = :new_epoch, measured_db_bytes = :measured,
        measured_at = CAST(:now_ref AS timestamptz),
        relation_bytes = CAST(:relation_bytes AS jsonb),
        reserved_bytes = :reserved, drift_bytes = :drift,
        drift_at = CAST(:now_ref AS timestamptz), updated_at = now()
    WHERE id = 1
    """
)
_AGE_BUCKET_SQL = text(
    """
    SELECT kind, state, shed_stage,
      CASE
        WHEN coalesce(closure_evidence_at, first_deferred_at, created_at)
             >= CAST(:now_ref AS timestamptz) - interval '90 days' THEN '0-90d'
        WHEN coalesce(closure_evidence_at, first_deferred_at, created_at)
             >= CAST(:now_ref AS timestamptz) - interval '365 days' THEN '90-365d'
        WHEN coalesce(closure_evidence_at, first_deferred_at, created_at)
             >= CAST(:now_ref AS timestamptz) - interval '2 years' THEN '1-2y'
        WHEN coalesce(closure_evidence_at, first_deferred_at, created_at)
             >= CAST(:now_ref AS timestamptz) - interval '3 years' THEN '2-3y'
        ELSE '>3y' END AS age_bucket,
      count(*) AS n
    FROM job_tombstone
    GROUP BY kind, state, shed_stage, age_bucket
    ORDER BY kind, state, shed_stage, age_bucket
    """
)
_RATES_SQL = text(
    """
    SELECT
      (SELECT count(*) FROM job_tombstone
        WHERE kind = 'closed_evicted'
          AND created_at >= CAST(:now_ref AS timestamptz) - interval '30 days')
        AS evictions_30d,
      (SELECT count(*) FROM job_tombstone
        WHERE kind = 'closed_evicted'
          AND created_at >= CAST(:now_ref AS timestamptz) - interval '7 days')
        AS evictions_7d,
      (SELECT count(*) FROM job_tombstone
        WHERE kind = 'quota_deferred'
          AND created_at >= CAST(:now_ref AS timestamptz) - interval '30 days')
        AS deferred_created_30d,
      (SELECT count(*) FROM job_tombstone
        WHERE kind = 'quota_deferred'
          AND created_at >= CAST(:now_ref AS timestamptz) - interval '7 days')
        AS deferred_created_7d,
      (SELECT count(*) FROM job_tombstone
        WHERE kind = 'closed_evicted' AND state = 'admitted'
          AND admitted_at >= CAST(:now_ref AS timestamptz) - interval '30 days')
        AS reposts_30d,
      (SELECT count(*) FROM job_tombstone t
        WHERE t.kind = 'closed_evicted' AND t.state = 'admitted'
          AND t.admitted_at >= CAST(:now_ref AS timestamptz) - interval '30 days'
          AND t.cluster_id IS NOT NULL
          AND EXISTS (SELECT 1 FROM job j WHERE j.cluster_id = t.cluster_id
                      AND j.status IN ('open', 'stale')))
        AS reposts_rejoined_30d
    """
)

_PRESSURE_RANK = {
    PressureBand.NORMAL: 0,
    PressureBand.WATCH: 1,
    PressureBand.PRESSURE: 2,
    PressureBand.OVER_SOFT: 3,
    PressureBand.OVER_HARD: 4,
}


@dataclass(frozen=True)
class PressureEvaluation:
    band: PressureBand
    tombstone_bytes: int
    artifact_due: bool
    trigger: str | None
    next_state: dict[str, Any]
    eviction_paused: bool
    admission_paused: bool
    lambda_hat_per_day: float | None = None
    lambda_7d_per_day: float | None = None
    growth_bytes_per_day: float | None = None
    projected_days_to_soft: float | None = None
    projected_days_to_hard: float | None = None
    sudden_growth: bool = False


def _projected_days_to_cap(
    tombstone_bytes: int, cap_bytes: int, growth_bytes_per_day: float | None
) -> float | None:
    if tombstone_bytes >= cap_bytes:
        return 0.0
    if growth_bytes_per_day is None or growth_bytes_per_day <= 0:
        return None
    return (cap_bytes - tombstone_bytes) / growth_bytes_per_day


def evaluate_pressure_transition(
    *,
    tombstone_bytes: int,
    config: AdmissionConfig,
    previous_state: Mapping[str, Any] | None,
    now: datetime,
    drift_breach: bool = False,
    lambda_hat_per_day: float | None = None,
    lambda_7d_per_day: float | None = None,
    growth_bytes_per_day: float | None = None,
) -> PressureEvaluation:
    """Pure S-2 band/hysteresis + growth-monitoring evaluation (§4.3/§4.5).

    One artifact per genuine band crossing: a threshold fires once,
    then re-arms only after bytes fall below 65% of that threshold.
    Monthly artifacts while at Pressure or above; drift breach always
    triggers. U-6 Option A growth surfacing: measured lambda_hat at or
    above 100/day, sudden 7d growth, or projected soft/hard arrival
    inside the review windows triggers a review before critical bands.
    Horizon values are never changed here (T-S2-06); unexpired
    closed_evicted rows are never deleted to meet the caps.
    """
    band = pressure_band(tombstone_bytes, config)
    prev = dict(previous_state or {})
    armed = dict(prev.get("armed") or {})
    thresholds = {
        "watch": config.tombstone_soft_cap_bytes * PRESSURE_WATCH_FRACTION,
        "pressure": config.tombstone_soft_cap_bytes * PRESSURE_PRESSURE_FRACTION,
        "over_soft": float(config.tombstone_soft_cap_bytes),
        "over_hard": float(config.tombstone_hard_cap_bytes),
    }
    for name, threshold in thresholds.items():
        if tombstone_bytes < threshold * HYSTERESIS_REARM_FRACTION:
            armed[name] = True
        armed.setdefault(name, True)
    projected_soft = _projected_days_to_cap(
        tombstone_bytes, config.tombstone_soft_cap_bytes, growth_bytes_per_day
    )
    projected_hard = _projected_days_to_cap(
        tombstone_bytes, config.tombstone_hard_cap_bytes, growth_bytes_per_day
    )
    sudden = bool(
        lambda_hat_per_day is not None
        and lambda_7d_per_day is not None
        and lambda_7d_per_day >= U6_EARLY_REVIEW_LAMBDA_PER_DAY
        and lambda_7d_per_day >= SUDDEN_GROWTH_MULTIPLIER * max(lambda_hat_per_day, 0.0)
        and lambda_7d_per_day > lambda_hat_per_day
    )
    # Growth-trigger hysteresis: re-arm only after the signal clears
    # the same 65% re-arm fraction used for band thresholds.
    if lambda_hat_per_day is None or lambda_hat_per_day < (
        U6_EARLY_REVIEW_LAMBDA_PER_DAY * HYSTERESIS_REARM_FRACTION
    ):
        armed["early_review_lambda"] = True
    if not sudden:
        armed["sudden_growth"] = True
    if projected_soft is None or projected_soft > (
        PROJECTED_SOFT_REVIEW_DAYS / HYSTERESIS_REARM_FRACTION
    ):
        armed["projected_soft"] = True
    if projected_hard is None or projected_hard > (
        PROJECTED_HARD_REVIEW_DAYS / HYSTERESIS_REARM_FRACTION
    ):
        armed["projected_hard"] = True
    for key in ("early_review_lambda", "sudden_growth", "projected_soft", "projected_hard"):
        armed.setdefault(key, True)
    trigger: str | None = None
    band_key = str(band)
    if drift_breach:
        trigger = "drift_breach"
    elif band is PressureBand.OVER_HARD and armed.get(band_key, True):
        trigger = f"band_entry:{band_key}"
        armed[band_key] = False
    elif (
        lambda_hat_per_day is not None
        and lambda_hat_per_day >= U6_EARLY_REVIEW_LAMBDA_PER_DAY
        and armed.get("early_review_lambda", True)
    ):
        trigger = "early_review_lambda"
        armed["early_review_lambda"] = False
    elif sudden and armed.get("sudden_growth", True):
        trigger = "sudden_growth"
        armed["sudden_growth"] = False
    elif (
        projected_soft is not None
        and 0 < projected_soft <= PROJECTED_SOFT_REVIEW_DAYS
        and armed.get("projected_soft", True)
    ):
        trigger = "projected_soft_cap"
        armed["projected_soft"] = False
    elif (
        projected_hard is not None
        and 0 < projected_hard <= PROJECTED_HARD_REVIEW_DAYS
        and armed.get("projected_hard", True)
    ):
        trigger = "projected_hard_cap"
        armed["projected_hard"] = False
    elif band in (PressureBand.WATCH, PressureBand.PRESSURE,
                  PressureBand.OVER_SOFT, PressureBand.OVER_HARD) and armed.get(band_key, True):
        trigger = f"band_entry:{band_key}"
        armed[band_key] = False
    last_artifact_at = prev.get("last_artifact_at")
    if trigger is None and _PRESSURE_RANK[band] >= _PRESSURE_RANK[PressureBand.PRESSURE]:
        if last_artifact_at is None:
            trigger = "monthly_pressure"
        else:
            last = datetime.fromisoformat(str(last_artifact_at))
            if (now - last).days >= PRESSURE_REVIEW_INTERVAL_DAYS:
                trigger = "monthly_pressure"
    next_state = {
        "last_band": band_key,
        "armed": armed,
        # G4: review-artifact history is append-only across
        # evaluations; rebuilding _s2 without it silently dropped
        # prior artifacts (and their pending decision slots).
        "artifact_history": list(prev.get("artifact_history") or []),
        # G4: shed est_bytes_reclaimed whose batch-log rows aged
        # out under the 30 d prune, carried so the artifact's
        # shed-unreclaimed total survives its evidence.
        "shed_unreclaimed_pruned_bytes": int(
            prev.get("shed_unreclaimed_pruned_bytes") or 0
        ),
        "last_artifact_at": now.isoformat() if trigger else last_artifact_at,
        "last_artifact_band": band_key if trigger else prev.get("last_artifact_band"),
        "last_trigger": trigger or prev.get("last_trigger"),
        "caps_frozen": True,
        "u6_option": "A",
        "early_review_lambda_per_day": U6_EARLY_REVIEW_LAMBDA_PER_DAY,
        "soft_cap_bytes": config.tombstone_soft_cap_bytes,
        "hard_cap_bytes": config.tombstone_hard_cap_bytes,
        "last_lambda_hat_per_day": lambda_hat_per_day,
        "last_lambda_7d_per_day": lambda_7d_per_day,
        "last_growth_bytes_per_day": growth_bytes_per_day,
        "last_projected_days_to_soft": projected_soft,
        "last_projected_days_to_hard": projected_hard,
        "last_sudden_growth": sudden,
    }
    # Carry the persisted artifact record across evaluations: callers
    # replace relation_bytes._s2 with next_state, so dropping these
    # keys here would reset the append-only history on every
    # reconcile/evaluation (E-R04).
    for key in ("artifact_history", "artifact_summary"):
        if key in prev:
            next_state[key] = prev[key]
    return PressureEvaluation(
        band=band,
        tombstone_bytes=tombstone_bytes,
        artifact_due=trigger is not None,
        trigger=trigger,
        next_state=next_state,
        eviction_paused=band is PressureBand.OVER_HARD,
        admission_paused=band is PressureBand.OVER_HARD,
        lambda_hat_per_day=lambda_hat_per_day,
        lambda_7d_per_day=lambda_7d_per_day,
        growth_bytes_per_day=growth_bytes_per_day,
        projected_days_to_soft=projected_soft,
        projected_days_to_hard=projected_hard,
        sudden_growth=sudden,
    )


async def tombstone_growth_metrics(
    session: AsyncSession, *, now: datetime
) -> dict[str, Any]:
    """Realized tombstone inflow/growth metrics for U-6 monitoring.

    lambda_hat is the trailing-30d closed_evicted creation rate
    measured in this database. It is not hosted traffic evidence:
    hosted extraction has never run, so hosted lambda remains not
    measured. Growth bytes/day is estimated from measured Phase 2
    per-row costs applied to trailing creation rates.
    """
    rates = (await session.execute(_RATES_SQL, {"now_ref": now})).one()
    evictions_30d = int(rates.evictions_30d)
    evictions_7d = int(rates.evictions_7d)
    deferred_30d = int(rates.deferred_created_30d)
    deferred_7d = int(rates.deferred_created_7d)
    lambda_hat = evictions_30d / 30.0
    lambda_7d = evictions_7d / 7.0
    growth_30d = (
        lambda_hat * EST_TOMBSTONE_CLOSED_EVICTED_BYTES
        + (deferred_30d / 30.0) * EST_TOMBSTONE_DEFERRED_BYTES
    )
    growth_7d = (
        lambda_7d * EST_TOMBSTONE_CLOSED_EVICTED_BYTES
        + (deferred_7d / 7.0) * EST_TOMBSTONE_DEFERRED_BYTES
    )
    return {
        "evictions_30d": evictions_30d,
        "evictions_7d": evictions_7d,
        "deferred_created_30d": deferred_30d,
        "deferred_created_7d": deferred_7d,
        "lambda_hat_per_day": lambda_hat,
        "lambda_7d_per_day": lambda_7d,
        "growth_bytes_per_day": growth_30d,
        "growth_bytes_per_day_7d": growth_7d,
        "reposts_30d": int(rates.reposts_30d),
        "reposts_rejoined_30d": int(rates.reposts_rejoined_30d),
    }


def _fold_pruned_artifact(summary: dict[str, Any], record: Mapping[str, Any]) -> None:
    """Fold one pruned history record into the rolling summary (E-R04)."""
    generated_at = str(record.get("generated_at"))
    trigger = str(record.get("trigger"))
    band = str(record.get("pressure_band"))
    summary["pruned_count"] = int(summary.get("pruned_count") or 0) + 1
    if summary.get("first_generated_at") is None:
        summary["first_generated_at"] = generated_at
    summary["last_pruned_generated_at"] = generated_at
    by_trigger = summary.setdefault("by_trigger", {})
    by_trigger[trigger] = int(by_trigger.get(trigger) or 0) + 1
    by_band = summary.setdefault("by_band", {})
    by_band[band] = int(by_band.get(band) or 0) + 1
    decision = record.get("decision")
    if decision is not None:
        summary["decided_count"] = int(summary.get("decided_count") or 0) + 1
        decisions = summary.setdefault("decisions", [])
        decisions.append(
            {"generated_at": generated_at, "trigger": trigger, "decision": decision}
        )
        del decisions[:-ARTIFACT_SUMMARY_DECISIONS_KEEP]
    canonical = _json_dumps(dict(record))
    summary["digest"] = hashlib.sha256(
        (str(summary.get("digest") or "") + canonical).encode()
    ).hexdigest()


def _append_artifact_history(
    relation_bytes: dict[str, Any], artifact: dict[str, Any]
) -> None:
    """Append-only review-artifact record (F2 sink, design §4.5).

    Artifacts persist in relation_bytes._s2.artifact_history inside
    the same transaction that evaluates pressure; each record carries
    the full artifact plus a pending decision slot a later review
    decision appends to. (A dedicated table needs a migration window;
    0026 is Track B's reservation.)

    Retention is bounded (E-R04): only the most recent
    ``ARTIFACT_HISTORY_KEEP`` full records stay in the JSONB history;
    older records fold into ``_s2.artifact_summary`` (counts by
    trigger/band, first/last timestamps, recorded decisions, SHA-256
    hash chain) so the budget singleton row and its per-append
    rewrite cost stay O(1). The newest record and its pending
    decision slot are never pruned.
    """
    s2 = relation_bytes.setdefault("_s2", {})
    history = s2.setdefault("artifact_history", [])
    history.append(
        {
            "generated_at": artifact["generated_at"],
            "trigger": artifact["trigger"],
            "pressure_band": artifact["pressure_band"],
            "artifact": artifact,
            "decision": None,
        }
    )
    excess = len(history) - ARTIFACT_HISTORY_KEEP
    if excess > 0:
        summary = s2.setdefault("artifact_summary", {})
        for record in history[:excess]:
            _fold_pruned_artifact(summary, record)
        del history[:excess]


async def build_retention_review_artifact(
    session: AsyncSession,
    *,
    config: AdmissionConfig,
    evaluation: PressureEvaluation,
    now: datetime,
    drift_bytes: int | None = None,
    closed_evicted_pruned: int = 0,
    shed_unreclaimed_pruned_bytes: int = 0,
    deferred_overflow: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Retention-review artifact contents (design §4.5, T-S2-05).

    Every number is read back from the database at generation time or
    labelled estimated / not measured. The decision block starts
    pending: horizon changes require a recorded review decision and
    are never applied by this function.
    """
    pressure = await tombstone_pressure(session)
    counts = {
        f"{kind}|{state}": n for (kind, state), n in pressure["counts"].items()
    }
    age_rows = [
        {
            "kind": row.kind, "state": row.state,
            "shed_stage": int(row.shed_stage), "age_bucket": row.age_bucket,
            "count": int(row.n),
        }
        for row in (await session.execute(_AGE_BUCKET_SQL, {"now_ref": now})).all()
    ]
    growth = await tombstone_growth_metrics(session, now=now)
    storage_space = await tombstone_storage_breakdown(session)
    shed_unreclaimed_live = int(
        (
            await session.execute(
                text(
                    "SELECT COALESCE(SUM(est_bytes_reclaimed), 0) "
                    "FROM retention_batch_log WHERE task_kind = 'tombstone_shed'"
                )
            )
        ).scalar_one()
    )
    # G4: batch-log rows prune at 30 d; their shed estimate is
    # carried in budget state so this total does not shrink when
    # the evidence ages out.
    shed_unreclaimed = shed_unreclaimed_live + int(shed_unreclaimed_pruned_bytes)
    eviction_rate = float(growth["lambda_hat_per_day"])
    repost_rate = int(growth["reposts_30d"]) / 30.0
    rejoined_rate = int(growth["reposts_rejoined_30d"]) / 30.0
    total = int(pressure["total_bytes"])
    closed_active = counts.get("closed_evicted|active", 0)
    bytes_per_closed = (
        EST_TOMBSTONE_CLOSED_EVICTED_BYTES
    )
    growth_per_day = float(growth["growth_bytes_per_day"])
    growth_7d_per_day = float(growth["growth_bytes_per_day_7d"])

    def days_to_hard(horizon_years: float, shed_factor: float) -> float | None:
        # Equilibrium under a horizon: rate x horizon x bytes/row.
        equilibrium = eviction_rate * 365.0 * horizon_years * bytes_per_closed * shed_factor
        if equilibrium <= config.tombstone_hard_cap_bytes:
            return None  # never reaches hard cap at this rate (estimated)
        if growth_per_day <= 0:
            return None
        return max(0.0, (config.tombstone_hard_cap_bytes - total) / growth_per_day)

    mib = total / _MIB
    return {
        "generated_at": now.isoformat(),
        "trigger": evaluation.trigger,
        "pressure_band": str(evaluation.band),
        "caps": {
            "soft_cap_bytes": config.tombstone_soft_cap_bytes,
            "hard_cap_bytes": config.tombstone_hard_cap_bytes,
            "frozen": True,
            "u6_status": "resolved Option A (Uzair, 2026-12-08 14:58 IST)",
            "horizon_years": TOMBSTONE_HORIZON_YEARS,
            "early_review_lambda_per_day": U6_EARLY_REVIEW_LAMBDA_PER_DAY,
        },
        "tombstone_bytes": {"value": total, "label": "measured"},
        "storage_space": storage_space,
        "expired_prune": {
            "closed_evicted_pruned_this_run": {
                "value": closed_evicted_pruned, "label": "measured"
            },
            "gate": "state='expired' AND shed_stage=2 only; unexpired rows untouchable",
        },
        "shed_unreclaimed": {
            "est_reusable_bytes": {"value": shed_unreclaimed, "label": "estimated"},
            "live_batch_log_est_bytes": {
                "value": shed_unreclaimed_live, "label": "estimated"
            },
            "pruned_batch_log_est_bytes": {
                "value": int(shed_unreclaimed_pruned_bytes), "label": "estimated"
            },
            "basis": (
                "sum of shed batch-log est_bytes_reclaimed (Phase 2 measured "
                "post-maintenance savings), including the carried total for "
                "batch-log rows pruned at 30 d; becomes physically reclaimed "
                "only after VACUUM FULL/REINDEX-class maintenance"
            ),
            "physically_reclaimed_bytes": {"value": None, "label": "not measured"},
        },
        "deferred_overflow": {
            "presentations": {
                "value": int((deferred_overflow or {}).get("presentations") or 0),
                "label": "measured",
            },
            "by_reason": {
                "value": dict((deferred_overflow or {}).get("by_reason") or {}),
                "label": "measured",
            },
            "record_cap_bytes": {
                "value": deferred_record_cap(config), "label": "measured"
            },
            "basis": (
                "E-R02: denied identities beyond the deferred record cap "
                "write no tombstone row; presentations are counted exactly "
                "once at finalize and recover as brand-new on "
                "re-presentation while listed"
            ),
            "coverage_limitation": (
                "overflowed identities are counted, never indexed, and "
                "never closure evidence; an overflowed identity that "
                "vanishes before re-presentation is individually "
                "unrecoverable (aggregate count retained). Coverage "
                "is therefore incomplete while presentations > 0."
            ),
            "physical_limitation": (
                "the record cap is a logical (estimated-bytes) bound, "
                "not a physical reclaim claim: DELETE/VACUUM create "
                "reusable space only; physical exit past the hard cap "
                "may require approved VACUUM FULL/REINDEX-class "
                "maintenance measured before/after"
            ),
        },
        "growth_monitoring": {
            "lambda_hat_per_day": {"value": eviction_rate, "label": "measured"},
            "lambda_7d_per_day": {
                "value": float(growth["lambda_7d_per_day"]), "label": "measured"
            },
            "deferred_created_per_day_30d": {
                "value": int(growth["deferred_created_30d"]) / 30.0, "label": "measured"
            },
            "growth_bytes_per_day_30d": {"value": growth_per_day, "label": "estimated"},
            "growth_bytes_per_day_7d": {"value": growth_7d_per_day, "label": "estimated"},
            "projected_days_to_soft_sustained": {
                "value": _projected_days_to_cap(
                    total, config.tombstone_soft_cap_bytes, growth_per_day
                ),
                "label": "estimated",
            },
            "projected_days_to_soft_recent": {
                "value": _projected_days_to_cap(
                    total, config.tombstone_soft_cap_bytes, growth_7d_per_day
                ),
                "label": "estimated",
            },
            "projected_days_to_hard_sustained": {
                "value": _projected_days_to_cap(
                    total, config.tombstone_hard_cap_bytes, growth_per_day
                ),
                "label": "estimated",
            },
            "projected_days_to_hard_recent": {
                "value": _projected_days_to_cap(
                    total, config.tombstone_hard_cap_bytes, growth_7d_per_day
                ),
                "label": "estimated",
            },
            "sudden_growth": {"value": evaluation.sudden_growth, "label": "estimated"},
            "early_review_lambda_per_day": U6_EARLY_REVIEW_LAMBDA_PER_DAY,
            "breach_scenario_label": (
                "lambda ~115/day hard-breach is a scenario on measured per-row costs, "
                "not measured hosted traffic; hosted lambda is not measured"
            ),
            "hosted_lambda": {"value": None, "label": "not measured"},
        },
        "counts_by_kind_state": {"value": counts, "label": "measured"},
        "counts_by_kind_state_shed_age": {"value": age_rows, "label": "measured"},
        "eviction_rate_per_day": {"value": eviction_rate, "label": "measured"},
        "repost_rate_per_day": {"value": repost_rate, "label": "measured"},
        "repost_rejoined_live_cluster_per_day": {
            "value": rejoined_rate, "label": "estimated",
            "basis": "admitted closed_evicted rows whose cluster currently has a live job",
        },
        "projected_days_to_hard_cap": {
            "current_horizons": {"value": days_to_hard(3.0, 1.0), "label": "estimated"},
            "tombstone_horizon_1y": {"value": days_to_hard(1.0, 1.0), "label": "estimated"},
            "tombstone_horizon_180d": {"value": days_to_hard(0.5, 1.0), "label": "estimated"},
            "with_shedding": {"value": days_to_hard(3.0, 0.78), "label": "estimated"},
            "without_shedding": {"value": days_to_hard(3.0, 1.0), "label": "estimated"},
            "basis": (
                "trailing-30d eviction rate x measured closed_evicted B/row; "
                "shed factor 0.78 from Phase 2 age-mix average"
            ),
        },
        "duplicate_cluster_incidents": {"value": None, "label": "not measured"},
        "jobs_displaced": {
            "tombstone_mib": mib,
            "jobs_per_mib": JOBS_DISPLACED_PER_MIB_REINDEX,
            "jobs_displaced": mib * JOBS_DISPLACED_PER_MIB_REINDEX,
            "label": "estimated",
            "basis": "Phase 0 REINDEX-maintained marginal 2,725.7 B/job",
        },
        "drift_bytes": {
            "value": drift_bytes,
            "label": "measured" if drift_bytes is not None else "not measured",
        },
        "closed_active_count": closed_active,
        "recommendation": {
            "action": (
                "Frozen caps reached: explicit policy review of the 3-year horizon "
                "(Option D shedding continues; unexpired closed_evicted rows "
                "are never auto-deleted)"
                if evaluation.band in (PressureBand.OVER_SOFT, PressureBand.OVER_HARD)
                else "Continue automatic field-shedding/admission tightening; no horizon change"
            ),
            "accept_consequences": (
                "Horizon decision prices closure-history retention against "
                "displaced jobs with measured rates"
            ),
            "reject_consequences": (
                "Pressure persists; over hard cap eviction and new-job admission "
                "pause while deferred writes continue"
            ),
        },
        "u6_caps_decision": {
            "status": "resolved", "option": "A",
            "decided_by": "Uzair", "decided_at": "2026-12-08T14:58:00+05:30",
        },
        "decision": {"status": "pending", "decided_by": None, "decided_at": None},
        "horizon_values_changed": False,
    }


@dataclass
class ReconciliationResult:
    epoch_before: int
    epoch_after: int
    measured_db_bytes: int
    accounted_before_bytes: int
    accounted_after_bytes: int
    drift_bytes: int
    drift_level: str
    counter_disagreement_bytes: int
    reserved_before_bytes: int
    reserved_after_bytes: int
    expired_reservations: int
    reconciled_reservations: int
    carried_active_reservations: int
    pruned_reservations: int
    deferred_expired: int
    deferred_pruned: int
    closed_evicted_pruned: int
    batch_logs_pruned: int
    shed_est_pruned_bytes: int
    relation_bytes: dict[str, Any]
    pressure: PressureEvaluation
    artifact: dict[str, Any] | None
    scheduled_source_ids: list[UUID]
    freed_bytes: int
    # Section 59: measured_db_bytes stays the physical total;
    # resident excludes staging bytes (charged via reservations).
    resident_db_bytes: int = 0
    staging_bytes: int = 0


async def reconcile_storage_budget(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    config: AdmissionConfig | None = None,
    now: datetime | None = None,
    session: AsyncSession | None = None,
) -> ReconciliationResult:
    """Gate A size-cache reconciliation (design §3.6).

    One short transaction: budget lock (1), expiry sweep, physical
    measurement, drift computation, epoch reset (committed ->
    reconciled, active carried), counter self-heal to the ledger sum,
    S-2 pressure evaluation + artifact on trigger, deferred horizon
    expiry/pruning, and pull-forward scheduling when the reset frees
    accounted bytes. With ``session``, the body runs in a savepoint
    of the caller's transaction (strategy worker cadence guard).
    """
    cfg = config if config is not None else AdmissionConfig()
    now_ref = now if now is not None else datetime.now(UTC)
    if session is not None:
        savepoint = await session.begin_nested()
        try:
            result = await _reconcile_txn(session, cfg=cfg, now_ref=now_ref)
        except BaseException:
            await savepoint.rollback()
            raise
        await savepoint.commit()
        return result
    async with session_factory() as own_session:
        result = await _reconcile_txn(own_session, cfg=cfg, now_ref=now_ref)
        await own_session.commit()
        return result


async def _reconcile_txn(
    session: AsyncSession,
    *,
    cfg: AdmissionConfig,
    now_ref: datetime,
) -> ReconciliationResult:
    """Reconciliation body on a caller-managed session (no commit)."""
    await _set_admission_timeouts(session)
    budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
    if budget is None:
        raise RuntimeError("storage_budget_state singleton row is missing")
    epoch_before = int(budget.epoch)
    swept = list(
        (await session.execute(_SWEEP_EXPIRED_RESERVATIONS_SQL, {"now_ref": now_ref})).scalars()
    )
    ledger_expected = int(
        (await session.execute(_LEDGER_EXPECTED_SQL, {"epoch": epoch_before})).scalar_one()
    )
    # Operation reservations share the counter (section 57):
    # sweep expired ops alongside expired reservations so the
    # disagreement figure stays exact with ops in flight.
    kept_ops, swept_op_bytes = _sweep_op_reservations(budget, now_ref)
    ledger_expected += sum(int(op["bytes"]) for op in kept_ops)
    reserved_counter_after_sweep = (
        int(budget.reserved_bytes) - sum(int(v) for v in swept) - swept_op_bytes
    )
    counter_disagreement = reserved_counter_after_sweep - ledger_expected
    accounted_before = resident_bytes(budget) + ledger_expected
    measured = int((await session.execute(_DB_SIZE_SQL)).scalar_one())
    relation_sizes = {
        row.relname: int(row.bytes)
        for row in (
            await session.execute(_RELATION_SIZES_SQL, {"names": list(_RELATION_NAMES)})
        ).all()
    }
    # Zero-fill relations absent from this schema (e.g. rate tables
    # before 0027_limiter) so decomposition keys are stable.
    for _name in _RELATION_NAMES:
        relation_sizes.setdefault(_name, 0)
    # Section 59: resident excludes staging-relation bytes from
    # this same measurement (charged via reservations); drift is
    # resident-basis on both sides so staged growth explained by
    # charges never reads as drift, and staged bytes are never
    # double-counted in accounted.
    staging_now = sum(relation_sizes[name] for name in STAGING_RELATION_NAMES)
    resident_after = max(measured - staging_now, 0)
    drift = resident_after - accounted_before
    level = drift_level(drift, accounted_before, cfg)
    # Tombstone lifecycle at position 7 before reservation updates (8).
    deferred_expired = await expire_tombstones(
        session, kind=TombstoneKind.QUOTA_DEFERRED, now=now_ref
    )
    await expire_tombstones(session, kind=TombstoneKind.CLOSED_EVICTED, now=now_ref)
    cutoff = now_ref - timedelta(days=DEFERRED_AUDIT_RETENTION_DAYS)
    deferred_pruned = len(
        list((await session.execute(_PRUNE_DEFERRED_AUDIT_SQL, {"cutoff": cutoff})).scalars())
    )
    closed_evicted_pruned = await prune_expired_closed_evicted(session)
    # G4 operational-record bound: batch logs prune at 30 d in the
    # same transaction (telemetry table, unlisted in the merged
    # lock order; evict/shed write it without holding position 1,
    # so no lock cycle with the budget row held here).
    batch_log_row = (
        await session.execute(
            _PRUNE_BATCH_LOG_SQL,
            {"now_ref": now_ref, "days": OPS_RETENTION_DAYS},
        )
    ).one()
    batch_logs_pruned = int(batch_log_row.pruned)
    shed_est_pruned = int(batch_log_row.shed_est_pruned)
    tombstone_bytes = relation_sizes.get("job_tombstone", 0)
    relation_bytes: dict[str, Any] = dict(relation_sizes)
    previous_s2: dict[str, Any] = {}
    previous_overflow: dict[str, Any] = {}
    if isinstance(budget.relation_bytes, dict):
        previous_s2 = budget.relation_bytes.get("_s2") or {}
        previous_overflow = budget.relation_bytes.get("_deferred_overflow") or {}
    # E-R02: cumulative overflow accounting survives the epoch reset.
    relation_bytes["_deferred_overflow"] = previous_overflow
    # Section 57: storage-operation reservations survive the
    # epoch reset (expired swept above, active carried at
    # charge), and this reconciliation stamps the
    # full-reconcile clock that refreshes can never advance.
    relation_bytes["_op_reservations"] = kept_ops
    relation_bytes["_full_reconcile"] = {
        "at": now_ref.isoformat(),
        "epoch": epoch_before + 1,
    }
    # Section 59: staging bytes at this measurement instant; the
    # decomposition keys above carry the per-relation split.
    relation_bytes["_staging_bytes_at_measurement"] = staging_now
    relation_bytes["_physical_db_bytes"] = measured
    growth = await tombstone_growth_metrics(session, now=now_ref)
    evaluation = evaluate_pressure_transition(
        tombstone_bytes=tombstone_bytes,
        config=cfg,
        previous_state=previous_s2,
        now=now_ref,
        drift_breach=(level == "review"),
        lambda_hat_per_day=growth["lambda_hat_per_day"],
        lambda_7d_per_day=growth["lambda_7d_per_day"],
        growth_bytes_per_day=growth["growth_bytes_per_day"],
    )
    relation_bytes["_s2"] = evaluation.next_state
    shed_pruned_cumulative = (
        int(evaluation.next_state.get("shed_unreclaimed_pruned_bytes") or 0)
        + shed_est_pruned
    )
    relation_bytes["_s2"]["shed_unreclaimed_pruned_bytes"] = shed_pruned_cumulative
    epoch_after = epoch_before + 1
    reconciled = len(
        list(
            (
                await session.execute(
                    _RECONCILE_COMMITTED_SQL,
                    {"epoch": epoch_before, "now_ref": now_ref},
                )
            ).scalars()
        )
    )
    carried = len(
        list(
            (
                await session.execute(
                    _CARRY_ACTIVE_SQL,
                    {"epoch": epoch_before, "new_epoch": epoch_after},
                )
            ).scalars()
        )
    )
    reserved_after = int(
        (await session.execute(_LEDGER_EXPECTED_SQL, {"epoch": epoch_after})).scalar_one()
    )
    reserved_after += sum(int(op["bytes"]) for op in kept_ops)
    pruned = len(
        list(
            (
                await session.execute(
                    _PRUNE_RESERVATIONS_SQL,
                    {"now_ref": now_ref, "days": OPS_RETENTION_DAYS},
                )
            ).scalars()
        )
    )
    artifact = None
    if evaluation.artifact_due:
        artifact = await build_retention_review_artifact(
            session, config=cfg, evaluation=evaluation, now=now_ref,
            drift_bytes=drift, closed_evicted_pruned=closed_evicted_pruned,
            shed_unreclaimed_pruned_bytes=shed_pruned_cumulative,
            deferred_overflow=previous_overflow,
        )
        _append_artifact_history(relation_bytes, artifact)
    await session.execute(
        _UPDATE_BUDGET_RECONCILED_SQL,
        {
            "new_epoch": epoch_after,
            "measured": measured,
            "now_ref": now_ref,
            "relation_bytes": _json_dumps(relation_bytes),
            "reserved": reserved_after,
            "drift": drift,
        },
    )
    accounted_after = resident_after + reserved_after
    freed = accounted_before - accounted_after
    scheduled: list[UUID] = []
    if freed > 0:
        scheduled = await schedule_deferred_reconsideration(session, now=now_ref)
    return ReconciliationResult(
        epoch_before=epoch_before,
        epoch_after=epoch_after,
        measured_db_bytes=measured,
        accounted_before_bytes=accounted_before,
        accounted_after_bytes=accounted_after,
        drift_bytes=drift,
        drift_level=level,
        counter_disagreement_bytes=counter_disagreement,
        reserved_before_bytes=int(budget.reserved_bytes),
        reserved_after_bytes=reserved_after,
        expired_reservations=len(swept),
        reconciled_reservations=reconciled,
        carried_active_reservations=carried,
        pruned_reservations=pruned,
        deferred_expired=deferred_expired,
        deferred_pruned=deferred_pruned,
        closed_evicted_pruned=closed_evicted_pruned,
        batch_logs_pruned=batch_logs_pruned,
        shed_est_pruned_bytes=shed_est_pruned,
        relation_bytes=relation_bytes,
        pressure=evaluation,
        artifact=artifact,
        scheduled_source_ids=scheduled,
        freed_bytes=freed,
        resident_db_bytes=resident_after,
        staging_bytes=staging_now,
    )




async def evaluate_tombstone_pressure(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    config: AdmissionConfig | None = None,
    now: datetime | None = None,
    drift_breach: bool = False,
) -> tuple[PressureEvaluation, dict[str, Any] | None]:
    """Evaluate S-2 pressure without a full reconciliation epoch reset.

    Updates the hysteresis state stored in relation_bytes._s2 and
    returns the review artifact when a trigger fires.
    """
    cfg = config if config is not None else AdmissionConfig()
    now_ref = now if now is not None else datetime.now(UTC)
    async with session_factory() as session:
        await _set_admission_timeouts(session)
        budget = (await session.execute(_BUDGET_LOCK_SQL)).first()
        if budget is None:
            raise RuntimeError("storage_budget_state singleton row is missing")
        pressure = await tombstone_pressure(session)
        previous: dict[str, Any] = {}
        relation_bytes: dict[str, Any] = {}
        if isinstance(budget.relation_bytes, dict):
            relation_bytes = dict(budget.relation_bytes)
            previous = relation_bytes.get("_s2") or {}
        growth = await tombstone_growth_metrics(session, now=now_ref)
        evaluation = evaluate_pressure_transition(
            tombstone_bytes=int(pressure["total_bytes"]),
            config=cfg,
            previous_state=previous,
            now=now_ref,
            drift_breach=drift_breach,
            lambda_hat_per_day=growth["lambda_hat_per_day"],
            lambda_7d_per_day=growth["lambda_7d_per_day"],
            growth_bytes_per_day=growth["growth_bytes_per_day"],
        )
        relation_bytes["_s2"] = evaluation.next_state
        relation_bytes["job_tombstone"] = int(pressure["total_bytes"])
        artifact = None
        if evaluation.artifact_due:
            artifact = await build_retention_review_artifact(
                session, config=cfg, evaluation=evaluation, now=now_ref,
                shed_unreclaimed_pruned_bytes=int(
                    evaluation.next_state.get("shed_unreclaimed_pruned_bytes") or 0
                ),
                deferred_overflow=relation_bytes.get("_deferred_overflow") or {},
            )
            _append_artifact_history(relation_bytes, artifact)
        await session.execute(
            text(
                "UPDATE storage_budget_state SET relation_bytes = CAST(:rb AS jsonb), "
                "updated_at = now() WHERE id = 1"
            ),
            {"rb": _json_dumps(relation_bytes)},
        )
        await session.commit()
        return evaluation, artifact


# --- S-2 field-shedding job (design §4.4, S-3 controller reused) -----------

_SHED_CLAIM_SQL = text(
    """
    UPDATE retention_state
    SET run_id = :run_id, claim_token = :token, claimed_at = :now_ref,
        lease_until = CAST(:now_ref AS timestamptz)
            + make_interval(secs => CAST(:lease_s AS double precision)),
        cursor_at = NULL, cursor_id = NULL, batch_seq = 0,
        run_started_at = :now_ref, updated_at = now()
    WHERE task_kind = 'tombstone_shed'
      AND (lease_until IS NULL OR lease_until <= CAST(:now_ref AS timestamptz))
    RETURNING batch_size, pause_ms, consecutive_clean, ewma_ms_per_row
    """
)
_SHED_STATE_LOCK_SQL = text(
    "SELECT claim_token FROM retention_state WHERE task_kind = 'tombstone_shed' FOR UPDATE"
)
_SHED_STATE_UPDATE_SQL = text(
    """
    UPDATE retention_state
    SET batch_size = :batch_size, pause_ms = :pause_ms,
        consecutive_clean = :consecutive_clean,
        ewma_ms_per_row = :ewma_ms_per_row, batch_seq = :batch_seq,
        lease_until = now() + make_interval(secs => CAST(:lease_s AS double precision)),
        updated_at = now()
    WHERE task_kind = 'tombstone_shed' AND claim_token = :token
    """
)
_SHED_RELEASE_SQL = text(
    """
    UPDATE retention_state
    SET run_id = NULL, claim_token = NULL, lease_until = NULL, updated_at = now()
    WHERE task_kind = 'tombstone_shed' AND claim_token = :token
    """
)
_SHED_CANDIDATES_SQL = text(
    """
    SELECT origin_source_id, origin_external_id, cluster_id, shed_stage, state,
           description_hash IS NOT NULL AS has_description_hash,
           created_at <= CAST(:now_ref AS timestamptz)
               - make_interval(days => CAST(:stage2_age_days AS integer)) AS stage2_age_ok,
           cluster_id IS NOT NULL AND NOT EXISTS (
               SELECT 1 FROM job j WHERE j.cluster_id = job_tombstone.cluster_id
                 AND j.status IN ('open', 'stale')) AS cluster_dead
    FROM job_tombstone
    WHERE kind = 'closed_evicted' AND state IN ('active', 'expired')
      AND shed_stage < 2
      AND (
        state = 'expired'
        OR (description_hash IS NOT NULL
         AND created_at <= CAST(:now_ref AS timestamptz)
             - make_interval(days => CAST(:stage1_age_days AS integer)))
        OR (cluster_id IS NOT NULL
            AND (created_at <= CAST(:now_ref AS timestamptz)
                    - make_interval(days => CAST(:stage2_age_days AS integer))
                 OR NOT EXISTS (
                     SELECT 1 FROM job j WHERE j.cluster_id = job_tombstone.cluster_id
                       AND j.status IN ('open', 'stale'))))
      )
    ORDER BY created_at, origin_source_id, origin_external_id
    LIMIT :batch_size
    """
)
_SHED_LOCK_CLUSTERS_SQL = text(
    "SELECT id FROM job_cluster WHERE id IN :cids ORDER BY id FOR UPDATE"
).bindparams(bindparam("cids", expanding=True))
_SHED_STAGE1_SQL = text(
    """
    UPDATE job_tombstone
    SET description_hash = NULL, shed_stage = 1,
        shed_at = CAST(:now_ref AS timestamptz), updated_at = now()
    WHERE origin_source_id = :sid AND origin_external_id = :ext
      AND kind = 'closed_evicted' AND state IN ('active', 'expired')
      AND shed_stage = 0 AND description_hash IS NOT NULL
    RETURNING origin_external_id
    """
)
_SHED_STAGE2_SQL = text(
    """
    UPDATE job_tombstone
    SET description_hash = NULL, cluster_id = NULL, shed_stage = 2,
        shed_at = CAST(:now_ref AS timestamptz), updated_at = now()
    WHERE origin_source_id = :sid AND origin_external_id = :ext
      AND kind = 'closed_evicted' AND state IN ('active', 'expired')
      AND shed_stage < 2
      AND (state = 'expired'
           OR (cluster_id IS NOT NULL
               AND (created_at <= CAST(:now_ref AS timestamptz)
                       - make_interval(days => CAST(:stage2_age_days AS integer))
                    OR NOT EXISTS (
                        SELECT 1 FROM job j
                        WHERE j.cluster_id = job_tombstone.cluster_id
                          AND j.status IN ('open', 'stale')))))
    RETURNING origin_external_id
    """
)
_SHED_BATCH_LOG_SQL = text(
    """
    INSERT INTO retention_batch_log (
        task_kind, run_id, batch_seq, batch_size_before, batch_size_after,
        rows_selected, rows_locked, skipped_locked, skipped_reopened,
        evicted, promotions, tombstones_written, clusters_deleted,
        duration_ms, lock_wait_ms, lock_timeouts, pause_ms,
        ewma_ms_per_row, est_bytes_reclaimed, dead_tuples_job
    ) VALUES (
        'tombstone_shed', :run_id, :batch_seq, :size_before, :size_after,
        :rows_selected, :rows_locked, :skipped_locked, 0,
        0, 0, :tombstones_written, 0,
        :duration_ms, :lock_wait_ms, :lock_timeouts, :pause_ms,
        :ewma_ms_per_row, :est_bytes_reclaimed, NULL
    )
    """
)

# Phase 2 W1 measured savings after VACUUM FULL. Reporting rule
# (U-6): shedding first creates reusable space inside the relation;
# these per-row savings become physically reclaimed bytes only after
# VACUUM FULL/REINDEX-class maintenance. est_bytes_reclaimed below is
# therefore an estimated maintenance-realized figure, never a claim
# that the shed transaction itself returned bytes to the filesystem.
SHED_STAGE1_SAVING_BYTES = 99
SHED_STAGE2_ADDITIONAL_SAVING_BYTES = 52


def shed_age_thresholds(band: PressureBand) -> tuple[int, int]:
    """(stage1_age_days, stage2_age_days) for a pressure band (F3)."""
    if _PRESSURE_RANK[band] >= _PRESSURE_RANK[PressureBand.OVER_SOFT]:
        return SHED_STAGE1_OVER_SOFT_AGE_DAYS, SHED_STAGE2_OVER_SOFT_AGE_DAYS
    if _PRESSURE_RANK[band] >= _PRESSURE_RANK[PressureBand.PRESSURE]:
        return SHED_STAGE1_PRESSURE_AGE_DAYS, SHED_STAGE2_AGE_DAYS
    return SHED_STAGE1_AGE_DAYS, SHED_STAGE2_AGE_DAYS


# F1: batched prune of expired closed_evicted rows (design §1063).
# The predicate is expiry-gated exactly like _EXPIRE_CLOSED_EVICTED_SQL
# plus shed_stage = 2: unexpired rows are untouchable at any pressure.
_PRUNE_EXPIRED_CLOSED_EVICTED_SQL = text(
    """
    DELETE FROM job_tombstone
    WHERE (origin_source_id, origin_external_id, kind) IN (
        SELECT origin_source_id, origin_external_id, kind
        FROM job_tombstone
        WHERE kind = 'closed_evicted' AND state = 'expired'
          AND shed_stage = 2
        ORDER BY expires_at, origin_source_id, origin_external_id
        LIMIT :batch_size
    )
    RETURNING origin_external_id
    """
)


async def prune_expired_closed_evicted(
    session: AsyncSession,
    *,
    batch_size: int = EXPIRED_PRUNE_BATCH_SIZE,
    max_batches: int = EXPIRED_PRUNE_MAX_BATCHES,
) -> int:
    """Prune expired+shed closed_evicted rows in bounded batches (F1).

    Runs inside the caller's transaction (reconcile, position 7).
    Returns rows pruned; a full final batch means more remain for the
    next cadence run.
    """
    pruned = 0
    for _ in range(max_batches):
        batch = list(
            (
                await session.execute(
                    _PRUNE_EXPIRED_CLOSED_EVICTED_SQL, {"batch_size": batch_size}
                )
            ).scalars()
        )
        pruned += len(batch)
        if len(batch) < batch_size:
            break
    return pruned


@dataclass
class ShedReport:
    batches: list[dict[str, Any]] = field(default_factory=list)
    elapsed_s: float = 0.0
    reschedule: bool = False
    # E-R07: why a rescheduled run stopped; None on scan_complete/blocked.
    stop_reason: str | None = None
    scan_complete: bool = False
    blocked: bool = False
    blocked_reason: str | None = None
    pressure_band: PressureBand = PressureBand.NORMAL
    controller_state: dict[str, Any] = field(default_factory=dict)
    # Physical reclaim is measured only around maintenance; a shed run
    # alone creates reusable space, so this stays None (not measured).
    physically_reclaimed_bytes: int | None = None

    @property
    def totals(self) -> dict[str, int]:
        keys = ("rows_selected", "shed_stage1", "shed_stage2", "est_bytes_reclaimed")
        totals = {key: sum(int(b[key]) for b in self.batches) for key in keys}
        totals["est_reusable_bytes"] = totals["est_bytes_reclaimed"]
        totals["batches"] = len(self.batches)
        return totals


async def shed_tombstone_fields(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    config: AdmissionConfig | None = None,
    budget_s: float = DEFAULT_BUDGET_S,
    controller: BatchController | None = None,
    now: datetime | None = None,
    lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
    statement_timeout_ms: int | None = None,
    max_batches: int | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> ShedReport:
    """Shed closed_evicted payload fields in adaptive batches (§4.4).

    Stage 1 drops description_hash (age-gated; Pressure entry lowers
    the age), stage 2 drops a dead cluster_id. Identity, kind and
    closure-evidence fields are never shed. Progress is by
    eligibility: shed rows leave the candidate set, so an interrupted
    run resumes by re-deriving candidates. Shedding creates reusable
    space inside the relation; physical reclaim is realized only after
    VACUUM FULL/REINDEX-class maintenance and is not claimed here.
    est_bytes_reclaimed/est_reusable_bytes are estimated on the Phase
    2 measured post-maintenance savings.
    """
    cfg = config if config is not None else AdmissionConfig()
    report = ShedReport()
    budget_ms = budget_s * 1000.0
    started = clock()
    now_ref = now if now is not None else datetime.now(UTC)
    run_id = uuid4()
    token = uuid4().hex
    async with session_factory() as session:
        pressure = await tombstone_pressure(session)
        report.pressure_band = pressure_band(int(pressure["total_bytes"]), cfg)
        claimed = (
            await session.execute(
                _SHED_CLAIM_SQL,
                {"run_id": run_id, "token": token, "now_ref": now_ref,
                 "lease_s": EVICT_LEASE_S},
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
    stage1_age, stage2_age = shed_age_thresholds(report.pressure_band)
    seq = 0
    # E-R07: attempts/consecutive_timeouts bound the loop (see evict).
    attempts = 0
    consecutive_timeouts = 0
    try:
        while True:
            if max_batches is not None and attempts >= max_batches:
                report.reschedule = True
                report.stop_reason = "max_batches"
                break
            elapsed_ms = (clock() - started) * 1000.0
            # E-R07 hard stop: see prune_closed_job_occurrences.
            if elapsed_ms >= budget_ms or controller.should_stop(
                elapsed_ms=elapsed_ms, budget_ms=budget_ms
            ):
                report.reschedule = True
                report.stop_reason = "budget_exhausted"
                break
            seq += 1
            attempts += 1
            size_before = controller.batch_size
            batch_started = clock()
            timed_out = False
            stats: dict[str, Any] | None = None
            try:
                async with session_factory() as session:
                    remaining_ms = max(1, int(budget_ms - elapsed_ms))
                    stmt_ms = (
                        statement_timeout_ms
                        if statement_timeout_ms is not None
                        else remaining_ms
                    )
                    await session.execute(text(f"SET LOCAL lock_timeout = {int(lock_timeout_ms)}"))
                    await session.execute(text(f"SET LOCAL statement_timeout = {int(stmt_ms)}"))
                    held = (await session.execute(_SHED_STATE_LOCK_SQL)).scalar_one_or_none()
                    if held != token:
                        raise RuntimeError("tombstone_shed claim lost mid-run")
                    candidates = (
                        await session.execute(
                            _SHED_CANDIDATES_SQL,
                            {
                                "now_ref": now_ref,
                                "stage1_age_days": stage1_age,
                                "stage2_age_days": stage2_age,
                                "batch_size": size_before,
                            },
                        )
                    ).all()
                    if not candidates:
                        report.scan_complete = True
                        break
                    cids = sorted({row.cluster_id for row in candidates if row.cluster_id})
                    if cids:
                        await session.execute(_SHED_LOCK_CLUSTERS_SQL, {"cids": cids})
                    stage1 = 0
                    stage2 = 0
                    for row in candidates:
                        params = {
                            "sid": row.origin_source_id,
                            "ext": row.origin_external_id,
                            "now_ref": now_ref,
                        }
                        if row.state == "expired" or (
                            row.cluster_id is not None
                            and (row.cluster_dead or row.stage2_age_ok)
                        ):
                            done = (
                                await session.execute(
                                    _SHED_STAGE2_SQL,
                                    {**params, "stage2_age_days": stage2_age},
                                )
                            ).first()
                            if done is not None:
                                stage2 += 1
                                continue
                        if row.has_description_hash:
                            done = (
                                await session.execute(_SHED_STAGE1_SQL, params)
                            ).first()
                            if done is not None:
                                stage1 += 1
                    _, lock_wait_ms = await _lock_wait_sample(session)
                    duration_ms = (clock() - batch_started) * 1000.0
                    controller.observe(
                        duration_ms=duration_ms,
                        rows_selected=len(candidates),
                        lock_wait_ms=float(lock_wait_ms),
                    )
                    est_reclaimed = (
                        stage1 * SHED_STAGE1_SAVING_BYTES
                        + stage2 * (SHED_STAGE1_SAVING_BYTES + SHED_STAGE2_ADDITIONAL_SAVING_BYTES)
                    )
                    stats = {
                        "batch_seq": seq,
                        "batch_size_before": size_before,
                        "batch_size_after": controller.batch_size,
                        "rows_selected": len(candidates),
                        "rows_locked": stage1 + stage2,
                        "skipped_locked": len(candidates) - stage1 - stage2,
                        "shed_stage1": stage1,
                        "shed_stage2": stage2,
                        "duration_ms": round(duration_ms),
                        "lock_wait_ms": int(lock_wait_ms),
                        "lock_timeouts": 0,
                        "pause_ms": controller.pause_ms,
                        "ewma_ms_per_row": controller.ewma_ms_per_row,
                        "est_bytes_reclaimed": est_reclaimed,
                        "est_reusable_bytes": est_reclaimed,
                        "physically_reclaimed_bytes": None,
                        "timed_out": False,
                    }
                    await session.execute(
                        _SHED_BATCH_LOG_SQL,
                        {
                            "run_id": run_id, "batch_seq": seq,
                            "size_before": size_before,
                            "size_after": controller.batch_size,
                            "rows_selected": len(candidates),
                            "rows_locked": stage1 + stage2,
                            "skipped_locked": len(candidates) - stage1 - stage2,
                            "tombstones_written": stage1 + stage2,
                            "duration_ms": round(duration_ms),
                            "lock_wait_ms": int(lock_wait_ms),
                            "lock_timeouts": 0,
                            "pause_ms": controller.pause_ms,
                            "ewma_ms_per_row": controller.ewma_ms_per_row,
                            "est_bytes_reclaimed": est_reclaimed,
                        },
                    )
                    await session.execute(
                        _SHED_STATE_UPDATE_SQL,
                        {
                            "batch_size": controller.batch_size,
                            "pause_ms": controller.pause_ms,
                            "consecutive_clean": controller.consecutive_clean,
                            "ewma_ms_per_row": controller.ewma_ms_per_row,
                            "batch_seq": seq, "lease_s": EVICT_LEASE_S, "token": token,
                        },
                    )
                    await session.commit()
            except DBAPIError as exc:
                if not _is_timeout(exc):
                    raise
                timed_out = True
                seq -= 1
            duration_ms = (clock() - batch_started) * 1000.0
            if timed_out:
                controller.observe(
                    duration_ms=duration_ms, rows_selected=0,
                    lock_wait_ms=float(lock_timeout_ms), timed_out=True,
                )
                report.batches.append(
                    {
                        "batch_seq": seq + 1,
                        "batch_size_before": controller.batch_size,
                        "batch_size_after": controller.batch_size,
                        "rows_selected": 0, "rows_locked": 0, "skipped_locked": 0,
                        "shed_stage1": 0, "shed_stage2": 0,
                        "duration_ms": round(duration_ms),
                        "lock_wait_ms": int(lock_timeout_ms), "lock_timeouts": 1,
                        "pause_ms": controller.pause_ms,
                        "ewma_ms_per_row": controller.ewma_ms_per_row,
                        "est_bytes_reclaimed": 0, "est_reusable_bytes": 0,
                        "physically_reclaimed_bytes": None, "timed_out": True,
                    }
                )
            elif stats is not None:
                stats["duration_ms"] = round(duration_ms)
                report.batches.append(stats)
            consecutive_timeouts = consecutive_timeouts + 1 if timed_out else 0
            if consecutive_timeouts >= MAX_CONSECUTIVE_TIMEOUTS:
                report.reschedule = True
                report.stop_reason = "consecutive_lock_timeouts"
                break
            if max_batches is not None and attempts >= max_batches:
                report.reschedule = True
                report.stop_reason = "max_batches"
                break
            await sleep(controller.pause_ms / 1000.0)
    finally:
        async with session_factory() as session:
            await session.execute(_SHED_RELEASE_SQL, {"token": token})
            await session.commit()
    report.elapsed_s = clock() - started
    report.controller_state = controller.state()
    return report


async def trigger_calibration_inputs(
    session: AsyncSession,
) -> dict[str, Any]:
    """Inputs trigger finalization still needs (Phase 4, not frozen here).

    Records exactly what Track C's M18 handoff and Track B's Gate 2B
    state-cost report must supply, alongside the locally measured
    values available now. Trigger constants (T-S1 320 MiB / T-S2
    360 MiB bands) are not frozen by Phase 3.
    """
    budget = (await session.execute(_BUDGET_READ_SQL)).first()
    totals = (
        await session.execute(
            text(
                """
                SELECT
                  (SELECT count(*) FROM job) AS jobs,
                  (SELECT count(*) FROM job_occurrence) AS occurrences,
                  (SELECT count(*) FROM source
                    WHERE tenant_status = 'validated') AS validated_sources,
                  (SELECT count(*) FROM job_tombstone
                    WHERE kind = 'quota_deferred' AND state = 'active') AS active_deferred,
                  (SELECT count(*) FROM job_tombstone
                    WHERE kind = 'closed_evicted' AND state = 'active') AS active_closed_evicted
                """
            )
        )
    ).one()
    pressure = await tombstone_pressure(session)
    return {
        "measured_local": {
            "accounted_bytes": (
                resident_bytes(budget) + int(budget.reserved_bytes)
                if budget is not None else None
            ),
            "epoch": int(budget.epoch) if budget is not None else None,
            "jobs": int(totals.jobs),
            "occurrences": int(totals.occurrences),
            "validated_sources": int(totals.validated_sources),
            "active_deferred": int(totals.active_deferred),
            "active_closed_evicted": int(totals.active_closed_evicted),
            "tombstone_bytes": int(pressure["total_bytes"]),
            "label": "measured (disposable local database)",
        },
        "skill_planning_e_r06": {
            "skill_measured": SKILL_MEASURED,
            "skill_bytes_per_job_measured_slot": SKILL_BYTES_PER_JOB,
            "planning_bytes_per_job": SKILL_PLANNING_BYTES_PER_JOB,
            "planning_fixed_bytes_central": SKILL_PLANNING_FIXED_BYTES_CENTRAL,
            "planning_fixed_bytes_coexistence": SKILL_PLANNING_FIXED_BYTES_COEXISTENCE,
            "planning_reserve_bytes_at_current_jobs": skill_planning_reserve_bytes(
                int(totals.jobs)
            ),
            "planning_reserve_bytes_coexistence_at_current_jobs": (
                skill_planning_reserve_bytes(int(totals.jobs), coexistence=True)
            ),
            "d2_per_job_ceiling_bytes": SKILL_D2_PER_JOB_CEILING_BYTES,
            "d2_fixed_ceiling_bytes": SKILL_D2_FIXED_CEILING_BYTES,
            "fixed_planning_exceeds_d2_ceiling": (
                SKILL_PLANNING_FIXED_BYTES_CENTRAL > SKILL_D2_FIXED_CEILING_BYTES
            ),
            "trigger_freeze_blocked": False,
            "label": (
                "Gate 5 measured set consumed and frozen "
                "(2026-12-11, file 56): fixed 0.711/0.719 MiB "
                "passes D-2 8 MiB; marginal 163.84 B/job worst "
                "at 5.916 skills/job, 187.37 at W1 8.497, packed "
                "worst 193.92 (pass all vs 200 at realized "
                "densities); frozen charge 194 B/job with "
                "density guard (fail-closed above ~9.43 "
                "skills/job); E-R06 disarmed via "
                "assert_trigger_constants_freezable"
            ),
        },
        "required_from_track_c_m18": [
            "Gate 5 realized fixed overhead on the integrated "
            "schema (S11 disposable measurement: 0.625/0.633 MiB)",
            "Gate 5 realized skill bytes per job at admitted-corpus "
            "density (replaces 189 B/job W1 VA planning rate; VA "
            "final measured 159.42 @5.911 / 188.42 @8.494)",
            "skill storage growth per admission at 8,000-10,000 tenant cardinalities",
            "promotion-triggered skill recompute write amplification (bytes per promotion)",
        ],
        "track_b_gate2b_dep_e_s5": {
            "status": "received (disposable PG16/17 measured; hosted not measured)",
            "limiter_state_beta_mib": 0.547,
            "tenants_8000": {
                "state_mib": 7.44,
                "jobs_displaced": "2,294-2,861",
                "label": "measured (disposable)",
            },
            "tenants_10000": {
                "state_mib": 9.28,
                "jobs_displaced": "2,862-3,570",
                "label": "measured (disposable)",
            },
            "shared_host_10000": {
                "state_mib": 5.2,
                "label": "estimated (realistic shared-host)",
            },
            "trigger_input_range_mib_at_10000": "5.2-9.28",
            "one_mib_target": (
                "infeasible at scale; do not freeze trigger constants "
                "assuming 1 MiB"
            ),
            "budget_disposition": (
                "accepted (Uzair, 2026-12-08 15:43 IST): limiter "
                "reservation 9.28 MiB conservative provisional @10k "
                "tenants; reconcile vs integrated measurements later; "
                "avoid double-counting limiter storage already in "
                "measured DB consumption; projections account growth/"
                "index/expiration/cleanup/churn"
            ),
            "provisional_reservation_mib_at_10000": 9.28,
            "thresholds_unchanged": (
                "400 MiB budget, T-S1 320 MiB, T-S2 360 MiB, tombstone "
                "24/40 MiB, U-6 Option A, D-2 ceilings — no threshold "
                "relaxed to accommodate limiter growth"
            ),
            "gate2_code": "complete locally (7648b3b); B4-G2 preserved at 02bec4d0",
            "migration": (
                "authored down_revision 0024; renumbers after 0025 at "
                "integration reservation"
            ),
            "gate_c": (
                "B4-G2 preserved at 02bec4d0; joint fencing review "
                "can be scheduled when B calls it; no Gate C code "
                "before joint review passes"
            ),
            "still_required": [
                "staged-persistence in-flight bytes per concurrent persist "
                "(feeds S-1 reservation sizing)",
                "enrichment follow-up state bytes per deferred posting "
                "(contract-sensitive S-4 seam)",
                "integrated-measurement reconciliation of the 9.28 MiB "
                "provisional reservation (no double-count vs measured "
                "DB consumption)",
            ],
        },
        "not_measured": [
            "production inflow lambda and closure rate L (hosted extraction has never run)",
            "hosted quota accounting for WAL/backups against the 400 MiB budget",
            "production row widths (synthetic widths understate; safety factor "
            "covers until drift recalibration)",
        ],
        "u6_caps": {
            "status": "frozen Option A (Uzair, 2026-12-08 14:58 IST)",
            "soft_cap_bytes": TOMBSTONE_SOFT_CAP_BYTES,
            "hard_cap_bytes": TOMBSTONE_HARD_CAP_BYTES,
            "early_review_lambda_per_day": U6_EARLY_REVIEW_LAMBDA_PER_DAY,
            "horizon_years": TOMBSTONE_HORIZON_YEARS,
            "breach_scenario_label": (
                "lambda ~115/day is a scenario on measured costs, "
                "not measured hosted traffic"
            ),
        },
        "phase4_decision4_inputs": [
            "reconcile the 36 pre-existing offline failures against the green "
            "S1 baseline with cause evidence (not mere classification)",
            "combined deadlock-freedom test T-S1-10/T-S3-07 across admission, "
            "eviction, shedding and persist lock paths",
            "audit-history implications of P1 change_event capture-and-delete "
            "plus authorization verification before permanent adoption",
        ],
        "trigger_constants_frozen": True,
    }


# --- S-2 maintenance cadence (F2: production caller for the automatic
# responses). The real worker invokes this once per dispatch; it is
# cadence-gated so the common path is one budget read + one pressure
# read. Order: shed (expired rows become prune-eligible) -> reconcile
# (epoch reset, expiry, F1 prune, artifact + history sink) -> evict
# (self-gates on the hard cap). Each operation keeps its own claim /
# transaction discipline; failures surface in the report, never as a
# dispatch failure.
@dataclass
class MaintenanceReport:
    ran: bool = False
    skipped_reason: str | None = None
    pressure_band: PressureBand = PressureBand.NORMAL
    shed: ShedReport | None = None
    reconciliation: ReconciliationResult | None = None
    closed_evicted_pruned_total: int = 0
    eviction: EvictReport | None = None
    errors: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "ran": self.ran,
            "skipped_reason": self.skipped_reason,
            "pressure_band": str(self.pressure_band),
            "shed_totals": self.shed.totals if self.shed is not None else None,
            "closed_evicted_pruned": self.closed_evicted_pruned_total,
            "batch_logs_pruned": (
                self.reconciliation.batch_logs_pruned
                if self.reconciliation is not None else None
            ),
            "artifact_trigger": (
                self.reconciliation.pressure.trigger
                if self.reconciliation is not None else None
            ),
            "eviction_blocked": (
                self.eviction.blocked_reason if self.eviction is not None else None
            ),
            "evicted": (
                self.eviction.totals.get("evicted")
                if self.eviction is not None else None
            ),
            "errors": self.errors,
        }


async def run_storage_maintenance(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    config: AdmissionConfig | None = None,
    now: datetime | None = None,
    budget_s: float = DEFAULT_BUDGET_S,
    force: bool = False,
) -> MaintenanceReport:
    """Cadence-gated S-1/S-2 maintenance (F2 wiring).

    Runs when the reconciliation cadence has elapsed
    (``RECONCILE_CADENCE_S``) or pressure is at/above Pressure;
    otherwise returns a skipped report. Shed runs at Pressure+ (and
    whenever expired rows await the F1 prune gate), reconcile always
    runs when maintenance runs, eviction always runs (it pauses
    itself over the hard cap).
    """
    cfg = config if config is not None else AdmissionConfig()
    now_ref = now if now is not None else datetime.now(UTC)
    report = MaintenanceReport()
    async with session_factory() as session:
        budget = (await session.execute(_BUDGET_READ_SQL)).first()
        if budget is None:
            report.skipped_reason = "budget_missing"
            return report
        measured_at = budget.measured_at
        pressure = await tombstone_pressure(session)
        expired_pending = int(
            (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone "
                        "WHERE kind = 'closed_evicted' AND shed_stage < 2 "
                        "AND (state = 'expired' OR expires_at <= CAST(:now_ref AS timestamptz))"
                    ),
                    {"now_ref": now_ref},
                )
            ).scalar_one()
        )
    band = pressure_band(int(pressure["total_bytes"]), cfg)
    report.pressure_band = band
    cadence_due = (
        measured_at is None
        or (now_ref - measured_at).total_seconds() >= RECONCILE_CADENCE_S
    )
    pressure_due = _PRESSURE_RANK[band] >= _PRESSURE_RANK[PressureBand.PRESSURE]
    if not force and not cadence_due and not pressure_due and expired_pending == 0:
        report.skipped_reason = "cadence_not_due"
        return report
    report.ran = True
    # Reconcile first: its expiry sweep moves past-horizon rows to
    # state='expired', which is what makes them shed-eligible for the
    # F1 prune gate. Shed then lifts them to stage 2, and a second
    # reconcile prunes them and records the final artifact.
    try:
        report.reconciliation = await reconcile_storage_budget(
            session_factory, config=cfg, now=now_ref
        )
        report.closed_evicted_pruned_total += (
            report.reconciliation.closed_evicted_pruned
        )
        report.pressure_band = report.reconciliation.pressure.band
    except Exception as exc:
        report.errors.append(f"reconcile: {type(exc).__name__}: {exc}")
    async with session_factory() as session:
        expired_pending = int(
            (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone "
                        "WHERE kind = 'closed_evicted' AND state = 'expired' "
                        "AND shed_stage < 2"
                    )
                )
            ).scalar_one()
        )
    pressure_due = _PRESSURE_RANK[report.pressure_band] >= _PRESSURE_RANK[
        PressureBand.PRESSURE
    ]
    if pressure_due or expired_pending > 0:
        try:
            report.shed = await shed_tombstone_fields(
                session_factory, config=cfg, budget_s=budget_s, now=now_ref
            )
        except Exception as exc:  # maintenance never fails dispatch
            report.errors.append(f"shed: {type(exc).__name__}: {exc}")
        if report.shed is not None and not report.shed.blocked:
            try:
                report.reconciliation = await reconcile_storage_budget(
                    session_factory, config=cfg, now=now_ref
                )
                report.closed_evicted_pruned_total += (
                    report.reconciliation.closed_evicted_pruned
                )
                report.pressure_band = report.reconciliation.pressure.band
            except Exception as exc:
                report.errors.append(f"reconcile: {type(exc).__name__}: {exc}")
    try:
        report.eviction = await evict_closed_jobs(
            session_factory, budget_s=budget_s, storage_config=cfg, now=now_ref
        )
    except Exception as exc:
        report.errors.append(f"evict: {type(exc).__name__}: {exc}")
    return report
