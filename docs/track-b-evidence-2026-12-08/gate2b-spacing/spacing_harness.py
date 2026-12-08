"""Gate 2B strict dispatch-spacing verification (JI-PROMPT-2026-12-08-01).

Records ACTUAL HTTP send/receive timestamps for strict minimum-spacing
domains under adverse conditions. Server-side receive timestamps
(monotonic) are the primary transport evidence; client-side transport
entry timestamps are secondary. Reservation (admission) spacing is
checked separately in the database. Hosted behaviour NOT measured.

Run: JOBINDEX_DATABASE_URL=postgresql+asyncpg://jobindex@127.0.0.1:55446/jobindex_b2s \
     PYTHONPATH=<worktree>/src python spacing_harness.py [scenario ...]
Worker mode (scenario 3 subprocess): python spacing_harness.py worker3 <marker_path>
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

for _v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(_v, None)  # local sink only; no proxy routing
os.environ["no_proxy"] = "127.0.0.1"

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import DomainConfig, PgRateLimiter, StaleWorker, host_of
from jobindex.connectors.base import Tenant
from jobindex.connectors.context import ConnectorConfig, ConnectorContext

DB_URL = os.environ["JOBINDEX_DATABASE_URL"]
SINK1, SINK2 = 18081, 18082
OUT = Path(__file__).parent
SPACING = 1.0

# ---------------------------------------------------------------- sink server

class Sink:
    def __init__(self) -> None:
        self.receives: list[dict] = []  # {mono, wall, port, path}
        self.counters: dict[str, int] = {}

    def reset(self) -> None:
        self.receives.clear()
        self.counters.clear()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
            line = raw.split(b"\r\n")[0].decode("latin1")
            path = line.split(" ")[1] if len(line.split(" ")) > 1 else "/"
            port = writer.get_extra_info("sockname")[1]
            self.receives.append(
                {"mono": time.monotonic(), "wall": time.time(), "port": port, "path": path}
            )
            n = self.counters.get(path, 0)
            self.counters[path] = n + 1
            if path == "/flaky429" and n == 0:
                resp = b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 2\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
            elif path == "/flaky500" and n == 0:
                resp = b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
            elif path == "/redir-same":
                resp = b"HTTP/1.1 302 Found\r\nLocation: /ok\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            elif path == "/redir-other":
                loc = f"http://127.0.0.1:{SINK2}/ok".encode()
                resp = b"HTTP/1.1 302 Found\r\nLocation: " + loc + b"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            else:
                resp = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
            writer.write(resp)
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()


# ------------------------------------------------------------- client recording

class RecordingTransport(httpx.AsyncBaseTransport):
    def __init__(self, sends: list[dict]) -> None:
        self._inner = httpx.AsyncHTTPTransport()
        self._sends = sends

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self._sends.append(
            {"mono": time.monotonic(), "wall": time.time(), "url": str(request.url)}
        )
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


# ------------------------------------------------------------------- limiters

def strict_configs(url: str, source_id: str, spacing: float = SPACING, rate: float = 1.0):
    return [
        DomainConfig(f"source:{source_id}", "source", rate_rps=100.0, burst=10,
                     max_concurrency=4),
        DomainConfig(f"host:{host_of(url)}", "host", rate_rps=rate, burst=1,
                     min_spacing_s=spacing),
        DomainConfig("platform:strictplat", "platform", rate_rps=rate, burst=1,
                     min_spacing_s=spacing),
    ]


class SpacingLimiter(PgRateLimiter):
    """Test limiter: strict host+platform domains; optional fault hooks."""

    def __init__(self, factory, spacing: float = SPACING, rate: float = 1.0, **kw):
        kw.setdefault("source_id", str(uuid.uuid4()))
        kw.setdefault("platform_key", "strictplat")
        super().__init__(factory, **kw)
        self._spacing, self._rate = spacing, rate
        self.revalidate_delay_s = 0.0
        self._delayed = False
        self.marker_path: str | None = None
        self.flip_claim_to: str | None = None

    def _configs_for(self, url: str):
        return strict_configs(url, self.source_id, self._spacing, self._rate)

    async def _revalidate(self, permit):
        if self.marker_path and not self._delayed:
            Path(self.marker_path).write_text("admitted")
        if self.flip_claim_to and not self._delayed:
            async with self._factory() as s:
                await s.execute(
                    text("UPDATE serverless_task_queue SET claim_token = CAST(:t AS uuid) "
                         "WHERE id = :id"),
                    {"t": self.flip_claim_to, "id": self.task_id},
                )
                await s.commit()
        if self.revalidate_delay_s and not self._delayed:
            self._delayed = True
            await asyncio.sleep(self.revalidate_delay_s)
        return await super()._revalidate(permit)


class MarginLimiter(SpacingLimiter):
    """Candidate-fix experiment: enforce spacing + margin at dispatch.

    Implemented by inflating min_spacing_s in the domain configs; the
    admission token rate stays at the nominal rate, so slots remain
    1.0s apart while dispatch marks require spacing+margin from the
    last actual dispatch mark.
    """

    def __init__(self, factory, margin_s: float = 0.03, **kw):
        super().__init__(factory, **kw)
        self._margin = margin_s

    def _configs_for(self, url: str):
        cfgs = strict_configs(url, self.source_id, self._spacing, self._rate)
        return [
            DomainConfig(c.key, c.kind, rate_rps=c.rate_rps, burst=c.burst,
                         max_concurrency=c.max_concurrency,
                         min_spacing_s=(c.min_spacing_s + self._margin)
                         if c.min_spacing_s else None)
            for c in cfgs
        ]

def make_factory():
    engine = create_async_engine(
        DB_URL, pool_pre_ping=False, pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def reset_db(factory) -> None:
    async with factory() as s:
        await s.execute(text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE"))
        await s.commit()


async def reservation_slots(factory) -> list[float]:
    async with factory() as s:
        rows = (await s.execute(text(
            "SELECT dispatch_at FROM rate_reservation "
            "WHERE state IN ('dispatched','completed') ORDER BY dispatch_at"
        ))).scalars().all()
    return [r.timestamp() for r in rows]


def make_ctx(limiter, sends: list[dict], **cfg_kw) -> ConnectorContext:
    cfg = ConnectorConfig(
        platform_key="strictplat",
        tenant=Tenant(tenant_key="t1", entry_url="http://127.0.0.1:18081/ok"),
        source_id=limiter.source_id,
        distributed_limiter=limiter,
        max_attempts=cfg_kw.pop("max_attempts", 3),
        retry_base_wait=cfg_kw.pop("retry_base_wait", 0.2),
        retry_max_wait=cfg_kw.pop("retry_max_wait", 5.0),
        retry_jitter=0.0,
        **cfg_kw,
    )
    ctx = ConnectorContext(cfg)
    ctx.deadline = time.monotonic() + 120
    return ctx


async def open_ctx(ctx: ConnectorContext, sends: list[dict]) -> ConnectorContext:
    await ctx.__aenter__()
    old = ctx._client
    ctx._client = httpx.AsyncClient(
        transport=RecordingTransport(sends),
        headers={"User-Agent": "jobindex-spacing-harness"},
        follow_redirects=False,
        timeout=httpx.Timeout(10.0),
    )
    if old is not None:
        await old.aclose()
    return ctx


# ------------------------------------------------------------------- analysis

def gap_stats(times: list[float], spacing: float) -> dict:
    ts = sorted(times)
    gaps = [round(b - a, 4) for a, b in zip(ts, ts[1:])]
    if not gaps:
        return {"n_sends": len(ts), "gaps": [], "min_gap": None,
                "violations_below_nominal": 0, "violations_below_nominal_minus_5ms": 0}
    gs = sorted(gaps)
    return {
        "n_sends": len(ts),
        "gaps": gaps,
        "min_gap": gs[0],
        "p1_gap": gs[max(0, int(0.01 * len(gs)) - 1)] if len(gs) > 1 else gs[0],
        "p50_gap": gs[len(gs) // 2],
        "violations_below_nominal": sum(1 for g in gaps if g < spacing),
        "violations_below_nominal_minus_5ms": sum(1 for g in gaps if g < spacing - 0.005),
        "nominal_spacing_s": spacing,
    }


def loadavg() -> list[float]:
    return [round(x, 2) for x in os.getloadavg()]


# ------------------------------------------------------------------ scenarios

async def scenario1(factory, sink: Sink) -> dict:
    """Concurrency: 4 workers x 5 requests, strict 1s domain."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    url = f"http://127.0.0.1:{SINK1}/ok"

    async def worker() -> None:
        lim = SpacingLimiter(factory)
        ctx = await open_ctx(make_ctx(lim, sends), sends)
        try:
            for _ in range(5):
                await ctx.get(url)
        finally:
            await ctx.__aexit__(None, None, None)

    await asyncio.gather(*[worker() for _ in range(4)])
    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    return {
        "scenario": "1_concurrency_4w_x5_strict1s",
        "server_receive": gap_stats(recv, SPACING),
        "client_send": gap_stats([s["mono"] for s in sends], SPACING),
        "admission_slots": gap_stats(slots, SPACING),
        "receives": sink.receives, "sends": sends,
    }


async def scenario1b(factory, sink: Sink) -> dict:
    """0.1 rps / 10s strict domain: 2 workers x 2 requests."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    url = f"http://127.0.0.1:{SINK1}/ok"

    async def worker() -> None:
        lim = SpacingLimiter(factory, spacing=10.0, rate=0.1)
        ctx = await open_ctx(make_ctx(lim, sends), sends)
        try:
            for _ in range(2):
                await ctx.get(url)
        finally:
            await ctx.__aexit__(None, None, None)

    await asyncio.gather(*[worker() for _ in range(2)])
    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    return {
        "scenario": "1b_concurrency_2w_x2_strict10s",
        "server_receive": gap_stats(recv, 10.0),
        "client_send": gap_stats([s["mono"] for s in sends], 10.0),
        "admission_slots": gap_stats(slots, 10.0),
        "receives": sink.receives, "sends": sends,
    }


async def scenario2(factory, sink: Sink, delay: float, margin: float = 0.0) -> dict:
    """Delayed dispatch: stall between admission-wait and revalidation."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    url = f"http://127.0.0.1:{SINK1}/ok"
    stats = []

    async def worker() -> None:
        lim = MarginLimiter(factory, margin_s=margin) if margin else SpacingLimiter(factory)
        lim.revalidate_delay_s = delay
        ctx = await open_ctx(make_ctx(lim, sends), sends)
        try:
            for _ in range(3):
                await ctx.get(url)
        finally:
            stats.append(vars(lim.stats))
            await ctx.__aexit__(None, None, None)

    await asyncio.gather(*[worker() for _ in range(3)])
    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    return {
        "scenario": f"2_delayed_dispatch_{delay}s" + (f"_margin{margin}" if margin else ""),
        "server_receive": gap_stats(recv, SPACING),
        "client_send": gap_stats([s["mono"] for s in sends], SPACING),
        "admission_slots": gap_stats(slots, SPACING),
        "limiter_stats": stats,
        "receives": sink.receives, "sends": sends,
    }


async def scenario4(factory, sink: Sink) -> dict:
    """Simultaneous wake-ups: cooldown release with 6 queued workers."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    url = f"http://127.0.0.1:{SINK1}/ok"
    # Prime domains, then impose a 3s shared cooldown.
    lim0 = SpacingLimiter(factory)
    await lim0.ensure_domains(lim0._configs_for(url))
    async with factory() as s:
        await s.execute(text(
            "UPDATE rate_domain SET cooldown_until = clock_timestamp() + interval '3 seconds' "
            "WHERE kind IN ('host','platform')"
        ))
        await s.commit()

    async def worker() -> None:
        lim = SpacingLimiter(factory)
        ctx = await open_ctx(make_ctx(lim, sends), sends)
        try:
            await ctx.get(url)
            await ctx.get(url)
        finally:
            await ctx.__aexit__(None, None, None)

    await asyncio.gather(*[worker() for _ in range(6)])
    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    return {
        "scenario": "4_simultaneous_wakeup_cooldown_release_6w",
        "server_receive": gap_stats(recv, SPACING),
        "client_send": gap_stats([s["mono"] for s in sends], SPACING),
        "admission_slots": gap_stats(slots, SPACING),
        "receives": sink.receives, "sends": sends,
    }


async def scenario5(factory, sink: Sink) -> dict:
    """Claim loss between admission and send; replacement worker follows."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    url = f"http://127.0.0.1:{SINK1}/ok"
    source_id = str(uuid.uuid4())
    token1, token2 = str(uuid.uuid4()), str(uuid.uuid4())
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO source (id, platform_key, tenant_key, entry_url, transport_class, connector) "
            "VALUES (CAST(:id AS uuid), 'adp', :tenant, :url, 'api_json', 'test')"
        ), {"id": source_id, "url": url, "tenant": f"t1-{uuid.uuid4().hex[:8]}"})
        task_id = (await s.execute(text(
            "INSERT INTO serverless_task_queue (source_id, claim_token, state, claimed_by) "
            "VALUES (CAST(:sid AS uuid), CAST(:tok AS uuid), 'running', 'w1') RETURNING id"
        ), {"sid": source_id, "tok": token1})).scalar_one()
        await s.commit()

    # Baseline send (establishes last_dispatch_at).
    lim0 = SpacingLimiter(factory)
    ctx0 = await open_ctx(make_ctx(lim0, sends), sends)
    await ctx0.get(url)
    await ctx0.__aexit__(None, None, None)
    baseline_sends = len(sink.receives)

    # Worker whose claim is revoked after admission, before dispatch.
    lim1 = SpacingLimiter(factory, task_id=int(task_id), claim_token=token1)
    lim1.flip_claim_to = token2
    ctx1 = await open_ctx(make_ctx(lim1, sends), sends)
    stale_raised = False
    try:
        await ctx1.get(url)
    except StaleWorker:
        stale_raised = True
    await ctx1.__aexit__(None, None, None)
    sends_after_stale = len(sink.receives)

    # Replacement worker holding the new claim.
    async with factory() as s:
        claim_row = (await s.execute(text(
            "SELECT state, claim_token::text FROM serverless_task_queue WHERE id = :id"
        ), {"id": int(task_id)})).first()
    print(f"[5 debug] claim row after stale: {claim_row}, token2={token2}, stale_raised={stale_raised}")
    lim2 = SpacingLimiter(factory, task_id=int(task_id), claim_token=token2)
    ctx2 = await open_ctx(make_ctx(lim2, sends), sends)
    await ctx2.get(url)
    await ctx2.__aexit__(None, None, None)

    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    async with factory() as s:
        states = (await s.execute(text(
            "SELECT state, count(*) FROM rate_reservation GROUP BY state"
        ))).all()
    return {
        "scenario": "5_claim_loss",
        "stale_worker_raised": stale_raised,
        "sends_baseline": baseline_sends,
        "sends_after_stale_attempt": sends_after_stale,
        "sends_total": len(sink.receives),
        "server_receive": gap_stats(recv, SPACING),
        "admission_slots": gap_stats(slots, SPACING),
        "reservation_states": {str(k): int(v) for k, v in states},
        "stale_fences": lim1.stats.stale_fences,
        "receives": sink.receives, "sends": sends,
    }


async def scenario6(factory, sink: Sink) -> dict:
    """Retries: 429 (Retry-After 2) and 5xx paths re-enter admission."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    lim = SpacingLimiter(factory)
    ctx = await open_ctx(make_ctx(lim, sends, max_attempts=3), sends)
    # public_read=True is the production connector path: it raises for
    # status inside the request, so the tenacity retry policy engages.
    await ctx.get(f"http://127.0.0.1:{SINK1}/flaky429", public_read=True)
    await ctx.get(f"http://127.0.0.1:{SINK1}/flaky500", public_read=True)
    await ctx.__aexit__(None, None, None)
    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    return {
        "scenario": "6_retry_429_and_5xx",
        "server_receive": gap_stats(recv, SPACING),
        "client_send": gap_stats([s["mono"] for s in sends], SPACING),
        "admission_slots": gap_stats(slots, SPACING),
        "cooldowns_set": lim.stats.cooldowns_set,
        "receives": sink.receives, "sends": sends,
    }


async def scenario7(factory, sink: Sink) -> dict:
    """Redirects: same-host hop and cross-host hop under strict domains."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    lim = SpacingLimiter(factory)
    ctx = await open_ctx(make_ctx(lim, sends), sends)
    # Prior traffic to sink2 so its domain has a recent last_dispatch.
    await ctx.get(f"http://127.0.0.1:{SINK2}/ok")
    await ctx.get(f"http://127.0.0.1:{SINK1}/redir-same")
    await ctx.get(f"http://127.0.0.1:{SINK1}/redir-other")
    await ctx.__aexit__(None, None, None)
    recv1 = [r["mono"] for r in sink.receives if r["port"] == SINK1]
    recv2 = [r["mono"] for r in sink.receives if r["port"] == SINK2]
    slots = await reservation_slots(factory)
    return {
        "scenario": "7_redirects_same_and_cross_host",
        "sink1_receive": gap_stats(recv1, SPACING),
        "sink2_receive": gap_stats(recv2, SPACING),
        "admission_slots_all": gap_stats(slots, SPACING),
        "receives": sink.receives, "sends": sends,
    }


# ------------------------------------------------------- scenario 3 subprocess

async def worker3_main(marker: str) -> None:
    engine, factory = make_factory()
    sends: list[dict] = []
    lim = SpacingLimiter(factory)
    lim.marker_path = marker
    ctx = await open_ctx(make_ctx(lim, sends), sends)
    url = f"http://127.0.0.1:{SINK1}/ok"
    for _ in range(3):
        await ctx.get(url)
    await ctx.__aexit__(None, None, None)
    await engine.dispose()


async def scenario3(factory, sink: Sink) -> dict:
    """Process stall: SIGSTOP a worker after admission for 2.5s."""
    await reset_db(factory); sink.reset()
    sends: list[dict] = []
    url = f"http://127.0.0.1:{SINK1}/ok"
    marker = f"/tmp/ji-b2s-marker-{uuid.uuid4().hex}"
    env = dict(os.environ)
    proc = subprocess.Popen(
        [sys.executable, __file__, "worker3", marker], env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    stop_at = None
    try:
        # Wait for the subprocess to be admitted, then stop it mid-flight.
        for _ in range(200):
            if Path(marker).exists():
                break
            await asyncio.sleep(0.05)
        proc.send_signal(signal.SIGSTOP)
        stop_at = time.monotonic()
        # Meanwhile a peer worker keeps sending against the same domain.
        lim = SpacingLimiter(factory)
        ctx = await open_ctx(make_ctx(lim, sends), sends)
        peer = asyncio.create_task(_peer(ctx, url))
        await asyncio.sleep(2.5)
        proc.send_signal(signal.SIGCONT)
        cont_at = time.monotonic()
        await peer
        await ctx.__aexit__(None, None, None)
        out, _ = await asyncio.to_thread(proc.communicate, timeout=90)
    finally:
        if proc.poll() is None:
            proc.kill()
    recv = [r["mono"] for r in sink.receives]
    slots = await reservation_slots(factory)
    return {
        "scenario": "3_process_stall_sigstop_2.5s",
        "stop_duration_s": round(cont_at - stop_at, 3) if stop_at else None,
        "server_receive": gap_stats(recv, SPACING),
        "admission_slots": gap_stats(slots, SPACING),
        "worker_exit": proc.returncode,
        "receives": sink.receives, "sends": sends,
    }


async def _peer(ctx: ConnectorContext, url: str) -> None:
    for _ in range(3):
        await ctx.get(url)


# ------------------------------------------------------------------------ main

SCENARIOS = {
    "1": scenario1, "1b": scenario1b, "3": scenario3, "4": scenario4,
    "5": scenario5, "6": scenario6, "7": scenario7,
}


async def main(names: list[str]) -> None:
    engine, factory = make_factory()
    sink = Sink()
    servers = [
        await asyncio.start_server(sink.handle, "127.0.0.1", SINK1),
        await asyncio.start_server(sink.handle, "127.0.0.1", SINK2),
    ]
    results = {"loadavg_start": loadavg(), "scenarios": {}}
    try:
        for name in names:
            if name == "2a":
                res = await scenario2(factory, sink, 0.5)
            elif name == "2b":
                res = await scenario2(factory, sink, 2.0)
            elif name == "2m":
                res = await scenario2(factory, sink, 2.0, margin=0.03)
            elif name == "2m2":
                res = await scenario2(factory, sink, 2.0, margin=0.10)
            else:
                res = await SCENARIOS[name](factory, sink)
            res["loadavg_after"] = loadavg()
            results["scenarios"][res["scenario"]] = res
            (OUT / "spacing_results.json").write_text(
                json.dumps(results, indent=1, default=str))
            sr = res.get("server_receive") or res.get("sink1_receive")
            print(f"[{res['scenario']}] sends={sr['n_sends']} min_gap={sr['min_gap']} "
                  f"viol<nom={sr['violations_below_nominal']} viol<nom-5ms={sr['violations_below_nominal_minus_5ms']}")
    finally:
        for s in servers:
            s.close()
        await engine.dispose()
    results["loadavg_end"] = loadavg()
    (OUT / "spacing_results.json").write_text(json.dumps(results, indent=1, default=str))
    print("wrote spacing_results.json")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "worker3":
        asyncio.run(worker3_main(sys.argv[2]))
    else:
        names = sys.argv[1:] or ["1", "1b", "2a", "2b", "3", "4", "5", "6", "7"]
        asyncio.run(main(names))
