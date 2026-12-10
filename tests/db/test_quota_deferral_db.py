"""DB tests for S-4 deferred reconsideration (Track E Phase 3, T-S4-01..09).

End-to-end through the generic ingestion engine (plus one Greenhouse
dispatch case) on real-commit fixtures: deferral, re-presentation,
exactly-once admission, vanish expiry, oldest-first fairness, and
fail-closed recovery. Admission is reserve -> persist -> true-up ->
delta across transactions, so every ingest here commits for real and
finalizes its reservation.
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
from jobindex.db.ingestion import ingest_dispatch, ingest_listing
from jobindex.db.models import Job, JobCluster, Platform, Source
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    DeferredReason,
    estimate_admission_bytes,
    finalize_admission,
    schedule_deferred_reconsideration,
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
MARGINAL = estimate_admission_bytes(
    new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=AdmissionConfig()
)
DEFERRED_MARGINAL = estimate_admission_bytes(
    new_jobs=0, new_occurrences=0, deferred=1, accepted_count=1, config=AdmissionConfig()
)
# E-R01: retained deferred tombstones are charged on the conservative
# basis (safety factor applied): ceil(936 * 1.55) = 1,451 B each
# (Decision-4 measured logical width, disposable PG16).
RETAINED_DEFERRED = -(-(936 * 155) // 100)
SMALL_QUOTA = AdmissionConfig(source_quota_bytes_override=DEFERRED_MARGINAL)
BIG_QUOTA = AdmissionConfig(source_quota_bytes_override=10**12)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _posting(
    external_id: str, *, title: str | None = None, description: str = "<p>Build things</p>"
) -> RawPosting:
    return RawPosting(
        external_id=external_id,
        title=title or f"{external_id} specialist",
        source_url=f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html=description,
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

    def __init__(self, postings: list[RawPosting], *, complete: bool = True):
        self.postings = postings
        self.complete = complete

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        if cursor is None:
            if self.complete:
                return ListingPage(postings=tuple(self.postings), is_last=True)
            return ListingPage(postings=tuple(self.postings), next_cursor="c2")
        raise RuntimeError("upstream exploded")

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        return posting_


async def _seed_source(factory: async_sessionmaker[AsyncSession]) -> UUID:
    async with factory() as session:
        existing = await session.get(Platform, PLATFORM)
        if existing is None:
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
            tenant_key=f"acme-{uuid4().hex[:8]}",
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
    measured_bytes: int = 10 * MIB,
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


def _ctx(
    factory: async_sessionmaker[AsyncSession], config: AdmissionConfig
) -> AdmissionContext:
    return AdmissionContext(
        session_factory=factory,
        worker_id="quota-test",
        config=config,
        approved_source_ids=[],
    )


async def _ingest(factory, source_id: UUID, connector: _Connector, config: AdmissionConfig):
    ctx = _ctx(factory, config)
    async with factory() as session:
        source = await session.get(Source, source_id)
        assert source is not None
        result = await ingest_listing(
            session, source=source, connector=connector, admission_context=ctx
        )
        await session.commit()
    if result.admission_plan is not None:
        assert await finalize_admission(ctx, result.admission_plan, committed=True)
    return result


async def _tombstone(factory, source_id: UUID, ext: str, kind: str = "quota_deferred"):
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT state, deferred_reason, first_deferred_at, last_seen_at, "
                    "seen_count, admitted_job_id, admitted_at, content_hash, "
                    "description_hash, cluster_id, quota_snapshot, "
                    "closure_evidence_kind, first_seen_at "
                    "FROM job_tombstone WHERE origin_source_id = :sid "
                    "AND origin_external_id = :ext AND kind = :kind"
                ),
                {"sid": source_id, "ext": ext, "kind": kind},
            )
        ).first()
        return dict(row._mapping) if row is not None else None


async def _jobs(factory, source_id: UUID) -> list[Job]:
    async with factory() as session:
        return list(
            await session.scalars(select(Job).where(Job.origin_source_id == source_id))
        )


async def _backdate_deferred(factory, source_id: UUID, ext: str, when: datetime) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE job_tombstone SET first_deferred_at = :t, last_seen_at = :t "
                "WHERE origin_source_id = :sid AND origin_external_id = :ext "
                "AND kind = 'quota_deferred'"
            ),
            {"t": when, "sid": source_id, "ext": ext},
        )
        await session.commit()


async def _backdate_stale(factory, source_id: UUID, ext: str) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE job SET stale_since_at = :t WHERE origin_source_id = :sid "
                "AND origin_external_id = :ext"
            ),
            {"t": datetime.now(UTC) - timedelta(hours=73), "sid": source_id, "ext": ext},
        )
        await session.commit()

async def test_t_s4_01_deferred_then_admitted_exactly_once(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        deferred = await _ingest(factory, source_id, _Connector([_posting("a")]), SMALL_QUOTA)
        assert deferred.jobs_new == 0 and deferred.admission_deferred == 1
        assert await _jobs(factory, source_id) == []
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb is not None and tomb["state"] == "active"
        assert tomb["deferred_reason"] == "source_quota"

        admitted = await _ingest(factory, source_id, _Connector([_posting("a")]), BIG_QUOTA)
        assert admitted.jobs_new == 1 and admitted.deferred_admitted == 1
        jobs = await _jobs(factory, source_id)
        assert len(jobs) == 1
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb["state"] == "admitted"
        assert tomb["admitted_job_id"] == jobs[0].id
        admitted_at = tomb["admitted_at"]

        again = await _ingest(factory, source_id, _Connector([_posting("a")]), BIG_QUOTA)
        assert again.jobs_new == 0
        assert len(await _jobs(factory, source_id)) == 1
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb["admitted_at"] == admitted_at  # consumed exactly once
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_01_concurrent_persist_yields_one_job(db_engine) -> None:
    # Two concurrent persists each hold a persist session while their
    # reserve/finalize micro-transactions need further connections;
    # the shared fixture pool (size 2) would starve. Production uses
    # NullPool; this test gets its own adequately sized pool.
    from sqlalchemy.ext.asyncio import create_async_engine

    from jobindex.settings import get_settings

    engine = create_async_engine(
        get_settings().database_url, pool_size=8, max_overflow=0
    )
    factory = _factory(engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(factory, source_id, _Connector([_posting("b")]), SMALL_QUOTA)

        async def attempt():
            return await _ingest(factory, source_id, _Connector([_posting("b")]), BIG_QUOTA)

        results = await asyncio.gather(attempt(), attempt(), return_exceptions=True)
        successes = [r for r in results if not isinstance(r, BaseException)]
        assert successes, f"both concurrent persists failed: {results!r}"
        jobs = [j for j in await _jobs(factory, source_id) if j.origin_external_id == "b"]
        assert len(jobs) == 1
        tomb = await _tombstone(factory, source_id, "b")
        assert tomb["state"] == "admitted" and tomb["admitted_job_id"] == jobs[0].id
        # A later re-presentation is an update, never a duplicate.
        await _ingest(factory, source_id, _Connector([_posting("b")]), BIG_QUOTA)
        jobs = [j for j in await _jobs(factory, source_id) if j.origin_external_id == "b"]
        assert len(jobs) == 1
    finally:
        await _cleanup(factory, snap, [source_id])
        await engine.dispose()


async def test_t_s4_02_vanish_expires_deferred(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(factory, source_id, _Connector([_posting("a")]), SMALL_QUOTA)
        await _backdate_deferred(factory, source_id, "a", datetime.now(UTC) - timedelta(hours=100))
        result = await _ingest(factory, source_id, _Connector([]), BIG_QUOTA)
        assert result.listing_complete is True
        assert result.deferred_expired == 1
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb["state"] == "expired"
        assert tomb["closure_evidence_kind"] is None  # no fabricated closure
        assert await _jobs(factory, source_id) == []
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_03_incomplete_listing_expires_nothing(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(factory, source_id, _Connector([_posting("a")]), SMALL_QUOTA)
        backdated = datetime.now(UTC) - timedelta(hours=100)
        await _backdate_deferred(factory, source_id, "a", backdated)
        result = await _ingest(
            factory, source_id, _Connector([_posting("x")], complete=False), BIG_QUOTA
        )
        assert result.listing_complete is False
        assert result.deferred_expired == 0
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb["state"] == "active"
        assert tomb["last_seen_at"] == backdated
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_04_tombstone_alone_never_admits(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(factory, source_id, _Connector([_posting("a")]), SMALL_QUOTA)
        far_future = datetime.now(UTC) + timedelta(days=30)
        async with factory() as session:
            await session.execute(
                text("UPDATE source SET next_due_at = :t WHERE id = :sid"),
                {"t": far_future, "sid": source_id},
            )
            scheduled = await schedule_deferred_reconsideration(session)
            await session.commit()
            due = (
                await session.execute(
                    text("SELECT next_due_at FROM source WHERE id = :sid"),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert source_id in scheduled
        assert due <= datetime.now(UTC) + timedelta(seconds=3600)
        # Quota freed but no re-presentation: still no job.
        assert await _jobs(factory, source_id) == []
        result = await _ingest(factory, source_id, _Connector([_posting("a")]), BIG_QUOTA)
        assert result.jobs_new == 1
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_05_oldest_first(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(
            factory,
            source_id,
            _Connector([_posting("a"), _posting("b"), _posting("c")]),
            SMALL_QUOTA,
        )
        now = datetime.now(UTC)
        await _backdate_deferred(factory, source_id, "a", now - timedelta(days=3))
        await _backdate_deferred(factory, source_id, "b", now - timedelta(days=2))
        await _backdate_deferred(factory, source_id, "c", now - timedelta(days=1))
        # Retained deferred estimate = 3*1,451 (E-R01 conservative
        # basis); headroom for exactly one job.
        quota = 3 * RETAINED_DEFERRED + MARGINAL + 100
        cfg = AdmissionConfig(source_quota_bytes_override=quota)
        result = await _ingest(
            factory,
            source_id,
            _Connector([_posting("c"), _posting("b"), _posting("a")]),
            cfg,
        )
        assert result.jobs_new == 1 and result.deferred_admitted == 1
        assert result.admission_deferred == 2
        jobs = await _jobs(factory, source_id)
        assert [j.origin_external_id for j in jobs] == ["a"]
        for ext in ("b", "c"):
            tomb = await _tombstone(factory, source_id, ext)
            assert tomb["state"] == "active"
            assert tomb["seen_count"] == 2  # re-presentation refreshed
            assert tomb["quota_snapshot"]["quota_bytes"] == quota
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_06_cross_source_fairness(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    s1 = await _seed_source(factory)
    s2 = await _seed_source(factory)
    try:
        await _set_budget(factory)
        for sid in (s1, s2):
            await _ingest(
                factory, sid, _Connector([_posting("a1"), _posting("a2")]), SMALL_QUOTA
            )
            now = datetime.now(UTC)
            await _backdate_deferred(factory, sid, "a1", now - timedelta(days=2))
            await _backdate_deferred(factory, sid, "a2", now - timedelta(days=1))
        quota = 2 * RETAINED_DEFERRED + MARGINAL + 100
        cfg = AdmissionConfig(source_quota_bytes_override=quota)
        for sid in (s1, s2):
            result = await _ingest(
                factory, sid, _Connector([_posting("a2"), _posting("a1")]), cfg
            )
            assert result.jobs_new == 1
            assert result.admission_plan is not None
            assert result.admission_plan.source_quota_bytes == quota
            jobs = await _jobs(factory, sid)
            assert [j.origin_external_id for j in jobs] == ["a1"]
            tomb = await _tombstone(factory, sid, "a2")
            assert tomb["state"] == "active"
    finally:
        await _cleanup(factory, snap, [s1, s2])


async def test_t_s4_07_content_changed_on_representation(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(
            factory,
            source_id,
            _Connector([_posting("a", description="<p>Version one</p>")]),
            SMALL_QUOTA,
        )
        before = await _tombstone(factory, source_id, "a")
        result = await _ingest(
            factory,
            source_id,
            _Connector(
                [_posting("a", title="a lead specialist", description="<p>Version two</p>")]
            ),
            BIG_QUOTA,
        )
        assert result.jobs_new == 1
        jobs = await _jobs(factory, source_id)
        assert jobs[0].title == "a lead specialist"
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb["content_hash"] == jobs[0].content_hash
        assert tomb["description_hash"] == jobs[0].description_hash
        assert tomb["content_hash"] != before["content_hash"]
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_08_evicted_identity_deferred_then_rejoins(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(factory, source_id, _Connector([_posting("canon")]), BIG_QUOTA)
        now = datetime.now(UTC)
        first_seen = now - timedelta(days=200)
        async with factory() as session:
            canon = (
                await session.scalars(select(Job).where(Job.origin_source_id == source_id))
            ).one()
            canon.is_canonical = True
            await session.flush()
            cluster = JobCluster(id=uuid4(), canonical_job_id=canon.id, dedup_version="test")
            session.add(cluster)
            await session.flush()
            canon.cluster_id = cluster.id
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                    "kind, state, content_hash, description_hash, cluster_id, "
                    "was_canonical, closure_evidence_kind, closure_evidence_at, "
                    "first_seen_at, change_event_count, last_change_at, expires_at) "
                    "VALUES (:sid, 'a', 'closed_evicted', 'active', :ch, :dh, :cid, "
                    "false, 'absent_from_full_listing', :closed_at, :fs, 1, :closed_at, "
                    ":expires)"
                ),
                {
                    "sid": source_id,
                    "ch": b"\x01" * 32,
                    "dh": b"\x02" * 32,
                    "cid": cluster.id,
                    "closed_at": now - timedelta(days=100),
                    "fs": first_seen,
                    "expires": now + timedelta(days=900),
                },
            )
            await session.commit()
            cluster_id = cluster.id

        denied = await _ingest(factory, source_id, _Connector([_posting("a")]), SMALL_QUOTA)
        assert denied.jobs_new == 0 and denied.admission_deferred == 1
        closed = await _tombstone(factory, source_id, "a", kind="closed_evicted")
        assert closed["state"] == "active"  # denial touched only quota_deferred
        deferred = await _tombstone(factory, source_id, "a")
        assert deferred["state"] == "active"

        admitted = await _ingest(
            factory,
            source_id,
            _Connector([_posting("canon"), _posting("a")]),
            BIG_QUOTA,
        )
        assert admitted.jobs_new == 1
        jobs = {j.origin_external_id: j for j in await _jobs(factory, source_id)}
        rejoined = jobs["a"]
        assert rejoined.cluster_id == cluster_id
        # B dedup canonical rule (earliest first_seen among live
        # members): the rejoined job's tombstone-restored
        # first_seen (200 d ago) predates the seeded canonical
        # (ingested now), so the rejoin takes canonical and the
        # seeded canonical merges into it.
        assert rejoined.is_canonical is True
        assert rejoined.merged_into_job_id is None
        assert jobs["canon"].is_canonical is False
        assert jobs["canon"].merged_into_job_id == rejoined.id
        assert rejoined.first_seen_at == first_seen
        canonicals = [j for j in jobs.values() if j.is_canonical]
        assert len(canonicals) == 1 and canonicals[0].id == rejoined.id
        closed = await _tombstone(factory, source_id, "a", kind="closed_evicted")
        assert closed["state"] == "admitted"
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s4_09_fail_closed_deferral_recovers(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        stale_at = datetime.now(UTC) - timedelta(seconds=1000)
        await _set_budget(factory, measured_at=stale_at)
        result = await _ingest(factory, source_id, _Connector([_posting("a")]), BIG_QUOTA)
        assert result.accounting_stale is True
        assert result.jobs_new == 0 and result.admission_deferred == 1
        tomb = await _tombstone(factory, source_id, "a")
        assert tomb["deferred_reason"] == "accounting_stale"
        # Accounting recovers (fresh measurement): admission resumes
        # on re-presentation with no operator action.
        await _set_budget(factory)
        recovered = await _ingest(factory, source_id, _Connector([_posting("a")]), BIG_QUOTA)
        assert recovered.jobs_new == 1 and recovered.deferred_admitted == 1
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s1_03_stale_accounting_still_updates_and_closes(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(
            factory, source_id, _Connector([_posting("x"), _posting("z")]), BIG_QUOTA
        )
        stale_at = datetime.now(UTC) - timedelta(seconds=1000)
        await _set_budget(factory, measured_at=stale_at)
        listing = _Connector([_posting("x", title="x senior specialist"), _posting("y")])
        first = await _ingest(factory, source_id, listing, BIG_QUOTA)
        assert first.accounting_stale is True
        assert first.jobs_new == 0 and first.admission_deferred == 1
        assert first.jobs_updated == 1  # existing-job update persists
        assert first.jobs_stale == 1
        await _backdate_stale(factory, source_id, "z")  # closure view needs stale > 72h
        second = await _ingest(factory, source_id, listing, BIG_QUOTA)
        assert second.jobs_closed == 1  # closure persists under stale accounting
        jobs = {j.origin_external_id: j for j in await _jobs(factory, source_id)}
        assert jobs["z"].status is JobStatus.CLOSED
        assert "y" not in jobs
        tomb = await _tombstone(factory, source_id, "y")
        assert tomb["deferred_reason"] == "accounting_stale"
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_t_s1_09_pause_band_closures_bypass(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory)
        await _ingest(
            factory, source_id, _Connector([_posting("x"), _posting("z")]), BIG_QUOTA
        )
        await _set_budget(factory, measured_bytes=370 * MIB)
        listing = _Connector([_posting("x"), _posting("y")])
        first = await _ingest(factory, source_id, listing, BIG_QUOTA)
        assert first.jobs_new == 0 and first.admission_deferred == 1
        assert first.admission_plan is not None
        assert first.admission_plan.decisions["y"].reason is DeferredReason.GLOBAL_BUDGET
        assert first.jobs_stale == 1
        await _backdate_stale(factory, source_id, "z")
        second = await _ingest(factory, source_id, listing, BIG_QUOTA)
        assert second.jobs_closed == 1
        # Incomplete listing in the same band closes nothing.
        await _ingest(
            factory, source_id, _Connector([_posting("x"), _posting("w")]), BIG_QUOTA
        )
        partial = await _ingest(
            factory, source_id, _Connector([_posting("x")], complete=False), BIG_QUOTA
        )
        assert partial.jobs_closed == 0 and partial.jobs_stale == 0
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_greenhouse_dispatch_deferral_and_admission(db_engine) -> None:
    """One Greenhouse-path S-4 case through ingest_dispatch."""
    from unittest.mock import patch

    import httpx

    from jobindex.connectors.context import ConnectorConfig, ConnectorContext
    from jobindex.connectors.greenhouse import GreenhouseConnector, discover_board
    from jobindex.db.greenhouse import register_board

    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id: UUID | None = None
    try:
        await _set_budget(factory)
        tenant = discover_board("https://boards.greenhouse.io/" + uuid4().hex)
        async with factory() as session:
            source_id = await register_board(session, tenant.entry_url)
            source = await session.get(Source, source_id)
            assert source is not None
            source.enabled, source.tenant_status = True, TenantStatus.VALIDATED
            await session.commit()
        rows = [
            {
                "id": 4242,
                "title": "Platform Engineer",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/4242",
                "location": {"name": "Austin, TX"},
                "content": "Build platforms",
                "updated_at": "2026-12-01T10:00:00+00:00",
            }
        ]

        async def run_dispatch(config: AdmissionConfig):
            ctx = _ctx(factory, config)
            config_ctx = ConnectorConfig("greenhouse", tenant, str(source_id), max_attempts=1)
            context = ConnectorContext(config_ctx)
            response = httpx.Response(
                200, json={"jobs": rows, "meta": {"total": 1}}
            )
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _: response)
            ) as client:
                with patch.object(context, "_client", client):
                    connector = GreenhouseConnector(context)
                    async with factory() as session:
                        source = await session.get(Source, source_id)
                        assert source is not None
                        result = await ingest_dispatch(
                            session,
                            source=source,
                            connector=connector,
                            admission_context=ctx,
                        )
                        await session.commit()
            if result.admission_plan is not None:
                assert await finalize_admission(ctx, result.admission_plan, committed=True)
            return result

        deferred = await run_dispatch(SMALL_QUOTA)
        assert deferred.jobs_new == 0 and deferred.admission_deferred == 1
        assert await _jobs(factory, source_id) == []
        tomb = await _tombstone(factory, source_id, "4242")
        assert tomb is not None and tomb["state"] == "active"

        admitted = await run_dispatch(BIG_QUOTA)
        assert admitted.jobs_new == 1 and admitted.deferred_admitted == 1
        jobs = await _jobs(factory, source_id)
        assert len(jobs) == 1 and jobs[0].origin_external_id == "4242"
    finally:
        await _cleanup(factory, snap, [source_id] if source_id else [])
