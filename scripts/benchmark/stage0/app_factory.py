"""Stage 0 app factory: benchmark wiring with a pluggable limiter.

Reuses the benchmark_app pattern (publication-policy override + URL
policies in this isolated process only; production deny-by-default is
untouched) so each cell can install exactly the limiter it measures:
bypass for search-latency cells, the shared Postgres limiter for the
enforcement and overhead cells.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from jobindex.api.app import create_local_search_app, get_db_probe
from jobindex.api.rate_limit import RateLimiter, RateLimitResult, get_rate_limiter
from jobindex.api.search_routes import default_policy
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.search_session import check_search_database
from jobindex.db.url_security import SourceUrlPolicy, register_url_policy
from scripts.benchmark.config import APPROVED_BENCHMARK_SOURCES, BENCHMARK_SOURCE_KEYS


class BypassLimiter(RateLimiter):
    """Test-configuration limiter bypass (BENCHMARK_PACK §4).

    Admits every request without recording quota. Records the bucket
    keys it sees so cells can prove the single-identity condition.
    """

    def __init__(self) -> None:
        self.keys_seen: set[str] = set()

    async def acquire(self, key: str) -> RateLimitResult:
        self.keys_seen.add(key)
        return RateLimitResult(
            allowed=True, limit=1_000_000_000, remaining=1_000_000_000, reset_seconds=0
        )

    def check(self, key: str) -> RateLimitResult:
        self.keys_seen.add(key)
        return RateLimitResult(
            allowed=True, limit=1_000_000_000, remaining=1_000_000_000, reset_seconds=0
        )

    def record(self, key: str) -> None:
        self.keys_seen.add(key)

    def reset(self, key: str) -> None:
        self.keys_seen.discard(key)


def create_stage0_app(limiter: RateLimiter) -> FastAPI:
    """Benchmark-wired app with `limiter` installed for search routes."""
    app: FastAPI = create_local_search_app()
    app.dependency_overrides[get_db_probe] = lambda: check_search_database
    app.dependency_overrides[default_policy] = (
        lambda: PublicationPolicy(approved_source_keys=BENCHMARK_SOURCE_KEYS)
    )
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    for source in APPROVED_BENCHMARK_SOURCES:
        register_url_policy(
            source.source_key,
            SourceUrlPolicy(
                approved_hosts=frozenset({source.apply_host, source.source_host}),
                board_hosts=frozenset({source.source_host}),
                application_path_prefixes=frozenset({source.apply_path_prefix}),
                require_https=True,
                allow_userinfo=False,
            ),
        )
    return app


def app_client(app: FastAPI) -> Any:
    """httpx AsyncClient over ASGI transport (in-process route exercise)."""
    import httpx

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://stage0.test",
        timeout=30.0,
    )
