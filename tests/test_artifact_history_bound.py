"""E-R04 unit tests: bounded artifact-history retention + drift bands.

Pure-function coverage (no DB): the JSONB history bound, summary
folding, hash-chain continuity, pending-decision preservation,
history carry-over across pressure evaluations, and the §3.6 drift
classification boundaries exercised by the G6 crash suite.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

from jobindex.db.retention import (
    ARTIFACT_HISTORY_KEEP,
    ARTIFACT_SUMMARY_DECISIONS_KEEP,
    AdmissionConfig,
    _append_artifact_history,
    drift_level,
    evaluate_pressure_transition,
)

MIB = 1024 * 1024
BASE = datetime(2026, 12, 8, tzinfo=UTC)
TRIGGERS = ["drift_breach", "band_entry:pressure", "monthly_pressure"]
BANDS = ["pressure", "over_soft", "watch"]


def _artifact(i: int) -> dict:
    return {
        "generated_at": (BASE + timedelta(days=i)).isoformat(),
        "trigger": TRIGGERS[i % len(TRIGGERS)],
        "pressure_band": BANDS[i % len(BANDS)],
        "tombstone_bytes": {"value": i * 1000, "label": "measured"},
        "decision": {"status": "pending"},
    }


def _append_n(relation_bytes: dict, n: int, start: int = 0) -> None:
    for i in range(start, start + n):
        _append_artifact_history(relation_bytes, _artifact(i))


def test_history_bound_holds_after_many_appends() -> None:
    relation_bytes: dict = {}
    _append_n(relation_bytes, 500)
    s2 = relation_bytes["_s2"]
    history = s2["artifact_history"]
    assert len(history) == ARTIFACT_HISTORY_KEEP
    summary = s2["artifact_summary"]
    assert summary["pruned_count"] == 500 - ARTIFACT_HISTORY_KEEP
    # Kept window is the most recent records, in order.
    assert history[0]["generated_at"] == _artifact(500 - ARTIFACT_HISTORY_KEEP)["generated_at"]
    assert history[-1]["generated_at"] == _artifact(499)["generated_at"]
    # Summary accounting covers exactly the pruned prefix.
    assert sum(summary["by_trigger"].values()) == summary["pruned_count"]
    assert sum(summary["by_band"].values()) == summary["pruned_count"]
    assert summary["first_generated_at"] == _artifact(0)["generated_at"]
    assert summary["last_pruned_generated_at"] == _artifact(
        500 - ARTIFACT_HISTORY_KEEP - 1
    )["generated_at"]


def test_pending_decision_slot_survives_summarization() -> None:
    relation_bytes: dict = {}
    _append_n(relation_bytes, ARTIFACT_HISTORY_KEEP + 5)
    history = relation_bytes["_s2"]["artifact_history"]
    # Newest record always present with its pending slot intact.
    assert history[-1]["decision"] is None
    assert history[-1]["artifact"]["decision"] == {"status": "pending"}
    assert all("decision" in record for record in history)


def test_recorded_decisions_fold_into_summary() -> None:
    relation_bytes: dict = {}
    _append_n(relation_bytes, 3)
    history = relation_bytes["_s2"]["artifact_history"]
    history[0]["decision"] = {"status": "decided", "option": "A"}
    history[1]["decision"] = {"status": "decided", "option": "B"}
    _append_n(relation_bytes, ARTIFACT_HISTORY_KEEP + 10, start=3)
    summary = relation_bytes["_s2"]["artifact_summary"]
    assert summary["decided_count"] == 2
    assert [d["decision"]["option"] for d in summary["decisions"]] == ["A", "B"]
    assert summary["decisions"][0]["generated_at"] == _artifact(0)["generated_at"]
    assert len(summary["decisions"]) <= ARTIFACT_SUMMARY_DECISIONS_KEEP


def test_digest_chain_matches_pruned_records() -> None:
    relation_bytes: dict = {}
    _append_n(relation_bytes, ARTIFACT_HISTORY_KEEP + 4)
    summary = relation_bytes["_s2"]["artifact_summary"]
    digest = ""
    for i in range(4):
        record = {
            "generated_at": _artifact(i)["generated_at"],
            "trigger": _artifact(i)["trigger"],
            "pressure_band": _artifact(i)["pressure_band"],
            "artifact": _artifact(i),
            "decision": None,
        }
        canonical = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str)
        digest = hashlib.sha256((digest + canonical).encode()).hexdigest()
    assert summary["digest"] == digest
    # Chain is append-sensitive: one more prune changes it.
    _append_n(relation_bytes, 1, start=ARTIFACT_HISTORY_KEEP + 4)
    assert relation_bytes["_s2"]["artifact_summary"]["digest"] != digest


def test_no_summary_before_bound_reached() -> None:
    relation_bytes: dict = {}
    _append_n(relation_bytes, ARTIFACT_HISTORY_KEEP)
    s2 = relation_bytes["_s2"]
    assert len(s2["artifact_history"]) == ARTIFACT_HISTORY_KEEP
    assert "artifact_summary" not in s2


def test_pressure_evaluation_carries_history_and_summary() -> None:
    """Regression (E-R04): next_state must not reset the history."""
    relation_bytes: dict = {}
    _append_n(relation_bytes, ARTIFACT_HISTORY_KEEP + 2)
    previous = dict(relation_bytes["_s2"])
    evaluation = evaluate_pressure_transition(
        tombstone_bytes=0,
        config=AdmissionConfig(),
        previous_state=previous,
        now=BASE + timedelta(days=90),
    )
    assert evaluation.next_state["artifact_history"] == previous["artifact_history"]
    assert evaluation.next_state["artifact_summary"] == previous["artifact_summary"]


def test_drift_level_boundaries() -> None:
    cfg = AdmissionConfig()
    big_accounted = 400 * MIB  # 2% = 8 MiB: byte bands decide
    assert drift_level(0, big_accounted, cfg) == "silent"
    assert drift_level(2 * MIB, big_accounted, cfg) == "silent"
    assert drift_level(-2 * MIB, big_accounted, cfg) == "silent"
    assert drift_level(2 * MIB + 1, big_accounted, cfg) == "warning"
    assert drift_level(8 * MIB, big_accounted, cfg) == "warning"
    assert drift_level(8 * MIB + 1, big_accounted, cfg) == "review"
    assert drift_level(-(8 * MIB + 1), big_accounted, cfg) == "review"
    # Percentage rule: >2% of accounted reviews even inside byte bands.
    small_accounted = 50 * MIB  # 2% = 1 MiB
    assert drift_level(MIB, small_accounted, cfg) == "silent"
    assert drift_level(MIB + 1, small_accounted, cfg) == "review"
    assert drift_level(4 * MIB, small_accounted, cfg) == "review"
    # Zero accounted: percentage rule inert, byte bands still apply.
    assert drift_level(3 * MIB, 0, cfg) == "warning"
