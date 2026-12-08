"""Gate 2B WAL-optimization re-measurement (JI-PROMPT-2026-12-08-01 Decision 1).

Measures the optimized limiter (C1-C8+C10) against the approved
bounds on disposable PostgreSQL; hosted NOT measured (M29).
Sections: lifecycle | mixes | cardinality | explain | all
Usage: JOBINDEX_DATABASE_URL=... WORKTREE_SRC=... python wal_opt_bench.py <label> <section>
Writes wal_opt_results_<label>_<section>.json next to this script.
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

from jobindex.cloud.ratelimit import DomainConfig, PgRateLimiter

URL = "https://api.example.com/jobs"
S1_UUID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "s1"))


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
    import re
    assert re.fullmatch(r"[0-9A-F]+/[0-9A-F]+", a) and re.fullmatch(r"[0-9A-F]+/[0-9A-F]+", b)
    if a == b:
        return {}
    try:
        async with factory() as s:
            rows = (await s.execute(text(
                "SELECT resource_manager, record_type, count(*) AS n, "
                "sum(record_length) AS bytes, sum(fpi_length) AS fpi "
                f"FROM pg_get_wal_records_info('{a}'::pg_lsn, '{b}'::pg_lsn) "
                "GROUP BY 1, 2 ORDER BY bytes DESC"
            ))).mappings().all()
    except Exception as exc:  # WAL segment recycled; LSN totals still valid
        return {"breakdown_unavailable": type(exc).__name__}
    return {
        f"{r['resource_manager']}/{r['record_type']}": {
            "n": int(r["n"]), "bytes": int(r["bytes"]), "fpi_bytes": int(r["fpi"] or 0)}
        for r in rows
    }


async def truncate(factory) -> None:
    async with factory() as s:
        await s.execute(text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
        await s.commit()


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


def configs_n(n: int, rate: float = 1000.0, burst: int = 1000, sid: str = S1_UUID):
    base = [
        DomainConfig(f"source:{sid}", "source", rate_rps=rate, burst=burst),
        DomainConfig("host:api.example.com", "host", rate_rps=rate, burst=burst),
        DomainConfig("platform:benchplat", "platform", rate_rps=rate, burst=burst),
        DomainConfig("shared:sh1", "shared", rate_rps=rate, burst=burst),
    ]
    return base[:n]


ENGINE = None


async def normalize(factory) -> None:
    async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
        await ac.execute(text("VACUUM rate_domain, rate_reservation, rate_waiter"))
        await ac.execute(text("CHECKPOINT"))


async def measure(factory, fn, n: int, warmup: int = 20, batches: int = 3) -> dict:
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


async def lifecycle_1w(factory, nd: int = 3, n: int = 200, rate: float = 1000.0,
                       burst: int = 1000) -> dict:
    await truncate(factory)
    cfgs = configs_n(nd, rate=rate, burst=burst)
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


async def lifecycle_workers(factory, w: int = 4, per: int = 50, rate: float = 5.0,
                            burst: int = 5, nd: int = 3,
                            conc: int | None = None) -> dict:
    await truncate(factory)
    stats_all = []
    admit_lat: list[float] = []

    class TimedLimiter(BenchLimiter):
        async def _admit_once(self, keys, waiter_id, remaining_s, **kw):
            t0 = time.monotonic()
            out = await super()._admit_once(keys, waiter_id, remaining_s, **kw)
            admit_lat.append((time.monotonic() - t0) * 1000)
            return out

    async def worker() -> None:
        sid = str(uuid.uuid4())
        cfgs = configs_n(nd, rate=rate, burst=burst, sid=sid)
        if conc is not None:
            cfgs = [
                DomainConfig(c.key, c.kind, rate_rps=c.rate_rps, burst=c.burst,
                             max_concurrency=conc)
                if c.kind in ("platform", "host") else c
                for c in cfgs
            ]
        lim = TimedLimiter(factory, cfgs, source_id=sid)
        stats_all.append(lim.stats)
        for _ in range(per):
            async with lim.acquire(URL, deadline=time.monotonic() + 60):
                pass

    a = await lsn(factory)
    await asyncio.gather(*[worker() for _ in range(w)])
    b = await lsn(factory)
    n = w * per
    agg = {k: sum(getattr(s, k) for s in stats_all) for k in vars(stats_all[0])}
    dispatches = agg["dispatches"]
    return {"workers": w, "rate_rps": rate, "domains": nd,
            "dispatches": dispatches,
            "wal_total": lsn_bytes(a, b),
            "wal_per_dispatch": round(lsn_bytes(a, b) / max(1, dispatches), 1),
            "readmits_per_dispatch": round(agg["readmits"] / max(1, dispatches), 4),
            "admission_txn_ms_p50": round(pct(admit_lat, 0.5), 2),
            "admission_txn_ms_p95": round(pct(admit_lat, 0.95), 2),
            "stats_agg": agg,
            "breakdown": await wal_breakdown(factory, a, b)}


async def lifecycle(factory) -> dict:
    out: dict = {}
    out["lifecycle_3domain_1w"] = await lifecycle_1w(factory, 3)
    out["lifecycle_4domain_1w"] = await lifecycle_1w(factory, 4)
    out["lifecycle_3domain_4w_5rps"] = await lifecycle_workers(factory, 4, 50, 5.0, 5, 3)
    out["lifecycle_4domain_4w_5rps"] = await lifecycle_workers(factory, 4, 50, 5.0, 5, 4)
    # Documented 10-rps case (SmartRecruiters: 10 rps, concurrency 8).
    out["lifecycle_3domain_4w_10rps_conc8"] = await lifecycle_workers(
        factory, 4, 50, 10.0, 10, 3, conc=8)
    out["lifecycle_4domain_4w_10rps_conc8"] = await lifecycle_workers(
        factory, 4, 50, 10.0, 10, 4, conc=8)
    return out


async def mixes(factory) -> dict:
    out: dict = {}
    async with factory() as s:
        for t in ("rate_domain", "rate_reservation", "rate_waiter"):
            await s.execute(text(f"ALTER TABLE {t} SET (autovacuum_enabled = false)"))
        await s.commit()

    # Admission attempt (locked txn, waiter inside).
    await truncate(factory)
    cfgs = configs_n(3)
    lim = BenchLimiter(factory, cfgs)
    lim.prune = lambda: asyncio.sleep(0)  # type: ignore[method-assign]
    await lim.ensure_domains(cfgs)
    keys = sorted(c.key for c in cfgs)

    async def admit_once() -> None:
        await lim._admit_once(keys, uuid.uuid4(), 30.0)
    out["admission_attempt_3domain"] = await measure(factory, admit_once, 100)
    cfgs4 = configs_n(4)
    await truncate(factory)
    lim4 = BenchLimiter(factory, cfgs4)
    lim4.prune = lambda: asyncio.sleep(0)  # type: ignore[method-assign]
    await lim4.ensure_domains(cfgs4)
    keys4 = sorted(c.key for c in cfgs4)

    async def admit_once4() -> None:
        await lim4._admit_once(keys4, uuid.uuid4(), 30.0)
    out["admission_attempt_4domain"] = await measure(factory, admit_once4, 100)

    # Deadline rejection, first attempt (C5: no waiter ever written).
    await truncate(factory)
    cfgs = configs_n(3, rate=0.5, burst=1)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    async with lim.acquire(URL, deadline=time.monotonic() + 5):
        pass
    rej = 0

    async def reject_first() -> None:
        nonlocal rej
        try:
            await lim._admit_once(keys, uuid.uuid4(), 0.05)
        except Exception:
            rej += 1
    out["rejection_first_attempt"] = await measure(factory, reject_first, 100)
    out["rejection_first_attempt"]["rejected"] = rej

    # Deadline rejection after queueing (waiter deleted in-txn).
    await truncate(factory)
    cfgs = configs_n(3, rate=0.5, burst=1)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    async with lim.acquire(URL, deadline=time.monotonic() + 5):
        pass
    rej2 = 0

    async def reject_queued() -> None:
        nonlocal rej2
        wid = uuid.uuid4()
        async with factory() as s:
            await s.execute(text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
                {"id": wid, "src": lim.source_id, "keys": keys})
            await s.commit()
        a = await lsn(factory)
        try:
            await lim._admit_once(keys, wid, 0.05, waiter_queued=True)
        except Exception:
            rej2 += 1
        b = await lsn(factory)
        reject_queued.wal.append(lsn_bytes(a, b))  # type: ignore[attr-defined]
    reject_queued.wal = []  # type: ignore[attr-defined]
    for _ in range(20):
        await reject_queued()
    wal_list = reject_queued.wal  # type: ignore[attr-defined]
    out["rejection_queued"] = {
        "n": len(wal_list), "rejected": rej2,
        "wal_per_call": sorted(wal_list)[len(wal_list) // 2],
        "wal_all": wal_list,
    }

    # Fairness poll (C4 unlocked pre-check).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    head_wid = uuid.uuid4()
    my_wid = uuid.uuid4()
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_waiter (id, source_id, domain_keys) "
            "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
            {"id": head_wid, "src": str(uuid.uuid4()), "keys": keys})
        await s.execute(text(
            "INSERT INTO rate_waiter (id, source_id, domain_keys) "
            "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"),
            {"id": my_wid, "src": lim.source_id, "keys": keys})
        await s.commit()
    verdicts = []

    async def poll() -> None:
        verdicts.append(await lim._precheck(keys, my_wid, 30.0))
    out["fairness_poll_precheck"] = await measure(factory, poll, 100)
    out["fairness_poll_precheck"]["all_wait"] = all(v == "wait" for v in verdicts)

    # Revalidation retry verdict (concurrency cap full).
    await truncate(factory)
    cfgs1 = [DomainConfig("host:api.example.com", "host", rate_rps=1000.0, burst=1000,
                          max_concurrency=1)]
    lim = BenchLimiter(factory, cfgs1)
    await lim.ensure_domains(cfgs1)
    p1 = await lim._admit(["host:api.example.com"], time.monotonic() + 30)
    await lim._revalidate(p1)
    p2 = await lim._admit(["host:api.example.com"], time.monotonic() + 30)
    rverdicts = []

    async def retry_reval() -> None:
        rverdicts.append(await lim._revalidate(p2))
    out["revalidate_retry_verdict"] = await measure(factory, retry_reval, 100)
    out["revalidate_retry_verdict"]["verdicts"] = {
        v: rverdicts.count(v) for v in set(rverdicts)}

    # Provisioning repeat (C6 steady state).
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))

    async def reensure() -> None:
        lim._ensured.clear()
        await lim.ensure_domains(configs_n(3))
    out["provisioning_repeat_3domain"] = await measure(factory, reensure, 100)
    lim4b = BenchLimiter(factory, configs_n(4))
    await lim4b.ensure_domains(configs_n(4))

    async def reensure4() -> None:
        lim4b._ensured.clear()
        await lim4b.ensure_domains(configs_n(4))
    out["provisioning_repeat_4domain"] = await measure(factory, reensure4, 100)

    # Cooldown note.
    await truncate(factory)
    lim = BenchLimiter(factory, configs_n(3))
    await lim.ensure_domains(configs_n(3))
    out["cooldown_note"] = await measure(
        factory, lambda: lim.note_rate_limited(URL, 30.0), 100)

    async with factory() as s:
        for t in ("rate_domain", "rate_reservation", "rate_waiter"):
            await s.execute(text(f"ALTER TABLE {t} RESET (autovacuum_enabled)"))
        await s.commit()
    return out


async def cardinality(factory) -> dict:
    out: dict = {}
    for label, tenants in (("beta_234", 234), ("tenants_8000", 8000),
                           ("tenants_10000", 10000)):
        await truncate(factory)
        # Worst-case tenant-specific hosts: source + host per tenant,
        # 78 platform domains.
        async with factory() as s:
            await s.execute(text(
                "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at) "
                "SELECT 'source:' || gen_random_uuid()::text, 'source', 0.5, 1, 1, clock_timestamp() "
                "FROM generate_series(1, :n)"), {"n": tenants})
            await s.execute(text(
                "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at) "
                "SELECT 'host:t' || g::text || '.example.com', 'host', 0.5, 1, 1, clock_timestamp() "
                "FROM generate_series(1, :n) g"), {"n": tenants})
            await s.execute(text(
                "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at) "
                "SELECT 'platform:p' || g::text, 'platform', 0.5, 1, 1, clock_timestamp() "
                "FROM generate_series(1, 78) g"))
            await s.commit()
        async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
            await ac.execute(text("ANALYZE rate_domain"))
        # Lifecycle on a fresh 3-domain set amid the seeded cardinality.
        cfgs = configs_n(3, rate=1000.0, burst=1000)
        lim = BenchLimiter(factory, cfgs)
        await lim.ensure_domains(cfgs)
        a = await lsn(factory)
        n = 100
        for _ in range(n):
            async with lim.acquire(URL, deadline=time.monotonic() + 30):
                pass
        b = await lsn(factory)
        async with factory() as s:
            sizes = (await s.execute(text(
                "SELECT (SELECT count(*) FROM rate_domain) AS domains, "
                "pg_total_relation_size('rate_domain') AS domain_bytes, "
                "pg_total_relation_size('rate_reservation') AS reservation_bytes"
            ))).mappings().first()
        out[label] = {
            "tenants": tenants,
            "domains": int(sizes["domains"]),
            "rate_domain_bytes": int(sizes["domain_bytes"]),
            "rate_domain_mib": round(int(sizes["domain_bytes"]) / 1048576, 3),
            "wal_per_lifecycle": round(lsn_bytes(a, b) / n, 1),
            "stats": vars(lim.stats),
        }
    return out


async def explain(factory) -> dict:
    out: dict = {}
    await truncate(factory)
    cfgs = configs_n(3)
    lim = BenchLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, "
            "dispatch_at, expires_at, state, created_at) "
            "SELECT gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), "
            "ARRAY['host:api.example.com','platform:benchplat'], "
            "now() + (g || ' seconds')::interval, now() + interval '1 hour', "
            "CASE WHEN g % 3 = 0 THEN 'completed' WHEN g % 3 = 1 THEN 'reserved' "
            "ELSE 'dispatched' END, now() - interval '1 hour' "
            "FROM generate_series(1, 3000) g"))
        await s.execute(text(
            "INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, "
            "dispatch_at, expires_at, state, created_at) "
            "SELECT gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), "
            "ARRAY['host:api.example.com'], now() - interval '2 hours', "
            "now() - interval '2 hours', 'expired', now() - interval '2 hours' "
            "FROM generate_series(1, 2000) g"))
        await s.commit()
    async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
        await ac.execute(text("ANALYZE rate_reservation"))
    queries = {
        "next_slot_overlap": (
            "SELECT min(dispatch_at) FROM rate_reservation "
            "WHERE state IN ('reserved', 'dispatched', 'completed') "
            "AND id <> gen_random_uuid() AND dispatch_at > now() "
            "AND domain_keys && ARRAY['host:api.example.com']"),
        "prune_expire": (
            "UPDATE rate_reservation SET state = 'expired' "
            "WHERE state = 'reserved' AND expires_at < clock_timestamp()"),
        "prune_delete": (
            "DELETE FROM rate_reservation "
            "WHERE state IN ('completed', 'expired', 'cancelled') "
            "AND created_at < clock_timestamp() - interval '600 seconds'"),
        "reservation_by_id": (
            "SELECT state, fencing_token, expires_at FROM rate_reservation "
            "WHERE id = gen_random_uuid()"),
        "head_check": (
            "SELECT w.id FROM rate_waiter w "
            "LEFT JOIN rate_domain d ON d.domain_key = 'source:' || w.source_id::text "
            "WHERE 'host:api.example.com' = ANY(w.domain_keys) "
            "ORDER BY (w.enqueued_at <= clock_timestamp() - make_interval(secs => 30)) DESC, "
            "COALESCE(d.admissions_total, 0) ASC, w.enqueued_at ASC, w.id ASC LIMIT 1"),
    }
    async with factory() as s:
        idx = (await s.execute(text(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE tablename IN ('rate_reservation', 'rate_waiter', 'rate_domain') "
            "ORDER BY tablename, indexname"))).mappings().all()
        out["indexes"] = [dict(r) for r in idx]
        for name, q in queries.items():
            plan = (await s.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {q}"))).scalars().all()
            out[name] = list(plan)
            await s.rollback()
    return out


async def main() -> None:
    global ENGINE
    label, section = sys.argv[1], sys.argv[2]
    url = os.environ["JOBINDEX_DATABASE_URL"]
    ENGINE = create_async_engine(url, pool_size=10, max_overflow=10)
    factory = async_sessionmaker(ENGINE, expire_on_commit=False)
    sections = {"lifecycle": lifecycle, "mixes": mixes,
                "cardinality": cardinality, "explain": explain}
    if section == "all":
        result = {name: await fn(factory) for name, fn in sections.items()}
    else:
        result = await sections[section](factory)
    out_path = os.path.join(os.path.dirname(__file__),
                            f"wal_opt_results_{label}_{section}.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=1, default=str)
    print(f"wrote {out_path}")
    await ENGINE.dispose()


if __name__ == "__main__":
    asyncio.run(main())
