"""DB tests for tombstone lookup + repost rejoin (Phase 2 W3).

Covers T-S5-02/03/06/07/08, T-S2-02 (behavioural halves), the
``job_first_seen_guard`` restore path, the never-conflate query lint,
and the stale->closed->evict->repost lifecycle on real fetch_run
fixtures. Real commits throughout; every test seeds its own sources
and cleans up in FK order.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.connectors.greenhouse import GreenhousePosting
from jobindex.db import FetchRun, Job, JobCluster, JobOccurrence, Platform, Source
from jobindex.db.enums import (
    ClosureEvidence,
    JobStatus,
    PlatformClass,
    TenantStatus,
    TransportClass,
)
from jobindex.db.greenhouse_ingestion import persist_greenhouse_posts
from jobindex.db.ingestion import ingest_listing
from jobindex.db.retention import (
    NEVER_CONFLATE_QUERIES,
    TOMBSTONE_QUERY_SQL,
    TombstoneKind,
    apply_tombstone_repost,
    deferred_reconsideration_queue,
    evict_closed_jobs,
    expire_tombstones,
    invariant_sweep,
    lock_rejoin_clusters,
    lookup_tombstones,
    tombstone_metrics,
    tombstone_pressure,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

pytestmark = pytest.mark.db

NOW = datetime(2026, 6, 1, tzinfo=UTC)
PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _no_sleep(_seconds: float) -> None:
    return None


def posting(
    external_id: str,
    title: str = "Senior Software Engineer",
    *,
    company: str = "Acme Inc",
    location: str | None = "Austin, TX, US",
) -> RawPosting:
    return RawPosting(
        external_id=external_id,
        title=title,
        source_url=f"https://jobs.fakeats.example/acme/jobs/{external_id}",
        apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{external_id}/apply",),
        description_html="<p>Build things</p>",
        location_raw=location,
        salary_raw="$120,000 - $150,000 per year",
        posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=company,
        employment_type_raw="Full-time",
        remote_raw=None,
        raw={"id": external_id},
    )


class FakeConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, pages: dict[str | None, ListingPage]):
        self.pages = pages

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return self.pages[cursor]

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        return posting_


def _connector(*postings: RawPosting) -> FakeConnector:
    return FakeConnector(
        {None: ListingPage(postings=postings, is_last=True, total_expected=len(postings))}
    )


async def _make_source(session: AsyncSession) -> Source:
    if await session.get(Platform, PLATFORM) is None:
        session.add(
            Platform(
                key=PLATFORM, display_name="Fake ATS", family="ats",
                platform_class=PlatformClass.C1, wave="S3",
                transport=TransportClass.API_JSON, auth_kind="none",
                coverage_state="outstanding", coverage_reason="test", notes="test",
            )
        )
        await session.flush()
    source = Source(
        id=uuid4(),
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
    return source


async def _cleanup(factory: async_sessionmaker[AsyncSession], *source_ids: UUID) -> None:
    async with factory() as session:
        cluster_ids = [
            row[0]
            for row in (
                await session.execute(
                    text(
                        "SELECT DISTINCT cluster_id FROM job "
                        "WHERE origin_source_id = ANY(:sids) AND cluster_id IS NOT NULL"
                    ),
                    {"sids": list(source_ids)},
                )
            ).all()
        ]
        for stmt in (
            "DELETE FROM job_tombstone WHERE origin_source_id = ANY(:sids)",
            "DELETE FROM change_event WHERE job_id IN "
            "(SELECT id FROM job WHERE origin_source_id = ANY(:sids))",
            "DELETE FROM job_occurrence WHERE source_id = ANY(:sids)",
            "DELETE FROM fetch_run WHERE source_id = ANY(:sids)",
            "UPDATE job SET merged_into_job_id = NULL WHERE origin_source_id = ANY(:sids)",
            "UPDATE job SET cluster_id = NULL WHERE origin_source_id = ANY(:sids)",
        ):
            await session.execute(text(stmt), {"sids": list(source_ids)})
        if cluster_ids:
            await session.execute(
                text("DELETE FROM job_cluster WHERE id = ANY(:cids)"),
                {"cids": cluster_ids},
            )
        await session.execute(
            text("DELETE FROM job WHERE origin_source_id = ANY(:sids)"),
            {"sids": list(source_ids)},
        )
        await session.execute(
            text("DELETE FROM source WHERE id = ANY(:sids)"),
            {"sids": list(source_ids)},
        )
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


async def _ingest(
    factory: async_sessionmaker[AsyncSession], source: Source, connector: FakeConnector
) -> None:
    async with factory() as session:
        src = await session.get(Source, source.id)
        assert src is not None
        await ingest_listing(session, source=src, connector=connector)
        await session.commit()


async def _job_by_ext(
    session: AsyncSession, source_id: UUID, ext: str
) -> dict | None:
    row = (
        await session.execute(
            text(
                "SELECT id, status, is_canonical, cluster_id, merged_into_job_id, "
                "first_seen_at FROM job WHERE origin_source_id = :sid "
                "AND origin_external_id = :ext"
            ),
            {"sid": source_id, "ext": ext},
        )
    ).first()
    return dict(row._mapping) if row is not None else None


async def _tombstone(
    session: AsyncSession, source_id: UUID, ext: str, kind: str
) -> dict | None:
    row = (
        await session.execute(
            text(
                "SELECT state, cluster_id, was_canonical, closure_evidence_kind, "
                "closure_evidence_at, first_seen_at, deferred_reason, "
                "first_deferred_at, quota_snapshot, admitted_job_id, admitted_at, "
                "expires_at, shed_stage, description_hash "
                "FROM job_tombstone WHERE origin_source_id = :sid "
                "AND origin_external_id = :ext AND kind = :kind"
            ),
            {"sid": source_id, "ext": ext, "kind": kind},
        )
    ).first()
    return dict(row._mapping) if row is not None else None


async def _close_job(session: AsyncSession, job_id: UUID, *, closure_at: datetime) -> None:
    await session.execute(
        text(
            "UPDATE job SET status = 'closed', "
            "closure_evidence_kind = 'absent_from_full_listing', "
            "closure_evidence_at = CAST(:at AS timestamptz), stale_since_at = NULL "
            "WHERE id = :jid"
        ),
        {"at": closure_at, "jid": job_id},
    )
    await session.execute(
        text("UPDATE job_occurrence SET is_live = false WHERE job_id = :jid"),
        {"jid": job_id},
    )
    await session.commit()


async def _clustered_pair(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[Source, Source, dict, dict]:
    """Ingest the same posting on two sources: dedup clusters them.

    Returns (canonical_source, member_source, canonical_job, member_job).
    The first-ingested job is canonical (earliest first_seen).
    """
    async with factory() as session:
        s_canon = await _make_source(session)
        s_member = await _make_source(session)
    await _ingest(factory, s_canon, _connector(posting("c1")))
    await _ingest(factory, s_member, _connector(posting("e1")))
    async with factory() as session:
        canon = await _job_by_ext(session, s_canon.id, "c1")
        member = await _job_by_ext(session, s_member.id, "e1")
    assert canon is not None and member is not None
    assert canon["cluster_id"] is not None and canon["cluster_id"] == member["cluster_id"]
    assert canon["is_canonical"] is True and member["is_canonical"] is False
    return s_canon, s_member, canon, member


async def test_first_seen_guard_set_at_insert_and_update_rejected(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source = await _make_source(session)
    try:
        past = datetime(2025, 1, 15, tzinfo=UTC)
        async with factory() as session:
            job = Job(
                id=uuid4(), origin_source_id=source.id, origin_external_id="guard1",
                title="Guard", company="Acme Inc", company_normalized="acme inc",
                content_hash=b"guard-hash", status=JobStatus.UNVERIFIED,
                first_seen_at=past,
            )
            session.add(job)
            await session.commit()
            job_id = job.id
            row = await _job_by_ext(session, source.id, "guard1")
            assert row is not None and row["first_seen_at"] == past
            # Post-INSERT UPDATE is rejected by job_first_seen_guard: the
            # restore path must set first_seen_at at INSERT (as rejoin does).
            with pytest.raises(DBAPIError, match="immutable"):
                async with session.begin_nested():
                    await session.execute(
                        text(
                            "UPDATE job SET first_seen_at = CAST(:at AS timestamptz) "
                            "WHERE id = :jid"
                        ),
                        {"at": past + timedelta(days=1), "jid": job_id},
                    )
            await session.rollback()
    finally:
        await _cleanup(factory, source.id)


async def test_repost_rejoin_generic(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, canon, member = await _clustered_pair(factory)
    try:
        async with factory() as session:
            await _close_job(session, member["id"], closure_at=NOW - timedelta(days=40))
        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 1

        await _ingest(factory, s_member, _connector(posting("e1")))
        async with factory() as session:
            rejoined = await _job_by_ext(session, s_member.id, "e1")
            assert rejoined is not None
            assert rejoined["id"] != member["id"]  # new job row
            assert rejoined["first_seen_at"] == member["first_seen_at"]  # restored
            assert rejoined["cluster_id"] == canon["cluster_id"]
            assert rejoined["is_canonical"] is False
            assert rejoined["merged_into_job_id"] == canon["id"]
            canon_now = await _job_by_ext(session, s_canon.id, "c1")
            assert canon_now is not None and canon_now["is_canonical"] is True
            tomb = await _tombstone(session, s_member.id, "e1", "closed_evicted")
            assert tomb is not None and tomb["state"] == "admitted"
            assert tomb["admitted_job_id"] == rejoined["id"]
            sweep = await invariant_sweep(session)
            assert sweep["clusters_without_canonical"] == 0
            assert sweep["multi_canonical_clusters"] == 0
            assert sweep["dangling_merged_into"] == 0
    finally:
        await _cleanup(factory, s_canon.id, s_member.id)


async def test_apply_repost_helper_exactly_once(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, canon, member = await _clustered_pair(factory)
    try:
        async with factory() as session:
            await _close_job(session, member["id"], closure_at=NOW - timedelta(days=40))
        await evict_closed_jobs(factory, now=NOW, approved_source_ids=[], sleep=_no_sleep)

        async with factory() as session:
            hits = await lookup_tombstones(
                session, source_id=s_member.id, external_ids=["e1", "unknown"]
            )
            assert set(hits) == {"e1"}
            canonicals = await lock_rejoin_clusters(session, hits)
            assert canonicals == {canon["cluster_id"]: canon["id"]}
            hit = hits["e1"]
            assert hit.closed_evicted is not None and hit.quota_deferred is None
            job = Job(
                id=uuid4(), origin_source_id=s_member.id, origin_external_id="e1",
                title="Senior Software Engineer", company="Acme Inc",
                company_normalized="acme inc", content_hash=b"repost-hash",
                status=JobStatus.UNVERIFIED,
                first_seen_at=hit.closed_evicted.first_seen_at,
            )
            session.add(job)
            outcome = await apply_tombstone_repost(
                session, job=job, hit=hit, canonical_by_cluster=canonicals, now=NOW
            )
            assert outcome.closed_consumed is True
            assert outcome.rejoined_cluster_id == canon["cluster_id"]
            assert job.cluster_id == canon["cluster_id"]
            assert job.is_canonical is False
            assert job.merged_into_job_id == canon["id"]
            # Fenced consumption is exactly-once: a second apply is a no-op.
            again = await apply_tombstone_repost(
                session, job=job, hit=hit, canonical_by_cluster=canonicals, now=NOW
            )
            assert again.closed_consumed is False
            await session.rollback()
    finally:
        await _cleanup(factory, s_canon.id, s_member.id)


async def test_t_s5_02_deferred_only_no_cluster_hint(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, canon, _member = await _clustered_pair(factory)
    try:
        async with factory() as session:
            # Deferred row even carries a cluster_id: lookup must ignore it.
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                    "kind, state, content_hash, cluster_id, first_deferred_at, "
                    "last_seen_at, deferred_reason, quota_snapshot, expires_at, "
                    "created_at) VALUES "
                    "(:sid, 'd1', 'quota_deferred', 'active', :hash, :cid, "
                    "CAST(:fd AS timestamptz), CAST(:fd AS timestamptz), 'source_quota', "
                    "CAST(:snap AS jsonb), CAST(:exp AS timestamptz), "
                    "CAST(:fd AS timestamptz))"
                ),
                {
                    "sid": s_member.id, "hash": b"d-hash", "cid": canon["cluster_id"],
                    "fd": NOW - timedelta(days=3), "exp": NOW + timedelta(days=27),
                    "snap": json.dumps({"quota": 1}),
                },
            )
            await session.commit()
            hits = await lookup_tombstones(
                session, source_id=s_member.id, external_ids=["d1"]
            )
            assert hits["d1"].closed_evicted is None
            assert hits["d1"].quota_deferred is not None
            assert await lock_rejoin_clusters(session, hits) == {}

        await _ingest(
            factory,
            s_member,
            _connector(posting("d1", "Unique Deferred Role", company="Deferred Co")),
        )
        async with factory() as session:
            job = await _job_by_ext(session, s_member.id, "d1")
            assert job is not None
            assert job["cluster_id"] is None  # no hint from the deferred row
            assert job["is_canonical"] is True
            tomb = await _tombstone(session, s_member.id, "d1", "quota_deferred")
            assert tomb is not None and tomb["state"] == "admitted"
            assert tomb["admitted_job_id"] == job["id"]
            assert tomb["closure_evidence_kind"] is None  # never treated as closed
    finally:
        await _cleanup(factory, s_canon.id, s_member.id)


async def test_t_s5_03_dual_row_admission(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, canon, member = await _clustered_pair(factory)
    try:
        async with factory() as session:
            await _close_job(session, member["id"], closure_at=NOW - timedelta(days=40))
        await evict_closed_jobs(factory, now=NOW, approved_source_ids=[], sleep=_no_sleep)
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                    "kind, state, content_hash, first_deferred_at, last_seen_at, "
                    "deferred_reason, quota_snapshot, expires_at, created_at) VALUES "
                    "(:sid, 'e1', 'quota_deferred', 'active', :hash, "
                    "CAST(:fd AS timestamptz), CAST(:fd AS timestamptz), 'global_budget', "
                    "CAST(:snap AS jsonb), CAST(:exp AS timestamptz), "
                    "CAST(:fd AS timestamptz))"
                ),
                {
                    "sid": s_member.id, "hash": b"dual-hash",
                    "fd": NOW - timedelta(days=2), "exp": NOW + timedelta(days=28),
                    "snap": json.dumps({"quota": 2}),
                },
            )
            await session.commit()

        await _ingest(factory, s_member, _connector(posting("e1")))
        async with factory() as session:
            job = await _job_by_ext(session, s_member.id, "e1")
            assert job is not None and job["cluster_id"] == canon["cluster_id"]
            closed = await _tombstone(session, s_member.id, "e1", "closed_evicted")
            deferred = await _tombstone(session, s_member.id, "e1", "quota_deferred")
            assert closed is not None and deferred is not None
            assert closed["state"] == "admitted" and deferred["state"] == "admitted"
            assert closed["admitted_job_id"] == job["id"]
            assert deferred["admitted_job_id"] == job["id"]
            # Kinds' fields never cross-written.
            assert closed["deferred_reason"] is None
            assert deferred["closure_evidence_kind"] is None
            assert deferred["was_canonical"] is None
            canonicals = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job WHERE cluster_id = :cid AND is_canonical"
                    ),
                    {"cid": canon["cluster_id"]},
                )
            ).scalar_one()
            assert canonicals == 1
    finally:
        await _cleanup(factory, s_canon.id, s_member.id)


async def test_t_s5_06_shed_stage2_repost_new_canonical(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source = await _make_source(session)
    try:
        await _ingest(factory, source, _connector(posting("solo1")))
        async with factory() as session:
            solo = await _job_by_ext(session, source.id, "solo1")
            assert solo is not None
            # Give the solo job its own cluster, then evict it fully.
            cluster = JobCluster(
                id=uuid4(), canonical_job_id=solo["id"], dedup_version="test"
            )
            session.add(cluster)
            await session.flush()
            await session.execute(
                text("UPDATE job SET cluster_id = :cid WHERE id = :jid"),
                {"cid": cluster.id, "jid": solo["id"]},
            )
            await session.commit()
            await _close_job(session, solo["id"], closure_at=NOW - timedelta(days=40))
        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["clusters_deleted"] == 1
        async with factory() as session:
            # Simulate the W2 stage-2 shed of the dead cluster reference.
            await session.execute(
                text(
                    "UPDATE job_tombstone SET shed_stage = 2, cluster_id = NULL, "
                    "shed_at = CAST(:at AS timestamptz) WHERE origin_source_id = :sid "
                    "AND origin_external_id = 'solo1' AND kind = 'closed_evicted'"
                ),
                {"at": NOW, "sid": source.id},
            )
            await session.commit()

        await _ingest(factory, source, _connector(posting("solo1")))
        async with factory() as session:
            job = await _job_by_ext(session, source.id, "solo1")
            assert job is not None
            assert job["is_canonical"] is True
            assert job["cluster_id"] is None
            assert job["first_seen_at"] == solo["first_seen_at"]  # continuity kept
            visible = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job j WHERE j.origin_source_id = :sid "
                        "AND j.origin_external_id = 'solo1' AND j.status = 'open' "
                        "AND j.is_canonical AND EXISTS (SELECT 1 FROM job_occurrence o "
                        "WHERE o.job_id = j.id AND o.is_live)"
                    ),
                    {"sid": source.id},
                )
            ).scalar_one()
            assert visible == 1  # exactly one visible job, no duplicate
    finally:
        await _cleanup(factory, source.id)


async def test_t_s2_02_stage1_shed_repost_rejoins(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, canon, member = await _clustered_pair(factory)
    try:
        async with factory() as session:
            await _close_job(session, member["id"], closure_at=NOW - timedelta(days=40))
        await evict_closed_jobs(factory, now=NOW, approved_source_ids=[], sleep=_no_sleep)
        async with factory() as session:
            before = await _tombstone(session, s_member.id, "e1", "closed_evicted")
            assert before is not None and before["description_hash"] is not None
            await session.execute(
                text(
                    "UPDATE job_tombstone SET description_hash = NULL, shed_stage = 1, "
                    "shed_at = CAST(:at AS timestamptz) WHERE origin_source_id = :sid "
                    "AND origin_external_id = 'e1' AND kind = 'closed_evicted'"
                ),
                {"at": NOW, "sid": s_member.id},
            )
            await session.commit()

        await _ingest(factory, s_member, _connector(posting("e1")))
        async with factory() as session:
            job = await _job_by_ext(session, s_member.id, "e1")
            assert job is not None and job["cluster_id"] == canon["cluster_id"]
            after = await _tombstone(session, s_member.id, "e1", "closed_evicted")
            assert after is not None
            assert after["shed_stage"] == 1 and after["description_hash"] is None
            # Closure evidence untouched by shedding and by admission.
            assert after["closure_evidence_kind"] == before["closure_evidence_kind"]
            assert after["closure_evidence_at"] == before["closure_evidence_at"]
            assert after["was_canonical"] == before["was_canonical"]
            assert after["first_seen_at"] == before["first_seen_at"]
    finally:
        await _cleanup(factory, s_canon.id, s_member.id)


async def test_t_s5_07_re_eviction_upsert(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, _canon, member = await _clustered_pair(factory)
    try:
        async with factory() as session:
            await _close_job(session, member["id"], closure_at=NOW - timedelta(days=40))
        await evict_closed_jobs(factory, now=NOW, approved_source_ids=[], sleep=_no_sleep)
        await _ingest(factory, s_member, _connector(posting("e1")))
        async with factory() as session:
            rejoined = await _job_by_ext(session, s_member.id, "e1")
            assert rejoined is not None
            now2 = NOW + timedelta(days=10)
            closure2 = now2 - timedelta(days=40)
            await _close_job(session, rejoined["id"], closure_at=closure2)
        report = await evict_closed_jobs(
            factory, now=now2, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 1
        async with factory() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'e1' AND kind = 'closed_evicted'"
                    ),
                    {"sid": s_member.id},
                )
            ).scalar_one()
            assert rows == 1  # PK upsert, no duplicate row
            tomb = await _tombstone(session, s_member.id, "e1", "closed_evicted")
            assert tomb is not None and tomb["state"] == "active"
            assert tomb["admitted_job_id"] is None and tomb["admitted_at"] is None
            assert tomb["closure_evidence_at"] == closure2
            assert tomb["expires_at"] == closure2.replace(year=closure2.year + 3)
            assert tomb["first_seen_at"] == member["first_seen_at"]
    finally:
        await _cleanup(factory, s_canon.id, s_member.id)


async def test_dedup_content_wins_over_hint(db_engine) -> None:
    factory = _factory(db_engine)
    s_canon, s_member, canon, member = await _clustered_pair(factory)
    async with factory() as session:
        s_q1 = await _make_source(session)
        s_q2 = await _make_source(session)
    try:
        quantum = {"title": "Quantum Zebra Handler", "location": "Denver, CO, US"}
        await _ingest(factory, s_q1, _connector(posting("q1", **quantum)))
        await _ingest(factory, s_q2, _connector(posting("q2", **quantum)))
        async with factory() as session:
            q1 = await _job_by_ext(session, s_q1.id, "q1")
            assert q1 is not None and q1["cluster_id"] is not None
            assert q1["cluster_id"] != canon["cluster_id"]  # distinct clusters
            await _close_job(session, member["id"], closure_at=NOW - timedelta(days=40))
        await evict_closed_jobs(factory, now=NOW, approved_source_ids=[], sleep=_no_sleep)

        # Repost e1 with Quantum content: hint says Alpha cluster, content
        # duplicates the Quantum cluster; content wins (query 8).
        await _ingest(factory, s_member, _connector(posting("e1", **quantum)))
        async with factory() as session:
            job = await _job_by_ext(session, s_member.id, "e1")
            assert job is not None
            # Content wins: the repost clusters with the Quantum
            # jobs, not with the Alpha canonical. The survivor
            # cluster row may be the hint cluster reused by dedup
            # (canonical = earliest first_seen = the repost), so
            # assert membership, not cluster-id identity.
            q1_after = await _job_by_ext(session, s_q1.id, "q1")
            q2_after = await _job_by_ext(session, s_q2.id, "q2")
            c1_after = await _job_by_ext(session, s_canon.id, "c1")
            assert job["cluster_id"] is not None
            assert q1_after["cluster_id"] == job["cluster_id"]
            assert q2_after["cluster_id"] == job["cluster_id"]
            assert c1_after["cluster_id"] != job["cluster_id"]
            assert job["first_seen_at"] == member["first_seen_at"]
            for cid in {job["cluster_id"], c1_after["cluster_id"]} - {None}:
                canonicals = (
                    await session.execute(
                        text(
                            "SELECT count(*) FROM job WHERE cluster_id = :cid "
                            "AND is_canonical"
                        ),
                        {"cid": cid},
                    )
                ).scalar_one()
                assert canonicals == 1
    finally:
        await _cleanup(factory, s_canon.id, s_member.id, s_q1.id, s_q2.id)


async def test_expired_tombstone_no_rejoin(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source = await _make_source(session)
    try:
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                    "kind, state, content_hash, was_canonical, closure_evidence_kind, "
                    "closure_evidence_at, first_seen_at, expires_at, created_at) VALUES "
                    "(:sid, 'x1', 'closed_evicted', 'expired', :hash, true, "
                    "'absent_from_full_listing', CAST(:closed AS timestamptz), "
                    "CAST(:seen AS timestamptz), CAST(:exp AS timestamptz), "
                    "CAST(:closed AS timestamptz))"
                ),
                {
                    "sid": source.id, "hash": b"x-hash",
                    "closed": NOW - timedelta(days=1200),
                    "seen": NOW - timedelta(days=1300),
                    "exp": NOW - timedelta(days=100),
                },
            )
            await session.commit()
        await _ingest(factory, source, _connector(posting("x1")))
        async with factory() as session:
            job = await _job_by_ext(session, source.id, "x1")
            assert job is not None
            assert job["first_seen_at"] > NOW  # fresh, not restored
            assert job["cluster_id"] is None
            tomb = await _tombstone(session, source.id, "x1", "closed_evicted")
            assert tomb is not None and tomb["state"] == "expired"  # not consumed
    finally:
        await _cleanup(factory, source.id)


async def test_t_s5_08_conflation_mixed_fixture(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source = await _make_source(session)
    try:
        async with factory() as session:
            closed_sql = text(
                "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                "kind, state, content_hash, was_canonical, closure_evidence_kind, "
                "closure_evidence_at, first_seen_at, admitted_job_id, admitted_at, "
                "expires_at, created_at) VALUES (:sid, :ext, 'closed_evicted', :state, "
                ":hash, true, 'absent_from_full_listing', "
                "CAST(:closed AS timestamptz), CAST(:seen AS timestamptz), :ajob, "
                "CAST(:aat AS timestamptz), CAST(:exp AS timestamptz), "
                "CAST(:closed AS timestamptz))"
            )
            deferred_sql = text(
                "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                "kind, state, content_hash, first_deferred_at, last_seen_at, "
                "deferred_reason, quota_snapshot, expires_at, created_at) VALUES "
                "(:sid, :ext, 'quota_deferred', :state, :hash, "
                "CAST(:fd AS timestamptz), CAST(:fd AS timestamptz), 'source_quota', "
                "CAST(:snap AS jsonb), CAST(:exp AS timestamptz), "
                "CAST(:fd AS timestamptz))"
            )
            base = {
                "sid": source.id, "hash": b"mix-hash",
                "closed": NOW - timedelta(days=40), "seen": NOW - timedelta(days=200),
                "ajob": None, "aat": None, "exp": NOW + timedelta(days=700),
            }
            await session.execute(closed_sql, {**base, "ext": "A", "state": "active"})
            await session.execute(
                closed_sql,
                {**base, "ext": "C", "state": "active"},
            )
            await session.execute(
                closed_sql,
                {
                    **base, "ext": "D", "state": "admitted",
                    "ajob": uuid4(), "aat": NOW - timedelta(days=1),
                },
            )
            snap = json.dumps({"quota": 1})
            await session.execute(
                deferred_sql,
                {
                    "sid": source.id, "ext": "B", "state": "active", "hash": b"mix-hash",
                    "fd": NOW - timedelta(days=10), "snap": snap,
                    "exp": NOW - timedelta(days=1),
                },
            )
            await session.execute(
                deferred_sql,
                {
                    "sid": source.id, "ext": "C", "state": "active", "hash": b"mix-hash",
                    "fd": NOW - timedelta(days=5), "snap": snap,
                    "exp": NOW + timedelta(days=20),
                },
            )
            await session.execute(
                deferred_sql,
                {
                    "sid": source.id, "ext": "E", "state": "expired", "hash": b"mix-hash",
                    "fd": NOW - timedelta(days=40), "snap": snap,
                    "exp": NOW - timedelta(days=5),
                },
            )
            await session.commit()

            hits = await lookup_tombstones(
                session, source_id=source.id, external_ids=["A", "B", "C", "D", "E"]
            )
            assert hits["A"].closed_evicted is not None and hits["A"].quota_deferred is None
            assert hits["B"].quota_deferred is not None and hits["B"].closed_evicted is None
            assert hits["C"].closed_evicted is not None and hits["C"].quota_deferred is not None
            assert "D" not in hits and "E" not in hits  # admitted/expired never hit

            queue = await deferred_reconsideration_queue(session, source_id=source.id)
            assert [ext for ext, _hit in queue] == ["B", "C"]  # oldest first, deferred only

            c_closed_before = (
                await session.execute(
                    text(
                        "SELECT t::text FROM job_tombstone t WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'C' AND kind = 'closed_evicted'"
                    ),
                    {"sid": source.id},
                )
            ).scalar_one()
            expired = await expire_tombstones(
                session, kind=TombstoneKind.QUOTA_DEFERRED, now=NOW
            )
            await session.commit()
            assert expired == 1  # only B
            c_closed_after = (
                await session.execute(
                    text(
                        "SELECT t::text FROM job_tombstone t WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'C' AND kind = 'closed_evicted'"
                    ),
                    {"sid": source.id},
                )
            ).scalar_one()
            assert c_closed_after == c_closed_before  # byte-identical (T-S5-04)
            c_deferred = await _tombstone(session, source.id, "C", "quota_deferred")
            assert c_deferred is not None and c_deferred["state"] == "active"

            expired_closed = await expire_tombstones(
                session, kind=TombstoneKind.CLOSED_EVICTED, now=NOW + timedelta(days=800)
            )
            await session.commit()
            assert expired_closed == 2  # A and C closed rows only
            c_deferred = await _tombstone(session, source.id, "C", "quota_deferred")
            assert c_deferred is not None and c_deferred["state"] == "active"

            pressure = await tombstone_pressure(session)
            total = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone WHERE origin_source_id = :sid"
                    ),
                    {"sid": source.id},
                )
            ).scalar_one()
            source_counts = {
                k: v for k, v in pressure["counts"].items()
            }
            assert sum(source_counts.values()) >= total  # global counts cover source rows
            assert pressure["total_bytes"] > 0
            metrics = await tombstone_metrics(session)
            assert all(m["kind"] in ("closed_evicted", "quota_deferred") for m in metrics)

            viewdef = (
                await session.execute(
                    text(
                        "SELECT pg_get_viewdef('job_closure_candidates'::regclass)"
                    )
                )
            ).scalar_one()
            assert "job_tombstone" not in viewdef  # query 7: tombstones never close
    finally:
        await _cleanup(factory, source.id)


def test_never_conflate_query_lint() -> None:
    """Every named tombstone statement carries its kind predicate (§7.4)."""
    assert len(NEVER_CONFLATE_QUERIES) == 9
    assert {name for name, _kind in NEVER_CONFLATE_QUERIES} == set(TOMBSTONE_QUERY_SQL)
    for name, kind in NEVER_CONFLATE_QUERIES:
        sql = TOMBSTONE_QUERY_SQL[name]
        if kind in ("closed_evicted", "quota_deferred"):
            assert f"kind = '{kind}'" in sql, name
        elif kind == "group_by_kind":
            assert "GROUP BY kind" in sql, name
        elif kind == "storage_total":
            assert "pg_total_relation_size('job_tombstone')" in sql, name
        elif kind == "job_only":
            assert "job_tombstone" not in sql, name
            assert "FROM job" in sql, name
        else:  # pragma: no cover - registry guard
            raise AssertionError(f"unknown registry kind {kind!r}")


async def test_lifecycle_stale_closed_evict_repost(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        source = await _make_source(session)
    try:
        await _ingest(factory, source, _connector(posting("life1")))
        async with factory() as session:
            original = await _job_by_ext(session, source.id, "life1")
            assert original is not None and original["status"] == "open"
        await _ingest(factory, source, _connector())  # complete, absent -> stale
        async with factory() as session:
            staled = await _job_by_ext(session, source.id, "life1")
            assert staled is not None and staled["status"] == "stale"
            await session.execute(
                text(
                    "UPDATE job SET stale_since_at = now() - interval '73 hours' "
                    "WHERE id = :jid"
                ),
                {"jid": original["id"]},
            )
            await session.commit()
        await _ingest(factory, source, _connector())  # complete again -> closed
        async with factory() as session:
            closed = await _job_by_ext(session, source.id, "life1")
            assert closed is not None and closed["status"] == "closed"
            runs = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM fetch_run WHERE source_id = :sid "
                        "AND listing_complete AND outcome = 'success'"
                    ),
                    {"sid": source.id},
                )
            ).scalar_one()
            assert runs >= 3  # real fetch_run evidence drove the lifecycle
            await session.execute(
                text(
                    "UPDATE job SET closure_evidence_at = CAST(:at AS timestamptz) "
                    "WHERE id = :jid"
                ),
                {"at": NOW - timedelta(days=40), "jid": original["id"]},
            )
            await session.commit()

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 1
        await _ingest(factory, source, _connector(posting("life1")))
        async with factory() as session:
            reposted = await _job_by_ext(session, source.id, "life1")
            assert reposted is not None and reposted["status"] == "open"
            assert reposted["first_seen_at"] == original["first_seen_at"]
            tomb = await _tombstone(session, source.id, "life1", "closed_evicted")
            assert tomb is not None and tomb["state"] == "admitted"
            assert tomb["admitted_job_id"] == reposted["id"]
            assert tomb["closure_evidence_kind"] == "absent_from_full_listing"
    finally:
        await _cleanup(factory, source.id)


async def test_repost_greenhouse_path(db_engine) -> None:
    factory = _factory(db_engine)
    async with factory() as session:
        s_canon = await _make_source(session)
        gh_source = Source(
            id=uuid4(),
            platform_key="greenhouse",
            tenant_key=f"gh-{uuid4().hex[:8]}",
            display_name="Acme Inc",
            entry_url="https://boards.greenhouse.io/acme",
            transport_class=TransportClass.API_JSON,
            connector="greenhouse",
            tenant_status=TenantStatus.VALIDATED,
            enabled=True,
        )
        session.add(gh_source)
        await session.commit()
    try:
        # Seed cluster: canonical on fakeats source, member on GH source.
        async with factory() as session:
            canon = Job(
                id=uuid4(), origin_source_id=s_canon.id, origin_external_id="gc1",
                title="Senior Software Engineer", company="Acme Inc",
                company_normalized="acme inc", content_hash=b"gc-hash",
                status=JobStatus.OPEN, first_seen_at=NOW - timedelta(days=300),
            )
            session.add(canon)
            await session.flush()
            cluster = JobCluster(id=uuid4(), canonical_job_id=canon.id, dedup_version="test")
            session.add(cluster)
            await session.flush()
            canon.cluster_id = cluster.id
            member = Job(
                id=uuid4(), origin_source_id=gh_source.id, origin_external_id="gh1",
                title="Senior Software Engineer", company="Acme Inc",
                company_normalized="acme inc", content_hash=b"gh-hash",
                status=JobStatus.CLOSED,
                closure_evidence_kind=ClosureEvidence.ABSENT_FROM_FULL_LISTING,
                closure_evidence_at=NOW - timedelta(days=40),
                first_seen_at=NOW - timedelta(days=200),
                cluster_id=cluster.id, is_canonical=False, merged_into_job_id=canon.id,
            )
            session.add(member)
            await session.flush()
            session.add_all(
                [
                    JobOccurrence(
                        id=uuid4(), job_id=canon.id, source_id=s_canon.id,
                        external_id="gc1", source_url="https://example.com/gc1",
                        apply_urls=[], title_as_posted="Senior Software Engineer",
                        last_seen_at=NOW, is_live=True,
                    ),
                    JobOccurrence(
                        id=uuid4(), job_id=member.id, source_id=gh_source.id,
                        external_id="gh1", source_url="https://example.com/gh1",
                        apply_urls=[], title_as_posted="Senior Software Engineer",
                        last_seen_at=NOW - timedelta(days=40), is_live=False,
                    ),
                ]
            )
            await session.commit()
            canon_id, cluster_id = canon.id, cluster.id

        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 1

        async with factory() as session:
            src = await session.get(Source, gh_source.id)
            assert src is not None
            run = FetchRun(
                id=uuid4(), source_id=src.id, started_at=NOW, worker_id="w3-test",
                jobs_found=1, jobs_new=0, jobs_updated=0, jobs_unchanged=0,
                jobs_rejected=0, jobs_stale=0, jobs_closed=0, listing_complete=True,
            )
            session.add(run)
            await session.flush()
            post = GreenhousePosting(
                external_id="gh1",
                title="Senior Software Engineer",
                source_url="https://boards.greenhouse.io/acme/jobs/gh1",
                apply_urls=("https://boards.greenhouse.io/acme/jobs/gh1/apply",),
                description_html="<p>Build things</p>",
                location_raw="Austin, TX, US",
                salary_raw=None,
                posted_at_raw="2026-12-01T10:00:00+00:00",
                company_raw="Acme Inc",
                employment_type_raw="Full-time",
                remote_raw=None,
                raw={"id": "gh1"},
                tenant_key=src.tenant_key,
                source_id=str(src.id),
                internal_job_id=1,
                company_name="Acme Inc",
                updated_at_raw=None,
                departments=(),
                offices=(),
            )
            await persist_greenhouse_posts(session, src, run, {"gh1": post}, NOW)
            await session.commit()

        async with factory() as session:
            job = await _job_by_ext(session, gh_source.id, "gh1")
            assert job is not None
            assert job["cluster_id"] == cluster_id
            assert job["is_canonical"] is False
            assert job["merged_into_job_id"] == canon_id
            assert job["first_seen_at"] == NOW - timedelta(days=200)
            tomb = await _tombstone(session, gh_source.id, "gh1", "closed_evicted")
            assert tomb is not None and tomb["state"] == "admitted"
            assert tomb["admitted_job_id"] == job["id"]
    finally:
        await _cleanup(factory, s_canon.id, gh_source.id)
