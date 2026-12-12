"""DB tests for E-R08 storage-aware lone-board admission (Option (a)).

Real-commit fixtures: lone-board reserve/revalidate/release are
separate transactions serialized on the budget singleton, so
savepoint isolation cannot exercise them. Resident corpus sizes
are seeded through storage_budget_state.measured_db_bytes (the
S-1 size cache is the authoritative resident input by design);
board classes 25k/40k/60k/100k use the B37 charge formula.
Run serially (the singleton is shared state by design).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import Source
from jobindex.db import retention as retention_module
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    LoneDeferralReason,
    refresh_lone_footprint,
    release_lone_board,
    reserve_lone_board,
    revalidate_lone_board,
    staging_projected_peak_bytes,
    storage_footprint_snapshot,
)

pytestmark = pytest.mark.db

MIB = 1024 * 1024
NOW = datetime(2026, 12, 9, 22, 30, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _context(
    factory: async_sessionmaker[AsyncSession],
    *,
    worker_id: str = "w1",
    claim_token: str | None = None,
) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id=worker_id,
        claim_token=claim_token or f"tok-{worker_id}",
        config=AdmissionConfig(),
        approved_source_ids=[],
    )


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"lone_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Lone Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="lone_tenant",
            display_name="Lone Test Tenant",
            entry_url="https://lone.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
            refresh_tier="warm",
        )
    )
    await session.commit()
    return source_id, platform_key


async def _snapshot_budget(factory: async_sessionmaker[AsyncSession]) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT epoch, measured_db_bytes, measured_at, relation_bytes, "
                    "reserved_bytes, drift_bytes, drift_at FROM storage_budget_state "
                    "WHERE id = 1"
                )
            )
        ).one()
        return dict(row._mapping)


async def _set_budget(
    factory: async_sessionmaker[AsyncSession],
    *,
    measured_bytes: int,
    measured_at: datetime,
    reserved_bytes: int = 0,
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = 1, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "reserved_bytes = :reserved, "
                "relation_bytes = '{\"_staging_bytes_at_measurement\": 0}'::jsonb, "
                "drift_bytes = 0, drift_at = NULL, updated_at = now() WHERE id = 1"
            ),
            {"measured": measured_bytes, "at": measured_at, "reserved": reserved_bytes},
        )
        await session.commit()


async def _cleanup(
    factory: async_sessionmaker[AsyncSession],
    snap: dict,
    sources: list[tuple[UUID, str]],
) -> None:
    async with factory() as session:
        for source_id, platform_key in sources:
            await session.execute(
                text("DELETE FROM storage_admission_reservation WHERE source_id = :sid"),
                {"sid": source_id},
            )
            await session.execute(
                text("DELETE FROM source WHERE id = :sid"), {"sid": source_id}
            )
            try:
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM platform WHERE key = :key"),
                        {"key": platform_key},
                    )
            except DBAPIError:
                pass
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = :epoch, "
                "measured_db_bytes = :measured, measured_at = :at, "
                "relation_bytes = CAST(:rb AS jsonb), reserved_bytes = :reserved, "
                "drift_bytes = :drift, drift_at = :drift_at, updated_at = now() "
                "WHERE id = 1"
            ),
            {
                "epoch": snap["epoch"],
                "measured": snap["measured_db_bytes"],
                "at": snap["measured_at"],
                "rb": json.dumps(snap["relation_bytes"] or {}),
                "reserved": snap["reserved_bytes"],
                "drift": snap["drift_bytes"],
                "drift_at": snap["drift_at"],
            },
        )
        await session.commit()


async def _reserved_counter(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        row = (
            await session.execute(
                text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
            )
        ).one()
        return int(row.reserved_bytes)


async def test_lone_board_matrix_resident_sizes(db_engine: AsyncEngine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        classes = (25_000, 40_000, 60_000, 100_000)
        # Small resident (100 MiB): every class admits; 40k+ are
        # lone exceptions above the 30 MiB envelope.
        await _set_budget(factory, measured_bytes=100 * MIB, measured_at=NOW)
        for postings in classes:
            result = await reserve_lone_board(
                ctx, source_id=source_id, candidate_postings=postings, now=NOW
            )
            assert result.decision.admitted, (postings, result.decision)
            assert result.decision.lone_exception is (postings > 30_570)
            assert result.charged_bytes == staging_projected_peak_bytes(postings)
            assert await release_lone_board(
                ctx, reservation_id=result.reservation_id, now=NOW
            )
        assert await _reserved_counter(factory) == 0
        # Medium (250 MiB): 100k exceeds usable headroom even
        # cleared -> oversized_blocked with the supported boundary.
        await _set_budget(factory, measured_bytes=250 * MIB, measured_at=NOW)
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=100_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.OVERSIZED_BLOCKED
        assert result.decision.supported_max_postings == (90 * MIB) // 1029
        assert result.reservation_id is None
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000, now=NOW
        )
        assert result.decision.admitted
        assert await release_lone_board(
            ctx, reservation_id=result.reservation_id, now=NOW
        )
        # Near capacity (320 MiB) and E-cap corpus (362.4 MiB):
        # nothing admits through the lone path, including where
        # 400 MiB hard headroom alone would fit the board.
        for resident in (320 * MIB, int(362.4 * MIB)):
            await _set_budget(factory, measured_bytes=resident, measured_at=NOW)
            result = await reserve_lone_board(
                ctx, source_id=source_id, candidate_postings=25_000, now=NOW
            )
            assert not result.decision.admitted
            assert result.decision.reason is LoneDeferralReason.OVERSIZED_BLOCKED
        assert await _reserved_counter(factory) == 0
    finally:
        await _cleanup(factory, snap, sources)


async def test_lone_board_concurrent_workers_cannot_double_reserve(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _set_budget(factory, measured_bytes=250 * MIB, measured_at=NOW)
        ctx1 = _context(factory, worker_id="w1", claim_token="tok-1")
        ctx2 = _context(factory, worker_id="w2", claim_token="tok-2")
        # Two 60k boards (58.9 MiB each) race for 90 MiB headroom:
        # exactly one reserves; the other defers storage_headroom
        # (it fits once the winner clears -- retryable, not blocked).
        r1, r2 = await asyncio.gather(
            reserve_lone_board(ctx1, source_id=source_id, candidate_postings=60_000, now=NOW),
            reserve_lone_board(ctx2, source_id=source_id, candidate_postings=60_000, now=NOW),
        )
        admitted = [r for r in (r1, r2) if r.decision.admitted]
        deferred = [r for r in (r1, r2) if not r.decision.admitted]
        assert len(admitted) == 1 and len(deferred) == 1
        assert deferred[0].decision.reason is LoneDeferralReason.STORAGE_HEADROOM
        assert await _reserved_counter(factory) == staging_projected_peak_bytes(60_000)
        # Eventual progress: after the winner releases, the
        # deferred board admits on retry.
        winner_ctx = ctx1 if r1.decision.admitted else ctx2
        loser_ctx = ctx2 if r1.decision.admitted else ctx1
        assert await release_lone_board(
            winner_ctx, reservation_id=admitted[0].reservation_id, now=NOW
        )
        retry = await reserve_lone_board(
            loser_ctx, source_id=source_id, candidate_postings=60_000, now=NOW
        )
        assert retry.decision.admitted
        assert await release_lone_board(
            loser_ctx, reservation_id=retry.reservation_id, now=NOW
        )
    finally:
        await _cleanup(factory, snap, sources)


async def test_lone_board_fail_closed_stale_drift_and_snapshot(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        # Snapshot interface (B48): resident + outstanding +
        # measured_at read back from the S-1 singleton.
        await _set_budget(factory, measured_bytes=100 * MIB, measured_at=NOW)
        async with factory() as session:
            snapshot = await storage_footprint_snapshot(session, now=NOW)
        assert snapshot is not None
        assert snapshot.resident_bytes == 100 * MIB
        assert snapshot.outstanding_reservation_bytes == 0
        assert snapshot.measured_at == NOW
        assert snapshot.reliable
        # 121 s old: lone path fails closed (general 900 s bound
        # would still be fresh).
        await _set_budget(
            factory, measured_bytes=100 * MIB,
            measured_at=NOW - timedelta(seconds=121),
        )
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # Counter drift >1 MiB: fail closed.
        await _set_budget(
            factory, measured_bytes=100 * MIB, measured_at=NOW,
            reserved_bytes=2 * MIB,
        )
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not result.decision.admitted
        assert result.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        assert await _reserved_counter(factory) == 2 * MIB  # untouched
    finally:
        await _cleanup(factory, snap, sources)


async def test_lone_board_growth_revalidation_and_release(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        await _set_budget(factory, measured_bytes=250 * MIB, measured_at=NOW)
        # Declared 25k admits; growth to 60k re-charges within
        # headroom (own charge + remaining headroom).
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert result.decision.admitted
        rid = result.reservation_id
        grown = await revalidate_lone_board(
            ctx, reservation_id=rid,
            new_peak_bytes=staging_projected_peak_bytes(60_000), now=NOW,
        )
        assert grown.decision.admitted
        assert grown.charged_bytes == staging_projected_peak_bytes(60_000)
        assert await _reserved_counter(factory) == grown.charged_bytes
        # Growth to 100k exceeds usable headroom even cleared:
        # deferred oversized_blocked, existing charge retained.
        blocked = await revalidate_lone_board(
            ctx, reservation_id=rid,
            new_peak_bytes=staging_projected_peak_bytes(100_000), now=NOW,
        )
        assert not blocked.decision.admitted
        assert blocked.decision.reason is LoneDeferralReason.OVERSIZED_BLOCKED
        assert blocked.charged_bytes == staging_projected_peak_bytes(60_000)
        assert await _reserved_counter(factory) == grown.charged_bytes
        # Release is fenced and exactly-once; counter returns to 0.
        assert await release_lone_board(ctx, reservation_id=rid, now=NOW)
        assert await _reserved_counter(factory) == 0
        assert await release_lone_board(ctx, reservation_id=rid, now=NOW)
        # Crash boundedness: an abandoned reservation expires and
        # its headroom is reclaimable by the next reserve's sweep.
        crashed = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000,
            ttl_s=300, now=NOW,
        )
        assert crashed.decision.admitted
        later = NOW + timedelta(seconds=400)
        await _set_budget(
            factory, measured_bytes=250 * MIB, measured_at=later,
            reserved_bytes=crashed.charged_bytes,
        )
        reclaimed = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000, now=later
        )
        assert reclaimed.decision.admitted
        assert await _reserved_counter(factory) == reclaimed.charged_bytes
        assert await release_lone_board(
            ctx, reservation_id=reclaimed.reservation_id, now=later
        )
    finally:
        await _cleanup(factory, snap, sources)


async def _real_db_size(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return int(
            (
                await session.execute(
                    text("SELECT pg_database_size(current_database())")
                )
            ).scalar_one()
        )


async def test_refresh_lone_footprint_stale_then_admit(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        # Snapshot aged past the 120 s lone bound (300 s reconcile
        # cadence gap): reserve fails closed on age alone.
        await _set_budget(
            factory, measured_bytes=362 * MIB,
            measured_at=NOW - timedelta(seconds=300),
        )
        stale = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not stale.decision.admitted
        assert stale.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # B55 flow: refresh once (genuine re-measurement), retry.
        refreshed = await refresh_lone_footprint(ctx, now=NOW)
        assert refreshed is not None
        assert refreshed.epoch == 2
        assert refreshed.measured_at == NOW
        assert refreshed.reliable
        # Resident is the real measured size, not the seeded cache.
        real_size = await _real_db_size(factory)
        assert abs(refreshed.resident_bytes - real_size) < MIB
        assert refreshed.outstanding_reservation_bytes == 0
        # relation_bytes decomposition is not faked by a refresh:
        # no per-relation keys appear; only measurement metadata
        # (ops list + section 59 staging marker, 0 here).
        budget = await _snapshot_budget(factory)
        # Staging marker equals the real staging-relation sizes at
        # measurement (nonzero on the integrated schema, where the
        # staging tables exist even when empty).
        async with factory() as session:
            staging_now = int(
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
        assert budget["relation_bytes"] == {
            "_op_reservations": [],
            "_staging_bytes_at_measurement": staging_now,
        }
        # Retry admits against the fresh footprint.
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert result.decision.admitted
        assert await release_lone_board(
            ctx, reservation_id=result.reservation_id, now=NOW
        )
        # A second refresh inside the staleness window coalesces:
        # no new measurement, epoch unchanged.
        again = await refresh_lone_footprint(ctx, now=NOW)
        assert again is not None
        assert again.epoch == 2
        assert again.measured_at == NOW
    finally:
        await _cleanup(factory, snap, sources)


async def test_refresh_lone_footprint_coalesces_concurrent_callers(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    try:
        await _set_budget(
            factory, measured_bytes=100 * MIB,
            measured_at=NOW - timedelta(seconds=300),
        )
        contexts = [
            _context(factory, worker_id=f"w{i}", claim_token=f"t{i}")
            for i in range(4)
        ]
        results = await asyncio.gather(
            *(refresh_lone_footprint(ctx, now=NOW) for ctx in contexts)
        )
        assert all(r is not None for r in results)
        # Exactly one genuine refresh per staleness window: every
        # caller observes the same epoch and measurement time.
        assert {r.epoch for r in results if r is not None} == {2}
        assert {r.measured_at for r in results if r is not None} == {NOW}
        budget = await _snapshot_budget(factory)
        assert budget["epoch"] == 2
    finally:
        await _cleanup(factory, snap, [])


async def test_refresh_lone_footprint_absorbs_committed_no_double_count(
    db_engine: AsyncEngine,
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        await _set_budget(factory, measured_bytes=100 * MIB, measured_at=NOW)
        active = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        committed = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=40_000, now=NOW
        )
        assert active.decision.admitted and committed.decision.admitted
        total = active.charged_bytes + committed.charged_bytes
        assert await _reserved_counter(factory) == total
        # True-up shape: the 40k reservation commits (bytes now
        # physically in the database, still charged in the ledger).
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_admission_reservation "
                    "SET state = 'committed', committed_at = :now, "
                    "actual_bytes = est_bytes, delta_applied_at = :now "
                    "WHERE id = :rid"
                ),
                {"now": NOW, "rid": committed.reservation_id},
            )
            await session.commit()
        # Age the snapshot past the lone bound, then refresh.
        await _set_budget(
            factory, measured_bytes=100 * MIB,
            measured_at=NOW - timedelta(seconds=300),
            reserved_bytes=total,
        )
        refreshed = await refresh_lone_footprint(ctx, now=NOW)
        assert refreshed is not None
        assert refreshed.epoch == 2
        # Committed bytes are absorbed into the measured resident
        # size; only the still-active charge remains outstanding.
        assert refreshed.outstanding_reservation_bytes == active.charged_bytes
        assert await _reserved_counter(factory) == active.charged_bytes
        async with factory() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT id, state, epoch FROM "
                        "storage_admission_reservation WHERE source_id = :sid"
                    ),
                    {"sid": source_id},
                )
            ).all()
        by_id = {row.id: (row.state, row.epoch) for row in rows}
        assert by_id[committed.reservation_id] == ("reconciled", 1)
        assert by_id[active.reservation_id] == ("active", 2)
        # Accounted = measured resident + active only (no double
        # count of the absorbed committed bytes).
        assert refreshed.accounted_bytes == (
            refreshed.resident_bytes + active.charged_bytes
        )
        assert await release_lone_board(
            ctx, reservation_id=active.reservation_id, now=NOW
        )
    finally:
        await _cleanup(factory, snap, sources)


async def test_refresh_lone_footprint_fail_closed_missing_row_and_timeout(
    db_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        # Missing singleton: refresh returns None (fail closed) and
        # the reserve path stays accounting_stale.
        async with factory() as session:
            await session.execute(
                text("DELETE FROM storage_budget_state WHERE id = 1")
            )
            await session.commit()
        assert await refresh_lone_footprint(ctx, now=NOW) is None
        missing = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not missing.decision.admitted
        assert missing.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # Restore the singleton for the timeout leg and cleanup.
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO storage_budget_state (id, epoch, "
                    "measured_db_bytes, measured_at, relation_bytes, "
                    "reserved_bytes, drift_bytes, drift_at) VALUES "
                    "(1, 1, :measured, :at, '{}'::jsonb, 0, 0, NULL)"
                ),
                {
                    "measured": 100 * MIB,
                    "at": NOW - timedelta(seconds=300),
                },
            )
            await session.commit()
        # Measurement timeout: fail closed, nothing written (epoch
        # and measured_at unchanged, no fabricated freshness).
        monkeypatch.setattr(
            retention_module, "ADMISSION_STATEMENT_TIMEOUT_MS", 100
        )
        monkeypatch.setattr(
            retention_module,
            "_DB_SIZE_SQL",
            text("SELECT count(*) FROM (SELECT pg_sleep(2)) s"),
        )
        assert await refresh_lone_footprint(ctx, now=NOW) is None
        budget = await _snapshot_budget(factory)
        assert budget["epoch"] == 1
        assert budget["measured_at"] == NOW - timedelta(seconds=300)
        assert budget["measured_db_bytes"] == 100 * MIB
    finally:
        await _cleanup(factory, snap, sources)


async def _make_staging_tables(factory: async_sessionmaker[AsyncSession]) -> str:
    """Ensure staging relations exist for size measurement.

    On an E-only database the B staging tables are absent and
    dummy relations stand in. On the integrated candidate the
    real tables exist and must never be dropped by this test;
    returns "dummy" or "real" so seeding/cleanup match.
    """
    async with factory() as session:
        cols = (
            await session.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'ingest_staged_posting'"
                )
            )
        ).scalars().all()
        if set(cols) == {"id", "payload"}:
            return "dummy"
        if cols:
            return "real"
        await session.execute(
            text(
                "CREATE TABLE ingest_staged_posting "
                "(id bigint, payload text)"
            )
        )
        await session.execute(
            text(
                "CREATE TABLE ingest_generation "
                "(id bigint, payload text)"
            )
        )
        await session.commit()
    return "dummy"


async def _seed_staged_bytes(
    factory: async_sessionmaker[AsyncSession], source_id: UUID, mode: str
) -> None:
    # Chunked commits (1000): bound each fixture statement/COMMIT
    # under the 30 s conftest cap (JI-PROMPT-2026-12-12-01 audit;
    # 6,000-row single-transaction seed). Rows identical (seq and
    # external ids 1..6000 via offset ranges).
    gen_id = uuid4()
    if mode != "dummy":
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO ingest_generation "
                    "(id, source_id, generation_no) VALUES (:id, :sid, 1)"
                ),
                {"id": gen_id, "sid": source_id},
            )
            await session.commit()
    for lo in range(1, 6001, 1000):
        hi = lo + 999
        async with factory() as session:
            if mode == "dummy":
                await session.execute(
                    text(
                        "INSERT INTO ingest_staged_posting "
                        "SELECT g, repeat('x', 1000) "
                        "FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) g"
                    ),
                    {"lo": lo, "hi": hi},
                )
            else:
                await session.execute(
                    text(
                        "INSERT INTO ingest_staged_posting "
                        "(generation_id, external_id, seq, payload, content_hash) "
                        "SELECT :gen, 'seed-' || g, g, "
                        "jsonb_build_object('x', repeat('x', 1000)), "
                        "decode(md5(g::text), 'hex') "
                        "FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) g"
                    ),
                    {"gen": gen_id, "lo": lo, "hi": hi},
                )
            await session.commit()


async def _drop_staging_tables(
    factory: async_sessionmaker[AsyncSession], source_id: UUID, mode: str
) -> None:
    async with factory() as session:
        if mode == "dummy":
            await session.execute(text("DROP TABLE IF EXISTS ingest_staged_posting"))
            await session.execute(text("DROP TABLE IF EXISTS ingest_generation"))
        else:
            # Real integrated schema: remove only this test's rows.
            await session.execute(
                text(
                    "DELETE FROM ingest_staged_posting WHERE generation_id IN "
                    "(SELECT id FROM ingest_generation WHERE source_id = :sid)"
                ),
                {"sid": source_id},
            )
            await session.execute(
                text("DELETE FROM ingest_generation WHERE source_id = :sid"),
                {"sid": source_id},
            )
        await session.commit()


async def test_resident_excludes_staging_no_wedge(db_engine: AsyncEngine) -> None:
    """B64 defect -09: staged bytes counted once (via charge).

    A partially staged lone board must not wedge growth
    revalidation: resident excludes staging-relation bytes, so
    headroom is computed against the non-staging corpus.
    """
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        # Physical total 250 MiB of which 60 MiB is staged rows
        # already charged through reservations. Resident basis:
        # 190 MiB, headroom 150 MiB -- the 100k peak (~98.1 MiB)
        # admits. On the pre-fix total basis headroom was 90 MiB
        # and the board wedged as oversized_blocked.
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET epoch = 1, "
                    "measured_db_bytes = :measured, measured_at = :at, "
                    "reserved_bytes = 0, relation_bytes = CAST(:rb AS jsonb), "
                    "drift_bytes = 0, drift_at = NULL, updated_at = now() "
                    "WHERE id = 1"
                ),
                {
                    "measured": 250 * MIB,
                    "at": NOW,
                    "rb": json.dumps(
                        {"_staging_bytes_at_measurement": 60 * MIB}
                    ),
                },
            )
            await session.commit()
        async with factory() as session:
            snapshot = await storage_footprint_snapshot(session, now=NOW)
        assert snapshot is not None
        assert snapshot.resident_basis_exact
        assert snapshot.staging_bytes_excluded == 60 * MIB
        assert snapshot.resident_bytes == 190 * MIB
        assert snapshot.accounted_bytes == 190 * MIB
        result = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=60_000, now=NOW
        )
        assert result.decision.admitted, result.decision
        # Growth to the full 100k board revalidates against the
        # resident basis and does not wedge.
        grown = await revalidate_lone_board(
            ctx,
            reservation_id=result.reservation_id,
            new_peak_bytes=staging_projected_peak_bytes(100_000),
            now=NOW,
        )
        assert grown.decision.admitted, grown.decision
        assert grown.charged_bytes == staging_projected_peak_bytes(100_000)
        assert await release_lone_board(
            ctx, reservation_id=result.reservation_id, now=NOW
        )
    finally:
        await _cleanup(factory, snap, sources)


async def test_refresh_and_reconcile_exclude_staging_bytes(
    db_engine: AsyncEngine,
) -> None:
    """Refresh/reconcile measure staging at the same instant.

    Legacy (pre-marker) rows fail the lone path closed; the
    B55 refresh stamps the marker and resident then excludes
    the staged bytes physically present. Reconciliation after
    drain absorbs exactly once (no double count).
    """
    from jobindex.db.retention import reconcile_storage_budget

    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    staging_mode = "real"
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        ctx = _context(factory)
        staging_mode = await _make_staging_tables(factory)
        await _seed_staged_bytes(factory, source_id, staging_mode)
        # Legacy row: no staging marker -> inexact basis, lone
        # path fails closed (never understates resident).
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET epoch = 1, "
                    "measured_db_bytes = :measured, measured_at = :at, "
                    "reserved_bytes = 0, relation_bytes = '{}'::jsonb, "
                    "drift_bytes = 0, drift_at = NULL, updated_at = now() "
                    "WHERE id = 1"
                ),
                {"measured": 100 * MIB, "at": NOW - timedelta(seconds=300)},
            )
            await session.commit()
        blocked = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert not blocked.decision.admitted
        assert blocked.decision.reason is LoneDeferralReason.ACCOUNTING_STALE
        # B55 refresh: genuine re-measurement stamps the marker.
        refreshed = await refresh_lone_footprint(ctx, now=NOW)
        assert refreshed is not None
        assert refreshed.resident_basis_exact
        assert refreshed.staging_bytes_excluded > 4 * MIB
        budget = await _snapshot_budget(factory)
        assert refreshed.resident_bytes == (
            int(budget["measured_db_bytes"]) - refreshed.staging_bytes_excluded
        )
        admitted = await reserve_lone_board(
            ctx, source_id=source_id, candidate_postings=25_000, now=NOW
        )
        assert admitted.decision.admitted, admitted.decision
        # Drain: staged rows leave staging; reconcile absorbs the
        # committed charge exactly once -- accounted stays
        # resident + outstanding with staging counted once.
        async with factory() as session:
            # TRUNCATE (drain-complete shape): physical staging
            # size falls immediately; plain DELETE would leave
            # dead tuples counted until vacuum.
            await session.execute(text("TRUNCATE ingest_staged_posting"))
            await session.execute(
                text(
                    "UPDATE storage_admission_reservation "
                    "SET state = 'committed', committed_at = :now, "
                    "actual_bytes = est_bytes, delta_applied_at = :now "
                    "WHERE id = :rid"
                ),
                {"now": NOW, "rid": admitted.reservation_id},
            )
            await session.commit()
        result = await reconcile_storage_budget(factory, now=NOW)
        assert result.staging_bytes < refreshed.staging_bytes_excluded
        assert result.resident_db_bytes == (
            result.measured_db_bytes - result.staging_bytes
        )
        assert result.accounted_after_bytes == (
            result.resident_db_bytes + result.reserved_after_bytes
        )
        assert result.reconciled_reservations >= 1
    finally:
        if sources:
            await _drop_staging_tables(factory, sources[0][0], staging_mode)
        await _cleanup(factory, snap, sources)
