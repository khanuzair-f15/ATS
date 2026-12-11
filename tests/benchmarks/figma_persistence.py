"""Explicit PostgreSQL 16 benchmark. See tests/README.md before invoking.

Two passes (PERF-2026-12-07-01/05): a persistence pass with enrichment
explicitly off, and an enrichment pass over a deterministic synthetic
detail transport with the real 15s per-task budget asserted. The
enrichment pass fails CI if enrichment overruns the budget or the
rate limiter paces detail calls faster than the configured 0.5 rps.
"""

import asyncio
import json
import os
import time
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from tools.replay import ReplayTransport

from jobindex.connectors.context import ConnectorConfig, ConnectorContext, DetailCounters
from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board
from jobindex.db import greenhouse_ingestion
from jobindex.db.enums import TenantStatus
from jobindex.db.greenhouse_ingestion import ingest_greenhouse
from jobindex.db.models import FetchRun, Job, JobOccurrence, Source
from jobindex.settings import get_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
TASK_BUDGET_S = 15.0
DISPATCH_BUDGET_S = 20.0
# Calibrated regression bound for persistence of 140 jobs: measured
# 0.78s on disposable PG16 (2026-12-07); 4s leaves CI headroom while
# still catching order-of-magnitude regressions.
PERSIST_BOUND_S = 4.0


class SyntheticDetailTransport(httpx.AsyncBaseTransport):
    """Listing from the recorded fixture; details synthesized offline.

    Detail responses are the fixture row plus a pay range, so pay
    enrichment succeeds deterministically without live requests.
    Records detail-call timestamps for the pacing assertion.
    """

    def __init__(self, listing_body: dict, rows_by_id: dict[str, dict]) -> None:
        self._listing_body = listing_body
        self._rows_by_id = rows_by_id
        self.detail_calls: list[float] = []
        self.detail_http_s = 0.0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        started = perf_counter()
        path = request.url.path
        if path.endswith("/jobs"):
            return httpx.Response(200, json=self._listing_body, request=request)
        job_id = path.rsplit("/", 1)[-1]
        self.detail_calls.append(time.monotonic())
        row = dict(self._rows_by_id[job_id])
        row["pay_input_ranges"] = [
            {
                "min_cents": 10_000_000,
                "max_cents": 15_000_000,
                "currency_type": "USD",
                "pay_period": "year",
            }
        ]
        self.detail_http_s += perf_counter() - started
        return httpx.Response(200, json=row, request=request)


async def _make_source(sessions: async_sessionmaker, tenant) -> UUID:  # type: ignore[type-arg]
    sid = uuid4()
    async with sessions.begin() as session:
        session.add(
            Source(
                id=sid,
                platform_key="greenhouse",
                connector="greenhouse",
                transport_class=GreenhouseConnector.transport,
                tenant_key=tenant.tenant_key,
                entry_url=tenant.entry_url,
                enabled=True,
                tenant_status=TenantStatus.VALIDATED,
            )
        )
    return sid


async def _assert_board_state(
    sessions: async_sessionmaker,  # type: ignore[type-arg]
    sid: UUID,
    tenant,
    expected: dict[str, str],
    run_ids: set[UUID],
    run,
    previous: dict[str, tuple[UUID, UUID]],
) -> dict[str, tuple[UUID, UUID]]:
    async with sessions() as session:
        assert run.id not in run_ids
        run_ids.add(run.id)
        assert (
            set(await session.scalars(select(FetchRun.id).where(FetchRun.source_id == sid)))
            == run_ids
        )
        assert (
            await session.scalar(
                select(func.count()).select_from(Job).where(Job.origin_source_id == sid)
            )
            == 140
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(JobOccurrence)
                .where(JobOccurrence.source_id == sid)
            )
            == 140
        )
        records = (
            await session.execute(
                select(Job, JobOccurrence)
                .join(JobOccurrence, Job.id == JobOccurrence.job_id)
                .where(Job.origin_source_id == sid)
            )
        ).all()
        assert len(records) == 140
        current = {}
        for job, occurrence in records:
            key = occurrence.external_id
            assert job.origin_source_id == occurrence.source_id == sid
            assert job.origin_external_id == key and occurrence.fetch_run_id == run.id
            assert all(
                value and value.strip()
                for value in (
                    job.title,
                    job.company,
                    job.location_raw,
                )
            )
            # Migration 0016 replaced description_html with description_hash (CI-2026-12-07-11).
            assert job.description_hash
            assert occurrence.source_url == f"{tenant.entry_url}/jobs/{key}"
            assert expected[key] in occurrence.apply_urls
            current[key] = (job.id, occurrence.id)
        assert current.keys() == expected.keys()
        assert len({pair[0] for pair in current.values()}) == 140
        if previous:
            assert current == previous
        return current


async def measure(engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tenant = discover_board("https://job-boards.greenhouse.io/figma")
    case = FIXTURES / "greenhouse" / "figma_list"
    headers = json.loads((case / "request.json").read_bytes())["headers"]
    listing_body = json.loads((case / "response.json").read_bytes())["body"]
    rows = listing_body["jobs"]
    expected = {str(row["id"]): row["absolute_url"] for row in rows}
    rows_by_id = {str(row["id"]): row for row in rows}
    assert len(expected) == len(rows) == 140

    timings: dict[str, float] = {}
    real_persist = greenhouse_ingestion.persist_greenhouse_posts
    real_enrich = greenhouse_ingestion._enrich_pay

    async def timed_persist(*args, **kwargs):  # type: ignore[no-untyped-def]
        started = perf_counter()
        try:
            return await real_persist(*args, **kwargs)
        finally:
            timings["persist_s"] = perf_counter() - started

    async def timed_enrich(*args, **kwargs):  # type: ignore[no-untyped-def]
        started = perf_counter()
        try:
            return await real_enrich(*args, **kwargs)
        finally:
            timings["enrichment_s"] = perf_counter() - started

    # ---- Persistence pass: enrichment explicitly off -----------------
    sid = await _make_source(sessions, tenant)
    previous: dict[str, tuple[UUID, UUID]] = {}
    run_ids: set[UUID] = set()
    for label in ("initial", "identical"):
        timings.clear()
        context = ConnectorContext(ConnectorConfig("greenhouse", tenant, str(sid)))
        async with httpx.AsyncClient(
            transport=ReplayTransport(FIXTURES), headers=headers
        ) as client:
            with (
                patch.object(context, "_client", client),
                patch.object(greenhouse_ingestion, "persist_greenhouse_posts", timed_persist),
                patch.object(greenhouse_ingestion, "_enrich_pay", timed_enrich),
            ):
                async with sessions() as session:
                    started = perf_counter()
                    run = await ingest_greenhouse(
                        session, sid, GreenhouseConnector(context), detail_budget=0
                    )
                    before_commit = perf_counter()
                    await session.commit()
                    finished = perf_counter()
        assert run.listing_complete and run.jobs_found == 140
        assert (run.jobs_new, run.jobs_unchanged) == ((140, 0) if label == "initial" else (0, 140))
        assert run.jobs_rejected == run.jobs_updated == run.jobs_stale == run.jobs_closed == 0
        previous = await _assert_board_state(
            sessions, sid, tenant, expected, run_ids, run, previous
        )
        total_s = finished - started
        persist_s = timings.get("persist_s", 0.0)
        assert persist_s <= PERSIST_BOUND_S, f"persistence regression: {persist_s:.2f}s"
        assert total_s <= TASK_BUDGET_S, f"persistence pass over task budget: {total_s:.2f}s"
        print(
            json.dumps(
                {
                    "pass": f"persistence-{label}",
                    "listing_s": (before_commit - started) - persist_s,
                    "enrichment_s": timings.get("enrichment_s", 0.0),
                    "persist_s": persist_s,
                    "commit_s": finished - before_commit,
                    "total_s": total_s,
                    # O1: transaction_s kept as an alias of total_s for
                    # evidence tooling; it spans HTTP + persist + commit.
                    "transaction_s": total_s,
                    "task_budget_s": TASK_BUDGET_S,
                    "dispatch_budget_s": DISPATCH_BUDGET_S,
                    "jobs": len(previous),
                }
            )
        )

    # ---- Enrichment pass: synthetic details, real limiter + deadline -
    # Same source: enrichment adds salary to the persistence-pass jobs,
    # so the initial enrichment run updates exactly the enriched jobs.
    for label in ("initial", "identical"):
        timings.clear()
        counters = DetailCounters()
        transport = SyntheticDetailTransport(listing_body, rows_by_id)
        context = ConnectorContext(ConnectorConfig("greenhouse", tenant, str(sid)))
        async with httpx.AsyncClient(transport=transport, headers=headers) as client:
            with (
                patch.object(context, "_client", client),
                patch.object(greenhouse_ingestion, "persist_greenhouse_posts", timed_persist),
                patch.object(greenhouse_ingestion, "_enrich_pay", timed_enrich),
            ):
                async with sessions() as session:
                    started = perf_counter()
                    run = await ingest_greenhouse(
                        session,
                        sid,
                        GreenhouseConnector(context),
                        deadline=time.monotonic() + TASK_BUDGET_S,
                        counters=counters,
                    )
                    before_commit = perf_counter()
                    await session.commit()
                    finished = perf_counter()
        assert run.listing_complete and run.jobs_found == 140
        if label == "initial":
            assert run.jobs_new == 0
            assert run.jobs_updated == counters.succeeded
            assert run.jobs_unchanged == 140 - counters.succeeded
        else:
            assert (run.jobs_new, run.jobs_unchanged) == (0, 140)
            assert run.jobs_updated == 0
        assert run.jobs_rejected == run.jobs_stale == run.jobs_closed == 0
        previous = await _assert_board_state(
            sessions, sid, tenant, expected, run_ids, run, previous
        )
        total_s = finished - started
        enrichment_s = timings.get("enrichment_s", 0.0)
        # Hard budget gate (PERF-2026-12-07-01/05): the full task,
        # enrichment included, must fit the real per-task budget.
        assert total_s <= TASK_BUDGET_S, f"enrichment pass over task budget: {total_s:.2f}s"
        assert counters.attempted >= 3, counters
        assert counters.succeeded == counters.attempted, counters
        assert counters.failed == 0, counters
        assert counters.deadline_deferred > 0, counters
        assert counters.attempted + counters.deadline_deferred + counters.skipped == 140
        gaps = [
            later - earlier
            for earlier, later in zip(
                transport.detail_calls, transport.detail_calls[1:], strict=False
            )
        ]
        # 0.5 rps pacing: consecutive detail sends are ~2s apart; the
        # pre-fix limiter alternated ~1.8s/~0.4s (PERF-2026-12-07-04).
        assert all(gap >= 1.9 for gap in gaps), gaps
        async with sessions() as session:
            enriched_jobs = await session.scalar(
                select(func.count())
                .select_from(Job)
                .where(Job.origin_source_id == sid, Job.salary_min.is_not(None))
            )
        assert enriched_jobs == counters.succeeded, (enriched_jobs, counters)
        print(
            json.dumps(
                {
                    "pass": f"enrichment-{label}",
                    "listing_s": (before_commit - started)
                    - enrichment_s
                    - timings.get("persist_s", 0.0),
                    "enrichment_s": enrichment_s,
                    "limiter_wait_s": enrichment_s - transport.detail_http_s,
                    "detail_http_s": transport.detail_http_s,
                    "persist_s": timings.get("persist_s", 0.0),
                    "commit_s": finished - before_commit,
                    "total_s": total_s,
                    "transaction_s": total_s,
                    "task_budget_s": TASK_BUDGET_S,
                    "dispatch_budget_s": DISPATCH_BUDGET_S,
                    "detail_attempted": counters.attempted,
                    "detail_succeeded": counters.succeeded,
                    "detail_deadline_deferred": counters.deadline_deferred,
                    "jobs": len(previous),
                }
            )
        )


@pytest.mark.db
async def test_figma_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    admin_url = make_url(os.environ["S3_BENCHMARK_LOCAL_ADMIN_URL"])
    assert admin_url.drivername == "postgresql+asyncpg"
    assert admin_url.host in ("127.0.0.1", "::1") and admin_url.database == "postgres"
    assert not admin_url.query
    # Deterministic pacing: jitter would blur the limiter-gap assertion.
    monkeypatch.setattr(get_settings(), "request_jitter_ms", 0)
    name = "s3bench_" + uuid4().hex
    admin = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as conn:
            version = await conn.scalar(text("SHOW server_version_num"))
            assert int(version) // 10000 == 16
            await conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
            try:
                target = admin_url.set(database=name)
                monkeypatch.setenv(
                    "JOBINDEX_DATABASE_URL", target.render_as_string(hide_password=False)
                )
                get_settings.cache_clear()
                monkeypatch.setattr(get_settings(), "request_jitter_ms", 0)
                # Explicit 0049 target: bare "head" is ambiguous while retired 0018
                # remains a separate head (CI-2026-12-07-04). The ORM maps
                # post-0024 columns, so the benchmark schema must be the
                # integrated head (CI-2026-12-12-01 F3).
                await asyncio.to_thread(
                    command.upgrade, Config("alembic.ini"), "0049_c_epoch_manager"
                )
                engine = create_async_engine(target)
                try:
                    await measure(engine)
                finally:
                    await engine.dispose()
            finally:
                get_settings.cache_clear()
                await conn.exec_driver_sql(f'DROP DATABASE "{name}"')
                assert not await conn.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": name}
                )
    finally:
        await admin.dispose()
