"""DB tests for P1 eviction + promotion (JI-PROMPT-2026-12-08-02 Phase 2 W3).

Real commits throughout (async_sessionmaker on db_engine) so deferred
cluster/liveness triggers fire exactly as in production. Every test seeds
its own platform/source and cleans up in FK order, resetting the
``p1_evict`` retention state so runs never leak claim/controller state
into the next test. Eviction runs pin ``now`` so horizons are exact.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import ChangeEvent, Job, JobCluster, JobOccurrence, Source
from jobindex.db.enums import ClosureEvidence, JobStatus, TenantStatus, TransportClass
from jobindex.db.publication_recording import record_publication_decision
from jobindex.db.retention import (
    _PROMO_SQL,
    _RECHECK_ELIGIBLE_SQL,
    BatchController,
    CanonicalChange,
    clear_canonical_change_hooks,
    evict_closed_jobs,
    invariant_sweep,
    register_canonical_change_hook,
)

pytestmark = pytest.mark.db

NOW = datetime(2026, 6, 1, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _no_sleep(_seconds: float) -> None:
    return None


async def _seed_source(session: AsyncSession) -> tuple[UUID, str, str]:
    # Seed on a registry platform: publication approval records are
    # append-only and pin their platform row forever (FK + DELETE
    # trigger), so a test-owned platform leaks one row per run and
    # breaks the 78-row registry assertions on any later run
    # (Decision-4 Task 2). Unique tenant keys keep the
    # (platform_key, tenant_key) identity distinct per source.
    platform_key = "greenhouse"
    tenant_key = f"eviction_{uuid4().hex[:12]}"
    source_id = uuid4()
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key=tenant_key,
            display_name="Eviction Test Tenant",
            entry_url="https://eviction.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
        )
    )
    await session.commit()
    return source_id, platform_key, tenant_key


async def _cleanup(
    factory: async_sessionmaker[AsyncSession], source_id: UUID, platform_key: str
) -> None:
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
            await session.execute(text(stmt), {"sid": source_id, "key": platform_key})
        # The source sits on a registry platform (see _seed_source);
        # the platform row is seed data and must remain.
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


def _job(
    source_id: UUID,
    ext: str,
    status: JobStatus,
    *,
    closure_days_ago: int | None = None,
    first_seen: datetime | None = None,
    title: str | None = None,
) -> Job:
    job = Job(
        id=uuid4(),
        origin_source_id=source_id,
        origin_external_id=ext,
        title=title or f"Job {ext}",
        company="Eviction Co",
        company_normalized="eviction co",
        content_hash=f"hash-{ext}".encode(),
        status=status,
    )
    if first_seen is not None:
        job.first_seen_at = first_seen
    if status is JobStatus.CLOSED:
        job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
        job.closure_evidence_at = NOW - timedelta(days=closure_days_ago or 40)
    if status is JobStatus.STALE:
        job.stale_since_at = NOW - timedelta(days=5)
    return job


def _occ(job: Job, source_id: UUID, *, is_live: bool) -> JobOccurrence:
    return JobOccurrence(
        id=uuid4(),
        job_id=job.id,
        source_id=source_id,
        external_id=job.origin_external_id,
        source_url=f"https://eviction.example.com/jobs/{job.origin_external_id}",
        apply_urls=[],
        title_as_posted=job.title,
        last_seen_at=NOW - timedelta(days=1),
        is_live=is_live,
    )


async def _seed_cluster(
    session: AsyncSession, canonical: Job, members: list[Job]
) -> JobCluster:
    """Insert canonical + members as one cluster (deferred-trigger safe)."""
    canonical.is_canonical = True
    session.add(canonical)
    await session.flush()
    cluster = JobCluster(id=uuid4(), canonical_job_id=canonical.id, dedup_version="test")
    session.add(cluster)
    await session.flush()
    canonical.cluster_id = cluster.id
    for member in members:
        member.cluster_id = cluster.id
        member.is_canonical = False
        member.merged_into_job_id = canonical.id
        session.add(member)
    # Flush only: callers add occurrences and commit, so open members
    # never commit without a live occurrence (liveness guard).
    await session.flush()
    return cluster


async def _tombstone(session: AsyncSession, source_id: UUID, ext: str) -> dict | None:
    row = (
        await session.execute(
            text(
                "SELECT kind, state, cluster_id, was_canonical, closure_evidence_kind, "
                "closure_evidence_at, first_seen_at, change_event_count, last_change_at, "
                "expires_at, admitted_job_id, admitted_at, shed_stage "
                "FROM job_tombstone WHERE origin_source_id = :sid "
                "AND origin_external_id = :ext AND kind = 'closed_evicted'"
            ),
            {"sid": source_id, "ext": ext},
        )
    ).first()
    return dict(row._mapping) if row is not None else None


async def _job_row(session: AsyncSession, job_id: UUID) -> dict | None:
    row = (
        await session.execute(
            text(
                "SELECT status, is_canonical, cluster_id, merged_into_job_id, "
                "first_seen_at FROM job WHERE id = :jid"
            ),
            {"jid": job_id},
        )
    ).first()
    return dict(row._mapping) if row is not None else None


async def test_evicts_past_horizon_and_writes_tombstone(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        # Batch-log assertions below are global sums; clear rows
        # left by earlier tests in a shared disposable database.
        await session.execute(
            text("DELETE FROM retention_batch_log WHERE task_kind = 'p1_evict'")
        )
        await session.commit()
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            old = _job(
                source_id, "old", JobStatus.CLOSED,
                closure_days_ago=40, first_seen=NOW - timedelta(days=200),
            )
            recent = _job(source_id, "recent", JobStatus.CLOSED, closure_days_ago=10)
            open_job = _job(source_id, "open", JobStatus.OPEN)
            session.add_all([old, recent, open_job])
            await session.flush()
            session.add_all(
                [
                    _occ(old, source_id, is_live=False),
                    _occ(recent, source_id, is_live=False),
                    _occ(open_job, source_id, is_live=True),
                ]
            )
            await session.commit()
            old_id, recent_id, open_id = old.id, recent.id, open_job.id

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.scan_complete and not report.blocked
        assert report.totals["evicted"] == 1
        assert report.totals["tombstones_written"] == 1

        async with factory() as session:
            assert await _job_row(session, old_id) is None
            assert await _job_row(session, recent_id) is not None
            assert await _job_row(session, open_id) is not None
            tomb = await _tombstone(session, source_id, "old")
            assert tomb is not None
            assert tomb["kind"] == "closed_evicted" and tomb["state"] == "active"
            assert tomb["was_canonical"] is True
            assert tomb["closure_evidence_at"] == NOW - timedelta(days=40)
            assert tomb["first_seen_at"] == NOW - timedelta(days=200)
            assert tomb["expires_at"] == NOW - timedelta(days=40) + timedelta(days=3 * 365 + 1) or (
                tomb["expires_at"].year == 2029 and tomb["expires_at"].month == 4
            )
            state = (
                await session.execute(
                    text(
                        "SELECT run_id, claim_token, batch_seq, horizon_approved_days, "
                        "horizon_unapproved_days FROM retention_state "
                        "WHERE task_kind = 'p1_evict'"
                    )
                )
            ).one()
            assert state.run_id is None and state.claim_token is None  # released
            assert state.batch_seq >= 1
            assert (state.horizon_approved_days, state.horizon_unapproved_days) == (90, 30)
            log_rows = (
                await session.execute(
                    text(
                        "SELECT evicted, tombstones_written FROM retention_batch_log "
                        "WHERE task_kind = 'p1_evict'"
                    )
                )
            ).all()
            assert sum(r.evicted for r in log_rows) == 1
            sweep = await invariant_sweep(session)
            assert sweep["clusters_without_canonical"] == 0
            assert sweep["orphan_occurrences"] == 0
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_horizon_approved_vs_unapproved(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        src_a, key_a, _tenant = await _seed_source(session)
        src_b, key_b, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            for sid, prefix in ((src_a, "a"), (src_b, "b")):
                for days in (40, 100):
                    job = _job(sid, f"{prefix}-{days}", JobStatus.CLOSED, closure_days_ago=days)
                    session.add(job)
                    await session.flush()
                    session.add(_occ(job, sid, is_live=False))
            await session.commit()

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[src_a], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 3  # a-100, b-40, b-100
        async with factory() as session:
            assert await _tombstone(session, src_a, "a-40") is None  # 90d horizon
            assert await _tombstone(session, src_a, "a-100") is not None
            assert await _tombstone(session, src_b, "b-40") is not None  # 30d horizon
            assert await _tombstone(session, src_b, "b-100") is not None
    finally:
        await _cleanup(factory, src_a, key_a)
        await _cleanup(factory, src_b, key_b)


async def test_horizon_from_publication_policy(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, tenant_key = await _seed_source(session)
    try:
        async with factory() as session:
            job = _job(source_id, "policy-40", JobStatus.CLOSED, closure_days_ago=40)
            session.add(job)
            await session.flush()
            session.add(_occ(job, source_id, is_live=False))
            await record_publication_decision(
                session,
                platform_key=platform_key,
                tenant_key=tenant_key,
                decision="approve",
                decided_by="w3-test",
                evidence_ref="test",
                rationale="horizon test",
                decided_at=NOW - timedelta(days=50),
            )
            await session.commit()

        report = await evict_closed_jobs(factory, now=NOW, sleep=_no_sleep)
        assert report.totals["evicted"] == 0  # approved: 90d horizon, 40d survives
        async with factory() as session:
            assert await _tombstone(session, source_id, "policy-40") is None
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_promotion_and_visible_core(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    changes: list[CanonicalChange] = []
    register_canonical_change_hook(changes.append)
    try:
        async with factory() as session:
            canonical = _job(
                source_id, "canon", JobStatus.CLOSED,
                closure_days_ago=40, first_seen=NOW - timedelta(days=300),
            )
            member = _job(
                source_id, "member", JobStatus.OPEN, first_seen=NOW - timedelta(days=100)
            )
            cluster = await _seed_cluster(session, canonical, [member])
            session.add_all(
                [_occ(canonical, source_id, is_live=False), _occ(member, source_id, is_live=True)]
            )
            await session.commit()
            canon_id, member_id, cluster_id = canonical.id, member.id, cluster.id
            visible_before = int(
                (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM job j WHERE j.status = 'open' "
                            "AND j.is_canonical AND EXISTS (SELECT 1 FROM job_occurrence o "
                            "WHERE o.job_id = j.id AND o.is_live) "
                            "AND j.origin_source_id = :sid"
                        ),
                        {"sid": source_id},
                    )
                ).scalar_one()
            )
            assert visible_before == 0  # closed canonical hides the cluster

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 1 and report.totals["promotions"] == 1
        assert len(changes) == 1
        assert changes[0].reason == "eviction_promotion"
        assert changes[0].cluster_id == cluster_id
        assert changes[0].old_canonical_job_id == canon_id
        assert changes[0].new_canonical_job_id == member_id
        assert report.hook_errors == 0

        async with factory() as session:
            member_row = await _job_row(session, member_id)
            assert member_row is not None
            assert member_row["is_canonical"] is True
            assert member_row["merged_into_job_id"] is None
            cluster_canonical = (
                await session.execute(
                    text("SELECT canonical_job_id FROM job_cluster WHERE id = :cid"),
                    {"cid": cluster_id},
                )
            ).scalar_one()
            assert cluster_canonical == member_id
            tomb = await _tombstone(session, source_id, "canon")
            assert tomb is not None and tomb["was_canonical"] is True
            assert tomb["cluster_id"] == cluster_id
            visible_after = int(
                (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM job j WHERE j.status = 'open' "
                            "AND j.is_canonical AND EXISTS (SELECT 1 FROM job_occurrence o "
                            "WHERE o.job_id = j.id AND o.is_live) "
                            "AND j.origin_source_id = :sid"
                        ),
                        {"sid": source_id},
                    )
                ).scalar_one()
            )
            assert visible_after == 1  # +1 promotion delta, nothing else moved
            sweep = await invariant_sweep(session)
            assert sweep["clusters_without_canonical"] == 0
            assert sweep["multi_canonical_clusters"] == 0
            assert sweep["dangling_merged_into"] == 0
            assert sweep["orphan_occurrences"] == 0
    finally:
        clear_canonical_change_hooks()
        await _cleanup(factory, source_id, platform_key)


async def test_fully_evicted_cluster_deleted(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    changes: list[CanonicalChange] = []
    register_canonical_change_hook(changes.append)
    try:
        async with factory() as session:
            canonical = _job(source_id, "fc", JobStatus.CLOSED, closure_days_ago=40)
            member = _job(source_id, "fm", JobStatus.CLOSED, closure_days_ago=50)
            cluster = await _seed_cluster(session, canonical, [member])
            session.add_all(
                [_occ(canonical, source_id, is_live=False), _occ(member, source_id, is_live=False)]
            )
            await session.commit()
            cluster_id = cluster.id

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 2
        assert report.totals["clusters_deleted"] == 1
        assert report.totals["promotions"] == 0
        assert len(changes) == 1 and changes[0].reason == "eviction_cluster_deleted"
        assert changes[0].new_canonical_job_id is None

        async with factory() as session:
            remaining = (
                await session.execute(
                    text("SELECT count(*) FROM job_cluster WHERE id = :cid"),
                    {"cid": cluster_id},
                )
            ).scalar_one()
            assert remaining == 0
            for ext in ("fc", "fm"):
                tomb = await _tombstone(session, source_id, ext)
                assert tomb is not None and tomb["cluster_id"] == cluster_id
            sweep = await invariant_sweep(session)
            assert sweep["clusters_without_canonical"] == 0
            assert sweep["dangling_merged_into"] == 0
    finally:
        clear_canonical_change_hooks()
        await _cleanup(factory, source_id, platform_key)


async def test_promotion_ordering_constraints(db_engine) -> None:
    """The three measured D2 ordering constraints, as negative evidence."""
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            canonical = _job(source_id, "oc", JobStatus.CLOSED, closure_days_ago=40)
            member = _job(source_id, "om", JobStatus.OPEN)
            cluster = await _seed_cluster(session, canonical, [member])
            session.add_all(
                [_occ(canonical, source_id, is_live=False), _occ(member, source_id, is_live=True)]
            )
            await session.commit()
            canon_id, member_id, cluster_id = canonical.id, member.id, cluster.id

        async with factory() as session:
            # Constraint 2: promote before demote violates the immediate
            # one-canonical-per-cluster unique index.
            with pytest.raises(DBAPIError):
                async with session.begin_nested():
                    await session.execute(
                        text("UPDATE job SET is_canonical = true WHERE id = :jid"),
                        {"jid": member_id},
                    )
            # Constraint 1: demote first and the promotion join (keyed on
            # the still-canonical evicted job) matches nothing.
            async with session.begin_nested():
                await session.execute(
                    text("UPDATE job SET is_canonical = false WHERE id = :jid"),
                    {"jid": canon_id},
                )
                promo = (
                    await session.execute(_PROMO_SQL, {"eligible": [canon_id]})
                ).all()
                assert promo == []
            # Constraint 3: deleting the cluster while a member still has
            # merged_into set violates merged_requires_cluster (FK SET NULL).
            with pytest.raises(DBAPIError):
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM job_cluster WHERE id = :cid"),
                        {"cid": cluster_id},
                    )
            await session.rollback()
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_change_event_unlink_insufficient_for_p1(db_engine) -> None:
    """Phase 1 flag decided: P1 deletes change events; unlink cannot work."""
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            job = _job(source_id, "ce", JobStatus.CLOSED, closure_days_ago=40)
            session.add(job)
            await session.flush()
            occ = _occ(job, source_id, is_live=False)
            session.add(occ)
            await session.flush()
            session.add_all(
                [
                    ChangeEvent(
                        job_id=job.id, occurrence_id=occ.id, field="status",
                        old_value="stale", new_value="closed",
                        detected_at=NOW - timedelta(days=40),
                    ),
                    # P2-unlinked shape: occurrence_id already NULL.
                    ChangeEvent(
                        job_id=job.id, occurrence_id=None, field="title",
                        old_value="a", new_value="b",
                        detected_at=NOW - timedelta(days=39),
                    ),
                ]
            )
            await session.commit()
            job_id = job.id

        async with factory() as session:
            # Direct job DELETE is blocked by change_event FK RESTRICT...
            with pytest.raises(DBAPIError):
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM job WHERE id = :jid"), {"jid": job_id}
                    )
            # ...and P2-style occurrence unlinking does not unblock it:
            # change_event.job_id is RESTRICT NOT NULL.
            with pytest.raises(DBAPIError):
                async with session.begin_nested():
                    await session.execute(
                        text(
                            "UPDATE change_event SET occurrence_id = NULL "
                            "WHERE job_id = :jid"
                        ),
                        {"jid": job_id},
                    )
                    await session.execute(
                        text("DELETE FROM job WHERE id = :jid"), {"jid": job_id}
                    )
            await session.rollback()

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 1
        assert report.totals["change_events_deleted"] == 2
        async with factory() as session:
            tomb = await _tombstone(session, source_id, "ce")
            assert tomb is not None
            assert tomb["change_event_count"] == 2
            assert tomb["last_change_at"] == NOW - timedelta(days=39)
            remaining = (
                await session.execute(
                    text("SELECT count(*) FROM change_event WHERE job_id = :jid"),
                    {"jid": job_id},
                )
            ).scalar_one()
            assert remaining == 0
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_claim_held_blocks_and_expired_lease_takeover(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            job = _job(source_id, "claim", JobStatus.CLOSED, closure_days_ago=40)
            session.add(job)
            await session.flush()
            session.add(_occ(job, source_id, is_live=False))
            await session.execute(
                text(
                    "UPDATE retention_state SET run_id = :rid, claim_token = 'other', "
                    "lease_until = CAST(:exp AS timestamptz) WHERE task_kind = 'p1_evict'"
                ),
                {"rid": uuid4(), "exp": NOW + timedelta(hours=1)},
            )
            await session.commit()

        blocked = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert blocked.blocked and blocked.blocked_reason == "claim_held"
        assert blocked.totals["evicted"] == 0

        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE retention_state SET lease_until = CAST(:exp AS timestamptz) "
                    "WHERE task_kind = 'p1_evict'"
                ),
                {"exp": NOW - timedelta(seconds=1)},
            )
            await session.commit()
        taken = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert not taken.blocked and taken.totals["evicted"] == 1
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_resume_across_runs(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            for i in range(60):
                job = _job(
                    source_id, f"r{i:02d}", JobStatus.CLOSED,
                    closure_days_ago=40 + (i % 5),
                )
                session.add(job)
                await session.flush()
                session.add(_occ(job, source_id, is_live=False))
            await session.commit()

        controller = BatchController(batch_size=25, pause_ms=100)
        first = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], controller=controller,
            max_batches=1, sleep=_no_sleep,
        )
        assert first.reschedule and first.totals["evicted"] == 25
        second = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert second.scan_complete
        assert first.totals["evicted"] + second.totals["evicted"] == 60
        async with factory() as session:
            tombs = (
                await session.execute(
                    text(
                        "SELECT count(*), count(DISTINCT origin_external_id) "
                        "FROM job_tombstone WHERE origin_source_id = :sid "
                        "AND kind = 'closed_evicted'"
                    ),
                    {"sid": source_id},
                )
            ).one()
            assert tombs[0] == 60 and tombs[1] == 60  # exactly once, no duplicates
            sweep = await invariant_sweep(session)
            assert sweep["orphan_occurrences"] == 0
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_skipped_locked_and_recheck_predicate(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            held = _job(source_id, "held", JobStatus.CLOSED, closure_days_ago=40)
            free = _job(source_id, "free", JobStatus.CLOSED, closure_days_ago=41)
            session.add_all([held, free])
            await session.flush()
            session.add_all(
                [_occ(held, source_id, is_live=False), _occ(free, source_id, is_live=False)]
            )
            await session.commit()
            held_id = held.id

        async with factory() as holder:
            await holder.execute(
                text("SELECT id FROM job WHERE id = :jid FOR UPDATE"), {"jid": held_id}
            )
            report = await evict_closed_jobs(
                factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
            )
            assert report.totals["skipped_locked"] >= 1
            assert report.totals["evicted"] == 1  # only the free job
            await holder.rollback()

        async with factory() as session:
            assert await _job_row(session, held_id) is not None
            # Recheck predicate: a reopened candidate is excluded under lock.
            await session.execute(
                text(
                    "UPDATE job SET status = 'open', closure_evidence_kind = NULL, "
                    "closure_evidence_at = NULL WHERE id = :jid"
                ),
                {"jid": held_id},
            )
            await session.execute(
                text("UPDATE job_occurrence SET is_live = true WHERE job_id = :jid"),
                {"jid": held_id},
            )
            await session.commit()
            rechecked = (
                await session.execute(
                    _RECHECK_ELIGIBLE_SQL,
                    {
                        "ids": [held_id], "now_ref": NOW, "approved": [],
                        "h_appr": 90, "h_unappr": 30,
                    },
                )
            ).all()
            assert rechecked == []
        report2 = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report2.totals["evicted"] == 0  # reopened job is never evicted
    finally:
        await _cleanup(factory, source_id, platform_key)


async def test_concurrent_persist_no_deadlock(db_engine) -> None:
    """T-S3-07 groundwork: eviction + persist-style locking, no deadlocks."""
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
        other_id, other_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            canonical = _job(source_id, "dc", JobStatus.CLOSED, closure_days_ago=40)
            member = _job(source_id, "dm", JobStatus.OPEN)
            await _seed_cluster(session, canonical, [member])
            session.add_all(
                [_occ(canonical, source_id, is_live=False), _occ(member, source_id, is_live=True)]
            )
            other = _job(other_id, "other", JobStatus.OPEN)
            session.add(other)
            await session.flush()
            session.add(_occ(other, other_id, is_live=True))
            await session.commit()
            other_job_id = other.id
            deadlocks_before = int(
                (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            )

        async def persist_style() -> None:
            async with factory() as session:
                # load_existing shape: jobs then occurrences FOR UPDATE.
                await session.execute(
                    text(
                        "SELECT id FROM job WHERE origin_source_id = :sid FOR UPDATE"
                    ),
                    {"sid": other_id},
                )
                await session.execute(
                    text(
                        "SELECT id FROM job_occurrence WHERE source_id = :sid FOR UPDATE"
                    ),
                    {"sid": other_id},
                )
                await session.execute(
                    text("UPDATE job SET title = 'Updated' WHERE id = :jid"),
                    {"jid": other_job_id},
                )
                await asyncio.sleep(0.05)
                await session.commit()

        report, _ = await asyncio.gather(
            evict_closed_jobs(factory, now=NOW, approved_source_ids=[], sleep=_no_sleep),
            persist_style(),
        )
        assert report.totals["evicted"] == 1 and report.totals["promotions"] == 1
        async with factory() as session:
            deadlocks_after = int(
                (
                    await session.execute(
                        text(
                            "SELECT deadlocks FROM pg_stat_database "
                            "WHERE datname = current_database()"
                        )
                    )
                ).scalar_one()
            )
            assert deadlocks_after == deadlocks_before
            sweep = await invariant_sweep(session)
            assert sweep["clusters_without_canonical"] == 0
            assert sweep["multi_canonical_clusters"] == 0
            assert sweep["dangling_merged_into"] == 0
    finally:
        await _cleanup(factory, source_id, platform_key)
        await _cleanup(factory, other_id, other_key)


async def test_eviction_ignores_tombstone_only_identities(db_engine) -> None:
    """Never-conflate 6 (behavioural): tombstones are never candidates."""
    factory = _factory(db_engine)
    async with factory() as session:
        source_id, platform_key, _tenant = await _seed_source(session)
    try:
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                    "kind, state, content_hash, was_canonical, closure_evidence_kind, "
                    "closure_evidence_at, first_seen_at, expires_at) VALUES "
                    "(:sid, 'ghost', 'closed_evicted', 'active', :hash, true, "
                    "'absent_from_full_listing', CAST(:closed AS timestamptz), "
                    "CAST(:seen AS timestamptz), CAST(:exp AS timestamptz))"
                ),
                {
                    "sid": source_id, "hash": b"ghost-hash",
                    "closed": NOW - timedelta(days=400),
                    "seen": NOW - timedelta(days=500),
                    "exp": NOW + timedelta(days=700),
                },
            )
            await session.commit()

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.scan_complete and report.totals["evicted"] == 0
        async with factory() as session:
            tomb = await _tombstone(session, source_id, "ghost")
            assert tomb is not None and tomb["state"] == "active"
    finally:
        await _cleanup(factory, source_id, platform_key)
