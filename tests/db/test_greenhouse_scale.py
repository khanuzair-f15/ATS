"""WS2 D11: scale ceiling evidence for large Greenhouse boards.

Synthetic 1,500-posting board (the S3 live proof reached 140). Measures
connector parse time and end-to-end ingest time (first insert + steady-state
unchanged refresh) against disposable PostgreSQL, so the 1,000+-posting
ceiling is bounded by numbers instead of NOT VERIFIED. Bounds are generous
ceilings against pathological regressions; the measured values are printed
and recorded in the register.
"""

from __future__ import annotations

import time
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from jobindex.connectors.context import ConnectorConfig, ConnectorContext
from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board
from jobindex.db.enums import TenantStatus
from jobindex.db.greenhouse import register_board
from jobindex.db.greenhouse_ingestion import ingest_greenhouse
from jobindex.db.models import Job, Source

pytestmark = pytest.mark.db

POSTINGS = 1500
LOCATIONS = [
    "San Francisco, CA",
    "Remote - US",
    "London",
    "Berlin, Germany",
    "New York, NY",
    None,
]
_PARAGRAPH = (
    "&lt;p&gt;You will design, build and operate distributed systems "
    "with the platform team. We value clear writing, measurable "
    "outcomes and careful operational practice across regions.&lt;/p&gt;"
)


def synthetic_jobs(count: int = POSTINGS) -> list[dict]:
    jobs = []
    for i in range(count):
        job = {
            "id": 1000 + i,
            "internal_job_id": 5000 + i,
            "title": f"Engineer {i}",
            "absolute_url": f"https://company.example/careers?gh_jid={1000 + i}",
            # ~9 KB of content per posting, matching the captured Figma
            # fixture average (9,174 chars) so parse cost is realistic.
            "content": _PARAGRAPH * 50,
            "first_published": "2024-01-02T00:00:00Z",
            "updated_at": "2024-01-03T00:00:00Z",
            "departments": [{"name": "Engineering"}],
            "offices": [{"name": "HQ"}],
        }
        location = LOCATIONS[i % len(LOCATIONS)]
        if location is not None:
            job["location"] = {"name": location}
        if i % 3 == 0:
            job["metadata"] = [
                {"name": "Employment Type", "value": "Full-time"},
                {"name": "Salary Range", "value": "$120,000 - $160,000 per year"},
            ]
        jobs.append(job)
    return jobs


async def _board(session):
    tenant = discover_board("https://boards.greenhouse.io/" + uuid4().hex)
    source_id = await register_board(session, tenant.entry_url)
    source = await session.get(Source, source_id)
    source.enabled, source.tenant_status = True, TenantStatus.VALIDATED
    await session.flush()
    return source_id, tenant


def _connector(source_id, tenant, rows) -> tuple[GreenhouseConnector, ConnectorContext]:
    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_attempts=1)
    context = ConnectorContext(config)
    response = httpx.Response(200, json={"jobs": rows, "meta": {"total": len(rows)}})
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response))
    patch.object(context, "_client", client).start()
    return GreenhouseConnector(context), context


async def test_1500_posting_parse_and_ingest_bounds(db_session):
    rows = synthetic_jobs()
    source_id, tenant = await _board(db_session)
    connector, _ = _connector(source_id, tenant, rows)

    start = time.perf_counter()
    page = await connector.list_page(tenant)
    parse_s = time.perf_counter() - start
    assert len(page.postings) == POSTINGS and page.is_last

    start = time.perf_counter()
    run = await ingest_greenhouse(
        db_session, source_id, connector, allow_caller_transaction=True
    )
    ingest_s = time.perf_counter() - start
    assert run.listing_complete and run.jobs_found == POSTINGS
    assert (run.jobs_new, run.jobs_rejected) == (POSTINGS, 0)
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Job).where(Job.origin_source_id == source_id)
        )
        == POSTINGS
    )

    start = time.perf_counter()
    repeat = await ingest_greenhouse(
        db_session, source_id, connector, allow_caller_transaction=True
    )
    repeat_s = time.perf_counter() - start
    assert (repeat.jobs_new, repeat.jobs_updated, repeat.jobs_unchanged) == (
        0,
        0,
        POSTINGS,
    )

    print(
        f"\nD11 scale: postings={POSTINGS} parse={parse_s:.2f}s "
        f"ingest_new={ingest_s:.2f}s ingest_unchanged={repeat_s:.2f}s"
    )
    # Ceilings at ~7-10x the 2026-12-07 local measurement (parse 0.83 s,
    # first ingest 8.60 s, unchanged refresh 5.93 s on disposable PG16):
    # catch pathological regressions, not machine noise.
    assert parse_s < 10, f"parse took {parse_s:.1f}s"
    assert ingest_s < 60, f"first ingest took {ingest_s:.1f}s"
    assert repeat_s < 60, f"unchanged refresh took {repeat_s:.1f}s"
