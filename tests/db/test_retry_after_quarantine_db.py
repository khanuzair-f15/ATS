"""Retry-After quarantine tests (PERF-2026-12-10-15, B77).

Uzair Decision 3 (2026-12-10): a shared quota domain must never
resume before a valid upstream Retry-After expires. Valid values
beyond the former 86,400 s sanity cap persist in full as a
fail-closed quarantine; malformed values take a bounded default
cooldown and never quarantine. Cross-worker behaviour is verified
with two limiter instances sharing one database, plus a fresh
instance standing in for a restarted worker.

Run against disposable PostgreSQL (16 and 17) migrated through
0046_retry_after_quarantine (merged head 0049_c_epoch_manager).
"""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import (
    QUARANTINE_REASON_RETRY_AFTER,
    PgRateLimiter,
    RateLimitRejected,
    classify_retry_after,
)
from jobindex.connectors.context import parse_retry_after
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

URL = "https://quarantine.example.com/jobs"
HOST_KEY = "host:quarantine.example.com"
BIG = 200_000.0  # > 86,400 threshold, < 30 days


def _factory():
    engine = create_async_engine(
        get_settings().database_url, pool_pre_ping=True,
        pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def limiter_env(db_engine):  # db_engine ensures marker/availability gating
    engine, factory = _factory()
    async with factory() as session:
        await session.execute(
            text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE")
        )
        await session.commit()
    try:
        yield factory
    finally:
        async with factory() as session:
            await session.execute(
                text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE")
            )
            await session.commit()
        await engine.dispose()


async def _domain_row(factory, key: str = HOST_KEY) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT * FROM rate_domain WHERE domain_key = :k"), {"k": key}
            )
        ).mappings().first()
    assert row is not None, key
    return dict(row)


def _remaining_s(row: dict) -> float:
    return (row["cooldown_until"] - datetime.now(UTC)).total_seconds()


async def _set_cooldown(factory, seconds_from_now: float) -> None:
    """Move persisted expiries (simulates time passing to near-expiry).

    All domains of the test URL move together: admission takes the
    max over host+platform, so moving only the host would leave
    the platform quarantine in force.
    """
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE rate_domain SET cooldown_until = "
                "clock_timestamp() + make_interval(secs => :s) "
                "WHERE domain_key IN (:h, 'platform:testplat')"
            ),
            {"s": seconds_from_now, "h": HOST_KEY},
        )
        await session.commit()


def test_classify_retry_after() -> None:
    # Valid values persist in full; >86,400 quarantines; >30 d reviews.
    assert classify_retry_after(900.0) == (900.0, None, False)
    assert classify_retry_after(86_400.0) == (86_400.0, None, False)
    assert classify_retry_after(BIG) == (BIG, QUARANTINE_REASON_RETRY_AFTER, False)
    secs, reason, review = classify_retry_after(40 * 86400.0)
    assert secs == 40 * 86400.0 and reason == QUARANTINE_REASON_RETRY_AFTER and review
    # Malformed/absent: bounded default, never quarantine.
    for bad in (None, 0.0, -30.0, math.inf, math.nan):
        secs, reason, review = classify_retry_after(bad)
        assert secs == 1.0 and reason is None and review is False


def test_parse_retry_after_forms() -> None:
    assert parse_retry_after("120") == 120.0
    assert parse_retry_after("garbage") is None
    assert parse_retry_after("-30") == 0.0  # bounded downstream, no quarantine
    future = datetime.now(UTC) + timedelta(seconds=BIG)
    parsed = parse_retry_after(format_datetime(future))
    assert parsed is not None and BIG - 5 < parsed <= BIG
    past = datetime.now(UTC) - timedelta(hours=1)
    assert parse_retry_after(format_datetime(past)) == 0.0


@pytest.mark.asyncio
async def test_quarantine_persists_full_value_cross_worker(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    w2 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    returned = await w1.note_rate_limited(URL, BIG)
    assert returned == BIG  # caller defers the full Retry-After
    assert w1.stats.quarantines_set == 1
    row = await _domain_row(factory)
    # Full value persisted: NOT truncated at 86,400 (PERF-2026-12-10-15).
    assert 86_400.0 < _remaining_s(row) <= BIG
    assert row["quarantine_reason"] == QUARANTINE_REASON_RETRY_AFTER
    assert row["quarantine_review_required"] is False
    # Platform domain quarantined too (shared composition).
    prow = await _domain_row(factory, "platform:testplat")
    assert prow["quarantine_reason"] == QUARANTINE_REASON_RETRY_AFTER
    # Worker 2 sharing the domain cannot dispatch before expiry.
    await w2.ensure_domains(w2._configs_for(URL))
    with pytest.raises(RateLimitRejected) as excinfo:
        await w2._admit(
            sorted(c.key for c in w2._configs_for(URL)), time.monotonic() + 2.0
        )
    assert (excinfo.value.earliest - datetime.now(UTC)).total_seconds() > 86_400.0
    # Operator-visible status.
    status = {s["domain_key"]: s for s in await w2.domain_status(URL)}
    host = status[HOST_KEY]
    assert host["quarantined"] is True
    assert host["quarantine_reason"] == QUARANTINE_REASON_RETRY_AFTER
    assert host["cooldown_remaining_s"] > 86_400.0


@pytest.mark.asyncio
async def test_quarantine_survives_restart_and_releases_at_expiry(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    await w1.note_rate_limited(URL, BIG)
    # Restart: a brand-new engine/factory + limiter sees the quarantine.
    engine2, factory2 = _factory()
    try:
        w3 = PgRateLimiter(factory2, source_id=str(uuid.uuid4()), platform_key="testplat")
        await w3.ensure_domains(w3._configs_for(URL))
        with pytest.raises(RateLimitRejected):
            await w3._admit(
                sorted(c.key for c in w3._configs_for(URL)), time.monotonic() + 2.0
            )
        # Near expiry: still blocked; at/after expiry: admitted.
        await _set_cooldown(factory, 1.2)
        with pytest.raises(RateLimitRejected):
            await w3._admit(
                sorted(c.key for c in w3._configs_for(URL)), time.monotonic() + 0.3
            )
        async with w3.acquire(URL, deadline=time.monotonic() + 5):
            pass
        # Prune clears the stale quarantine bookkeeping after expiry.
        result = await w3.prune()
        assert result["quarantines_cleared"] >= 1
        row = await _domain_row(factory)
        assert row["quarantine_reason"] is None
        status = {s["domain_key"]: s for s in await w3.domain_status(URL)}
        assert status[HOST_KEY]["quarantined"] is False
    finally:
        await engine2.dispose()


@pytest.mark.asyncio
async def test_quarantine_not_shortened_by_later_cooldown(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    await w1.note_rate_limited(URL, BIG)
    before = _remaining_s(await _domain_row(factory))
    # A later ordinary cooldown must not shorten the quarantine.
    await w1.note_rate_limited(URL, 60.0)
    row = await _domain_row(factory)
    assert _remaining_s(row) >= before - 1.0
    assert row["quarantine_reason"] == QUARANTINE_REASON_RETRY_AFTER
    # After expiry, a fresh ordinary cooldown replaces the fields.
    await _set_cooldown(factory, -1.0)
    await w1.note_rate_limited(URL, 60.0)
    row = await _domain_row(factory)
    assert 0.0 < _remaining_s(row) <= 60.0
    assert row["quarantine_reason"] is None
    assert row["quarantine_review_required"] is False


@pytest.mark.asyncio
async def test_review_flag_beyond_30_days(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    await w1.note_rate_limited(URL, 40 * 86400.0)
    row = await _domain_row(factory)
    assert _remaining_s(row) > 30 * 86400.0  # still fail-closed, not truncated
    assert row["quarantine_review_required"] is True
    status = {s["domain_key"]: s for s in await w1.domain_status(URL)}
    assert status[HOST_KEY]["quarantine_review_required"] is True


@pytest.mark.asyncio
async def test_malformed_never_quarantines(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    for bad in (None, 0.0, -30.0, math.inf, math.nan):
        returned = await w1.note_rate_limited(URL, bad)
        assert returned == 1.0  # bounded default
        row = await _domain_row(factory)
        assert row["quarantine_reason"] is None
        assert row["quarantine_review_required"] is False
        assert _remaining_s(row) <= 1.0
        await _set_cooldown(factory, -1.0)  # reset for the next case
    assert w1.stats.quarantines_set == 0
    # Ordinary long cooldown (900 s) stays an ordinary cooldown.
    await w1.note_rate_limited(URL, 900.0)
    row = await _domain_row(factory)
    assert 850.0 < _remaining_s(row) <= 900.0
    assert row["quarantine_reason"] is None


@pytest.mark.asyncio
async def test_http_date_form_quarantines(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    future = datetime.now(UTC) + timedelta(seconds=BIG)
    parsed = parse_retry_after(format_datetime(future))
    assert parsed is not None
    await w1.note_rate_limited(URL, parsed)
    row = await _domain_row(factory)
    assert _remaining_s(row) > 86_400.0
    assert row["quarantine_reason"] == QUARANTINE_REASON_RETRY_AFTER


@pytest.mark.asyncio
async def test_concurrent_workers_both_blocked(limiter_env) -> None:
    factory = limiter_env
    w1 = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
    await w1.ensure_domains(w1._configs_for(URL))
    await w1.note_rate_limited(URL, BIG)

    async def attempt() -> bool:
        w = PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key="testplat")
        await w.ensure_domains(w._configs_for(URL))
        try:
            await w._admit(
                sorted(c.key for c in w._configs_for(URL)), time.monotonic() + 2.0
            )
            return True
        except RateLimitRejected:
            return False

    results = await asyncio.gather(*(attempt() for _ in range(4)))
    assert results == [False, False, False, False]
