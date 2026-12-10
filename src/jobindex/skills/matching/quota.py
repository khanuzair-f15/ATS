"""200-skill quota class: class-aware admission + shape policy (C3 cont.).

Uzair Decision 3 (2026-12-08) authorizes continued development of a
separate 200-skill quota class. This is implementation/verification
authorization, NOT production acceptance: the class stays unavailable
for public activation until the performance gates pass (Gate 4 re-proof
+ V6 hosted benchmark) or Uzair approves revised product limits on V6
evidence.

Frozen rules implemented here (thresholds untouched):

- quota class = queries with >100 user skills (C3 proposal; a
  Sigma-df bound may refine this at Gate 4 freeze — see
  ``classify`` [B-G2]/Gate-4 freeze point);
- at most ONE quota-class execution globally, inside the existing
  at-most-TWO total concurrent match executions (admission.py);
- A-pruned or B2g mandatory for the quota class, each subject to its
  own correctness/recall acceptance (A-pruned: per-query exactness
  proof, fallback full A exact-but-slower, recorded; B2g: every
  accepted recall/overlap floor);
- 2 s SQL statement timeout retained for both classes;
- median <=500 ms / p95 <=1,000 ms retained as the standard-class
  gates; quota-class time numerics are frozen from V6 evidence at
  Gate 4 — until then they are ``None`` (not frozen) and measurements
  report ``not_frozen``, never a pass. No target is relaxed here.

Admission semantics follow the C6 interface: rejection is retryable
``budget_deferred`` only (never a terminal failure, never partial
results); admission precedes candidate generation; waits hold no
connection. Joint accounting with Track B limiter domains: each side
counts only its own state (C claims 0 B/job for admission); the
[B-G2] adapter points are marked where B's Gate 2 admission interface
publication will pin the joint contract.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from jobindex.skills.matching import admission

QUOTA_SKILL_THRESHOLD = 100  # >100 user skills -> quota class (C3 §4)
QUOTA_MAX_CONCURRENT = 1
TOTAL_MAX_CONCURRENT = admission.SLOT_COUNT  # 2, frozen
STATEMENT_TIMEOUT_MS = 2000

# Quota advisory-lock key (second int4). Slots use 0..1 (admission.py);
# 100 is outside the slot range and inside the same namespace.
QUOTA_LOCK_KEY = 100

MEDIAN_TARGET_MS = 500.0
P95_TARGET_MS = 1000.0


class MatchClass(Enum):
    STANDARD = "standard"
    QUOTA_200 = "quota_200"


def classify(
    user_skill_count: int,
    sigma_df: int | None = None,
    sigma_df_bound: int | None = None,
) -> MatchClass:
    """Classify a match request.

    Primary rule (frozen for development): >100 user skills is quota.
    [Gate-4 freeze point] C3 proposed an alternative Sigma-df trigger;
    when ``sigma_df_bound`` is frozen and supplied, Sigma-df above the
    bound also classifies as quota. Until frozen, the bound is None
    and classification is count-only — recorded, not silently assumed.
    """
    if user_skill_count < 0:
        raise ValueError("user_skill_count must be >= 0")
    if user_skill_count > QUOTA_SKILL_THRESHOLD:
        return MatchClass.QUOTA_200
    if sigma_df is not None and sigma_df_bound is not None and sigma_df > sigma_df_bound:
        return MatchClass.QUOTA_200
    return MatchClass.STANDARD


class RejectReason(Enum):
    TOTAL_FULL = "total_full"  # both global slots held
    QUOTA_FULL = "quota_full"  # the single quota slot is held


@dataclass(frozen=True)
class AdmissionToken:
    match_class: MatchClass
    slot: int  # global slot 0..1 (admission.py accounting)


@dataclass(frozen=True)
class AdmissionOutcome:
    """Result of an admission attempt; rejection is budget_deferred."""

    token: AdmissionToken | None
    reason: RejectReason | None = None

    @property
    def admitted(self) -> bool:
        return self.token is not None

    @property
    def state(self) -> str:
        # C6 semantics: limiter/admission rejection maps to the
        # retryable budget_deferred state only.
        return "admitted" if self.admitted else "budget_deferred"


class ClassAdmissionGate:
    """Thread-safe in-memory model of class-aware admission (offline).

    Accounting invariant: total held <= 2 and quota held <= 1, always.
    A standard request may take either global slot; a quota request
    additionally requires the quota slot. Two standards therefore fill
    the gate and a quota request defers (budget_deferred) — no slot is
    reserved for quota, matching Decision 3's wording (quota <=1
    within total <=2; no reservation was authorized).
    """

    def __init__(self) -> None:
        self._held: dict[int, MatchClass] = {}
        self._lock = threading.Lock()

    def try_acquire(self, match_class: MatchClass) -> AdmissionOutcome:
        with self._lock:
            quota_held = sum(1 for c in self._held.values() if c is MatchClass.QUOTA_200)
            if match_class is MatchClass.QUOTA_200 and quota_held >= QUOTA_MAX_CONCURRENT:
                return AdmissionOutcome(None, RejectReason.QUOTA_FULL)
            for slot in range(TOTAL_MAX_CONCURRENT):
                if slot not in self._held:
                    self._held[slot] = match_class
                    return AdmissionOutcome(AdmissionToken(match_class, slot))
            return AdmissionOutcome(None, RejectReason.TOTAL_FULL)

    def release(self, token: AdmissionToken) -> None:
        with self._lock:
            if self._held.get(token.slot) is token.match_class:
                del self._held[token.slot]

    @property
    def held_total(self) -> int:
        with self._lock:
            return len(self._held)

    @property
    def held_quota(self) -> int:
        with self._lock:
            return sum(1 for c in self._held.values() if c is MatchClass.QUOTA_200)


@contextmanager
def admission_slot(
    gate: ClassAdmissionGate, match_class: MatchClass
) -> Iterator[AdmissionToken]:
    """Hold an admission slot for the block; always release on exit.

    Cancellation/timeout paths exit through here, so a cancelled match
    can never leak its slot (the in-memory twin of the PG xact-lock
    auto-release). Raises AdmissionRejected when deferred.
    """
    outcome = gate.try_acquire(match_class)
    if outcome.token is None:
        raise admission.AdmissionRejected(
            f"match admission deferred ({outcome.reason.value if outcome.reason else '?'}); "
            f"retry after {admission.RETRY_AFTER_SECONDS}s"
        )
    try:
        yield outcome.token
    finally:
        gate.release(outcome.token)


class PgConnection(Protocol):
    async def fetchval(self, query: str, *args: object) -> object: ...

    def is_in_transaction(self) -> bool: ...


async def try_acquire_class_pg(
    conn: PgConnection, match_class: MatchClass
) -> AdmissionOutcome:
    """Class-aware PG admission inside the caller's transaction.

    Order: global slot first, then (quota only) the quota key. Xact
    locks cannot be released early, so on QUOTA_FULL the caller MUST
    abort its transaction immediately — that releases the global slot
    and holds no connection while waiting (M18 discipline). [B-G2]
    B's Gate 2 interface publication pins whether this abort-contract
    or a B-side reservation replaces it; the accounting invariant
    (total <=2, quota <=1) is the frozen part.
    """
    if not conn.is_in_transaction():
        raise RuntimeError("admission requires an open transaction (xact-scoped lock)")
    slot: int | None = None
    for candidate in range(TOTAL_MAX_CONCURRENT):
        got = await conn.fetchval(
            "SELECT pg_try_advisory_xact_lock($1, $2)", admission.LOCK_NAMESPACE, candidate
        )
        if got is True:
            slot = candidate
            break
    if slot is None:
        return AdmissionOutcome(None, RejectReason.TOTAL_FULL)
    if match_class is MatchClass.QUOTA_200:
        got = await conn.fetchval(
            "SELECT pg_try_advisory_xact_lock($1, $2)", admission.LOCK_NAMESPACE, QUOTA_LOCK_KEY
        )
        if got is not True:
            return AdmissionOutcome(None, RejectReason.QUOTA_FULL)
    return AdmissionOutcome(AdmissionToken(match_class, slot))


class ShapeForm(Enum):
    A_ARR = "a_arr"  # exact weight-array scoring
    A_PRUNED = "a_pruned"  # exact branch-and-bound (proof per query)
    B2G = "b2g"  # guarded wide pre-rank (floor-conditional)


@dataclass(frozen=True)
class ShapeDecision:
    form: ShapeForm
    exact: bool  # True only for A_ARR / proven A-pruned
    fallback: ShapeForm | None  # recorded exact fallback (A-pruned -> A_ARR)
    note: str


def select_shape(
    match_class: MatchClass,
    eligible: int,
    *,
    multi_skill: bool,
    proof_holds: bool | None = None,
    b2g_floors_proven: bool = False,
) -> ShapeDecision:
    """Shape policy per C3 §3 routing + Decision 3 quota mandate.

    Quota class: A-pruned mandatory for multi-skill queries (proof per
    query; on proof failure the exact A_ARR fallback runs and is
    recorded — exact but slower, never silently approximate). B2g is
    permitted only where its floors are proven for the class. Single/
    pair queries cannot prove A-pruned by construction and route to
    A_ARR directly (exact; the quota mandate's A-pruned/B2g forms do
    not apply where exact A is already the cheap form — recorded).
    Standard class: C3 routing (E<=20,000 -> A_ARR; multi-skill
    E>20,000 -> A-pruned; single/pair -> A_ARR).
    """
    if eligible < 0:
        raise ValueError("eligible must be >= 0")
    if not multi_skill:
        return ShapeDecision(
            ShapeForm.A_ARR, True, None,
            "single/pair: A-pruned cannot prove by construction; exact A_ARR",
        )
    if eligible <= 20_000 and match_class is MatchClass.STANDARD:
        return ShapeDecision(ShapeForm.A_ARR, True, None, "E<=20,000: exact A_ARR (C3 routing)")
    # Multi-skill broad: A-pruned mandatory (quota) / preferred (standard).
    if proof_holds is True:
        return ShapeDecision(ShapeForm.A_PRUNED, True, None, "A-pruned proof holds: exact prefix")
    if proof_holds is False:
        return ShapeDecision(
            ShapeForm.A_ARR, True, ShapeForm.A_ARR,
            "A-pruned proof failed: exact A_ARR fallback (recorded, slower)",
        )
    if b2g_floors_proven and match_class is MatchClass.QUOTA_200:
        return ShapeDecision(
            ShapeForm.B2G, False, ShapeForm.A_ARR,
            "B2g permitted: floors proven for class; exact fallback recorded",
        )
    return ShapeDecision(
        ShapeForm.A_PRUNED, False, ShapeForm.A_ARR,
        "A-pruned selected; exactness pending per-query proof at execution",
    )


@dataclass(frozen=True)
class ClassGates:
    """Time gates per class. Quota numerics freeze from V6 at Gate 4."""

    median_ms: float | None
    p95_ms: float | None
    statement_timeout_ms: int = STATEMENT_TIMEOUT_MS


STANDARD_GATES = ClassGates(MEDIAN_TARGET_MS, P95_TARGET_MS)
QUOTA_GATES = ClassGates(None, None)  # frozen from V6 evidence; not relaxed


@dataclass(frozen=True)
class Measurement:
    match_class: MatchClass
    form: ShapeForm
    samples_ms: tuple[float, ...]
    contention_note: str  # host load at measurement; never omitted

    @property
    def median_ms(self) -> float:
        return _percentile(self.samples_ms, 50)

    @property
    def p95_ms(self) -> float:
        return _percentile(self.samples_ms, 95)

    def verdict(self) -> str:
        """pass / fail / not_frozen — unfrozen numerics never pass."""
        gates = STANDARD_GATES if self.match_class is MatchClass.STANDARD else QUOTA_GATES
        if gates.median_ms is None or gates.p95_ms is None:
            return "not_frozen"
        ok = self.median_ms <= gates.median_ms and self.p95_ms <= gates.p95_ms
        return "pass" if ok else "fail"


def _percentile(samples: tuple[float, ...], pct: float) -> float:
    if not samples:
        raise ValueError("no samples")
    ordered = sorted(samples)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return ordered[lo] * (1 - frac) + ordered[hi] * frac
