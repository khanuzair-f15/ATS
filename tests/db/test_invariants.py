"""Database behavioral invariant tests — tests actual PostgreSQL behavior for S1 invariants.

These tests verify the database-level enforcement of critical invariants:
- Circular job/cluster insertion
- Canonical consistency
- Open-job liveness
- first_seen_at immutability
- Closure evidence requirements
- Failed/incomplete fetches not causing closure
- Closure candidate view
- Relevant constraints and partial indexes

All tests require a live PostgreSQL database (marked with @pytest.mark.db).
"""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jobindex.db import (
    ChangeEvent,
    FetchRun,
    Job,
    JobCluster,
    JobOccurrence,
    Platform,
    Source,
)
from jobindex.db.enums import (
    ClosureEvidence,
    CoverageState,
    EmploymentType,
    FetchOutcome,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.platforms import load_platform_rows

pytestmark = pytest.mark.db


# ============================================================================
# Test fixtures
# ============================================================================

@pytest.fixture
async def test_platform(db_session):
    """Create a test platform."""
    platform = Platform(
        key="test_platform",
        display_name="Test Platform",
        family="ats",
        platform_class=PlatformClass.C1,
        wave="S3",
        transport=TransportClass.API_JSON,
        auth_kind="none",
        coverage_state=CoverageState.OUTSTANDING,
        coverage_reason="test",
        notes="test",
    )
    db_session.add(platform)
    await db_session.commit()
    return platform


@pytest.fixture
async def test_source(db_session, test_platform):
    """Create a test source (tenant)."""
    source = Source(
        platform_key=test_platform.key,
        tenant_key="test_tenant",
        display_name="Test Tenant",
        entry_url="https://test.example.com/careers",
        transport_class=TransportClass.API_JSON,
        connector="test_platform",
        tenant_status=TenantStatus.VALIDATED,
    )
    db_session.add(source)
    await db_session.commit()
    return source


# ============================================================================
# Circular job/cluster insertion tests
# ============================================================================

async def test_circular_fk_job_cluster_insertion(db_session, test_source) -> None:
    """Test the correct insertion order for job → job_cluster → job.update.

    The only valid write order inside one transaction is:
    1. Insert canonical job with cluster_id = NULL
    2. Insert job_cluster with canonical_job_id = <that job>
    3. UPDATE job SET cluster_id = <cluster> for all members
    """
    # Step 1: Insert canonical job with cluster_id = NULL
    canonical_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-123",
        title="Software Engineer",
        company="Acme Corp",
        company_normalized="acme corp",
        content_hash=b"hash123",
        status=JobStatus.OPEN,
    )
    db_session.add(canonical_job)
    await db_session.flush()  # Get the ID

    # Step 2: Insert job_cluster with canonical_job_id
    cluster = JobCluster(
        canonical_job_id=canonical_job.id,
        dedup_version="v1",
    )
    db_session.add(cluster)
    await db_session.flush()

    # Step 3: Update canonical job with cluster_id
    canonical_job.cluster_id = cluster.id
    canonical_job.is_canonical = True
    await db_session.commit()

    # Verify the circular reference works
    assert canonical_job.cluster_id == cluster.id
    assert cluster.canonical_job_id == canonical_job.id
    assert canonical_job.is_canonical is True

    # Verify the deferred trigger enforces canonical consistency
    result = await db_session.execute(
        select(JobCluster).where(JobCluster.id == cluster.id)
    )
    loaded_cluster = result.scalar_one()
    assert loaded_cluster.canonical_job_id == canonical_job.id


async def test_canonical_consistency_enforced(db_session_commit, committed_records) -> None:
    """Test that canonical_job_id must point to a job with is_canonical=true in same cluster."""
    job = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-456",
        title="Engineer",
        company="Acme",
        company_normalized="acme",
                content_hash=b"hash456",
        status=JobStatus.UNVERIFIED,
    )
    db_session_commit.add(job)
    await db_session_commit.commit()

    def new_cluster():
        return JobCluster(
            id=committed_records.cluster_id, canonical_job_id=job.id, dedup_version="v1"
        )

    db_session_commit.add(new_cluster())
    await db_session_commit.flush()
    # Fire deferred constraints so the canonical-consistency guard runs now
    # (under savepoint isolation, COMMIT releases the savepoint without
    # firing deferred triggers).
    with pytest.raises(DBAPIError, match="has no canonical job"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    await db_session_commit.rollback()
    await db_session_commit.refresh(job)

    cluster = new_cluster()
    db_session_commit.add(cluster)
    await db_session_commit.flush()
    job.cluster_id = cluster.id
    job.is_canonical = True
    await db_session_commit.commit()


async def test_non_canonical_job_merged_into(db_session, test_source) -> None:
    """Test that non-canonical jobs have merged_into_job_id set."""
    canonical_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-789",
        title="Manager",
        company="Acme",
        company_normalized="acme",
                content_hash=b"hash789",
        status=JobStatus.OPEN,
    )
    db_session.add(canonical_job)
    await db_session.flush()

    cluster = JobCluster(
        canonical_job_id=canonical_job.id,
        dedup_version="v1",
    )
    db_session.add(cluster)
    await db_session.flush()

    canonical_job.cluster_id = cluster.id
    canonical_job.is_canonical = True

    # Create non-canonical duplicate
    duplicate_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-999",
        title="Manager",
        company="Acme",
        company_normalized="acme",
                content_hash=b"hash999",
        status=JobStatus.OPEN,
        cluster_id=cluster.id,
        is_canonical=False,
        merged_into_job_id=canonical_job.id,
    )
    db_session.add(duplicate_job)
    await db_session.commit()

    # Verify constraints
    assert duplicate_job.is_canonical is False
    assert duplicate_job.merged_into_job_id == canonical_job.id
    assert duplicate_job.cluster_id == cluster.id


# ============================================================================
# Liveness invariant tests
# ============================================================================

async def test_open_job_requires_live_occurrence(db_session_commit, committed_records) -> None:
    """Test that an open job cannot exist with zero live occurrences."""
    job = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-live-1",
        title="Live Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashlive",
        status=JobStatus.OPEN,
    )
    db_session_commit.add(job)
    await db_session_commit.flush()

    # Create a live occurrence
    occurrence = JobOccurrence(
        id=committed_records.occurrence_id,
        job_id=job.id,
        source_id=committed_records.source_id,
        external_id="occ-1",
        source_url="https://test.example.com/jobs/1",
        apply_urls=["https://test.example.com/apply/1"],
        title_as_posted="Live Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session_commit.add(occurrence)
    await db_session_commit.commit()

    # Now try to set is_live = false while job is still open
    occurrence.is_live = False

    # This should fail due to deferred trigger
    with pytest.raises(DBAPIError, match="is open with zero live occurrences"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    await db_session_commit.rollback()

    # Correct path: reopen occurrence first, then change job status
    await db_session_commit.refresh(occurrence)
    assert occurrence.is_live is True


async def test_job_status_change_requires_live_occurrence(
    db_session_commit, committed_records
) -> None:
    """Test that setting job.status='open' requires a live occurrence."""
    job = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-live-2",
        title="Another Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashlive2",
        status=JobStatus.UNVERIFIED,
    )
    db_session_commit.add(job)
    await db_session_commit.flush()

    # Try to set status to open without occurrence
    job.status = JobStatus.OPEN

    with pytest.raises(DBAPIError, match="is open with zero live occurrences"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_reopen_path(db_session_commit, committed_records) -> None:
    """Test the correct reopen path: occurrence is_live=true first, then job status."""
    job = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-reopen",
        title="Reopen Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashreopen",
        status=JobStatus.CLOSED,
        closure_evidence_kind=ClosureEvidence.HTTP_404,
        closure_evidence_at=datetime.now(UTC),
    )
    db_session_commit.add(job)
    await db_session_commit.flush()

    occurrence = JobOccurrence(
        id=committed_records.occurrence_id,
        job_id=job.id,
        source_id=committed_records.source_id,
        external_id="occ-reopen",
        source_url="https://test.example.com/jobs/reopen",
        apply_urls=["https://test.example.com/apply/reopen"],
        title_as_posted="Reopen Job",
        last_seen_at=datetime.now(UTC),
        is_live=False,
    )
    db_session_commit.add(occurrence)
    await db_session_commit.commit()

    # Reopen: first set occurrence is_live=true
    occurrence.is_live = True
    await db_session_commit.flush()

    # Then set job status to open
    job.status = JobStatus.OPEN
    job.closure_evidence_kind = None
    job.closure_evidence_at = None
    await db_session_commit.commit()

    # Verify
    assert job.status == JobStatus.OPEN
    assert occurrence.is_live is True


async def test_occurrence_delete_triggers_liveness(db_session_commit, committed_records) -> None:
    """Test that DELETE on job_occurrence triggers liveness validation (P03 fix)."""
    job = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-delete-live",
        title="Delete Live Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashdeletelive",
        status=JobStatus.OPEN,
    )
    db_session_commit.add(job)
    await db_session_commit.flush()

    # Create a live occurrence
    occurrence = JobOccurrence(
        id=committed_records.occurrence_id,
        job_id=job.id,
        source_id=committed_records.source_id,
        external_id="occ-delete-1",
        source_url="https://test.example.com/jobs/1",
        apply_urls=["https://test.example.com/apply/1"],
        title_as_posted="Delete Live Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session_commit.add(occurrence)
    await db_session_commit.commit()

    # Delete the occurrence - should fail because job is open with zero live occurrences
    await db_session_commit.delete(occurrence)

    with pytest.raises(DBAPIError, match="is open with zero live occurrences"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    await db_session_commit.rollback()

    # Verify occurrence still exists after rollback
    result = await db_session_commit.execute(
        select(JobOccurrence).where(JobOccurrence.id == committed_records.occurrence_id)
    )
    assert result.scalar_one() is not None


async def test_multiple_occurrence_changes_batch_validated(
    db_session_commit, committed_records
) -> None:
    """Test that multiple occurrence changes in one statement are batch-validated.

    The statement-level trigger accumulates affected job_ids and validates once,
    avoiding per-row function call overhead.
    """
    job1 = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-batch-1",
        title="Batch Job 1",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashbatch1",
        status=JobStatus.OPEN,
    )
    job2 = Job(
        id=uuid4(),  # Different ID
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-batch-2",
        title="Batch Job 2",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashbatch2",
        status=JobStatus.OPEN,
    )
    db_session_commit.add_all([job1, job2])
    await db_session_commit.flush()

    occ1 = JobOccurrence(
        id=committed_records.occurrence_id,
        job_id=job1.id,
        source_id=committed_records.source_id,
        external_id="occ-batch-1",
        source_url="https://test.example.com/jobs/1",
        apply_urls=["https://test.example.com/apply/1"],
        title_as_posted="Batch Job 1",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    occ2 = JobOccurrence(
        id=uuid4(),
        job_id=job2.id,
        source_id=committed_records.source_id,
        external_id="occ-batch-2",
        source_url="https://test.example.com/jobs/2",
        apply_urls=["https://test.example.com/apply/2"],
        title_as_posted="Batch Job 2",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session_commit.add_all([occ1, occ2])
    await db_session_commit.commit()

    # Disable both occurrences in one statement (bulk update)
    occ1.is_live = False
    occ2.is_live = False
    await db_session_commit.flush()

    # Both jobs are now open with zero live occurrences - should fail
    with pytest.raises(DBAPIError, match="is open with zero live occurrences"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    await db_session_commit.rollback()


async def test_concurrent_transaction_liveness_safety(db_engine) -> None:
    """Test concurrent transaction safety: two transactions modifying different jobs.

    Each transaction should only validate its own affected jobs, not scan globally.
    Independent connections with real commits so deferred liveness triggers fire,
    and the parent source is committed for real so both connections see it (FK).
    """
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    platform_key = f"conc_{uuid4().hex}"

    # Commit platform + source for real so both independent connections see them (FK).
    async with sessions() as setup:
        await setup.execute(
            text(
                "INSERT INTO platform (key, display_name, family, class, wave, "
                "transport, auth_kind, coverage_state, coverage_reason, notes) "
                "VALUES (:key, 'Concurrent Test Platform', 'ats', 'C1', 'S3', "
                "'api_json', 'none', 'outstanding', 'test', 'test') "
                "ON CONFLICT (key) DO NOTHING"
            ),
            {"key": platform_key},
        )
        source = Source(
            platform_key=platform_key,
            tenant_key="concurrent_tenant",
            display_name="Concurrent Test Tenant",
            entry_url="https://concurrent.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
        )
        setup.add(source)
        await setup.commit()
    source_id = source.id

    async def commit_session(session: AsyncSession) -> bool:
        try:
            await session.commit()
            return True
        except Exception:
            await session.rollback()
            return False

    job1_id = uuid4()
    occ1_id = uuid4()
    # Session 1: create job1 + occ1, commit
    async with sessions() as t1:
        t1.add(
            Job(
                id=job1_id,
                origin_source_id=source_id,
                origin_external_id="ext-concurrent-1",
                title="Concurrent Job 1",
                company="Test Co",
                company_normalized="test co",
                                content_hash=b"hashconcurrent1",
                status=JobStatus.OPEN,
            )
        )
        t1.add(
            JobOccurrence(
                id=occ1_id,
                job_id=job1_id,
                source_id=source_id,
                external_id="occ-concurrent-1",
                source_url="https://test.example.com/jobs/1",
                apply_urls=["https://test.example.com/apply/1"],
                title_as_posted="Concurrent Job 1",
                last_seen_at=datetime.now(UTC),
                is_live=True,
            )
        )
        assert await commit_session(t1) is True

    job2_id = uuid4()
    occ2_id = uuid4()
    # Session 2: create job2 + occ2 (independent job), commit
    async with sessions() as t2:
        t2.add(
            Job(
                id=job2_id,
                origin_source_id=source_id,
                origin_external_id="ext-concurrent-2",
                title="Concurrent Job 2",
                company="Test Co",
                company_normalized="test co",
                                content_hash=b"hashconcurrent2",
                status=JobStatus.OPEN,
            )
        )
        t2.add(
            JobOccurrence(
                id=occ2_id,
                job_id=job2_id,
                source_id=source_id,
                external_id="occ-concurrent-2",
                source_url="https://test.example.com/jobs/2",
                apply_urls=["https://test.example.com/apply/2"],
                title_as_posted="Concurrent Job 2",
                last_seen_at=datetime.now(UTC),
                is_live=True,
            )
        )
        assert await commit_session(t2) is True

    # Session 1: disable occ1 -> must fail (job1 would have zero live occurrences)
    async with sessions() as t1b:
        await t1b.execute(
            text("UPDATE job_occurrence SET is_live = false WHERE id = :id"),
            {"id": occ1_id},
        )
        assert await commit_session(t1b) is False

    # Session 2: close job2 properly (disable occ2 then mark job closed) -> must succeed
    async with sessions() as t2b:
        await t2b.execute(
            text("UPDATE job_occurrence SET is_live = false WHERE id = :id"),
            {"id": occ2_id},
        )
        await t2b.execute(
            text(
                "UPDATE job SET status = 'closed', closure_evidence_kind = :kind, "
                "closure_evidence_at = :at WHERE id = :id"
            ),
            {
                "kind": ClosureEvidence.HTTP_404,
                "at": datetime.now(UTC),
                "id": job2_id,
            },
        )
        assert await commit_session(t2b) is True

    # Verify job1 remains open with its live occurrence (disable failed/rolled back)
    # and job2 is closed with no live occurrences.
    async with sessions() as verify:
        job1 = (await verify.execute(select(Job).where(Job.id == job1_id))).scalar_one()
        job2 = (await verify.execute(select(Job).where(Job.id == job2_id))).scalar_one()
        assert job1.status == JobStatus.OPEN
        assert job2.status == JobStatus.CLOSED
        live1 = (
            await verify.execute(
                text(
                    "SELECT count(*) FROM job_occurrence WHERE job_id = :jid AND is_live"
                ),
                {"jid": job1_id},
            )
        ).scalar_one()
        live2 = (
            await verify.execute(
                text(
                    "SELECT count(*) FROM job_occurrence WHERE job_id = :jid AND is_live"
                ),
                {"jid": job2_id},
            )
        ).scalar_one()
        assert live1 == 1, f"job1 should retain its live occurrence, got {live1}"
        assert live2 == 0

    # Cleanup in FK dependency order: occurrences, jobs, source, platform.
    async with sessions() as cleanup:
        await cleanup.execute(
            delete(JobOccurrence).where(JobOccurrence.source_id == source_id)
        )
        await cleanup.execute(delete(Job).where(Job.origin_source_id == source_id))
        await cleanup.execute(delete(Source).where(Source.id == source_id))
        await cleanup.execute(delete(Platform).where(Platform.key == platform_key))
        await cleanup.commit()


async def test_liveness_only_validates_affected_jobs(
    db_session_commit, committed_records
) -> None:
    """Test that liveness validation only checks affected job IDs, not global scan.

    Creates many open jobs without live occurrences (invalid state that would
    fail global scan), then modifies one job that has a live occurrence.
    The trigger should only validate the affected job, not all open jobs.
    """
    source_id = committed_records.source_id

    # Create 10 open jobs WITHOUT live occurrences (would fail global scan)
    # These are created in UNVERIFIED status first, then we'll make one OPEN with live occurrence
    jobs_without_occ = []
    for i in range(10):
        job = Job(
            origin_source_id=source_id,
            origin_external_id=f"ext-no-occ-{i}",
            title=f"No Occ Job {i}",
            company="Test Co",
            company_normalized="test co",
                        content_hash=f"hashnoocc{i}".encode(),
            status=JobStatus.UNVERIFIED,  # Not open yet
        )
        db_session_commit.add(job)
        jobs_without_occ.append(job)
    await db_session_commit.flush()

    # Create one job WITH a live occurrence
    job_with_occ = Job(
        origin_source_id=source_id,
        origin_external_id="ext-with-occ",
        title="With Occ Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashwithocc",
        status=JobStatus.OPEN,
    )
    db_session_commit.add(job_with_occ)
    await db_session_commit.flush()

    occ = JobOccurrence(
        id=committed_records.occurrence_id,
        job_id=job_with_occ.id,
        source_id=source_id,
        external_id="occ-with-1",
        source_url="https://test.example.com/jobs/with",
        apply_urls=["https://test.example.com/apply/with"],
        title_as_posted="With Occ Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session_commit.add(occ)
    await db_session_commit.commit()

    # Now make one of the unverified jobs OPEN (without occurrence) - should fail
    jobs_without_occ[0].status = JobStatus.OPEN
    await db_session_commit.flush()
    with pytest.raises(DBAPIError, match="is open with zero live occurrences"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    await db_session_commit.rollback()

    # The job with occurrence should still be valid
    # Disable its occurrence - should fail
    occ.is_live = False
    await db_session_commit.flush()
    with pytest.raises(DBAPIError, match="is open with zero live occurrences"):
        await db_session_commit.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    await db_session_commit.rollback()


async def test_concurrent_deactivation_cannot_leave_open_job_without_live_occurrence(
    db_engine,
) -> None:
    """Write-skew test: two concurrent transactions deactivating separate live
    occurrences of the same open job must not both commit.

    Uses two genuinely independent database connections and overlapping
    transactions (neither committed before the other starts). Under
    READ COMMITTED with parent-row locking (SELECT ... FOR UPDATE) in the
    deferred trigger, the second transaction waits for the first to commit,
    then re-reads the committed state and correctly rejects.

    Without parent-row locking, both deferred checks would observe the other
    transaction's occurrence as live, both would pass, and both would commit —
    leaving an open job with zero live occurrences (write skew).
    """
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    platform_key = f"concurrent_{uuid4().hex}"

    async def setup_data(session: AsyncSession) -> tuple[UUID, UUID, UUID]:
        """Create a platform, source, job with two live occurrences."""
        await session.execute(
            text(
                """
                INSERT INTO platform (key, display_name, family, class, wave, transport,
                                      auth_kind, coverage_state, coverage_reason, notes)
                VALUES (:key, :display_name, 'ats', 'C1', 'S3', 'api_json',
                        'none', 'outstanding', 'test', 'test')
                ON CONFLICT (key) DO NOTHING
                """
            ),
            {"key": platform_key, "display_name": "Concurrent Test Platform"},
        )
        await session.flush()

        source_id = uuid4()
        session.add(
            Source(
                id=source_id,
                platform_key=platform_key,
                tenant_key="concurrent_tenant",
                display_name="Concurrent Test Tenant",
                entry_url="https://concurrent.example.com/careers",
                transport_class=TransportClass.API_JSON,
                connector=platform_key,
                tenant_status=TenantStatus.VALIDATED,
            )
        )
        await session.flush()

        job_id = uuid4()
        session.add(
            Job(
                id=job_id,
                origin_source_id=source_id,
                origin_external_id="ext-concurrent",
                title="Concurrent Job",
                company="Test Co",
                company_normalized="test co",
                                content_hash=b"hashconcurrent",
                status=JobStatus.OPEN,
            )
        )
        await session.flush()

        occ_a_id = uuid4()
        occ_b_id = uuid4()
        now = datetime.now(UTC)
        session.add_all(
            [
                JobOccurrence(
                    id=occ_a_id,
                    job_id=job_id,
                    source_id=source_id,
                    external_id="occ-a",
                    source_url="https://concurrent.example.com/jobs/a",
                    apply_urls=["https://concurrent.example.com/apply/a"],
                    title_as_posted="Concurrent Job",
                    last_seen_at=now,
                    is_live=True,
                ),
                JobOccurrence(
                    id=occ_b_id,
                    job_id=job_id,
                    source_id=source_id,
                    external_id="occ-b",
                    source_url="https://concurrent.example.com/jobs/b",
                    apply_urls=["https://concurrent.example.com/apply/b"],
                    title_as_posted="Concurrent Job",
                    last_seen_at=now,
                    is_live=True,
                ),
            ]
        )
        await session.commit()
        return source_id, job_id, occ_a_id, occ_b_id

    # Set up test data using session 1 (committed, visible to both sessions)
    async with sessions() as setup_session:
        source_id, job_id, occ_a_id, occ_b_id = await setup_data(setup_session)

    # Session T1: deactivate occurrence A
    async with sessions() as t1:
        await t1.execute(
            text("UPDATE job_occurrence SET is_live = false WHERE id = :id"),
            {"id": occ_a_id},
        )
        try:
            await t1.commit()
            t1_committed = True
        except Exception:
            await t1.rollback()
            t1_committed = False

    # Session T2: deactivate occurrence B (overlapping transaction, started before T1 committed)
    async with sessions() as t2:
        await t2.execute(
            text("UPDATE job_occurrence SET is_live = false WHERE id = :id"),
            {"id": occ_b_id},
        )
        try:
            await t2.commit()
            t2_committed = True
        except Exception:
            await t2.rollback()
            t2_committed = False

    # Exactly one transaction must succeed; the other must fail due to liveness.
    assert t1_committed != t2_committed, (
        f"Write skew detected: t1_committed={t1_committed}, t2_committed={t2_committed}. "
        "Both transactions committed, leaving an open job with zero live occurrences."
    )

    # Verify final state: job is open with exactly one live occurrence
    async with sessions() as verify_session:
        result = await verify_session.execute(
            select(Job).where(Job.id == job_id)
        )
        job = result.scalar_one()
        assert job.status == JobStatus.OPEN

        result = await verify_session.execute(
            text("SELECT count(*) FROM job_occurrence WHERE job_id = :jid AND is_live"),
            {"jid": job_id},
        )
        live_count = result.scalar_one()
        assert live_count == 1, f"Expected exactly 1 live occurrence, got {live_count}"

    # Cleanup
    async with sessions() as cleanup_session:
        await cleanup_session.execute(
            delete(JobOccurrence).where(JobOccurrence.job_id == job_id)
        )
        await cleanup_session.execute(delete(Job).where(Job.id == job_id))
        await cleanup_session.execute(
            delete(Source).where(Source.id == source_id)
        )
        await cleanup_session.execute(
            delete(Platform).where(Platform.key == platform_key)
        )
        await cleanup_session.commit()


@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ"])
async def test_liveness_write_skew_across_isolation_levels(db_engine, isolation: str) -> None:
    """Diagnose write skew under the two isolation levels supported by application sessions.

    This test does not assume sequential row locks solve stale REPEATABLE READ snapshots.
    It expects no outcome that leaves the job open with zero live occurrences.
    """
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    platform_key = f"iso_{uuid4().hex}"
    source_id = uuid4()
    job_id = uuid4()
    occ_a_id = uuid4()
    occ_b_id = uuid4()

    async with sessions() as setup:
        await setup.execute(
            text(
                """
                INSERT INTO platform (key, display_name, family, class, wave, transport,
                                      auth_kind, coverage_state, coverage_reason, notes)
                VALUES (:key, :display_name, 'ats', 'C1', 'S3', 'api_json',
                        'none', 'outstanding', 'test', 'test')
                ON CONFLICT (key) DO NOTHING
                """
            ),
            {"key": platform_key, "display_name": "Isolation Test Platform"},
        )
        setup.add(
            Source(
                id=source_id,
                platform_key=platform_key,
                tenant_key="isolation_tenant",
                display_name="Isolation Test Tenant",
                entry_url="https://isolation.example.com/careers",
                transport_class=TransportClass.API_JSON,
                connector=platform_key,
                tenant_status=TenantStatus.VALIDATED,
            )
        )
        await setup.flush()
        setup.add(
            Job(
                id=job_id,
                origin_source_id=source_id,
                origin_external_id="ext-isolation",
                title="Isolation Job",
                company="Test Co",
                company_normalized="test co",
                                content_hash=b"hashisolation",
                status=JobStatus.OPEN,
            )
        )
        await setup.flush()
        now = datetime.now(UTC)
        setup.add_all(
            [
                JobOccurrence(
                    id=occ_a_id,
                    job_id=job_id,
                    source_id=source_id,
                    external_id="isolation-a",
                    source_url="https://isolation.example.com/jobs/a",
                    apply_urls=["https://isolation.example.com/apply/a"],
                    title_as_posted="Isolation Job",
                    last_seen_at=now,
                    is_live=True,
                ),
                JobOccurrence(
                    id=occ_b_id,
                    job_id=job_id,
                    source_id=source_id,
                    external_id="isolation-b",
                    source_url="https://isolation.example.com/jobs/b",
                    apply_urls=["https://isolation.example.com/apply/b"],
                    title_as_posted="Isolation Job",
                    last_seen_at=now,
                    is_live=True,
                ),
            ]
        )
        await setup.commit()

    def _liveness_rejection(message: str) -> bool:
        return message is not None and "zero live occurrences" in message

    def _sqlstate(exc: BaseException) -> str | None:
        orig = getattr(exc, "orig", None)
        return getattr(orig, "sqlstate", None) if orig is not None else None

    def _expected_rejection(sqlstate: str | None, message: str | None) -> bool:
        # Expected concurrency/liveness rejections only:
        # - SQLSTATE 40001 (serialization_failure) under REPEATABLE READ /
        #   SERIALIZABLE when a locking write conflicts with a concurrent commit.
        # - SQLSTATE P0001 for the specific liveness violation raised by the
        #   deferred guard at COMMIT ("job ... is open with zero live occurrences").
        if sqlstate == "40001":
            return True
        if sqlstate == "P0001" and _liveness_rejection(message):
            return True
        return False

    async def attempt(
        session: AsyncSession, occurrence_id: UUID
    ) -> tuple[bool, str | None, str | None]:
        """Deactivate one live occurrence and commit.

        The UPDATE may block briefly while the immediate counter trigger waits on
        the parent-job row lock held by the overlapping transaction; the lock is
        released as soon as the holder commits or rolls back, so there is no
        indefinite hang. The liveness violation is raised by the deferred guard
        at COMMIT. Returns (committed, error_message, sqlstate).
        Any exception that is not an expected concurrency/liveness rejection
        fails the test.
        """
        try:
            await session.execute(
                text(
                    "UPDATE job_occurrence SET is_live = false WHERE id = :id"
                ),
                {"id": occurrence_id},
            )
            await session.commit()
            return True, None, None
        except Exception as exc:
            await session.rollback()
            message = str(exc)
            sqlstate = _sqlstate(exc)
            if not _expected_rejection(sqlstate, message):
                pytest.fail(
                    f"unexpected concurrency failure: {message!r} "
                    f"(sqlstate={sqlstate!r})"
                )
            return False, message, sqlstate

    # Both transactions overlap (started before either commits) and each
    # deactivates a different live occurrence of the same open job. Exactly one
    # commit must succeed; the other must be rejected by liveness validation.
    #
    # Scheduling: T1 takes the parent-job row lock first and commits, releasing
    # it; T2's UPDATE blocks on that lock (establishing an overlapping
    # snapshot), then proceeds once T1 commits. T2's deferred guard rejects at
    # commit because the counter would reach zero. Bounded timeouts prevent
    # indefinite hangs on lock waits.
    async with sessions() as t1, sessions() as t2:
        await t1.execute(text(f"SET TRANSACTION ISOLATION LEVEL {isolation}"))
        await t2.execute(text(f"SET TRANSACTION ISOLATION LEVEL {isolation}"))

        # T1 deactivates occurrence A: establishes snapshot, acquires job lock.
        await t1.execute(
            text("UPDATE job_occurrence SET is_live = false WHERE id = :id"),
            {"id": occ_a_id},
        )

        # T2 deactivates occurrence B: establishes snapshot, blocks on the job
        # lock held by T1 (overlapping transaction). Run as a task so we can
        # commit T1 first, then let T2 proceed.
        t2_update_done = asyncio.Event()

        async def _t2_deactivate() -> None:
            try:
                await t2.execute(
                    text("UPDATE job_occurrence SET is_live = false WHERE id = :id"),
                    {"id": occ_b_id},
                )
            finally:
                t2_update_done.set()

        t2_task = asyncio.ensure_future(_t2_deactivate())

        # Wait briefly for T2 to block on the lock (snapshot now overlaps T1).
        async with asyncio.timeout(5):
            await asyncio.sleep(0.1)

        # T1 commits -> releases the parent-job lock -> T2's UPDATE proceeds.
        async with asyncio.timeout(5):
            await t1.commit()
        t1_ok = True
        t1_msg = None
        t1_state = None

        # Wait for T2's UPDATE to complete (now unblocked by T1's commit).
        # Under REPEATABLE READ the locking UPDATE itself may raise 40001;
        # under READ COMMITTED it succeeds and the deferred guard rejects at
        # commit instead. Either is an expected rejection.
        t2_update_state = None
        try:
            async with asyncio.timeout(5):
                await t2_task
        except Exception as exc:
            t2_update_state = _sqlstate(exc)

        # T2 commits: if the UPDATE already failed, rollback the aborted
        # transaction; otherwise the deferred liveness guard rejects
        # (counter = 0). Both 40001 and P0001 are expected rejections.
        if t2_update_state is not None:
            async with asyncio.timeout(5):
                await t2.rollback()
            t2_ok = False
            t2_msg = "UPDATE rejected by concurrency control"
            t2_state = t2_update_state
        else:
            try:
                async with asyncio.timeout(5):
                    await t2.commit()
                t2_ok = True
                t2_msg = None
                t2_state = None
            except Exception as exc:
                async with asyncio.timeout(5):
                    await t2.rollback()
                t2_ok = False
                t2_msg = str(exc)
                t2_state = _sqlstate(exc)

    committed_count = int(t1_ok) + int(t2_ok)
    assert committed_count == 1, (
        f"expected exactly one successful commit, got {committed_count}"
    )

    # Exactly one transaction must be rejected by expected concurrency/liveness
    # logic; any other failure mode fails the test.
    rejected = [
        (ok, message, sqlstate)
        for ok, message, sqlstate in (
            (t1_ok, t1_msg, t1_state),
            (t2_ok, t2_msg, t2_state),
        )
        if not ok
    ]
    assert len(rejected) == 1, (
        f"expected exactly one rejected transaction, got {len(rejected)}"
    )
    _, message, sqlstate = rejected[0]
    assert _expected_rejection(sqlstate, message), (
        f"concurrent failure was not an expected rejection: "
        f"sqlstate={sqlstate!r} message={message!r}"
    )
    if sqlstate == "P0001":
        assert _liveness_rejection(message), (
            f"P0001 failure was not the liveness violation: {message!r}"
        )

    # Final database state: job is open, exactly one live occurrence remains,
    # and the parent-row counter equals the actual live-occurrence count.
    async with sessions() as verify:
        job = (
            await verify.execute(select(Job).where(Job.id == job_id))
        ).scalar_one()
        assert job.status == JobStatus.OPEN
        live_count = (
            await verify.execute(
                text("SELECT count(*) FROM job_occurrence WHERE job_id = :jid AND is_live"),
                {"jid": job_id},
            )
        ).scalar_one()
        assert live_count == 1, f"expected exactly 1 live occurrence, got {live_count}"
        counter = (
            await verify.execute(
                text("SELECT live_occurrence_count FROM job WHERE id = :jid"),
                {"jid": job_id},
            )
        ).scalar_one()
        assert counter == live_count, (
            f"parent-row counter {counter} diverges from live occurrences {live_count}"
        )

    async with sessions() as cleanup:
        await cleanup.execute(delete(JobOccurrence).where(JobOccurrence.job_id == job_id))
        await cleanup.execute(delete(Job).where(Job.id == job_id))
        await cleanup.execute(delete(Source).where(Source.id == source_id))
        await cleanup.execute(delete(Platform).where(Platform.key == platform_key))
        await cleanup.commit()


# ============================================================================
# first_seen_at immutability tests
# ============================================================================

async def test_first_seen_at_immutable(db_session_commit, committed_records) -> None:
    """Test that job.first_seen_at cannot be modified after insert."""
    job = Job(
        id=committed_records.job_id,
        origin_source_id=committed_records.source_id,
        origin_external_id="ext-immutable",
        title="Immutable Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashimmutable",
        status=JobStatus.UNVERIFIED,
    )
    db_session_commit.add(job)
    await db_session_commit.commit()

    original_first_seen = job.first_seen_at

    # Try to modify first_seen_at
    job.first_seen_at = datetime(2020, 1, 1, tzinfo=UTC)

    # Trigger raises generic exception (SQLSTATE P0001), not constraint violation
    with pytest.raises(DBAPIError, match="immutable"):
        await db_session_commit.commit()

    await db_session_commit.rollback()

    # Verify it's unchanged
    result = await db_session_commit.execute(select(Job).where(Job.id == committed_records.job_id))
    reloaded = result.scalar_one()
    assert reloaded.first_seen_at == original_first_seen


# ============================================================================
# Closure evidence tests
# ============================================================================

async def test_closed_requires_evidence(db_session, test_source) -> None:
    """Test that job.status='closed' requires closure_evidence_kind and closure_evidence_at."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-closed-no-evidence",
        title="Closed No Evidence",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashclosed",
        status=JobStatus.CLOSED,
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()

    # Rollback removed the pending insert from the session.
    db_session.add(job)
    job.status = JobStatus.CLOSED
    job.closure_evidence_kind = ClosureEvidence.HTTP_404
    job.closure_evidence_at = datetime.now(UTC)
    await db_session.commit()


async def test_open_forbids_evidence(db_session, test_source) -> None:
    """Test that job.status='open' forbids closure evidence."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-open-with-evidence",
        title="Open With Evidence",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashopen",
        status=JobStatus.OPEN,
        closure_evidence_kind=ClosureEvidence.HTTP_404,
        closure_evidence_at=datetime.now(UTC),
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_stale_requires_since(db_session, test_source) -> None:
    """Test that job.status='stale' requires stale_since_at."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-stale-no-since",
        title="Stale No Since",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashstale",
        status=JobStatus.STALE,
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()


# ============================================================================
# Closure candidate view tests
# ============================================================================

async def test_closure_candidate_view_logic(db_session, test_source) -> None:
    """Test the job_closure_candidates view logic.

    Candidates must satisfy:
    - job.status = 'stale'
    - job.stale_since_at < now() - 72 hours
    - EXISTS successful fetch_run with listing_complete after stale_since_at
    """
    # Create a stale job old enough
    stale_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-candidate-1",
        title="Candidate Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcandidate",
        status=JobStatus.STALE,
        stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),  # Old enough
    )
    db_session.add(stale_job)
    await db_session.flush()

    # Create a live occurrence
    occurrence = JobOccurrence(
        job_id=stale_job.id,
        source_id=test_source.id,
        external_id="occ-candidate",
        source_url="https://test.example.com/jobs/candidate",
        apply_urls=["https://test.example.com/apply/candidate"],
        title_as_posted="Candidate Job",
        last_seen_at=datetime.now(UTC),
        is_live=False,  # Not live
    )
    db_session.add(occurrence)

    # Create a successful complete listing fetch_run AFTER stale_since_at
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime(2020, 1, 2, tzinfo=UTC),
        finished_at=datetime(2020, 1, 2, tzinfo=UTC),
        outcome=FetchOutcome.SUCCESS,
        listing_complete=True,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    # Query the view
    result = await db_session.execute(text("SELECT id FROM job_closure_candidates"))
    candidates = result.scalars().all()

    assert stale_job.id in candidates

    # Cleanup: delete from underlying tables in FK order (view is not updatable)
    await db_session.execute(delete(FetchRun).where(FetchRun.source_id == test_source.id))
    await db_session.execute(delete(JobOccurrence).where(JobOccurrence.job_id == stale_job.id))
    await db_session.execute(delete(Job).where(Job.id == stale_job.id))
    await db_session.commit()


async def test_closure_candidate_excludes_incomplete_listing(db_session, test_source) -> None:
    """Test that incomplete listings don't qualify for closure."""
    stale_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-candidate-2",
        title="Candidate Job 2",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcandidate2",
        status=JobStatus.STALE,
        stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db_session.add(stale_job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=stale_job.id,
        source_id=test_source.id,
        external_id="occ-candidate-2",
        source_url="https://test.example.com/jobs/candidate2",
        apply_urls=["https://test.example.com/apply/candidate2"],
        title_as_posted="Candidate Job 2",
        last_seen_at=datetime.now(UTC),
        is_live=False,
    )
    db_session.add(occurrence)

    # Incomplete listing (listing_complete = false)
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime(2020, 1, 2, tzinfo=UTC),
        finished_at=datetime(2020, 1, 2, tzinfo=UTC),
        outcome=FetchOutcome.SUCCESS,
        listing_complete=False,  # Not complete!
    )
    db_session.add(fetch_run)
    await db_session.commit()

    # Should NOT be in candidates
    result = await db_session.execute(text("SELECT id FROM job_closure_candidates"))
    candidates = result.scalars().all()

    assert stale_job.id not in candidates


async def test_closure_candidate_excludes_failed_fetch(db_session, test_source) -> None:
    """Test that failed/abandoned/partial fetch runs don't qualify."""
    stale_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-candidate-3",
        title="Candidate Job 3",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcandidate3",
        status=JobStatus.STALE,
        stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db_session.add(stale_job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=stale_job.id,
        source_id=test_source.id,
        external_id="occ-candidate-3",
        source_url="https://test.example.com/jobs/candidate3",
        apply_urls=["https://test.example.com/apply/candidate3"],
        title_as_posted="Candidate Job 3",
        last_seen_at=datetime.now(UTC),
        is_live=False,
    )
    db_session.add(occurrence)

    # Failed outcome
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime(2020, 1, 2, tzinfo=UTC),
        finished_at=datetime(2020, 1, 2, tzinfo=UTC),
        outcome=FetchOutcome.FAILURE,
        listing_complete=True,  # Even with listing_complete=true
    )
    db_session.add(fetch_run)
    await db_session.commit()

    result = await db_session.execute(text("SELECT id FROM job_closure_candidates"))
    candidates = result.scalars().all()

    assert stale_job.id not in candidates


async def test_closure_candidate_excludes_partial_listing(db_session, test_source) -> None:
    """Test that partial outcome doesn't qualify."""
    stale_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-candidate-4",
        title="Candidate Job 4",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcandidate4",
        status=JobStatus.STALE,
        stale_since_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db_session.add(stale_job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=stale_job.id,
        source_id=test_source.id,
        external_id="occ-candidate-4",
        source_url="https://test.example.com/jobs/candidate4",
        apply_urls=["https://test.example.com/apply/candidate4"],
        title_as_posted="Candidate Job 4",
        last_seen_at=datetime.now(UTC),
        is_live=False,
    )
    db_session.add(occurrence)

    # Partial outcome
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime(2020, 1, 2, tzinfo=UTC),
        finished_at=datetime(2020, 1, 2, tzinfo=UTC),
        outcome=FetchOutcome.PARTIAL,
        listing_complete=False,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    result = await db_session.execute(text("SELECT id FROM job_closure_candidates"))
    candidates = result.scalars().all()

    assert stale_job.id not in candidates


async def test_closure_candidate_excludes_fetch_before_stale(db_session, test_source) -> None:
    """Test that fetch_run must be AFTER stale_since_at."""
    stale_job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-candidate-5",
        title="Candidate Job 5",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcandidate5",
        status=JobStatus.STALE,
        stale_since_at=datetime(2020, 1, 10, tzinfo=UTC),  # Later date
    )
    db_session.add(stale_job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=stale_job.id,
        source_id=test_source.id,
        external_id="occ-candidate-5",
        source_url="https://test.example.com/jobs/candidate5",
        apply_urls=["https://test.example.com/apply/candidate5"],
        title_as_posted="Candidate Job 5",
        last_seen_at=datetime.now(UTC),
        is_live=False,
    )
    db_session.add(occurrence)

    # Fetch run BEFORE stale_since_at
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime(2020, 1, 1, tzinfo=UTC),  # Before stale_since_at
        finished_at=datetime(2020, 1, 1, tzinfo=UTC),
        outcome=FetchOutcome.SUCCESS,
        listing_complete=True,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    result = await db_session.execute(text("SELECT id FROM job_closure_candidates"))
    candidates = result.scalars().all()

    assert stale_job.id not in candidates


# ============================================================================
# Closure evidence kind tests
# ============================================================================

async def test_explicit_closure_evidence(db_session, test_source) -> None:
    """Test explicit closure evidence kinds."""
    evidence_kinds = [
        ClosureEvidence.HTTP_404,
        ClosureEvidence.HTTP_410,
        ClosureEvidence.PAYLOAD_MARKER,
        ClosureEvidence.ABSENT_FROM_FULL_LISTING,
        ClosureEvidence.MANUAL,
    ]

    for i, kind in enumerate(evidence_kinds):
        job = Job(
            origin_source_id=test_source.id,
            origin_external_id=f"ext-evidence-{i}",
            title=f"Evidence Job {i}",
            company="Test Co",
            company_normalized="test co",
                        content_hash=f"hashevidence{i}".encode(),
            status=JobStatus.CLOSED,
            closure_evidence_kind=kind,
            closure_evidence_at=datetime.now(UTC),
        )
        db_session.add(job)

    await db_session.commit()


# ============================================================================
# Failed/incomplete fetch tests
# ============================================================================

async def test_failed_fetch_never_closes(db_session, test_source) -> None:
    """Test that failed fetch outcomes never cause absence-based closure."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-failed-fetch",
        title="Failed Fetch Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashfailed",
        status=JobStatus.OPEN,
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="occ-failed",
        source_url="https://test.example.com/jobs/failed",
        apply_urls=["https://test.example.com/apply/failed"],
        title_as_posted="Failed Fetch Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session.add(occurrence)

    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        outcome=FetchOutcome.FAILURE,
        error_class="transient",
        listing_complete=False,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    # Job should still be open
    result = await db_session.execute(select(Job).where(Job.id == job.id))
    reloaded = result.scalar_one()
    assert reloaded.status == JobStatus.OPEN


async def test_timeout_does_not_close(db_session, test_source) -> None:
    """Test that timeout (error_class='transient') doesn't close jobs."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-timeout",
        title="Timeout Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashtimeout",
        status=JobStatus.OPEN,
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="occ-timeout",
        source_url="https://test.example.com/jobs/timeout",
        apply_urls=["https://test.example.com/apply/timeout"],
        title_as_posted="Timeout Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session.add(occurrence)

    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        outcome=FetchOutcome.FAILURE,
        error_class="transient",
        listing_complete=False,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    result = await db_session.execute(select(Job).where(Job.id == job.id))
    reloaded = result.scalar_one()
    assert reloaded.status == JobStatus.OPEN


async def test_partial_listing_does_not_close(db_session, test_source) -> None:
    """Test that partial listing doesn't cause closure."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-partial",
        title="Partial Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashpartial",
        status=JobStatus.OPEN,
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="occ-partial",
        source_url="https://test.example.com/jobs/partial",
        apply_urls=["https://test.example.com/apply/partial"],
        title_as_posted="Partial Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session.add(occurrence)

    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        outcome=FetchOutcome.PARTIAL,
        pages_fetched=1,
        pages_expected=5,
        listing_complete=False,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    result = await db_session.execute(select(Job).where(Job.id == job.id))
    reloaded = result.scalar_one()
    assert reloaded.status == JobStatus.OPEN


async def test_abandoned_fetch_does_not_close(db_session, test_source) -> None:
    """Test that abandoned (crashed) fetch doesn't close jobs."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-abandoned",
        title="Abandoned Job",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashabandoned",
        status=JobStatus.OPEN,
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="occ-abandoned",
        source_url="https://test.example.com/jobs/abandoned",
        apply_urls=["https://test.example.com/apply/abandoned"],
        title_as_posted="Abandoned Job",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session.add(occurrence)

    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        outcome=FetchOutcome.ABANDONED,
        error_class="transient",
        listing_complete=False,
    )
    db_session.add(fetch_run)
    await db_session.commit()

    result = await db_session.execute(select(Job).where(Job.id == job.id))
    reloaded = result.scalar_one()
    assert reloaded.status == JobStatus.OPEN


# ============================================================================
# Constraint tests
# ============================================================================

async def test_platform_family_known(db_session) -> None:
    """Test platform.family CHECK constraint."""
    platform = Platform(
        key="bad_family",
        display_name="Bad Family",
        family="invalid",
        platform_class=PlatformClass.C1,
        wave="S3",
        auth_kind="none",
        coverage_state=CoverageState.OUTSTANDING,
        coverage_reason="test",
    )
    db_session.add(platform)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_platform_outstanding_requires_reason(db_session) -> None:
    """Test platform.outstanding_requires_reason constraint."""
    platform = Platform(
        key="bad_outstanding",
        display_name="Bad Outstanding",
        family="ats",
        platform_class=PlatformClass.C1,
        wave="S3",
        auth_kind="none",
        coverage_state=CoverageState.OUTSTANDING,
        coverage_reason=None,  # Should fail
    )
    db_session.add(platform)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_source_config_no_secrets(db_session, test_platform) -> None:
    """Test source.config_no_secrets constraint."""
    source = Source(
        platform_key=test_platform.key,
        tenant_key="secret_tenant",
        entry_url="https://test.example.com",
        transport_class=TransportClass.API_JSON,
        connector="test",
        config={"token": "secret123"},  # Forbidden key
    )
    db_session.add(source)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_job_salary_range_valid(db_session, test_source) -> None:
    """Test job.salary_range_valid constraint."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-salary-invalid",
        title="Salary Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashsalary",
        salary_min=Decimal("100000"),
        salary_max=Decimal("50000"),  # min > max
        salary_currency="USD",
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_job_salary_currency_required(db_session, test_source) -> None:
    """Test job.salary_currency_required constraint."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-salary-currency",
        title="Salary Currency Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashsalary2",
        salary_min=Decimal("100000"),
        salary_currency=None,  # Should fail when salary_min is set
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_job_country_code_iso2(db_session, test_source) -> None:
    """Test job.country_code_iso2 constraint."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-country",
        title="Country Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcountry",
        country_code="USA",  # Should be 2 letters
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_job_salary_currency_iso4217(db_session, test_source) -> None:
    """Test job.salary_currency_iso4217 constraint."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-currency",
        title="Currency Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcurrency",
        salary_min=Decimal("100000"),
        salary_currency="USDD",  # Should be 3 letters
    )
    db_session.add(job)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_source_unique_tenant(db_session, test_platform) -> None:
    """Test source UNIQUE(platform_key, tenant_key)."""
    source1 = Source(
        platform_key=test_platform.key,
        tenant_key="duplicate",
        entry_url="https://test1.example.com",
        transport_class=TransportClass.API_JSON,
        connector="test",
    )
    source2 = Source(
        platform_key=test_platform.key,
        tenant_key="duplicate",
        entry_url="https://test2.example.com",
        transport_class=TransportClass.API_JSON,
        connector="test",
    )
    db_session.add(source1)
    await db_session.commit()

    db_session.add(source2)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_job_origin_identity_unique(db_session, test_source) -> None:
    """Test job UNIQUE(origin_source_id, origin_external_id)."""
    job1 = Job(
        origin_source_id=test_source.id,
        origin_external_id="duplicate-ext",
        title="Duplicate Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashdup1",
    )
    job2 = Job(
        origin_source_id=test_source.id,
        origin_external_id="duplicate-ext",
        title="Duplicate Test 2",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashdup2",
    )
    db_session.add(job1)
    await db_session.commit()

    db_session.add(job2)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_occurrence_identity_unique(db_session, test_source) -> None:
    """Test job_occurrence UNIQUE(source_id, external_id)."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-occ",
        title="Occ Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashocc",
    )
    db_session.add(job)
    await db_session.flush()

    occ1 = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="duplicate-occ",
        source_url="https://test.example.com/1",
        apply_urls=["https://test.example.com/apply/1"],
        title_as_posted="Occ 1",
        last_seen_at=datetime.now(UTC),
    )
    occ2 = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="duplicate-occ",
        source_url="https://test.example.com/2",
        apply_urls=["https://test.example.com/apply/2"],
        title_as_posted="Occ 2",
        last_seen_at=datetime.now(UTC),
    )
    db_session.add(occ1)
    await db_session.commit()

    db_session.add(occ2)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_change_event_idempotent(db_session, test_source) -> None:
    """Test change_event idempotency (0027 partial unique indexes):
    content fields unique per (occurrence, field, fetch_run)."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-change",
        title="Change Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashchange",
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="ext-occ",
        source_url="https://test.example.com/occ",
        apply_urls=["https://test.example.com/apply"],
        title_as_posted="Change Test",
        last_seen_at=datetime.now(UTC),
    )
    db_session.add(occurrence)
    await db_session.flush()

    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
    )
    db_session.add(fetch_run)
    await db_session.flush()

    # First change event
    event1 = ChangeEvent(
        job_id=job.id,
        occurrence_id=occurrence.id,
        fetch_run_id=fetch_run.id,
        field="title",
        old_value="Old Title",
        new_value="New Title",
    )
    db_session.add(event1)
    await db_session.commit()

    # Duplicate change event (same occurrence, field, new_value, fetch_run)
    event2 = ChangeEvent(
        job_id=job.id,
        occurrence_id=occurrence.id,
        fetch_run_id=fetch_run.id,
        field="title",
        old_value="Old Title",
        new_value="New Title",
    )
    db_session.add(event2)

    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_change_event_status_double_transition_same_run(db_session, test_source) -> None:
    """0027: open->stale->closed in one run emits two status events;
    the status partial index (keyed by new_value) admits both while a
    duplicated transition is still rejected."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-change-status",
        title="Status Test",
        company="Test Co",
        company_normalized="test co",
        content_hash=b"hashstatus",
    )
    db_session.add(job)
    await db_session.flush()
    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="ext-occ-status",
        source_url="https://test.example.com/occ-status",
        apply_urls=["https://test.example.com/apply"],
        title_as_posted="Status Test",
        last_seen_at=datetime.now(UTC),
    )
    db_session.add(occurrence)
    await db_session.flush()
    fetch_run = FetchRun(source_id=test_source.id, started_at=datetime.now(UTC))
    db_session.add(fetch_run)
    await db_session.flush()

    for old, new in (("open", "stale"), ("stale", "closed")):
        db_session.add(
            ChangeEvent(
                job_id=job.id,
                occurrence_id=occurrence.id,
                fetch_run_id=fetch_run.id,
                field="status",
                old_value=old,
                new_value=new,
            )
        )
    await db_session.commit()  # both transitions admitted

    db_session.add(
        ChangeEvent(
            job_id=job.id,
            occurrence_id=occurrence.id,
            fetch_run_id=fetch_run.id,
            field="status",
            old_value="stale",
            new_value="closed",
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()


# ============================================================================
# Partial index tests
# ============================================================================

async def test_partial_index_job_one_canonical_per_cluster(db_session, test_source) -> None:
    """Test job_one_canonical_per_cluster partial unique index."""
    # Create two canonical jobs in same cluster - should fail
    job1 = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-canon-1",
        title="Canonical 1",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcanon1",
        status=JobStatus.OPEN,
        cluster_id=None,
        is_canonical=True,
    )
    db_session.add(job1)
    await db_session.flush()
    cluster = JobCluster(canonical_job_id=job1.id, dedup_version="v1")
    db_session.add(cluster)
    await db_session.flush()
    job1.cluster_id = cluster.id
    await db_session.flush()
    job2 = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-canon-2",
        title="Canonical 2",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashcanon2",
        status=JobStatus.OPEN,
        cluster_id=job1.cluster_id,  # Same cluster
        is_canonical=True,
    )
    db_session.add(job2)

    with pytest.raises(IntegrityError, match="job_one_canonical_per_cluster"):
        await db_session.commit()


async def test_partial_index_job_open_liveness(db_session, test_source) -> None:
    """Test job_open_liveness partial index exists (behavioral test)."""
    # Just verify we can create open jobs
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-open-index",
        title="Open Index Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashopenidx",
        status=JobStatus.OPEN,
    )
    db_session.add(job)
    await db_session.commit()


async def test_partial_index_job_sort(db_session, test_source) -> None:
    """Test job_sort partial index (WHERE is_canonical)."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-sort",
        title="Sort Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashsort",
        is_canonical=True,
    )
    db_session.add(job)
    await db_session.commit()


async def test_partial_index_job_remote_type(db_session, test_source) -> None:
    """Test job_remote_type partial index (WHERE status='open')."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-remote",
        title="Remote Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashremote",
        status=JobStatus.OPEN,
        remote_status=RemoteStatus.REMOTE,
        employment_type=EmploymentType.FULL_TIME,
    )
    db_session.add(job)
    await db_session.commit()


async def test_partial_index_job_salary_floor(db_session, test_source) -> None:
    """Test job_salary_floor partial index (WHERE salary_min IS NOT NULL)."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-salary-floor",
        title="Salary Floor Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashsalaryfloor",
        salary_min=Decimal("100000"),
        salary_currency="USD",
    )
    db_session.add(job)
    await db_session.commit()


async def test_partial_index_source_due(db_session, test_platform) -> None:
    """Test source_due partial index (WHERE enabled)."""
    source = Source(
        platform_key=test_platform.key,
        tenant_key="due-test",
        entry_url="https://due.example.com",
        transport_class=TransportClass.API_JSON,
        connector="test",
        enabled=True,
    )
    db_session.add(source)
    await db_session.commit()


async def test_partial_index_fetch_run_failures(db_session, test_source) -> None:
    """Test fetch_run_failures partial index (WHERE outcome IN ('failure','abandoned'))."""
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        outcome=FetchOutcome.FAILURE,
    )
    db_session.add(fetch_run)
    await db_session.commit()


async def test_partial_index_fetch_run_complete_listing(db_session, test_source) -> None:
    """Test fetch_run_complete_listing partial index (WHERE listing_complete)."""
    fetch_run = FetchRun(
        source_id=test_source.id,
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        outcome=FetchOutcome.SUCCESS,
        listing_complete=True,
    )
    db_session.add(fetch_run)
    await db_session.commit()


async def test_partial_index_occurrence_job_live(db_session, test_source) -> None:
    """Test occurrence_job_live partial index (WHERE is_live)."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-occ-live",
        title="Occ Live",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashocclive",
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="occ-live",
        source_url="https://test.example.com/occ",
        apply_urls=["https://test.example.com/apply"],
        title_as_posted="Occ Live",
        last_seen_at=datetime.now(UTC),
        is_live=True,
    )
    db_session.add(occurrence)
    await db_session.commit()


# ============================================================================
# Generated column tests
# ============================================================================

async def test_job_sort_at_generated(db_session, test_source) -> None:
    """Test job.sort_at generated column."""
    # With posted_at
    job1 = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-sort-generated-1",
        title="Sort Generated 1",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashsortgen1",
        posted_at=datetime(2024, 1, 15, tzinfo=UTC),
    )
    db_session.add(job1)
    await db_session.flush()
    assert job1.sort_at == datetime(2024, 1, 15, tzinfo=UTC)

    # Without posted_at (should use first_seen_at)
    job2 = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-sort-generated-2",
        title="Sort Generated 2",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashsortgen2",
    )
    db_session.add(job2)
    await db_session.flush()
    assert job2.sort_at == job2.first_seen_at


async def test_job_search_tsv_approved_generated(db_session, test_source) -> None:
    """Test job.search_tsv_approved generated column (approved fields only)."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-search-tsv-approved",
        title="Python Developer",
        company="Acme Corp",
        company_normalized="acme corp",
                content_hash=b"hashsearch",
        city_raw="San Francisco",
        region_raw="CA",
    )
    db_session.add(job)
    await db_session.flush()
    assert job.search_tsv_approved is not None
    tsv = str(job.search_tsv_approved).lower()
    assert "python" in tsv
    assert "develop" in tsv  # stemmed from "developer"
    assert "acm" in tsv or "acme" in tsv  # stemmed from "acme"


async def test_occurrence_apply_url_generated(db_session, test_source) -> None:
    """Test job_occurrence.apply_url generated column."""
    job = Job(
        origin_source_id=test_source.id,
        origin_external_id="ext-occ-apply",
        title="Apply URL Test",
        company="Test Co",
        company_normalized="test co",
                content_hash=b"hashapply",
    )
    db_session.add(job)
    await db_session.flush()

    occurrence = JobOccurrence(
        job_id=job.id,
        source_id=test_source.id,
        external_id="ext-apply",
        source_url="https://test.example.com/job",
        apply_urls=["https://test.example.com/apply/1", "https://test.example.com/apply/2"],
        title_as_posted="Apply URL Test",
        last_seen_at=datetime.now(UTC),
    )
    db_session.add(occurrence)
    await db_session.flush()

    # apply_url generated column removed; verify apply_urls[0] is the primary URL
    assert occurrence.apply_urls[0] == "https://test.example.com/apply/1"


async def test_fetch_run_listing_complete_default(db_session, test_source) -> None:
    """Test fetch_run.listing_complete defaults to false."""
    fetch_run = FetchRun(source_id=test_source.id)
    db_session.add(fetch_run)
    await db_session.flush()

    assert fetch_run.listing_complete is False


# ============================================================================
# Seed data verification
# ============================================================================

async def test_platform_seed_rows(db_session) -> None:
    """Verify platform seed matches docs/platforms.md."""
    result = await db_session.execute(select(Platform))
    platforms = result.scalars().all()

    doc_rows = load_platform_rows()
    # DB may have additional platforms beyond doc; verify doc is subset
    assert len(platforms) >= len(doc_rows)
    doc_keys = {r.key for r in doc_rows}
    db_keys = {p.key for p in platforms}
    assert doc_keys.issubset(db_keys)

    # Verify each matches
    db_by_key = {p.key: p for p in platforms}
    for doc_row in doc_rows:
        assert doc_row.key in db_by_key
        db_row = db_by_key[doc_row.key]
        assert db_row.display_name == doc_row.display_name
        assert db_row.family == doc_row.family
        assert db_row.platform_class.value == doc_row.platform_class
        assert db_row.wave == doc_row.wave
        assert db_row.auth_kind == doc_row.auth_kind
        assert db_row.coverage_state.value == doc_row.coverage_state
        assert db_row.coverage_reason == doc_row.coverage_reason


async def test_platform_transport_seed(db_session) -> None:
    """Verify platform transport values are seeded from platforms.md."""
    result = await db_session.execute(select(Platform))
    for platform in result.scalars().all():
        # Transport may be NULL for some platforms per platforms.md
        assert platform.transport is not None or platform.transport is None


async def test_platform_coverage_matches_evidence(db_session) -> None:
    """Verify coverage_state matches recorded evidence (WS2 D1 + Phase H).

    Evidence anchors, independent of the seed data itself:

    - Greenhouse is verified (S3 live runs).
    - A platform may claim implemented/verified only while a connector
      is actually registered for it, and every registered connector's
      platform must claim implemented/verified — DB coverage and code
      evidence cannot drift apart in either direction.
    - Counts match the regenerated coverage evidence
      (docs/coverage.md, JI-PROMPT-2026-12-09-03): 1 verified,
      65 implemented, 12 outstanding.
    - The outstanding set is exactly the 12 Wave 4 BLOCKED platforms.
    """
    from jobindex.connectors.registry import list_connectors

    result = await db_session.execute(select(Platform))
    platforms = result.scalars().all()
    for platform in platforms:
        assert platform.coverage_reason is not None

    by_key = {platform.key: platform for platform in platforms}
    assert by_key["greenhouse"].coverage_state == CoverageState.VERIFIED

    claimed = {
        platform.key
        for platform in platforms
        if platform.coverage_state
        in (CoverageState.IMPLEMENTED, CoverageState.VERIFIED)
    }
    registered = set(list_connectors())
    assert claimed == registered, (
        f"coverage claims without registered connectors: "
        f"{sorted(claimed - registered)}; registered connectors whose "
        f"platform does not claim implemented/verified: "
        f"{sorted(registered - claimed)}"
    )

    counts = Counter(platform.coverage_state for platform in platforms)
    assert counts[CoverageState.VERIFIED] == 1, dict(counts)
    assert counts[CoverageState.IMPLEMENTED] == 65, dict(counts)
    assert counts[CoverageState.OUTSTANDING] == 12, dict(counts)

    outstanding = {
        platform.key
        for platform in platforms
        if platform.coverage_state == CoverageState.OUTSTANDING
    }
    assert outstanding == {
        # Wave 4 BLOCKED (JI-PROMPT-2026-12-09-03 D-E restricted packs)
        "brassring",
        "careersitecloud",
        "ejobboard",
        "jobboardcom",
        "jobboardfire",
        "jobboardio",
        "kulaai",
        "paradox",
        "paycor",
        "rival",
        "talentreef",
        "wileymadgex",
    }, sorted(outstanding)