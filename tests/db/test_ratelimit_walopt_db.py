"""WAL-optimization verification (JI-PROMPT-2026-12-08-01 Decision 1).

C1 advisory locks on every domain-mutating path; C2 folded fairness
counter; C3 single-transaction waiter; C4 unlocked poll pre-check
(never authorizes admission); C5 deadline pre-check with locked
confirmation; C6 provisioning SELECT-compare; C10 revalidation retry
floor; Decision 3 full Retry-After persistence; merged B/E lock
order deadlock freedom. Disposable PostgreSQL only; hosted NOT
measured.
"""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import (
    DomainConfig,
    PgRateLimiter,
    RateLimitRejected,
    lock_domains,
)
from jobindex.connectors.context import DeadlineExceeded
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

URL = "https://api.example.com/jobs"


def _factory():
    engine = create_async_engine(
        get_settings().database_url, pool_pre_ping=False,
        pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _reset(factory) -> None:
    async with factory() as session:
        # Disposable DB: clear stray backends from prior tests so the
        # TRUNCATE's AccessExclusiveLock cannot deadlock against them.
        await session.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        ))
        await session.execute(
            text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE")
        )
        await session.commit()


@pytest.fixture
async def walopt_env(db_engine):  # db_engine ensures marker/availability gating
    engine, factory = _factory()
    await _reset(factory)
    try:
        yield factory
    finally:
        await _reset(factory)
        await engine.dispose()


class _TestLimiter(PgRateLimiter):
    def __init__(self, factory, configs: list[DomainConfig], **kwargs):
        kwargs.setdefault("source_id", str(uuid.uuid4()))
        kwargs.setdefault("platform_key", "testplat")
        super().__init__(factory, **kwargs)
        self._test_configs = configs

    def _configs_for(self, url: str) -> list[DomainConfig]:
        return self._test_configs


def _configs(rate: float = 1000.0, burst: int = 1000, source_id: str = "s1"):
    return [
        DomainConfig(f"source:{source_id}", "source", rate_rps=rate, burst=burst),
        DomainConfig("host:api.example.com", "host", rate_rps=rate, burst=burst),
        DomainConfig("platform:testplat", "platform", rate_rps=rate, burst=burst),
    ]


def _limiter(factory, rate: float = 1000.0, burst: int = 1000) -> _TestLimiter:
    sid = str(uuid.uuid4())
    return _TestLimiter(factory, _configs(rate, burst, sid), source_id=sid)


async def _scalar(factory, sql: str, params: dict | None = None):
    async with factory() as session:
        return (await session.execute(text(sql), params or {})).scalar_one()


@pytest.mark.asyncio
async def test_c1_advisory_locks_serialize_all_domain_paths(walopt_env) -> None:
    """Concurrent admission/cooldown/ensure/finish: no deadlock, no
    lost cooldown, spacing state consistent (C1 coverage)."""
    factory = walopt_env
    limiters = [_limiter(factory) for _ in range(4)]

    async def work(lim: _TestLimiter) -> None:
        for _ in range(10):
            async with lim.acquire(URL, deadline=time.monotonic() + 30):
                pass
            await lim.note_rate_limited(URL, 0.05)
            lim._ensured.clear()
            await lim.ensure_domains(lim._test_configs)

    deadlocks_before = await _scalar(
        factory,
        "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()",
    )
    await asyncio.gather(*[work(lim) for lim in limiters])
    dispatches = sum(lim.stats.dispatches for lim in limiters)
    assert dispatches == 40
    rows = await _scalar(factory, "SELECT count(*) FROM rate_reservation")
    assert rows == sum(lim.stats.admissions for lim in limiters)
    deadlocks = await _scalar(
        factory,
        "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()",
    )
    assert deadlocks == deadlocks_before


@pytest.mark.asyncio
async def test_c5_rejection_consumes_nothing_and_writes_no_waiter(walopt_env) -> None:
    factory = walopt_env
    lim = _limiter(factory, rate=0.5, burst=1)
    async with lim.acquire(URL, deadline=time.monotonic() + 5):
        pass  # drain burst
    tokens_before = await _scalar(
        factory,
        "SELECT tokens FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    with pytest.raises(DeadlineExceeded):
        async with lim.acquire(URL, deadline=time.monotonic() + 0.05):
            pass
    assert await _scalar(factory, "SELECT count(*) FROM rate_waiter") == 0
    assert await _scalar(factory, "SELECT count(*) FROM rate_reservation") == 1
    tokens_after = await _scalar(
        factory,
        "SELECT tokens FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    assert tokens_after == tokens_before
    assert lim.stats.rejections == 1


@pytest.mark.asyncio
async def test_c4_precheck_never_authorizes_and_locked_path_decides(walopt_env) -> None:
    """A cooldown landing after the unlocked snapshot must still
    block dispatch: the locked path re-reads authoritatively."""
    factory = walopt_env
    lim = _limiter(factory, rate=5.0, burst=5)
    await lim.ensure_domains(lim._test_configs)
    keys = sorted(c.key for c in lim._test_configs)
    # Queue behind a foreign head waiter so polling engages.
    head_id = uuid.uuid4()
    async with factory() as session:
        await session.execute(
            text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"
            ),
            {"id": head_id, "src": str(uuid.uuid4()), "keys": keys},
        )
        await session.commit()

    async def clear_head_then_cooldown() -> None:
        await asyncio.sleep(0.15)
        async with factory() as session:
            await session.execute(
                text("DELETE FROM rate_waiter WHERE id = :id"), {"id": head_id}
            )
            await session.commit()
        # Cooldown lands while our waiter polls: admission may
        # reserve a slot after the cooldown, but dispatch must not
        # occur before it elapses.
        await lim.note_rate_limited(URL, 0.6)

    task = asyncio.create_task(clear_head_then_cooldown())
    started = time.monotonic()
    async with lim.acquire(URL, deadline=time.monotonic() + 10):
        dispatched_at = time.monotonic()
    await task
    # Dispatch happened only after the 0.6 s cooldown window.
    assert dispatched_at - started >= 0.55
    assert lim.stats.poll_prechecks >= 1
    assert lim.stats.fairness_waits >= 1


@pytest.mark.asyncio
async def test_c4_waiter_pruned_reinserts_and_admits(walopt_env) -> None:
    factory = walopt_env
    lim = _limiter(factory, rate=5.0, burst=5)
    await lim.ensure_domains(lim._test_configs)
    keys = sorted(c.key for c in lim._test_configs)
    head_id = uuid.uuid4()
    async with factory() as session:
        await session.execute(
            text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"
            ),
            {"id": head_id, "src": str(uuid.uuid4()), "keys": keys},
        )
        await session.commit()

    async def prune_mine_then_clear_head() -> None:
        await asyncio.sleep(0.15)
        async with factory() as session:
            # Simulate the 300 s waiter prune removing our row.
            await session.execute(
                text("DELETE FROM rate_waiter WHERE source_id = CAST(:s AS uuid)"),
                {"s": lim.source_id},
            )
            await session.execute(
                text("DELETE FROM rate_waiter WHERE id = :id"), {"id": head_id}
            )
            await session.commit()

    task = asyncio.create_task(prune_mine_then_clear_head())
    async with lim.acquire(URL, deadline=time.monotonic() + 10):
        pass
    await task
    assert lim.stats.admissions == 1
    assert await _scalar(factory, "SELECT count(*) FROM rate_waiter") == 0


@pytest.mark.asyncio
async def test_cancellation_removes_waiter(walopt_env) -> None:
    factory = walopt_env
    lim = _limiter(factory, rate=5.0, burst=5)
    await lim.ensure_domains(lim._test_configs)
    keys = sorted(c.key for c in lim._test_configs)
    async with factory() as session:
        await session.execute(
            text(
                "INSERT INTO rate_waiter (id, source_id, domain_keys) "
                "VALUES (:id, CAST(:src AS uuid), CAST(:keys AS text[]))"
            ),
            {"id": uuid.uuid4(), "src": str(uuid.uuid4()), "keys": keys},
        )
        await session.commit()

    async def blocked() -> None:
        async with lim.acquire(URL, deadline=time.monotonic() + 30):
            pass

    task = asyncio.create_task(blocked())
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    mine = await _scalar(
        factory,
        "SELECT count(*) FROM rate_waiter WHERE source_id = CAST(:s AS uuid)",
        {"s": lim.source_id},
    )
    assert mine == 0
    assert await _scalar(factory, "SELECT count(*) FROM rate_reservation") == 0


@pytest.mark.asyncio
async def test_c6_ensure_steady_state_writes_nothing_config_change_applies(walopt_env) -> None:
    factory = walopt_env
    lim = _limiter(factory)
    await lim.ensure_domains(lim._test_configs)
    gen_before = await _scalar(
        factory,
        "SELECT generation FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    xmin_before = await _scalar(
        factory,
        "SELECT xmin::text FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    lim._ensured.clear()
    await lim.ensure_domains(lim._test_configs)
    gen_after = await _scalar(
        factory,
        "SELECT generation FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    xmin_after = await _scalar(
        factory,
        "SELECT xmin::text FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    assert gen_after == gen_before
    assert xmin_after == xmin_before  # no row rewrite in steady state
    # Config change propagates and bumps generation exactly once.
    changed = [
        DomainConfig(c.key, c.kind, rate_rps=7.0, burst=c.burst)
        if c.key.startswith("host:") else c
        for c in lim._test_configs
    ]
    lim._ensured.clear()
    await lim.ensure_domains(changed)
    row_rate = await _scalar(
        factory,
        "SELECT rate_rps FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    gen_changed = await _scalar(
        factory,
        "SELECT generation FROM rate_domain WHERE domain_key = 'host:api.example.com'",
    )
    assert float(row_rate) == 7.0
    assert gen_changed == gen_before + 1


@pytest.mark.asyncio
async def test_decision3_long_retry_after_blocks_sharing_worker(walopt_env) -> None:
    factory = walopt_env
    lim_a = _limiter(factory)
    lim_b = _limiter(factory)
    async with lim_a.acquire(URL, deadline=time.monotonic() + 5):
        pass
    returned = await lim_a.note_rate_limited(URL, 400.0)
    assert returned == 400.0
    remaining = await _scalar(
        factory,
        "SELECT extract(epoch FROM cooldown_until - clock_timestamp()) "
        "FROM rate_domain WHERE domain_key = 'platform:testplat'",
    )
    assert 350.0 < float(remaining) <= 400.0
    # Worker B shares the platform domain: it cannot dispatch inside
    # the Retry-After window even though the old 300 s cap would
    # have freed the domain earlier.
    with pytest.raises(DeadlineExceeded):
        async with lim_b.acquire(URL, deadline=time.monotonic() + 0.2):
            pass


@pytest.mark.asyncio
async def test_c10_revalidation_retry_floor(walopt_env) -> None:
    factory = walopt_env
    cfgs = [
        DomainConfig("host:api.example.com", "host", rate_rps=1000.0, burst=1000,
                     max_concurrency=1),
    ]
    lim = _TestLimiter(factory, cfgs)
    await lim.ensure_domains(cfgs)
    keys = ["host:api.example.com"]
    p1 = await lim._admit(keys, time.monotonic() + 30)
    assert await lim._revalidate(p1) == "dispatch"  # inflight = 1 (cap full)
    p2 = await lim._admit(keys, time.monotonic() + 30)
    started = time.monotonic()
    verdicts = []
    while time.monotonic() - started < 0.32:
        verdicts.append(await lim._revalidate(p2))
        await asyncio.sleep(0.05)  # C10 floor, as acquire does
    # At the 50 ms floor a 320 ms block costs <= 8 revalidations
    # (the old 5 ms loop would have cost ~60).
    assert all(v == "retry" for v in verdicts)
    assert len(verdicts) <= 8
    await lim._finish(p1, dispatched=True)
    assert await lim._revalidate(p2) == "dispatch"
    await lim._finish(p2, dispatched=True)


@pytest.mark.asyncio
async def test_merged_lock_order_deadlock_free(walopt_env) -> None:
    """Cross-system pattern (Gate C merged order): storage rows ->
    lock_domains -> reservation -> job rows, concurrently. Zero
    deadlocks; every transaction completes."""
    factory = walopt_env
    async with factory() as session:
        await session.execute(text(
            "CREATE TABLE IF NOT EXISTS e_storage_budget_state "
            "(id int PRIMARY KEY, used bigint NOT NULL)"))
        await session.execute(text(
            "CREATE TABLE IF NOT EXISTS e_retention_state "
            "(id int PRIMARY KEY, note text)"))
        await session.execute(text(
            "CREATE TABLE IF NOT EXISTS e_job "
            "(id int PRIMARY KEY, touched bigint NOT NULL DEFAULT 0)"))
        await session.execute(text(
            "INSERT INTO e_storage_budget_state VALUES (1, 0) "
            "ON CONFLICT (id) DO UPDATE SET used = 0"))
        await session.execute(text(
            "INSERT INTO e_retention_state VALUES (1, 'x') "
            "ON CONFLICT (id) DO NOTHING"))
        await session.execute(text(
            "INSERT INTO e_job SELECT g, 0 FROM generate_series(1, 8) g "
            "ON CONFLICT (id) DO UPDATE SET touched = 0"))
        await session.commit()
    deadlocks_before = await _scalar(
        factory,
        "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()",
    )
    lim = _limiter(factory)
    await lim.ensure_domains(lim._test_configs)
    keys = sorted(c.key for c in lim._test_configs)

    async def merged_txn(n: int) -> None:
        async with factory() as session:
            async with session.begin():
                await session.execute(text(
                    "SELECT used FROM e_storage_budget_state WHERE id = 1 FOR UPDATE"))
                await session.execute(text(
                    "SELECT note FROM e_retention_state WHERE id = 1 FOR UPDATE"))
                await lock_domains(session, keys)
                await session.execute(text(
                    "UPDATE rate_domain SET tokens = tokens "
                    "WHERE domain_key = ANY(CAST(:keys AS text[]))"), {"keys": keys})
                await session.execute(text(
                    "INSERT INTO rate_reservation (id, source_id, fencing_token, "
                    "domain_keys, dispatch_at, expires_at, state) VALUES "
                    "(:id, CAST(:src AS uuid), :f, CAST(:keys AS text[]), "
                    "clock_timestamp(), clock_timestamp(), 'completed')"),
                    {"id": uuid.uuid4(), "src": lim.source_id,
                     "f": uuid.uuid4(), "keys": keys})
                await session.execute(text(
                    "UPDATE e_job SET touched = touched + 1 WHERE id = :id"),
                    {"id": (n % 8) + 1})

    lim2 = _limiter(factory, rate=50.0, burst=5)
    lim50 = _limiter(factory, rate=50.0, burst=5)
    await lim50.ensure_domains(lim50._test_configs)
    await lim2.ensure_domains(lim2._test_configs)

    async def limiter_work(limiter: _TestLimiter) -> None:
        for _ in range(15):
            async with limiter.acquire(URL, deadline=time.monotonic() + 30):
                pass

    await asyncio.gather(
        *[merged_txn(i) for i in range(24)],
        limiter_work(lim50), limiter_work(lim2),
    )
    deadlocks_after = await _scalar(
        factory,
        "SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()",
    )
    assert deadlocks_after == deadlocks_before
    assert lim50.stats.dispatches + lim2.stats.dispatches == 30


@pytest.mark.asyncio
async def test_c2_counter_folded_and_exact(walopt_env) -> None:
    factory = walopt_env
    lim = _limiter(factory)
    for _ in range(5):
        async with lim.acquire(URL, deadline=time.monotonic() + 10):
            pass
    total = await _scalar(
        factory,
        "SELECT admissions_total FROM rate_domain WHERE domain_key = :k",
        {"k": f"source:{lim.source_id}"},
    )
    assert int(total) == 5
    last = await _scalar(
        factory,
        "SELECT last_admitted_at IS NOT NULL FROM rate_domain WHERE domain_key = :k",
        {"k": f"source:{lim.source_id}"},
    )
    assert last is True
    # Rejection path must not bump the counter.
    lim2 = _limiter(factory, rate=0.5, burst=1)
    async with lim2.acquire(URL, deadline=time.monotonic() + 5):
        pass  # drain the single burst token (counter -> 1)
    with pytest.raises(RateLimitRejected):
        await lim2._admit_once(
            sorted(c.key for c in lim2._test_configs), uuid.uuid4(), 0.001)
    total2 = await _scalar(
        factory,
        "SELECT admissions_total FROM rate_domain WHERE domain_key = :k",
        {"k": f"source:{lim2.source_id}"},
    )
    assert int(total2) == 1  # rejection did not bump the counter
