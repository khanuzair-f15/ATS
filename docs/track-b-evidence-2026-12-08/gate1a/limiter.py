"""Gate 1A disposable prototypes: per-request reservations vs bounded slot leasing.

M24 mathematics (token-bucket form):
  For domain i with rate r_i, burst b_i, stored tokens k_i at time u_i:
    avail_i(t)   = min(b_i, k_i + r_i * (t - u_i))
    eligible_i   = now                     if avail_i(now) >= 1
                 = now + (1 - avail_i(now)) / r_i   otherwise
    eligible_i   = max(eligible_i, cooldown_until_i) when a cooldown is active
  Common dispatch time  T = max_i eligible_i.
  If T > deadline: update nothing (M15 all-or-nothing), return rejection.
  Else atomically for every domain:
    k_i := avail_i(T) - 1 ;  u_i := T
  Invariant: k_i >= 0 after every admission and avail_i(T) >= 1 by construction,
  so recorded admissions never exceed any domain's rate/burst envelope.
  Dispatching at or after T is admission-safe; observed-dispatch bunching after
  delays is handled by dispatch-time revalidation (M16, see dispatch()).

Concurrency: one short transaction; rows locked SELECT ... FOR UPDATE in fixed
domain_key order (deadlock-free by construction); no lock or connection is held
across the wait until T. DB clock (clock_timestamp) is the time authority.

Leasing: lease k slots by iterating the M24 step k times inside one transaction
(all-or-nothing), persisting final state plus a lease row carrying the domain
generation snapshot. Workers dispatch locally at slot times; revalidation reads
generation/cooldown (a read, not a write). Generation bump = invalidation.

Fail-closed: any DB error propagates; callers must not dispatch.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import asyncpg

EPS = 1e-9


@dataclass
class DomainCfg:
    key: str
    rate_rps: float
    burst: int


@dataclass
class Admission:
    admitted: bool
    dispatch_at: datetime | None  # common time T (DB clock)
    earliest: datetime | None  # T even when rejected (for reporting)


@dataclass
class Lease:
    lease_id: uuid.UUID
    slots: list[datetime]
    generations: dict[str, int]
    expires_at: datetime


def _eligible(now: datetime, tokens: float, updated_at: datetime,
              rate: float, burst: int, cooldown_until: datetime | None) -> datetime:
    avail = min(float(burst), tokens + rate * (now - updated_at).total_seconds())
    if avail >= 1.0 - EPS:
        t = now
    else:
        t = now + timedelta(seconds=(1.0 - avail) / rate)
    if cooldown_until is not None and cooldown_until > t:
        t = cooldown_until
    return t


def _avail_at(t: datetime, tokens: float, updated_at: datetime,
              rate: float, burst: int) -> float:
    return min(float(burst), tokens + rate * (t - updated_at).total_seconds())


async def ensure_domains(conn: asyncpg.Connection, cfgs: list[DomainCfg]) -> None:
    now = await conn.fetchval("SELECT clock_timestamp()")
    for c in cfgs:
        await conn.execute(
            """INSERT INTO domain_state(domain_key, rate_rps, burst, tokens, updated_at)
               VALUES ($1,$2,$3,$4,$5)
               ON CONFLICT (domain_key) DO UPDATE
                 SET rate_rps=EXCLUDED.rate_rps, burst=EXCLUDED.burst""",
            c.key, c.rate_rps, c.burst, float(c.burst), now)


async def _lock_domains(conn: asyncpg.Connection, keys: list[str]):
    rows = await conn.fetch(
        """SELECT domain_key, rate_rps, burst, tokens, updated_at, generation, cooldown_until
           FROM domain_state WHERE domain_key = ANY($1::text[])
           ORDER BY domain_key FOR UPDATE""", sorted(keys))
    if len(rows) != len(set(keys)):
        raise RuntimeError(f"missing domain rows: want {sorted(set(keys))}, got {[r['domain_key'] for r in rows]}")
    return rows


def _m24_step(now: datetime, state: dict[str, dict]) -> datetime:
    """Common eligible time T across domains given working state."""
    return max(_eligible(now, s["tokens"], s["updated_at"], s["rate_rps"],
                         s["burst"], s["cooldown_until"]) for s in state.values())


def _apply(state: dict[str, dict], t: datetime) -> None:
    for s in state.values():
        s["tokens"] = _avail_at(t, s["tokens"], s["updated_at"], s["rate_rps"], s["burst"]) - 1.0
        s["updated_at"] = t


async def _persist(conn: asyncpg.Connection, state: dict[str, dict]) -> None:
    for key in sorted(state):
        s = state[key]
        await conn.execute(
            "UPDATE domain_state SET tokens=$2, updated_at=$3 WHERE domain_key=$1",
            key, s["tokens"], s["updated_at"])


async def admit(pool: asyncpg.Pool, keys: list[str], deadline: datetime) -> Admission:
    """Per-request reservation (granularity a). Short txn; no wait inside."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await _lock_domains(conn, keys)
            now = await conn.fetchval("SELECT clock_timestamp()")
            state = {r["domain_key"]: dict(r) for r in rows}
            t = _m24_step(now, state)
            if t > deadline:
                return Admission(False, None, t)  # rollback-free: nothing updated
            _apply(state, t)
            await _persist(conn, state)
            return Admission(True, t, t)


async def lease(pool: asyncpg.Pool, keys: list[str], k: int, worker_id: str,
                deadline: datetime, ttl_after_last: float = 30.0) -> Lease | None:
    """Bounded slot leasing (granularity b): k M24 slots, all-or-nothing."""
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await _lock_domains(conn, keys)
            now = await conn.fetchval("SELECT clock_timestamp()")
            state = {r["domain_key"]: dict(r) for r in rows}
            slots: list[datetime] = []
            cursor = now
            for _ in range(k):
                t = _m24_step(cursor, state)
                if t > deadline:
                    return None  # nothing persisted
                _apply(state, t)
                slots.append(t)
                cursor = t
            await _persist(conn, state)
            lease_id = uuid.uuid4()
            gens = {r["domain_key"]: int(r["generation"]) for r in rows}
            expires = slots[-1] + timedelta(seconds=ttl_after_last)
            await conn.execute(
                """INSERT INTO slot_lease(lease_id, worker_id, domain_keys, generations,
                       slots, created_at, expires_at)
                   VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7)""",
                lease_id, worker_id, sorted(keys),
                __import__("json").dumps(gens), slots, now, expires)
            return Lease(lease_id, slots, gens, expires)


async def lease_valid(pool: asyncpg.Pool, ls: Lease, keys: list[str]) -> bool:
    """Revalidation read: generations unchanged and no active cooldown."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT domain_key, generation, cooldown_until,
                      clock_timestamp() AS now
               FROM domain_state WHERE domain_key = ANY($1::text[])""", sorted(keys))
    now = rows[0]["now"]
    if now > ls.expires_at:
        return False
    for r in rows:
        if int(r["generation"]) != ls.generations[r["domain_key"]]:
            return False
        if r["cooldown_until"] is not None and r["cooldown_until"] > now:
            return False
    return True


async def set_cooldown(pool: asyncpg.Pool, key: str, seconds: float) -> None:
    """Shared cooldown propagation: set cooldown + bump generation (invalidates leases)."""
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE domain_state
               SET cooldown_until = clock_timestamp() + make_interval(secs => $2),
                   generation = generation + 1
               WHERE domain_key = $1""", key, seconds)


async def bump_generation(pool: asyncpg.Pool, key: str) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE domain_state SET generation = generation + 1 WHERE domain_key=$1", key)


# ---- dispatch layer (recording synthetic transport) ----

@dataclass
class Recorder:
    # (slot_epoch, dispatch_epoch) pairs. Slot = admission common time T.
    pairs: list[tuple[float, float]] = field(default_factory=list)

    def record(self, slot_epoch: float) -> float:
        t = time.time()
        self.pairs.append((slot_epoch, t))
        return t

    @property
    def dispatches(self) -> list[float]:
        return [d for _, d in self.pairs]

    @property
    def slots(self) -> list[float]:
        return [s for s, _ in self.pairs]


def bucket_violations(slot_epochs: list[float], rate: float, burst: int) -> list[str]:
    """Admission-correctness check (M28 claim 1): slot times must satisfy the
    token-bucket envelope. Simulates a bucket starting full; any slot with
    tokens < 1 - eps is a violation."""
    if not slot_epochs:
        return []
    ts = sorted(slot_epochs)
    tokens = float(burst)
    last = ts[0]
    out = []
    for t in ts:
        tokens = min(float(burst), tokens + rate * max(0.0, t - last))
        last = max(last, t)
        if tokens < 1.0 - 1e-6:
            out.append(f"slot at {t:.3f}: tokens={tokens:.3f}")
        tokens -= 1.0
    return out


def observed_stats(pairs: list[tuple[float, float]]) -> dict:
    """Observed-dispatch pacing (M28 claim 2, reported separately): lateness
    of dispatch vs slot, and minimum observed inter-dispatch gap. A late
    dispatch shifts phase, so observed gaps can be up to max-lateness shorter
    than slot gaps; this is reported, not hidden inside the bucket check."""
    if not pairs:
        return {}
    late = sorted(d - s for s, d in pairs)
    ds = sorted(d for _, d in pairs)
    gaps = [b - a for a, b in zip(ds, ds[1:])]
    return {
        "lateness_s_p50": round(late[len(late) // 2], 4),
        "lateness_s_max": round(late[-1], 4),
        "min_observed_gap_s": round(min(gaps), 4) if gaps else None,
        "early_dispatches": sum(1 for s, d in pairs if d < s - 0.005),
    }


async def dispatch_per_request(pool: asyncpg.Pool, keys: list[str],
                               deadline: datetime, rec: Recorder,
                               grace: float, delay_inject: float = 0.0,
                               max_readmits: int = 10) -> dict:
    """Admit -> wait (no connection held) -> revalidate expiry -> dispatch.

    Expiry rule (M16): dispatching more than `grace` after the slot would let
    delayed dispatches bunch; instead the reservation expires and the worker
    re-reserves (old slot wasted, conservative). Gate 1B must set grace above
    the hosted runtime's wake-lateness p99 (not measured hosted) and below
    1/max_rate so slot ordering survives in observed dispatches."""
    readmits = 0
    delayed = False
    while True:
        adm = await admit(pool, keys, deadline)
        if not adm.admitted:
            return {"dispatched": False, "readmits": readmits}
        target = adm.dispatch_at
        assert target is not None
        wait = (target - datetime.now(timezone.utc)).total_seconds()
        if wait > 0:
            await asyncio.sleep(wait)  # connection released: pool slot free
        if delay_inject and not delayed:
            delayed = True
            await asyncio.sleep(delay_inject)
        late = (datetime.now(timezone.utc) - target).total_seconds()
        if late > grace:
            readmits += 1
            if readmits > max_readmits:
                return {"dispatched": False, "readmits": readmits, "expired": True}
            continue  # expired reservation: re-reserve (old slot wasted, conservative)
        rec.record(target.timestamp())
        return {"dispatched": True, "readmits": readmits, "late_s": late}
