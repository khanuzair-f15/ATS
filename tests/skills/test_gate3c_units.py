"""Gate 3c unit tests: B sizing consumption, declarations, worker pure parts.

Offline (no database): the PG16/PG17 real-path proof lives in
``plans/track-c-resume-matching/c7-gate3-entry/gate3c/run_gate3c.py``.
"""

from __future__ import annotations

import pytest

from jobindex.skills.declarations import (
    DescriptionAvailability,
    declaration_for,
)
from jobindex.skills.sizing import (
    blocked_backoff_s,
    choose_segment_size,
    classify_oversized,
    pairs_per_touched,
    reserve_s,
)
from jobindex.skills.worker import description_hash16, input_fingerprint


def test_reserve_formula_matches_b_contract():
    # R = 1.25 * (1 + 0.0045S + 0.00047N + T*(0.005 + 0.0000006N + 0.001*pairs))
    n, s, t = 10_000, 236, 236
    pairs = pairs_per_touched(n, 0.0)
    expected = 1.25 * (1.0 + 0.0045 * s + 0.00047 * n + t * (0.005 + 0.0000006 * n + 0.001 * pairs))
    assert reserve_s(n, s, t, 0.0) == pytest.approx(expected)
    assert pairs == pytest.approx(1.0)  # density 0 -> pairs 1


def test_pairs_term_density():
    assert pairs_per_touched(10_000, 0.995) == pytest.approx(200.0)


def test_choose_segment_size_operating_point():
    # B20/B25 measured operating point: N=10,000 normal pool, T=S ->
    # S in the 230-250 band (grid max 236 at density 0).
    s = choose_segment_size(10_000, None, remaining_s=15.0, duplicate_density=0.0)
    assert s is not None and 230 <= s <= 250


def test_choose_segment_size_duplicate_dense():
    s = choose_segment_size(10_000, None, remaining_s=15.0, duplicate_density=0.995)
    assert s is not None and 18 <= s <= 26


def test_choose_segment_size_deadline_fail_closed():
    assert choose_segment_size(10_000, None, remaining_s=3.0) is None
    assert choose_segment_size(10_000, None, remaining_s=2.0) is None


def test_choose_segment_size_touched_fallback():
    # Unknown touched -> T=S conservatively; known zero touched admits more.
    unknown = choose_segment_size(10_000, None, remaining_s=15.0)
    zero = choose_segment_size(10_000, 0, remaining_s=15.0)
    assert unknown is not None and zero is not None and zero >= unknown


def test_choose_segment_size_memory_fail_closed():
    # N=31,208 -> index estimate > 64 MB -> None (B-5/B-8 structural).
    assert choose_segment_size(31_208, None, remaining_s=15.0) is None


def test_oversized_classification_bounds():
    # B36 bound set: reserve bound ~18,252 (S=1,T=1,density 0);
    # memory bound 31,208.
    assert classify_oversized(18_252, zero_touched_window=False) is None
    assert classify_oversized(18_253, zero_touched_window=False) == "oversized_pool_reserve"
    assert classify_oversized(31_208, zero_touched_window=False) == "oversized_pool_memory"
    assert classify_oversized(10_000, zero_touched_window=False) is None


def test_blocked_backoff():
    assert blocked_backoff_s(1) == 300.0
    assert blocked_backoff_s(2) == 600.0
    assert blocked_backoff_s(20) == 3600.0


def test_declaration_resolution():
    gh = declaration_for("greenhouse")
    assert gh.description_availability is DescriptionAvailability.LISTING
    default = declaration_for("unregistered-platform")
    assert default.description_availability is DescriptionAvailability.DETAIL


def test_description_hash16_shape():
    h = description_hash16("python and sql")
    assert len(h) == 16
    assert h == description_hash16("python and sql")
    assert h != description_hash16("python and go")


def test_with_record_mirrors_staged_write_pins():
    # RM-C-G5I-02: the in-hook snapshot must mirror exactly what the
    # staged fenced write persisted. The occurrence is
    # session-attached, so setting skill_dict_version /
    # skill_description_hash ahead of the extraction write-back is
    # flushed by autoflush against stale evidence (registry fence
    # rejects it when a dict bump retired a skill in that evidence).
    from types import SimpleNamespace

    from jobindex.skills.extraction.state import ExtractionRecord, State
    from jobindex.skills.worker import _with_record

    old_hash = bytes.fromhex("ab" * 16)
    occ = SimpleNamespace(
        skill_extraction_state="success", skill_attempts=1,
        skill_dict_version=1, skill_description_hash=old_hash,
        skill_ids_enc=b"\x01", skill_next_retry_at=None,
        skill_purge_required=False, skill_last_error_code=None,
    )
    bumped = ExtractionRecord(state=State.OUTDATED, content_hash="cd" * 16,
                              dict_version=2, attempts=0)
    _with_record(occ, bumped)
    assert occ.skill_extraction_state == "outdated"
    assert occ.skill_dict_version == 1  # staged write left dv at 1
    assert occ.skill_description_hash == old_hash
    assert occ.skill_ids_enc == b"\x01"

    succeeded = ExtractionRecord(state=State.SUCCESS, content_hash="cd" * 16,
                                 dict_version=2, attempts=1)
    _with_record(occ, succeeded)
    assert occ.skill_dict_version == 2
    assert occ.skill_description_hash == bytes.fromhex("cd" * 16)

    blocked = ExtractionRecord(state=State.PERMISSION_BLOCKED,
                               content_hash="", dict_version=2,
                               purge_required=True)
    _with_record(occ, blocked)
    assert occ.skill_ids_enc is None  # purge shape mirrors staged write
    assert occ.skill_description_hash is None


def test_input_fingerprint_stability():
    from uuid import UUID

    a = UUID(int=1)
    b = UUID(int=2)
    fp1 = input_fingerprint([(a, b"\x01", 1), (b, b"\x02", 1)])
    fp2 = input_fingerprint([(b, b"\x02", 1), (a, b"\x01", 1)])
    assert fp1 == fp2  # order-independent
    assert len(fp1) == 16
    assert fp1 != input_fingerprint([(a, b"\x03", 1), (b, b"\x02", 1)])
