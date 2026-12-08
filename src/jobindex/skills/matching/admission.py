"""Global match-admission bound: at most 2 concurrent match executions.

W1 measured that match concurrency is load-bearing: at 4 concurrent
worst-case matches, search p95 degradation breached budget and match
latency itself inflated ~3x. The bound must hold across ALL application
instances (a per-process counter is insufficient — the PERF-06 lesson),
so admission lives in PostgreSQL: two transaction-scoped advisory locks
(slots 0 and 1) tried with ``pg_try_advisory_xact_lock``. Properties:

- global: advisory locks are database-wide, so every instance competes
  for the same two slots regardless of process or host;
- zero storage: no table, no rows, nothing to prune (M18: 0 tables);
- auto-cleanup: transaction-scoped locks release on commit, rollback or
  connection loss, so a crashed holder can never leak a slot;
- non-blocking: try-lock returns immediately; when both slots are busy
  the caller rejects with 503 + Retry-After and holds no connection
  while waiting (Track B M18 discipline: waits hold no connection).

Coordination with Track B per-request reservations is settled by the
approved Gate 1B selection (DEP-C-30 released 2026-12-08): the
admission slot is acquired before candidate generation and held for the
match transaction only; B reservations govern upstream dispatch pacing,
a disjoint concern, so the two mechanisms compose without shared state.
B concurred this bound is database-internal concurrency control (zero
storage) and stays C-owned; skill-derivation detail fetches admit
through B's limiter domains under the enrichment contract (adapter
interface: ``plans/track-c-resume-matching/c6-security/
ADMISSION_INTERFACE.md``; B Gate 2 publication pending, [B-G2] points
marked there). See
``plans/track-c-resume-matching/gate2-t3/ADMISSION_DESIGN.md``.

``AdmissionGate`` is the pure-logic twin used by offline tests; the
``*_pg`` helpers are the disposable-PostgreSQL prototype (db-marked
tests). Production wiring (which transaction holds the slot, 503 mapping)
is Gate 4 work.
"""

from __future__ import annotations

import threading
from typing import Protocol

SLOT_COUNT = 2
# Advisory-lock namespace (first int4 key). Distinct from Track B limiter
# keys and the extraction claim locks; slot is the second key (0 or 1).
LOCK_NAMESPACE = 20261208

RETRY_AFTER_SECONDS = 1


class AdmissionRejected(RuntimeError):
    """Both admission slots are busy; caller maps this to 503 + Retry-After."""


class AdmissionGate:
    """Thread-safe in-memory model of the two-slot bound (offline tests)."""

    def __init__(self, slots: int = SLOT_COUNT) -> None:
        if slots < 1:
            raise ValueError("slots must be >= 1")
        self._slots = slots
        self._held: set[int] = set()
        self._lock = threading.Lock()

    def try_acquire(self) -> int | None:
        """Take the lowest free slot, or return None when all slots are held."""
        with self._lock:
            for slot in range(self._slots):
                if slot not in self._held:
                    self._held.add(slot)
                    return slot
            return None

    def release(self, slot: int) -> None:
        with self._lock:
            self._held.discard(slot)

    @property
    def held_count(self) -> int:
        with self._lock:
            return len(self._held)


class PgConnection(Protocol):
    """Minimal asyncpg connection surface used by the prototype."""

    async def fetchval(self, query: str, *args: object) -> object: ...

    def is_in_transaction(self) -> bool: ...


async def try_acquire_pg(conn: PgConnection) -> int | None:
    """Try slots 0..SLOT_COUNT-1 inside the caller's transaction.

    Returns the acquired slot, or None when both slots are busy. The lock
    is transaction-scoped: it releases automatically when the caller's
    transaction ends for any reason. Raises RuntimeError outside a
    transaction, where an xact lock would silently do nothing.
    """
    if not conn.is_in_transaction():
        raise RuntimeError("admission requires an open transaction (xact-scoped lock)")
    for slot in range(SLOT_COUNT):
        got = await conn.fetchval(
            "SELECT pg_try_advisory_xact_lock($1, $2)", LOCK_NAMESPACE, slot
        )
        if got is True:
            return slot
    return None


async def acquire_pg(conn: PgConnection) -> int:
    """Like ``try_acquire_pg`` but raises ``AdmissionRejected`` when full."""
    slot = await try_acquire_pg(conn)
    if slot is None:
        raise AdmissionRejected(
            f"match admission full ({SLOT_COUNT} concurrent); retry after "
            f"{RETRY_AFTER_SECONDS}s"
        )
    return slot
