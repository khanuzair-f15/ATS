"""Single-request stage timings and replay plans on the disposable smoke database."""

from __future__ import annotations

import asyncio
import json
import os
from collections import defaultdict
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from time import perf_counter
from typing import Any
from unittest.mock import patch

import fastapi.routing
import httpx
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.responses import JSONResponse

from jobindex.api import search_routes
from jobindex.db.search_session import get_search_engine
from scripts.benchmark.benchmark_app import app
from scripts.benchmark.run_benchmark import (
    WL_BROAD_KEYWORD,
    WL_PLATFORM,
    WL_RELEVANCE,
    WL_SELECTIVE_KEYWORD,
    WL_UNFILTERED_NEWEST,
    WorkloadSpec,
    api_path,
)


async def main() -> None:
    engine = get_search_engine()
    url = engine.url
    if (
        os.getenv("JOBINDEX_BENCHMARK_DATABASE") != "disposable"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or url.database != "jobindex_benchmark_disposable_smoke"
        or url.username != "search_reader"
        or url.query
    ):
        raise ValueError("Profiler requires the restricted loopback smoke database")
    async with engine.connect() as db:
        if (await db.exec_driver_sql("SELECT current_user")).scalar_one() != "search_reader":
            raise RuntimeError("Unexpected database role")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://bench"
    ) as c:
        for workload in (
            WL_PLATFORM,
            WL_BROAD_KEYWORD,
            WL_RELEVANCE,
            WL_UNFILTERED_NEWEST,
            WL_SELECTIVE_KEYWORD,
        ):
            await profile(c, engine, workload)


async def profile(c: httpx.AsyncClient, engine: AsyncEngine, workload: WorkloadSpec) -> None:
    stats: defaultdict[str, float] = defaultdict(float)
    statements: list[tuple[str, Any]] = []
    tick = 0.0

    def start(*args: Any) -> None:
        nonlocal tick
        tick = perf_counter()

    def connected(*args: Any) -> None:
        stats["connect_s"] += perf_counter() - tick

    def executed(conn: Any, cursor: Any, sql: str, params: Any, *args: Any) -> None:
        stats["sql_driver_s"] += perf_counter() - tick
        if sql.lstrip().upper().startswith("SELECT"):
            statements.append((sql, params))

    def measure(fn: Callable[..., Awaitable[Any]], key: str) -> Callable[..., Awaitable[Any]]:
        async def measured(*args: Any, **kwargs: Any) -> Any:
            before, sql = perf_counter(), stats["sql_driver_s"]
            result = await fn(*args, **kwargs)
            stats[key] += perf_counter() - before - (stats["sql_driver_s"] - sql)
            return result

        return measured

    render = JSONResponse.render

    def timed_render(response: JSONResponse, content: Any) -> bytes:
        before = perf_counter()
        encoded = render(response, content)
        stats["serialization_s"] += perf_counter() - before
        return encoded

    with ExitStack() as stack:
        for name, listener in (
            ("do_connect", start),
            ("connect", connected),
            ("before_cursor_execute", start),
            ("after_cursor_execute", executed),
        ):
            event.listen(engine.sync_engine, name, listener)
            stack.callback(event.remove, engine.sync_engine, name, listener)
        for fn in ("search_canonical_jobs", "get_occurrences_for_jobs"):
            stack.enter_context(
                patch.object(
                    search_routes,
                    fn,
                    measure(getattr(search_routes, fn), "repository_excluding_sql_s"),
                )
            )
        stack.enter_context(
            patch.object(
                fastapi.routing,
                "serialize_response",
                measure(fastapi.routing.serialize_response, "serialization_s"),
            )
        )
        stack.enter_context(patch.object(JSONResponse, "render", timed_render))
        before = perf_counter()
        response = await c.get(api_path(workload.endpoint), params=workload.build_params(0))
        elapsed = perf_counter() - before
    print(
        json.dumps(
            {
                "workload": workload.name,
                "request_s": elapsed,
                **stats,
                "other_asgi_s": elapsed - sum(stats.values()),
                "status": response.status_code,
                "queries": len(statements),
            }
        )
    )
    response.raise_for_status()
    async with engine.connect() as db:
        await db.exec_driver_sql("SET TRANSACTION READ ONLY")
        for sql, params in statements:
            plan = await db.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)
            print(json.dumps({"workload": workload.name, "sql": sql, "plan": plan.scalars().all()}))


if __name__ == "__main__":
    asyncio.run(main())
