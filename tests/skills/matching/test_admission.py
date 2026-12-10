"""Offline tests for the admission bound's pure-logic twin (T3 item 6).

PostgreSQL behaviour (cross-connection visibility, release on transaction
end) is proven in the db-marked tests; here the slot semantics are pinned
without a database.
"""

from __future__ import annotations

import threading

import pytest

from jobindex.skills.matching import admission


def test_two_holders_admitted_third_rejected() -> None:
    gate = admission.AdmissionGate()
    assert gate.try_acquire() == 0
    assert gate.try_acquire() == 1
    assert gate.try_acquire() is None
    assert gate.held_count == 2


def test_release_frees_lowest_slot() -> None:
    gate = admission.AdmissionGate()
    gate.try_acquire()
    gate.try_acquire()
    gate.release(0)
    assert gate.try_acquire() == 0
    gate.release(1)
    gate.release(0)
    assert gate.held_count == 0


def test_concurrent_acquirers_never_exceed_bound() -> None:
    gate = admission.AdmissionGate()
    admitted: list[int] = []
    lock = threading.Lock()

    def worker() -> None:
        slot = gate.try_acquire()
        if slot is not None:
            with lock:
                admitted.append(slot)

    threads = [threading.Thread(target=worker) for _ in range(32)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(admitted) == [0, 1]


def test_slot_count_and_namespace_frozen() -> None:
    assert admission.SLOT_COUNT == 2
    assert admission.LOCK_NAMESPACE == 20261208
    assert admission.RETRY_AFTER_SECONDS == 1


def test_gate_rejects_zero_slots() -> None:
    with pytest.raises(ValueError):
        admission.AdmissionGate(slots=0)


class _FakeConn:
    """Minimal asyncpg stand-in recording advisory-lock calls."""

    def __init__(self, free_slots: set[int], in_txn: bool = True) -> None:
        self.free_slots = free_slots
        self.in_txn = in_txn
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    async def fetchval(self, query: str, *args: object) -> object:
        self.calls.append((query, args))
        return args[1] in self.free_slots

    def is_in_transaction(self) -> bool:
        return self.in_txn


async def test_pg_helper_tries_slots_in_order() -> None:
    conn = _FakeConn(free_slots={1})
    assert await admission.try_acquire_pg(conn) == 1
    assert [c[1] for c in conn.calls] == [
        (admission.LOCK_NAMESPACE, 0),
        (admission.LOCK_NAMESPACE, 1),
    ]
    assert all("pg_try_advisory_xact_lock" in c[0] for c in conn.calls)


async def test_pg_helper_rejects_when_full() -> None:
    conn = _FakeConn(free_slots=set())
    assert await admission.try_acquire_pg(conn) is None
    with pytest.raises(admission.AdmissionRejected):
        await admission.acquire_pg(conn)


async def test_pg_helper_requires_transaction() -> None:
    conn = _FakeConn(free_slots={0}, in_txn=False)
    with pytest.raises(RuntimeError):
        await admission.try_acquire_pg(conn)
