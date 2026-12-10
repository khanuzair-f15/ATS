"""B61 reconciliation-sweep verification (B54 plan, priced).

The sweep reconciles pre-amendment clusters (dedup_version older
than the conflict-free policy) in bounded, durably checkpointed,
claim-fenced batches. Verified here on disposable PostgreSQL:
batch bounding + atomic cursor advancement, claim fencing (live
owner blocks takeover; stale owner is fenced out), resume after
interruption with idempotent completion, and concurrent ingestion
on the same company (advisory-lock serialization, no deadlock).
Hosted NOT measured; no hosted sweep is authorized.
"""

from __future__ import annotations

import asyncio
import itertools
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from jobindex.db.enums import (
    EmploymentType,
    JobStatus,
    PlatformClass,
    RemoteStatus,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import DEDUP_VERSION, _assign_dedup
from jobindex.db.models import Job, JobCluster, JobOccurrence, Platform, Source
from jobindex.db.reconcile_sweep import (
    SweepFenced,
    claim_sweep,
    run_sweep,
    run_sweep_batch,
)
from jobindex.dedup import hard_conflict
from jobindex.normalize import NormalizedPosting

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 8, tzinfo=UTC)
FT, PT = EmploymentType.FULL_TIME, EmploymentType.PART_TIME
PATTERN = [("US", "Austin", FT), ("US", "Austin", FT), ("CA", "Toronto", FT),
           (None, None, FT), ("US", "Austin", PT)]


async def _reset(session) -> None:
    # Do not truncate platform: migration-seeded platform rows
    # (e.g. greenhouse) are shared fixtures other suites rely on;
    # wiping them breaks register_board FK inserts downstream.
    await session.execute(text(
        "TRUNCATE job_enrichment, job_occurrence, change_event, job, "
        "job_cluster, fetch_run, source CASCADE"))
    await session.execute(text("DELETE FROM platform WHERE key = 'fakeats'"))
    await session.execute(text(
        "UPDATE dedup_reconcile_sweep SET claim_token = NULL, "
        "state = 'idle', cursor_cluster_id = NULL, clusters_done = 0, "
        "batches_done = 0, started_at = NULL, updated_at = now() "
        "WHERE id = 1"))
    await session.commit()


@pytest.fixture(autouse=True)
async def _cleanup(db_session_commit):
    await _reset(db_session_commit)
    yield
    await db_session_commit.rollback()
    await _reset(db_session_commit)


async def seed_forged(session, companies: int = 2, groups: int = 10) -> int:
    """Seed `companies` x `groups` forged conflicting clusters (v1)."""
    await session.execute(insert(Platform).values(
        key="fakeats", display_name="Fake ATS", family="ats",
        platform_class=PlatformClass.C1, wave="S3",
        transport=TransportClass.API_JSON, auth_kind="none",
        coverage_state="outstanding", coverage_reason="test", notes="test"))
    jobs, occs, clusters, membership = [], [], [], []
    for c in range(companies):
        company = f"co{c:04d}"
        sid = uuid4()
        await session.execute(insert(Source).values(
            id=sid, platform_key="fakeats", tenant_key=company,
            display_name=company, entry_url="https://jobs.fakeats.example/x",
            transport_class=TransportClass.API_JSON, connector="fakeats",
            tenant_status=TenantStatus.VALIDATED, enabled=True))
        for g in range(groups):
            title = f"Engineer {g}"
            member_ids = []
            for i, (country, city, employment) in enumerate(PATTERN):
                jid = uuid4()
                member_ids.append(jid)
                ext = f"{company}-{g}-{i}"
                jobs.append(dict(
                    id=jid, origin_source_id=sid, origin_external_id=ext,
                    title=title, company=company, company_normalized=company,
                    city_raw=city, region_raw=None, country_code=country,
                    location_raw="", remote_status=RemoteStatus.UNKNOWN,
                    employment_type=employment, status=JobStatus.OPEN,
                    first_seen_at=NOW + timedelta(seconds=g * 10 + i),
                    last_checked_at=NOW,
                    description_hash=b"\x01" * 32, content_hash=b"\x02" * 32))
                occs.append(dict(
                    id=uuid4(), job_id=jid, source_id=sid, external_id=ext,
                    source_url=f"https://jobs.fakeats.example/x/jobs/{ext}",
                    apply_urls=[], is_live=True, last_seen_at=NOW,
                    title_as_posted=title, location_as_posted=""))
            cid = uuid4()
            clusters.append(dict(id=cid, canonical_job_id=member_ids[0],
                                 dedup_version="phase-h-v1"))
            for k, jid in enumerate(member_ids):
                membership.append((jid, cid, k == 0,
                                   None if k == 0 else member_ids[0]))
    await session.execute(insert(Job), jobs)
    await session.execute(insert(JobCluster), clusters)
    await session.execute(
        text("UPDATE job SET cluster_id = :cid, is_canonical = :canon, "
             "merged_into_job_id = :merged WHERE id = :jid"),
        [{"jid": j, "cid": c, "canon": k, "merged": m}
         for j, c, k, m in membership])
    await session.execute(insert(JobOccurrence), occs)
    await session.commit()
    return len(clusters)


async def checkpoint(session) -> dict:
    row = (await session.execute(text(
        "SELECT state, claim_token, cursor_cluster_id, clusters_done, "
        "batches_done FROM dedup_reconcile_sweep WHERE id = 1"))).one()
    return dict(row._mapping)


async def assert_reconciled(session) -> None:
    stale = await session.scalar(text(
        "SELECT count(*) FROM job_cluster WHERE dedup_version <> :v"),
        {"v": DEDUP_VERSION})
    assert stale == 0
    rows = (await session.execute(select(
        Job.cluster_id, Job.title, Job.company_normalized, Job.country_code,
        Job.city_raw, Job.employment_type).where(
        Job.cluster_id.is_not(None)))).all()
    by_cluster: dict = {}
    for r in rows:
        by_cluster.setdefault(r.cluster_id, []).append(r)
    for members in by_cluster.values():
        norms = [NormalizedPosting(
            title=m[1], company=m[2], company_normalized=m[2], city_raw=m[4],
            region_raw=None, country_code=m[3], location_raw="",
            remote_status=RemoteStatus.UNKNOWN, employment_type=m[5],
            salary_min=None, salary_max=None, salary_currency=None,
            salary_period=None, salary_is_estimated=False, posted_at=None,
            description_text="") for m in members]
        for a, b in itertools.combinations(norms, 2):
            assert not hard_conflict(a, b)


async def test_bounded_batches_advance_checkpoint_atomically(db_engine):
    maker = async_sessionmaker(db_engine, expire_on_commit=False)
    async with maker() as s:
        n = await seed_forged(s)
        assert await claim_sweep(s, "tok-a")
        seen = 0
        while True:
            r = await run_sweep_batch(s, "tok-a", batch_clusters=5)
            assert r["clusters"] <= 5
            seen += r["clusters"]
            cp = await checkpoint(s)
            assert cp["clusters_done"] == seen  # cursor+work commit together
            if r["done"]:
                break
        assert seen == n
        assert cp["state"] == "done" and cp["batches_done"] >= n // 5
        await assert_reconciled(s)


async def test_claim_fencing(db_engine):
    maker = async_sessionmaker(db_engine, expire_on_commit=False)
    async with maker() as s:
        await seed_forged(s, companies=1, groups=3)
        assert await claim_sweep(s, "tok-a")
        assert not await claim_sweep(s, "tok-b")  # live owner blocks takeover
        await s.execute(text(
            "UPDATE dedup_reconcile_sweep SET updated_at = "
            "now() - interval '1 hour' WHERE id = 1"))
        await s.commit()
        assert await claim_sweep(s, "tok-b")  # stale owner: takeover
        with pytest.raises(SweepFenced):
            await run_sweep_batch(s, "tok-a", batch_clusters=2)
        await s.rollback()
        r = await run_sweep_batch(s, "tok-b", batch_clusters=2)
        assert r["clusters"] == 2


async def test_resume_and_idempotent_completion(db_engine):
    maker = async_sessionmaker(db_engine, expire_on_commit=False)
    async with maker() as s:
        n = await seed_forged(s)
    first = await run_sweep(maker, "tok-a", batch_clusters=4, max_batches=2)
    assert first["claimed"] and not first["done"] and first["clusters"] == 8
    # Simulated crash: owner dies; heartbeat goes stale; new owner resumes.
    async with maker() as s:
        await s.execute(text(
            "UPDATE dedup_reconcile_sweep SET updated_at = "
            "now() - interval '1 hour' WHERE id = 1"))
        await s.commit()
    second = await run_sweep(maker, "tok-b", batch_clusters=4)
    assert second["done"] and second["clusters"] == n - 8
    third = await run_sweep(maker, "tok-c", batch_clusters=4)
    assert third["done"] and third["clusters"] == 0  # idempotent re-run
    async with maker() as s:
        await assert_reconciled(s)


async def test_concurrent_ingestion_same_company(db_engine):
    maker = async_sessionmaker(db_engine, expire_on_commit=False)
    async with maker() as s:
        await seed_forged(s, companies=1, groups=10)

    async def sweep_side():
        return await run_sweep(maker, "tok-sweep", batch_clusters=3)

    async def ingest_side():
        async with maker() as s:
            job = await s.scalar(select(Job).limit(1))
            await _assign_dedup(s, [job])
            await s.commit()

    async with asyncio.timeout(60):
        result, _ = await asyncio.gather(sweep_side(), ingest_side())
    assert result["done"]
    async with maker() as s:
        await assert_reconciled(s)
