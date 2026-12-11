"""Pure unit tests for Track E Phase 3 admission/pressure logic (S-1/S-2/S-4).

No database: estimate arithmetic, Gate A bands/ceilings, S-2 pressure
bands + U-6 Option A growth surfacing, drift classification, vanish
threshold, scheduler policy, admission-plan decision semantics, and a
lock-order audit of the admission SQL paths (T-S1-10 audit half; the
combined T-S1-10/T-S3-07 deadlock-freedom gate is Phase 4 Decision 4).
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from typing import ClassVar

import pytest

from jobindex.db import retention
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionPlan,
    DeferredReason,
    GateABand,
    LoneDeferralReason,
    PressureBand,
    StorageFootprintSnapshot,
    deferred_record_cap,
    drift_level,
    estimate_admission_bytes,
    evaluate_lone_board,
    evaluate_pressure_transition,
    gate_a_band,
    gate_a_ceiling,
    pressure_band,
    pressure_tightening_factor,
    scheduler_enqueue_policy,
    staging_projected_peak_bytes,
    tombstone_estimated_bytes,
    vanish_threshold_s,
)

MIB = 1024 * 1024
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def test_estimate_formula_matches_design() -> None:
    cfg = AdmissionConfig()
    # Gate 5 freeze 2026-12-11 (file 56): (2026 job + 194 frozen
    # skill charge (ceil of C Gate 5 packed W1 worst 193.92 B/job
    # at 8.497 skills/job; eligibility-basis worst 187.37) + 771
    # occurrence + 416 change event) * 1.55 ceil + 256 churn =
    # 5,537 retained-basis; E-R01 correction #2 adds the measured
    # VA skill-population transient 2,404 B/job post-multiplier:
    # admission marginal = 7,941 (was 7,934 at the 189 charge;
    # the +5 B/job charge increase only raises coverage).
    assert estimate_admission_bytes(
        new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=cfg
    ) == 7941
    # Deferred-only charge: ceil(936*1.55) + 256 (no change event:
    # a deferred posting writes a tombstone, not an event).
    assert estimate_admission_bytes(
        new_jobs=0, new_occurrences=0, deferred=1, accepted_count=1, config=cfg
    ) == 1707
    # Update-only charge: ceil(2*416*1.55) + 256 = 1,546 (2 measured
    # events per update; transient dead space is vacuum-reclaimed).
    assert estimate_admission_bytes(
        new_jobs=0, new_occurrences=0, deferred=0, accepted_count=1, config=cfg
    ) == 1546
    # Safety factor applies to the sum, churn to every accepted
    # posting; events = 2 new x1 + 2 updates x2 = 6.
    assert estimate_admission_bytes(
        new_jobs=2, new_occurrences=2, deferred=1, accepted_count=5, config=cfg
    ) == -(-((2 * 3407 + 936 + 4 * 416) * 155) // 100) + 5 * 256 + 2 * 2404


def test_estimate_covers_measured_slopes() -> None:
    """E-R01 conservative coverage vs Phase 3 measured slopes.

    Measured (disposable PG16): Phase 3 bulk slopes 4,857.856
    B/posting (2k-4k) and 4,927.488 B/posting (batch-1); deferred
    slope 599.7 B/row at 10k rows (Phase 2 W1). Phase 4 E-R01
    real-path proof: joec slope 3,911.7 B/new posting (job 3,003.7
    + occurrence 621.2 + event 286.7, 1.0 event/new), field-change
    events 415.7 B/event at 2.0 events/update (permanent churn cost
    831.4 B/update). The current-schema marginal (skill planning
    excluded, since the skill schema has not landed) must cover
    every measured slope; the charged marginal including skill
    planning must cover them with the future skill reserve on top.
    """
    cfg = AdmissionConfig()
    marginal = estimate_admission_bytes(
        new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=cfg
    )
    # Current-schema marginal: ceil((2026+771+416)*1.55) + 256.
    current_schema_marginal = -(-(3213 * 155) // 100) + 256
    assert current_schema_marginal == 5237
    assert marginal > current_schema_marginal
    assert current_schema_marginal >= 4927.488  # batch-1 bulk slope, measured
    assert current_schema_marginal >= 4857.856  # 2k-4k bulk slope, measured
    assert current_schema_marginal >= 3911.7  # E-R01 real-path slope, measured
    assert marginal >= 4857.856 + 194  # covers slope + frozen skill charge
    # Batch coverage: 1,000-posting reservation covers slope x N.
    batch = estimate_admission_bytes(
        new_jobs=1000, new_occurrences=1000, deferred=0,
        accepted_count=1000, config=cfg,
    )
    assert batch >= 4927.488 * 1000
    # Deferred charge covers the measured at-scale tombstone slope.
    deferred = estimate_admission_bytes(
        new_jobs=0, new_occurrences=0, deferred=1, accepted_count=1, config=cfg
    )
    assert deferred >= 599.7
    # Update-only charge covers permanent churn growth (2 events x
    # 415.7 B measured); transient dead space is vacuum-reclaimed
    # and reused (E-R01 waves 2-3).
    update = estimate_admission_bytes(
        new_jobs=0, new_occurrences=0, deferred=0, accepted_count=1, config=cfg
    )
    assert update >= 2 * 415.7
    # Per-unit marginal sum never under-charges the batch formula
    # (admission loop binds on marginals; ledger charges batch).
    assert marginal * 1000 >= batch


def test_skill_planning_guard_e_r06() -> None:
    """E-R06: Gate 5 measured set frozen; density guard fail-closed."""
    cfg = AdmissionConfig()
    # Gate 5 freeze 2026-12-11 (file 56): measured slot = 194
    # (ceil of packed W1 worst 193.92 B/job at 8.497 skills/job;
    # eligibility-basis worst 187.37, 5.916-density worst 163.84).
    assert cfg.skill_bytes_per_job == 194
    assert cfg.skill_measured is True
    assert cfg.effective_skill_bytes_per_job == 194
    assert retention.SKILL_PLANNING_BYTES_PER_JOB == 194
    # D-2 ceilings unchanged and binding.
    assert retention.SKILL_D2_PER_JOB_CEILING_BYTES == 200
    assert retention.SKILL_D2_FIXED_CEILING_BYTES == 8 * MIB
    # Planning reserve: variable + Gate 5 measured fixed
    # (0.711 MiB @2 epochs; PASS vs D-2 8 MiB).
    reserve = retention.skill_planning_reserve_bytes(1000)
    assert reserve == 1000 * 194 + retention.SKILL_PLANNING_FIXED_BYTES_CENTRAL
    assert retention.SKILL_PLANNING_FIXED_BYTES_CENTRAL == int(0.711 * MIB)
    assert retention.SKILL_PLANNING_FIXED_BYTES_COEXISTENCE == int(0.719 * MIB)
    reserve_coex = retention.skill_planning_reserve_bytes(1000, coexistence=True)
    assert reserve_coex > reserve
    assert retention.SKILL_PLANNING_FIXED_BYTES_CENTRAL < 8 * MIB  # Gate 5 pass
    # E-R06 disarmed via the intended mechanism: the frozen
    # measured set passes the freeze guard.
    retention.assert_trigger_constants_freezable(cfg)
    retention.assert_trigger_constants_freezable()
    # Unmeasured-zero still cannot support claims.
    unmeasured = AdmissionConfig(skill_measured=False, skill_bytes_per_job=0)
    with pytest.raises(RuntimeError, match="unmeasured"):
        retention.assert_trigger_constants_freezable(unmeasured)
    assert unmeasured.effective_skill_bytes_per_job == 194  # planning binds
    # Claiming measured with a zero value is rejected at config level.
    with pytest.raises(ValueError, match="skill_measured"):
        AdmissionConfig(skill_measured=True, skill_bytes_per_job=0)
    # Measured values inside D-2 pass; breaches stop-and-decide.
    ok = AdmissionConfig(
        skill_measured=True, skill_bytes_per_job=150, skill_fixed_bytes=4 * MIB
    )
    assert ok.effective_skill_bytes_per_job == 194  # density floor binds
    retention.assert_trigger_constants_freezable(ok)
    breach_job = AdmissionConfig(
        skill_measured=True, skill_bytes_per_job=201, skill_fixed_bytes=4 * MIB
    )
    with pytest.raises(RuntimeError, match="D-2"):
        retention.assert_trigger_constants_freezable(breach_job)
    breach_fixed = AdmissionConfig(
        skill_measured=True, skill_bytes_per_job=150, skill_fixed_bytes=9 * MIB
    )
    with pytest.raises(RuntimeError, match="D-2"):
        retention.assert_trigger_constants_freezable(breach_fixed)


def test_skill_density_guard_boundaries() -> None:
    """Density guard: charge escalates; >~9.43 skills/job fails closed."""
    charge = retention.skill_density_charge_bytes
    # At/below the W1 basis the frozen 194 floor binds.
    assert charge(5.916) == 194
    assert charge(8.497) == 194
    # Escalation on the packed-basis fit above W1.
    assert charge(9.0) == 197
    assert charge(9.43) == 200  # last density inside the ceiling
    assert charge(9.44) == 201  # first density breaching it
    assert charge(12.013) == 222  # C sensitivity density: fail-closed
    with pytest.raises(ValueError, match="density"):
        charge(0)
    # Guard: W1 density passes; sensitivity density stop-and-decides.
    retention.assert_trigger_constants_freezable(
        AdmissionConfig(skill_density_per_job=8.497)
    )
    with pytest.raises(RuntimeError, match="density guard"):
        retention.assert_trigger_constants_freezable(
            AdmissionConfig(skill_density_per_job=12.013)
        )
    # Effective charge follows measured density.
    assert AdmissionConfig(skill_density_per_job=9.0).effective_skill_bytes_per_job == 197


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
    # Integrated structure: deferred tombstone writes live in
    # _persist_accepted, which ingest_listing runs before true-up.
    persist_src = inspect.getsource(ingestion._persist_accepted)
    assert "record_deferred_posting(" in persist_src
    assert ingest_src.index("_persist_accepted(") < ingest_src.index(
        "true_up_reservation("
    )
    # Rejoin clusters (position 4) lock before the occurrence load
    # (position 5) in ingest_listing; rindex skips the helper defs.
    assert ingest_src.index("lock_rejoin_clusters(") < ingest_src.rindex(
        "await load_occurrences()"
    )


def test_e_r02_record_cap_charges() -> None:
    cfg = AdmissionConfig()
    # Default record cap derives the frozen U-6 hard cap.
    assert deferred_record_cap(cfg) == 40 * MIB
    assert deferred_record_cap(
        AdmissionConfig(deferred_record_cap_bytes=3000)
    ) == 3000
    with pytest.raises(ValueError):
        AdmissionConfig(deferred_record_cap_bytes=0)
    # Safety-factored charges: deferred ceil(936*1.55)=1,451
    # (Decision-4 PG16 measurement: real snapshot rows 936 B logical,
    # 1,119.6 B/row physical incl. indexes), closed ceil(384*1.55)=596.
    assert tombstone_estimated_bytes(
        closed_rows=0, deferred_rows=0, inflight_deferred=0, config=cfg
    ) == 0
    assert tombstone_estimated_bytes(
        closed_rows=1, deferred_rows=1, inflight_deferred=1, config=cfg
    ) == 596 + 1451 + 1451
    # At the frozen hard cap the deferred-only capacity is finite:
    # floor(40 MiB / 1,451) = 28,906 rows, never unbounded.
    capacity = (40 * MIB) // 1451
    assert tombstone_estimated_bytes(
        closed_rows=0, deferred_rows=capacity, inflight_deferred=0, config=cfg
    ) <= 40 * MIB
    assert tombstone_estimated_bytes(
        closed_rows=0, deferred_rows=capacity + 1, inflight_deferred=0, config=cfg
    ) > 40 * MIB


def test_g4_pressure_state_carries_history_and_shed_pruned() -> None:
    cfg = AdmissionConfig()
    previous = {
        "armed": {},
        "artifact_history": [{"trigger": "band_entry:over_hard", "decision": None}],
        "shed_unreclaimed_pruned_bytes": 12345,
    }
    evaluation = evaluate_pressure_transition(
        tombstone_bytes=0, config=cfg, previous_state=previous, now=NOW
    )
    # G4: _s2 rebuild must not drop prior artifacts or the carried
    # shed-pruned total.
    assert evaluation.next_state["artifact_history"] == previous["artifact_history"]
    assert evaluation.next_state["shed_unreclaimed_pruned_bytes"] == 12345


# --- E-R08 storage-aware lone-board admission (Option (a)) ----------------

def _snapshot(resident_mib: float, outstanding: int = 0, *, age_s: float = 0,
              drift: int = 0, reconcile_age_s: float = 0) -> StorageFootprintSnapshot:
    return StorageFootprintSnapshot(
        resident_bytes=int(resident_mib * MIB),
        outstanding_reservation_bytes=outstanding,
        measured_at=NOW - timedelta(seconds=age_s),
        epoch=1,
        counter_drift_bytes=drift,
        reliable=drift <= MIB,
        full_reconcile_at=NOW - timedelta(seconds=reconcile_age_s),
        full_reconcile_age_s=reconcile_age_s,
    )


def test_staging_peak_formula_matches_b37_charge() -> None:
    # B37 charge = max(postings x 700 B, logical x 1.40) x 1.47.
    assert staging_projected_peak_bytes(25_000) == 25_725_000
    assert staging_projected_peak_bytes(100_000) == 102_900_000
    # Logical term dominates when payloads are wide.
    assert staging_projected_peak_bytes(1_000, logical_bytes=10 * MIB) == int(
        10 * MIB * 1.40 * 1.47
    ) or staging_projected_peak_bytes(1_000, logical_bytes=10 * MIB) > 10 * MIB


def test_lone_board_matrix_small_medium_near_capacity() -> None:
    cfg = AdmissionConfig()
    peaks = {n: staging_projected_peak_bytes(n) for n in (25_000, 40_000, 60_000, 100_000)}
    # Small resident (100 MiB): usable headroom 240 MiB, all admit;
    # 40k+ are lone exceptions (peak above the 30 MiB envelope).
    for n, peak in peaks.items():
        d = evaluate_lone_board(_snapshot(100), candidate_peak_bytes=peak, config=cfg, now=NOW)
        assert d.admitted, (n, d)
        assert d.lone_exception is (peak > 30 * MIB)
    # Medium (250 MiB): headroom 90 MiB; 100k cannot fit even
    # cleared -> oversized_blocked with a supported boundary.
    d = evaluate_lone_board(
        _snapshot(250), candidate_peak_bytes=peaks[100_000], config=cfg, now=NOW
    )
    assert not d.admitted and d.reason is LoneDeferralReason.OVERSIZED_BLOCKED
    assert d.supported_max_postings == (90 * MIB) // 1029
    d = evaluate_lone_board(
        _snapshot(250), candidate_peak_bytes=peaks[60_000], config=cfg, now=NOW
    )
    assert d.admitted and d.lone_exception
    # Near capacity (320 MiB): headroom 20 MiB; even 25k blocked.
    d = evaluate_lone_board(
        _snapshot(320), candidate_peak_bytes=peaks[25_000], config=cfg, now=NOW
    )
    assert not d.admitted and d.reason is LoneDeferralReason.OVERSIZED_BLOCKED
    # E-cap corpus (362.4 MiB): hard headroom exists (37.6 MiB)
    # but the binding usable cap admits nothing -- the 400 MiB
    # contract cannot be bypassed through the lone path.
    d = evaluate_lone_board(
        _snapshot(362.4), candidate_peak_bytes=peaks[25_000], config=cfg, now=NOW
    )
    assert not d.admitted and d.hard_headroom_bytes > peaks[25_000]


def test_lone_board_storage_headroom_vs_oversized() -> None:
    cfg = AdmissionConfig()
    peak60 = staging_projected_peak_bytes(60_000)
    # Resident 250 + outstanding 40 MiB: headroom 50 MiB < peak,
    # but the board fits once outstanding clears.
    d = evaluate_lone_board(
        _snapshot(250, outstanding=40 * MIB), candidate_peak_bytes=peak60,
        config=cfg, now=NOW,
    )
    assert not d.admitted and d.reason is LoneDeferralReason.STORAGE_HEADROOM


def test_lone_board_fail_closed_stale_and_drift() -> None:
    cfg = AdmissionConfig()
    peak = staging_projected_peak_bytes(25_000)
    # Lone bound 120 s: 119 s admits, 121 s fails closed even
    # though general S-1 admission (900 s) would still be fresh.
    snap = _snapshot(100, age_s=119)
    assert evaluate_lone_board(snap, candidate_peak_bytes=peak, config=cfg, now=NOW).admitted
    snap = _snapshot(100, age_s=121)
    d = evaluate_lone_board(snap, candidate_peak_bytes=peak, config=cfg, now=NOW)
    assert not d.admitted and d.reason is LoneDeferralReason.ACCOUNTING_STALE
    assert not snap.stale_general(NOW, cfg) and snap.stale_for_lone(NOW, cfg)
    # Drift beyond 1 MiB and missing snapshot both fail closed.
    d = evaluate_lone_board(
        _snapshot(100, drift=2 * MIB), candidate_peak_bytes=peak, config=cfg, now=NOW
    )
    assert not d.admitted and d.reason is LoneDeferralReason.ACCOUNTING_STALE
    d = evaluate_lone_board(None, candidate_peak_bytes=peak, config=cfg, now=NOW)
    assert not d.admitted and d.reason is LoneDeferralReason.ACCOUNTING_STALE


def test_lone_board_normal_path_cap_is_envelope_min_headroom() -> None:
    cfg = AdmissionConfig()
    snap = _snapshot(335)  # usable headroom 5 MiB
    d = evaluate_lone_board(
        snap, candidate_peak_bytes=10 * MIB, config=cfg, now=NOW
    )
    assert not d.admitted and not d.lone_exception
    assert d.cap_bytes == 5 * MIB


# --- Section 57 integration safeguards ---------------------------

def test_lone_board_fails_closed_on_stale_full_reconcile() -> None:
    cfg = AdmissionConfig()
    peak = staging_projected_peak_bytes(25_000)
    # Measurement clock fresh, full-reconcile evidence past its
    # bound: refreshes must not mask stale pressure/pruning
    # evidence, so the lone path fails closed.
    snap = _snapshot(100, reconcile_age_s=cfg.full_reconcile_stale_after_s + 1)
    assert not snap.stale_for_lone(NOW, cfg)
    assert snap.full_reconcile_stale(cfg)
    d = evaluate_lone_board(snap, candidate_peak_bytes=peak, config=cfg, now=NOW)
    assert not d.admitted and d.reason is LoneDeferralReason.ACCOUNTING_STALE
    # At the bound exactly the evidence is still admissible.
    snap = _snapshot(100, reconcile_age_s=cfg.full_reconcile_stale_after_s)
    assert evaluate_lone_board(
        snap, candidate_peak_bytes=peak, config=cfg, now=NOW
    ).admitted
    # A snapshot without reconcile-age evidence is stale, never fresh.
    bare = StorageFootprintSnapshot(
        resident_bytes=100 * MIB, outstanding_reservation_bytes=0,
        measured_at=NOW, epoch=1, counter_drift_bytes=0, reliable=True,
    )
    assert bare.full_reconcile_stale(cfg)


def test_full_reconcile_clock_bootstrap_and_marker() -> None:
    class _Budget:
        measured_at = NOW - timedelta(seconds=5000)
        relation_bytes: ClassVar[dict] = {}

    # Pre-marker rows age from measured_at (bootstrap fallback).
    assert retention.full_reconcile_age_s(_Budget(), NOW) == 5000
    assert retention.full_reconcile_at(_Budget()) is None

    class _Marked(_Budget):
        relation_bytes: ClassVar[dict] = {
            "_full_reconcile": {
                "at": (NOW - timedelta(seconds=60)).isoformat(), "epoch": 7,
            }
        }

    # Once stamped, the marker governs regardless of measured_at.
    assert retention.full_reconcile_age_s(_Marked(), NOW) == 60
    assert not retention.full_reconcile_stale(_Marked(), NOW, AdmissionConfig())


def test_op_reservation_sweep_is_exactly_once_arithmetic() -> None:
    class _Budget:
        relation_bytes: ClassVar[dict] = {
            "_op_reservations": [
                {"id": "a", "kind": "prefix_backfill", "bytes": 100,
                 "expires_at": (NOW + timedelta(seconds=60)).isoformat()},
                {"id": "b", "kind": "reindex_maintenance", "bytes": 200,
                 "expires_at": (NOW - timedelta(seconds=1)).isoformat()},
                {"id": "bad", "bytes": "x"},
            ]
        }

    assert retention.op_reservation_bytes(_Budget(), NOW) == 100
    kept, swept = retention._sweep_op_reservations(_Budget(), NOW)
    assert [op["id"] for op in kept] == ["a"]
    assert swept == 200  # malformed entry sweeps at zero charge


def test_prefix_backfill_transient_pricing() -> None:
    assert retention.prefix_backfill_transient_bytes(0) == 0
    assert retention.prefix_backfill_transient_bytes(54_741) == 54_741 * 435
    with pytest.raises(ValueError):
        retention.prefix_backfill_transient_bytes(-1)


def test_resident_bytes_excludes_staging_marker() -> None:
    """Section 59: resident = physical total - staging at measurement."""

    class _Marked:
        measured_db_bytes = 250 * MIB
        relation_bytes: ClassVar[dict] = {"_staging_bytes_at_measurement": 60 * MIB}

    class _Legacy:
        measured_db_bytes = 250 * MIB
        relation_bytes: ClassVar[dict] = {}

    class _Bad:
        measured_db_bytes = 250 * MIB
        relation_bytes: ClassVar[dict] = {"_staging_bytes_at_measurement": "x"}

    assert retention.staging_bytes_at_measurement(_Marked()) == 60 * MIB
    assert retention.resident_bytes(_Marked()) == 190 * MIB
    # Legacy/malformed markers: inexact basis, conservative total.
    assert retention.staging_bytes_at_measurement(_Legacy()) is None
    assert retention.resident_bytes(_Legacy()) == 250 * MIB
    assert retention.staging_bytes_at_measurement(_Bad()) is None
    assert retention.resident_bytes(_Bad()) == 250 * MIB


def test_lone_evaluation_fails_closed_on_inexact_resident_basis() -> None:
    cfg = AdmissionConfig()
    inexact = StorageFootprintSnapshot(
        resident_bytes=100 * MIB, outstanding_reservation_bytes=0,
        measured_at=NOW, epoch=1, counter_drift_bytes=0, reliable=True,
        staging_bytes_excluded=0, resident_basis_exact=False,
        full_reconcile_at=NOW, full_reconcile_age_s=0.0,
    )
    decision = retention.evaluate_lone_board(
        inexact,
        candidate_peak_bytes=retention.staging_projected_peak_bytes(25_000),
        config=cfg, now=NOW,
    )
    assert not decision.admitted
    assert decision.reason is retention.LoneDeferralReason.ACCOUNTING_STALE
