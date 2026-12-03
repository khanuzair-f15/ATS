"""Q15: calibrate the injected latency — direct vs proxied round trips.

Measures sequential SELECT 1 pings (one round trip each) through the direct
connection and the proxy, and reports the actual added latency per exchange.
Uses restricted search-reader credentials only.
"""
from __future__ import annotations

import asyncio
import json
import os
import time

import asyncpg

DSN_DIRECT = os.environ["Q15_DSN_DIRECT"]
DSN_PROXY = os.environ["Q15_DSN_PROXY"]


async def ping_times(dsn: str, n: int) -> tuple[list[float], float]:
    conn = await asyncpg.connect(dsn, timeout=10)
    await conn.fetchval("SELECT 1")  # warm (includes auth)
    times = []
    t_total0 = time.perf_counter()
    for _ in range(n):
        t0 = time.perf_counter()
        await conn.fetchval("SELECT 1")
        times.append((time.perf_counter() - t0) * 1000)
    total = (time.perf_counter() - t_total0) * 1000
    await conn.close()
    return times, total / n


async def main() -> None:
    n = 30
    direct, direct_avg = await ping_times(DSN_DIRECT, n)
    proxied, proxied_avg = await ping_times(DSN_PROXY, n)
    injected = proxied_avg - direct_avg
    out = {
        "direct_ms": round(direct_avg, 2),
        "proxied_ms": round(proxied_avg, 2),
        "injected_per_exchange_ms": round(injected, 2),
        "target_injected_ms": 20.0,
        "calibration_ok": abs(injected - 20.0) <= 6.0,
        "direct_samples_first5": [round(x, 2) for x in direct[:5]],
        "proxied_samples_first5": [round(x, 2) for x in proxied[:5]],
        "n": n,
    }
    print(json.dumps(out, indent=2))
    json.dump(out, open("q15_rtt_calibration.json", "w"), indent=2)


if __name__ == "__main__":
    asyncio.run(main())
