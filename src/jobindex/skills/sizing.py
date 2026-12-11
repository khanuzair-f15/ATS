"""Track B adaptive segment sizing, consumed by the Gate 3c worker.

This module is a faithful consumption of Track B's normative sizing
contract (``GATE5_CONTRACTS_V3.md`` §2A at amendment V3.2, pin
SHA-256 ``ad028552…`` (B78 ``64b16a7``, remotely verified @
``d659d051``; §2A byte-identical V3.1→V3.2 — final-completion
reconciliation, checkpoint §34); clause text as restated in
``plans/track-c-resume-matching/c7-gate3-entry/gate3a-duties/
GATE3C_WORKER_CONTRACT.md`` §2, clauses B-1…B-9). It does not fork,
copy-derive, or re-derive B's logic (contract clause C-3): the reserve
formula, the ``choose_segment_size`` search order, the memory model,
and the oversized-pool classification reproduce B §2A exactly. Where
this module and B's text ever disagree, B's text governs and the
disagreement is a finding, never a silent fork (contract §2.0).

Clause map:
- B-1: N is the actual same-company cross-source pool cardinality,
  measured at admission by the caller; this module never estimates N.
- B-2: T is the touched count; unknown T falls back to ``T = S`` and
  the touched term uses ``t = min(touched_estimate, S)``.
- B-3: pairs term via B's implementation form (duplicate_density with
  the ``max(1, ·)`` guard), coefficient 0.001 (estimated multiplicity,
  never lowered here).
- B-4: admission requires ``R ≤ 12 s`` and ``R`` inside the actual
  remaining deadline after the 3.0 s subsequent-operations holdback.
- B-5: 64 MB segment memory budget; index proxy 2.1 KB/job and the
  per-posting payload model are B's, applied unchanged (flagged proxy
  for C, contract AL-4).
- B-6: any infeasibility returns ``None`` — fail-closed deferral.
- B-7: largest feasible ``S ≤ 500`` searched downward from the cap.
- B-8: oversized-pool structural classification + backoff.
- B-9: partitioned ``N_eff`` pricing is excluded; nothing here prices
  at ``N_eff``.
"""

from __future__ import annotations

# B §2A constants (contract §2).
RESERVE_CEILING_S = 12.0
TASK_BUDGET_S = 15.0
SUBSEQUENT_RESERVE_S = 3.0  # provisional (B28 local 1.0-1.5 s; hosted not measured)
MAX_SEGMENT = 500
SEGMENT_MEMORY_BUDGET_MB = 64.0
PAIRS_COEFFICIENT = 0.001  # estimated; fitted 0.00086/pair, rounded up (B §2A)
_INDEX_KB_PER_JOB = 2.1  # B15-measured pool-index proxy (B-5)
_DEFAULT_AVG_PAYLOAD_KB = 8.0
_PER_POSTING_OVERHEAD_MB = 0.004

# B-8 structural backoff: min(3600, 300 * 2^(attempts-1)) seconds.
_BLOCKED_BACKOFF_BASE_S = 300.0
_BLOCKED_BACKOFF_CAP_S = 3600.0


def pairs_per_touched(n_pool: int, duplicate_density: float) -> float:
    """B-3 implementation form: ``N / max(1, N*(1-density))``."""
    return n_pool / max(1.0, n_pool * (1.0 - duplicate_density))


def reserve_s(
    n_pool: int,
    segment: int,
    touched: int,
    duplicate_density: float = 0.0,
) -> float:
    """B §2A reserve R (seconds).

    ``R = 1.25 * (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N
    + 0.001·pairs))``. The index-construction term ``0.00047·N`` is
    charged per invocation, never amortized; C claims no omission
    (contract §2).
    """
    pairs = pairs_per_touched(n_pool, duplicate_density)
    return 1.25 * (
        1.0
        + 0.0045 * segment
        + 0.00047 * n_pool
        + touched * (0.005 + 0.0000006 * n_pool + PAIRS_COEFFICIENT * pairs)
    )


def choose_segment_size(
    n_pool: int,
    touched_estimate: int | None,
    remaining_s: float,
    *,
    subsequent_s: float = SUBSEQUENT_RESERVE_S,
    memory_budget_mb: float = SEGMENT_MEMORY_BUDGET_MB,
    avg_payload_kb: float = _DEFAULT_AVG_PAYLOAD_KB,
    duplicate_density: float = 0.0,
) -> int | None:
    """B-7 normative search: largest feasible ``S ≤ 500`` or ``None``.

    Steps (B §2A): budget from the actual remaining deadline (B-4);
    memory cap from the 64 MB model (B-5); then search ``s`` from the
    cap down to 1 with ``t = min(touched_estimate or s, s)`` (B-2
    fallback ``T = S``) and return the first ``s`` whose reserve fits
    the budget. ``None`` means fail-closed deferral (B-6) — there is
    no unsized path.
    """
    budget = min(RESERVE_CEILING_S, remaining_s - subsequent_s)
    if budget <= 0:
        return None
    index_mb = n_pool * _INDEX_KB_PER_JOB / 1024.0
    if index_mb > memory_budget_mb:
        return None
    per_posting_mb = avg_payload_kb / 1024.0 + _PER_POSTING_OVERHEAD_MB
    mem_cap = int((memory_budget_mb - index_mb) / per_posting_mb)
    cap = min(MAX_SEGMENT, mem_cap)
    for s in range(cap, 0, -1):
        t = touched_estimate if touched_estimate is not None else s
        t = min(t, s)
        if reserve_s(n_pool, s, t, duplicate_density) <= budget:
            return s
    return None


def classify_oversized(
    n_pool: int,
    *,
    zero_touched_window: bool,
    duplicate_density: float = 0.0,
    memory_budget_mb: float = SEGMENT_MEMORY_BUDGET_MB,
) -> str | None:
    """B-8 structural classification for a pool no segment fits.

    Returns ``oversized_pool_memory`` when the index estimate alone
    exceeds the memory budget, ``oversized_pool_reserve`` when even
    ``S = 1`` exceeds the 12 s ceiling (``t = 0`` only for a
    zero-touched window, else ``t = 1``), or ``None`` when the pool
    is structurally feasible (infeasibility is then deadline-only and
    transient — ``deferred``, never blocked).
    """
    if n_pool * _INDEX_KB_PER_JOB / 1024.0 > memory_budget_mb:
        return "oversized_pool_memory"
    t = 0 if zero_touched_window else 1
    if reserve_s(n_pool, 1, t, duplicate_density) > RESERVE_CEILING_S:
        return "oversized_pool_reserve"
    return None


def blocked_backoff_s(attempts: int) -> float:
    """B-8 exponential backoff: ``min(3600, 300*2^(attempts-1))`` s."""
    return min(
        _BLOCKED_BACKOFF_CAP_S,
        _BLOCKED_BACKOFF_BASE_S * (2.0 ** max(attempts - 1, 0)),
    )


__all__ = [
    "MAX_SEGMENT",
    "PAIRS_COEFFICIENT",
    "RESERVE_CEILING_S",
    "SEGMENT_MEMORY_BUDGET_MB",
    "SUBSEQUENT_RESERVE_S",
    "TASK_BUDGET_S",
    "blocked_backoff_s",
    "choose_segment_size",
    "classify_oversized",
    "pairs_per_touched",
    "reserve_s",
]
