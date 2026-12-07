"""Explicit PostgreSQL 16 benchmark. See tests/README.md before invoking."""

import asyncio
import json
import os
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

from jobindex.connectors.context import ConnectorConfig, ConnectorContext
from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board
from jobindex.db.enums import TenantStatus
from jobindex.db.greenhouse_ingestion import ingest_greenhouse
from jobindex.db.models import FetchRun, Job, JobOccurrence, Source
from jobindex.settings import get_settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


async def measure(engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tenant = discover_board("https://job-boards.greenhouse.io/figma")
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
    case = FIXTURES / "greenhouse" / "figma_list"
    headers = json.loads((case / "request.json").read_bytes())["headers"]
    rows = json.loads((case / "response.json").read_bytes())["body"]["jobs"]
    expected = {str(row["id"]): row["absolute_url"] for row in rows}
    assert len(expected) == len(rows) == 140
    previous: dict[str, tuple[UUID, UUID]] = {}
    run_ids: set[UUID] = set()
    for label in ("initial", "identical"):
        context = ConnectorContext(ConnectorConfig("greenhouse", tenant, str(sid), max_retries=1))
        async with httpx.AsyncClient(
            transport=ReplayTransport(FIXTURES), headers=headers
        ) as client:
            with patch.object(context, "_client", client):
                async with sessions() as session:
                    started = perf_counter()
                    run = await ingest_greenhouse(session, sid, GreenhouseConnector(context))
                    before_commit = perf_counter()
                    await session.commit()
                    finished = perf_counter()
        assert run.listing_complete and run.jobs_found == 140
        assert (run.jobs_new, run.jobs_unchanged) == ((140, 0) if label == "initial" else (0, 140))
        assert run.jobs_rejected == run.jobs_updated == run.jobs_stale == run.jobs_closed == 0
        async with sessions() as session:
            assert run.id not in run_ids
            run_ids.add(run.id)
            assert (
                set(await session.scalars(select(FetchRun.id).where(FetchRun.source_id == sid)))
                == run_ids
            )
            assert await session.scalar(select(func.count()).select_from(Job)) == 140
            assert await session.scalar(select(func.count()).select_from(JobOccurrence)) == 140
            records = (
                await session.execute(
                    select(Job, JobOccurrence).join(JobOccurrence, Job.id == JobOccurrence.job_id)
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
            if label == "identical":
                assert current == previous
            previous = current
        print(
            json.dumps(
                {
                    "pass": label,
                    "transaction_s": finished - started,
                    "commit_s": finished - before_commit,
                    "ingestion_s": before_commit - started,
                    "worker_budget_s": 8,
                    "jobs": len(current),
                }
            )
        )


@pytest.mark.db
async def test_figma_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    admin_url = make_url(os.environ["S3_BENCHMARK_LOCAL_ADMIN_URL"])
    assert admin_url.drivername == "postgresql+asyncpg"
    assert admin_url.host in ("127.0.0.1", "::1") and admin_url.database == "postgres"
    assert not admin_url.query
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
                # Explicit 0024 target: bare "head" is ambiguous while retired 0018
                # remains a separate head (CI-2026-12-07-04).
                await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "0024_s7_coverage")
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
