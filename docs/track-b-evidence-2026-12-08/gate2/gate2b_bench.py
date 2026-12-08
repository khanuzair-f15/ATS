"""Gate 2B validation bench (JI-PROMPT-2026-12-08-01).

Disposable local PostgreSQL only; hosted NOT measured (M29).
Measures, with full accounting (not only successful dispatches):
  1. admission latency p50/p95 at 1 and 4 workers/domain (3 domains)
  2. WAL bytes per admission (1 and 3 domains) via pg_current_wal_lsn
  3. strict-spacing observed inter-dispatch gaps (1 s spacing domain)
  4. limiter storage at beta and 8,000-10,000-tenant domain
     cardinalities (tenant-specific hosts, indexes, pruning, bloat)
     vs the retained 1 MiB target; jobs displaced at Track E marginal
     costs (3,400.0 B/job as-generated, 2,725.7 maintained)
  5. connection consumption during waits (pg_stat_activity sampling)
  6. search-role privilege denial on rate_* tables

Usage: JOBINDEX_DATABASE_URL=... python gate2b_bench.py <label>
Writes gate2b_results_<label>.json next to this script.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
import uuid

sys.path.insert(0, os.environ.get("WORKTREE_SRC", ""))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import DomainConfig, PgRateLimiter

URL = "https://api.example.com/jobs"
MIB = 1024 * 1024


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


async def wal_lsn(factory) -> int:
    async with factory() as s:
        return int((await s.execute(text("SELECT pg_current_wal_lsn()::text"))).scalar_one().split("/")[1], 16) + (
            int((await s.execute(text("SELECT pg_current_wal_lsn()::text"))).scalar_one().split("/")[0], 16) << 32
        )


async def truncate(factory) -> None:
    async with factory() as s:
        await s.execute(text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
        await s.commit()


class BenchLimiter(PgRateLimiter):
    def __init__(self, factory, configs, **kw):
        kw.setdefault("source_id", str(uuid.uuid4()))
        kw.setdefault("platform_key", "benchplat")
        super().__init__(factory, **kw)
        self._cfgs = configs

    def _configs_for(self, url):
        return self._cfgs


async def admission_latency(factory, workers: int, per_worker: int) -> dict:
    await truncate(factory)
    configs = [
        DomainConfig("source:s1", "source", rate_rps=50.0, burst=5),
        DomainConfig("host:api.example.com", "host", rate_rps=50.0, burst=5),
        DomainConfig("platform:benchplat", "platform", rate_rps=50.0, burst=5),
    ]
    lat: list[float] = []
    admit_lat: list[float] = []

    class TimedLimiter(BenchLimiter):
        async def _admit_once(self, keys, waiter_id, remaining_s):
            t0 = time.monotonic()
            out = await super()._admit_once(keys, waiter_id, remaining_s)
            admit_lat.append((time.monotonic() - t0) * 1000)
            return out

    async def worker() -> None:
        limiter = TimedLimiter(factory, configs, source_id=str(uuid.uuid4()))
        for _ in range(per_worker):
            t0 = time.monotonic()
            async with limiter.acquire(URL, deadline=time.monotonic() + 30):
                lat.append((time.monotonic() - t0) * 1000)

    lsn0 = await wal_lsn(factory)
    await asyncio.gather(*[worker() for _ in range(workers)])
    lsn1 = await wal_lsn(factory)
    n = workers * per_worker
    return {
        "workers": workers, "admissions": n,
        "admission_txn_ms_p50": round(pct(admit_lat, 0.5), 2),
        "admission_txn_ms_p95": round(pct(admit_lat, 0.95), 2),
        "acquire_to_dispatch_ms_p50_incl_pacing_wait": round(pct(lat, 0.5), 2),
        "acquire_to_dispatch_ms_p95_incl_pacing_wait": round(pct(lat, 0.95), 2),
        "wal_bytes_per_full_lifecycle": round((lsn1 - lsn0) / n, 1),
    }


async def wal_single_domain(factory, n: int = 200) -> dict:
    await truncate(factory)
    limiter = BenchLimiter(factory, [DomainConfig("host:api.example.com", "host", rate_rps=1000.0, burst=1000)])
    lsn0 = await wal_lsn(factory)
    for _ in range(n):
        async with limiter.acquire(URL, deadline=time.monotonic() + 30):
            pass
    lsn1 = await wal_lsn(factory)
    return {"admissions": n, "wal_bytes_per_admission": round((lsn1 - lsn0) / n, 1),
            "stats": vars(limiter.stats)}


async def wal_admission_only(factory, n: int = 200) -> dict:
    """WAL of the admission transaction alone (Gate 1A bound basis):
    admit + cancel without dispatch/revalidation/finish writes."""
    await truncate(factory)
    configs = [
        DomainConfig("source:s1", "source", rate_rps=1000.0, burst=1000),
        DomainConfig("host:api.example.com", "host", rate_rps=1000.0, burst=1000),
        DomainConfig("platform:benchplat", "platform", rate_rps=1000.0, burst=1000),
    ]
    limiter = BenchLimiter(factory, configs)
    await limiter.ensure_domains(configs)
    keys = sorted(c.key for c in configs)
    lsn0 = await wal_lsn(factory)
    for _ in range(n):
        permit = await limiter._admit(keys, time.monotonic() + 30)
        await limiter._finish(permit, dispatched=False)
    lsn1 = await wal_lsn(factory)
    return {"admissions": n, "wal_bytes_per_admission_plus_cancel": round((lsn1 - lsn0) / n, 1)}


async def strict_spacing(factory, count: int = 12) -> dict:
    await truncate(factory)
    limiter = BenchLimiter(
        factory, [DomainConfig("host:api.example.com", "host", rate_rps=1.0, burst=1, min_spacing_s=1.0)]
    )
    dispatches: list[float] = []
    slots: list[float] = []
    for _ in range(count):
        async with limiter.acquire(URL, deadline=time.monotonic() + 60) as permit:
            slots.append(permit.dispatch_at.timestamp())
            dispatches.append(time.time())
    gaps = [b - a for a, b in zip(dispatches, dispatches[1:])]
    slot_gaps = [b - a for a, b in zip(sorted(slots), sorted(slots)[1:])]
    return {
        "dispatches": count,
        "min_observed_gap_s": round(min(gaps), 4),
        "min_slot_gap_s": round(min(slot_gaps), 4),
        "early_dispatches": sum(1 for s, d in zip(sorted(slots), sorted(dispatches)) if d < s - 0.005),
    }


async def wait_connections(factory) -> dict:
    await truncate(factory)
    limiter = BenchLimiter(factory, [DomainConfig("host:api.example.com", "host", rate_rps=0.5, burst=1)])
    async with limiter.acquire(URL):
        pass
    samples: list[int] = []

    async def sampler() -> None:
        for _ in range(10):
            async with factory() as s:
                n = (await s.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND state = 'active' AND pid <> pg_backend_pid() AND query LIKE '%rate_%'"
                ))).scalar_one()
            samples.append(int(n))
            await asyncio.sleep(0.15)

    async def waiter() -> None:
        async with limiter.acquire(URL, deadline=time.monotonic() + 10):
            pass

    await asyncio.gather(waiter(), sampler())
    return {"max_active_limiter_conns_during_wait": max(samples) if samples else None, "samples": samples}


async def storage(factory, tenants: int, label: str) -> dict:
    await truncate(factory)
    async with factory() as s:
        # Domains: per-tenant source + tenant-specific host (self-hosted
        # worst case), 78 platforms, 10 shared.
        await s.execute(text(
            """
            INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at)
            SELECT 'source:' || g, 'source', 0.5, 1, 1, now() FROM generate_series(1, :n) g
            """
        ), {"n": tenants})
        await s.execute(text(
            """
            INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at)
            SELECT 'host:tenant' || g || '.example.com', 'host', 0.5, 1, 1, now() FROM generate_series(1, :n) g
            """
        ), {"n": tenants})
        await s.execute(text(
            """
            INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at)
            SELECT 'platform:p' || g, 'platform', 0.5, 1, 1, now() FROM generate_series(1, 78) g
            """
        ))
        await s.execute(text(
            """
            INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at)
            SELECT 'shared:s' || g, 'shared', 0.5, 1, 1, now() FROM generate_series(1, 10) g
            """
        ))
        # Fairness counters live on source domain rows (no extra rows).
        await s.execute(text(
            "UPDATE rate_domain SET admissions_total = 10, last_admitted_at = now() WHERE kind = 'source'"
        ))
        # Reservations: 600 s retention at ~17k/hour aggregate (10k tenants) -> ~2.8k rows.
        res_n = max(500, round(tenants * 0.28))
        await s.execute(text(
            """
            INSERT INTO rate_reservation (id, source_id, fencing_token, domain_keys, dispatch_at, expires_at, state, dispatched_at)
            SELECT gen_random_uuid(), md5('src' || (1 + (g % :n)))::uuid, gen_random_uuid(),
                   ARRAY['source:' || (1 + (g % :n)), 'host:tenant' || (1 + (g % :n)) || '.example.com', 'platform:p' || (1 + (g % 78))],
                   now(), now(), 'completed', now()
            FROM generate_series(1, :r) g
            """
        ), {"n": tenants, "r": res_n})
        await s.commit()
        # Churn: admission-style updates to measure bloat.
        await s.execute(text(
            "UPDATE rate_domain SET tokens = tokens - 0.001, updated_at = now() WHERE kind IN ('source','host')"
        ))
        await s.commit()
    sizes = {}
    async with factory() as s:
        for t in ("rate_domain", "rate_reservation", "rate_waiter"):
            sizes[t] = int((await s.execute(text(f"SELECT pg_total_relation_size('{t}')"))).scalar_one())
    total = sum(sizes.values())
    async with ENGINE.execution_options(isolation_level="AUTOCOMMIT").connect() as ac:
        await ac.execute(text("VACUUM rate_domain"))
        await ac.execute(text("VACUUM rate_reservation"))
    sizes_vac = {}
    async with factory() as s:
        for t in ("rate_domain", "rate_reservation", "rate_waiter"):
            sizes_vac[t] = int((await s.execute(text(f"SELECT pg_total_relation_size('{t}')"))).scalar_one())
    total_vac = sum(sizes_vac.values())
    return {
        "label": label, "tenants": tenants,
        "domains": 2 * tenants + 88, "reservation_rows": res_n,
        "bytes_before_vacuum": total, "mib_before_vacuum": round(total / MIB, 3),
        "bytes_after_vacuum": total_vac, "mib_after_vacuum": round(total_vac / MIB, 3),
        "per_table_after_vacuum": sizes_vac,
        "jobs_displaced_as_generated_3400B": round(total_vac / 3400.0),
        "jobs_displaced_maintained_2725B": round(total_vac / 2725.7),
        "within_1mib_target": total_vac <= MIB,
    }


async def privileges(factory) -> dict:
    async with factory() as s:
        out = {}
        for role in ("search_reader", "search_limiter"):
            for t in ("rate_domain", "rate_reservation", "rate_waiter"):
                out[f"{role}:{t}"] = bool((await s.execute(text(
                    "SELECT has_table_privilege(:r, :t, 'SELECT')"
                ), {"r": role, "t": t})).scalar_one())
        return out


async def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else "pg16"
    global ENGINE
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"], pool_size=10, max_overflow=10)
    ENGINE = engine
    factory = async_sessionmaker(engine, expire_on_commit=False)
    results: dict = {"label": label, "loadavg_start": os.getloadavg()}
    async with factory() as s:
        results["pg_version"] = (await s.execute(text("SHOW server_version"))).scalar_one()
    results["latency_1w"] = await admission_latency(factory, 1, 100)
    results["latency_4w"] = await admission_latency(factory, 4, 50)
    results["wal_1domain"] = await wal_single_domain(factory)
    results["wal_admission_only_3domain"] = await wal_admission_only(factory)
    results["strict_spacing"] = await strict_spacing(factory)
    results["wait_connections"] = await wait_connections(factory)
    results["storage_beta"] = await storage(factory, 234, "beta-234-domains-equivalent")
    results["storage_8000"] = await storage(factory, 8000, "8000-tenants")
    results["storage_10000"] = await storage(factory, 10000, "10000-tenants")
    results["privileges"] = await privileges(factory)
    results["loadavg_end"] = os.getloadavg()
    await truncate(factory)
    await engine.dispose()
    out = os.path.join(os.path.dirname(__file__), f"gate2b_results_{label}.json")
    with open(out, "w") as f:
        json.dump(results, f, indent=1, default=str)
    print(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    asyncio.run(main())
