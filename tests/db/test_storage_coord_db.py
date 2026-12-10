"""Storage-coordination completion tests (E-R08; B55).

Covers Uzair Decision 4 (2026-12-09) B-side items:
(1) admission/growth path audit regressions -- deferrals from
    _admit_staging carry the committed E lone token so the
    deferral stamp persists it (no orphaned reservation held to
    TTL); charge growth beyond the token defers and the retry
    revalidates the same token.
(2) cadence resolution -- on-demand footprint refresh admits
    lone boards between E's 300 s reconciliations without
    relaxing the 120 s freshness bound; refresh is a no-op when
    fresh; active reservations survive the epoch carry.
(3) blocked-generation reclamation -- storage-blocked
    generations with no progress are superseded by the sweep
    (capacity returned, staged payloads deleted, drain charge,
    lone token released, boundary report kept as audit, no
    closures); progressing generations are exempt.
Disposable PostgreSQL only.
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.connectors.base import RawPosting
from jobindex.db import staged as staged_mod
from jobindex.db import storage_admission as sa_mod
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.models import FetchRun, IngestGeneration, Platform, Source
from jobindex.db.staged import (
    StagingDeferred,
    _estimate_charge,
    create_generation,
    expire_dormant_generations,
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
    # Stamp the D-E-37 decomposition markers exactly as a real
    # measurement would (see test_storage_aware_db._set_budget).
    import json as _json
    from datetime import UTC as _UTC
    from datetime import datetime as _dt
    from datetime import timedelta as _td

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
    gen = await create_generation(session, source=source, run=run, claim_token=uuid4())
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


async def _epoch(session) -> int:
    return int(
        await session.scalar(
            text("SELECT epoch FROM storage_budget_state WHERE id = 1")
        )
    )


# --- (2) Cadence: on-demand refresh between reconciliations ---

async def test_refresh_admits_between_cadences(db_session_commit):
    # Snapshot age 200 s: past the 120 s lone bound, inside E's
    # 300 s reconcile cadence. Admission must succeed via the
    # on-demand refresh, with the epoch rolled exactly once.
    await _set_budget(db_session_commit, 50, age_s=200)
    src, gen = await _board(db_session_commit, "cad60k")
    assert await _try_stage(db_session_commit, src, gen, "cad60k", 60_000) is None
    assert await _epoch(db_session_commit) == 2
    assert await _active_e_reservations(db_session_commit) == 1


async def test_refresh_noop_when_fresh(db_session_commit, db_engine):
    await _set_budget(db_session_commit, 50)
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    context = sa_mod.AdmissionContext(
        session_factory=factory, worker_id="t", claim_token="tok"
    )
    snapshot = await sa_mod.refresh_lone_footprint(context)
    assert snapshot is not None
    assert await _epoch(db_session_commit) == 1  # no epoch roll


async def test_refresh_carries_active_reservations(db_session_commit, db_engine):
    # Admit a lone board, age the snapshot past the bound, then
    # grow the same board: refresh carries its reservation to
    # the new epoch and revalidation succeeds against it; the
    # reservation is counted exactly once throughout.
    await _set_budget(db_session_commit, 50)
    src1, gen1 = await _board(db_session_commit, "carry1")
    assert await _try_stage(db_session_commit, src1, gen1, "carry1", 40_000) is None
    await db_session_commit.execute(
        text(
            "UPDATE storage_budget_state SET measured_at = "
            "clock_timestamp() - make_interval(secs => 200) WHERE id = 1"
        )
    )
    await db_session_commit.commit()
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    context = sa_mod.AdmissionContext(
        session_factory=factory, worker_id="t", claim_token="tok"
    )
    snapshot = await sa_mod.refresh_lone_footprint(context)
    assert snapshot is not None and snapshot.epoch == 2
    assert await _active_e_reservations(db_session_commit) == 1
    reserved = int(
        await db_session_commit.scalar(
            text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
        )
    )
    assert reserved == _estimate_charge(40_000, 0)
    # Growth revalidates the carried token at the new peak.
    assert await _try_stage(
        db_session_commit, src1, gen1, "carry1", 45_000, start=5
    ) is None
    assert await _active_e_reservations(db_session_commit) == 1
    reserved = int(
        await db_session_commit.scalar(
            text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
        )
    )
    assert reserved == _estimate_charge(45_000, 0)


# --- (1) Path audit: deferrals carry the E token ---

async def test_boards_full_deferral_persists_token(db_session_commit, db_engine):
    # Three in-envelope boards fill the board cap; a lone board's
    # Phase B token is committed, Phase C defers on the board
    # cap. The deferral must carry the token so the stamp
    # persists it -- the reservation is then revalidated on
    # retry, not orphaned to TTL.
    await _set_budget(db_session_commit, 50)
    for i in range(3):
        src, gen = await _board(db_session_commit, f"fill{i}")
        assert await _try_stage(db_session_commit, src, gen, f"fill{i}", 1_000) is None
    src, gen = await _board(db_session_commit, "lone60k")
    deferred = await _try_stage(db_session_commit, src, gen, "lone60k", 60_000)
    assert deferred is not None and deferred.reason == "concurrency-deferred"
    assert deferred.lone_reservation_id is not None
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    await record_storage_deferral(factory, gen, deferred)
    gen_row = await db_session_commit.get(IngestGeneration, gen)
    await db_session_commit.refresh(gen_row)
    assert gen_row.lone_reservation_id == deferred.lone_reservation_id
    assert await _active_e_reservations(db_session_commit) == 1


async def test_charge_growth_beyond_token_defers_then_revalidates(
    db_session_commit, db_engine, monkeypatch
):
    # Simulate Phase C charge growth beyond the Phase B token
    # (estimate grows between the unlocked read and the locked
    # recompute): admission defers carrying the token; the
    # retry revalidates the same reservation at the grown peak.
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "grow60k")
    real_estimate = staged_mod._estimate_charge
    calls = {"n": 0}

    def growing_estimate(count_est: int, logical_bytes: int) -> int:
        calls["n"] += 1
        base = real_estimate(count_est, logical_bytes)
        return base if calls["n"] == 1 else base + 5 * MIB

    monkeypatch.setattr(staged_mod, "_estimate_charge", growing_estimate)
    deferred = await _try_stage(db_session_commit, src, gen, "grow60k", 60_000)
    assert deferred is not None
    assert deferred.lone_reservation_id is not None
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    await record_storage_deferral(factory, gen, deferred)
    monkeypatch.setattr(staged_mod, "_estimate_charge", real_estimate)
    assert await _try_stage(db_session_commit, src, gen, "grow60k", 60_000) is None
    assert await _active_e_reservations(db_session_commit) == 1


# --- (3) Blocked-generation reclamation ---

async def _make_storage_blocked(session, gen_id, *, deferrals: int,
                                progress_age_s: float = 0.0) -> None:
    await session.execute(
        text(
            "UPDATE ingest_generation SET "
            "storage_blocked_reason = 'storage_headroom_persistent', "
            "storage_deferrals = :d, storage_supported_max = 50951, "
            "last_progress_at = clock_timestamp() - make_interval(secs => :age) "
            "WHERE id = :g"
        ),
        {"d": deferrals, "age": progress_age_s, "g": gen_id},
    )
    await session.commit()


async def test_blocked_generation_reclaimed_at_deferral_bound(
    db_session_commit, db_engine
):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "blocked")
    assert await _try_stage(db_session_commit, src, gen, "blocked", 60_000) is None
    assert await _active_e_reservations(db_session_commit) == 1
    await _make_storage_blocked(
        db_session_commit, gen,
        deferrals=staged_mod.STORAGE_BLOCKED_MAX_DEFERRALS,
    )
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    result = await expire_dormant_generations(factory)
    assert result["expired"] >= 1
    gen_row = await db_session_commit.get(IngestGeneration, gen)
    await db_session_commit.refresh(gen_row)
    assert gen_row.state == "superseded"
    assert gen_row.drain_until is not None
    staged_n = int(
        await db_session_commit.scalar(
            text(
                "SELECT count(*) FROM ingest_staged_posting "
                "WHERE generation_id = :g"
            ),
            {"g": gen},
        )
        or 0
    )
    assert staged_n == 0
    # Lone token released post-commit; capacity returned.
    assert await _active_e_reservations(db_session_commit) == 0
    status = await generation_status(db_session_commit, gen)
    assert status is not None
    assert status["storage_reclaimed"] is True
    assert status["storage_supported_max_postings"] == 50951
    # No closures were evaluated: no job rows touched.
    jobs = int(
        await db_session_commit.scalar(text("SELECT count(*) FROM job")) or 0
    )
    assert jobs == 0
    # Capacity returns once the drain window passes (deleted
    # rows hold physical space until vacuum; B37 drain charge).
    await db_session_commit.execute(
        text(
            "UPDATE ingest_generation SET drain_until = "
            "clock_timestamp() - interval '1 second' WHERE id = :g"
        ),
        {"g": gen},
    )
    await db_session_commit.commit()
    # The source's next poll creates a fresh generation that stages.
    src2_gen = await _board(db_session_commit, "blocked")
    assert await _try_stage(
        db_session_commit, src2_gen[0], src2_gen[1], "blocked", 1_000
    ) is None


async def test_blocked_generation_reclaimed_at_retention_bound(
    db_session_commit, db_engine
):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "blockedold")
    assert await _try_stage(db_session_commit, src, gen, "blockedold", 1_000) is None
    await _make_storage_blocked(
        db_session_commit, gen, deferrals=3,
        progress_age_s=staged_mod.STORAGE_BLOCKED_RETENTION_S + 60,
    )
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    await expire_dormant_generations(factory)
    gen_row = await db_session_commit.get(IngestGeneration, gen)
    await db_session_commit.refresh(gen_row)
    assert gen_row.state == "superseded"


async def test_progressing_blocked_generation_not_reclaimed(
    db_session_commit, db_engine
):
    await _set_budget(db_session_commit, 50)
    src, gen = await _board(db_session_commit, "progressing")
    assert await _try_stage(db_session_commit, src, gen, "progressing", 1_000) is None
    await _make_storage_blocked(db_session_commit, gen, deferrals=3)
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    await expire_dormant_generations(factory)
    gen_row = await db_session_commit.get(IngestGeneration, gen)
    await db_session_commit.refresh(gen_row)
    assert gen_row.state in ("staging", "persisting")
