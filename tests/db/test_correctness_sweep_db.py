"""Workstream B correctness-sweep adversarial tests (B65).

Each test targets a gap found by code review against the Gate 5
contract areas: crash-orphaned dispatched reservations (inflight
leak), dispatch before dispatch_at under clock skew, cooldown
landing inside the strict-spacing margin hold, Greenhouse C-4
mass-closure guard equivalence, enrichment claim boundedness under
churn, concurrent same-token staged segments, and a waiter already
sleeping when a shared cooldown lands.

Run against disposable PostgreSQL migrated to 0033.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.cloud.ratelimit import DomainConfig, PgRateLimiter
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

URL = "https://api.example.com/jobs"


def _factory():
    engine = create_async_engine(
        get_settings().database_url, pool_pre_ping=False,
        pool_size=10, max_overflow=10,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def sweep_env(db_engine):
    engine, factory = _factory()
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


class _TestLimiter(PgRateLimiter):
    def __init__(self, factory, configs, **kwargs):
        kwargs.setdefault("source_id", str(uuid.uuid4()))
        kwargs.setdefault("platform_key", "testplat")
        super().__init__(factory, **kwargs)
        self._test_configs = configs

    def _configs_for(self, url: str):
        return self._test_configs


async def _domain(factory, key: str) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT * FROM rate_domain WHERE domain_key = :k"), {"k": key}
            )
        ).mappings().first()
    assert row is not None, key
    return dict(row)


@pytest.mark.asyncio
async def test_dispatched_crash_inflight_heals(sweep_env) -> None:
    """PERF-2026-12-10-01: a worker crashing after dispatch (before
    _finish) must not permanently consume the concurrency slot."""
    factory = sweep_env
    configs = [DomainConfig(key="host:api.example.com", kind="host",
                            rate_rps=100.0, burst=10, max_concurrency=1)]
    crashed = _TestLimiter(factory, configs)
    await crashed.ensure_domains(configs)
    keys = sorted(c.key for c in configs)
    permit = await crashed._admit(keys, time.monotonic() + 5)
    assert await crashed._revalidate(permit) == "dispatch"
    # Simulate crash: never _finish; age the dispatch beyond any TTL.
    async with factory() as session:
        await session.execute(
            text("UPDATE rate_reservation SET dispatched_at = "
                 "clock_timestamp() - interval '3600 seconds' WHERE id = :id"),
            {"id": permit.reservation_id},
        )
        await session.commit()
    row = await _domain(factory, "host:api.example.com")
    assert row["inflight"] == 1  # leaked slot, pre-heal state

    survivor = _TestLimiter(factory, configs)
    async with survivor.acquire(URL, deadline=time.monotonic() + 8):
        pass  # must acquire: the stale dispatched slot is reclaimed
    row = await _domain(factory, "host:api.example.com")
    assert row["inflight"] == 0


@pytest.mark.asyncio
async def test_revalidate_no_early_dispatch(sweep_env) -> None:
    """PERF-2026-12-10-02: revalidation must never dispatch before
    the reservation's dispatch_at (app/DB clock-skew safety)."""
    factory = sweep_env
    configs = [DomainConfig(key="host:api.example.com", kind="host",
                            rate_rps=0.5, burst=1)]
    limiter = _TestLimiter(factory, configs)
    await limiter.ensure_domains(configs)
    keys = sorted(c.key for c in configs)
    first = await limiter._admit(keys, time.monotonic() + 5)
    assert await limiter._revalidate(first) == "dispatch"
    await limiter._finish(first, dispatched=True)
    second = await limiter._admit(keys, time.monotonic() + 10)
    # dispatch_at is ~2 s out; revalidating now (skewed early wake)
    # must not dispatch.
    assert (second.dispatch_at - datetime.now(UTC)).total_seconds() > 1.0
    assert await limiter._revalidate(second) == "retry"
    await limiter._finish(second, dispatched=False)


@pytest.mark.asyncio
async def test_cooldown_during_margin_hold_blocks_send(sweep_env) -> None:
    """PERF-2026-12-10-03: a 429 cooldown landing inside the
    strict-spacing margin hold must stop the pending send.

    The hold window is ≤0.25 s by design, so under load an attempt
    can miss it (cooldown commits after the recheck — the inherent
    M28 race, not the defect). Attempts are validity-gated on DB
    timestamps: only an attempt whose cooldown provably committed
    inside the hold counts.
    """
    factory = sweep_env
    configs = [DomainConfig(key="host:api.example.com", kind="host",
                            rate_rps=0.5, burst=1, min_spacing_s=2.0)]
    margin_s = 0.2  # strict_send_margin_s(2.0)
    for _attempt in range(5):
        async with factory() as session:
            await session.execute(
                text("TRUNCATE rate_reservation, rate_waiter, rate_domain CASCADE")
            )
            await session.commit()
        limiter = _TestLimiter(factory, configs)
        async with limiter.acquire(URL, deadline=time.monotonic() + 10):
            pass
        cooldown_set_at: list[float] = []

        async def land_cooldown(
            factory=factory, cooldown_set_at=cooldown_set_at
        ) -> None:
            # A direct committed UPDATE keeps the landing fast
            # (note_rate_limited's own path is covered by
            # test_long_retry_after_shared_domain_composition);
            # the recheck reads cooldown_until regardless of writer.
            for _ in range(1000):
                async with factory() as session:
                    n = (
                        await session.execute(
                            text("SELECT count(*) FROM rate_reservation "
                                 "WHERE state = 'dispatched'")
                        )
                    ).scalar_one()
                if n >= 1:
                    break
                await asyncio.sleep(0.005)
            async with factory() as session:
                await session.execute(
                    text(
                        "UPDATE rate_domain SET cooldown_until = "
                        "clock_timestamp() + interval '2 seconds' "
                        "WHERE domain_key = 'host:api.example.com'"
                    )
                )
                await session.commit()
            cooldown_set_at.append(time.monotonic())

        task = asyncio.create_task(land_cooldown())
        yielded_at = None
        async with limiter.acquire(URL, deadline=time.monotonic() + 15):
            yielded_at = time.monotonic()
        await task
        assert cooldown_set_at, "cooldown never landed"
        # Validity: cooldown commit (DB) inside [mark, mark+margin].
        async with factory() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT (SELECT max(dispatched_at) FROM rate_reservation "
                        "        WHERE dispatched_at IS NOT NULL) AS mark, "
                        "       (SELECT cooldown_until FROM rate_domain "
                        "        WHERE domain_key = 'host:api.example.com') AS cd"
                    )
                )
            ).mappings().first()
        commit_db = row["cd"] - timedelta(seconds=2)
        if commit_db > row["mark"] + timedelta(seconds=margin_s):
            continue  # missed the hold window; retry the attempt
        # The send may only happen at/after cooldown expiry.
        assert yielded_at >= cooldown_set_at[0] + 1.9
        return
    raise AssertionError("no attempt landed the cooldown inside the hold")


@pytest.mark.asyncio
async def test_waiter_sleeping_when_cooldown_lands(sweep_env) -> None:
    """A waiter already sleeping toward its slot when a shared
    cooldown lands must not dispatch before the cooldown expires."""
    factory = sweep_env
    configs = [DomainConfig(key="host:api.example.com", kind="host",
                            rate_rps=0.5, burst=1)]
    w1 = _TestLimiter(factory, configs)
    w2 = _TestLimiter(factory, configs)
    async with w1.acquire(URL, deadline=time.monotonic() + 5):
        pass

    async def waiter() -> float:
        async with w2.acquire(URL, deadline=time.monotonic() + 15):
            return time.monotonic()

    task = asyncio.create_task(waiter())
    await asyncio.sleep(0.5)  # w2 admitted, sleeping toward its slot
    t0 = time.monotonic()
    await w1.note_rate_limited(URL, 3.0)
    yielded = await task
    assert yielded >= t0 + 2.9


# ---------------------------------------------------------------------------
# Greenhouse C-4 mass-closure guard equivalence (PERF-2026-12-10-04)
# ---------------------------------------------------------------------------

async def _greenhouse_board(session):
    from jobindex.connectors.greenhouse import discover_board
    from jobindex.db.enums import TenantStatus
    from jobindex.db.greenhouse import register_board
    from jobindex.db.models import Source

    tenant = discover_board("https://boards.greenhouse.io/" + uuid4().hex)
    source_id = await register_board(session, tenant.entry_url)
    source = await session.get(Source, source_id)
    source.enabled, source.tenant_status = True, TenantStatus.VALIDATED
    source.expected_min_jobs = 1
    await session.flush()
    return source_id, tenant


def _gh_rows(n: int, start: int = 0):
    return [
        {
            "id": start + i + 1,
            "internal_job_id": 1000 + start + i,
            "title": f"Engineer {start + i}",
            "absolute_url": f"https://company.example/careers?gh_jid={start + i}",
            "location": {"name": "London"},
            "content": "<p>Build systems</p>",
            "departments": [{"name": "Hardware"}],
            "offices": [{"name": "HQ"}],
            "metadata": [],
            "updated_at": "2024-01-03T00:00:00Z",
        }
        for i in range(n)
    ]


async def _gh_ingest(session, source_id, tenant, rows):
    from unittest.mock import patch

    import httpx

    from jobindex.connectors.context import ConnectorConfig, ConnectorContext
    from jobindex.connectors.greenhouse import GreenhouseConnector
    from jobindex.db.greenhouse_ingestion import ingest_greenhouse

    config = ConnectorConfig("greenhouse", tenant, str(source_id), max_attempts=1)
    context = ConnectorContext(config)
    response = httpx.Response(
        200, json={"jobs": rows, "meta": {"total": len(rows)}}
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: response)
    ) as client:
        with patch.object(context, "_client", client):
            connector = GreenhouseConnector(context)
            run = await ingest_greenhouse(
                session, source_id, connector, allow_caller_transaction=True
            )
            await session.commit()
            return run


async def _seed_stale_candidates(session, source_id, *, prev_run_age_h: float):
    """30 live jobs -> 25 closure candidates (stale 73 h), prior
    complete run started prev_run_age_h ago."""
    from jobindex.db.enums import FetchOutcome, JobStatus
    from jobindex.db.models import FetchRun, Job, JobOccurrence

    now = datetime.now(UTC)
    from sqlalchemy import Integer

    jobs = list(
        await session.scalars(
            select(Job)
            .where(Job.origin_source_id == source_id)
            .order_by(Job.origin_external_id.cast(Integer))
        )
    )
    assert len(jobs) == 30
    # Present in run 2: external ids 26..30; stale candidates: 1..25.
    assert {j.origin_external_id for j in jobs[25:]} == {
        str(i) for i in range(26, 31)
    }
    stale_since = now - timedelta(hours=73)
    for job in jobs[:25]:
        job.status = JobStatus.STALE
        job.stale_since_at = stale_since
        occ = await session.scalar(
            select(JobOccurrence).where(JobOccurrence.job_id == job.id)
        )
        occ.is_live = False
    # Backdate every prior complete run (incl. the seeding ingest)
    # so prev_complete_at is exactly prev_run_age_h ago.
    await session.execute(
        text(
            "UPDATE fetch_run SET started_at = :t, finished_at = :t "
            "WHERE source_id = :sid AND listing_complete AND outcome = 'success'"
        ),
        {"t": now - timedelta(hours=prev_run_age_h), "sid": source_id},
    )
    session.add(FetchRun(
        id=uuid4(), source_id=source_id,
        started_at=now - timedelta(hours=prev_run_age_h),
        finished_at=now - timedelta(hours=prev_run_age_h) + timedelta(seconds=5),
        worker_id="seed", listing_complete=True, outcome=FetchOutcome.SUCCESS,
    ))
    await session.commit()
    return {j.id for j in jobs[:25]}


@pytest.mark.asyncio
async def test_greenhouse_mass_closure_guard_defers_unconfirmed(db_session_commit) -> None:
    """25 closable of 30 live (> max(10, 50%)) with no confirming
    prior run: the C-4 guard defers all closures (generic parity)."""
    from jobindex.db.enums import JobStatus
    from jobindex.db.models import Job

    session = db_session_commit
    source_id, tenant = await _greenhouse_board(session)
    await session.commit()
    await _gh_ingest(session, source_id, tenant, _gh_rows(30))
    candidate_ids = await _seed_stale_candidates(session, source_id, prev_run_age_h=74)
    run = await _gh_ingest(session, source_id, tenant, _gh_rows(5, start=25))
    assert run.jobs_closed == 0
    statuses = {
        j.id: j.status
        for j in await session.scalars(
            select(Job).where(Job.id.in_(candidate_ids))
        )
    }
    assert all(s == JobStatus.STALE for s in statuses.values())


@pytest.mark.asyncio
async def test_greenhouse_mass_closure_guard_allows_confirmed(db_session_commit) -> None:
    """Same shape, but a prior complete run started after
    stale_since_at confirms the absences: closures proceed."""
    from jobindex.db.enums import JobStatus
    from jobindex.db.models import Job

    session = db_session_commit
    source_id, tenant = await _greenhouse_board(session)
    await session.commit()
    await _gh_ingest(session, source_id, tenant, _gh_rows(30))
    candidate_ids = await _seed_stale_candidates(session, source_id, prev_run_age_h=1)
    run = await _gh_ingest(session, source_id, tenant, _gh_rows(5, start=25))
    assert run.jobs_closed == 25
    statuses = {
        j.id: j.status
        for j in await session.scalars(
            select(Job).where(Job.id.in_(candidate_ids))
        )
    }
    assert all(s == JobStatus.CLOSED for s in statuses.values())


# ---------------------------------------------------------------------------
# Enrichment claim boundedness under churn
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_enrichment_claim_bounded_under_churn(db_session_commit) -> None:
    """A busy source continuously producing aged tasks must not
    starve a quiet source's old task: each claim+fetch increments
    the busy source's limiter admissions counter (real coupling),
    so the quiet task is claimed within a bounded number of rounds."""
    from tests.db.test_enrichment_db import make_source

    from jobindex.cloud.enrichment import claim_enrichment_task
    from jobindex.db.models import Job, JobEnrichment, Source

    session = db_session_commit
    await session.execute(
        text("TRUNCATE serverless_task_queue, job_enrichment CASCADE")
    )
    await session.commit()
    busy = await make_source(session, f"busy-{uuid4().hex[:8]}")
    quiet = await make_source(session, f"quiet-{uuid4().hex[:8]}")
    now = datetime.now(UTC)

    async def mk_task(source: Source, created: datetime) -> uuid.UUID:
        job = Job(id=uuid4(), origin_source_id=source.id,
                  origin_external_id=uuid4().hex, title="T", company="C",
                  company_normalized="c", content_hash=b"\x00" * 32)
        session.add(job)
        await session.flush()
        session.add(JobEnrichment(job_id=job.id, state="needs_detail",
                                  detail_revision=1, attempts=0))
        task_id = (
            await session.execute(
                text(
                    "INSERT INTO serverless_task_queue "
                    "(source_id, task_kind, state, payload, created_at, "
                    " next_claim_at, attempts, max_attempts) VALUES "
                    "(:sid, 'enrichment_followup', 'pending', "
                    " CAST(:payload AS jsonb), :created, :created, 0, 4) "
                    "RETURNING id"
                ),
                {"sid": source.id,
                 "payload": f'{{"job_id": "{job.id}", "detail_revision": 1}}',
                 "created": created},
            )
        ).scalar_one()
        return task_id

    quiet_task = await mk_task(quiet, now - timedelta(seconds=600))
    # Busy source: 3 aged tasks older than the quiet task, counter low.
    for _ in range(3):
        await mk_task(busy, now - timedelta(seconds=700))
    await session.execute(
        text("INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at, "
             "admissions_total) VALUES (:k, 'source', 1, 1, 1, clock_timestamp(), 0)"),
        {"k": f"source:{busy.id}"},
    )
    await session.execute(
        text("INSERT INTO rate_domain (domain_key, kind, rate_rps, burst, tokens, updated_at, "
             "admissions_total) VALUES (:k, 'source', 1, 1, 1, clock_timestamp(), 1000)"),
        {"k": f"source:{quiet.id}"},
    )
    await session.commit()

    claimed_order: list[uuid.UUID] = []
    for round_no in range(30):
        claimed = await claim_enrichment_task(
            session, worker_id="sweep", excluded_source_ids=[]
        )
        assert claimed is not None, f"no claim at round {round_no}"
        claimed_order.append(claimed["id"])
        await session.commit()
        if claimed["id"] == quiet_task:
            break
        # Real coupling: the claimed task's fetch consumes a limiter
        # admission on its source; the busy source also enqueues a
        # fresh (soon aged) task each round.
        await session.execute(
            text("UPDATE rate_domain SET admissions_total = admissions_total + 1 "
                 "WHERE domain_key = :k"),
            {"k": f"source:{claimed['source_id']}"},
        )
        await session.execute(
            text("UPDATE serverless_task_queue SET state = 'succeeded' WHERE id = :id"),
            {"id": claimed["id"]},
        )
        await session.execute(
            text("UPDATE source SET claimed_task_token = NULL WHERE id = :sid"),
            {"sid": claimed["source_id"]},
        )
        await mk_task(busy, datetime.now(UTC) - timedelta(seconds=120))
        await session.commit()
    assert quiet_task in claimed_order, "quiet task starved under churn"
    # Aged tier is FIFO: only the 3 older busy tasks may precede it.
    assert claimed_order.index(quiet_task) <= 3


# ---------------------------------------------------------------------------
# Concurrent same-token staged segments
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_concurrent_same_token_segments_no_duplicates(db_session_commit) -> None:
    """Two workers racing persist_next_segment with the same claim
    token serialize on the generation row: no duplicate jobs, the
    generation finalizes exactly once."""
    from tests.db.test_staged_db import _posting, _source_run

    from jobindex.db.models import Job
    from jobindex.db.staged import (
        create_generation,
        persist_next_segment,
        stage_postings,
    )

    session = db_session_commit
    source, run = await _source_run(session)
    token = uuid4()
    gen = await create_generation(session, source=source, run=run, claim_token=token)
    await stage_postings(
        session, generation=gen, postings=[_posting(i) for i in range(30)],
        source=source, next_cursor=None, pagination_complete=True, total_expected=30,
    )
    gen_id = gen.id
    await session.commit()
    engine, factory = _factory()

    async def drive() -> str:
        for _ in range(30):
            seg = await persist_next_segment(
                factory, generation_id=gen_id, claim_token=token,
                deadline=time.monotonic() + 60,
            )
            if seg.state in ("finalized", "fenced"):
                return seg.state
        return "unfinished"

    results = await asyncio.gather(drive(), drive())
    assert "finalized" in results
    async with factory() as s:
        jobs = (
            await s.scalars(select(Job).where(Job.origin_source_id == source.id))
        ).all()
        assert len(jobs) == 30
        ext = [j.origin_external_id for j in jobs]
        assert len(set(ext)) == 30
    await engine.dispose()
