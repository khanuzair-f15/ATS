"""PostgresRateLimiter behavior against a disposable database (Phase G)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from jobindex.api.errors import ServiceUnavailableError
from jobindex.api.rate_limit import PostgresRateLimiter, get_rate_limiter

pytestmark = pytest.mark.db

DDL = """
CREATE TABLE IF NOT EXISTS public.search_rate_limit_bucket (
    key text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    count integer NOT NULL CHECK (count >= 0)
)
"""


@pytest.fixture
async def limiter(db_engine: AsyncEngine):
    async with db_engine.begin() as connection:
        await connection.execute(text(DDL))
        await connection.execute(text("DELETE FROM search_rate_limit_bucket"))
    url = db_engine.url.render_as_string(hide_password=False)
    instance = PostgresRateLimiter(url, limit=3, window_seconds=60)
    yield instance
    await instance.dispose()
    async with db_engine.begin() as connection:
        await connection.execute(text("DELETE FROM search_rate_limit_bucket"))


async def test_acquire_allows_up_to_limit_then_denies(limiter: PostgresRateLimiter) -> None:
    results = [await limiter.acquire("search:test") for _ in range(5)]
    assert [r.allowed for r in results] == [True, True, True, False, False]
    assert results[0].remaining == 2
    assert results[3].retry_after is not None and results[3].retry_after >= 1
    assert results[3].limit == 3


async def test_acquire_is_per_key(limiter: PostgresRateLimiter) -> None:
    for _ in range(3):
        await limiter.acquire("search:a")
    denied = await limiter.acquire("search:a")
    allowed = await limiter.acquire("search:b")
    assert denied.allowed is False
    assert allowed.allowed is True


async def test_acquire_fails_closed_on_backend_error(db_engine: AsyncEngine) -> None:
    broken_url = db_engine.url.set(port=59999).render_as_string(hide_password=False)
    broken = PostgresRateLimiter(broken_url)
    with pytest.raises(ServiceUnavailableError):
        await broken.acquire("search:test")
    await broken.dispose()


def test_get_rate_limiter_fails_closed_without_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        "jobindex.settings.get_search_settings",
        lambda: SimpleNamespace(search_limiter_database_url=None),
    )
    with pytest.raises(ServiceUnavailableError):
        get_rate_limiter()
