"""Gate 5 R1-R5 limiter DB tests (JI-PROMPT-2026-12-08-01).

Route-aware provisioning against disposable PostgreSQL: a public
request is never admitted under an API domain, the Jobvite daily
quota binds only the API route, self-hosted engines derive no
platform domain, and the pending conditional caps provision as
declared. Real commits; rate_* tables truncated around each test.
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

JAZZ_FEED = "https://app.jazz.co/feeds/acme.xml"
JAZZ_API = "https://api.resumatorapi.com/v1/jobs"
JV_PUBLIC = "https://jobs.jobvite.com/acme/jobs"
JV_API = "https://api.jobvite.com/api/v2/job"


@pytest.fixture
async def gate5_env(db_engine):  # db_engine ensures marker/availability gating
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


async def _row(factory, key: str) -> dict | None:
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT * FROM rate_domain WHERE domain_key = :k"), {"k": key}
            )
        ).mappings().first()
    return dict(row) if row is not None else None


def _limiter(factory, platform_key: str) -> PgRateLimiter:
    return PgRateLimiter(factory, source_id=str(uuid.uuid4()), platform_key=platform_key)


@pytest.mark.asyncio
async def test_jazzhr_public_admission_never_touches_api_domain(gate5_env) -> None:
    limiter = _limiter(gate5_env, "jazzhr")
    async with limiter.acquire(JAZZ_FEED, deadline=time.monotonic() + 5) as permit:
        assert "platform:jazzhr" in permit.domain_keys
        assert "platform:jazzhr:api" not in permit.domain_keys
    platform = await _row(gate5_env, "platform:jazzhr")
    assert platform is not None and float(platform["rate_rps"]) == 0.5
    assert await _row(gate5_env, "platform:jazzhr:api") is None
    source = await _row(gate5_env, f"source:{limiter.source_id}")
    assert source is not None and float(source["poll_interval_s"]) == 86400.0


@pytest.mark.asyncio
async def test_jazzhr_api_admission_uses_api_domain_only(gate5_env) -> None:
    limiter = _limiter(gate5_env, "jazzhr")
    async with limiter.acquire(JAZZ_API, deadline=time.monotonic() + 5) as permit:
        assert "platform:jazzhr:api" in permit.domain_keys
        assert "platform:jazzhr" not in permit.domain_keys
    api = await _row(gate5_env, "platform:jazzhr:api")
    assert api is not None and float(api["rate_rps"]) == 4.0
    assert await _row(gate5_env, "platform:jazzhr") is None


@pytest.mark.asyncio
async def test_jobvite_quota_binds_api_route_only(gate5_env) -> None:
    api_limiter = _limiter(gate5_env, "jobvite")
    async with api_limiter.acquire(JV_API, deadline=time.monotonic() + 5):
        pass
    api = await _row(gate5_env, "platform:jobvite:api")
    assert api is not None and int(api["daily_quota"]) == 500
    # Exhaust today's API quota; the public route must stay admissible.
    async with gate5_env() as session:
        await session.execute(
            text(
                "UPDATE rate_domain SET quota_used = 500, "
                "quota_day = (clock_timestamp() AT TIME ZONE 'UTC')::date "
                "WHERE domain_key = 'platform:jobvite:api'"
            )
        )
        await session.commit()
    with pytest.raises(DeadlineExceeded):
        async with api_limiter.acquire(JV_API, deadline=time.monotonic() + 0.5):
            pass
    public_limiter = _limiter(gate5_env, "jobvite")
    async with public_limiter.acquire(JV_PUBLIC, deadline=time.monotonic() + 5) as permit:
        assert "platform:jobvite" in permit.domain_keys
    public = await _row(gate5_env, "platform:jobvite")
    assert public is not None and public["daily_quota"] is None
    assert float(public["rate_rps"]) == 0.5


@pytest.mark.asyncio
async def test_self_hosted_provisions_no_platform_domain(gate5_env) -> None:
    for platform in ("talenetic", "exenzo", "jobmount"):
        limiter = _limiter(gate5_env, platform)
        async with limiter.acquire(
            "https://boards.example.com/jobs", deadline=time.monotonic() + 15
        ) as permit:
            assert not any(k.startswith("platform:") for k in permit.domain_keys)
        assert await _row(gate5_env, f"platform:{platform}") is None
    host = await _row(gate5_env, "host:boards.example.com")
    assert host is not None
    # Talenetic ran last-writer-wins on the shared example host only if
    # its caps differ; assert the crawl-delay floor via its own host:
    limiter = _limiter(gate5_env, "talenetic")
    async with limiter.acquire(
        "https://talenetic-board.example.com/jobs", deadline=time.monotonic() + 15
    ):
        pass
    thost = await _row(gate5_env, "host:talenetic-board.example.com")
    assert thost is not None
    assert float(thost["min_spacing_s"]) == 10.0
    assert float(thost["rate_rps"]) == 0.1


@pytest.mark.asyncio
async def test_pending_caps_provision_as_declared(gate5_env) -> None:
    cases = [
        ("icims", "https://careers-acme.icims.com/jobs", "daily_quota", 10000),
        ("taleo", "https://acme.taleo.net/careersection", "daily_quota", 25000),
        ("sapsuccessfactors", "https://careers.acme.example.com/jobs", "rate_rps", 25.0 / 60.0),
        ("freshteam", "https://acme.freshteam.com/jobs", "rate_rps", 10.0 / 60.0),
    ]
    for platform, url, field, expected in cases:
        limiter = _limiter(gate5_env, platform)
        async with limiter.acquire(url, deadline=time.monotonic() + 15):
            pass
        row = await _row(gate5_env, f"platform:{platform}")
        assert row is not None, platform
        assert float(row[field]) == pytest.approx(float(expected)), platform
    limiter = _limiter(gate5_env, "teamtailor")
    async with limiter.acquire(
        "https://acme.teamtailor.com/jobs", deadline=time.monotonic() + 5
    ):
        pass
    source = await _row(gate5_env, f"source:{limiter.source_id}")
    assert source is not None and float(source["poll_interval_s"]) == 28800.0


@pytest.mark.asyncio
async def test_public_429_does_not_cool_api_domain(gate5_env) -> None:
    limiter = _limiter(gate5_env, "jazzhr")
    async with limiter.acquire(JAZZ_API, deadline=time.monotonic() + 5):
        pass
    await limiter.note_rate_limited(JAZZ_FEED, 30.0)
    api = await _row(gate5_env, "platform:jazzhr:api")
    assert api is not None and api["cooldown_until"] is None
    # Public domain was never provisioned by the API admission; the
    # cooldown UPDATE touches no row there (documented behaviour:
    # cooldowns apply to provisioned domains).
    async with limiter.acquire(JAZZ_FEED, deadline=time.monotonic() + 5):
        pass
    await limiter.note_rate_limited(JAZZ_FEED, 30.0)
    public = await _row(gate5_env, "platform:jazzhr")
    assert public is not None and public["cooldown_until"] is not None
    api = await _row(gate5_env, "platform:jazzhr:api")
    assert api is not None and api["cooldown_until"] is None
