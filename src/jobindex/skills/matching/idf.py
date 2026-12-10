"""IDF rarity weights and integer match scoring (Gate 1 freeze section 5).

Frozen formula (formula_version ``idf1000_ln_v1``)::

    w(df, N) = floor(1000 * ln((N + 1) / (df + 1))) + 1

Score uses a single final floor (never two-step rounding)::

    score = floor(10000 * matched_w * min(job_skill_count, 5) / (user_w * 5))

All score arithmetic is exact integer arithmetic. The only floating-point
step is the natural logarithm inside ``idf_weight``; its result is frozen
per weights epoch, so query-time scoring is float-free. A formula change
requires a new ``formula_version``; mismatched versions are rejected.

Overflow bounds (proven in tests): for ``N <= 2**31 - 1`` the maximum
weight is ``w(0, 2**31 - 1) = 21488``; with at most 200 user skills
``matched_w <= 4_297_600`` and the widest intermediate
``10000 * matched_w * 5 <= 214_880_000_000 < 2**63`` (int64-safe); the
final score is at most 10000 (int32-safe).
"""

from __future__ import annotations

import math

FORMULA_VERSION = "idf1000_ln_v1"

MAX_USER_SKILLS = 200
SCORE_SCALE = 10000
GUARD_FULL_COUNT = 5

INT64_MAX = 2**63 - 1
INT32_MAX = 2**31 - 1
MAX_N = 2**31 - 1


class FormulaVersionError(ValueError):
    """Raised when a caller names a formula version this module does not implement."""


def _require_version(formula_version: str) -> None:
    if formula_version != FORMULA_VERSION:
        raise FormulaVersionError(
            f"unsupported formula_version {formula_version!r}; expected {FORMULA_VERSION!r}"
        )


def idf_weight(df: int, n: int, *, formula_version: str = FORMULA_VERSION) -> int:
    """Return the frozen integer IDF weight for document frequency ``df`` of ``n``.

    ``df`` counts eligible jobs containing the skill; ``n`` is the eligible
    corpus size ``N`` (same base set, so ``0 <= df <= n``). ``n == 0`` is the
    epoch-0 sentinel and has no weights: it raises instead of inventing one.
    """
    _require_version(formula_version)
    if n < 1:
        raise ValueError(f"N must be >= 1 to define weights, got {n}")
    if n > MAX_N:
        raise ValueError(f"N={n} exceeds the int32 corpus bound {MAX_N}")
    if df < 0 or df > n:
        raise ValueError(f"df must satisfy 0 <= df <= N, got df={df}, N={n}")
    return math.floor(1000.0 * math.log((n + 1) / (df + 1))) + 1


def max_weight(n: int, *, formula_version: str = FORMULA_VERSION) -> int:
    """Return the largest possible weight at corpus size ``n`` (the df=0 weight)."""
    return idf_weight(0, n, formula_version=formula_version)


def weights_for(
    df_by_skill: dict[int, int], n: int, *, formula_version: str = FORMULA_VERSION
) -> dict[int, int]:
    """Build a full weight table from a df map; absent skills are df=0 by contract."""
    _require_version(formula_version)
    return {
        sid: idf_weight(df, n, formula_version=formula_version)
        for sid, df in df_by_skill.items()
    }


def weight_of(
    weights: dict[int, int], skill_id: int, n: int, *, formula_version: str = FORMULA_VERSION
) -> int:
    """Return a skill's weight, applying the frozen df=0 weight when absent."""
    w = weights.get(skill_id)
    if w is not None:
        return w
    return idf_weight(0, n, formula_version=formula_version)


def score(
    matched_w: int,
    user_w: int,
    job_skill_count: int,
    *,
    formula_version: str = FORMULA_VERSION,
) -> int:
    """Return the integer match score in ``[0, 10000]`` with a single final floor.

    ``matched_w`` is the summed weight of the job's skills that the user
    holds; ``user_w`` is the summed weight of all user skills (so
    ``matched_w <= user_w`` for any real match). Jobs with fewer than
    ``GUARD_FULL_COUNT`` skills are scaled by ``count / 5`` inside the same
    floor, exactly as frozen.
    """
    _require_version(formula_version)
    if user_w <= 0:
        raise ValueError(f"user_w must be positive, got {user_w}")
    if matched_w < 0:
        raise ValueError(f"matched_w must be >= 0, got {matched_w}")
    if matched_w > user_w:
        raise ValueError(f"matched_w {matched_w} exceeds user_w {user_w}")
    if job_skill_count < 0:
        raise ValueError(f"job_skill_count must be >= 0, got {job_skill_count}")
    guard = min(job_skill_count, GUARD_FULL_COUNT)
    return (SCORE_SCALE * matched_w * guard) // (user_w * GUARD_FULL_COUNT)
