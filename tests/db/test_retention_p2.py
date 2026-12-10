"""DB tests for P2 closed-job occurrence pruning + S-3 controller (T-S3-01, 03-08).

Real commits throughout (db_session_commit / async_sessionmaker on db_engine)
so deferred liveness/counter triggers fire exactly as in production. Every
test seeds its own platform/source and cleans up in FK order.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from jobindex.db import ChangeEvent, FetchRun, Job, JobCluster, JobOccurrence, Source
from jobindex.db.enums import (
    ClosureEvidence,
    FetchOutcome,
    JobStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.retention import (
    BatchController,
    BatchSelection,
    delete_batch,
    invariant_sweep,
    lock_jobs,
    prune_closed_job_occurrences,
    select_batch,
)
from jobindex.settings import get_settings

pytestmark = pytest.mark.db

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"ret_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Retention Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="retention_tenant",
            display_name="Retention Test Tenant",
            entry_url="https://retention.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
        )
    )
    await session.commit()
    return source_id, platform_key


async def _cleanup(
    factory: async_sessionmaker[AsyncSession], source_id: UUID, platform_key: str
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "DELETE FROM change_event WHERE job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)"
            ),
            {"sid": source_id},
        )
        await session.execute(
            text("DELETE FROM job_occurrence WHERE source_id = :sid"), {"sid": source_id}
        )
        await session.execute(
            text("DELETE FROM fetch_run WHERE source_id = :sid"), {"sid": source_id}
        )
        await session.execute(
            text(
                "UPDATE job SET merged_into_job_id = NULL WHERE origin_source_id = :sid"
            ),
            {"sid": source_id},
        )
        await session.execute(
            text("UPDATE job SET cluster_id = NULL WHERE origin_source_id = :sid"),
            {"sid": source_id},
        )
        await session.execute(
            text(
                "DELETE FROM job_cluster WHERE canonical_job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)"
            ),
            {"sid": source_id},
        )
        await session.execute(
            text("DELETE FROM job WHERE origin_source_id = :sid"), {"sid": source_id}
        )
        await session.execute(text("DELETE FROM source WHERE id = :sid"), {"sid": source_id})
        await session.execute(
            text("DELETE FROM platform WHERE key = :key"), {"key": platform_key}
        )
        await session.commit()


def _job(source_id: UUID, ext: str, status: JobStatus, **kwargs: object) -> Job:
    job = Job(
        origin_source_id=source_id,
        origin_external_id=ext,
        title=f"Job {ext}",
        company="Retention Co",
        company_normalized="retention co",
        content_hash=f"hash-{ext}".encode(),
        status=status,
        **kwargs,  # type: ignore[arg-type]
    )
    if status is JobStatus.CLOSED:
        job.closure_evidence_kind = ClosureEvidence.HTTP_404
        job.closure_evidence_at = BASE
    return job


def _occ(
    job_id: UUID, source_id: UUID, ext: str, *, is_live: bool, last_seen_at: datetime
) -> JobOccurrence:
    return JobOccurrence(
        job_id=job_id,
        source_id=source_id,
        external_id=ext,
        source_url=f"https://retention.example.com/jobs/{ext}",
        apply_urls=[f"https://retention.example.com/apply/{ext}"],
        title_as_posted="Retention Job",
        last_seen_at=last_seen_at,
        is_live=is_live,
    )


async def _seed_closed_eligible(
    session: AsyncSession,
    source_id: UUID,
    *,
    n_jobs: int,
    occs_per_job: int,
    start: int = 0,
) -> list[UUID]:
    """Seed closed jobs with non-live occurrences; returns occurrence ids."""
    occ_ids: list[UUID] = []
    counter = start
    for j in range(n_jobs):
        job = _job(source_id, f"closed-{start}-{j}", JobStatus.CLOSED)
        session.add(job)
        await session.flush()
        for _ in range(occs_per_job):
            occ = _occ(
                job.id,
                source_id,
                f"occ-{counter}",
                is_live=False,
                last_seen_at=BASE + timedelta(seconds=counter),
            )
            counter += 1
            session.add(occ)
            await session.flush()
            occ_ids.append(occ.id)
    await session.commit()
    return occ_ids


async def _occ_exists(factory: async_sessionmaker[AsyncSession], occ_id: UUID) -> bool:
    async with factory() as session:
        count = (
            await session.execute(
                text("SELECT count(*) FROM job_occurrence WHERE id = :id"), {"id": occ_id}
            )
        ).scalar_one()
    return int(count) == 1


async def _sweep(factory: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    async with factory() as session:
        return await invariant_sweep(session)


# ============================================================================
# Core P2 correctness
# ============================================================================


async def test_p2_prunes_only_closed_nonlive(db_engine, db_session_commit) -> None:
    factory = _factory(db_engine)
    source_id, platform_key = await _seed_source(db_session_commit)
    try:
        closed = _job(source_id, "core-closed", JobStatus.CLOSED)
        open_job = _job(source_id, "core-open", JobStatus.OPEN)
        stale = _job(
            source_id,
            "core-stale",
            JobStatus.STALE,
            stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        db_session_commit.add_all([closed, open_job, stale])
        await db_session_commit.flush()
        occs = {
            "a1": _occ(closed.id, source_id, "a1", is_live=False, last_seen_at=BASE),
            "a2": _occ(closed.id, source_id, "a2", is_live=False, last_seen_at=BASE),
            "a3": _occ(closed.id, source_id, "a3", is_live=False, last_seen_at=BASE),
            "a4": _occ(closed.id, source_id, "a4", is_live=True, last_seen_at=BASE),
            "b1": _occ(open_job.id, source_id, "b1", is_live=True, last_seen_at=BASE),
            "b2": _occ(open_job.id, source_id, "b2", is_live=False, last_seen_at=BASE),
            "c1": _occ(stale.id, source_id, "c1", is_live=False, last_seen_at=BASE),
        }
        db_session_commit.add_all(list(occs.values()))
        await db_session_commit.flush()
        event = ChangeEvent(
            job_id=closed.id,
            occurrence_id=occs["a1"].id,
            field="title",
            old_value="old",
            new_value="new",
        )
        db_session_commit.add(event)
        await db_session_commit.commit()
        event_id = event.id

        baseline = await _sweep(factory)
        report = await prune_closed_job_occurrences(factory)

        assert report.scan_complete is True
        assert report.reschedule is False
        assert report.totals["pruned"] == 3
        assert report.totals["change_events_unlinked"] == 1
        assert report.totals["est_bytes_reclaimed"] == 3 * 771
        for key in ("a1", "a2", "a3"):
            assert not await _occ_exists(factory, occs[key].id), key
        for key in ("a4", "b1", "b2", "c1"):
            assert await _occ_exists(factory, occs[key].id), key

        async with factory() as session:
            row = (
                await session.execute(
                    text("SELECT occurrence_id, field FROM change_event WHERE id = :id"),
                    {"id": event_id},
                )
            ).one()
        assert row.occurrence_id is None  # audit survives, occurrence link dropped
        assert row.field == "title"

        after = await _sweep(factory)
        assert after["eligible_p2_remaining"] == 0
        assert after["visible_core"] == baseline["visible_core"]
        assert after["closed_with_live_occurrence"] == 1
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_p2_empty_eligible_scan_completes(db_engine, db_session_commit) -> None:
    factory = _factory(db_engine)
    source_id, platform_key = await _seed_source(db_session_commit)
    try:
        job = _job(source_id, "empty-open", JobStatus.OPEN)
        db_session_commit.add(job)
        await db_session_commit.flush()
        db_session_commit.add(
            _occ(job.id, source_id, "empty-occ", is_live=True, last_seen_at=BASE)
        )
        await db_session_commit.commit()

        report = await prune_closed_job_occurrences(factory)
        assert report.batches == []
        assert report.scan_complete is True
        assert report.reschedule is False
        assert report.totals["pruned"] == 0
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_invariant_sweep_counts(db_engine, db_session_commit) -> None:
    factory = _factory(db_engine)
    source_id, platform_key = await _seed_source(db_session_commit)
    try:
        canonical = _job(source_id, "sweep-canonical", JobStatus.OPEN)
        db_session_commit.add(canonical)
        await db_session_commit.flush()
        db_session_commit.add(
            _occ(canonical.id, source_id, "sweep-occ-1", is_live=True, last_seen_at=BASE)
        )
        cluster = JobCluster(canonical_job_id=canonical.id, dedup_version="v1")
        db_session_commit.add(cluster)
        await db_session_commit.flush()
        canonical.cluster_id = cluster.id
        canonical.is_canonical = True

        member = _job(
            source_id,
            "sweep-member",
            JobStatus.OPEN,
            cluster_id=cluster.id,
            is_canonical=False,
            merged_into_job_id=canonical.id,
        )
        db_session_commit.add(member)
        await db_session_commit.flush()
        db_session_commit.add(
            _occ(member.id, source_id, "sweep-occ-2", is_live=True, last_seen_at=BASE)
        )

        closed_live = _job(source_id, "sweep-closed-live", JobStatus.CLOSED)
        closed_dead = _job(source_id, "sweep-closed-dead", JobStatus.CLOSED)
        stale = _job(
            source_id,
            "sweep-stale",
            JobStatus.STALE,
            stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        db_session_commit.add_all([closed_live, closed_dead, stale])
        await db_session_commit.flush()
        db_session_commit.add_all(
            [
                _occ(closed_live.id, source_id, "sweep-occ-3", is_live=True, last_seen_at=BASE),
                _occ(closed_dead.id, source_id, "sweep-occ-4", is_live=False, last_seen_at=BASE),
                _occ(closed_dead.id, source_id, "sweep-occ-5", is_live=False, last_seen_at=BASE),
                _occ(stale.id, source_id, "sweep-occ-6", is_live=False, last_seen_at=BASE),
            ]
        )
        db_session_commit.add(
            FetchRun(
                source_id=source_id,
                started_at=datetime(2020, 1, 2, tzinfo=UTC),
                finished_at=datetime(2020, 1, 2, tzinfo=UTC),
                outcome=FetchOutcome.SUCCESS,
                listing_complete=True,
            )
        )
        await db_session_commit.commit()

        sweep = await _sweep(factory)
        assert sweep["visible_core"] == 1
        assert sweep["open_canonical"] == 1
        assert sweep["closure_candidates"] == 1
        assert sweep["clusters_without_canonical"] == 0
        assert sweep["multi_canonical_clusters"] == 0
        assert sweep["orphan_occurrences"] == 0
        assert sweep["dangling_merged_into"] == 0
        assert sweep["closed_with_live_occurrence"] == 1
        assert sweep["eligible_p2_remaining"] == 2
    finally:
        await _cleanup(factory, source_id, platform_key)


# ============================================================================
# T-S3-01 adaptation under concurrent load
# ============================================================================


async def test_s3_01_adaptation_under_concurrent_load(db_engine) -> None:
    engine = create_async_engine(
        get_settings().database_url,
        pool_size=6,
        max_overflow=0,
        pool_pre_ping=False,
        connect_args={"timeout": 10, "command_timeout": 30},
    )
    factory = _factory(engine)
    source_id = uuid4()
    platform_key = ""
    try:
        async with factory() as session:
            source_id, platform_key = await _seed_source(session)
            await _seed_closed_eligible(session, source_id, n_jobs=4, occs_per_job=50)

        async with factory() as session:
            first30 = list(
                (
                    await session.execute(
                        text(
                            "SELECT o.id FROM job_occurrence o JOIN job j ON j.id = o.job_id "
                            "WHERE NOT o.is_live AND j.status = 'closed' "
                            "ORDER BY o.last_seen_at, o.id LIMIT 30"
                        )
                    )
                ).scalars()
            )
        assert len(first30) == 30

        search_errors: list[Exception] = []

        async def search_loop() -> None:
            for _ in range(60):
                try:
                    async with factory() as session:
                        await session.execute(
                            text(
                                "SELECT count(*) FROM job "
                                "WHERE status = 'open' AND is_canonical"
                            )
                        )
                        await session.execute(
                            text("SELECT count(*) FROM job_occurrence WHERE is_live")
                        )
                except Exception as exc:
                    search_errors.append(exc)
                await asyncio.sleep(0.01)

        controller = BatchController()
        async with factory() as holder:
            await holder.execute(
                text("SELECT id FROM job_occurrence WHERE id IN :ids FOR UPDATE").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": first30},
            )
            report1, _ = await asyncio.gather(
                prune_closed_job_occurrences(factory, controller=controller, max_batches=2),
                search_loop(),
            )
            await holder.commit()

        assert search_errors == []
        assert any(b["skipped_locked"] > 0 for b in report1.batches), report1.batches

        report2 = await prune_closed_job_occurrences(factory, controller=controller)
        assert report2.scan_complete is True
        assert report1.totals["pruned"] + report2.totals["pruned"] == 200
        assert (await _sweep(factory))["eligible_p2_remaining"] == 0
        # Recovery: batch size grows again once contention is released.
        assert any(
            b["batch_size_after"] > b["batch_size_before"] for b in report2.batches
        ), report2.batches
    finally:
        if platform_key:
            await _cleanup(factory, source_id, platform_key)
        await engine.dispose()


# ============================================================================
# T-S3-03 resume + mid-batch rollback
# ============================================================================


async def test_s3_03_resume_and_rollback(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
    try:
        async with factory() as session:
            await _seed_closed_eligible(session, source_id, n_jobs=2, occs_per_job=40)

        report1 = await prune_closed_job_occurrences(factory, max_batches=1)
        assert report1.totals["pruned"] == 50
        assert report1.reschedule is True
        assert report1.cursor is not None

        report2 = await prune_closed_job_occurrences(factory)
        assert report2.scan_complete is True
        assert report1.totals["pruned"] + report2.totals["pruned"] == 80
        assert (await _sweep(factory))["eligible_p2_remaining"] == 0
        for batch in report2.batches:
            if batch["cursor_before"] is not None:
                assert batch["cursor_after"] >= batch["cursor_before"]

        # Mid-batch rollback: batch internals delete, then rollback.
        async with factory() as session:
            occ_ids = await _seed_closed_eligible(
                session, source_id, n_jobs=1, occs_per_job=10, start=1000
            )
        async with factory() as session:
            selection = await select_batch(session, None, 50)
            assert len(selection.ids) == 10
            await lock_jobs(session, selection.job_ids)
            result = await delete_batch(session, selection)
            assert result.pruned == 10
            await session.rollback()
        for occ_id in occ_ids:
            assert await _occ_exists(factory, occ_id)

        report3 = await prune_closed_job_occurrences(factory)
        assert report3.totals["pruned"] == 10
        assert (await _sweep(factory))["eligible_p2_remaining"] == 0
    finally:
        await _cleanup(factory, source_id, platform_key)


# ============================================================================
# T-S3-04 reopen race
# ============================================================================


async def test_s3_04_reopen_race_locked_path(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
        job = _job(source_id, "race-closed", JobStatus.CLOSED)
        session.add(job)
        await session.flush()
        occ = _occ(job.id, source_id, "race-occ-1", is_live=False, last_seen_at=BASE)
        session.add(occ)
        await session.commit()
        job_id, occ_id = job.id, occ.id
    try:
        async with factory() as session_a:
            selection = await select_batch(session_a, None, 50)
            assert selection.ids == [occ_id]
            # Concurrent reopen commits while A holds the occurrence lock:
            # a fresh live occurrence appears and the job reopens.
            async with factory() as session_b:
                session_b.add(
                    _occ(job_id, source_id, "race-occ-2", is_live=True, last_seen_at=BASE)
                )
                await session_b.execute(
                    text(
                        "UPDATE job SET status = 'open', closure_evidence_kind = NULL, "
                        "closure_evidence_at = NULL WHERE id = :id"
                    ),
                    {"id": job_id},
                )
                await session_b.commit()
            await lock_jobs(session_a, selection.job_ids)
            result = await delete_batch(session_a, selection)
            assert result.pruned == 0
            assert len(selection.ids) - result.pruned >= 1  # skipped_reopened
            await session_a.rollback()

        assert await _occ_exists(factory, occ_id)
        async with factory() as session:
            status = (
                await session.execute(
                    text("SELECT status FROM job WHERE id = :id"), {"id": job_id}
                )
            ).scalar_one()
        assert status == "open"
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_s3_04_delete_predicate_rechecks(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
        job = _job(source_id, "pred-closed", JobStatus.CLOSED)
        session.add(job)
        await session.flush()
        occ = _occ(job.id, source_id, "pred-occ-1", is_live=False, last_seen_at=BASE)
        session.add(occ)
        await session.commit()
        job_id, occ_id = job.id, occ.id
    try:
        # Reopen the very occurrence a stale selection still references.
        async with factory() as session_b:
            await session_b.execute(
                text("UPDATE job_occurrence SET is_live = true WHERE id = :id"),
                {"id": occ_id},
            )
            await session_b.execute(
                text(
                    "UPDATE job SET status = 'open', closure_evidence_kind = NULL, "
                    "closure_evidence_at = NULL WHERE id = :id"
                ),
                {"id": job_id},
            )
            await session_b.commit()

        async with factory() as session_a:
            stale_selection = BatchSelection(
                ids=[occ_id],
                job_ids=[job_id],
                rows_selected=1,
                skipped_locked=0,
                cursor_after=None,
            )
            result = await delete_batch(session_a, stale_selection)
            assert result.pruned == 0
            await session_a.rollback()
        assert await _occ_exists(factory, occ_id)
    finally:
        await _cleanup(factory, source_id, platform_key)


# ============================================================================
# T-S3-05 lock-timeout path
# ============================================================================


async def test_s3_05_lock_timeout_path(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
        job = _job(source_id, "timeout-closed", JobStatus.CLOSED)
        session.add(job)
        await session.flush()
        occ = _occ(job.id, source_id, "timeout-occ-1", is_live=False, last_seen_at=BASE)
        session.add(occ)
        await session.commit()
        job_id, occ_id = job.id, occ.id
    try:
        controller = BatchController()
        async with factory() as holder:
            await holder.execute(
                text("SELECT id FROM job WHERE id = :id FOR UPDATE"), {"id": job_id}
            )
            report = await prune_closed_job_occurrences(
                factory, controller=controller, lock_timeout_ms=200, max_batches=1
            )
            await holder.commit()

        assert report.totals["pruned"] == 0
        assert report.totals["lock_timeouts"] == 1
        assert report.batches[0]["timed_out"] is True
        assert controller.batch_size == 25  # halved
        assert controller.pause_ms == 500  # doubled
        assert await _occ_exists(factory, occ_id)  # zero partial deletes

        report2 = await prune_closed_job_occurrences(factory, controller=controller)
        assert report2.totals["pruned"] == 1
        assert report2.scan_complete is True
        assert not await _occ_exists(factory, occ_id)
    finally:
        await _cleanup(factory, source_id, platform_key)


# ============================================================================
# T-S3-06 invocation budget / stop rule
# ============================================================================


class _FakeClock:
    """Deterministic clock for the s3_06 stop rule (E-R04 hardening).

    Every read returns the current fake time then advances it by a
    fixed 10 ms step, so batch durations and elapsed budget are exact
    regardless of host load; the fake sleep advances time by the
    requested pause instead of really waiting.
    """

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        value = self.now
        self.now += 0.01
        return value

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


async def test_s3_06_budget_stop_rule(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
        await _seed_closed_eligible(session, source_id, n_jobs=6, occs_per_job=50)
    try:
        # Fresh controller: first batch always runs, stop rule blocks
        # the rest. Fake time: batch 1 measures exactly 10 ms
        # (EWMA 0.2 ms/row -> 10 ms prediction), the 250 ms pause
        # then pushes elapsed to 290 ms, so 290 + 10 > 50 ms budget
        # stops batch 2 deterministically. statement_timeout_ms is
        # decoupled from the fake budget so real DB work under load
        # cannot turn the stop-rule check into a timeout race.
        clock = _FakeClock()
        report = await prune_closed_job_occurrences(
            factory,
            budget_s=0.05,
            statement_timeout_ms=30_000,
            clock=clock,
            sleep=clock.sleep,
        )
        assert len(report.batches) == 1
        assert report.totals["pruned"] == 50
        assert report.reschedule is True
        assert report.scan_complete is False
        batch = report.batches[0]
        assert batch["duration_ms"] == 10
        assert batch["timed_out"] is False
        bound_s = 0.05 + batch["duration_ms"] / 1000.0 + batch["pause_ms"] / 1000.0 + 1.0
        assert report.elapsed_s <= bound_s
        # Exact fake-time accounting: 40 ms of clock steps around the
        # batch plus the observed pause (250 ms clean, 500 ms if a
        # cluster-wide lock-wait sample shrank the controller) plus
        # the final stop-check step.
        assert report.elapsed_s == pytest.approx(
            0.05 + batch["pause_ms"] / 1000.0, abs=0.005
        )

        # Seeded EWMA: prediction alone forbids starting any batch.
        seeded = BatchController()
        seeded.observe(duration_ms=1000.0, rows_selected=50, lock_wait_ms=0.0)
        clock2 = _FakeClock()
        report2 = await prune_closed_job_occurrences(
            factory,
            budget_s=0.3,
            controller=seeded,
            statement_timeout_ms=30_000,
            clock=clock2,
            sleep=clock2.sleep,
        )
        assert report2.batches == []
        assert report2.reschedule is True
        assert report2.totals["pruned"] == 0
        assert (await _sweep(factory))["eligible_p2_remaining"] == 250
    finally:
        await _cleanup(factory, source_id, platform_key)


# ============================================================================
# T-S3-07 deadlock freedom under concurrent ingestion-like writes
# ============================================================================


async def test_s3_07_no_deadlocks_under_concurrent_writes(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
        await _seed_closed_eligible(session, source_id, n_jobs=3, occs_per_job=50)
        open_ids: list[UUID] = []
        closed_id: UUID | None = None
        for i in range(3):
            job = _job(source_id, f"dl-open-{i}", JobStatus.OPEN)
            session.add(job)
            await session.flush()
            session.add(
                _occ(job.id, source_id, f"dl-occ-{i}", is_live=True, last_seen_at=BASE)
            )
            open_ids.append(job.id)
        closed_id = (
            await session.execute(
                text(
                    "SELECT id FROM job WHERE origin_source_id = :sid "
                    "AND status = 'closed' ORDER BY id LIMIT 1"
                ),
                {"sid": source_id},
            )
        ).scalar_one()
        await session.commit()
    try:
        async def deadlocks() -> int:
            async with factory() as session:
                value = (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            return int(value)

        before = await deadlocks()
        writer_errors: list[Exception] = []
        inserted = 0

        async def writer() -> None:
            nonlocal inserted
            for i in range(40):
                try:
                    async with factory() as session:
                        for job_id in sorted(open_ids, key=str):
                            await session.execute(
                                text("UPDATE job SET last_checked_at = now() WHERE id = :id"),
                                {"id": job_id},
                            )
                        session.add(
                            _occ(
                                closed_id,
                                source_id,
                                f"dl-new-{i}",
                                is_live=False,
                                last_seen_at=BASE + timedelta(seconds=10000 + i),
                            )
                        )
                        await session.commit()
                        inserted += 1
                except Exception as exc:
                    writer_errors.append(exc)
                await asyncio.sleep(0.005)

        report, _ = await asyncio.gather(
            prune_closed_job_occurrences(factory, budget_s=30.0), writer()
        )
        assert writer_errors == []
        assert inserted == 40

        await asyncio.sleep(0.6)  # let cumulative stats settle
        assert await deadlocks() == before

        report2 = await prune_closed_job_occurrences(factory, budget_s=30.0)
        assert (await _sweep(factory))["eligible_p2_remaining"] == 0
        assert report.totals["pruned"] + report2.totals["pruned"] == 150 + 40
    finally:
        await _cleanup(factory, source_id, platform_key)


# ============================================================================
# T-S3-08 invariants after every batch
# ============================================================================


async def test_s3_08_invariants_per_batch(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key = await _seed_source(session)
        for i in range(2):
            job = _job(source_id, f"inv-cluster-{i}", JobStatus.OPEN)
            session.add(job)
            await session.flush()
            session.add(
                _occ(job.id, source_id, f"inv-occ-{i}", is_live=True, last_seen_at=BASE)
            )
            cluster = JobCluster(canonical_job_id=job.id, dedup_version="v1")
            session.add(cluster)
            await session.flush()
            job.cluster_id = cluster.id
            job.is_canonical = True
        plain = _job(source_id, "inv-plain", JobStatus.OPEN)
        session.add(plain)
        await session.flush()
        session.add(_occ(plain.id, source_id, "inv-occ-plain", is_live=True, last_seen_at=BASE))
        stale = _job(
            source_id,
            "inv-stale",
            JobStatus.STALE,
            stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        session.add(stale)
        await session.flush()
        session.add(_occ(stale.id, source_id, "inv-occ-stale", is_live=False, last_seen_at=BASE))
        session.add(
            FetchRun(
                source_id=source_id,
                started_at=datetime(2020, 1, 2, tzinfo=UTC),
                finished_at=datetime(2020, 1, 2, tzinfo=UTC),
                outcome=FetchOutcome.SUCCESS,
                listing_complete=True,
            )
        )
        await session.commit()
        await _seed_closed_eligible(session, source_id, n_jobs=3, occs_per_job=40)
    try:
        baseline = await _sweep(factory)
        assert baseline["visible_core"] == 3
        assert baseline["closure_candidates"] == 1
        assert baseline["eligible_p2_remaining"] == 120

        controller = BatchController()
        total_pruned = 0
        for _ in range(10):
            report = await prune_closed_job_occurrences(
                factory, controller=controller, max_batches=1
            )
            total_pruned += report.totals["pruned"]
            sweep = await _sweep(factory)
            assert sweep["clusters_without_canonical"] == 0
            assert sweep["multi_canonical_clusters"] == 0
            assert sweep["dangling_merged_into"] == 0
            assert sweep["orphan_occurrences"] == 0
            assert sweep["visible_core"] == baseline["visible_core"]
            assert sweep["open_canonical"] == baseline["open_canonical"]
            assert sweep["closure_candidates"] == baseline["closure_candidates"]
            if report.scan_complete:
                break
        assert total_pruned == 120
        assert (await _sweep(factory))["eligible_p2_remaining"] == 0
    finally:
        await _cleanup(factory, source_id, platform_key)
