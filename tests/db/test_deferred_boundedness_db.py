"""DB tests for E-R02 deferred-write boundedness (Track E Phase 4).

Scenario under test: tombstone hard cap reached, DB near the 400 MiB
budget (simulated via budget state + ceiling config, not a real
fill), listings keep presenting NEW identities, new-job admission
paused, quota_deferred writes permitted, existing updates/closures
continue.

Pre-fix characterization (measured on disposable PG16 before the
record cap existed): logical deferred growth is linear in cumulative
distinct identities (776 B/row pg_column_size with real reserve
snapshots), re-presentation slides expires_at/last_seen_at so the
30 d horizon and vanish rule never reclaim a continually-presented
identity, the deferred audit prune touches only admitted/expired
rows, and over-hard pauses both admission and eviction. Growth was
therefore unbounded/absorbing. These tests pin the bounded
mechanism: a deferred record cap on estimated tombstone bytes
(default: the frozen hard cap) with explicit overflow accounting.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import JobStatus, PlatformClass, TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import Job, Platform, Source
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    DeferredReason,
    TombstoneKind,
    estimate_admission_bytes,
    evict_closed_jobs,
    expire_deferred_for_complete_listing,
    expire_tombstones,
    finalize_admission,
    reconcile_storage_budget,
    record_deferred_posting,
    release_reservation,
    reserve_admission,
    tombstone_estimated_bytes,
    true_up_reservation,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

pytestmark = pytest.mark.db

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)
MIB = 1024 * 1024
CHARGE = 1451  # ceil(936 * 1.55), E-R02 deferred row charge (Decision-4 measured)
BIG_QUOTA = AdmissionConfig(source_quota_bytes_override=10**12)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _posting(external_id: str, *, title: str | None = None) -> RawPosting:
    return RawPosting(
        external_id=external_id,
        title=title or f"{external_id} specialist",
        source_url=f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html="<p>Build things</p>",
        location_raw="Austin, TX, US",
        salary_raw="$120,000 - $150,000 per year",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw="Acme Inc",
        employment_type_raw="Full-time",
        remote_raw=None,
        raw={"id": external_id},
    )


class _Connector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings: list[RawPosting]):
        self.postings = postings

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        return posting_


async def _seed_source(factory: async_sessionmaker[AsyncSession]) -> UUID:
    async with factory() as session:
        if await session.get(Platform, PLATFORM) is None:
            session.add(
                Platform(
                    key=PLATFORM,
                    display_name="Fake ATS",
                    family="ats",
                    platform_class=PlatformClass.C1,
                    wave="S3",
                    transport=TransportClass.API_JSON,
                    auth_kind="none",
                    coverage_state="outstanding",
                    coverage_reason="test",
                    notes="test",
                )
            )
            await session.flush()
        source = Source(
            platform_key=PLATFORM,
            tenant_key=f"er02-{uuid4().hex[:8]}",
            display_name="Acme Inc",
            entry_url="https://jobs.fakeats.example/acme",
            transport_class=TransportClass.API_JSON,
            connector=PLATFORM,
            tenant_status=TenantStatus.VALIDATED,
            enabled=True,
        )
        session.add(source)
        await session.commit()
        return source.id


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
    measured_at: datetime | None = None,
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE storage_budget_state SET measured_db_bytes = :m, "
                "measured_at = :at, reserved_bytes = 0, "
                "relation_bytes = '{}'::jsonb, drift_bytes = 0, drift_at = NULL, "
                "updated_at = now() WHERE id = 1"
            ),
            {"m": measured_bytes, "at": measured_at or datetime.now(UTC)},
        )
        await session.commit()


async def _cleanup(
    factory: async_sessionmaker[AsyncSession], snap: dict, source_ids: list[UUID]
) -> None:
    async with factory() as session:
        for source_id in source_ids:
            for stmt in (
                "DELETE FROM storage_admission_reservation WHERE source_id = :sid",
                "DELETE FROM job_tombstone WHERE origin_source_id = :sid",
                "DELETE FROM change_event WHERE job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job_occurrence WHERE source_id = :sid",
                "DELETE FROM fetch_run WHERE source_id = :sid",
                "UPDATE job j SET merged_into_job_id = NULL, cluster_id = NULL "
                "FROM job o WHERE j.merged_into_job_id = o.id "
                "AND o.origin_source_id = :sid",
                "UPDATE job j SET cluster_id = NULL FROM job_cluster c "
                "JOIN job o ON o.id = c.canonical_job_id "
                "WHERE j.cluster_id = c.id AND o.origin_source_id = :sid",
                "UPDATE job SET merged_into_job_id = NULL, cluster_id = NULL "
                "WHERE origin_source_id = :sid",
                "DELETE FROM job_cluster WHERE canonical_job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job WHERE origin_source_id = :sid",
                "DELETE FROM source WHERE id = :sid",
            ):
                await session.execute(text(stmt), {"sid": source_id})
        await session.execute(
            text(
                "UPDATE retention_state SET run_id = NULL, claim_token = NULL, "
                "lease_until = NULL, cursor_at = NULL, cursor_id = NULL, "
                "batch_size = 50, pause_ms = 250, consecutive_clean = 0, "
                "ewma_ms_per_row = NULL, batch_seq = 0, run_started_at = NULL "
                "WHERE task_kind IN ('p1_evict', 'tombstone_shed')"
            )
        )
        await session.execute(
            text(
                "UPDATE storage_budget_state SET epoch = :epoch, "
                "measured_db_bytes = :m, measured_at = :at, "
                "relation_bytes = CAST(:rb AS jsonb), reserved_bytes = :r, "
                "drift_bytes = :d, drift_at = :da, updated_at = now() WHERE id = 1"
            ),
            {
                "epoch": snap["epoch"],
                "m": snap["measured_db_bytes"],
                "at": snap["measured_at"],
                "rb": json.dumps(snap["relation_bytes"] or {}),
                "r": snap["reserved_bytes"],
                "d": snap["drift_bytes"],
                "da": snap["drift_at"],
            },
        )
        await session.commit()


def _ctx(factory: async_sessionmaker[AsyncSession], config: AdmissionConfig) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id="er02-test",
        config=config,
        approved_source_ids=[],
    )


async def _ingest(factory, source_id: UUID, exts: list[str], config: AdmissionConfig):
    ctx = _ctx(factory, config)
    async with factory() as session:
        source = await session.get(Source, source_id)
        assert source is not None
        result = await ingest_listing(
            session,
            source=source,
            connector=_Connector([_posting(e) for e in exts]),
            admission_context=ctx,
        )
        await session.commit()
    if result.admission_plan is not None:
        assert await finalize_admission(ctx, result.admission_plan, committed=True)
    return result


async def _cap_config(factory, *, room_rows: int) -> AdmissionConfig:
    """Record cap admitting exactly ``room_rows`` new deferred rows."""
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT (SELECT count(*) FROM job_tombstone "
                    "WHERE kind = 'closed_evicted') AS closed_rows, "
                    "(SELECT count(*) FROM job_tombstone "
                    "WHERE kind = 'quota_deferred') AS deferred_rows"
                )
            )
        ).one()
    baseline = tombstone_estimated_bytes(
        closed_rows=int(row.closed_rows),
        deferred_rows=int(row.deferred_rows),
        inflight_deferred=0,
        config=AdmissionConfig(),
    )
    return AdmissionConfig(
        tombstone_soft_cap_bytes=1800,
        tombstone_hard_cap_bytes=3000,
        deferred_record_cap_bytes=baseline + room_rows * CHARGE,
        source_quota_bytes_override=10**12,
    )


async def _deferred_rows(factory, source_id: UUID) -> dict[str, dict]:
    async with factory() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT origin_external_id, state, seen_count, "
                    "first_deferred_at, last_seen_at, expires_at, "
                    "deferred_reason, admitted_at FROM job_tombstone "
                    "WHERE origin_source_id = :sid AND kind = 'quota_deferred' "
                    "ORDER BY origin_external_id"
                ),
                {"sid": source_id},
            )
        ).all()
        return {r.origin_external_id: dict(r._mapping) for r in rows}


async def _measure(factory, source_id: UUID) -> dict:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT (SELECT count(*) FROM job_tombstone "
                    "WHERE origin_source_id = :sid) AS tombstones, "
                    "(SELECT coalesce(sum(pg_column_size(t)), 0) "
                    "FROM job_tombstone t WHERE origin_source_id = :sid) "
                    "AS logical_bytes, "
                    "pg_total_relation_size('job_tombstone') AS total_bytes"
                ),
                {"sid": source_id},
            )
        ).one()
        return dict(row._mapping)


async def _vacuum_full(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        ac = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await ac.execute(text("VACUUM FULL job_tombstone"))


async def _overflow_block(factory) -> dict:
    async with factory() as session:
        block = (
            await session.execute(
                text(
                    "SELECT relation_bytes -> '_deferred_overflow' "
                    "FROM storage_budget_state WHERE id = 1"
                )
            )
        ).scalar_one()
        return block or {}


async def test_e_r02_waves_bounded_at_over_hard(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        cfg = await _cap_config(factory, room_rows=3)
        await _set_budget(factory, measured_bytes=390 * MIB)

        wave1 = await _ingest(factory, source_id, [f"d{i:02d}" for i in range(1, 11)], cfg)
        assert wave1.jobs_new == 0
        assert wave1.admission_deferred == 3
        assert wave1.deferred_overflow == 7
        assert wave1.admission_plan is not None
        assert wave1.admission_plan.pressure_band.value == "over_hard"
        assert wave1.admission_plan.deferred_overflow == 7
        rows = await _deferred_rows(factory, source_id)
        assert sorted(rows) == ["d01", "d02", "d03"]
        m1 = await _measure(factory, source_id)
        assert m1["tombstones"] == 3

        wave2 = await _ingest(factory, source_id, [f"e{i:02d}" for i in range(1, 11)], cfg)
        assert wave2.admission_deferred == 0 and wave2.deferred_overflow == 10
        m2 = await _measure(factory, source_id)
        assert m2["tombstones"] == 3
        assert m2["logical_bytes"] == m1["logical_bytes"]

        wave3 = await _ingest(factory, source_id, [f"d{i:02d}" for i in range(1, 11)], cfg)
        assert wave3.admission_deferred == 3  # refreshes of recorded rows
        assert wave3.deferred_overflow == 7
        rows = await _deferred_rows(factory, source_id)
        assert sorted(rows) == ["d01", "d02", "d03"]
        assert rows["d01"]["seen_count"] == 2
        m3 = await _measure(factory, source_id)
        assert m3["tombstones"] == 3
        assert m3["logical_bytes"] <= int(m1["logical_bytes"] * 1.05) + 64

        await _vacuum_full(db_engine)
        phys3 = (await _measure(factory, source_id))["total_bytes"]
        wave4 = await _ingest(factory, source_id, [f"f{i:02d}" for i in range(1, 21)], cfg)
        assert wave4.admission_deferred == 0 and wave4.deferred_overflow == 20
        await _vacuum_full(db_engine)
        phys4 = (await _measure(factory, source_id))["total_bytes"]
        assert phys4 <= phys3 + 8192  # physical plateau after maintenance

        block = await _overflow_block(factory)
        assert block["presentations"] == 44
        assert block["by_reason"] == {"global_budget": 44}
        assert block["record_cap_bytes"] == cfg.deferred_record_cap_bytes
        async with factory() as session:
            jobs = await session.scalars(select(Job).where(Job.origin_source_id == source_id))
            assert list(jobs) == []
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_e_r02_sliding_horizon_and_vanish(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    t0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    small_quota = AdmissionConfig(
        source_quota_bytes_override=1707
    )  # one deferred marginal: ceil(936*1.55)+256
    try:
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=t0)
        ctx = _ctx(factory, small_quota)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["x"], now=t0
        )
        assert plan.est_deferred == 1 and plan.deferred_overflow == 0
        async with factory() as session:
            await record_deferred_posting(
                session,
                plan=plan,
                external_id="x",
                content_hash=b"\x01" * 32,
                description_hash=None,
                fetch_run_id=None,
                now=t0,
            )
            assert await true_up_reservation(
                session,
                plan,
                actual_new_jobs=0,
                actual_new_occurrences=0,
                actual_deferred=1,
                accepted_count=1,
                now=t0,
            )
            await session.commit()
        assert await finalize_admission(ctx, plan, committed=True, now=t0)
        row = (await _deferred_rows(factory, source_id))["x"]
        assert row["expires_at"] == t0 + timedelta(days=30)
        assert row["first_deferred_at"] == t0

        # Re-presentation at t0+29d slides the horizon: expiry moves
        # to t0+59d, first_deferred_at (fairness) is preserved.
        t1 = t0 + timedelta(days=29)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=t1)
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["x"], now=t1
        )
        async with factory() as session:
            await record_deferred_posting(
                session,
                plan=plan,
                external_id="x",
                content_hash=b"\x02" * 32,
                description_hash=None,
                fetch_run_id=None,
                now=t1,
            )
            assert await true_up_reservation(
                session,
                plan,
                actual_new_jobs=0,
                actual_new_occurrences=0,
                actual_deferred=1,
                accepted_count=1,
                now=t1,
            )
            await session.commit()
        assert await finalize_admission(ctx, plan, committed=True, now=t1)
        row = (await _deferred_rows(factory, source_id))["x"]
        assert row["expires_at"] == t1 + timedelta(days=30)
        assert row["first_deferred_at"] == t0
        assert row["seen_count"] == 2

        t2 = t0 + timedelta(days=40)
        async with factory() as session:
            # Horizon sweep cannot reclaim a continually-presented row.
            assert await expire_tombstones(session, kind=TombstoneKind.QUOTA_DEFERRED, now=t2) == 0
            # Vanish requires absence from a complete listing.
            assert (
                await expire_deferred_for_complete_listing(
                    session,
                    source_id=source_id,
                    seen_external_ids={"x"},
                    refresh_tier="warm",
                    now=t2,
                )
                == 0
            )
            assert (
                await expire_deferred_for_complete_listing(
                    session,
                    source_id=source_id,
                    seen_external_ids=set(),
                    refresh_tier="warm",
                    now=t2,
                )
                == 1
            )
            await session.commit()
        row = (await _deferred_rows(factory, source_id))["x"]
        assert row["state"] == "expired"

        # Audit prune reclaims only after the 30 d retention: at
        # t0+40d the cutoff (t0+10d) passes the real updated_at.
        result = await reconcile_storage_budget(factory, now=t2)
        assert result.deferred_pruned >= 1
        assert await _deferred_rows(factory, source_id) == {}
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_e_r02_absorbing_pause_updates_closures_continue(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory, measured_bytes=10 * MIB)
        await _ingest(factory, source_id, ["x", "z"], BIG_QUOTA)
        cfg = await _cap_config(factory, room_rows=3)
        await _set_budget(factory, measured_bytes=390 * MIB)

        async def _ingest_titled(exts: list[tuple[str, str]]):
            ctx = _ctx(factory, cfg)
            async with factory() as session:
                source = await session.get(Source, source_id)
                assert source is not None
                result = await ingest_listing(
                    session,
                    source=source,
                    connector=_Connector([_posting(e, title=t) for e, t in exts]),
                    admission_context=ctx,
                )
                await session.commit()
            if result.admission_plan is not None:
                assert await finalize_admission(ctx, result.admission_plan, committed=True)
            return result

        listing = [("x", "x senior specialist")] + [
            (f"n{i}", f"n{i} specialist") for i in range(1, 6)
        ]
        first = await _ingest_titled(listing)
        assert first.jobs_new == 0 and first.jobs_updated == 1
        assert first.admission_deferred == 3 and first.deferred_overflow == 2
        assert first.jobs_stale == 1
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE job SET stale_since_at = :t "
                    "WHERE origin_source_id = :sid AND origin_external_id = 'z'"
                ),
                {"t": datetime.now(UTC) - timedelta(hours=73), "sid": source_id},
            )
            await session.commit()
        second = await _ingest_titled(listing)
        assert second.jobs_closed == 1  # closure persists while paused
        assert second.jobs_new == 0

        async def _no_sleep(_s: float) -> None:
            return None

        report = await evict_closed_jobs(
            factory, storage_config=cfg, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.blocked is True
        assert report.blocked_reason == "blocked_tombstone_budget"
        async with factory() as session:
            jobs = {
                j.origin_external_id: j
                for j in await session.scalars(select(Job).where(Job.origin_source_id == source_id))
            }
        assert jobs["z"].status is JobStatus.CLOSED  # eviction paused, job retained
        assert sorted(jobs) == ["x", "z"]
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_e_r02_resumption_drains_oldest_first_exactly_once(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        cfg = await _cap_config(factory, room_rows=3)
        await _set_budget(factory, measured_bytes=390 * MIB)
        wave = await _ingest(factory, source_id, [f"d0{i}" for i in range(1, 6)], cfg)
        assert wave.admission_deferred == 3 and wave.deferred_overflow == 2
        now = datetime.now(UTC)
        async with factory() as session:
            for ext, days in (("d01", 3), ("d02", 2), ("d03", 1)):
                await session.execute(
                    text(
                        "UPDATE job_tombstone SET first_deferred_at = :t "
                        "WHERE origin_source_id = :sid AND origin_external_id = :ext "
                        "AND kind = 'quota_deferred'"
                    ),
                    {"t": now - timedelta(days=days), "sid": source_id, "ext": ext},
                )
            await session.commit()

        # Budget freed (simulated via budget state): production caps,
        # quota headroom for exactly two admissions.
        await _set_budget(factory, measured_bytes=10 * MIB)
        # Retained basis (E-R01): ceil(3 deferred * 936 * 1.55) = 4,353;
        # marginal per admission from the calibrated estimate.
        _cfg = AdmissionConfig()
        _marginal = estimate_admission_bytes(
            new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=_cfg
        )
        quota = 4353 + 2 * _marginal + 100
        drain_cfg = AdmissionConfig(source_quota_bytes_override=quota)
        drained = await _ingest(factory, source_id, ["d05", "d04", "d03", "d02", "d01"], drain_cfg)
        assert drained.jobs_new == 2 and drained.deferred_admitted == 2
        async with factory() as session:
            jobs = sorted(
                j.origin_external_id
                for j in await session.scalars(select(Job).where(Job.origin_source_id == source_id))
            )
        assert jobs == ["d01", "d02"]  # oldest recorded first
        rows = await _deferred_rows(factory, source_id)
        assert rows["d03"]["state"] == "active"
        # Overflow identities are recorded once the cap has room.
        assert rows["d04"]["state"] == "active"
        assert rows["d05"]["state"] == "active"
        assert rows["d01"]["state"] == "admitted"
        admitted_at = rows["d01"]["admitted_at"]

        rest = await _ingest(factory, source_id, ["d01", "d02", "d03", "d04", "d05"], BIG_QUOTA)
        assert rest.jobs_new == 3
        again = await _ingest(factory, source_id, ["d01", "d02", "d03", "d04", "d05"], BIG_QUOTA)
        assert again.jobs_new == 0
        async with factory() as session:
            jobs = list(await session.scalars(select(Job).where(Job.origin_source_id == source_id)))
        assert len(jobs) == 5  # exactly once per identity
        rows = await _deferred_rows(factory, source_id)
        assert all(r["state"] == "admitted" for r in rows.values())
        assert rows["d01"]["admitted_at"] == admitted_at
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_e_r02_concurrent_reserves_respect_cap(db_engine) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from jobindex.settings import get_settings

    engine = create_async_engine(get_settings().database_url, pool_size=8, max_overflow=0)
    factory = _factory(engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        cfg = await _cap_config(factory, room_rows=3)
        await _set_budget(factory, measured_bytes=390 * MIB)
        await _ingest(factory, source_id, ["a", "b"], cfg)  # est 1860, room for 1

        async def attempt(ext: str):
            ctx = _ctx(factory, cfg)
            plan = await reserve_admission(
                ctx, source_id=source_id, fetch_run_id=None, external_ids=[ext]
            )
            return ctx, plan

        (ctx1, plan1), (ctx2, plan2) = await asyncio.gather(attempt("c1"), attempt("c2"))
        recorded = sorted([plan1.est_deferred, plan2.est_deferred])
        overflow = sorted([plan1.deferred_overflow, plan2.deferred_overflow])
        assert recorded == [0, 1]  # in-flight accounting: exactly one records
        assert overflow == [0, 1]
        for ctx, plan in ((ctx1, plan1), (ctx2, plan2)):
            assert await release_reservation(ctx, plan)
    finally:
        await _cleanup(factory, snap, [source_id])
        await engine.dispose()


async def test_e_r02_churn_vanish_prune_frees_record_cap(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        cfg = await _cap_config(factory, room_rows=3)
        await _set_budget(factory, measured_bytes=390 * MIB)
        await _ingest(factory, source_id, ["a1", "a2", "a3"], cfg)
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE job_tombstone SET last_seen_at = now() - interval '100 hours', "
                    "first_deferred_at = now() - interval '100 hours' "
                    "WHERE origin_source_id = :sid AND kind = 'quota_deferred'"
                ),
                {"sid": source_id},
            )
            await session.commit()
        churn = await _ingest(factory, source_id, ["b1", "b2", "b3"], cfg)
        assert churn.deferred_expired == 3
        # Expired audit rows still occupy the cap until pruned.
        assert churn.admission_deferred == 0 and churn.deferred_overflow == 3
        rows = await _deferred_rows(factory, source_id)
        assert all(r["state"] == "expired" for r in rows.values())

        result = await reconcile_storage_budget(
            factory, config=cfg, now=datetime.now(UTC) + timedelta(days=31)
        )
        assert result.deferred_pruned >= 3
        assert await _deferred_rows(factory, source_id) == {}
        refill = await _ingest(factory, source_id, ["b1", "b2", "b3"], cfg)
        assert refill.admission_deferred == 3 and refill.deferred_overflow == 0
        rows = await _deferred_rows(factory, source_id)
        assert sorted(rows) == ["b1", "b2", "b3"]
        assert all(r["state"] == "active" for r in rows.values())
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_e_r02_fail_closed_overflow_recovers(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        stale_at = datetime.now(UTC) - timedelta(seconds=1000)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=stale_at)
        cfg = await _cap_config(factory, room_rows=1)
        result = await _ingest(factory, source_id, ["a", "b", "c"], cfg)
        assert result.accounting_stale is True
        assert result.jobs_new == 0
        assert result.admission_deferred == 1 and result.deferred_overflow == 2
        rows = await _deferred_rows(factory, source_id)
        assert sorted(rows) == ["a"]
        assert rows["a"]["deferred_reason"] == str(DeferredReason.ACCOUNTING_STALE)
        await _set_budget(factory, measured_bytes=10 * MIB)
        recovered = await _ingest(factory, source_id, ["a", "b", "c"], BIG_QUOTA)
        assert recovered.jobs_new == 3  # overflow identities recover on re-presentation
        async with factory() as session:
            jobs = list(await session.scalars(select(Job).where(Job.origin_source_id == source_id)))
        assert len(jobs) == 3
    finally:
        await _cleanup(factory, snap, [source_id])
