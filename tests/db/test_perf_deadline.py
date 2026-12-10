"""Deadline, enrichment-counter and worker-boundary tests (JI-PROMPT-2026-12-07-06).

Covers PERF-2026-12-07-02 (deadline threading + persistence reserve),
PERF-2026-12-07-03 (detail counters, 429 stop, Retry-After
propagation) and Track C transaction boundaries (no transaction held
across HTTP, per-task fenced finalize, crash/retry correctness).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select, text
from tests.db.test_ingestion_generic import FakeConnector, make_source, posting

from jobindex.cloud import worker
from jobindex.connectors.base import ListingPage, RawPosting, Tenant
from jobindex.connectors.context import ConnectorConfig, ConnectorContext
from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board
from jobindex.db.enums import FetchOutcome, JobStatus, TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_dispatch, ingest_listing
from jobindex.db.models import FetchRun, Job, Source
from jobindex.scheduler import enqueue_due
from jobindex.settings import get_settings

pytestmark = pytest.mark.db


class SlowDetailConnector(FakeConnector):
    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        self.detail_calls += 1
        await asyncio.sleep(0.4)
        return replace(posting_, description_html="<p>Detailed description</p>")


class RateLimitedDetailConnector(FakeConnector):
    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        self.detail_calls += 1
        request = httpx.Request("GET", posting_.source_url)
        response = httpx.Response(
            429, headers={"Retry-After": "120"}, request=request
        )
        raise httpx.HTTPStatusError("rate limited", request=request, response=response)


def _descriptionless(count: int) -> tuple[RawPosting, ...]:
    return tuple(
        posting(str(i), title=f"Role {i}", description="") for i in range(1, count + 1)
    )


async def test_generic_detail_deadline_defers_and_keeps_listing(db_session):
    source = await make_source(db_session)
    connector = SlowDetailConnector(
        {None: ListingPage(postings=_descriptionless(6), is_last=True)}
    )
    started = time.monotonic()
    result = await ingest_listing(
        db_session,
        source=source,
        connector=connector,
        deadline=started + 4.0,
    )
    elapsed = time.monotonic() - started
    assert result.listing_complete is True
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.jobs_found == 6
    # Derived budget at 0.5 rps with a 1.55s reserve: exactly one
    # detail fits; the rest are deadline-deferred, listing kept.
    assert result.detail_attempted == 1
    assert result.detail_succeeded == 1
    assert result.detail_failed == 0
    assert result.detail_deadline_deferred == 5
    assert elapsed < 4.0
    jobs = list(
        await db_session.scalars(select(Job).where(Job.origin_source_id == source.id))
    )
    assert len(jobs) == 6


async def test_generic_pagination_deadline_stop_never_closes(db_session):
    source = await make_source(db_session)
    seed = FakeConnector(
        {None: ListingPage(postings=(posting("1"), posting("2")), is_last=True)}
    )
    seeded = await ingest_listing(db_session, source=source, connector=seed)
    assert seeded.listing_complete is True

    class SlowFirstPage(FakeConnector):
        async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
            if cursor is None:
                await asyncio.sleep(0.3)
            return await super().list_page(tenant, cursor)

    connector = SlowFirstPage(
        {
            None: ListingPage(postings=(posting("1"),), next_cursor="c2"),
            "c2": ListingPage(postings=(posting("2"),), is_last=True),
        }
    )
    result = await ingest_listing(
        db_session,
        source=source,
        connector=connector,
        deadline=time.monotonic() + 0.2,
    )
    # Mandatory listing incomplete at the deadline: resumable budget
    # stop, never falsely complete, and nothing closes.
    assert result.listing_complete is False
    assert result.resumable is True
    assert result.next_cursor == "c2"
    assert result.jobs_closed == 0
    assert result.jobs_stale == 0
    jobs = list(
        await db_session.scalars(select(Job).where(Job.origin_source_id == source.id))
    )
    assert len(jobs) == 2
    assert all(job.status is JobStatus.OPEN for job in jobs)


async def test_generic_detail_429_stops_and_propagates_retry_after(db_session):
    source = await make_source(db_session)
    connector = RateLimitedDetailConnector(
        {None: ListingPage(postings=_descriptionless(4), is_last=True)}
    )
    result = await ingest_listing(db_session, source=source, connector=connector)
    assert result.listing_complete is True
    assert result.detail_attempted == 1
    assert result.detail_failed == 1
    assert result.detail_skipped == 3
    assert result.retry_after_seconds == 120
    assert connector.detail_calls == 1  # enrichment stopped at the 429
    jobs = list(
        await db_session.scalars(select(Job).where(Job.origin_source_id == source.id))
    )
    assert len(jobs) == 4


# ---------------------------------------------------------------------------
# Greenhouse enrichment (via ingest_dispatch)
# ---------------------------------------------------------------------------


def _gh_listing(count: int) -> dict:
    return {
        "jobs": [
            {
                "id": 1000 + i,
                "internal_job_id": 2000 + i,
                "title": f"Engineer {i}",
                "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{1000 + i}",
                "content": "&lt;p&gt;Build&lt;/p&gt;",
                "location": {"name": "Remote"},
                "metadata": [],
                "first_published": "2026-12-01T10:00:00-05:00",
                "updated_at": "2026-12-01T10:00:00-05:00",
            }
            for i in range(count)
        ],
        "meta": {"total": count},
    }


async def _gh_source(session) -> Source:
    source = Source(
        id=uuid4(),
        platform_key="greenhouse",
        connector="greenhouse",
        transport_class=TransportClass.API_JSON,
        tenant_key="acme",
        entry_url="https://job-boards.greenhouse.io/acme",
        enabled=True,
        tenant_status=TenantStatus.VALIDATED,
    )
    session.add(source)
    await session.flush()
    return source


def _gh_connector(source: Source, *, detail_status: int = 200) -> GreenhouseConnector:
    tenant = discover_board("https://job-boards.greenhouse.io/acme")
    listing = _gh_listing(6)
    rows = {str(row["id"]): row for row in listing["jobs"]}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/jobs"):
            return httpx.Response(200, json=listing)
        if detail_status == 429:
            return httpx.Response(429, headers={"Retry-After": "90"}, json={})
        row = dict(rows[path.rsplit("/", 1)[-1]])
        row["pay_input_ranges"] = [
            {
                "min_cents": 10_000_000,
                "max_cents": 15_000_000,
                "currency_type": "USD",
                "pay_period": "year",
            }
        ]
        return httpx.Response(200, json=row)

    context = ConnectorContext(ConnectorConfig("greenhouse", tenant, str(source.id)))
    context._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return GreenhouseConnector(context)


async def test_greenhouse_enrichment_deadline_defers(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "request_jitter_ms", 0)
    source = await _gh_source(db_session)
    connector = _gh_connector(source)
    started = time.monotonic()
    result = await ingest_dispatch(
        db_session,
        source=source,
        connector=connector,
        deadline=started + 6.0,
    )
    elapsed = time.monotonic() - started
    assert result.listing_complete is True
    assert result.outcome is FetchOutcome.SUCCESS
    assert result.jobs_found == 6
    assert result.detail_attempted == 1
    assert result.detail_succeeded == 1
    assert result.detail_deadline_deferred == 5
    assert elapsed < 6.5
    jobs = list(
        await db_session.scalars(select(Job).where(Job.origin_source_id == source.id))
    )
    assert len(jobs) == 6
    assert sum(1 for job in jobs if job.salary_min is not None) == 1


async def test_greenhouse_enrichment_429_stops(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "request_jitter_ms", 0)
    source = await _gh_source(db_session)
    connector = _gh_connector(source, detail_status=429)
    result = await ingest_dispatch(db_session, source=source, connector=connector)
    assert result.listing_complete is True
    assert result.detail_attempted == 1
    assert result.detail_failed == 1
    assert result.detail_skipped == 5
    assert result.retry_after_seconds == 90
    jobs = list(
        await db_session.scalars(select(Job).where(Job.origin_source_id == source.id))
    )
    assert len(jobs) == 6


# ---------------------------------------------------------------------------
# Worker transaction boundaries (real commits)
# ---------------------------------------------------------------------------


async def _cleanup_source(session, source_id) -> None:
    await session.rollback()  # clear any aborted transaction first
    sid = str(source_id)
    # PERF-2026-12-10-10: cleanup must cover staged generations
    # (ingest_generation.run_id blocks fetch_run deletion) and
    # cross-source dedup clusters (members/canonicals may belong to
    # other sources the worker also processed), not only source-local
    # rows. Deferred canonical triggers re-read state at commit, so
    # clearing every member ref before deleting the cluster is legal.
    await session.execute(
        text(
            "DELETE FROM change_event WHERE job_id IN "
            "(SELECT id FROM job WHERE origin_source_id = CAST(:sid AS uuid)) "
            "OR fetch_run_id IN "
            "(SELECT id FROM fetch_run WHERE source_id = CAST(:sid AS uuid))"
        ),
        {"sid": sid},
    )
    await session.execute(
        text(
            "DELETE FROM ingest_staged_posting WHERE generation_id IN "
            "(SELECT id FROM ingest_generation WHERE source_id = CAST(:sid AS uuid))"
        ),
        {"sid": sid},
    )
    await session.execute(
        text("DELETE FROM ingest_generation WHERE source_id = CAST(:sid AS uuid)"),
        {"sid": sid},
    )
    await session.execute(
        text(
            "DELETE FROM job_occurrence WHERE source_id = CAST(:sid AS uuid) "
            "OR job_id IN "
            "(SELECT id FROM job WHERE origin_source_id = CAST(:sid AS uuid))"
        ),
        {"sid": sid},
    )
    # Every cluster touched by a source job (as member or canonical)
    # must be deleted in the same transaction: clearing memberships
    # while leaving the cluster row makes the deferred canonical
    # trigger abort the commit (PERF-2026-12-10-10).
    await session.execute(
        text(
            "WITH touched AS ("
            "  SELECT cluster_id AS id FROM job "
            "  WHERE origin_source_id = CAST(:sid AS uuid) AND cluster_id IS NOT NULL"
            "  UNION "
            "  SELECT id FROM job_cluster WHERE canonical_job_id IN "
            "  (SELECT id FROM job WHERE origin_source_id = CAST(:sid AS uuid))"
            "), cleared AS ("
            "  UPDATE job SET cluster_id = NULL, is_canonical = false, "
            "  merged_into_job_id = NULL "
            "  WHERE origin_source_id = CAST(:sid AS uuid) "
            "  OR cluster_id IN (SELECT id FROM touched) "
            "  OR merged_into_job_id IN "
            "  (SELECT id FROM job WHERE origin_source_id = CAST(:sid AS uuid)) "
            "  RETURNING id"
            ") DELETE FROM job_cluster WHERE id IN (SELECT id FROM touched)"
        ),
        {"sid": sid},
    )
    await session.execute(
        text("DELETE FROM job WHERE origin_source_id = CAST(:sid AS uuid)"), {"sid": sid}
    )
    # E S-1 reservations (present only when a sibling suite seeded the
    # E-shaped tables) hold a RESTRICT FK to source.
    has_reservation_table = await session.scalar(
        text("SELECT to_regclass('public.storage_admission_reservation') IS NOT NULL")
    )
    if has_reservation_table:
        await session.execute(
            text(
                "DELETE FROM storage_admission_reservation "
                "WHERE source_id = CAST(:sid AS uuid)"
            ),
            {"sid": sid},
        )
    await session.execute(
        text(
            "DELETE FROM serverless_execution_log WHERE task_id IN "
            "(SELECT id FROM serverless_task_queue WHERE source_id = CAST(:sid AS uuid))"
        ),
        {"sid": sid},
    )
    # S-1/S-4 rows reference the source (reservation FK is RESTRICT):
    # remove them and re-derive reserved_bytes from the remaining
    # ledger so test cleanup does not leak accounting.
    await session.execute(
        text(
            "DELETE FROM storage_admission_reservation "
            "WHERE source_id = CAST(:sid AS uuid)"
        ),
        {"sid": sid},
    )
    await session.execute(
        text("DELETE FROM job_tombstone WHERE origin_source_id = CAST(:sid AS uuid)"),
        {"sid": sid},
    )
    await session.execute(
        text(
            "UPDATE storage_budget_state SET reserved_bytes = ("
            "SELECT COALESCE(SUM(CASE WHEN state = 'active' THEN est_bytes "
            "WHEN state = 'committed' THEN COALESCE(actual_bytes, est_bytes) "
            "ELSE 0 END), 0) FROM storage_admission_reservation) WHERE id = 1"
        )
    )
    await session.execute(
        text("DELETE FROM fetch_run WHERE source_id = CAST(:sid AS uuid)"), {"sid": sid}
    )
    await session.execute(
        text("DELETE FROM serverless_task_queue WHERE source_id = CAST(:sid AS uuid)"), {"sid": sid}
    )
    await session.execute(text("DELETE FROM source WHERE id = CAST(:sid AS uuid)"), {"sid": sid})
    # make_source inserts the test-owned 'fakeats' platform row; remove
    # it once no test source references it so the seeded-platform
    # row-for-row tests see only the 78 seeded platforms.
    await session.execute(
        text(
            "DELETE FROM platform WHERE key = 'fakeats' AND NOT EXISTS "
            "(SELECT 1 FROM source WHERE platform_key = 'fakeats')"
        )
    )
    await session.commit()


async def _due_source_commit(session) -> Source:
    source = await make_source(session)
    source.next_due_at = datetime.now(UTC) - timedelta(hours=1)
    await session.commit()
    try:
        await enqueue_due(session)
        await session.commit()
    except Exception:
        # Failure-atomic setup: the source is already committed, so a
        # failed enqueue must not leak a due source (or the test-owned
        # 'fakeats' platform) into later tests in full-suite order.
        await session.rollback()
        await _cleanup_source(session, source.id)
        raise
    return source


async def test_worker_http_runs_outside_transaction(db_session_commit, monkeypatch):
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    source = await _due_source_commit(db_session_commit)
    sid = source.id
    try:
        seen: dict[str, bool] = {}

        class BoundaryConnector(FakeConnector):
            async def list_page(self, tenant, cursor=None):  # type: ignore[no-untyped-def]
                seen["in_txn_during_list"] = db_session_commit.in_transaction()
                return await super().list_page(tenant, cursor)

        connector = BoundaryConnector(
            {None: ListingPage(postings=(posting("1"), posting("2")), is_last=True)}
        )
        result = await worker.run_real_dispatch(
            db_session_commit, "w-boundary", connector_factory=lambda _s: connector
        )
        mine = [t for t in result["tasks"] if t["source_id"] == str(sid)]
        assert len(mine) == 1 and mine[0]["success"] is True
        assert seen["in_txn_during_list"] is False
        # Committed: visible without the worker session's transaction.
        jobs = list(
            await db_session_commit.scalars(
                select(Job).where(Job.origin_source_id == sid)
            )
        )
        assert len(jobs) == 2
    finally:
        await _cleanup_source(db_session_commit, sid)


async def test_worker_ingestion_crash_finalizes_failure_and_retries(
    db_session_commit, monkeypatch
):
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    source = await _due_source_commit(db_session_commit)
    sid = source.id
    try:

        class ExplodingConnector(FakeConnector):
            async def list_page(self, tenant, cursor=None):  # type: ignore[no-untyped-def]
                raise RuntimeError("boom")

        result = await worker.run_real_dispatch(
            db_session_commit,
            "w-crash",
            connector_factory=lambda _s: ExplodingConnector({}),
        )
        mine = [t for t in result["tasks"] if t["source_id"] == str(sid)]
        assert len(mine) == 1 and mine[0]["success"] is False
        run = (
            await db_session_commit.scalars(
                select(FetchRun).where(FetchRun.source_id == sid)
            )
        ).one()
        # Fenced failure finalize ran: no outcome-NULL orphan remains.
        # A connector list failure is a normal ingestion failure.
        assert run.outcome is FetchOutcome.FAILURE
        assert run.error_detail == "RuntimeError"
        jobs = list(
            await db_session_commit.scalars(
                select(Job).where(Job.origin_source_id == sid)
            )
        )
        assert jobs == []

        # An unexpected ingestion defect takes the ingestion_error path:
        # rollback, fenced failure finalize, retry — never a dispatch abort.
        import jobindex.db.ingestion as ingestion_module

        async def exploding_dispatch(*args, **kwargs):  # type: ignore[no-untyped-def]
            raise ValueError("defect")

        real_dispatch = ingestion_module.ingest_dispatch
        monkeypatch.setattr(ingestion_module, "ingest_dispatch", exploding_dispatch)
        await db_session_commit.execute(
            text(
                "UPDATE serverless_task_queue SET next_claim_at = now() - interval '1 minute' "
                "WHERE source_id = CAST(:sid AS uuid)"
            ),
            {"sid": str(sid)},
        )
        await db_session_commit.execute(
            text(
                "UPDATE source SET backoff_until = NULL, health = 'healthy' "
                "WHERE id = CAST(:sid AS uuid)"
            ),
            {"sid": str(sid)},
        )
        await db_session_commit.commit()
        result_defect = await worker.run_real_dispatch(
            db_session_commit,
            "w-crash",
            connector_factory=lambda _s: FakeConnector({}),
        )
        mine = [t for t in result_defect["tasks"] if t["source_id"] == str(sid)]
        assert len(mine) == 1 and mine[0]["success"] is False
        runs = list(
            await db_session_commit.scalars(
                select(FetchRun)
                .where(FetchRun.source_id == sid)
                .order_by(FetchRun.started_at)
            )
        )
        assert runs[-1].outcome is FetchOutcome.FAILURE
        assert runs[-1].error_detail == "ingestion_error:ValueError"
        # Restore the real dispatch (monkeypatch.undo would also undo
        # the JOBINDEX_REAL_EXTRACTION gate set above).
        monkeypatch.setattr(ingestion_module, "ingest_dispatch", real_dispatch)

        # Retry with a healthy connector succeeds idempotently.
        await db_session_commit.execute(
            text(
                "UPDATE serverless_task_queue SET next_claim_at = now() - interval '1 minute' "
                "WHERE source_id = CAST(:sid AS uuid)"
            ),
            {"sid": str(sid)},
        )
        await db_session_commit.execute(
            text(
                "UPDATE source SET backoff_until = NULL, health = 'healthy' "
                "WHERE id = CAST(:sid AS uuid)"
            ),
            {"sid": str(sid)},
        )
        await db_session_commit.commit()
        good = FakeConnector(
            {None: ListingPage(postings=(posting("1"), posting("2")), is_last=True)}
        )
        result2 = await worker.run_real_dispatch(
            db_session_commit, "w-crash", max_tasks=25, connector_factory=lambda _s: good
        )
        mine = [t for t in result2["tasks"] if t["source_id"] == str(sid)]
        assert len(mine) == 1 and mine[0]["success"] is True
        jobs = list(
            await db_session_commit.scalars(
                select(Job).where(Job.origin_source_id == sid)
            )
        )
        assert len(jobs) == 2
    finally:
        await _cleanup_source(db_session_commit, sid)


async def test_worker_fence_loss_rolls_back_only_that_task(db_session_commit, monkeypatch):
    monkeypatch.setenv("JOBINDEX_REAL_EXTRACTION", "1")
    source_a = await _due_source_commit(db_session_commit)
    source_b = await _due_source_commit(db_session_commit)
    sid_a, sid_b = source_a.id, source_b.id
    try:
        from sqlalchemy.ext.asyncio import async_sessionmaker

        engine = db_session_commit.bind
        assert engine is not None
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        class FenceStealingConnector(FakeConnector):
            async def list_page(self, tenant, cursor=None):  # type: ignore[no-untyped-def]
                async with sessions() as other:
                    await other.execute(
                        text(
                            "UPDATE serverless_task_queue "
                            "SET claim_token = CAST(:token AS uuid) "
                            "WHERE source_id = CAST(:sid AS uuid) AND state = 'running'"
                        ),
                        {"sid": str(sid_b), "token": str(uuid4())},
                    )
                    await other.commit()
                return await super().list_page(tenant, cursor)

        def factory(source):  # type: ignore[no-untyped-def]
            page = ListingPage(postings=(posting("1"),), is_last=True)
            if source.id == sid_b:
                return FenceStealingConnector({None: page})
            return FakeConnector({None: page})

        result = await worker.run_real_dispatch(
            db_session_commit, "w-fence", connector_factory=factory
        )
        by_source = {t["source_id"]: t for t in result["tasks"]}
        assert by_source[str(sid_a)]["success"] is True
        assert by_source[str(sid_b)]["outcome"] == "fence_lost"
        jobs_a = list(
            await db_session_commit.scalars(
                select(Job).where(Job.origin_source_id == sid_a)
            )
        )
        jobs_b = list(
            await db_session_commit.scalars(
                select(Job).where(Job.origin_source_id == sid_b)
            )
        )
        assert len(jobs_a) == 1  # committed before the fence loss
        assert jobs_b == []  # persist rolled back with the lost fence
    finally:
        await _cleanup_source(db_session_commit, sid_a)
        await _cleanup_source(db_session_commit, sid_b)
