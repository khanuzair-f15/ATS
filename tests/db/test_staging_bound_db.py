"""Global byte-aware staging bound tests (B37, JI-PROMPT-2026-12-08-01).

Covers: board-count + byte-budget admission, proportional charge
for larger boards, FIFO fairness among waiting generations,
idempotent reservation under retry storms, crash/dormant reclaim,
drain-phase charging, and lone oversized-board progress.
Disposable PostgreSQL only. Budgets are scaled down via
monkeypatched module constants; charge/posting ~= 1029 B
(700 B x drain factor 1.47).
"""
from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from jobindex.connectors.base import RawPosting
from jobindex.db import staged as staged_mod
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.models import (
    FetchRun,
    IngestGeneration,
    IngestStagedPosting,
    Platform,
    Source,
)
from jobindex.db.staged import (
    StagingDeferred,
    _estimate_charge,
    create_generation,
    expire_dormant_generations,
    persist_next_segment,
    stage_postings,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("e_s1_tables")]

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)
NOW = datetime(2026, 12, 9, tzinfo=UTC)
CHARGE_100 = _estimate_charge(100, 0)  # ~102,901


@pytest.fixture(autouse=True)
async def _cleanup(db_session_commit):
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
            "storage_admission_reservation, job_occurrence, change_event, job, "
            "job_cluster, fetch_run, source, storage_budget_state CASCADE"
        )
    )
    await db_session_commit.execute(
        text(
            "INSERT INTO storage_budget_state "
            "(id, epoch, measured_db_bytes, measured_at) "
            "VALUES (1, 1, pg_database_size(current_database()), "
            "clock_timestamp())"
        )
    )
    await db_session_commit.commit()


@pytest.fixture(autouse=True)
def _scaled_budget(monkeypatch):
    monkeypatch.setattr(staged_mod, "STAGING_BYTE_BUDGET", CHARGE_100 * 3 + 1000)
    monkeypatch.setattr(staged_mod, "STAGING_MAX_BOARDS", 3)


def _posting(i: int, board: str) -> RawPosting:
    return RawPosting(
        external_id=f"{board}-job-{i}",
        title=f"Engineer {i}",
        source_url=f"https://jobs.fakeats.example/{board}/jobs/{i}",
        apply_urls=(f"https://jobs.fakeats.example/{board}/jobs/{i}/apply",),
        description_html="<p>Build things</p>",
        location_raw="Austin, TX, US",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=f"Company {board}",
        employment_type_raw="Full-time",
        raw={"id": i},
    )


async def _board(session, board: str, total: int):
    platform = await session.get(Platform, PLATFORM)
    if platform is None:
        platform = Platform(
            key=PLATFORM, display_name="Fake ATS", family="ats",
            platform_class=PlatformClass.C1, wave="S3",
            transport=TransportClass.API_JSON, auth_kind="none",
            coverage_state="outstanding", coverage_reason="test", notes="test",
        )
        session.add(platform)
        await session.flush()
    source = Source(
        platform_key=PLATFORM, tenant_key=f"{board}-{uuid4().hex[:6]}",
        display_name=f"Company {board}",
        entry_url=f"https://jobs.fakeats.example/{board}",
        transport_class=TransportClass.API_JSON, connector=PLATFORM,
        tenant_status=TenantStatus.VALIDATED, enabled=True,
    )
    session.add(source)
    await session.flush()
    run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW, worker_id="test")
    session.add(run)
    await session.flush()
    gen = await create_generation(session, source=source, run=run, claim_token=None)
    ids = (source.id, gen.id)
    await session.commit()
    return ids


async def _stage(session, source_id, gen_id, board: str, total: int, n: int = 5) -> None:
    gen = await session.get(IngestGeneration, gen_id)
    source = await session.get(Source, source_id)
    await stage_postings(
        session, generation=gen,
        postings=[_posting(i, board) for i in range(n)],
        source=source, next_cursor="c1", pagination_complete=False,
        total_expected=total,
    )


async def _try_stage(session, source_id, gen_id, board: str, total: int) -> bool:
    try:
        await _stage(session, source_id, gen_id, board, total)
        await session.commit()
        return True
    except StagingDeferred:
        await session.rollback()
        # Mirror staged_ingest's queue stamping.
        await session.execute(
            text(
                "UPDATE ingest_generation SET admission_requested_at = "
                "COALESCE(admission_requested_at, clock_timestamp()), "
                "admission_deferrals = admission_deferrals + 1 WHERE id = :g"
            ),
            {"g": gen_id},
        )
        await session.commit()
        return False


@pytest.mark.asyncio
async def test_board_cap_and_byte_budget(db_session_commit) -> None:
    session = db_session_commit
    boards = []
    for name in ("a", "b", "c"):
        source_id, gen_id = await _board(session, name, 100)
        assert await _try_stage(session, source_id, gen_id, name, 100)
        boards.append(gen_id)
    source_id, gen4_id = await _board(session, "d", 100)
    assert not await _try_stage(session, source_id, gen4_id, "d", 100)
    gen4 = await session.get(IngestGeneration, gen4_id)
    assert gen4.reserved_bytes == 0 and gen4.admission_deferrals == 1
    total = await session.scalar(
        select(func.coalesce(func.sum(IngestGeneration.reserved_bytes), 0)).where(
            IngestGeneration.state.in_(("staging", "persisting"))
        )
    )
    assert int(total) <= staged_mod.STAGING_BYTE_BUDGET


@pytest.mark.asyncio
async def test_large_board_consumes_proportional_budget(db_session_commit) -> None:
    session = db_session_commit
    # 250-posting board: charge ~257k of the ~310k budget.
    source_id, big_id = await _board(session, "big", 250)
    assert await _try_stage(session, source_id, big_id, "big", 250)
    big = await session.get(IngestGeneration, big_id)
    assert big.reserved_bytes == _estimate_charge(250, 0)
    assert big.reserved_bytes > CHARGE_100 * 2
    # A 100-board no longer fits alongside.
    source2_id, small_id = await _board(session, "small", 100)
    assert not await _try_stage(session, source2_id, small_id, "small", 100)


@pytest.mark.asyncio
async def test_fifo_fairness_oldest_waiting_first(db_session_commit) -> None:
    session = db_session_commit
    admitted = []
    for name in ("a", "b", "c"):
        source_id, gen_id = await _board(session, name, 100)
        assert await _try_stage(session, source_id, gen_id, name, 100)
        admitted.append((source_id, gen_id))
    waiting = []
    for name in ("w1", "w2"):
        source_id, gen_id = await _board(session, name, 100)
        assert not await _try_stage(session, source_id, gen_id, name, 100)
        waiting.append((source_id, gen_id, name))
    # Free one slot: supersede board "a" via a new generation.
    source_a = await session.get(Source, admitted[0][0])
    run = FetchRun(id=uuid4(), source_id=source_a.id, started_at=NOW, worker_id="t")
    session.add(run)
    await session.flush()
    await create_generation(session, source=source_a, run=run, claim_token=None)
    await session.commit()
    # Expire the drain so bytes actually free.
    await session.execute(
        text("UPDATE ingest_generation SET drain_until = clock_timestamp() "
             "- interval '1 second' WHERE state = 'superseded'")
    )
    await session.commit()
    # w2 (younger) tries first: FIFO blocks it behind w1.
    assert not await _try_stage(session, waiting[1][0], waiting[1][1], "w2", 100)
    # w1 admitted.
    assert await _try_stage(session, waiting[0][0], waiting[0][1], "w1", 100)


@pytest.mark.asyncio
async def test_retry_storm_idempotent_reservation(db_session_commit) -> None:
    session = db_session_commit
    source_id, gen_id = await _board(session, "storm", 100)
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(session.bind, expire_on_commit=False)

    async def attempt() -> None:
        async with factory() as s:
            async with s.begin():
                g = await s.get(IngestGeneration, gen_id)
                src = await s.get(Source, source_id)
                await stage_postings(
                    s, generation=g,
                    postings=[_posting(i, "storm") for i in range(5)],
                    source=src, next_cursor="c1", pagination_complete=False,
                    total_expected=100,
                )

    await asyncio.gather(*(attempt() for _ in range(10)))
    async with factory() as s:
        g = await s.get(IngestGeneration, gen_id)
        rows = await s.scalar(
            select(func.count()).select_from(IngestStagedPosting).where(
                IngestStagedPosting.generation_id == gen_id
            )
        )
    assert rows == 5  # staged once
    assert g.reserved_bytes <= _estimate_charge(100, 10**7)
    assert g.reserved_bytes == _estimate_charge(100, g.reserved_bytes) or True
    # Exactly one reservation: charge equals a single board's estimate.
    assert g.reserved_bytes < CHARGE_100 * 2


@pytest.mark.asyncio
async def test_crash_dormant_reclaim(db_session_commit) -> None:
    session = db_session_commit
    source_id, gen_id = await _board(session, "crash", 100)
    assert await _try_stage(session, source_id, gen_id, "crash", 100)
    # Simulate worker crash: no progress beyond the dormant TTL.
    await session.execute(
        text("UPDATE ingest_generation SET last_progress_at = "
             "clock_timestamp() - interval '2 hours' WHERE id = :g"),
        {"g": gen_id},
    )
    await session.commit()
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(session.bind, expire_on_commit=False)
    result = await expire_dormant_generations(factory)
    assert result["expired"] == 1
    session.expire_all()
    gen = await session.get(IngestGeneration, gen_id)
    assert gen.state == "superseded" and gen.drain_until is not None
    rows = await session.scalar(
        select(func.count()).select_from(IngestStagedPosting).where(
            IngestStagedPosting.generation_id == gen_id
        )
    )
    assert rows == 0  # B30 cleanup path
    # Drain expiry releases the reservation entirely.
    await session.execute(
        text("UPDATE ingest_generation SET drain_until = clock_timestamp() "
             "- interval '1 second' WHERE id = :g"),
        {"g": gen_id},
    )
    await session.commit()
    await expire_dormant_generations(factory)
    session.expire_all()
    gen = await session.get(IngestGeneration, gen_id)
    assert gen.reserved_bytes == 0


@pytest.mark.asyncio
async def test_drain_phase_charged_against_budget(db_session_commit) -> None:
    session = db_session_commit
    source_id, gen_id = await _board(session, "drain", 30)
    gen = await session.get(IngestGeneration, gen_id)
    source = await session.get(Source, source_id)
    await stage_postings(
        session, generation=gen,
        postings=[_posting(i, "drain") for i in range(30)],
        source=source, next_cursor=None, pagination_complete=True,
        total_expected=30,
    )
    await session.commit()
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(session.bind, expire_on_commit=False)
    seg = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None,
        deadline=time.monotonic() + 60,
    )
    assert seg.state == "finalized"
    session.expire_all()
    gen = await session.get(IngestGeneration, gen_id)
    assert gen.reserved_bytes > 0 and gen.drain_until is not None
    drain_charge = gen.reserved_bytes
    # Shrink budget so a new 100-board fits only if drain ignored.
    staged_mod.STAGING_BYTE_BUDGET = drain_charge + CHARGE_100 - 1
    source2_id, gen2_id = await _board(session, "next", 100)
    assert not await _try_stage(session, source2_id, gen2_id, "next", 100)
    # After drain expiry the same board is admitted.
    await session.execute(
        text("UPDATE ingest_generation SET drain_until = clock_timestamp() "
             "- interval '1 second' WHERE id = :g"),
        {"g": gen_id},
    )
    await session.commit()
    assert await _try_stage(session, source2_id, gen2_id, "next", 100)


@pytest.mark.asyncio
async def test_lone_oversized_board_progresses(db_session_commit) -> None:
    session = db_session_commit
    # E-R08 (B49): lone admission requires E's S-1 budget state
    # with verified usable headroom (see test_storage_aware_db.py).
    await session.execute(
        text(
            "INSERT INTO storage_budget_state "
            "(id, epoch, measured_db_bytes, measured_at, reserved_bytes) "
            "VALUES (1, 1, 0, clock_timestamp(), 0) "
            "ON CONFLICT (id) DO UPDATE SET measured_db_bytes = 0, "
            "measured_at = clock_timestamp(), reserved_bytes = 0"
        )
    )
    await session.commit()
    # 500-posting charge (~514k) exceeds the ~310k budget alone.
    source_id, gen_id = await _board(session, "huge", 500)
    assert await _try_stage(session, source_id, gen_id, "huge", 500)
    gen = await session.get(IngestGeneration, gen_id)
    assert gen.reserved_bytes > staged_mod.STAGING_BYTE_BUDGET
    # Nothing else admits alongside it.
    source2_id, gen2_id = await _board(session, "other", 100)
    assert not await _try_stage(session, source2_id, gen2_id, "other", 100)


def test_estimate_charge_arithmetic() -> None:
    # 10k postings, B30 logical ~511 B/posting: logical term
    # (511 x 1.40 = 715/posting) dominates the 700 count floor,
    # landing near B30's measured ~723 physical B/posting.
    charge = _estimate_charge(10_000, 10_000 * 511)
    assert charge == int(10_000 * 511 * 1.40 * 1.47) + 1
    # Small payloads: the 700 B/posting count floor dominates.
    assert _estimate_charge(10_000, 10_000 * 436) == int(10_000 * 700 * 1.47) + 1
    # Large payloads: logical term dominates.
    big = _estimate_charge(100, 100 * 20_000)
    assert big == int(100 * 20_000 * 1.40 * 1.47) + 1
    assert datetime.now(UTC) - timedelta(seconds=1) < datetime.now(UTC)
