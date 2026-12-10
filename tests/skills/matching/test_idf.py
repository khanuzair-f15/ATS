"""Offline tests for IDF weights and scoring bounds (T3 work item 3)."""

from __future__ import annotations

import math
from itertools import pairwise

import pytest

from jobindex.skills.matching import idf


def test_formula_version_frozen() -> None:
    assert idf.FORMULA_VERSION == "idf1000_ln_v1"


def test_weight_matches_frozen_formula() -> None:
    for n, df in [(100, 0), (100, 1), (100, 50), (100, 100), (112_618, 27_787), (1, 0), (1, 1)]:
        expected = math.floor(1000 * math.log((n + 1) / (df + 1))) + 1
        assert idf.idf_weight(df, n) == expected


def test_df_equals_n_gives_minimum_weight() -> None:
    for n in (1, 10, 500_000):
        assert idf.idf_weight(n, n) == 1


def test_df_zero_is_maximum_weight() -> None:
    assert idf.idf_weight(0, 500_000) == idf.max_weight(500_000)
    assert idf.max_weight(500_000) == 13_123
    assert idf.max_weight(2**31 - 1) == 21_488


def test_n_equals_one() -> None:
    assert idf.idf_weight(0, 1) == math.floor(1000 * math.log(2)) + 1 == 694
    assert idf.idf_weight(1, 1) == 1


def test_weight_monotonically_decreases_in_df() -> None:
    n = 10_000
    weights = [idf.idf_weight(df, n) for df in range(0, n + 1, 137)]
    assert all(a >= b for a, b in pairwise(weights))
    assert weights[0] > weights[-1]


def test_floor_rounding_not_round_half() -> None:
    # 1000*ln(1001/2) = 6215.6... floor+1 = 6216; round() would give 6216
    # too, so use a case that separates them: 1000*ln(101/3)=3517.7...
    value = 1000 * math.log(101 / 3)
    assert value - math.floor(value) > 0.5  # round-half would round up
    assert idf.idf_weight(2, 100) == math.floor(value) + 1


def test_invalid_inputs_rejected() -> None:
    with pytest.raises(ValueError):
        idf.idf_weight(0, 0)  # epoch-0 sentinel has no weights
    with pytest.raises(ValueError):
        idf.idf_weight(5, 4)  # df > N
    with pytest.raises(ValueError):
        idf.idf_weight(-1, 10)
    with pytest.raises(ValueError):
        idf.idf_weight(0, 2**31)  # beyond int32 corpus bound


def test_formula_version_mismatch_rejected() -> None:
    with pytest.raises(idf.FormulaVersionError):
        idf.idf_weight(0, 100, formula_version="idf1000_ln_v2")
    with pytest.raises(idf.FormulaVersionError):
        idf.score(10, 100, 5, formula_version="other")
    with pytest.raises(idf.FormulaVersionError):
        idf.weights_for({1: 0}, 100, formula_version="")


def test_guard_scaling_at_counts_1_4_5_6() -> None:
    full = 10_000
    assert idf.score(full, full, 1) == 2_000
    assert idf.score(full, full, 4) == 8_000
    assert idf.score(full, full, 5) == 10_000
    assert idf.score(full, full, 6) == 10_000
    assert idf.score(full, full, 30) == 10_000
    assert idf.score(full, full, 0) == 0


def test_single_final_floor() -> None:
    # matched_w/user_w = 1/3, count 4: single floor = floor(10000*4/(3*5))
    # = 2666. W1's two-step SQL floors twice: floor(10000/3)=3333 then
    # floor(3333*4/5)=2666 here too; pick a separating case:
    # matched=2, user=7, count=4: single = floor(80000/35)=2285;
    # two-step: floor(20000/7)=2857, floor(2857*4/5)=2285. Separating case
    # needs the first floor to lose a fraction that matters after scaling:
    # matched=1, user=6, count=4: single=floor(40000/30)=1333;
    # two-step: floor(10000/6)=1666, floor(1666*4/5)=1332.
    assert idf.score(1, 6, 4) == 1333
    two_step = ((10000 * 1) // 6 * 4) // 5
    assert two_step == 1332  # documents the deliberate divergence from W1 SQL


def test_score_bounds_and_validation() -> None:
    assert idf.score(0, 100, 5) == 0
    assert idf.score(100, 100, 5) == 10_000
    with pytest.raises(ValueError):
        idf.score(101, 100, 5)  # matched exceeds user
    with pytest.raises(ValueError):
        idf.score(0, 0, 5)


def test_overflow_bounds_proven() -> None:
    w_max_500k = idf.max_weight(500_000)
    w_max_theoretical = idf.max_weight(2**31 - 1)
    matched_max = idf.MAX_USER_SKILLS * w_max_theoretical
    assert matched_max == 200 * 21_488 == 4_297_600
    widest = idf.SCORE_SCALE * matched_max * idf.GUARD_FULL_COUNT
    assert widest == 214_880_000_000
    assert widest < idf.INT64_MAX
    assert idf.SCORE_SCALE <= idf.INT32_MAX
    assert w_max_500k < w_max_theoretical
    # Worst-case score arithmetic at the theoretical bound stays exact.
    assert idf.score(matched_max, matched_max, 5) == 10_000


def test_weights_for_and_absent_skill_weight() -> None:
    weights = idf.weights_for({1: 50, 2: 0}, 100)
    assert weights[2] == idf.max_weight(100)
    assert idf.weight_of(weights, 999, 100) == idf.max_weight(100)
    assert idf.weight_of(weights, 1, 100) == weights[1]
