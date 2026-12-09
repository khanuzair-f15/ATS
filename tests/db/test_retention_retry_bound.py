"""E-R07 regression: retention batch loops terminate under persistent locks.

Defect (pre-fix): in ``evict_closed_jobs`` / ``shed_tombstone_fields``
a lock-timeout batch rolls back, ``seq`` is decremented (persisted
batch_seq not consumed) and ``controller.observe(rows_selected=0,
timed_out=True)`` never seeds the EWMA, so ``should_stop`` (prediction
only) never fires and ``max_batches`` never binds — under persistent
lock contention the run retries forever, outliving its claim lease and
growing ``report.batches`` without bound. ``prune_closed_job_occurrences``
shared the prediction-only stop rule.

Fix contract: every batch loop stops on hard elapsed >= budget and
after ``MAX_CONSECUTIVE_TIMEOUTS`` consecutive timed-out batches
(``reschedule=True``, ``stop_reason`` set); rolled-back batches still
consume no persisted batch_seq and delete nothing (atomicity), and a
later run resumes normally once the lock clears.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import Job, JobOccurrence, Source
from jobindex.db.enums import ClosureEvidence, JobStatus, TenantStatus, TransportClass
from jobindex.db.retention import (
    MAX_CONSECUTIVE_TIMEOUTS,
    evict_closed_jobs,
)

pytestmark = pytest.mark.db

NOW = datetime(2026, 6, 1, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _no_sleep(_seconds: float) -> None:
    return None


async def _seed(factory: async_sessionmaker[AsyncSession]) -> tuple[UUID, UUID]:
    source_id = uuid4()
    job_id = uuid4()
    async with factory() as session:
        session.add(
            Source(
                id=source_id,
                platform_key="greenhouse",
                tenant_key=f"retrybound_{uuid4().hex[:12]}",
                display_name="Retry Bound Tenant",
                entry_url="https://retrybound.example.com/careers",
                transport_class=TransportClass.API_JSON,
                connector="greenhouse",
                tenant_status=TenantStatus.VALIDATED,
            )
        )
        await session.commit()
    async with factory() as session:
        job = Job(
            id=job_id,
            origin_source_id=source_id,
            origin_external_id="locked-old",
            title="Locked Old Job",
            company="Retry Co",
            company_normalized="retry co",
            content_hash=b"hash-locked-old",
            status=JobStatus.CLOSED,
        )
        job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
        job.closure_evidence_at = NOW - timedelta(days=40)
        job.first_seen_at = NOW - timedelta(days=200)
        session.add(job)
        await session.flush()
        session.add(
            JobOccurrence(
                id=uuid4(),
                job_id=job_id,
                source_id=source_id,
                external_id="locked-old",
                source_url="https://retrybound.example.com/jobs/locked-old",
                apply_urls=[],
                title_as_posted="Locked Old Job",
                last_seen_at=NOW - timedelta(days=1),
                is_live=False,
            )
        )
        await session.commit()
    return source_id, job_id


async def _cleanup(factory: async_sessionmaker[AsyncSession], source_id: UUID) -> None:
    async with factory() as session:
        for stmt in (
            "DELETE FROM job_tombstone WHERE origin_source_id = :sid",
            "DELETE FROM change_event WHERE job_id IN "
            "(SELECT id FROM job WHERE origin_source_id = :sid)",
            "DELETE FROM job_occurrence WHERE source_id = :sid",
            "DELETE FROM fetch_run WHERE source_id = :sid",
            "UPDATE job SET merged_into_job_id = NULL WHERE origin_source_id = :sid",
            "UPDATE job SET cluster_id = NULL WHERE origin_source_id = :sid",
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
                "ewma_ms_per_row = NULL, batch_seq = 0, "
                "horizon_approved_days = NULL, horizon_unapproved_days = NULL, "
                "run_started_at = NULL WHERE task_kind = 'p1_evict'"
            )
        )
        await session.execute(
            text("DELETE FROM retention_batch_log WHERE task_kind = 'p1_evict'")
        )
        await session.commit()


async def test_evict_persistent_lock_terminates_bounded(db_engine) -> None:
    factory = _factory(db_engine)
    source_id, job_id = await _seed(factory)
    try:
        # Hold the candidate's occurrence row lock from a separate
        # transaction: candidate selection (SKIP LOCKED) succeeds, then
        # every batch times out on the plain-FOR-UPDATE dependent lock.
        async with factory() as locker:
            await locker.execute(
                text("SELECT id FROM job_occurrence WHERE job_id = :jid FOR UPDATE"),
                {"jid": job_id},
            )
            report = await asyncio.wait_for(
                evict_closed_jobs(
                    factory,
                    now=NOW,
                    approved_source_ids=[],
                    budget_s=30.0,
                    lock_timeout_ms=150,
                    sleep=_no_sleep,
                ),
                timeout=20.0,
            )
            await locker.rollback()

        # Bounded stop: rescheduled, nothing evicted, timeouts capped.
        assert report.reschedule is True
        assert report.scan_complete is False
        assert report.stop_reason == "consecutive_lock_timeouts"
        assert report.totals["evicted"] == 0
        assert report.totals["lock_timeouts"] == MAX_CONSECUTIVE_TIMEOUTS
        assert report.totals["batches"] == MAX_CONSECUTIVE_TIMEOUTS
        assert report.elapsed_s < 20.0

        async with factory() as session:
            # Atomicity: rolled-back batches deleted nothing, wrote no
            # tombstone, consumed no persisted batch_seq, released claim.
            job = (
                await session.execute(
                    text("SELECT id FROM job WHERE id = :jid"), {"jid": job_id}
                )
            ).first()
            assert job is not None
            tomb = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone "
                        "WHERE origin_source_id = :sid"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
            assert tomb == 0
            state = (
                await session.execute(
                    text(
                        "SELECT run_id, claim_token, batch_seq FROM retention_state "
                        "WHERE task_kind = 'p1_evict'"
                    )
                )
            ).one()
            assert state.run_id is None and state.claim_token is None
            assert state.batch_seq == 0

        # Normal path unchanged: once the lock clears, a fresh run
        # evicts the same job. (scan_complete is not asserted: with a
        # single candidate the first batch's EWMA legitimately trips
        # the predictive stop rule before the empty-window batch.)
        report2 = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert not report2.blocked
        assert report2.totals["evicted"] == 1
        assert report2.totals["tombstones_written"] == 1
        async with factory() as session:
            job = (
                await session.execute(
                    text("SELECT id FROM job WHERE id = :jid"), {"jid": job_id}
                )
            ).first()
            assert job is None
    finally:
        await _cleanup(factory, source_id)


async def test_evict_budget_hard_stop_with_unseeded_controller(db_engine) -> None:
    """Hard elapsed stop fires even when EWMA never seeds (E-R07)."""
    factory = _factory(db_engine)
    source_id, job_id = await _seed(factory)
    try:
        async with factory() as locker:
            await locker.execute(
                text("SELECT id FROM job_occurrence WHERE job_id = :jid FOR UPDATE"),
                {"jid": job_id},
            )
            report = await asyncio.wait_for(
                evict_closed_jobs(
                    factory,
                    now=NOW,
                    approved_source_ids=[],
                    budget_s=0.4,
                    lock_timeout_ms=150,
                    sleep=_no_sleep,
                ),
                timeout=10.0,
            )
            await locker.rollback()
        assert report.reschedule is True
        assert report.stop_reason in ("budget_exhausted", "consecutive_lock_timeouts")
        assert report.totals["evicted"] == 0
        assert report.elapsed_s < 10.0
    finally:
        await _cleanup(factory, source_id)
