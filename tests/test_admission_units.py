"""Pure unit tests for Track E Phase 3 admission/pressure logic (S-1/S-2/S-4).

No database: estimate arithmetic, Gate A bands/ceilings, S-2 pressure
bands + U-6 Option A growth surfacing, drift classification, vanish
threshold, scheduler policy, admission-plan decision semantics, and a
lock-order audit of the admission SQL paths (T-S1-10 audit half; the
combined T-S1-10/T-S3-07 deadlock-freedom gate is Phase 4 Decision 4).
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime

import pytest

from jobindex.db import retention
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionPlan,
    DeferredReason,
    GateABand,
    PressureBand,
    drift_level,
    estimate_admission_bytes,
    evaluate_pressure_transition,
    gate_a_band,
    gate_a_ceiling,
    pressure_band,
    pressure_tightening_factor,
    scheduler_enqueue_policy,
    vanish_threshold_s,
)

MIB = 1024 * 1024
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_estimate_formula_matches_design() -> None:
    cfg = AdmissionConfig()
    # Phase 3 calibrated: (2026 job + 0 skill + 771 occurrence) * 1.55
    # ceil + 256 churn = 4,592 (measured slope 4,857.9 B/posting at
    # 2k-4k scale; Phase 0 at-scale marginal 3,400.0 B/job).
    assert estimate_admission_bytes(
        new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=cfg
    ) == 4592
    # Deferred-only charge: ceil(600*1.55) + 256.
    assert estimate_admission_bytes(
        new_jobs=0, new_occurrences=0, deferred=1, accepted_count=1, config=cfg
    ) == 1186
    # Safety factor applies to the sum, churn to every accepted posting.
    assert estimate_admission_bytes(
        new_jobs=2, new_occurrences=2, deferred=1, accepted_count=5, config=cfg
    ) == -(-((2 * 2797 + 600) * 155) // 100) + 5 * 256


def test_gate_a_bands_and_ceilings() -> None:
    cfg = AdmissionConfig()
    assert gate_a_band(320 * MIB) is GateABand.NORMAL
    assert gate_a_band(320 * MIB + 1) is GateABand.THROTTLE
    assert gate_a_band(340 * MIB) is GateABand.THROTTLE
    assert gate_a_band(340 * MIB + 1) is GateABand.RESTRICT
    assert gate_a_band(360 * MIB) is GateABand.RESTRICT
    assert gate_a_band(360 * MIB + 1) is GateABand.PAUSE
    assert gate_a_ceiling(GateABand.NORMAL, "dormant", cfg) == cfg.usable_bytes
    assert gate_a_ceiling(GateABand.THROTTLE, "cool", cfg) == cfg.usable_bytes
    assert gate_a_ceiling(GateABand.RESTRICT, "hot", cfg) == cfg.restrict_ceiling_bytes
    assert gate_a_ceiling(GateABand.RESTRICT, "warm", cfg) is None
    assert gate_a_ceiling(GateABand.PAUSE, "hot", cfg) is None


def test_pressure_bands_use_frozen_u6_caps() -> None:
    cfg = AdmissionConfig()
    assert cfg.tombstone_soft_cap_bytes == 24 * MIB
    assert cfg.tombstone_hard_cap_bytes == 40 * MIB
    assert pressure_band(0, cfg) is PressureBand.NORMAL
    assert pressure_band(int(24 * MIB * 0.5), cfg) is PressureBand.WATCH
    assert pressure_band(int(24 * MIB * 0.75), cfg) is PressureBand.PRESSURE
    assert pressure_band(24 * MIB, cfg) is PressureBand.OVER_SOFT
    assert pressure_band(40 * MIB, cfg) is PressureBand.OVER_SOFT
    assert pressure_band(40 * MIB + 1, cfg) is PressureBand.OVER_HARD
    # S-2 automatic responses: tightening only (T-S2-06 pre-approved set).
    assert pressure_tightening_factor(PressureBand.PRESSURE, approved=True) == 1.0
    assert pressure_tightening_factor(PressureBand.PRESSURE, approved=False) == 0.75
    assert pressure_tightening_factor(PressureBand.OVER_SOFT, approved=True) == 0.75
    assert pressure_tightening_factor(PressureBand.WATCH, approved=False) == 1.0


def test_drift_levels() -> None:
    cfg = AdmissionConfig()
    accounted = 300 * MIB
    assert drift_level(0, accounted, cfg) == "silent"
    assert drift_level(2 * MIB, accounted, cfg) == "silent"
    assert drift_level(3 * MIB, accounted, cfg) == "warning"
    assert drift_level(9 * MIB, accounted, cfg) == "review"
    # >2% of accounted is review even below the absolute review bytes.
    assert drift_level(int(0.021 * accounted), accounted, cfg) == "review"
    assert drift_level(-9 * MIB, accounted, cfg) == "review"


def test_shed_age_thresholds_f3() -> None:
    # F3: Over-soft sheds incrementally more aggressively than Pressure.
    assert retention.shed_age_thresholds(retention.PressureBand.NORMAL) == (365, 730)
    assert retention.shed_age_thresholds(retention.PressureBand.WATCH) == (365, 730)
    assert retention.shed_age_thresholds(retention.PressureBand.PRESSURE) == (180, 730)
    assert retention.shed_age_thresholds(retention.PressureBand.OVER_SOFT) == (90, 365)
    assert retention.shed_age_thresholds(retention.PressureBand.OVER_HARD) == (90, 365)


def test_vanish_threshold_floor() -> None:
    assert vanish_threshold_s("hot") == 72 * 3600  # max(72h, 2*6h)
    assert vanish_threshold_s("dormant") == 2 * 72 * 3600
    assert vanish_threshold_s("unknown-tier") == 72 * 3600


def test_scheduler_policy_shapes() -> None:
    normal = scheduler_enqueue_policy(
        accounted_bytes=100 * MIB, accounting_stale=False, tombstone_over_hard=False
    )
    assert normal["band"] is GateABand.NORMAL
    assert normal["limit_cap"] is None and normal["allowed_tiers"] is None
    throttle = scheduler_enqueue_policy(
        accounted_bytes=330 * MIB, accounting_stale=False, tombstone_over_hard=False
    )
    assert throttle["limit_cap"] == 10 and throttle["allowed_tiers"] == {"hot", "warm"}
    restrict = scheduler_enqueue_policy(
        accounted_bytes=350 * MIB, accounting_stale=False, tombstone_over_hard=False
    )
    assert restrict["limit_cap"] == 5 and restrict["onboarding_paused"] is True
    pause = scheduler_enqueue_policy(
        accounted_bytes=100 * MIB, accounting_stale=True, tombstone_over_hard=False
    )
    assert pause["band"] is GateABand.PAUSE
    assert pause["limit_cap"] == 3 and pause["closure_priority"] is True
    over_hard = scheduler_enqueue_policy(
        accounted_bytes=100 * MIB, accounting_stale=False, tombstone_over_hard=True
    )
    assert over_hard["band"] is GateABand.PAUSE


def _eval(bytes_: int, prev=None, **kw):
    return evaluate_pressure_transition(
        tombstone_bytes=bytes_,
        config=AdmissionConfig(),
        previous_state=prev,
        now=NOW,
        **kw,
    )


def test_pressure_hysteresis_one_artifact_per_crossing() -> None:
    cfg = AdmissionConfig()
    watch = int(cfg.tombstone_soft_cap_bytes * 0.5)
    first = _eval(watch)
    assert first.trigger == "band_entry:watch" and first.artifact_due
    # Same band again with carried state: no re-fire.
    second = _eval(watch, prev=first.next_state)
    assert second.trigger is None and not second.artifact_due
    # Drop below 65% of the watch threshold re-arms; crossing fires again.
    rearmed = _eval(int(watch * 0.6), prev=second.next_state)
    third = _eval(watch, prev=rearmed.next_state)
    assert third.trigger == "band_entry:watch"
    # Caps frozen under U-6 Option A; horizons never change (T-S2-06).
    assert first.next_state["caps_frozen"] is True
    assert first.next_state["u6_option"] == "A"
    assert first.next_state["early_review_lambda_per_day"] == 100
    assert not first.eviction_paused and not first.admission_paused
    over_hard = _eval(cfg.tombstone_hard_cap_bytes + 1)
    assert over_hard.eviction_paused and over_hard.admission_paused


def test_u6_early_review_lambda_trigger() -> None:
    fired = _eval(1024, lambda_hat_per_day=100.0, lambda_7d_per_day=100.0)
    assert fired.trigger == "early_review_lambda"
    assert fired.lambda_hat_per_day == 100.0
    # Hysteresis: still above threshold but disarmed -> no re-fire.
    again = _eval(1024, prev=fired.next_state, lambda_hat_per_day=150.0)
    assert again.trigger is None
    # Re-arm below 65/day, then fire again.
    cleared = _eval(1024, prev=again.next_state, lambda_hat_per_day=10.0)
    refired = _eval(1024, prev=cleared.next_state, lambda_hat_per_day=120.0)
    assert refired.trigger == "early_review_lambda"
    below = _eval(1024, lambda_hat_per_day=99.9)
    assert below.trigger is None


def test_u6_sudden_growth_and_projection_triggers() -> None:
    sudden = _eval(1024, lambda_hat_per_day=40.0, lambda_7d_per_day=120.0)
    assert sudden.sudden_growth is True
    assert sudden.trigger == "sudden_growth"
    cfg = AdmissionConfig()
    # Growth that reaches the soft cap in ~10 days surfaces early.
    growth = (cfg.tombstone_soft_cap_bytes - 1024) / 10.0
    projected = _eval(1024, growth_bytes_per_day=growth)
    assert projected.trigger == "projected_soft_cap"
    assert projected.projected_days_to_soft == pytest.approx(10.0, rel=0.01)
    # Slow growth: no projection trigger.
    slow = _eval(1024, growth_bytes_per_day=1024.0)
    assert slow.trigger is None
    assert slow.projected_days_to_hard is not None and slow.projected_days_to_hard > 90


def test_admission_plan_decision_semantics() -> None:
    plan = AdmissionPlan(
        source_id=retention.uuid4(),
        fetch_run_id=None,
        worker_id="w",
        claim_token=None,
        config=AdmissionConfig(),
    )
    # Existing jobs are never gated, even with no decision recorded.
    assert plan.decision_for("a", is_existing=True).admitted is True
    # Unknown identity with no decision and healthy accounting admits.
    assert plan.decision_for("a", is_existing=False).admitted is True
    stale = AdmissionPlan(
        source_id=plan.source_id,
        fetch_run_id=None,
        worker_id="w",
        claim_token=None,
        config=AdmissionConfig(),
        accounting_stale=True,
        probe_failed=True,
    )
    decision = stale.decision_for("b", is_existing=False)
    assert decision.admitted is False
    assert decision.reason is DeferredReason.ACCOUNTING_STALE
    assert stale.decision_for("b", is_existing=True).admitted is True


def test_lock_order_audit_admission_paths() -> None:
    """T-S1-10 (audit half): named lock-order assertions on SQL paths.

    8-position order: 1 budget, 2 source, 3 job, 4 cluster,
    5 occurrence, 6 change_event, 7 tombstone, 8 reservation.
    Reserve probes (no locks) precede the budget lock; the reservation
    insert follows it. True-up touches only the reservation row.
    Delta/release lock budget before reservation. Persist-side
    tombstone writes (position 7) precede true-up (position 8) in the
    ingestion module.
    """
    # Gate C merged order (joint review): the storage subsequence of
    # MERGED_LOCK_ORDER must match the Phase 3 8-position order, with
    # Track B rate tables between retention_state and job.
    order = retention.MERGED_LOCK_ORDER
    assert order[0] == "storage_budget_state"
    assert order.index("retention_state") < order.index("rate_domain")
    assert order.index("rate_domain") < order.index("rate_reservation")
    assert order.index("rate_reservation") < order.index("job")
    assert order.index("job") < order.index("job_cluster")
    assert order.index("job_cluster") < order.index("job_occurrence")
    assert order.index("job_occurrence") < order.index("change_event")
    assert order.index("change_event") < order.index("job_tombstone")
    assert order[-1] == "storage_admission_reservation"
    reserve_src = inspect.getsource(retention._reserve_admission_txn)
    assert reserve_src.index("_PROBE_JOBS_SQL") < reserve_src.index("_BUDGET_LOCK_SQL")
    assert reserve_src.index("_BUDGET_LOCK_SQL") < reserve_src.index("_INSERT_RESERVATION_SQL")
    # Shared-session mode runs the same body in a savepoint (strategy).
    wrapper_src = inspect.getsource(retention.reserve_admission)
    assert "begin_nested()" in wrapper_src
    assert "_BUDGET_LOCK_SQL" not in inspect.getsource(retention.true_up_reservation)
    for fn in (retention.apply_reservation_delta, retention.release_reservation):
        src = inspect.getsource(fn)
        assert src.index("_BUDGET_LOCK_SQL") < src.index("_LOCK_RESERVATION_SQL")
    from jobindex.db import ingestion

    ingest_src = inspect.getsource(ingestion.ingest_listing)
    assert ingest_src.index("reserve_admission(") < ingest_src.index("load_jobs()")
    assert ingest_src.index("record_deferred_posting(") < ingest_src.index(
        "true_up_reservation("
    )
    # Rejoin clusters (position 4) lock before the occurrence load
    # (position 5) in the persist segment; rindex skips the helper defs.
    assert ingest_src.index("lock_rejoin_clusters(") < ingest_src.rindex(
        "await load_occurrences()"
    )
