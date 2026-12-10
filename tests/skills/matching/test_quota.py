"""Quota-class admission + shape-policy tests (C3 continuation).

Pins Decision 3 accounting: quota <=1 globally, total <=2, rejection
is budget_deferred; quota shape mandate A-pruned/B2g with recorded
exact fallback; 2 s timeout retained; quota time numerics not_frozen
(never a pass) until V6 freezes them.
"""

from __future__ import annotations

import threading

import pytest

from jobindex.skills.matching import admission, quota
from jobindex.skills.matching.quota import MatchClass, RejectReason, ShapeForm

S = MatchClass.STANDARD
Q = MatchClass.QUOTA_200


def test_classify_threshold() -> None:
    assert quota.classify(100) is S
    assert quota.classify(101) is Q
    assert quota.classify(200) is Q
    assert quota.classify(0) is S
    with pytest.raises(ValueError):
        quota.classify(-1)


def test_classify_sigma_df_only_when_bound_frozen() -> None:
    assert quota.classify(50, sigma_df=10**9, sigma_df_bound=None) is S
    assert quota.classify(50, sigma_df=10**9, sigma_df_bound=1000) is Q
    assert quota.classify(50, sigma_df=999, sigma_df_bound=1000) is S


def test_one_quota_plus_one_standard_admitted() -> None:
    gate = quota.ClassAdmissionGate()
    q = gate.try_acquire(Q)
    s = gate.try_acquire(S)
    assert q.admitted and s.admitted
    assert gate.held_total == 2 and gate.held_quota == 1


def test_second_quota_deferred_quota_full() -> None:
    gate = quota.ClassAdmissionGate()
    assert gate.try_acquire(Q).admitted
    second = gate.try_acquire(Q)
    assert not second.admitted
    assert second.reason is RejectReason.QUOTA_FULL
    assert second.state == "budget_deferred"


def test_two_standards_fill_gate_quota_defers_total_full() -> None:
    gate = quota.ClassAdmissionGate()
    assert gate.try_acquire(S).admitted
    assert gate.try_acquire(S).admitted
    third_s = gate.try_acquire(S)
    assert third_s.reason is RejectReason.TOTAL_FULL
    q = gate.try_acquire(Q)
    assert not q.admitted and q.state == "budget_deferred"


def test_release_frees_quota_slot() -> None:
    gate = quota.ClassAdmissionGate()
    token = gate.try_acquire(Q).token
    assert token is not None
    gate.release(token)
    assert gate.held_quota == 0
    assert gate.try_acquire(Q).admitted


def test_concurrent_acquirers_never_break_accounting() -> None:
    gate = quota.ClassAdmissionGate()
    outcomes: list[quota.AdmissionOutcome] = []
    lock = threading.Lock()

    def worker(cls: MatchClass) -> None:
        out = gate.try_acquire(cls)
        with lock:
            outcomes.append(out)

    threads = [threading.Thread(target=worker, args=(Q if i % 2 else S,)) for i in range(32)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    admitted = [o for o in outcomes if o.admitted]
    assert len(admitted) == 2
    assert sum(1 for o in admitted if o.token and o.token.match_class is Q) <= 1
    assert gate.held_total == 2 and gate.held_quota <= 1


def test_admission_slot_releases_on_exception() -> None:
    gate = quota.ClassAdmissionGate()
    with pytest.raises(RuntimeError):
        with quota.admission_slot(gate, Q):
            assert gate.held_quota == 1
            raise RuntimeError("simulated timeout cancellation")
    assert gate.held_total == 0 and gate.held_quota == 0
    # Slot reusable immediately after cancellation cleanup.
    with quota.admission_slot(gate, Q):
        assert gate.held_quota == 1


def test_admission_slot_raises_when_deferred() -> None:
    gate = quota.ClassAdmissionGate()
    gate.try_acquire(Q)
    with pytest.raises(admission.AdmissionRejected):
        with quota.admission_slot(gate, Q):
            pass  # pragma: no cover


def test_quota_shape_mandate() -> None:
    d = quota.select_shape(Q, 103_230, multi_skill=True)
    assert d.form is ShapeForm.A_PRUNED
    assert d.fallback is ShapeForm.A_ARR
    proven = quota.select_shape(Q, 103_230, multi_skill=True, proof_holds=True)
    assert proven.form is ShapeForm.A_PRUNED and proven.exact
    failed = quota.select_shape(Q, 103_230, multi_skill=True, proof_holds=False)
    assert failed.form is ShapeForm.A_ARR and failed.exact
    b2g = quota.select_shape(Q, 103_230, multi_skill=True, b2g_floors_proven=True)
    assert b2g.form is ShapeForm.B2G and not b2g.exact


def test_single_pair_routes_exact() -> None:
    d = quota.select_shape(Q, 28_308, multi_skill=False)
    assert d.form is ShapeForm.A_ARR and d.exact


def test_standard_routing() -> None:
    assert quota.select_shape(S, 8_943, multi_skill=True).form is ShapeForm.A_ARR
    assert quota.select_shape(S, 32_167, multi_skill=True).form is ShapeForm.A_PRUNED


def test_timeout_and_gates_retained() -> None:
    assert quota.STATEMENT_TIMEOUT_MS == 2000
    assert quota.STANDARD_GATES.median_ms == 500.0
    assert quota.STANDARD_GATES.p95_ms == 1000.0
    assert quota.QUOTA_GATES.median_ms is None  # frozen from V6, not relaxed
    assert quota.QUOTA_MAX_CONCURRENT == 1
    assert quota.TOTAL_MAX_CONCURRENT == 2


def test_measurement_verdicts() -> None:
    fast = quota.Measurement(S, ShapeForm.A_ARR, (100.0, 120.0, 140.0), "load 1.0")
    assert fast.verdict() == "pass"
    slow = quota.Measurement(S, ShapeForm.A_ARR, (900.0, 1100.0, 1300.0), "load 1.0")
    assert slow.verdict() == "fail"
    q = quota.Measurement(Q, ShapeForm.B2G, (100.0, 120.0), "load 1.0")
    assert q.verdict() == "not_frozen"  # unfrozen numerics never pass
    assert q.median_ms == 110.0
