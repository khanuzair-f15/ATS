"""Benchmark FastAPI app entrypoint.

Wires the existing, explicitly authorized development app factory
(`jobindex.api.app.create_local_search_app`) with a benchmark-only publication
policy override so that jobs on the approved benchmark source are publicly
visible through the deny-by-default policy.

Production code is NOT modified: `default_policy()` remains deny-by-default.
Only this isolated benchmark process overrides the dependency. The production
fail-closed boundary is preserved.

Rate limiting: the development factory would otherwise fall back to the shared
`get_rate_limiter`, which raises `ServiceUnavailableError` until a shared
(production) limiter is approved. For the benchmark we install an explicitly
configured, benchmark-only in-memory limiter with a capacity large enough for
the full measurement protocol, and expose a localhost-only server-side reset
endpoint so the benchmark runner can clear buckets in the *server* process
(resetting a client-process object would not affect the separate uvicorn
process).

Environment (all required):
- JOBINDEX_SEARCH_DATABASE_URL — read-only search database URL
- JOBINDEX_SEARCH_CURSOR_SECRET — cursor signing secret
- JOBINDEX_SEARCH_LIMITER_MODE=local — enables the in-memory dev rate limiter
- JOBINDEX_USER_AGENT — identifiable UA
- JOBINDEX_SEARCH_RATE_LIMIT — benchmark-only requests-per-minute capacity
  (default 100000, sufficient for the full measurement protocol)
"""

from __future__ import annotations

import os
from ipaddress import ip_address
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from jobindex.api.app import create_local_search_app, get_db_probe
from jobindex.api.rate_limit import InMemoryRateLimiter, get_rate_limiter
from jobindex.api.search_routes import default_policy
from jobindex.db.publication_policy import PublicationPolicy
from jobindex.db.search_session import check_search_database
from jobindex.db.url_security import (
    SourceUrlPolicy,
    register_url_policy,
)
from scripts.benchmark.config import APPROVED_BENCHMARK_SOURCES, BENCHMARK_SOURCE_KEYS

# Benchmark-only rate-limit capacity (requests per 60s window), explicitly
# configured to be sufficient for the full measurement protocol (17 workloads
# x concurrency 1 and 8 x warm-up + measured requests). Production fail-closed
# behaviour in `jobindex.api.rate_limit.get_rate_limiter` is untouched.
BENCHMARK_RATE_LIMIT = int(os.environ.get("JOBINDEX_SEARCH_RATE_LIMIT", "100000"))


def create_benchmark_app() -> FastAPI:
    """Create the benchmark API app with the approved publication policy override
    and a benchmark-only rate limiter."""
    app: FastAPI = create_local_search_app()

    # Readiness must probe the restricted search DB used by the public endpoints,
    # not the unrelated operational DB used by the default app factory.
    app.dependency_overrides[get_db_probe] = lambda: check_search_database

    # High-capacity benchmark-only limiter, shared within this server process.
    benchmark_limiter = InMemoryRateLimiter(limit=BENCHMARK_RATE_LIMIT, window_seconds=60)

    # Override the publication policy dependency so the benchmark source is
    # approved for publication within this isolated process only.
    app.dependency_overrides[default_policy] = (
        lambda: PublicationPolicy(approved_source_keys=BENCHMARK_SOURCE_KEYS)
    )

    # Override the rate-limiter dependency with the benchmark-only capacity.
    # This replaces `get_local_rate_limiter` (which returns the 60/min
    # DEFAULT_LIMITER) so the full measurement protocol is not throttled.
    app.dependency_overrides[get_rate_limiter] = lambda: benchmark_limiter

    @app.post("/__benchmark/reset-rate-limiter")
    async def reset_rate_limiter(request: Request) -> Any:
        """Benchmark-only: reset the in-process rate-limit bucket for the client.

        Runs in the *server* process, so it actually affects the limiter used to
        enforce requests. Localhost-only; reserved for benchmark mode.
        """
        client_host = request.client.host if request.client else "anonymous"
        try:
            loopback = ip_address(client_host).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            return JSONResponse(status_code=403, content={"detail": "loopback only"})
        key = f"search:{client_host}"
        benchmark_limiter.reset(key)
        return JSONResponse(status_code=200, content={"reset": key, "limit": BENCHMARK_RATE_LIMIT})

    # Register source-specific URL policies for every approved benchmark source.
    # Production policy registration remains untouched.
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


app = create_benchmark_app()
