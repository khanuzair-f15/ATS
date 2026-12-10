"""Gate 2B WAL investigation bench (JI-PROMPT-2026-12-08-01, Decision 2).

Disposable local PostgreSQL only; hosted NOT measured (M29).
Full-lifecycle WAL is the accepted basis. Decomposes per-admission WAL
by lifecycle phase and by statement, with pg_walinspect record-type
breakdowns, then prices optimization candidates on the same workload.

Usage: JOBINDEX_DATABASE_URL=... WORKTREE_SRC=... python wal_bench.py <label> <section>
Sections: decomp | lifecycle | workers | fpi | candidates | verify
Writes wal_results_<label>_<section>.json next to this script.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import uuid

sys.path.insert(0, os.environ.get("WORKTREE_SRC", ""))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import DomainConfig, PgRateLimiter, RateLimitRejected

URL = "https://api.example.com/jobs"


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


async def lsn(factory) -> str:
    async with factory() as s:
        return (await s.execute(text("SELECT pg_current_wal_lsn()::text"))).scalar_one()


def lsn_bytes(a: str, b: str) -> int:
    def parse(x: str) -> int:
        hi, lo = x.split("/")
        return (int(hi, 16) << 32) + int(lo, 16)
    return parse(b) - parse(a)


async def wal_breakdown(factory, a: str, b: str) -> dict:
    # LSNs come from pg_current_wal_lsn() (format-validated); asyncpg
    # cannot bind str to pg_lsn, so interpolate the validated literals.
    import re
    assert re.fullmatch(r"[0-9A-F]+/[0-9A-F]+", a) and re.fullmatch(r"[0-9A-F]+/[0-9A-F]+", b)
    if a == b:
        return {}
    async with factory() as s:
        rows = (await s.execute(text(
            "SELECT resource_manager, record_type, count(*) AS n, "
            "sum(record_length) AS bytes, sum(fpi_length) AS fpi "
            f"FROM pg_get_wal_records_info('{a}'::pg_lsn, '{b}'::pg_lsn) "
            "GROUP BY 1, 2 ORDER BY bytes DESC"
        ))).mappings().all()
    return {
        f"{r['resource_manager']}/{r['record_type']}": {
            "n": int(r["n"]), "bytes": int(r["bytes"]), "fpi_bytes": int(r["fpi"] or 0)}
        for r in rows
    }


async def truncate(factory) -> None:
    async with factory() as s:
        await s.execute(text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
        await s.commit()


S1_UUID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "s1"))


class BenchLimiter(PgRateLimiter):
    def __init__(self, factory, configs=None, **kw):
        kw.setdefault("source_id", S1_UUID)
        kw.setdefault("platform_key", "benchplat")
        super().__init__(factory, **kw)
        self._cfgs = configs

    def _configs_for(self, url):
        if self._cfgs is None:
            return super()._configs_for(url)
        return self._cfgs


def configs_n(n: int, rate: float = 1000.0, burst: int = 1000) -> list[DomainConfig]:
    base = [
        DomainConfig("host:api.example.com", "host", rate_rps=rate, burst=burst),
        DomainConfig(f"source:{S1_UUID}", "source", rate_rps=rate, burst=burst),
        DomainConfig("platform:benchplat", "platform", rate_rps=rate, burst=burst),
        DomainConfig("shared:sh1", "shared", rate_rps=rate, burst=burst),
    ]
    return base[:n]


ENGINE = None


async def normalize(factory) -> None:
    """Checkpoint + vacuum so batches start from the same page state;
    FPI/autovacuum noise is measured separately in the fpi section."""
    async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
        await ac.execute(text("VACUUM rate_domain, rate_reservation, rate_waiter"))
        await ac.execute(text("CHECKPOINT"))


async def measure(factory, fn, n: int, warmup: int = 20, batches: int = 3) -> dict:
    """Median per-call WAL over repeated normalized batches."""
    per_call = []
    breakdown = {}
    for _ in range(batches):
        for _ in range(warmup):
            await fn()
        await normalize(factory)
        a = await lsn(factory)
        for _ in range(n):
            await fn()
        b = await lsn(factory)
        per_call.append(round(lsn_bytes(a, b) / n, 1))
        breakdown = await wal_breakdown(factory, a, b)
    per_call_sorted = sorted(per_call)
    return {"n": n, "batches_per_call": per_call,
            "wal_per_call": per_call_sorted[len(per_call) // 2],
            "breakdown_last_batch": breakdown}


# ---------------------------------------------------------------- decomp

async def decomp(factory) -> dict:
    out: dict = {}
    # Decomposition runs with autovacuum off on rate tables (its WAL is
    # real but measured separately via lifecycle sections); explicit
    # VACUUM+CHECKPOINT normalization between batches instead.
    async with factory() as s:
        for t in ("rate_domain", "rate_reservation", "rate_waiter"):
            await s.execute(text(f"ALTER TABLE {t} SET (autovacuum_enabled = false)"))
        await s.commit()
    # 1. Waiter insert alone (own txn, as _admit does).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))

    async def waiter_insert():
        async with factory() as s:
            await s.execute(text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
                {"id": uuid.uuid4(), "src": lim.source_id,
                 "keys": ["host:api.example.com"]})
            await s.commit()
    out["waiter_insert_txn"] = await measure(factory, waiter_insert, 100)

    # 2. Admission txn alone, per domain count (waiter pre-inserted).
    for nd in (1, 2, 3, 4):
        await truncate(factory)
        cfgs = configs_n(nd)
        lim = BenchLimiter(factory, cfgs)
        lim.prune = lambda: asyncio.sleep(0)  # prune priced separately
        await lim.ensure_domains(cfgs)
        keys = sorted(c.key for c in cfgs)

        async def admit_once(keys=keys, lim=lim):
            wid = uuid.uuid4()
            async with factory() as s:
                await s.execute(text(
                    "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                    "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
                    {"id": wid, "src": lim.source_id, "keys": keys})
                await s.commit()
            await lim._admit_once(keys, wid, 30.0)
        r = await measure(factory, admit_once, 100)
        r["wal_per_call_admission_txn_only"] = round(
            r["wal_per_call"] - out["waiter_insert_txn"]["wal_per_call"], 1)
        out[f"admission_{nd}domain"] = r

    # 3. Statement-level decomposition: each statement group in its own
    # transaction (LSN does not advance observably mid-transaction via
    # asyncpg); empty-txn baseline subtracted. Groups replicate the
    # admission txn's statements on the same 3-domain state.
    await truncate(factory)
    cfgs = configs_n(3)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    keys = sorted(c.key for c in cfgs)
    skey = f"source:{lim.source_id}"

    async def empty_txn():
        async with factory() as s:
            await s.execute(text("SELECT 1"))
            await s.commit()
    out["empty_txn_baseline"] = await measure(factory, empty_txn, 100)
    base = out["empty_txn_baseline"]["wal_per_call"]

    async def stmt_group(name, body):
        r = await measure(factory, body, 100)
        r["wal_per_call_net_of_empty_txn"] = round(r["wal_per_call"] - base, 1)
        out[f"stmt_{name}"] = r

    async def g_lock_select():
        async with factory() as s:
            await s.execute(text(
                "SELECT domain_key FROM rate_domain WHERE domain_key = ANY(CAST(:keys AS text[])) "
                "ORDER BY domain_key FOR UPDATE"), {"keys": keys})
            await s.commit()
    await stmt_group("lock_select_3rows", g_lock_select)

    async def g_head_checks():
        async with factory() as s:
            for key in keys:
                await s.execute(text(
                    "SELECT w.id FROM rate_waiter w LEFT JOIN rate_domain d "
                    "ON d.domain_key = 'source:' || w.source_id::text "
                    "WHERE :k = ANY(w.domain_keys) ORDER BY w.enqueued_at LIMIT 1"), {"k": key})
            await s.commit()
    await stmt_group("head_checks_3", g_head_checks)

    async def g_domain_update_one():
        async with factory() as s:
            await s.execute(text(
                "UPDATE rate_domain SET tokens = tokens - 0.001, updated_at = clock_timestamp(), "
                "next_slot_at = clock_timestamp() WHERE domain_key = 'host:api.example.com'"))
            await s.commit()
    await stmt_group("domain_update_1row", g_domain_update_one)

    async def g_domain_updates_3():
        async with factory() as s:
            for key in keys:
                await s.execute(text(
                    "UPDATE rate_domain SET tokens = tokens - 0.001, updated_at = clock_timestamp(), "
                    "next_slot_at = clock_timestamp() WHERE domain_key = :key"), {"key": key})
            await s.commit()
    await stmt_group("domain_updates_3rows_loop", g_domain_updates_3)

    async def g_domain_updates_3_batched():
        async with factory() as s:
            await s.execute(text(
                "UPDATE rate_domain SET tokens = tokens - 0.001, updated_at = clock_timestamp(), "
                "next_slot_at = clock_timestamp() WHERE domain_key = ANY(CAST(:keys AS text[]))"),
                {"keys": keys})
            await s.commit()
    await stmt_group("domain_updates_3rows_batched", g_domain_updates_3_batched)

    async def g_fairness_counter():
        async with factory() as s:
            await s.execute(text(
                "UPDATE rate_domain SET admissions_total = admissions_total + 1, "
                "last_admitted_at = clock_timestamp() WHERE domain_key = :skey"), {"skey": skey})
            await s.commit()
    await stmt_group("fairness_counter_update", g_fairness_counter)

    async def g_reservation_insert():
        async with factory() as s:
            await s.execute(text(
                "INSERT INTO rate_reservation (id, source_id, task_id, claim_token, fencing_token, "
                "domain_keys, dispatch_at, expires_at, state) VALUES (:id, CAST(:src AS uuid), NULL, NULL, "
                ":fence, CAST(:keys AS text[]), clock_timestamp(), clock_timestamp(), 'reserved')"),
                {"id": uuid.uuid4(), "src": lim.source_id, "fence": uuid.uuid4(), "keys": keys})
            await s.commit()
    await stmt_group("reservation_insert", g_reservation_insert)

    async def g_waiter_delete():
        wid = uuid.uuid4()
        async with factory() as s:
            await s.execute(text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
                {"id": wid, "src": lim.source_id, "keys": keys})
            await s.commit()
        async with factory() as s:
            await s.execute(text("DELETE FROM rate_waiter WHERE id = :id"), {"id": wid})
            await s.commit()
    r = await measure(factory, g_waiter_delete, 100)
    r["wal_per_call_delete_net"] = round(
        r["wal_per_call"] - out["waiter_insert_txn"]["wal_per_call"] - base, 1)
    out["stmt_waiter_insert_plus_delete"] = r

    async def g_reservation_state_update():
        async with factory() as s:
            rid = (await s.execute(text(
                "SELECT id FROM rate_reservation WHERE state='reserved' LIMIT 1"))).scalar_one()
            await s.execute(text(
                "UPDATE rate_reservation SET state='dispatched', dispatched_at=clock_timestamp() "
                "WHERE id=:id"), {"id": rid})
            await s.commit()
            await s.execute(text(
                "UPDATE rate_reservation SET state='reserved', dispatched_at=NULL WHERE id=:id"),
                {"id": rid})
            await s.commit()
    r = await measure(factory, g_reservation_state_update, 100)
    r["wal_per_state_transition_net"] = round((r["wal_per_call"] - 2 * base) / 2, 1)
    out["stmt_reservation_state_transition_pair"] = r

    async def g_inflight_update():
        async with factory() as s:
            await s.execute(text(
                "UPDATE rate_domain SET inflight = inflight + 1, last_dispatch_at = clock_timestamp() "
                "WHERE domain_key = ANY(CAST(:keys AS text[]))"), {"keys": keys})
            await s.commit()
            await s.execute(text(
                "UPDATE rate_domain SET inflight = GREATEST(inflight - 1, 0) "
                "WHERE domain_key = ANY(CAST(:keys AS text[]))"), {"keys": keys})
            await s.commit()
    r = await measure(factory, g_inflight_update, 100)
    r["wal_per_inflight_update_net"] = round((r["wal_per_call"] - 2 * base) / 2, 1)
    out["stmt_inflight_update_pair"] = r

    # 4. Revalidation (dispatch verdict) + finish(completed) + finish(cancel).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    keys = sorted(c.key for c in configs_n(3))
    permits = [await lim._admit(keys, time.monotonic() + 30) for _ in range(400)]
    it = iter(permits)
    out["revalidate_dispatch"] = await measure(factory, lambda: lim._revalidate(next(it)), 100)
    it = iter(permits)
    out["finish_completed"] = await measure(
        factory, lambda: lim._finish(next(it), dispatched=True), 100)
    permits2 = [await lim._admit(keys, time.monotonic() + 30) for _ in range(400)]
    it = iter(permits2)
    out["finish_cancel"] = await measure(
        factory, lambda: lim._finish(next(it), dispatched=False), 100)

    # 5. Revalidation retry verdict (concurrency cap full): writes nothing.
    await truncate(factory)
    cfgs = [DomainConfig("host:api.example.com", "host", rate_rps=1000.0, burst=1000,
                         max_concurrency=1)]
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    keys = ["host:api.example.com"]
    p1 = await lim._admit(keys, time.monotonic() + 30)
    await lim._revalidate(p1)  # inflight = 1
    p2 = await lim._admit(keys, time.monotonic() + 30)
    verdicts = []
    async def retry_reval():
        verdicts.append(await lim._revalidate(p2))
    out["revalidate_retry_verdict"] = await measure(factory, retry_reval, 100)
    out["revalidate_retry_verdict"]["verdicts"] = {v: verdicts.count(v) for v in set(verdicts)}

    # 6. Deadline rejection (consumes nothing; waiter deleted in txn).
    await truncate(factory)
    cfgs = configs_n(3, rate=0.5, burst=1)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    keys = sorted(c.key for c in cfgs)
    async with lim.acquire(URL, deadline=time.monotonic() + 5):
        pass  # drain burst
    rej = 0
    async def reject():
        nonlocal rej
        try:
            await lim._admit(keys, time.monotonic() + 0.05)
        except Exception:
            rej += 1
    out["deadline_rejection"] = await measure(factory, reject, 100)
    out["deadline_rejection"]["rejected"] = rej

    # 7. Fairness-wait poll (another waiter is head; _admit_once returns None).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    keys = sorted(c.key for c in configs_n(3))
    head_wid = uuid.uuid4()
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_waiter (id, source_id, domain_keys) "
            "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
            {"id": head_wid, "src": str(uuid.uuid4()), "keys": keys})
        await s.commit()
    my_wid = uuid.uuid4()
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_waiter (id, source_id, domain_keys) "
            "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
            {"id": my_wid, "src": lim.source_id, "keys": keys})
        await s.commit()
    polls = []
    async def poll():
        polls.append(await lim._admit_once(keys, my_wid, 30.0))
    out["fairness_wait_poll"] = await measure(factory, poll, 100)
    out["fairness_wait_poll"]["all_none"] = all(p is None for p in polls)

    # 8. Cooldown note (429 path, 2 domains) and with shared (3).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    out["cooldown_note_2domain"] = await measure(
        factory, lambda: lim.note_rate_limited(URL, 30.0), 100)
    lim2 = BenchLimiter(factory, configs_n(4), shared_key="sh1")
    await lim2.ensure_domains(configs_n(4))
    out["cooldown_note_3domain_shared"] = await measure(
        factory, lambda: lim2.note_rate_limited(URL, 30.0), 100)

    # 9. Prune with aged rows present (600s retention population).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, dispatch_at, expires_at, state, created_at) "
            "SELECT gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), ARRAY['host:api.example.com'], "
            "now() - interval '1 hour', now() - interval '1 hour', 'completed', now() - interval '1 hour' "
            "FROM generate_series(1, 500)"))
        await s.execute(text(
            "INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, dispatch_at, expires_at, state, created_at) "
            "SELECT gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), ARRAY['host:api.example.com'], "
            "now() - interval '10 seconds', now() - interval '5 seconds', 'reserved', now() - interval '10 seconds' "
            "FROM generate_series(1, 50)"))
        await s.commit()
    a = await lsn(factory)
    pr = await lim.prune()
    b = await lsn(factory)
    out["prune_populated"] = {"wal_bytes": lsn_bytes(a, b), "result": pr,
                              "breakdown": await wal_breakdown(factory, a, b)}
    out["prune_empty"] = await measure(factory, lim.prune, 20)

    # 10. ensure_domains repeat cost (per-task provisioning, unchanged config).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    async def reensure():
        lim._ensured.clear()
        await lim.ensure_domains(configs_n(3))
    out["ensure_domains_repeat_3domain"] = await measure(factory, reensure, 100)
    async with factory() as s:
        for t in ("rate_domain", "rate_reservation", "rate_waiter"):
            await s.execute(text(f"ALTER TABLE {t} RESET (autovacuum_enabled)"))
        await s.commit()
    return out


# ---------------------------------------------------------------- lifecycle

async def lifecycle(factory, nd: int = 3, n: int = 200) -> dict:
    await truncate(factory)
    cfgs = configs_n(nd)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    a = await lsn(factory)
    for _ in range(n):
        async with lim.acquire(URL, deadline=time.monotonic() + 30):
            pass
    b = await lsn(factory)
    total = lsn_bytes(a, b)
    return {"domains": nd, "admissions": n, "wal_total": total,
            "wal_per_lifecycle": round(total / n, 1),
            "stats": vars(lim.stats),
            "breakdown": await wal_breakdown(factory, a, b)}


async def workers(factory, w: int = 4, per: int = 50) -> dict:
    await truncate(factory)
    cfgs = [
        DomainConfig("source:s1", "source", rate_rps=50.0, burst=5),
        DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=5),
        DomainConfig("platform:benchplat", "platform", rate_rps=50.0, burst=5),
    ]
    stats_all = []
    admit_lat: list[float] = []

    class TimedLimiter(BenchLimiter):
        async def _admit_once(self, keys, waiter_id, remaining_s):
            t0 = time.monotonic()
            out = await super()._admit_once(keys, waiter_id, remaining_s)
            admit_lat.append((time.monotonic() - t0) * 1000)
            return out

    async def worker() -> None:
        sid = str(uuid.uuid4())
        wcfgs = [DomainConfig(f"source:{sid}", "source", rate_rps=50.0, burst=5)] + cfgs[1:]
        lim = TimedLimiter(factory, wcfgs, source_id=sid)
        stats_all.append(lim.stats)
        for _ in range(per):
            async with lim.acquire(URL, deadline=time.monotonic() + 30):
                pass

    a = await lsn(factory)
    await asyncio.gather(*[worker() for _ in range(w)])
    b = await lsn(factory)
    n = w * per
    agg = {k: sum(getattr(s, k) for s in stats_all) for k in vars(stats_all[0])}
    return {"workers": w, "admissions": n, "wal_total": lsn_bytes(a, b),
            "wal_per_lifecycle": round(lsn_bytes(a, b) / n, 1),
            "admission_txn_ms_p50": round(pct(admit_lat, 0.5), 2),
            "admission_txn_ms_p95": round(pct(admit_lat, 0.95), 2),
            "stats_agg": agg,
            "breakdown": await wal_breakdown(factory, a, b)}


async def fpi(factory) -> dict:
    out = {}
    # Cold: CHECKPOINT then lifecycle (first-touch FPIs included).
    await truncate(factory)
    async with factory() as s:
        await s.execute(text("CHECKPOINT"))
        await s.commit()
    out["lifecycle_after_checkpoint"] = await lifecycle(factory)
    # Warm: immediate second lifecycle, no checkpoint between.
    out["lifecycle_warm"] = await lifecycle(factory)
    # Per-batch FPI: checkpoint, then 20 lifecycles, inspect fpi share.
    await truncate(factory)
    cfgs = configs_n(3)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    async with factory() as s:
        await s.execute(text("CHECKPOINT"))
        await s.commit()
    a = await lsn(factory)
    for _ in range(20):
        async with lim.acquire(URL, deadline=time.monotonic() + 30):
            pass
    b = await lsn(factory)
    bd = await wal_breakdown(factory, a, b)
    fpi_total = sum(v["fpi_bytes"] for v in bd.values())
    out["fpi_batch20_after_checkpoint"] = {
        "wal_total": lsn_bytes(a, b), "fpi_bytes": fpi_total,
        "fpi_share": round(fpi_total / max(1, lsn_bytes(a, b)), 3), "breakdown": bd}
    a = await lsn(factory)
    for _ in range(20):
        async with lim.acquire(URL, deadline=time.monotonic() + 30):
            pass
    b = await lsn(factory)
    bd = await wal_breakdown(factory, a, b)
    fpi_total = sum(v["fpi_bytes"] for v in bd.values())
    out["fpi_batch20_warm"] = {
        "wal_total": lsn_bytes(a, b), "fpi_bytes": fpi_total,
        "fpi_share": round(fpi_total / max(1, lsn_bytes(a, b)), 3), "breakdown": bd}
    return out


# ---------------------------------------------------------------- candidates

class FoldedCounterLimiter(BenchLimiter):
    """Candidate G: fold admissions_total/last_admitted_at into the source
    row's loop UPDATE (one fewer heap update per admission)."""

    async def _admit_once(self, keys, waiter_id, remaining_s):
        # Re-implemented admission with the counter folded in; harness copy.
        from jobindex.cloud.ratelimit import _HEAD_CHECK_SQL, _LOCK_DOMAINS_SQL, _avail, _eligible, grace_s
        from datetime import timedelta
        self.stats.admission_attempts += 1
        async with self._factory() as session:
            async with session.begin():
                rows = [dict(r) for r in (await session.execute(
                    _LOCK_DOMAINS_SQL, {"keys": keys})).mappings()]
                now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
                for key in keys:
                    head = (await session.execute(
                        _HEAD_CHECK_SQL, {"domain_key": key, "aging": 30.0})).mappings().first()
                    if head is None or head["id"] != waiter_id:
                        self.stats.fairness_waits += 1
                        return None
                dispatch_at = max(_eligible(now, r) for r in rows)
                if (dispatch_at - now).total_seconds() > remaining_s:
                    await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                          {"id": waiter_id})
                    self.stats.rejections += 1
                    raise RateLimitRejected(dispatch_at)
                skey = f"source:{self.source_id}"
                for r in rows:
                    new_tokens = _avail(dispatch_at, float(r["tokens"]), r["updated_at"],
                                        float(r["rate_rps"]), int(r["burst"])) - 1.0
                    quota_used, quota_day = int(r["quota_used"]), r["quota_day"]
                    if r["daily_quota"] is not None:
                        if quota_day != now.date():
                            quota_day, quota_used = now.date(), 1
                        else:
                            quota_used += 1
                    extra = (", admissions_total = admissions_total + 1, last_admitted_at = :now"
                             if r["domain_key"] == skey else "")
                    await session.execute(text(
                        f"UPDATE rate_domain SET tokens = :tokens, updated_at = :t, "
                        f"next_slot_at = :t, quota_day = :qday, quota_used = :qused{extra} "
                        f"WHERE domain_key = :key"),
                        {"tokens": new_tokens, "t": dispatch_at, "key": r["domain_key"],
                         "qday": quota_day, "qused": quota_used, "now": now})
                max_rate = max(float(r["rate_rps"]) for r in rows)
                reservation_id, fencing_token = uuid.uuid4(), uuid.uuid4()
                expires_at = dispatch_at + timedelta(seconds=grace_s(max_rate))
                await session.execute(text(
                    "INSERT INTO rate_reservation (id, source_id, task_id, claim_token, fencing_token, "
                    "domain_keys, dispatch_at, expires_at, state) VALUES (:id, CAST(:source AS uuid), "
                    ":task, CAST(:claim AS uuid), :fence, CAST(:keys AS text[]), :t, :exp, 'reserved')"),
                    {"id": reservation_id, "source": self.source_id, "task": self.task_id,
                     "claim": self.claim_token, "fence": fencing_token, "keys": keys,
                     "t": dispatch_at, "exp": expires_at})
                await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                      {"id": waiter_id})
        self.stats.transactions += 1
        self.stats.admissions += 1
        from jobindex.cloud.ratelimit import _Permit
        return _Permit(reservation_id, fencing_token, dispatch_at, expires_at, keys, self.stats)


class SingleTxnWaiterLimiter(BenchLimiter):
    """Candidate C: waiter row inserted inside the admission transaction
    (one commit per admission instead of two). Poll retries re-enter a
    new transaction; the waiter row persists across polls."""

    async def _admit(self, keys, deadline):
        waiter_id = uuid.uuid4()
        while True:
            remaining = float("inf") if deadline is None else deadline - time.monotonic()
            if remaining <= 0:
                from jobindex.connectors.context import DeadlineExceeded
                raise DeadlineExceeded("rate-limit admission exceeds deadline")
            permit = await self._admit_once_txn(keys, waiter_id, remaining)
            if permit is not None:
                return permit
            await asyncio.sleep(0.02)

    async def _admit_once_txn(self, keys, waiter_id, remaining_s):
        from jobindex.cloud.ratelimit import _HEAD_CHECK_SQL, _LOCK_DOMAINS_SQL, _Permit, _avail, _eligible, grace_s
        from datetime import timedelta
        self.stats.admission_attempts += 1
        async with self._factory() as session:
            async with session.begin():
                await session.execute(text(
                    "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                    "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[])) "
                    "ON CONFLICT (id) DO NOTHING"),
                    {"id": waiter_id, "src": self.source_id, "keys": keys})
                rows = [dict(r) for r in (await session.execute(
                    _LOCK_DOMAINS_SQL, {"keys": keys})).mappings()]
                now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
                for key in keys:
                    head = (await session.execute(
                        _HEAD_CHECK_SQL, {"domain_key": key, "aging": 30.0})).mappings().first()
                    if head is None or head["id"] != waiter_id:
                        self.stats.fairness_waits += 1
                        return None
                dispatch_at = max(_eligible(now, r) for r in rows)
                if (dispatch_at - now).total_seconds() > remaining_s:
                    await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                          {"id": waiter_id})
                    self.stats.rejections += 1
                    raise RateLimitRejected(dispatch_at)
                for r in rows:
                    new_tokens = _avail(dispatch_at, float(r["tokens"]), r["updated_at"],
                                        float(r["rate_rps"]), int(r["burst"])) - 1.0
                    quota_used, quota_day = int(r["quota_used"]), r["quota_day"]
                    if r["daily_quota"] is not None:
                        if quota_day != now.date():
                            quota_day, quota_used = now.date(), 1
                        else:
                            quota_used += 1
                    await session.execute(text(
                        "UPDATE rate_domain SET tokens = :tokens, updated_at = :t, "
                        "next_slot_at = :t, quota_day = :qday, quota_used = :qused "
                        "WHERE domain_key = :key"),
                        {"tokens": new_tokens, "t": dispatch_at, "key": r["domain_key"],
                         "qday": quota_day, "qused": quota_used})
                await session.execute(text(
                    "UPDATE rate_domain SET admissions_total = admissions_total + 1, "
                    "last_admitted_at = :now WHERE domain_key = :skey"),
                    {"now": now, "skey": f"source:{self.source_id}"})
                max_rate = max(float(r["rate_rps"]) for r in rows)
                reservation_id, fencing_token = uuid.uuid4(), uuid.uuid4()
                expires_at = dispatch_at + timedelta(seconds=grace_s(max_rate))
                await session.execute(text(
                    "INSERT INTO rate_reservation (id, source_id, task_id, claim_token, fencing_token, "
                    "domain_keys, dispatch_at, expires_at, state) VALUES (:id, CAST(:source AS uuid), "
                    ":task, CAST(:claim AS uuid), :fence, CAST(:keys AS text[]), :t, :exp, 'reserved')"),
                    {"id": reservation_id, "source": self.source_id, "task": self.task_id,
                     "claim": self.claim_token, "fence": fencing_token, "keys": keys,
                     "t": dispatch_at, "exp": expires_at})
                await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                      {"id": waiter_id})
        self.stats.transactions += 1
        self.stats.admissions += 1
        return _Permit(reservation_id, fencing_token, dispatch_at, expires_at, keys, self.stats)


async def lifecycle_with(factory, cls, nd: int = 3, n: int = 200) -> dict:
    await truncate(factory)
    cfgs = configs_n(nd)
    lim = cls(factory, cfgs)
    await lim.ensure_domains(cfgs)
    a = await lsn(factory)
    for _ in range(n):
        async with lim.acquire(URL, deadline=time.monotonic() + 30):
            pass
    b = await lsn(factory)
    return {"admissions": n, "wal_per_lifecycle": round(lsn_bytes(a, b) / n, 1),
            "stats": vars(lim.stats), "breakdown": await wal_breakdown(factory, a, b)}


async def candidates(factory) -> dict:
    out: dict = {}
    out["baseline"] = await lifecycle_with(factory, BenchLimiter)
    out["folded_counter"] = await lifecycle_with(factory, FoldedCounterLimiter)
    out["single_txn_waiter"] = await lifecycle_with(factory, SingleTxnWaiterLimiter)

    class FoldedSingle(FoldedCounterLimiter, SingleTxnWaiterLimiter):
        pass
    # MRO: FoldedCounterLimiter._admit_once is not used by SingleTxn _admit;
    # combine manually: single-txn waiter + folded counter via subclass below.
    class Combined(SingleTxnWaiterLimiter):
        async def _admit_once_txn(self, keys, waiter_id, remaining_s):
            # single-txn waiter with folded counter: reuse Folded logic by
            # inserting waiter first inside the same txn.
            from jobindex.cloud.ratelimit import _HEAD_CHECK_SQL, _LOCK_DOMAINS_SQL, _Permit, _avail, _eligible, grace_s
            from datetime import timedelta
            self.stats.admission_attempts += 1
            async with self._factory() as session:
                async with session.begin():
                    await session.execute(text(
                        "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                        "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[])) "
                        "ON CONFLICT (id) DO NOTHING"),
                        {"id": waiter_id, "src": self.source_id, "keys": keys})
                    rows = [dict(r) for r in (await session.execute(
                        _LOCK_DOMAINS_SQL, {"keys": keys})).mappings()]
                    now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
                    for key in keys:
                        head = (await session.execute(
                            _HEAD_CHECK_SQL, {"domain_key": key, "aging": 30.0})).mappings().first()
                        if head is None or head["id"] != waiter_id:
                            self.stats.fairness_waits += 1
                            return None
                    dispatch_at = max(_eligible(now, r) for r in rows)
                    if (dispatch_at - now).total_seconds() > remaining_s:
                        await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                              {"id": waiter_id})
                        self.stats.rejections += 1
                        raise RateLimitRejected(dispatch_at)
                    skey = f"source:{self.source_id}"
                    for r in rows:
                        new_tokens = _avail(dispatch_at, float(r["tokens"]), r["updated_at"],
                                            float(r["rate_rps"]), int(r["burst"])) - 1.0
                        quota_used, quota_day = int(r["quota_used"]), r["quota_day"]
                        if r["daily_quota"] is not None:
                            if quota_day != now.date():
                                quota_day, quota_used = now.date(), 1
                            else:
                                quota_used += 1
                        extra = (", admissions_total = admissions_total + 1, last_admitted_at = :now"
                                 if r["domain_key"] == skey else "")
                        await session.execute(text(
                            f"UPDATE rate_domain SET tokens = :tokens, updated_at = :t, "
                            f"next_slot_at = :t, quota_day = :qday, quota_used = :qused{extra} "
                            f"WHERE domain_key = :key"),
                            {"tokens": new_tokens, "t": dispatch_at, "key": r["domain_key"],
                             "qday": quota_day, "qused": quota_used, "now": now})
                    max_rate = max(float(r["rate_rps"]) for r in rows)
                    reservation_id, fencing_token = uuid.uuid4(), uuid.uuid4()
                    expires_at = dispatch_at + timedelta(seconds=grace_s(max_rate))
                    await session.execute(text(
                        "INSERT INTO rate_reservation (id, source_id, task_id, claim_token, fencing_token, "
                        "domain_keys, dispatch_at, expires_at, state) VALUES (:id, CAST(:source AS uuid), "
                        ":task, CAST(:claim AS uuid), :fence, CAST(:keys AS text[]), :t, :exp, 'reserved')"),
                        {"id": reservation_id, "source": self.source_id, "task": self.task_id,
                         "claim": self.claim_token, "fence": fencing_token, "keys": keys,
                         "t": dispatch_at, "exp": expires_at})
                    await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                          {"id": waiter_id})
            self.stats.transactions += 1
            self.stats.admissions += 1
            return _Permit(reservation_id, fencing_token, dispatch_at, expires_at, keys, self.stats)
    out["combined_folded_single_txn"] = await lifecycle_with(factory, Combined)

    # Schema variants (applied, measured, reverted).
    async def apply(sqls):
        async with factory() as s:
            for q in sqls:
                await s.execute(text(q))
            await s.commit()
    out["fillfactor70"] = {}
    await apply(["ALTER TABLE rate_domain SET (fillfactor=70)",
                 "ALTER TABLE rate_reservation SET (fillfactor=70)"])
    async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
        await ac.execute(text("VACUUM FULL rate_domain"))
        await ac.execute(text("VACUUM FULL rate_reservation"))
    out["fillfactor70"]["baseline"] = await lifecycle_with(factory, BenchLimiter)
    out["fillfactor70"]["combined"] = await lifecycle_with(factory, Combined)
    async with factory() as s:
        hot = (await s.execute(text(
            "SELECT relname, n_tup_upd, n_tup_hot_upd FROM pg_stat_user_tables "
            "WHERE relname IN ('rate_domain','rate_reservation')"))).mappings().all()
    out["fillfactor70"]["hot_stats"] = [dict(r) for r in hot]
    await apply(["ALTER TABLE rate_domain SET (fillfactor=100)",
                 "ALTER TABLE rate_reservation SET (fillfactor=100)"])
    async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
        await ac.execute(text("VACUUM FULL rate_domain"))
        await ac.execute(text("VACUUM FULL rate_reservation"))

    out["index_trim"] = {}
    await apply(["DROP INDEX rate_reservation_source_idx"])
    out["index_trim"]["drop_source_idx"] = await lifecycle_with(factory, BenchLimiter)
    await apply(["DROP INDEX rate_reservation_dispatch_idx"])
    out["index_trim"]["drop_both"] = await lifecycle_with(factory, BenchLimiter)
    # Plan check for the next_slot overlap query without dispatch_idx.
    async with factory() as s:
        plan = (await s.execute(text(
            "EXPLAIN SELECT min(dispatch_at) FROM rate_reservation "
            "WHERE state IN ('reserved','dispatched','completed') AND dispatch_at > now() "
            "AND domain_keys && ARRAY['host:api.example.com']"))).scalars().all()
    out["index_trim"]["next_slot_plan_no_dispatch_idx"] = list(plan)
    await apply(["CREATE INDEX rate_reservation_dispatch_idx ON rate_reservation (dispatch_at)",
                 "CREATE INDEX rate_reservation_source_idx ON rate_reservation (source_id, created_at)"])

    # ensure_domains: conditional upsert (skip rewrite when unchanged).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    async def reensure_cond():
        async with factory() as s:
            for c in configs_n(3):
                await s.execute(text(
                    "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, max_concurrency, "
                    "daily_quota, min_spacing_s, poll_interval_s, tokens, updated_at) "
                    "VALUES (:key,:kind,:rate,:burst,:conc,:quota,:spacing,:poll,:tokens,clock_timestamp()) "
                    "ON CONFLICT (domain_key) DO UPDATE SET rate_rps=EXCLUDED.rate_rps, burst=EXCLUDED.burst, "
                    "max_concurrency=EXCLUDED.max_concurrency, daily_quota=EXCLUDED.daily_quota, "
                    "min_spacing_s=EXCLUDED.min_spacing_s, poll_interval_s=EXCLUDED.poll_interval_s "
                    "WHERE rate_domain.rate_rps IS DISTINCT FROM EXCLUDED.rate_rps "
                    "OR rate_domain.burst IS DISTINCT FROM EXCLUDED.burst "
                    "OR rate_domain.max_concurrency IS DISTINCT FROM EXCLUDED.max_concurrency "
                    "OR rate_domain.daily_quota IS DISTINCT FROM EXCLUDED.daily_quota "
                    "OR rate_domain.min_spacing_s IS DISTINCT FROM EXCLUDED.min_spacing_s "
                    "OR rate_domain.poll_interval_s IS DISTINCT FROM EXCLUDED.poll_interval_s"),
                    {"key": c.key, "kind": c.kind, "rate": c.rate_rps, "burst": c.burst,
                     "conc": c.max_concurrency, "quota": c.daily_quota,
                     "spacing": c.min_spacing_s, "poll": c.poll_interval_s,
                     "tokens": float(c.burst)})
            await s.commit()
    out["ensure_conditional_upsert_repeat"] = await measure(factory, reensure_cond, 100)
    return out


# ---------------------------------------------------------------- candidates2

_LOCK_DOMAINS_NOLOCK_SQL = text(
    """
    SELECT domain_key, kind, rate_rps, burst, max_concurrency, daily_quota,
           min_spacing_s, poll_interval_s, tokens, updated_at, next_slot_at,
           last_dispatch_at, cooldown_until, generation, quota_day, quota_used,
           inflight
    FROM rate_domain
    WHERE domain_key = ANY(CAST(:keys AS text[]))
    ORDER BY domain_key
    """
)


async def _adv_lock(session, keys: list[str]) -> None:
    for k in sorted(keys):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": k})


class AdvisoryLimiter(BenchLimiter):
    """Candidate: pg_advisory_xact_lock per domain (sorted) instead of
    SELECT ... FOR UPDATE row locks. Advisory locks write no WAL.
    Bodies mirror current product code (incl. send-margin mark,
    post-send anchoring, cooldown return); only lock acquisition and
    the fairness-counter fold differ."""

    async def _admit_once(self, keys, waiter_id, remaining_s):
        from jobindex.cloud.ratelimit import _HEAD_CHECK_SQL, _Permit, _avail, _eligible, grace_s
        from datetime import timedelta
        self.stats.admission_attempts += 1
        async with self._factory() as session:
            async with session.begin():
                await _adv_lock(session, keys)
                rows = [dict(r) for r in (await session.execute(
                    _LOCK_DOMAINS_NOLOCK_SQL, {"keys": keys})).mappings()]
                if len(rows) != len(keys):
                    raise RuntimeError(f"missing rate domains: {keys}")
                now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
                for key in keys:
                    head = (await session.execute(
                        _HEAD_CHECK_SQL, {"domain_key": key, "aging": 30.0})).mappings().first()
                    if head is None or head["id"] != waiter_id:
                        self.stats.fairness_waits += 1
                        return None
                dispatch_at = max(_eligible(now, r) for r in rows)
                if (dispatch_at - now).total_seconds() > remaining_s:
                    await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                          {"id": waiter_id})
                    self.stats.rejections += 1
                    raise RateLimitRejected(dispatch_at)
                skey = f"source:{self.source_id}"
                for r in rows:
                    new_tokens = _avail(dispatch_at, float(r["tokens"]), r["updated_at"],
                                        float(r["rate_rps"]), int(r["burst"])) - 1.0
                    quota_used, quota_day = int(r["quota_used"]), r["quota_day"]
                    if r["daily_quota"] is not None:
                        if quota_day != now.date():
                            quota_day, quota_used = now.date(), 1
                        else:
                            quota_used += 1
                    extra = (", admissions_total = admissions_total + 1, last_admitted_at = :now"
                             if r["domain_key"] == skey else "")
                    await session.execute(text(
                        f"UPDATE rate_domain SET tokens = :tokens, updated_at = :t, "
                        f"next_slot_at = :t, quota_day = :qday, quota_used = :qused{extra} "
                        f"WHERE domain_key = :key"),
                        {"tokens": new_tokens, "t": dispatch_at, "key": r["domain_key"],
                         "qday": quota_day, "qused": quota_used, "now": now})
                max_rate = max(float(r["rate_rps"]) for r in rows)
                reservation_id, fencing_token = uuid.uuid4(), uuid.uuid4()
                expires_at = dispatch_at + timedelta(seconds=grace_s(max_rate))
                await session.execute(text(
                    "INSERT INTO rate_reservation (id, source_id, task_id, claim_token, fencing_token, "
                    "domain_keys, dispatch_at, expires_at, state) VALUES (:id, CAST(:source AS uuid), "
                    ":task, CAST(:claim AS uuid), :fence, CAST(:keys AS text[]), :t, :exp, 'reserved')"),
                    {"id": reservation_id, "source": self.source_id, "task": self.task_id,
                     "claim": self.claim_token, "fence": fencing_token, "keys": keys,
                     "t": dispatch_at, "exp": expires_at})
                await session.execute(text("DELETE FROM rate_waiter WHERE id = :id"),
                                      {"id": waiter_id})
        self.stats.transactions += 1
        self.stats.admissions += 1
        if self.stats.admissions % 64 == 0:
            await self.prune()
        return _Permit(reservation_id, fencing_token, dispatch_at, expires_at, keys, self.stats)

    async def _revalidate(self, permit):
        from jobindex.cloud.ratelimit import StaleWorker, strict_send_margin_s
        from datetime import timedelta
        self.stats.revalidation_txns += 1
        async with self._factory() as session:
            async with session.begin():
                await _adv_lock(session, permit.domain_keys)
                rows = [dict(r) for r in (await session.execute(
                    _LOCK_DOMAINS_NOLOCK_SQL, {"keys": permit.domain_keys})).mappings()]
                res = (await session.execute(text(
                    "SELECT state, fencing_token, expires_at FROM rate_reservation "
                    "WHERE id = :id FOR UPDATE"), {"id": permit.reservation_id})).mappings().first()
                if res is None or res["state"] != "reserved" or res["fencing_token"] != permit.fencing_token:
                    return "expired"
                now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
                if now > res["expires_at"]:
                    next_slot = (await session.execute(text(
                        "SELECT min(dispatch_at) FROM rate_reservation "
                        "WHERE state IN ('reserved', 'dispatched', 'completed') AND id <> :id "
                        "AND dispatch_at > :t AND domain_keys && CAST(:keys AS text[])"),
                        {"id": permit.reservation_id, "t": permit.dispatch_at,
                         "keys": permit.domain_keys})).scalar_one()
                    if next_slot is not None and now >= next_slot:
                        await session.execute(text(
                            "UPDATE rate_reservation SET state = 'expired' WHERE id = :id"),
                            {"id": permit.reservation_id})
                        return "expired"
                if self.task_id is not None and self.claim_token is not None:
                    claim = (await session.execute(text(
                        "SELECT state, claim_token FROM serverless_task_queue WHERE id = :id"),
                        {"id": self.task_id})).mappings().first()
                    if claim is None or claim["state"] != "running" or str(claim["claim_token"]) != str(self.claim_token):
                        await session.execute(text(
                            "UPDATE rate_reservation SET state = 'cancelled' WHERE id = :id"),
                            {"id": permit.reservation_id})
                        self.stats.stale_fences += 1
                        raise StaleWorker("task claim no longer current")
                for r in rows:
                    if r["cooldown_until"] is not None and r["cooldown_until"] > now:
                        await session.execute(text(
                            "UPDATE rate_reservation SET state = 'expired' WHERE id = :id"),
                            {"id": permit.reservation_id})
                        return "expired"
                    spacing = r["min_spacing_s"]
                    if spacing is not None and r["last_dispatch_at"] is not None and now < r["last_dispatch_at"] + timedelta(seconds=float(spacing)):
                        return "retry"
                    cap = r["max_concurrency"]
                    if cap is not None and int(r["inflight"]) >= int(cap):
                        return "retry"
                await session.execute(text(
                    "UPDATE rate_reservation SET state = 'dispatched', dispatched_at = clock_timestamp() "
                    "WHERE id = :id"), {"id": permit.reservation_id})
                await session.execute(text(
                    "UPDATE rate_domain SET inflight = inflight + 1, last_dispatch_at = clock_timestamp() "
                    "WHERE domain_key = ANY(CAST(:keys AS text[]))"), {"keys": permit.domain_keys})
                permit.dispatch_mark = (await session.execute(
                    text("SELECT clock_timestamp()"))).scalar_one()
                permit.send_margin_s = strict_send_margin_s(
                    max((float(r["min_spacing_s"]) for r in rows if r["min_spacing_s"]), default=None))
        self.stats.transactions += 1
        self.stats.dispatches += 1
        return "dispatch"

    async def _finish(self, permit, *, dispatched: bool) -> None:
        async with self._factory() as session:
            async with session.begin():
                await _adv_lock(session, permit.domain_keys)
                if dispatched:
                    await session.execute(text(
                        "UPDATE rate_domain SET inflight = GREATEST(inflight - 1, 0), "
                        "last_dispatch_at = clock_timestamp() "
                        "WHERE domain_key = ANY(CAST(:keys AS text[]))"), {"keys": permit.domain_keys})
                    await session.execute(text(
                        "UPDATE rate_reservation SET state = 'completed' WHERE id = :id AND state = 'dispatched'"),
                        {"id": permit.reservation_id})
                else:
                    await session.execute(text(
                        "UPDATE rate_reservation SET state = 'cancelled' WHERE id = :id AND state = 'reserved'"),
                        {"id": permit.reservation_id})
        self.stats.transactions += 1

    async def note_rate_limited(self, url: str, retry_after_s: float | None) -> float:
        from jobindex.cloud.ratelimit import MAX_COOLDOWN_S, SELF_HOSTED_PLATFORMS, host_of
        requested = max(retry_after_s or 1.0, 0.1)
        seconds = min(requested, MAX_COOLDOWN_S)
        keys = [f"host:{host_of(url)}"]
        if self.platform_key not in SELF_HOSTED_PLATFORMS:
            keys.append(f"platform:{self.platform_key}")
        if self.shared_key:
            keys.append(f"shared:{self.shared_key}")
        async with self._factory() as session:
            async with session.begin():
                await _adv_lock(session, keys)
                await session.execute(text(
                    "UPDATE rate_domain SET cooldown_until = GREATEST("
                    "COALESCE(cooldown_until, '-infinity'::timestamptz), "
                    "clock_timestamp() + make_interval(secs => :secs)), generation = generation + 1 "
                    "WHERE domain_key = ANY(CAST(:keys AS text[]))"),
                    {"secs": seconds, "keys": keys})
        self.stats.transactions += 1
        self.stats.cooldowns_set += 1
        return requested


class PollNoLockLimiter(BenchLimiter):
    """Candidate: unlocked fairness head pre-check; lock only when head."""

    async def _admit_once(self, keys, waiter_id, remaining_s):
        from jobindex.cloud.ratelimit import _HEAD_CHECK_SQL
        async with self._factory() as session:
            for key in keys:
                head = (await session.execute(
                    _HEAD_CHECK_SQL, {"domain_key": key, "aging": 30.0})).mappings().first()
                if head is None or head["id"] != waiter_id:
                    self.stats.fairness_waits += 1
                    return None
        return await super()._admit_once(keys, waiter_id, remaining_s)


class DeadlinePrecheckLimiter(BenchLimiter):
    """Candidate: optimistic unlocked eligibility pre-check before any
    write; rejects with zero WAL when even the optimistic bound misses
    the deadline (sound: concurrent admissions only move eligibility
    later)."""

    async def _admit(self, keys, deadline):
        from jobindex.cloud.ratelimit import _eligible
        from jobindex.connectors.context import DeadlineExceeded
        if deadline is not None:
            remaining = deadline - time.monotonic()
            async with self._factory() as session:
                rows = [dict(r) for r in (await session.execute(
                    _LOCK_DOMAINS_NOLOCK_SQL, {"keys": keys})).mappings()]
                now = (await session.execute(text("SELECT clock_timestamp()"))).scalar_one()
            if rows:
                earliest = max(_eligible(now, r) for r in rows)
                if (earliest - now).total_seconds() > remaining:
                    self.stats.rejections += 1
                    raise DeadlineExceeded("rate-limit admission exceeds deadline (pre-check)")
        return await super()._admit(keys, deadline)


async def workers_with(factory, cls, w: int, per: int, rate: float = 50.0, burst: int = 5) -> dict:
    await truncate(factory)
    stats_all = []
    admit_lat: list[float] = []

    class Timed(cls):
        async def _admit_once(self, keys, waiter_id, remaining_s):
            t0 = time.monotonic()
            out = await super()._admit_once(keys, waiter_id, remaining_s)
            admit_lat.append((time.monotonic() - t0) * 1000)
            return out

    failures = 0

    async def worker() -> None:
        nonlocal failures
        sid = str(uuid.uuid4())
        cfgs = [DomainConfig(f"source:{sid}", "source", rate_rps=rate, burst=burst),
                DomainConfig("host:api.example.com", "host", rate_rps=rate, burst=burst),
                DomainConfig("platform:benchplat", "platform", rate_rps=rate, burst=burst)]
        lim = Timed(factory, cfgs, source_id=sid)
        stats_all.append(lim.stats)
        for _ in range(per):
            try:
                async with lim.acquire(URL, deadline=time.monotonic() + 120):
                    pass
            except Exception:
                failures += 1

    a = await lsn(factory)
    await asyncio.gather(*[worker() for _ in range(w)])
    b = await lsn(factory)
    n = w * per
    agg = {k: sum(getattr(s, k) for s in stats_all) for k in vars(stats_all[0])}
    return {"workers": w, "rate_rps": rate, "dispatches": n, "deadline_failures": failures,
            "wal_per_lifecycle": round(lsn_bytes(a, b) / n, 1),
            "admission_txn_ms_p95": round(pct(admit_lat, 0.95), 2),
            "stats_agg": agg, "breakdown": await wal_breakdown(factory, a, b)}


async def candidates2(factory) -> dict:
    out: dict = {}
    # Interleaved repeats for reliable deltas.
    for name, cls in (("baseline", BenchLimiter), ("advisory", AdvisoryLimiter)):
        runs = []
        for _ in range(3):
            runs.append((await lifecycle_with(factory, cls))["wal_per_lifecycle"])
        out[f"lifecycle_{name}_x3"] = {"runs": runs, "median": sorted(runs)[1]}
    out["workers4_advisory"] = await workers_with(factory, AdvisoryLimiter, 4, 50)
    out["workers4_baseline_repeat"] = await workers_with(factory, BenchLimiter, 4, 50)
    # Production-rate workers (5 rps): realistic readmit behaviour.
    out["workers4_prod5rps_baseline"] = await workers_with(factory, BenchLimiter, 4, 25, rate=5.0, burst=2)
    out["workers4_prod5rps_advisory"] = await workers_with(factory, AdvisoryLimiter, 4, 25, rate=5.0, burst=2)
    out["workers8_prod5rps_advisory"] = await workers_with(factory, AdvisoryLimiter, 8, 25, rate=5.0, burst=2)

    # Poll-no-lock: fairness poll cost under contention.
    await truncate(factory)
    lim = PollNoLockLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    keys = sorted(c.key for c in configs_n(3))
    head_wid = uuid.uuid4()
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_waiter (id, source_id, domain_keys) VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
            {"id": head_wid, "src": str(uuid.uuid4()), "keys": keys})
        await s.commit()
    my_wid = uuid.uuid4()
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_waiter (id, source_id, domain_keys) VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
            {"id": my_wid, "src": lim.source_id, "keys": keys})
        await s.commit()
    polls = []
    async def poll():
        polls.append(await lim._admit_once(keys, my_wid, 30.0))
    out["poll_nolock"] = await measure(factory, poll, 100)
    out["poll_nolock"]["all_none"] = all(p is None for p in polls)

    # Deadline pre-check: rejection cost.
    await truncate(factory)
    cfgs = configs_n(3, rate=0.5, burst=1)
    lim = DeadlinePrecheckLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    keys = sorted(c.key for c in cfgs)
    async with lim.acquire(URL, deadline=time.monotonic() + 5):
        pass
    rej = 0
    async def reject():
        nonlocal rej
        try:
            await lim._admit(keys, time.monotonic() + 0.05)
        except Exception:
            rej += 1
    out["deadline_precheck_rejection"] = await measure(factory, reject, 100)
    out["deadline_precheck_rejection"]["rejected"] = rej

    # ensure via SELECT-compare (write only on change).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    async def reensure_select():
        async with factory() as s:
            rows = {r["domain_key"]: dict(r) for r in (await s.execute(text(
                "SELECT domain_key, rate_rps, burst, max_concurrency, daily_quota, min_spacing_s, poll_interval_s "
                "FROM rate_domain WHERE domain_key = ANY(CAST(:keys AS text[]))"),
                {"keys": [c.key for c in configs_n(3)]})).mappings()}
            for c in configs_n(3):
                r = rows.get(c.key)
                if r is None or float(r["rate_rps"]) != c.rate_rps or int(r["burst"]) != c.burst:
                    await s.execute(text(
                        "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, max_concurrency, daily_quota, "
                        "min_spacing_s, poll_interval_s, tokens, updated_at) VALUES (:key,:kind,:rate,:burst,:conc,"
                        ":quota,:spacing,:poll,:tokens,clock_timestamp()) ON CONFLICT (domain_key) DO UPDATE SET "
                        "rate_rps=EXCLUDED.rate_rps, burst=EXCLUDED.burst"),
                        {"key": c.key, "kind": c.kind, "rate": c.rate_rps, "burst": c.burst,
                         "conc": c.max_concurrency, "quota": c.daily_quota, "spacing": c.min_spacing_s,
                         "poll": c.poll_interval_s, "tokens": float(c.burst)})
            await s.commit()
    out["ensure_select_compare_repeat"] = await measure(factory, reensure_select, 100)

    # Retry-sleep experiment: concurrency cap=1, holder busy 300ms;
    # count revalidation txns with current 5ms sleep vs spacing-aware sleep.
    async def retry_scenario(sleep_s: float) -> dict:
        await truncate(factory)
        cfgs = [DomainConfig("host:api.example.com", "host", rate_rps=1000.0, burst=1000, max_concurrency=1)]
        lim = BenchLimiter(factory, cfgs)
        await lim.ensure_domains(cfgs)
        keys = ["host:api.example.com"]
        p1 = await lim._admit(keys, time.monotonic() + 30)
        await lim._revalidate(p1)
        p2 = await lim._admit(keys, time.monotonic() + 30)
        a = await lsn(factory)
        retries = 0
        async def releaser():
            await asyncio.sleep(0.3)
            await lim._finish(p1, dispatched=True)
        task = asyncio.create_task(releaser())
        while True:
            v = await lim._revalidate(p2)
            retries += 1
            if v == "dispatch":
                break
            await asyncio.sleep(sleep_s)
        await task
        b = await lsn(factory)
        return {"sleep_s": sleep_s, "revalidation_txns": retries, "wal_bytes": lsn_bytes(a, b)}
    out["retry_sleep_5ms"] = await retry_scenario(0.005)
    out["retry_sleep_50ms"] = await retry_scenario(0.05)
    return out


# ---------------------------------------------------------------- verify

async def verify(factory) -> dict:
    out: dict = {}
    # 1. Integrated 4-domain config: shared domain cap binds.
    await truncate(factory)
    cfgs = [
        DomainConfig("source:s1", "source", rate_rps=100.0, burst=10),
        DomainConfig("host:api.example.com", "host", rate_rps=100.0, burst=10),
        DomainConfig("platform:benchplat", "platform", rate_rps=100.0, burst=10),
        DomainConfig("shared:sh1", "shared", rate_rps=2.0, burst=1),
    ]
    lim = BenchLimiter(factory, cfgs, shared_key="sh1")
    await lim.ensure_domains(cfgs)
    slots = []
    for _ in range(6):
        async with lim.acquire(URL, deadline=time.monotonic() + 30) as p:
            slots.append(p.dispatch_at.timestamp())
    gaps = [b - a for a, b in zip(sorted(slots), sorted(slots)[1:])]
    out["four_domain_shared_binds"] = {
        "dispatches": 6, "min_slot_gap_s": round(min(gaps), 3),
        "expected_min_gap_s": 0.5, "pass": min(gaps) >= 0.49}
    # Shared cooldown blocks via shared domain.
    await lim.note_rate_limited(URL, 2.0)
    t0 = time.monotonic()
    async with lim.acquire(URL, deadline=time.monotonic() + 30):
        pass
    out["four_domain_shared_cooldown"] = {
        "waited_s": round(time.monotonic() - t0, 2), "pass": (time.monotonic() - t0) >= 1.5}

    # 2. Accounting completeness: stats vs DB ground truth.
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    for _ in range(30):
        async with lim.acquire(URL, deadline=time.monotonic() + 30):
            pass
    async with factory() as s:
        res_total = int((await s.execute(text("SELECT count(*) FROM rate_reservation"))).scalar_one())
        res_completed = int((await s.execute(text(
            "SELECT count(*) FROM rate_reservation WHERE state='completed'"))).scalar_one())
        adm_total = int((await s.execute(text(
            "SELECT admissions_total FROM rate_domain WHERE domain_key = :k"),
            {"k": f"source:{lim.source_id}"})).scalar_one())
        waiters = int((await s.execute(text("SELECT count(*) FROM rate_waiter"))).scalar_one())
    st = vars(lim.stats)
    out["accounting_completeness"] = {
        "stats": st, "db_reservations": res_total, "db_completed": res_completed,
        "db_source_admissions_total": adm_total, "db_waiters_left": waiters,
        "pass": (st["admissions"] == res_total == 30 and res_completed == 30
                 and adm_total == 30 and st["dispatches"] == 30 and waiters == 0
                 and st["admission_attempts"] >= st["admissions"])}

    # 3. Fairness under contention: 1 flooding source + 3 small, RR order.
    await truncate(factory)
    cfgs = [DomainConfig("host:api.example.com", "host", rate_rps=5.0, burst=1),
            DomainConfig("platform:benchplat", "platform", rate_rps=5.0, burst=1)]
    order: list[str] = []

    async def src(name: str, count: int) -> None:
        c = [DomainConfig(f"source:{name}", "source", rate_rps=100.0, burst=10)] + cfgs
        l = BenchLimiter(factory, c, source_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, name)))
        await l.ensure_domains(c)
        for _ in range(count):
            async with l.acquire(URL, deadline=time.monotonic() + 60):
                order.append(name)
    await asyncio.gather(src("flood", 12), src("small1", 3), src("small2", 3), src("small3", 3))
    flood_positions = [i for i, x in enumerate(order) if x == "flood"]
    small_done_by = max(i for i, x in enumerate(order) if x != "flood")
    out["fairness_contention"] = {
        "order": order, "all_small_done_by_position": small_done_by,
        "flood_third_at": flood_positions[2] if len(flood_positions) > 2 else None,
        "pass": small_done_by < 20 and len(order) == 21}

    # 4. Pruning + restart safety is exercised by the shell driver
    # (cluster restart between phases); here: prune correctness.
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, dispatch_at, expires_at, state, created_at) "
            "SELECT gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), ARRAY['host:api.example.com'], "
            "now() - interval '1 hour', now() - interval '1 hour', 'completed', now() - interval '1 hour' "
            "FROM generate_series(1, 100)"))
        await s.execute(text(
            "INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, dispatch_at, expires_at, state, created_at) "
            "SELECT gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), ARRAY['host:api.example.com'], "
            "now(), now() + interval '1 hour', 'reserved', now() FROM generate_series(1, 5)"))
        await s.commit()
    pr = await lim.prune()
    async with factory() as s:
        left = int((await s.execute(text("SELECT count(*) FROM rate_reservation"))).scalar_one())
        live = int((await s.execute(text(
            "SELECT count(*) FROM rate_reservation WHERE state='reserved'"))).scalar_one())
    out["pruning_safety"] = {"prune_result": pr, "rows_left": left, "live_reserved_left": live,
                             "pass": left == 5 and live == 5}
    return out


async def main() -> None:
    label = sys.argv[1]
    section = sys.argv[2]
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"], pool_size=10, max_overflow=10)
    global ENGINE
    ENGINE = engine
    factory = async_sessionmaker(engine, expire_on_commit=False)
    results: dict = {"label": label, "section": section, "loadavg_start": os.getloadavg()}
    async with factory() as s:
        results["pg_version"] = (await s.execute(text("SHOW server_version"))).scalar_one()
        results["wal_compression"] = (await s.execute(text("SHOW wal_compression"))).scalar_one()
        results["synchronous_commit"] = (await s.execute(text("SHOW synchronous_commit"))).scalar_one()
        results["full_page_writes"] = (await s.execute(text("SHOW full_page_writes"))).scalar_one()
    if section == "decomp":
        results.update(await decomp(factory))
    elif section == "lifecycle":
        for nd in (1, 2, 3, 4):
            results[f"lifecycle_{nd}domain"] = await lifecycle(factory, nd)
    elif section == "workers":
        results["workers_1"] = await workers(factory, 1, 100)
        results["workers_4"] = await workers(factory, 4, 50)
        results["workers_4_repeat"] = await workers(factory, 4, 50)
    elif section == "fpi":
        results.update(await fpi(factory))
    elif section == "candidates":
        results.update(await candidates(factory))
    elif section == "candidates2":
        results.update(await candidates2(factory))
    elif section == "verify":
        results.update(await verify(factory))
    results["loadavg_end"] = os.getloadavg()
    await truncate(factory)
    await engine.dispose()
    out = os.path.join(os.path.dirname(__file__), f"wal_results_{label}_{section}.json")
    with open(out, "w") as f:
        json.dump(results, f, indent=1, default=str)
    print(f"wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
