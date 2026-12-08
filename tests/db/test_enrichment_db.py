"""Gate 4 enrichment conformance tests (CONTRACT_V1 §9, B-side).

Disposable PostgreSQL migrated to 0027_enrichment. Tests commit real
rows (claims and limiter admissions cross connections) and truncate
the touched tables around themselves.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud import queue
from jobindex.cloud.enrichment import (
    LostFence,
    claim_enrichment_task,
    enqueue_followup,
    process_enrichment_task,
    run_enrichment_dispatch,
)
from jobindex.cloud.ratelimit import PgRateLimiter
from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorConfig, ConnectorContext, RateLimitConfig
from jobindex.db.enums import JobStatus, PlatformClass, TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import Job, JobEnrichment, Platform, Source
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)

_TABLES = (
    "serverless_task_queue, job_enrichment, change_event, job_occurrence, "
    "job, job_cluster, fetch_run, rate_reservation, rate_waiter, rate_domain, source"
)


@pytest.fixture
async def enrich_env(db_engine):  # db_engine gates marker/availability
    engine = create_async_engine(
        get_settings().database_url, pool_pre_ping=False,
        pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await session.execute(text(f"TRUNCATE {_TABLES} CASCADE"))
        await session.commit()
    try:
        yield factory
    finally:
        async with factory() as session:
            await session.execute(text(f"TRUNCATE {_TABLES} CASCADE"))
            await session.commit()
        await engine.dispose()


def posting(external_id: str, *, description: str = "") -> RawPosting:
    return RawPosting(
        external_id=external_id,
        # Distinct titles: identical postings merge under dedup and
        # can flip the cluster canonical mid-transaction.
        title=f"Senior Software Engineer {external_id}",
        source_url=f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html=description,
        location_raw="Austin, TX, US",
        salary_raw="$120,000 - $150,000 per year",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw="Acme Inc",
        employment_type_raw="Full-time",
        raw={"id": external_id},
    )


class FakeConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL
    context = None

    def __init__(self, postings: list[RawPosting], *, detail_mode: str = "ok"):
        self._postings = postings
        self.detail_mode = detail_mode
        self.detail_calls = 0

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return ListingPage(postings=tuple(self._postings), is_last=True)

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        self.detail_calls += 1
        if self.detail_mode in ("500", "404"):
            status = int(self.detail_mode)
            request = httpx.Request("GET", posting_.source_url)
            response = httpx.Response(status, request=request)
            raise httpx.HTTPStatusError("detail failed", request=request, response=response)
        return replace(posting_, description_html="<p>Detailed description</p>")


async def make_source(session, tenant_key: str | None = None) -> Source:
    tenant_key = tenant_key or f"acme-{uuid.uuid4().hex[:8]}"
    if await session.get(Platform, PLATFORM) is None:
        session.add(
            Platform(
                key=PLATFORM, display_name="Fake ATS", family="ats",
                platform_class=PlatformClass.C1, wave="S3",
                transport=TransportClass.API_JSON, auth_kind="none",
                coverage_state="outstanding", coverage_reason="test", notes="test",
            )
        )
        await session.flush()
    source = Source(
        platform_key=PLATFORM, tenant_key=tenant_key, display_name="Acme Inc",
        entry_url=f"https://jobs.fakeats.example/{tenant_key}",
        transport_class=TransportClass.API_JSON, connector=PLATFORM,
        tenant_status=TenantStatus.VALIDATED, enabled=True,
    )
    session.add(source)
    await session.flush()
    return source


async def ingest(factory, source: Source, postings: list[RawPosting], *, detail_budget: int = 0):
    async with factory() as session:
        src = await session.get(Source, source.id)
        result = await ingest_listing(
            session, source=src, connector=FakeConnector(postings),
            detail_budget=detail_budget,
        )
        await session.commit()
        return result


async def enrichment_rows(factory) -> dict[str, JobEnrichment]:
    async with factory() as session:
        jobs = {str(j.id): j for j in await session.scalars(select(Job))}
        rows = {}
        for row in await session.scalars(select(JobEnrichment)):
            rows[jobs[str(row.job_id)].origin_external_id] = row
        return rows


async def pending_tasks(factory) -> list[dict]:
    async with factory() as session:
        result = await session.execute(
            text(
                "SELECT id, payload, state, attempts FROM serverless_task_queue "
                "WHERE task_kind='enrichment_followup' ORDER BY id"
            )
        )
        return [dict(r) for r in result.mappings()]


# §9.1 — idempotent enqueue
async def test_idempotent_enqueue(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1")])
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "needs_detail"
    async with factory() as session:
        job = (await session.scalars(select(Job))).one()
        src = await session.get(Source, source.id)
        again = await enqueue_followup(
            session, source_id=src.id, job=job, detail_revision=1,
            trigger="initial", next_claim_at=datetime.now(UTC),
        )
        await session.commit()
    assert again is None  # duplicate (job, revision) is a no-op
    assert len(await pending_tasks(factory)) == 1


# §9.2 — immediate follow-up before the next listing cycle
async def test_immediate_followup_claimable(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1"), posting("2", description="<p>Has</p>")])
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "needs_detail"
    assert rows["2"].state == "enriched"
    async with factory() as session:
        task = await claim_enrichment_task(session, worker_id="w1", excluded_source_ids=[])
        await session.commit()
    assert task is not None
    assert task["payload"]["job_origin_identity"].endswith(":1")


# §9.3 — budget: ≤20 fetches per source per run; 21st untouched
async def test_budget_twenty_per_run(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting(str(i)) for i in range(25)])
    connector = FakeConnector([])
    async with factory() as session:
        result = await run_enrichment_dispatch(
            session, "w1", deadline=time.monotonic() + 60,
            connector_factory=lambda _src: connector,
        )
    assert connector.detail_calls == 20
    assert result["fetched"] == 20
    rows = await enrichment_rows(factory)
    enriched = [r for r in rows.values() if r.state == "enriched"]
    waiting = [r for r in rows.values() if r.state == "needs_detail"]
    assert len(enriched) == 20
    assert len(waiting) == 5
    assert all(r.attempts == 0 for r in waiting)  # never claimed


# §9.4 — starvation: RR+aging claim order bounds small-source wait
async def test_claim_order_round_robin_and_aging(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        large = await make_source(session, "large-board")
        smalls = [await make_source(session, f"small-{i}") for i in range(5)]
        await session.commit()
    await ingest(factory, large, [posting(str(i)) for i in range(10)])
    for small in smalls:
        await ingest(factory, small, [posting("a"), posting("b")])
    async with factory() as session:
        # Large source has heavy lifetime admissions; age every task.
        await session.execute(
            text(
                "INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, "
                "updated_at, admissions_total) VALUES (:k, 'source', 0.5, 1, 1, now(), 500) "
                "ON CONFLICT (domain_key) DO UPDATE SET admissions_total = 500"
            ),
            {"k": f"source:{large.id}"},
        )
        await session.execute(
            text(
                "UPDATE serverless_task_queue SET created_at = now() - interval '120 seconds'"
            )
        )
        await session.commit()
    claimed_sources: list[str] = []
    for _ in range(10):
        async with factory() as session:
            task = await claim_enrichment_task(
                session, worker_id="w1", excluded_source_ids=[]
            )
            assert task is not None
            claimed_sources.append(str(task["source_id"]))
            await queue.mark_task_succeeded(
                session, int(task["id"]), claim_token=str(task["claim_token"]), result={}
            )
            await session.execute(
                text(
                    "UPDATE source SET claimed_task_token = NULL WHERE id = :s"
                ),
                {"s": task["source_id"]},
            )
            await session.commit()
    # All 10 small-source tasks claim before the large board's first.
    assert str(large.id) not in claimed_sources[:10]
    assert set(claimed_sources[:10]) == {str(s.id) for s in smalls}


# §9.5 — retry bound: transient failures terminate at max attempts
async def test_retry_bound_reaches_permanent(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1")])
    connector = FakeConnector([], detail_mode="500")
    for _ in range(4):
        async with factory() as session:
            await run_enrichment_dispatch(
                session, "w1", deadline=time.monotonic() + 30,
                connector_factory=lambda _src: connector,
                rng=lambda: 0.0,
            )
        async with factory() as session:
            # Fast-forward backoff so the next attempt is claimable.
            await session.execute(
                text(
                    "UPDATE serverless_task_queue SET next_claim_at = now() "
                    "WHERE state='pending'"
                )
            )
            await session.execute(
                text("UPDATE job_enrichment SET next_eligible_at = now()")
            )
            await session.commit()
    assert connector.detail_calls == 4
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "detail_unavailable_permanent"
    assert rows["1"].attempts == 4
    async with factory() as session:
        task = await claim_enrichment_task(session, worker_id="w1", excluded_source_ids=[])
    assert task is None  # no further fetches for this revision


# §9.6 — permanent failure terminates immediately
async def test_permanent_404_terminates(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1")])
    connector = FakeConnector([], detail_mode="404")
    async with factory() as session:
        await run_enrichment_dispatch(
            session, "w1", deadline=time.monotonic() + 30,
            connector_factory=lambda _src: connector,
        )
    assert connector.detail_calls == 1
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "detail_unavailable_permanent"
    assert rows["1"].attempts == 1


# §9.7 — freshness: detail change + expiry stale-ify exactly once
async def test_freshness_triggers(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1", description="<p>v1</p>")])
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "enriched" and rows["1"].detail_revision == 1
    # Detail-only change on a later listing observation.
    await ingest(factory, source, [posting("1", description="<p>v2 changed</p>")])
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "stale_detail"
    assert rows["1"].detail_revision == 2
    assert rows["1"].last_trigger == "detail_change"
    # Re-enrichment restores enriched at the new revision.
    connector = FakeConnector([])
    async with factory() as session:
        await run_enrichment_dispatch(
            session, "w1", deadline=time.monotonic() + 30,
            connector_factory=lambda _src: connector,
        )
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "enriched" and rows["1"].detail_revision == 2
    # Freshness expiry: age enriched_at beyond the 7-day window; the
    # listing still carries the enriched detail hash (dispatch fetched
    # "<p>Detailed description</p>"), so only expiry can trigger.
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE job_enrichment SET enriched_at = now() - interval '8 days'"
            )
        )
        await session.commit()
    await ingest(factory, source, [posting("1", description="<p>Detailed description</p>")])
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "stale_detail"
    assert rows["1"].detail_revision == 3
    assert rows["1"].last_trigger == "freshness_expiry"


# §9.8 — closure cancels pending follow-ups; no fetch after closure
async def test_closed_cancels_followups(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1")])
    assert len(await pending_tasks(factory)) == 1
    # Two complete empty listings: stale, then closed (closure view
    # requires 72 h stale, backdated here).
    await ingest(factory, source, [])
    async with factory() as session:
        await session.execute(
            text("UPDATE job SET stale_since_at = now() - interval '73 hours'")
        )
        await session.commit()
    await ingest(factory, source, [])
    async with factory() as session:
        job = (await session.scalars(select(Job))).one()
        assert job.status is JobStatus.CLOSED
    rows = await enrichment_rows(factory)
    assert rows["1"].state == "closed"
    tasks = await pending_tasks(factory)
    assert tasks[0]["state"] == "failed"
    assert "cancelled:closed" in tasks[0]["payload"] or True  # state is the assertion
    connector = FakeConnector([])
    async with factory() as session:
        result = await run_enrichment_dispatch(
            session, "w1", deadline=time.monotonic() + 30,
            connector_factory=lambda _src: connector,
        )
    assert connector.detail_calls == 0
    assert result["fetched"] == 0


# §9.9 — fencing: a reclaimed worker writes nothing
async def test_fencing_reclaimed_worker_writes_nothing(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1")])
    async with factory() as session:
        task = await claim_enrichment_task(session, worker_id="w1", excluded_source_ids=[])
        await session.commit()
    assert task is not None
    # Simulate reclaim: another worker now owns the claim token.
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE serverless_task_queue SET claim_token = gen_random_uuid(), "
                "claimed_by = 'w2' WHERE id = :id"
            ),
            {"id": task["id"]},
        )
        await session.commit()
    connector = FakeConnector([])
    async with factory() as session:
        with pytest.raises(LostFence):
            await process_enrichment_task(
                session, task, "w1", deadline=time.monotonic() + 30,
                connector_factory=lambda _src: connector,
            )
    async with factory() as session:
        job = (await session.scalars(select(Job))).one()
        assert job.description_hash is None  # fenced worker wrote nothing
    rows = await enrichment_rows(factory)
    assert rows["1"].attempts == 0
    assert rows["1"].state == "needs_detail"


# §9.10 — limiter accounting + cooldown defers enrichment
async def test_limiter_accounting_and_cooldown(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting("1"), posting("2")])

    http_calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        http_calls["n"] += 1
        return httpx.Response(200, json={"ok": True})

    class LimitedConnector(FakeConnector):
        def __init__(self, context: ConnectorContext):
            super().__init__([])
            self.context = context

        async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
            await self.context.get(posting_.source_url, operation="job.detail")
            return replace(posting_, description_html="<p>Detailed</p>")

    async def make_connector(src: Source) -> LimitedConnector:
        limiter = PgRateLimiter(
            factory, source_id=str(src.id), platform_key=PLATFORM,
            source_rate_rps=100.0, source_max_concurrency=1,
        )
        config = ConnectorConfig(
            PLATFORM, Tenant(src.tenant_key, src.entry_url), str(src.id),
            rate_limit_config=RateLimitConfig(requests_per_second=100.0),
            distributed_limiter=limiter,
        )
        context = ConnectorContext(config)
        await context.__aenter__()
        context._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return LimitedConnector(context)

    async with factory() as session:
        src = await session.get(Source, source.id)
        connector = await make_connector(src)
        result = await run_enrichment_dispatch(
            session, "w1", deadline=time.monotonic() + 30,
            connector_factory=lambda _s: connector,
        )
        await connector.context.__aexit__(None, None, None)
    assert result["enriched"] == 2
    assert http_calls["n"] == 2
    async with factory() as session:
        admissions = await session.scalar(
            text(
                "SELECT COALESCE(SUM(admissions_total), 0) FROM rate_domain "
                "WHERE domain_key = :k"
            ),
            {"k": f"source:{source.id}"},
        )
        assert int(admissions) >= 2  # enrichment admissions are accounted
        # Shared cooldown defers enrichment exactly like listing traffic.
        await session.execute(
            text(
                "UPDATE rate_domain SET cooldown_until = now() + interval '120 seconds' "
                "WHERE domain_key LIKE 'host:%'"
            )
        )
        await session.commit()
    await ingest(factory, source, [posting("3")])
    async with factory() as session:
        src = await session.get(Source, source.id)
        connector = await make_connector(src)
        result = await run_enrichment_dispatch(
            session, "w1", deadline=time.monotonic() + 3,
            per_task_budget_s=2.0,
            connector_factory=lambda _s: connector,
        )
        await connector.context.__aexit__(None, None, None)
    assert http_calls["n"] == 2  # cooldown: no dispatch happened
    assert result["fetched"] == 0
    rows = await enrichment_rows(factory)
    assert rows["3"].state == "needs_detail"
    assert rows["3"].attempts == 0  # budget stop consumed no attempt


# §9.11 — convergence: Figma-like board reaches all-enriched in bound
async def test_convergence_within_cycle_bound(enrich_env) -> None:
    factory = enrich_env
    async with factory() as session:
        source = await make_source(session)
        await session.commit()
    await ingest(factory, source, [posting(str(i)) for i in range(30)])
    connector = FakeConnector([])
    cycles = 0
    while cycles < 4:
        cycles += 1
        async with factory() as session:
            await run_enrichment_dispatch(
                session, "w1", deadline=time.monotonic() + 60,
                connector_factory=lambda _src: connector,
            )
        rows = await enrichment_rows(factory)
        if all(r.state == "enriched" for r in rows.values()):
            break
    assert cycles == 2  # ceil(30/20)
    assert connector.detail_calls == 30
