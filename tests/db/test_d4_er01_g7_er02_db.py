"""Decision-4 verification: E-R01 residual, G7 scope, E-R02 safeguards.

E-R01 residual (Phase 4 file 21): lock-timeout fail-closed batches
wrote deferred tombstones without reservation charge. Re-verification
found the precise hole in ``AdmissionPlan.decision_for``: identities
absent from the reserve probe deferred with ``overflow=False`` on
fail-closed plans, so ``record_deferred_posting`` wrote new,
uncapped, uncharged rows. The fix overflows them (counted, no row).
Probed refreshes still write (upsert, no row growth); their churn is
bounded per batch and absorbed by VACUUM/reconciliation, proven
below. Decision-4 measurement (disposable PG16, real ingestion
path, n=3,000): deferred row 936.0 B logical, 1,119.6 B/row
physical incl. indexes; refresh churn 1,097.7 B/refresh pre-VACUUM.
The deferred charge was recalibrated 930 -> 1,451 B
(ceil(936 x 1.55)) so the E-R02 record cap is conservative against
measured physical growth (safeguard 7).

Bound vs the 400 MiB model: deferred stock is capped at
floor(40 MiB / 1,451) = 28,906 rows; at measured physical cost that
is ~30.9 MiB, inside the 40 MiB tombstone hard cap. The timeout
path adds zero new rows (proven below); worst-case refresh churn is
one dead tuple per refreshed row per batch, reused after VACUUM and
absorbed into measured_db_bytes at reconciliation (stale window
900 s, worker-entry self-heal via ensure_fresh_accounting).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import FetchRun, Job, Platform, Source
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    DeferredReason,
    deferred_record_cap,
    evict_closed_jobs,
    finalize_admission,
    reconcile_storage_budget,
    record_deferred_posting,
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
CHARGE = 1451  # ceil(936 * 1.55), Decision-4 recalibrated deferred charge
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
                    key=PLATFORM, display_name="Fake ATS", family="ats",
                    platform_class="C1", wave="S3", transport="api_json",
                    auth_kind="none", coverage_state="outstanding",
                    coverage_reason="test", notes="test",
                )
            )
            await session.flush()
        source = Source(
            platform_key=PLATFORM, tenant_key=f"d4-{uuid4().hex[:8]}",
            display_name="Acme Inc",
            entry_url="https://jobs.fakeats.example/acme",
            transport_class=TransportClass.API_JSON, connector=PLATFORM,
            tenant_status=TenantStatus.VALIDATED, enabled=True,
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
                "DELETE FROM job WHERE origin_source_id = :sid",
                "DELETE FROM fetch_run WHERE source_id = :sid",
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
                "epoch": snap["epoch"], "m": snap["measured_db_bytes"],
                "at": snap["measured_at"], "rb": json.dumps(snap["relation_bytes"]),
                "r": snap["reserved_bytes"], "d": snap["drift_bytes"],
                "da": snap["drift_at"],
            },
        )
        await session.commit()


async def _ingest(factory, source_id: UUID, exts: list[str], config: AdmissionConfig):
    context = AdmissionContext(
        session_factory=factory, config=config, worker_id="d4-test",
        approved_source_ids=[],
    )
    async with factory() as session:
        source = await session.get(Source, source_id)
        assert source is not None
        result = await ingest_listing(
            session, source=source,
            connector=_Connector([_posting(e) for e in exts]),
            admission_context=context,
        )
        await session.commit()
    if result.admission_plan is not None:
        assert await finalize_admission(context, result.admission_plan, committed=True)
    return result


async def _tombstone_rows(factory, source_id: UUID) -> dict[str, dict]:
    async with factory() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT origin_external_id, kind, state, seen_count, "
                    "first_deferred_at, deferred_reason FROM job_tombstone "
                    "WHERE origin_source_id = :sid"
                ),
                {"sid": source_id},
            )
        ).all()
        return {r.origin_external_id: dict(r._mapping) for r in rows}


async def _relation_bytes(factory) -> int:
    async with factory() as session:
        return int(
            (
                await session.execute(
                    text("SELECT pg_total_relation_size('job_tombstone')")
                )
            ).scalar_one()
        )


# ---------------------------------------------------------------- E-R01


async def test_d4_timeout_fail_closed_writes_no_new_deferred_rows(db_engine) -> None:
    """Lock-timeout path: zero new rows, refresh-only writes, no charge."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        # Seed one active deferred row ("known") via the stale path.
        stale = datetime.now(UTC) - timedelta(seconds=1000)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=stale)
        seeded = await _ingest(factory, source_id, ["known"], BIG_QUOTA)
        assert seeded.admission_deferred == 1
        before = await _tombstone_rows(factory, source_id)
        assert set(before) == {"known"}
        first_seen = before["known"]["first_deferred_at"]

        # Fresh accounting, then hold the budget-row lock so the
        # reserve budget lock (position 1) times out at 2 s.
        await _set_budget(factory, measured_bytes=10 * MIB)
        context = AdmissionContext(
            session_factory=factory, config=BIG_QUOTA, worker_id="d4-test",
            approved_source_ids=[],
        )
        async with factory() as holder:
            await holder.execute(
                text("SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE")
            )
            plan = await reserve_admission(
                context, source_id=source_id, fetch_run_id=None,
                external_ids=["known", "brand1", "brand2"],
            )
            await holder.rollback()
        assert plan.reservation_id is None  # timeout: no reservation, no charge
        assert plan.accounting_stale is True
        assert plan.decisions["brand1"].overflow is True
        assert plan.decisions["brand2"].overflow is True
        assert plan.decisions["known"].overflow is False  # probed refresh
        # The E-R01 hole: identity absent from the reserve probe.
        unknown = plan.decision_for("unknown-x", is_existing=False)
        assert unknown.overflow is True
        assert unknown.reason is DeferredReason.ACCOUNTING_STALE

        now = datetime.now(UTC)
        async with factory() as session:
            for ext in ("brand1", "unknown-x", "known"):
                await record_deferred_posting(
                    session, plan=plan, external_id=ext,
                    content_hash=hashlib.sha256(ext.encode()).digest(),
                    description_hash=None, fetch_run_id=None, now=now,
                )
            await session.commit()
        after = await _tombstone_rows(factory, source_id)
        assert set(after) == {"known"}  # zero new rows written uncharged
        assert after["known"]["seen_count"] == before["known"]["seen_count"] + 1
        assert after["known"]["first_deferred_at"] == first_seen

        # No reservation exists, so finalize is a no-op and the
        # reserved counter never moved: uncharged new-row bytes = 0.
        assert await finalize_admission(context, plan, committed=True) is True
        async with factory() as session:
            reserved = (
                await session.execute(
                    text("SELECT reserved_bytes FROM storage_budget_state WHERE id = 1")
                )
            ).scalar_one()
        assert int(reserved) == 0
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_d4_consecutive_timeouts_bounded(db_engine) -> None:
    """Repeated timeout batches: row count and reserved counter constant."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        stale = datetime.now(UTC) - timedelta(seconds=1000)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=stale)
        await _ingest(factory, source_id, [f"k{i}" for i in range(5)], BIG_QUOTA)
        await _set_budget(factory, measured_bytes=10 * MIB)
        context = AdmissionContext(
            session_factory=factory, config=BIG_QUOTA, worker_id="d4-test",
            approved_source_ids=[],
        )
        for wave in range(3):
            async with factory() as holder:
                await holder.execute(
                    text("SELECT id FROM storage_budget_state WHERE id = 1 FOR UPDATE")
                )
                plan = await reserve_admission(
                    context, source_id=source_id, fetch_run_id=None,
                    external_ids=[f"k{i}" for i in range(5)]
                    + [f"new{wave}-{i}" for i in range(20)],
                )
                await holder.rollback()
            assert plan.reservation_id is None
            assert plan.deferred_overflow == 20
            now = datetime.now(UTC)
            async with factory() as session:
                for ext in plan.deferred_external_ids:
                    await record_deferred_posting(
                        session, plan=plan, external_id=ext,
                        content_hash=hashlib.sha256(ext.encode()).digest(),
                        description_hash=None, fetch_run_id=None, now=now,
                    )
                await session.commit()
            rows = await _tombstone_rows(factory, source_id)
            assert len(rows) == 5  # cap-independent: timeout adds no rows
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_d4_deferred_physical_within_charge_and_cap(db_engine) -> None:
    """Measured physical B/row <= charge; capacity x physical <= 40 MiB."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        stale = datetime.now(UTC) - timedelta(seconds=1000)
        await _set_budget(factory, measured_bytes=10 * MIB, measured_at=stale)
        size0 = await _relation_bytes(factory)
        n = 1200
        result = await _ingest(
            factory, source_id, [f"p{i}" for i in range(n)], BIG_QUOTA
        )
        assert result.admission_deferred == n
        size1 = await _relation_bytes(factory)
        physical_per_row = (size1 - size0) / n
        assert physical_per_row <= CHARGE, physical_per_row
        capacity = deferred_record_cap(AdmissionConfig()) // CHARGE
        assert capacity == 28906
        assert capacity * physical_per_row <= 40 * MIB
        assert (
            tombstone_estimated_bytes(
                closed_rows=0, deferred_rows=capacity, inflight_deferred=0,
                config=AdmissionConfig(),
            )
            <= 40 * MIB
        )

        # Refresh churn: one dead tuple per refresh, reused after VACUUM.
        await _ingest(factory, source_id, [f"p{i}" for i in range(n)], BIG_QUOTA)
        size2 = await _relation_bytes(factory)
        assert (size2 - size1) / n <= CHARGE * 1.15
        async with db_engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(text("VACUUM job_tombstone"))
        await _ingest(factory, source_id, [f"p{i}" for i in range(n)], BIG_QUOTA)
        size3 = await _relation_bytes(factory)
        # Post-VACUUM wave reuses dead space: near-zero net growth.
        assert size3 - size2 <= n * 100, (size2, size3)
        rows = await _tombstone_rows(factory, source_id)
        assert len(rows) == n
    finally:
        await _cleanup(factory, snap, [source_id])

# ------------------------------------------------------------------- G7

G7_NOW = datetime(2026, 6, 1, tzinfo=UTC)


async def _no_sleep(_seconds: float) -> None:
    return None


def _g7_job(source_id: UUID, ext: str, status: str, *, closure_days_ago=None):
    from jobindex.db.enums import ClosureEvidence, JobStatus
    from jobindex.db.models import Job as JobModel

    job = JobModel(
        id=uuid4(), origin_source_id=source_id, origin_external_id=ext,
        title=f"Job {ext}", company="G7 Co", company_normalized="g7 co",
        content_hash=f"hash-{ext}".encode(), status=JobStatus(status),
    )
    if status == "closed":
        job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
        job.closure_evidence_at = G7_NOW - timedelta(days=closure_days_ago or 40)
    if status == "stale":
        job.stale_since_at = G7_NOW - timedelta(days=200)
    return job


async def _seed_g7_job(factory, source_id: UUID, ext: str, status: str, *,
                       closure_days_ago=None, events: int = 2) -> UUID:
    from jobindex.db.models import ChangeEvent, JobOccurrence

    async with factory() as session:
        job = _g7_job(source_id, ext, status, closure_days_ago=closure_days_ago)
        session.add(job)
        await session.flush()
        occ = JobOccurrence(
            id=uuid4(), job_id=job.id, source_id=source_id, external_id=ext,
            source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
            apply_urls=[], title_as_posted=job.title,
            last_seen_at=G7_NOW - timedelta(days=1),
            is_live=status == "open",
        )
        session.add(occ)
        await session.flush()
        for i in range(events):
            session.add(ChangeEvent(
                job_id=job.id, occurrence_id=occ.id, field="status",
                old_value="open", new_value=status,
                detected_at=G7_NOW - timedelta(days=40 - i),
            ))
        await session.commit()
        return job.id


async def _g7_counts(factory, job_id: UUID) -> tuple[int, int, int]:
    async with factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT (SELECT count(*) FROM job WHERE id = :j), "
                    "(SELECT count(*) FROM job_occurrence WHERE job_id = :j), "
                    "(SELECT count(*) FROM change_event WHERE job_id = :j)"
                ),
                {"j": job_id},
            )
        ).one()
        return int(row[0]), int(row[1]), int(row[2])


async def _g7_cleanup(factory, source_id: UUID) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "UPDATE retention_state SET run_id = NULL, claim_token = NULL, "
                "lease_until = NULL, cursor_at = NULL, cursor_id = NULL, "
                "batch_size = 50, pause_ms = 250, consecutive_clean = 0, "
                "ewma_ms_per_row = NULL, batch_seq = 0, "
                "horizon_approved_days = NULL, horizon_unapproved_days = NULL, "
                "run_started_at = NULL WHERE task_kind = 'p1_evict'"
            )
        )
        await session.execute(
            text("DELETE FROM retention_batch_log WHERE task_kind = 'p1_evict'")
        )
        await session.commit()


async def test_d4_g7_capture_delete_only_eligible_closed_past_horizon(db_engine) -> None:
    """G7 Option 1 scope: only closed jobs past horizon are captured."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        live_id = await _seed_g7_job(factory, source_id, "live", "open")
        stale_id = await _seed_g7_job(factory, source_id, "stale", "stale")
        recent_id = await _seed_g7_job(
            factory, source_id, "recent", "closed", closure_days_ago=5
        )
        old_id = await _seed_g7_job(
            factory, source_id, "old", "closed", closure_days_ago=40, events=3
        )
        # storage_config lifts the pressure caps: this shared test DB
        # carries tombstone dead space from the physical-growth test.
        report = await evict_closed_jobs(
            factory, now=G7_NOW, approved_source_ids=[], sleep=_no_sleep,
            storage_config=AdmissionConfig(
                tombstone_soft_cap_bytes=10**12, tombstone_hard_cap_bytes=10**12
            ),
        )
        assert report.totals["evicted"] == 1
        assert report.totals["change_events_deleted"] == 3
        assert report.totals["tombstones_written"] == 1
        # Eligible job: captured then deleted, atomically in one batch.
        assert await _g7_counts(factory, old_id) == (0, 0, 0)
        async with factory() as session:
            tomb = (
                await session.execute(
                    text(
                        "SELECT change_event_count, last_change_at, "
                        "closure_evidence_kind, closure_evidence_at, "
                        "first_seen_at, content_hash FROM job_tombstone "
                        "WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'old' AND kind = 'closed_evicted'"
                    ),
                    {"sid": source_id},
                )
            ).one()
        assert tomb.change_event_count == 3
        assert tomb.last_change_at == G7_NOW - timedelta(days=38)
        assert tomb.closure_evidence_at == G7_NOW - timedelta(days=40)
        assert tomb.first_seen_at is not None
        # Negative scope: live, stale-unconfirmed and recently-closed
        # jobs are never captured; rows and events stay intact.
        for job_id in (live_id, stale_id, recent_id):
            assert await _g7_counts(factory, job_id) == (1, 1, 2)
        rows = await _tombstone_rows(factory, source_id)
        assert set(rows) == {"old"}
        # Batch accounting preserved: one batch log row, evicted=1.
        async with factory() as session:
            logs = (
                await session.execute(
                    text(
                        "SELECT evicted, tombstones_written FROM retention_batch_log "
                        "WHERE task_kind = 'p1_evict'"
                    )
                )
            ).all()
        assert [(int(r.evicted), int(r.tombstones_written)) for r in logs] == [(1, 1)]
    finally:
        await _g7_cleanup(factory, source_id)
        await _cleanup(factory, snap, [source_id])


async def test_d4_g7_capture_delete_atomic_on_lock_timeout(db_engine) -> None:
    """Mid-batch lock timeout rolls back capture+delete as one unit."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        old_id = await _seed_g7_job(
            factory, source_id, "old", "closed", closure_days_ago=40, events=2
        )
        # Holder on its own engine: the db_engine pool (2 conns) must
        # stay free for the eviction run and mid-run assertions. A
        # timed-out batch does not consume batch_seq and the stop
        # rule needs a seeded EWMA, so the run retries against the
        # held lock until it clears; each retry must roll back whole.
        from sqlalchemy.ext.asyncio import create_async_engine

        from jobindex.settings import get_settings

        holder_engine = create_async_engine(
            get_settings().database_url, pool_pre_ping=False, pool_size=1
        )
        holder_factory = async_sessionmaker(holder_engine, expire_on_commit=False)
        try:
            async with holder_factory() as holder:
                await holder.execute(
                    text("SELECT id FROM change_event WHERE job_id = :j FOR UPDATE"),
                    {"j": old_id},
                )
                task = asyncio.create_task(
                    evict_closed_jobs(
                        factory, now=G7_NOW, approved_source_ids=[],
                        sleep=_no_sleep, lock_timeout_ms=300,
                        storage_config=AdmissionConfig(
                            tombstone_soft_cap_bytes=10**12,
                            tombstone_hard_cap_bytes=10**12,
                        ),
                    )
                )
                await asyncio.sleep(1.5)  # several 300 ms timeouts elapse
                # Nothing captured, nothing deleted mid-contention:
                # every timed-out batch rolled back as one unit.
                assert await _g7_counts(factory, old_id) == (1, 1, 2)
                assert await _tombstone_rows(factory, source_id) == {}
                await holder.rollback()
                report = await asyncio.wait_for(task, timeout=30)
        finally:
            await holder_engine.dispose()
        assert any(b["timed_out"] for b in report.batches)
        # After the lock clears the same job evicts cleanly, whole.
        assert report.totals["evicted"] == 1
        assert await _g7_counts(factory, old_id) == (0, 0, 0)
        rows = await _tombstone_rows(factory, source_id)
        assert set(rows) == {"old"}
    finally:
        await _g7_cleanup(factory, source_id)
        await _cleanup(factory, snap, [source_id])

# ----------------------------------------------------------------- E-R02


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
        # room_rows=0 still needs a positive cap: baseline+1 admits
        # no row (one charge is 1,451 B) but stays valid.
        deferred_record_cap_bytes=max(baseline + room_rows * CHARGE, baseline + 1),
        source_quota_bytes_override=10**12,
    )


async def _ingest_postings(factory, source_id: UUID, postings, config):
    context = AdmissionContext(
        session_factory=factory, config=config, worker_id="d4-test",
        approved_source_ids=[],
    )
    async with factory() as session:
        source = await session.get(Source, source_id)
        result = await ingest_listing(
            session, source=source, connector=_Connector(postings),
            admission_context=context,
        )
        await session.commit()
    if result.admission_plan is not None:
        assert await finalize_admission(context, result.admission_plan, committed=True)
    return result, context


async def _overflow_block(factory) -> dict:
    async with factory() as session:
        rb = (
            await session.execute(
                text("SELECT relation_bytes FROM storage_budget_state WHERE id = 1")
            )
        ).scalar_one()
    return dict((rb or {}).get("_deferred_overflow") or {})


async def test_d4_er02_metrics_distinguish_and_overflow_never_indexed(db_engine) -> None:
    """Safeguards 1-3: five-way metric split; overflow unindexed, no closure."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        await _set_budget(factory, measured_bytes=10 * MIB)
        first, _ = await _ingest_postings(
            factory, source_id, [_posting("keep")], BIG_QUOTA
        )
        assert first.jobs_new == 1

        cfg = await _cap_config(factory, room_rows=1)
        await _set_budget(factory, measured_bytes=390 * MIB)  # pause band
        result, _ = await _ingest_postings(
            factory, source_id,
            [
                _posting("keep", title="keep changed title"),
                _posting("d1"), _posting("o1"), _posting("o2"),
            ],
            cfg,
        )
        # Safeguard 1: fetched/admitted/updated/deferred/overflow split.
        assert result.jobs_found == 4
        assert result.jobs_new == 0
        assert result.jobs_updated == 1
        assert result.admission_deferred == 1
        assert result.deferred_overflow == 2
        assert result.jobs_closed == 0
        async with factory() as session:
            run = (
                await session.execute(
                    text(
                        "SELECT jobs_found, jobs_new, jobs_updated, jobs_closed, "
                        "admission_deferred, deferred_overflow FROM fetch_run "
                        "WHERE id = :rid"
                    ),
                    {"rid": result.fetch_run_id},
                )
            ).one()
            job_exts = sorted(
                (
                    await session.execute(
                        text(
                            "SELECT origin_external_id FROM job "
                            "WHERE origin_source_id = :sid"
                        ),
                        {"sid": source_id},
                    )
                ).scalars()
            )
        assert (run.jobs_found, run.jobs_new, run.jobs_updated) == (4, 0, 1)
        assert run.admission_deferred == 1 and run.deferred_overflow == 2
        # Safeguard 2: overflow identities are never indexed.
        assert job_exts == ["keep"]
        rows = await _tombstone_rows(factory, source_id)
        assert set(rows) == {"d1"}

        # Safeguard 3: overflow absence is never closure evidence.
        # A complete listing without the overflow identities closes
        # nothing and expires nothing (d1 seen recently, vanish-safe).
        await _set_budget(factory, measured_bytes=390 * MIB)
        absent, _ = await _ingest_postings(
            factory, source_id, [_posting("keep", title="keep changed title")], cfg
        )
        assert absent.jobs_closed == 0
        assert absent.deferred_expired == 0
        async with factory() as session:
            status = (
                await session.execute(
                    text(
                        "SELECT status FROM job WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'keep'"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
            closed_events = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM change_event ce JOIN job j "
                        "ON j.id = ce.job_id WHERE j.origin_source_id = :sid "
                        "AND ce.field = 'status' AND ce.new_value = 'closed'"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert status == "open"
        assert int(closed_events) == 0
    finally:
        await _cleanup(factory, snap, [source_id])


async def test_d4_er02_overflow_exactly_once_bounded_and_visible(db_engine) -> None:
    """Safeguards 4-6, 8: no double-count, O(1) accounting, artifact."""
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    source_id = await _seed_source(factory)
    try:
        cfg = await _cap_config(factory, room_rows=0)
        await _set_budget(factory, measured_bytes=390 * MIB)
        result, context = await _ingest_postings(
            factory, source_id, [_posting("x1"), _posting("x2"), _posting("x3")], cfg
        )
        assert result.deferred_overflow == 3 and result.admission_deferred == 0
        block = await _overflow_block(factory)
        assert block["presentations"] == 3

        # Safeguard 4: finalize retry does not double-count.
        assert await finalize_admission(context, result.admission_plan, committed=True)
        assert (await _overflow_block(factory))["presentations"] == 3

        # Safeguard 5: accounting storage is bounded (fixed key set,
        # per-reason map over the closed reason enum, small JSON).
        assert set(block) <= {
            "presentations", "by_reason", "first_at", "last_at", "record_cap_bytes",
        }
        assert set(block["by_reason"]) <= {
            str(r) for r in DeferredReason
        }
        assert len(json.dumps(block)) < 512

        # Reconciliation carries the block forward unchanged and the
        # artifact surfaces it with limitation fields (safeguards 6, 8).
        await reconcile_storage_budget(factory, config=AdmissionConfig())
        assert (await _overflow_block(factory))["presentations"] == 3
        async with factory() as session:
            rb = (
                await session.execute(
                    text("SELECT relation_bytes FROM storage_budget_state WHERE id = 1")
                )
            ).scalar_one()
        history = rb["_s2"]["artifact_history"]
        artifact = history[-1]["artifact"]
        overflow = artifact["deferred_overflow"]
        assert overflow["presentations"]["value"] == 3
        assert "never indexed" in overflow["coverage_limitation"]
        assert "not a physical reclaim claim" in overflow["physical_limitation"]
        assert artifact["storage_space"]["physically_reclaimed_bytes"] == {
            "value": None, "label": "not measured",
        }

        # Recovery on re-presentation admits exactly once and does
        # not recount the earlier overflow presentation. Free the
        # budget without wiping relation_bytes (production reconcile
        # carries the overflow block forward; _set_budget resets it).
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET measured_db_bytes = :m, "
                    "measured_at = now(), reserved_bytes = 0, updated_at = now() "
                    "WHERE id = 1"
                ),
                {"m": 10 * MIB},
            )
            await session.commit()
        recovered, _ = await _ingest_postings(
            factory, source_id, [_posting("x1")], BIG_QUOTA
        )
        assert recovered.jobs_new == 1
        assert (await _overflow_block(factory))["presentations"] == 3
        again, _ = await _ingest_postings(
            factory, source_id, [_posting("x1")], BIG_QUOTA
        )
        assert again.jobs_new == 0
        async with factory() as session:
            n = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'x1'"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert int(n) == 1
    finally:
        await _cleanup(factory, snap, [source_id])
