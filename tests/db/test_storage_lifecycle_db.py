"""B64 crash-recovery lifecycle tests (overnight §7).

SIGKILL mid-staging: staged rows and generation checkpoint must
agree (atomic stage transaction); dormant expiry then reclaims
capacity and a fresh board is admitted. Disposable PG only.
"""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import textwrap
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
from jobindex.db.models import (
    FetchRun,
    IngestGeneration,
    IngestStagedPosting,
    Platform,
    Source,
)
from jobindex.db.staged import create_generation, expire_dormant_generations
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
NOW = datetime(2026, 12, 10, tzinfo=UTC)

CHILD = textwrap.dedent("""
    import asyncio, os, sys
    sys.path.insert(0, "src")
    from datetime import UTC, datetime
    from jobindex.connectors.base import RawPosting
    from jobindex.db.staged import stage_postings
    from jobindex.db.url_policies import register_platform_policy
    from jobindex.db.url_security import SourceUrlPolicy
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    register_platform_policy("fakeats", SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"})))
    NOW = datetime(2026, 12, 10, tzinfo=UTC)
    def posting(i):
        return RawPosting(
            external_id=f"crash-job-{i}", title=f"Engineer {i % 500}",
            source_url=f"https://jobs.fakeats.example/crash/jobs/{i}",
            apply_urls=(f"https://jobs.fakeats.example/crash/jobs/{i}/apply",),
            description_html="<p>Build</p>", location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw="Company crash", employment_type_raw="Full-time",
            raw={"id": i})
    async def main():
        engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
        sm = async_sessionmaker(engine, expire_on_commit=False)
        gid = os.environ["B64_GEN_ID"]
        from uuid import UUID
        for chunk in range(20):
            async with sm() as s:
                from jobindex.db.models import IngestGeneration, Source
                gen = await s.get(IngestGeneration, UUID(gid))
                source = await s.get(Source, gen.source_id)
                await stage_postings(
                    s, generation=gen,
                    postings=[posting(chunk * 1000 + i) for i in range(1000)],
                    source=source, next_cursor=f"c{chunk}",
                    pagination_complete=False, total_expected=20000)
                await s.commit()
            print(f"chunk {chunk}", flush=True)
            await asyncio.sleep(0.4)
    asyncio.run(main())
""")


@pytest.fixture(autouse=True)
async def _cleanup(db_session_commit):
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE ingest_staged_posting, ingest_generation, "
            "job_enrichment, storage_admission_reservation, "
            "job_occurrence, change_event, job, job_cluster, fetch_run, "
            "source, storage_budget_state CASCADE"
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


async def _board(session, board: str):
    platform = await session.get(Platform, PLATFORM)
    if platform is None:
        platform = Platform(
            key=PLATFORM, display_name="Fake ATS", family="ats",
            platform_class=PlatformClass.C1, wave="S3",
            transport=TransportClass.API_JSON, auth_kind="none",
            coverage_state="outstanding", coverage_reason="test",
            notes="test",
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
    run = FetchRun(id=uuid4(), source_id=source.id, started_at=NOW,
                   worker_id="test")
    session.add(run)
    await session.commit()
    return source.id, run.id


async def test_sigkill_mid_staging_atomic_then_reclaimed(
    db_session_commit, db_engine
):
    sid, rid = await _board(db_session_commit, "crash")
    source = await db_session_commit.get(Source, sid)
    run = await db_session_commit.get(FetchRun, rid)
    gen = await create_generation(
        db_session_commit, source=source, run=run, claim_token=uuid4(),
    )
    await db_session_commit.commit()
    gid = gen.id

    env = dict(os.environ)
    env["B64_GEN_ID"] = str(gid)
    env.setdefault(
        "JOBINDEX_DATABASE_URL",
        "postgresql+asyncpg://jobindex@127.0.0.1:55511/"
        "jobindex_test_disposable",
    )
    proc = subprocess.Popen(  # noqa: S603, ASYNC220 - SIGKILL test needs a real child
        [sys.executable, "-c", CHILD], env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    # wait for at least 3 chunks, then SIGKILL mid-flight
    chunks = 0
    try:
        while chunks < 3:
            line = await asyncio.wait_for(
                asyncio.to_thread(proc.stdout.readline), timeout=60
            )
            if not line:
                break
            if line.startswith("chunk"):
                chunks += 1
    finally:
        proc.send_signal(signal.SIGKILL)
        proc.wait(timeout=30)

    await db_session_commit.rollback()
    db_session_commit.expire_all()
    gen = await db_session_commit.get(IngestGeneration, gid)
    staged = await db_session_commit.scalar(
        select(func.count()).select_from(IngestStagedPosting).where(
            IngestStagedPosting.generation_id == gid
        )
    )
    seen, reserved = (
        await db_session_commit.execute(
            select(IngestGeneration.seen_count,
                   IngestGeneration.reserved_bytes)
            .where(IngestGeneration.id == gid)
        )
    ).one()
    # atomicity: checkpoint seen_count == staged rows; whole chunks only
    assert staged == seen
    assert staged % 1000 == 0
    assert 3000 <= staged < 20000
    assert reserved > 0

    # backdate progress beyond dormant TTL -> sweep reclaims
    await db_session_commit.execute(
        text(
            "UPDATE ingest_generation SET last_progress_at = "
            "clock_timestamp() - interval '2 hours' WHERE id = :g"
        ),
        {"g": gid},
    )
    await db_session_commit.commit()
    from sqlalchemy.ext.asyncio import async_sessionmaker

    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    result = await expire_dormant_generations(factory)
    assert result  # sweep ran

    await db_session_commit.rollback()
    db_session_commit.expire_all()
    gen = await db_session_commit.get(IngestGeneration, gid)
    staged_after = await db_session_commit.scalar(
        select(func.count()).select_from(IngestStagedPosting).where(
            IngestStagedPosting.generation_id == gid
        )
    )
    assert staged_after == 0
    state, drain_until = (
        await db_session_commit.execute(
            select(IngestGeneration.state, IngestGeneration.drain_until)
            .where(IngestGeneration.id == gid)
        )
    ).one()
    assert state in ("superseded", "expired", "abandoned") or (
        drain_until is not None
    )

    # fresh board for same source stages successfully after reclaim
    from jobindex.connectors.base import RawPosting
    from jobindex.db.staged import stage_postings

    source = await db_session_commit.get(Source, sid)
    run = await db_session_commit.get(FetchRun, rid)
    gen2 = await create_generation(
        db_session_commit, source=source, run=run, claim_token=uuid4(),
    )
    await db_session_commit.commit()
    postings = [
        RawPosting(
            external_id=f"crash-job-{i}", title=f"Engineer {i}",
            source_url=f"https://jobs.fakeats.example/crash/jobs/{i}",
            apply_urls=(f"https://jobs.fakeats.example/crash/jobs/{i}/apply",),
            description_html="<p>Build</p>", location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw="Company crash", employment_type_raw="Full-time",
            raw={"id": i},
        )
        for i in range(50)
    ]
    await stage_postings(
        db_session_commit, generation=gen2, postings=postings,
        source=source, next_cursor=None, pagination_complete=True,
        total_expected=50,
    )
    await db_session_commit.commit()
    staged2 = await db_session_commit.scalar(
        select(func.count()).select_from(IngestStagedPosting).where(
            IngestStagedPosting.generation_id == gen2.id
        )
    )
    assert staged2 == 50


async def test_multi_board_growth_past_envelope_no_deadlock(
    db_session_commit, db_engine, monkeypatch
):
    """PERF-2026-12-10-07 regression: three admitted boards whose
    charges grow (logical term) past the aggregate envelope must
    still progress — the oldest grows under an E token, finalizes,
    and the others follow. Pre-fix Phase B reserved no token for
    in-envelope single charges and all three deferred forever."""
    import time

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from jobindex.connectors.base import RawPosting
    from jobindex.db import staged as staged_mod
    from jobindex.db.staged import (
        StagingDeferred,
        persist_next_segment,
        stage_postings,
    )

    def big_posting(i, board):
        return RawPosting(
            external_id=f"{board}-job-{i}",
            title=f"Engineer Role{i} Team{i % 97}",
            source_url=f"https://jobs.fakeats.example/{board}/jobs/{i}",
            apply_urls=(f"https://jobs.fakeats.example/{board}/jobs/{i}/apply",),
            description_html="<p>" + "x" * 2000 + "</p>",
            location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw=f"Company {board}",
            employment_type_raw="Full-time",
            raw={"id": i},
        )

    monkeypatch.setattr(staged_mod, "STAGING_MAX_BOARDS", 3)

    boards = []
    for name in ("g1", "g2", "g3"):
        sid, rid = await _board(db_session_commit, name)
        source = await db_session_commit.get(Source, sid)
        run = await db_session_commit.get(FetchRun, rid)
        tok = uuid4()
        gen = await create_generation(
            db_session_commit, source=source, run=run, claim_token=tok
        )
        await db_session_commit.commit()
        boards.append((name, sid, gen.id, tok))

    factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def stage_page(name, sid, gid, start):
        source = await db_session_commit.get(Source, sid)
        gen = await db_session_commit.get(IngestGeneration, gid)
        await stage_postings(
            db_session_commit, generation=gen,
            postings=[big_posting(i, name) for i in range(start, start + 100)],
            source=source, next_cursor=f"c{start}",
            pagination_complete=(start == 100), total_expected=200,
        )
        await db_session_commit.commit()

    async def drain(gid, tok):
        for _ in range(50):
            seg = await persist_next_segment(
                factory, generation_id=gid, claim_token=tok,
                deadline=time.monotonic() + 30,
            )
            if seg.state in ("finalized", "incomplete", "blocked",
                             "fenced"):
                return seg.state
        return "loop"

    # page 1 for all three (admitted), persist staged segments
    for name, sid, gid, _tok in boards:
        await stage_page(name, sid, gid, 0)
    # budget fits exactly the three page-1 charges; any page-2
    # growth (logical term doubles) exceeds the aggregate envelope
    db_session_commit.expire_all()
    gen0 = await db_session_commit.get(IngestGeneration, boards[0][2])
    monkeypatch.setattr(
        staged_mod, "STAGING_BYTE_BUDGET", gen0.reserved_bytes * 3 + 1000
    )
    for _name, _sid, gid, tok in boards:
        await drain(gid, tok)

    # page 2: growth past envelope. Bounded rounds of stage/persist
    # across boards must finalize all three (no deadlock).
    done = set()
    for _round in range(30):
        for name, sid, gid, tok in boards:
            if name in done:
                continue
            try:
                await stage_page(name, sid, gid, 100)
            except StagingDeferred:
                await db_session_commit.rollback()
            state = await drain(gid, tok)
            if state == "finalized":
                done.add(name)
        if len(done) == 3:
            break
    assert done == {"g1", "g2", "g3"}, f"deadlock: only {done} finalized"


async def test_expired_lone_reservation_re_reserves(
    db_session_commit, monkeypatch
):
    """PERF-2026-12-10-08 regression: a lone reservation that
    expires (TTL) mid-staging must be replaced by a fresh reserve
    on the next stage call, not wedge the board in
    accounting_stale forever."""
    from jobindex.connectors.base import RawPosting
    from jobindex.db import staged as staged_mod
    from jobindex.db.staged import stage_postings

    monkeypatch.setattr(staged_mod, "STAGING_BYTE_BUDGET", 100_000)

    def posting(i):
        return RawPosting(
            external_id=f"exp-job-{i}", title=f"Engineer Role{i}",
            source_url=f"https://jobs.fakeats.example/exp/jobs/{i}",
            apply_urls=(f"https://jobs.fakeats.example/exp/jobs/{i}/apply",),
            description_html="<p>" + "x" * 1500 + "</p>",
            location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw="Company exp", employment_type_raw="Full-time",
            raw={"id": i},
        )

    sid, rid = await _board(db_session_commit, "exp")
    source = await db_session_commit.get(Source, sid)
    run = await db_session_commit.get(FetchRun, rid)
    gen = await create_generation(
        db_session_commit, source=source, run=run, claim_token=uuid4()
    )
    await db_session_commit.commit()
    gid = gen.id

    await stage_postings(
        db_session_commit, generation=gen,
        postings=[posting(i) for i in range(50)], source=source,
        next_cursor="c1", pagination_complete=False, total_expected=100,
    )
    await db_session_commit.commit()
    first_res = await db_session_commit.scalar(
        select(IngestGeneration.lone_reservation_id).where(
            IngestGeneration.id == gid
        )
    )
    assert first_res is not None

    # lapse the TTL; E's sweep transitions it on next admission
    await db_session_commit.execute(
        text(
            "UPDATE storage_admission_reservation SET "
            "created_at = clock_timestamp() - interval '400 seconds', "
            "expires_at = clock_timestamp() - interval '1 second' "
            "WHERE id = :r"
        ),
        {"r": first_res},
    )
    await db_session_commit.commit()

    gen = await db_session_commit.get(IngestGeneration, gid)
    await stage_postings(
        db_session_commit, generation=gen,
        postings=[posting(i) for i in range(50, 100)], source=source,
        next_cursor=None, pagination_complete=True, total_expected=100,
    )
    await db_session_commit.commit()
    seen, new_res = (
        await db_session_commit.execute(
            select(IngestGeneration.seen_count,
                   IngestGeneration.lone_reservation_id)
            .where(IngestGeneration.id == gid)
        )
    ).one()
    assert seen == 100
    assert new_res is not None
    assert new_res != first_res


async def test_snapshot_resident_excludes_staging(db_session_commit):
    """PERF-2026-12-10-09 regression: the E footprint snapshot's
    resident_bytes excludes the staging relations (E S-1
    definition). Without the exclusion, growth revalidation of a
    partially staged lone board double-counts its staged bytes
    (in resident AND in the candidate peak) and falsely defers
    oversized_blocked while the real database total is far below
    the 340 MiB usable cap (bench B64: DB 188 MiB, lone 100k
    wedged at 98,000)."""
    from jobindex.connectors.base import RawPosting
    from jobindex.db.staged import stage_postings
    from jobindex.db.storage_admission import storage_footprint_snapshot

    def posting(i):
        return RawPosting(
            external_id=f"resexcl-job-{i}", title=f"Engineer Role{i}",
            source_url=f"https://jobs.fakeats.example/resexcl/jobs/{i}",
            apply_urls=(f"https://jobs.fakeats.example/resexcl/jobs/{i}/apply",),
            description_html="<p>Build</p>", location_raw="Austin, TX, US",
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw="Company resexcl", employment_type_raw="Full-time",
            raw={"id": i},
        )

    sid, rid = await _board(db_session_commit, "resexcl")
    source = await db_session_commit.get(Source, sid)
    run = await db_session_commit.get(FetchRun, rid)
    gen = await create_generation(
        db_session_commit, source=source, run=run, claim_token=uuid4()
    )
    await db_session_commit.commit()
    await stage_postings(
        db_session_commit, generation=gen,
        postings=[posting(i) for i in range(3000)],
        source=source, next_cursor="c1", pagination_complete=False,
        total_expected=3000,
    )
    await db_session_commit.commit()
    staging_bytes = int(
        await db_session_commit.scalar(
            text(
                "SELECT pg_total_relation_size('ingest_staged_posting')"
                " + pg_total_relation_size('ingest_generation')"
            )
        )
    )
    assert staging_bytes > 1_000_000
    # Canonical D-E-37 semantics: the migration-seeded budget row
    # has no staging decomposition marker, so its resident basis
    # is inexact (conservative). A genuine refresh stamps the
    # marker; the snapshot then excludes staging exactly.
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from jobindex.db.retention import AdmissionContext
    from jobindex.db.storage_admission import refresh_lone_footprint

    factory = async_sessionmaker(db_session_commit.bind, expire_on_commit=False)
    refreshed = await refresh_lone_footprint(
        AdmissionContext(session_factory=factory, worker_id="resexcl")
    )
    assert refreshed is not None and refreshed.resident_basis_exact
    measured = int(
        await db_session_commit.scalar(
            text("SELECT measured_db_bytes FROM storage_budget_state")
        )
    )
    snap = await storage_footprint_snapshot(db_session_commit)
    assert snap is not None
    assert snap.resident_bytes == max(0, measured - staging_bytes)
