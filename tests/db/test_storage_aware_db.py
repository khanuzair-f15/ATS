"""Storage-aware lone-board admission tests (E-R08; B48, aligned B49).

B49 consumes Track E's landed S-1 contract: lone admission is an
atomic E reservation (storage_admission.reserve_lone_board) under
the budget lock (position 1), committed before B's staging-bound
lock (position 4); the binding cap is remaining headroom to the
340 MiB usable budget. Covers: usable-headroom gating across
resident sizes, storage_headroom vs oversized_blocked distinction,
accounting_stale fail-closed (missing/stale/drifted), lock-order
audit (budget lock before staging lock), competing-worker
no-double-reserve, unknown-size growth revalidation, release on
supersede/finalize paths, progress after corpus drains, and the
persistent non-fit boundary report. Disposable PostgreSQL only;
resident sizes are seeded through E's storage_budget_state
singleton. B charge/posting ~= 1029 B.
"""
from __future__ import annotations

import asyncio
import json as _json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.connectors.base import RawPosting
from jobindex.db import staged as staged_mod
from jobindex.db import storage_admission as sa_mod
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.models import FetchRun, IngestGeneration, Platform, Source
from jobindex.db.staged import (
    StagingDeferred,
    _drain_lone_releases,
    _estimate_charge,
    _release_lone_for_generation,
    create_generation,
    generation_status,
    record_storage_deferral,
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
MIB = 1024 * 1024
CHARGE_PER_POSTING = 1029  # int(700 * 1.47)


@pytest.fixture(autouse=True)
async def _cleanup(db_session_commit):
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
            "job_occurrence, change_event, job, job_cluster, "
            "storage_admission_reservation, fetch_run, source, "
            "storage_budget_state CASCADE"
        )
    )
    # Restore the E-seeded S-1 singleton for other suites.
    await db_session_commit.execute(
        text(
            "INSERT INTO storage_budget_state "
            "(id, epoch, measured_db_bytes, measured_at) "
            "VALUES (1, 1, pg_database_size(current_database()), "
            "clock_timestamp())"
        )
    )
    await db_session_commit.commit()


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


async def _set_budget(session, resident_mib: float, *, age_s: float = 0.0) -> None:
    """Seed E's S-1 singleton (ledger-consistent: reserved = 0).

    PERF-2026-12-10-09: E resident excludes the staging relations,
    so measured_db_bytes is seeded as target resident + current
    staging-relation sizes; the effective resident the snapshot
    reports is then exactly resident_mib."""
    staging = int(
        await session.scalar(
            text(
                "SELECT COALESCE(pg_total_relation_size("
                "to_regclass('ingest_staged_posting')), 0)"
                " + COALESCE(pg_total_relation_size("
                "to_regclass('ingest_generation')), 0)"
            )
        )
        or 0
    )
    # Stamp the D-E-37 decomposition markers exactly as a real
    # measurement would: without them the canonical snapshot is
    # inexact and lone admission fails closed (then refresh
    # re-measures the real DB, defeating the seeded resident).
    from datetime import UTC as _UTC
    from datetime import datetime as _dt
    from datetime import timedelta as _td

    measured_at = _dt.now(_UTC) - _td(seconds=age_s)
    relation_bytes = {
        "_staging_bytes_at_measurement": staging,
        "_full_reconcile": {"at": measured_at.isoformat(), "epoch": 1},
    }
    await session.execute(
        text(
            "INSERT INTO storage_budget_state "
            "(id, epoch, measured_db_bytes, measured_at, reserved_bytes, relation_bytes) "
            "VALUES (1, 1, :r, :at, 0, CAST(:rb AS jsonb)) "
            "ON CONFLICT (id) DO UPDATE SET measured_db_bytes = :r, "
            "measured_at = :at, relation_bytes = CAST(:rb AS jsonb)"
        ),
        {
            "r": int(resident_mib * MIB) + staging,
            "at": measured_at,
            "rb": _json.dumps(relation_bytes),
        },
    )
    await session.commit()


async def _expected_supported_max(session, outstanding_mib: float = 0.0) -> int:
    """E's supported-max arithmetic against the live snapshot.

    PERF-2026-12-10-09: resident excludes staging relations, whose
    size shifts by pages as test rows are created; deriving the
    expectation from the snapshot keeps the assertion exact
    without assuming a frozen staging size."""
    from jobindex.db.storage_admission import storage_footprint_snapshot

    snap = await storage_footprint_snapshot(session)
    assert snap is not None
    headroom = 340 * MIB - snap.resident_bytes - int(outstanding_mib * MIB)
    return headroom // CHARGE_PER_POSTING


async def _add_outstanding(session, source_id, mib: float) -> None:
    """One active E reservation (ledger-consistent outstanding)."""
    await session.execute(
        text(
            "INSERT INTO storage_admission_reservation "
            "(source_id, worker_id, claim_token, state, epoch, "
            "est_new_jobs, est_new_occurrences, est_bytes, "
            "created_at, expires_at) VALUES "
            "(:sid, 'test-outstanding', 'tok', 'active', 1, 1, 1, :b, "
            "clock_timestamp(), clock_timestamp() + interval '300 seconds')"
        ),
        {"sid": source_id, "b": int(mib * MIB)},
    )
    await session.execute(
        text(
            "UPDATE storage_budget_state SET reserved_bytes = reserved_bytes + :b "
            "WHERE id = 1"
        ),
        {"b": int(mib * MIB)},
    )
    await session.commit()


async def _board(session, board: str):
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


async def _try_stage(session, source_id, gen_id, board: str, total: int | None,
                     start: int = 0) -> StagingDeferred | None:
    gen = await session.get(IngestGeneration, gen_id)
    source = await session.get(Source, source_id)
    try:
        await stage_postings(
            session, generation=gen,
            postings=[_posting(i, board) for i in range(start, start + 5)],
            source=source, next_cursor="c1", pagination_complete=False,
            total_expected=total,
        )
        await session.commit()
        return None
    except StagingDeferred as deferred:
        await session.rollback()
        return deferred


async def _reserved(session, gen_id) -> int:
    gen = await session.get(IngestGeneration, gen_id)
    await session.refresh(gen)
    return gen.reserved_bytes


async def _e_reserved_bytes(session) -> int:
    return int(
        await session.scalar(
            text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
        )
        or 0
    )


async def _active_e_reservations(session) -> int:
    return int(
        await session.scalar(
            text(
                "SELECT count(*) FROM storage_admission_reservation "
                "WHERE state = 'active'"
            )
        )
        or 0
    )


# --- Usable-headroom (340 MiB) gating across resident sizes ---

@pytest.mark.parametrize("resident_mib", [50, 200])
@pytest.mark.parametrize("board_size", [25_000, 40_000, 60_000, 100_000])
async def test_lone_boards_admitted_with_headroom(db_session_commit, resident_mib, board_size):
    await _set_budget(db_session_commit, resident_mib)
    src, gen = await _board(db_session_commit, f"b{board_size}")
    deferred = await _try_stage(db_session_commit, src, gen, f"b{board_size}", board_size)
    assert deferred is None
    assert await _reserved(db_session_commit, gen) > 0
    if board_size > 30_570:  # lone path holds an E token
        assert await _active_e_reservations(db_session_commit) == 1
        assert await _e_reserved_bytes(db_session_commit) == _estimate_charge(board_size, 0)


@pytest.mark.parametrize(
    "board_size,admitted",
    [(25_000, True), (40_000, True), (60_000, False), (100_000, False)],
)
async def test_near_capacity_boundary(db_session_commit, board_size, admitted):
    # Resident 290 MiB: usable headroom 50 MiB (340 cap, not 400).
    # 40k charge 39.25 MiB fits; 60k (58.88) cannot fit even with
    # zero outstanding -> oversized_blocked. 25k is in-envelope.
    await _set_budget(db_session_commit, 290)
    src, gen = await _board(db_session_commit, f"nc{board_size}")
    deferred = await _try_stage(db_session_commit, src, gen, f"nc{board_size}", board_size)
    if admitted:
        assert deferred is None
        assert await _reserved(db_session_commit, gen) > 0
    else:
        assert deferred is not None
        assert deferred.reason == "oversized_blocked"
        assert await _reserved(db_session_commit, gen) == 0
        assert deferred.supported_max_postings == await _expected_supported_max(db_session_commit)
        assert await _active_e_reservations(db_session_commit) == 0


async def test_outstanding_reservations_counted(db_session_commit):
    # Resident 250 + E outstanding 60: usable headroom 30 MiB <
    # 40k charge 39.25, but fits if outstanding clears (90 MiB)
    # -> storage_headroom (retryable), not oversized_blocked.
    await _set_budget(db_session_commit, 250)
    src, gen = await _board(db_session_commit, "out40k")
    await _add_outstanding(db_session_commit, src, 60)
    deferred = await _try_stage(db_session_commit, src, gen, "out40k", 40_000)
    assert deferred is not None and deferred.reason == "storage_headroom"
    assert deferred.supported_max_postings == await _expected_supported_max(db_session_commit, 60)


# --- accounting_stale fail-closed (lone path only) ---

async def test_missing_budget_defers_lone_only(db_session_commit):
    await db_session_commit.execute(text("DELETE FROM storage_budget_state"))
    await db_session_commit.commit()
    src, gen = await _board(db_session_commit, "lone40k")
    deferred = await _try_stage(db_session_commit, src, gen, "lone40k", 40_000)
    assert deferred is not None and deferred.reason == "accounting_stale"
    # In-envelope board continues without S-1 accounting.
    src2, gen2 = await _board(db_session_commit, "env25k")
    assert await _try_stage(db_session_commit, src2, gen2, "env25k", 25_000) is None


async def test_stale_budget_refreshes_and_admits(db_session_commit):
    # B55 cadence resolution: a stale (>120 s) snapshot triggers
    # E's on-demand measurement refresh and one retry; the bound
    # is not relaxed -- the measurement is genuinely fresh.
    await _set_budget(
        db_session_commit, 50, age_s=sa_mod.LONE_SNAPSHOT_STALE_AFTER_S + 60
    )
    src, gen = await _board(db_session_commit, "stale60k")
    assert await _try_stage(db_session_commit, src, gen, "stale60k", 60_000) is None
    age = await db_session_commit.scalar(
        text(
            "SELECT extract(epoch FROM clock_timestamp() - measured_at) "
            "FROM storage_budget_state WHERE id = 1"
        )
    )
    assert float(age) <= sa_mod.LONE_SNAPSHOT_STALE_AFTER_S


async def test_drifted_budget_refresh_heals(db_session_commit):
    # B55: counter drift > 1 MiB makes the snapshot unreliable;
    # the on-demand refresh recomputes the counter from the
    # ledger (E reconcile semantics) and admission proceeds on
    # the healed accounting. Missing-budget still fails closed
    # (test_missing_budget_defers_lone_only).
    await _set_budget(db_session_commit, 50)
    await db_session_commit.execute(
        text("UPDATE storage_budget_state SET reserved_bytes = :b WHERE id = 1"),
        {"b": 5 * MIB},
    )
    await db_session_commit.commit()
    src, gen = await _board(db_session_commit, "drift60k")
    assert await _try_stage(db_session_commit, src, gen, "drift60k", 60_000) is None
    assert await _e_reserved_bytes(db_session_commit) == _estimate_charge(60_000, 0)


# --- Lock order 1 -> 4 audit + competing workers ---

async def test_lock_order_budget_before_staging(db_session_commit, monkeypatch):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "order")
    events: list[str] = []
    real_reserve = sa_mod.reserve_lone_board
    real_lock = staged_mod._staging_lock

    async def spy_reserve(*args, **kwargs):
        events.append("budget_reserve")
        return await real_reserve(*args, **kwargs)

    async def spy_lock(session):
        events.append("staging_lock")
        return await real_lock(session)

    monkeypatch.setattr(sa_mod, "reserve_lone_board", spy_reserve)
    monkeypatch.setattr(staged_mod, "_staging_lock", spy_lock)
    assert await _try_stage(db_session_commit, src, gen, "order", 60_000) is None
    assert events.index("budget_reserve") < events.index("staging_lock")


async def test_competing_workers_single_reservation(db_session_commit, db_engine):
    await _set_budget(db_session_commit, 290)  # usable 50 MiB: one 40k fits
    src_a, gen_a = await _board(db_session_commit, "raceA")
    src_b, gen_b = await _board(db_session_commit, "raceB")
    # Dedicated pool: each worker holds a staging connection plus
    # E's reserve connection concurrently (fixture pool is 2).
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(db_engine.url, pool_size=8, max_overflow=0)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def attempt(src, gen, board):
        async with factory() as session:
            return await _try_stage(session, src, gen, board, 40_000)

    results = await asyncio.wait_for(
        asyncio.gather(attempt(src_a, gen_a, "raceA"), attempt(src_b, gen_b, "raceB")),
        timeout=30,
    )
    admitted = [r for r in results if r is None]
    deferred = [r for r in results if r is not None]
    assert len(admitted) == 1 and len(deferred) == 1
    assert deferred[0].reason == "storage_headroom"
    # No double-reserve: E counter holds exactly one board's peak.
    assert await _active_e_reservations(db_session_commit) == 1
    assert await _e_reserved_bytes(db_session_commit) == _estimate_charge(40_000, 0)


# --- Unknown-size growth revalidation ---

async def test_unknown_size_growth_revalidates(db_session_commit):
    await _set_budget(db_session_commit, 290)  # usable headroom 50 MiB
    src, gen = await _board(db_session_commit, "grow")
    # Unknown size: default estimate 10k admitted in-envelope.
    assert await _try_stage(db_session_commit, src, gen, "grow", None) is None
    # Refinement to 40k: growth past envelope, usable headroom fits.
    assert await _try_stage(db_session_commit, src, gen, "grow", 40_000, start=5) is None
    peak40 = await _e_reserved_bytes(db_session_commit)
    assert peak40 == _estimate_charge(40_000, 0)
    # Refinement to 60k: cannot fit even cleared -> oversized_blocked.
    deferred = await _try_stage(db_session_commit, src, gen, "grow", 60_000, start=10)
    assert deferred is not None and deferred.reason == "oversized_blocked"
    # Existing E charge retained untouched (no partial growth,
    # no double-charge, no release).
    assert await _e_reserved_bytes(db_session_commit) == peak40
    assert await _active_e_reservations(db_session_commit) == 1
    assert await _reserved(db_session_commit, gen) >= _estimate_charge(40_000, 0) - 1


# --- Release paths ---

async def test_release_on_supersede(db_session_commit, db_engine):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "sup")
    assert await _try_stage(db_session_commit, src, gen, "sup", 60_000) is None
    assert await _active_e_reservations(db_session_commit) == 1
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    source = await db_session_commit.get(Source, src)
    run = FetchRun(id=uuid4(), source_id=src, started_at=NOW, worker_id="test2")
    db_session_commit.add(run)
    await db_session_commit.flush()
    await create_generation(
        db_session_commit, source=source, run=run, claim_token=None
    )
    await db_session_commit.commit()
    await _drain_lone_releases(factory, db_session_commit)
    assert await _active_e_reservations(db_session_commit) == 0
    assert await _e_reserved_bytes(db_session_commit) == 0


async def test_release_for_generation(db_session_commit, db_engine):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "rel")
    assert await _try_stage(db_session_commit, src, gen, "rel", 60_000) is None
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    await _release_lone_for_generation(factory, gen)
    assert await _active_e_reservations(db_session_commit) == 0
    assert await _e_reserved_bytes(db_session_commit) == 0
    gen_row = await db_session_commit.get(IngestGeneration, gen)
    await db_session_commit.refresh(gen_row)
    assert gen_row.lone_reservation_id is None
    # Exactly-once: second release is a no-op.
    await _release_lone_for_generation(factory, gen)
    assert await _e_reserved_bytes(db_session_commit) == 0


# --- Eventual progress when corpus drains ---

async def test_progress_after_corpus_drains(db_session_commit):
    await _set_budget(db_session_commit, 290)
    src, gen = await _board(db_session_commit, "drain60k")
    deferred = await _try_stage(db_session_commit, src, gen, "drain60k", 60_000)
    assert deferred is not None and deferred.reason == "oversized_blocked"
    # Retention frees resident corpus (fresh reconciliation).
    await _set_budget(db_session_commit, 250)
    assert await _try_stage(db_session_commit, src, gen, "drain60k", 60_000) is None
    assert await _reserved(db_session_commit, gen) > 0


# --- Persistent non-fit boundary reports ---

async def test_oversized_blocked_boundary_report(db_session_commit, db_engine):
    await _set_budget(db_session_commit, 290)
    src, gen = await _board(db_session_commit, "nonfit")
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    deferred = await _try_stage(db_session_commit, src, gen, "nonfit", 100_000)
    assert deferred is not None and deferred.reason == "oversized_blocked"
    await record_storage_deferral(factory, gen, deferred)
    status = await generation_status(db_session_commit, gen)
    assert status is not None
    assert status["storage_blocked_reason"] == "oversized_blocked"
    assert status["storage_coverage_limited"] is True
    assert status["storage_supported_max_postings"] == (
        await _expected_supported_max(db_session_commit)
    )
    assert len(status["storage_alternatives"]) >= 2
    assert status["next_retry_at"] is not None
    # Bounded cadence: immediate retry returns the deferral
    # without a new admission attempt (count unchanged).
    deferred = await _try_stage(db_session_commit, src, gen, "nonfit", 100_000)
    assert deferred is not None and deferred.reason == "oversized_blocked"
    await record_storage_deferral(factory, gen, deferred)
    status2 = await generation_status(db_session_commit, gen)
    assert status2["storage_deferrals"] == status["storage_deferrals"]
    # No silent starvation of others: an in-envelope board behind
    # the parked generation still progresses.
    src2, gen2 = await _board(db_session_commit, "behind")
    assert await _try_stage(db_session_commit, src2, gen2, "behind", 5_000) is None


async def test_storage_headroom_persistent_after_attempts(db_session_commit, db_engine):
    await _set_budget(db_session_commit, 250)
    src, gen = await _board(db_session_commit, "hrnonfit")
    await _add_outstanding(db_session_commit, src, 60)
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    for _ in range(staged_mod.STORAGE_NONFIT_ATTEMPTS):
        deferred = await _try_stage(db_session_commit, src, gen, "hrnonfit", 40_000)
        assert deferred is not None and deferred.reason == "storage_headroom"
        await record_storage_deferral(factory, gen, deferred)
    status = await generation_status(db_session_commit, gen)
    assert status is not None
    assert status["storage_blocked_reason"] == "storage_headroom_persistent"
    assert status["storage_supported_max_postings"] == (
        await _expected_supported_max(db_session_commit, 60)
    )
    assert status["next_retry_at"] is not None


async def test_retry_storm_single_reservation(db_session_commit):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "storm")
    for _ in range(5):
        assert await _try_stage(db_session_commit, src, gen, "storm", 60_000) is None
    # One E reservation, revalidated in place (never double-charged).
    assert await _active_e_reservations(db_session_commit) == 1
    assert await _e_reserved_bytes(db_session_commit) == _estimate_charge(60_000, 0)
    rows = (
        await db_session_commit.execute(
            select(IngestGeneration.reserved_bytes).where(IngestGeneration.id == gen)
        )
    ).all()
    assert len(rows) == 1  # one reservation per generation, idempotent
