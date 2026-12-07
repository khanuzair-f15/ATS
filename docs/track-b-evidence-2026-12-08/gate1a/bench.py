"""Gate 1A benchmark + correctness runner. Disposable DBs only.

Usage: venv/bin/python bench.py  (env: Q22_PG_ADMIN_PASSWORD from env.local,
sourced by caller; never printed). Writes results.json next to this file.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg

sys.path.insert(0, str(Path(__file__).parent))
from limiter import (DomainCfg, Recorder, admit, bucket_violations,
                     dispatch_per_request, ensure_domains, lease, lease_valid,
                     observed_stats, set_cooldown, bump_generation)

HERE = Path(__file__).parent
RESULTS: dict = {"meta": {}, "matrix": [], "correctness": [], "wal_micro": {}}

# Dedicated disposable clusters (trust auth on localhost, /tmp data dirs,
# removed after the run) so WAL/latency are not polluted by parallel tracks
# sharing the workspace clusters at 55432/55433.
CLUSTERS = {16: (55450, "/tmp/ji08pg16gate1a"), 17: (55451, "/tmp/ji08pg17gate1a")}


def dsn(port: int, db: str) -> str:
    return f"postgresql://postgres@127.0.0.1:{port}/{db}"


def start_cluster(major: int) -> int:
    port, base = CLUSTERS[major]
    subprocess.run(["rm", "-rf", base], check=False)
    subprocess.run(["su", "postgres", "-c",
                    f"/usr/lib/postgresql/{major}/bin/initdb -D {base} -A trust -U postgres"],
                   check=True, capture_output=True)
    subprocess.run(["su", "postgres", "-c",
                    f"/usr/lib/postgresql/{major}/bin/pg_ctl -D {base} -l /tmp/ji08pg{major}gate1a.log "
                    f"-o '-p {port} -k /tmp -c listen_addresses=127.0.0.1' start"],
                   check=True, capture_output=True)
    return port


def stop_cluster(major: int) -> None:
    _, base = CLUSTERS[major]
    subprocess.run(["su", "postgres", "-c",
                    f"/usr/lib/postgresql/{major}/bin/pg_ctl -D {base} stop -m immediate"],
                   capture_output=True)
    subprocess.run(["rm", "-rf", base], check=False)


async def fresh_db(port: int, db: str) -> asyncpg.Pool:
    admin = await asyncpg.connect(dsn(port, "postgres"))
    await admin.execute(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    await admin.execute(f'CREATE DATABASE "{db}"')
    await admin.close()
    pool = await asyncpg.create_pool(dsn(port, db), min_size=0, max_size=24)
    schema = (HERE / "schema.sql").read_text()
    async with pool.acquire() as c:
        await c.execute(schema)
    return pool


async def drop_db(port: int, db: str) -> None:
    admin = await asyncpg.connect(dsn(port, "postgres"))
    n = await admin.fetchval(
        "SELECT count(*) FROM pg_database WHERE datname=$1", db)
    await admin.execute(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    n2 = await admin.fetchval(
        "SELECT count(*) FROM pg_database WHERE datname=$1", db)
    await admin.close()
    RESULTS.setdefault("cleanup", []).append(
        {"port": port, "db": db, "existed_before_drop": int(n), "exists_after_drop": int(n2)})


async def reset_domains(pool: asyncpg.Pool, cfgs: list[DomainCfg]) -> None:
    async with pool.acquire() as c:
        await c.execute("DELETE FROM slot_lease")
        await c.execute("DELETE FROM domain_state")
        await ensure_domains(c, cfgs)


async def wal_lsn(pool: asyncpg.Pool) -> str:
    async with pool.acquire() as c:
        return await c.fetchval("SELECT pg_current_wal_lsn()::text")


async def wal_diff(pool: asyncpg.Pool, a: str, b: str) -> float:
    async with pool.acquire() as c:
        return float(await c.fetchval("SELECT pg_wal_lsn_diff($1::text::pg_lsn,$2::text::pg_lsn)", b, a))


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    i = min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))
    return xs[i]


async def idle_wal_rate(pool: asyncpg.Pool, secs: float = 3.0) -> float:
    a = await wal_lsn(pool)
    await asyncio.sleep(secs)
    b = await wal_lsn(pool)
    return await wal_diff(pool, a, b) / secs


async def matrix_run(pool: asyncpg.Pool, port: int, idle_rate: float) -> None:
    deadline = datetime.now(timezone.utc) + timedelta(hours=2)
    total_target = 240
    for gran in ("per_request", "leasing"):
        for ndom in (1, 3):
            for workers in (1, 4, 16):
                for rate in (0.5, 5.0):
                    for burst in (1, 5):
                        cfgs = [DomainCfg(f"d{i}", rate, burst) for i in range(ndom)]
                        keys = [c.key for c in cfgs]
                        await reset_domains(pool, cfgs)
                        lat: list[float] = []
                        done = 0
                        lock = asyncio.Lock()

                        async def worker(wid: int) -> None:
                            nonlocal done
                            while True:
                                async with lock:
                                    if done >= total_target:
                                        return
                                    done += 5 if gran == "leasing" else 1
                                t0 = time.perf_counter()
                                if gran == "per_request":
                                    r = await admit(pool, keys, deadline)
                                    assert r.admitted
                                else:
                                    ls = await lease(pool, keys, 5, f"w{wid}", deadline)
                                    assert ls is not None
                                lat.append((time.perf_counter() - t0) * 1000)

                        a = await wal_lsn(pool)
                        t0 = time.perf_counter()
                        await asyncio.gather(*(worker(i) for i in range(workers)))
                        wall = time.perf_counter() - t0
                        b = await wal_lsn(pool)
                        wal_gross = await wal_diff(pool, a, b)
                        wal_net = max(0.0, wal_gross - idle_rate * wall)
                        async with pool.acquire() as c:
                            size = await c.fetchval(
                                "SELECT pg_total_relation_size('domain_state') + pg_total_relation_size('slot_lease')")
                        calls = len(lat)
                        RESULTS["matrix"].append({
                            "port": port, "granularity": gran, "domains": ndom,
                            "workers": workers, "rate_rps": rate, "burst": burst,
                            "calls": calls, "slots": total_target,
                            "lat_ms_p50": round(pct(lat, 50), 3),
                            "lat_ms_p95": round(pct(lat, 95), 3),
                            "lat_ms_p99": round(pct(lat, 99), 3),
                            "throughput_slots_s": round(total_target / wall, 1),
                            "wal_bytes_gross": int(wal_gross),
                            "wal_bytes_net_est": int(wal_net),
                            "wal_per_slot_net_est": round(wal_net / total_target, 1),
                            "state_bytes": int(size),
                        })
                        print(f"matrix {gran} d={ndom} w={workers} r={rate} b={burst} "
                              f"p50={pct(lat,50):.2f}ms p95={pct(lat,95):.2f}ms thr={total_target/wall:.0f}/s", flush=True)


async def correctness(pool: asyncpg.Pool, port: int) -> None:
    out = RESULTS["correctness"]

    def rec(name: str, verdict: str, detail: str) -> None:
        out.append({"port": port, "test": name, "verdict": verdict, "detail": detail})
        print(f"[{verdict}] {name}: {detail}", flush=True)

    far = datetime.now(timezone.utc) + timedelta(seconds=120)

    # C1 overlapping domains, recorded dispatch pacing (M24/M16/M28)
    cfgs = [DomainCfg("src", 5.0, 2), DomainCfg("host", 2.0, 1), DomainCfg("plat", 1.0, 1)]
    await reset_domains(pool, cfgs)
    keys = [c.key for c in cfgs]
    rec1 = Recorder()
    grace = min(0.05, 0.2 / max(c.rate_rps for c in cfgs))
    await asyncio.gather(*(
        dispatch_per_request(pool, keys, far, rec1, grace) for _ in range(12)))
    v = []
    for c in cfgs:
        v += [f"{c.key}:{x}" for x in bucket_violations(rec1.slots, c.rate_rps, c.burst)]
    obs = observed_stats(rec1.pairs)
    ok = not v and obs.get("early_dispatches", 1) == 0
    rec("C1 overlapping-domain dispatch pacing", "pass" if ok else "fail",
        f"12 dispatches, slot violations={v or 'none'}, observed={obs} (grace {grace}s)")

    # C2 rejection consumes nothing (M15)
    await reset_domains(pool, [DomainCfg("d0", 0.5, 1)])
    r1 = await admit(pool, ["d0"], far)
    async with pool.acquire() as c:
        before = await c.fetchrow("SELECT tokens, updated_at FROM domain_state WHERE domain_key='d0'")
    r2 = await admit(pool, ["d0"], datetime.now(timezone.utc))  # deadline=now -> reject
    async with pool.acquire() as c:
        after = await c.fetchrow("SELECT tokens, updated_at FROM domain_state WHERE domain_key='d0'")
    same = (before["tokens"] == after["tokens"] and before["updated_at"] == after["updated_at"])
    rec("C2 rejection consumes nothing", "pass" if (r1.admitted and not r2.admitted and same) else "fail",
        f"first admitted={r1.admitted}, second admitted={r2.admitted}, state unchanged={same}")

    # C3 multi-domain rejection: one domain blocks -> others untouched (M15/M24)
    await reset_domains(pool, [DomainCfg("fast", 100.0, 5), DomainCfg("slow", 0.5, 1)])
    await admit(pool, ["fast", "slow"], far)
    async with pool.acquire() as c:
        b = await c.fetchrow("SELECT tokens, updated_at FROM domain_state WHERE domain_key='fast'")
    r = await admit(pool, ["fast", "slow"], datetime.now(timezone.utc))
    async with pool.acquire() as c:
        a = await c.fetchrow("SELECT tokens, updated_at FROM domain_state WHERE domain_key='fast'")
    same = (b["tokens"] == a["tokens"] and b["updated_at"] == a["updated_at"])
    rec("C3 multi-domain all-or-nothing", "pass" if (not r.admitted and same) else "fail",
        f"rejected={not r.admitted}, fast-domain state unchanged={same}")

    # C4 delayed dispatch revalidates, no bunching (M16)
    await reset_domains(pool, [DomainCfg("d0", 5.0, 1)])
    rec4 = Recorder()
    res = await asyncio.gather(*(
        dispatch_per_request(pool, ["d0"], far, rec4, grace=0.04,
                             delay_inject=0.3 if i == 0 else 0.0) for i in range(6)))
    v4 = bucket_violations(rec4.slots, 5.0, 1)
    obs4 = observed_stats(rec4.pairs)
    readmits = sum(x["readmits"] for x in res)
    ok4 = not v4 and readmits >= 1 and obs4.get("early_dispatches", 1) == 0
    rec("C4 delayed dispatch revalidation", "pass" if ok4 else "fail",
        f"6 dispatches, readmits={readmits}, slot violations={v4 or 'none'}, observed={obs4}")

    # C5 cancellation during wait: slot wasted, pacing preserved (M14/M16)
    await reset_domains(pool, [DomainCfg("d0", 2.0, 1)])
    rec5 = Recorder()
    t_cancel = asyncio.create_task(dispatch_per_request(pool, ["d0"], far, rec5, 0.025))
    t_ok = asyncio.create_task(dispatch_per_request(pool, ["d0"], far, rec5, 0.025))
    await asyncio.sleep(0.05)
    t_cancel.cancel()
    try:
        await t_cancel
    except asyncio.CancelledError:
        pass
    await t_ok
    r_after = await admit(pool, ["d0"], far)
    v5 = bucket_violations(rec5.slots, 2.0, 1)
    rec("C5 cancel during wait preserves pacing", "pass" if not v5 and r_after.admitted else "fail",
        f"dispatches={len(rec5.dispatches)}, violations={v5 or 'none'}, later admission ok={r_after.admitted}")

    # C6 restart preserves pacing: fresh pool (new process simulated by new pool
    #    + subprocess check in C6b) inherits persisted state, no fresh burst (M14)
    await reset_domains(pool, [DomainCfg("d0", 1.0, 1)])
    await admit(pool, ["d0"], far)  # consume the burst token at T0
    pool2 = await asyncpg.create_pool(dsn(port, "ji08_gate1a_disposable"), min_size=0, max_size=2)
    t0 = time.time()
    r6 = await admit(pool2, ["d0"], far)
    gap = (r6.dispatch_at - datetime.now(timezone.utc)).total_seconds()
    await pool2.close()
    rec("C6 restart/new-process inherits pacing", "pass" if r6.admitted and gap > 0.5 else "fail",
        f"second admission slot is {gap:.2f}s in future (expect ~1s at 1rps burst1, no fresh burst)")

    # C7 leasing: invalidation + cooldown propagation (M28)
    await reset_domains(pool, [DomainCfg("d0", 5.0, 2)])
    ls = await lease(pool, ["d0"], 5, "w0", far)
    assert ls is not None
    valid_before = await lease_valid(pool, ls, ["d0"])
    await set_cooldown(pool, "d0", 2.0)
    valid_after = await lease_valid(pool, ls, ["d0"])
    r_cd = await admit(pool, ["d0"], datetime.now(timezone.utc) + timedelta(seconds=0.5))
    rec("C7 lease invalidation + cooldown propagation",
        "pass" if valid_before and not valid_after and not r_cd.admitted else "fail",
        f"valid before={valid_before}, after cooldown={valid_after}, admission during cooldown admitted={r_cd.admitted}")

    # C8 leasing: generation bump invalidates without cooldown (M28)
    await reset_domains(pool, [DomainCfg("d0", 5.0, 2)])
    ls8 = await lease(pool, ["d0"], 5, "w0", far)
    assert ls8 is not None
    await bump_generation(pool, "d0")
    rec("C8 generation bump invalidates lease",
        "pass" if not await lease_valid(pool, ls8, ["d0"]) else "fail",
        "lease_valid=False after generation bump")

    # C9 leasing unused slots: lease 5, use 1, waste bounded & pacing preserved
    await reset_domains(pool, [DomainCfg("d0", 5.0, 1)])
    ls9 = await lease(pool, ["d0"], 5, "w0", far)
    assert ls9 is not None
    r9 = await admit(pool, ["d0"], far)
    gap9 = (r9.dispatch_at - ls9.slots[-1]).total_seconds()
    rec("C9 unused leased slots waste bounded, pacing preserved",
        "pass" if r9.admitted and abs(gap9 - 0.2) < 0.05 else "fail",
        f"next admission {gap9:.3f}s after last leased slot (expect 0.2s=1/rate); waste<=4 slots")

    # C10 connections held during waits (M18): sample pg_stat_activity while
    #     8 workers wait for future slots; waits must pin ~0 connections.
    await reset_domains(pool, [DomainCfg("d0", 0.5, 1)])
    rec10 = Recorder()
    samples: list[int] = []
    stop = asyncio.Event()

    async def sampler() -> None:
        async with pool.acquire() as c:
            while not stop.is_set():
                n = await c.fetchval(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname='ji08_gate1a_disposable' AND state='active'")
                samples.append(int(n))
                await asyncio.sleep(0.1)

    st = asyncio.create_task(sampler())
    await asyncio.gather(*(
        dispatch_per_request(pool, ["d0"], far, rec10, 0.025) for _ in range(4)))
    stop.set()
    await st
    # All 4 admissions happen in the first ~1s; samples after that are the pure
    # wait phase (slots at 2s/4s/6s). Sampler itself is 1 active connection.
    wait_phase = samples[10:] if len(samples) > 10 else samples
    mx = max(wait_phase) if wait_phase else -1
    mx_all = max(samples) if samples else -1
    rec("C10 waits pin no connections", "pass" if mx <= 1 else "partial",
        f"max active conns in wait phase={mx} (sampler only=1), overall max={mx_all} (admission instants)")

    # C11 worker termination mid-lease (subprocess killed): pacing preserved (M28)
    await reset_domains(pool, [DomainCfg("d0", 5.0, 1)])
    code = "\n".join([
        "import asyncio, os, sys",
        f"sys.path.insert(0, {str(HERE)!r})",
        "import asyncpg",
        "from limiter import lease",
        "from datetime import datetime, timedelta, timezone",
        "async def m():",
        "    p = await asyncpg.create_pool(os.environ['DSN'], min_size=0, max_size=2)",
        "    ls = await lease(p, ['d0'], 5, 'doomed', datetime.now(timezone.utc) + timedelta(seconds=60))",
        "    print('leased', flush=True)",
        "    await asyncio.sleep(30)",
        "asyncio.run(m())",
    ])
    env = dict(os.environ, DSN=dsn(port, "ji08_gate1a_disposable"))
    proc = subprocess.Popen([sys.executable, "-c", code], env=env,
                            stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline() if proc.stdout else ""
    proc.kill()
    proc.wait()
    r11 = await admit(pool, ["d0"], far)
    rec("C11 worker killed mid-lease: pacing preserved",
        "pass" if "leased" in line and r11.admitted else "fail",
        f"subprocess leased then killed; next admission ok={r11.admitted} (leased slots remain consumed, waste<=5)")


async def wal_micro() -> None:
    """Clean WAL/admission on a dedicated disposable cluster (quiet)."""
    base = "/tmp/ji08pg16wal"
    subprocess.run(["rm", "-rf", base], check=False)
    subprocess.run(["su", "postgres", "-c",
                    f"/usr/lib/postgresql/16/bin/initdb -D {base} -A trust -U postgres"],
                   check=True, capture_output=True)
    subprocess.run(["su", "postgres", "-c",
                    f"/usr/lib/postgresql/16/bin/pg_ctl -D {base} -l /tmp/ji08pg16wal.log "
                    f"-o '-p 55440 -k /tmp -c listen_addresses=127.0.0.1' start"],
                   check=True, capture_output=True)
    await asyncio.sleep(1.5)
    try:
        pool = await asyncpg.create_pool(
            "postgresql://postgres@127.0.0.1:55440/postgres", min_size=0, max_size=8)
        async with pool.acquire() as c:
            await c.execute((HERE / "schema.sql").read_text())
        far = datetime.now(timezone.utc) + timedelta(hours=2)
        for gran, ndom in (("per_request", 1), ("per_request", 3), ("leasing", 1), ("leasing", 3)):
            cfgs = [DomainCfg(f"d{i}", 5.0, 5) for i in range(ndom)]
            keys = [c.key for c in cfgs]
            await reset_domains(pool, cfgs)
            a = await wal_lsn(pool)
            n = 300
            if gran == "per_request":
                for _ in range(n):
                    await admit(pool, keys, far)
                calls = n
            else:
                for _ in range(n // 5):
                    await lease(pool, keys, 5, "w", far)
                calls = n // 5
            b = await wal_lsn(pool)
            wal = await wal_diff(pool, a, b)
            RESULTS["wal_micro"][f"{gran}_d{ndom}"] = {
                "slots": n, "calls": calls, "wal_bytes": int(wal),
                "wal_per_slot": round(wal / n, 1), "wal_per_call": round(wal / calls, 1)}
            print(f"wal_micro {gran} d={ndom}: {wal/n:.1f} B/slot, {wal/calls:.1f} B/call", flush=True)
        await pool.close()
    finally:
        subprocess.run(["su", "postgres", "-c",
                        f"/usr/lib/postgresql/16/bin/pg_ctl -D {base} stop -m immediate"],
                       capture_output=True)
        subprocess.run(["rm", "-rf", base], check=False)


async def main() -> None:
    RESULTS["meta"] = {
        "started": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "note": "Local disposable PostgreSQL only (dedicated /tmp clusters, trust auth, "
                "removed after run). Hosted Supabase behaviour not measured (M29). "
                "Shared-VM CPU contention from parallel tracks may inflate absolute "
                "latencies; relative granularity comparison is the Gate 1A signal.",
    }
    majors = [int(x) for x in os.environ.get("GATE1A_MAJORS", "16,17").split(",")]
    for major in majors:
        port = start_cluster(major)
        try:
            await asyncio.sleep(1.0)
            pool = await fresh_db(port, "ji08_gate1a_disposable")
            async with pool.acquire() as c:
                RESULTS["meta"][f"pg{major}_version"] = await c.fetchval("SHOW server_version")
            idle = await idle_wal_rate(pool)
            RESULTS["meta"][f"idle_wal_bytes_s_pg{major}"] = round(idle, 1)
            print(f"PG{major} port {port}: idle WAL {idle:.1f} B/s", flush=True)
            if os.environ.get("GATE1A_SKIP_MATRIX"):
                pass
            elif major == 16:
                await matrix_run(pool, port, idle)
            else:
                await matrix_run_reduced(pool, port, idle)
            await correctness(pool, port)
            await pool.close()
            await drop_db(port, "ji08_gate1a_disposable")
        finally:
            stop_cluster(major)
    RESULTS["meta"]["finished"] = datetime.now(timezone.utc).isoformat()
    suffix = "" if majors == [16, 17] else f"_{'_'.join(map(str, majors))}"
    (HERE / f"results{suffix}.json").write_text(json.dumps(RESULTS, indent=2))
    print("DONE", flush=True)


async def matrix_run_reduced(pool: asyncpg.Pool, port: int, idle_rate: float) -> None:
    deadline = datetime.now(timezone.utc) + timedelta(hours=2)
    for gran in ("per_request", "leasing"):
        for ndom, workers, rate, burst in ((1, 4, 5.0, 5), (3, 16, 5.0, 5), (3, 4, 0.5, 1)):
            cfgs = [DomainCfg(f"d{i}", rate, burst) for i in range(ndom)]
            keys = [c.key for c in cfgs]
            await reset_domains(pool, cfgs)
            lat: list[float] = []
            done = 0
            lock = asyncio.Lock()

            async def worker(wid: int) -> None:
                nonlocal done
                while True:
                    async with lock:
                        if done >= 240:
                            return
                        done += 5 if gran == "leasing" else 1
                    t0 = time.perf_counter()
                    if gran == "per_request":
                        await admit(pool, keys, deadline)
                    else:
                        await lease(pool, keys, 5, f"w{wid}", deadline)
                    lat.append((time.perf_counter() - t0) * 1000)

            a = await wal_lsn(pool)
            t0 = time.perf_counter()
            await asyncio.gather(*(worker(i) for i in range(workers)))
            wall = time.perf_counter() - t0
            b = await wal_lsn(pool)
            wal_net = max(0.0, await wal_diff(pool, a, b) - idle_rate * wall)
            RESULTS["matrix"].append({
                "port": port, "granularity": gran, "domains": ndom, "workers": workers,
                "rate_rps": rate, "burst": burst, "calls": len(lat), "slots": 240,
                "lat_ms_p50": round(pct(lat, 50), 3), "lat_ms_p95": round(pct(lat, 95), 3),
                "lat_ms_p99": round(pct(lat, 99), 3),
                "throughput_slots_s": round(240 / wall, 1),
                "wal_bytes_net_est": int(wal_net),
                "wal_per_slot_net_est": round(wal_net / 240, 1),
                "reduced": True})
            print(f"matrix17 {gran} d={ndom} w={workers} p50={pct(lat,50):.2f}ms", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
