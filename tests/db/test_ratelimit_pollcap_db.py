"""Poll-cap semantics (B60, JI-PROMPT-2026-12-08-01).

Poll caps govern poll-initiation events (a fresh listing run's
first request), never the pagination/detail requests of a run
already under way, staged continuations, or enrichment detail
fetches. Pre-B60 the poll floor anchored on next_slot_at — which
every admission re-stamps — so page 2 of a listing waited the
full poll interval (900 s personio; 86,400 s jazzhr/hirebridge;
28,800 s teamtailor). These tests prove the corrected semantics
per poll-capped platform against disposable PostgreSQL.
"""

from __future__ import annotations

import time
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import PgRateLimiter
from jobindex.connectors.context import DeadlineExceeded
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

# platform -> (listing url, poll interval s)
POLL_PLATFORMS = {
    "personio": ("https://acme.personio.de/jobs", 900.0),
    "hirebridge": ("https://acme.hirebridge.com/jobs", 86400.0),
    "jazzhr": ("https://app.jazz.co/feeds/acme.xml", 86400.0),
    "teamtailor": ("https://acme.teamtailor.com/jobs", 28800.0),
}


@pytest.fixture
async def pollcap_env(db_engine):  # db_engine ensures marker/availability gating
    engine = create_async_engine(
        get_settings().database_url,
        pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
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


async def _source_row(factory, source_id: str) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT * FROM rate_domain WHERE domain_key = :k"),
                {"k": f"source:{source_id}"},
            )
        ).mappings().first()
    assert row is not None
    return dict(row)


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", sorted(POLL_PLATFORMS))
async def test_poll_cap_governs_initiation_not_pagination(pollcap_env, platform) -> None:
    url, poll_s = POLL_PLATFORMS[platform]
    source_id = str(uuid.uuid4())
    limiter = PgRateLimiter(pollcap_env, source_id=source_id, platform_key=platform)

    # Poll initiation: page 1 of a fresh listing run.
    limiter.mark_poll_initiation()
    async with limiter.acquire(url, deadline=time.monotonic() + 30) as permit:
        page1_at = permit.dispatch_at
    row = await _source_row(pollcap_env, source_id)
    assert float(row["poll_interval_s"]) == poll_s
    assert row["last_poll_at"] == page1_at

    # Pagination + detail within the same run: governed by the
    # rate domains only (~2 s token spacing at 0.5 rps), never by
    # the poll interval.
    async with limiter.acquire(f"{url}?page=2", deadline=time.monotonic() + 30) as permit:
        page2_at = permit.dispatch_at
    async with limiter.acquire(f"{url}/detail/123", deadline=time.monotonic() + 30) as permit:
        detail_at = permit.dispatch_at
    assert (page2_at - page1_at).total_seconds() <= 10.0
    assert (detail_at - page1_at).total_seconds() <= 10.0
    row = await _source_row(pollcap_env, source_id)
    assert row["last_poll_at"] == page1_at  # requests never stamp the anchor

    # A staged continuation (new limiter instance, no mark) inside
    # the poll interval is not blocked either.
    continuation = PgRateLimiter(pollcap_env, source_id=source_id, platform_key=platform)
    async with continuation.acquire(f"{url}?page=3", deadline=time.monotonic() + 30):
        pass

    # A second poll initiation inside the interval defers.
    limiter.mark_poll_initiation()
    with pytest.raises(DeadlineExceeded):
        async with limiter.acquire(url, deadline=time.monotonic() + 5):
            pass
    row = await _source_row(pollcap_env, source_id)
    assert row["last_poll_at"] == page1_at  # rejected poll consumed nothing

    # Once the interval has elapsed, a new poll initiates and stamps.
    async with pollcap_env() as session:
        await session.execute(
            text(
                "UPDATE rate_domain SET last_poll_at = "
                "clock_timestamp() - make_interval(secs => :age) "
                "WHERE domain_key = :k"
            ),
            {"age": poll_s + 60.0, "k": f"source:{source_id}"},
        )
        await session.commit()
    limiter.mark_poll_initiation()
    async with limiter.acquire(url, deadline=time.monotonic() + 30) as permit:
        page1b_at = permit.dispatch_at
    row = await _source_row(pollcap_env, source_id)
    assert row["last_poll_at"] == page1b_at > page1_at


@pytest.mark.asyncio
async def test_unmarked_requests_never_stamp_poll_anchor(pollcap_env) -> None:
    """Enrichment-style detail fetches (never marked) neither wait
    on nor stamp the poll anchor."""
    url, _ = POLL_PLATFORMS["personio"]
    source_id = str(uuid.uuid4())
    limiter = PgRateLimiter(pollcap_env, source_id=source_id, platform_key="personio")
    async with limiter.acquire(f"{url}/detail/1", deadline=time.monotonic() + 30):
        pass
    async with limiter.acquire(f"{url}/detail/2", deadline=time.monotonic() + 30):
        pass
    row = await _source_row(pollcap_env, source_id)
    assert row["last_poll_at"] is None
    # And the first real poll still initiates immediately.
    limiter.mark_poll_initiation()
    async with limiter.acquire(url, deadline=time.monotonic() + 30):
        pass
    row = await _source_row(pollcap_env, source_id)
    assert row["last_poll_at"] is not None
