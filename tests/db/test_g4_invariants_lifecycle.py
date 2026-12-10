"""DB tests for Phase 4 G4 retention invariants + lifecycle (Track E).

G4 work items not already covered by the Phase 2/3 suites
(promotion ordering constraints, repost-rejoin stages 0/1/2,
never-conflate lint + T-S5-08, F1 maintenance sink, vanish expiry):
full invariant + tombstone-completeness sweeps after a destructive
P2 -> P1 -> shed -> F1-prune sequence, F1 prune precision/batch
bounds, operational-record growth over a simulated 90 d run
(labelled simulated: backdated rows + fake reconcile clock, not
90 days of wall time), artifact-history persistence, and deferred
resurrection after vanish expiry.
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
from jobindex.db import Job, JobCluster, JobOccurrence, Source
from jobindex.db.enums import (
    ClosureEvidence,
    JobStatus,
    PlatformClass,
    TenantStatus,
    TransportClass,
)
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import Platform
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    build_retention_review_artifact,
    evaluate_pressure_transition,
    evaluate_tombstone_pressure,
    evict_closed_jobs,
    finalize_admission,
    invariant_sweep,
    prune_closed_job_occurrences,
    prune_expired_closed_evicted,
    reconcile_storage_budget,
    run_storage_maintenance,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

pytestmark = pytest.mark.db

NOW = datetime(2026, 6, 1, tzinfo=UTC)
MIB = 1024 * 1024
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


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"g4_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'G4 Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="g4_tenant",
            display_name="G4 Test Tenant",
            entry_url="https://g4.example.com/careers",
            transport_class=TransportClass.API_JSON,
            connector=platform_key,
            tenant_status=TenantStatus.VALIDATED,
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


async def _cleanup(
    factory: async_sessionmaker[AsyncSession],
    snap: dict,
    sources: list[tuple[UUID, str]],
) -> None:
    async with factory() as session:
        for source_id, platform_key in sources:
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
                await session.execute(text(stmt), {"sid": source_id, "key": platform_key})
            try:
                async with session.begin_nested():
                    await session.execute(
                        text("DELETE FROM platform WHERE key = :key"), {"key": platform_key}
                    )
            except DBAPIError:
                pass
        await session.execute(
            text(
                "UPDATE retention_state SET run_id = NULL, claim_token = NULL, "
                "lease_until = NULL, cursor_at = NULL, cursor_id = NULL, "
                "batch_size = 50, pause_ms = 250, consecutive_clean = 0, "
                "ewma_ms_per_row = NULL, batch_seq = 0, "
                "horizon_approved_days = NULL, horizon_unapproved_days = NULL, "
                "run_started_at = NULL "
                "WHERE task_kind IN ('p1_evict', 'tombstone_shed')"
            )
        )
        await session.execute(
            text(
                "DELETE FROM retention_batch_log "
                "WHERE task_kind IN ('p1_evict', 'tombstone_shed', 'p2_prune')"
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


def _job(source_id: UUID, ext: str, status: JobStatus, *, closure_days_ago: int = 100) -> Job:
    job = Job(
        id=uuid4(),
        origin_source_id=source_id,
        origin_external_id=ext,
        title=f"Job {ext}",
        company="G4 Co",
        company_normalized="g4 co",
        content_hash=f"hash-{ext}".encode(),
        status=status,
    )
    job.first_seen_at = NOW - timedelta(days=200)
    if status is JobStatus.CLOSED:
        job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
        job.closure_evidence_at = NOW - timedelta(days=closure_days_ago)
    return job


def _occ(job: Job, source_id: UUID, *, is_live: bool) -> JobOccurrence:
    return JobOccurrence(
        id=uuid4(),
        job_id=job.id,
        source_id=source_id,
        external_id=job.origin_external_id,
        source_url=f"https://g4.example.com/jobs/{job.origin_external_id}",
        apply_urls=[],
        title_as_posted=job.title,
        last_seen_at=NOW - timedelta(days=1),
        is_live=is_live,
    )


async def _seed_cluster(session: AsyncSession, canonical: Job, members: list[Job]) -> JobCluster:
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
    await session.flush()
    return cluster


_COMPLETENESS_SQL = text(
    """
    SELECT
      (SELECT count(*) FROM job_cluster c
        WHERE NOT EXISTS (SELECT 1 FROM job j
                          WHERE j.id = c.canonical_job_id
                            AND j.is_canonical AND j.cluster_id = c.id))
        AS cluster_pointer_mismatch,
      (SELECT count(*) FROM job j
        WHERE j.is_canonical
          AND (j.cluster_id IS NULL OR NOT EXISTS (
              SELECT 1 FROM job_cluster c
              WHERE c.id = j.cluster_id AND c.canonical_job_id = j.id)))
        AS canonical_without_pointer,
      (SELECT count(*) FROM (
          SELECT origin_source_id, origin_external_id FROM job
          GROUP BY 1, 2 HAVING count(*) > 1) d) AS origin_identity_dups,
      (SELECT count(*) FROM (
          SELECT source_id, external_id FROM job_occurrence
          GROUP BY 1, 2 HAVING count(*) > 1) d) AS occurrence_identity_dups,
      (SELECT count(*) FROM job_tombstone t
        WHERE (t.kind = 'quota_deferred' AND (
            t.shed_stage <> 0 OR t.closure_evidence_kind IS NOT NULL
            OR t.closure_evidence_at IS NOT NULL OR t.was_canonical IS NOT NULL
            OR t.deferred_reason IS NULL OR t.first_deferred_at IS NULL
            OR t.last_seen_at IS NULL OR t.quota_snapshot IS NULL
            OR t.seen_count < 1 OR t.last_seen_at < t.first_deferred_at))
           OR (t.kind = 'closed_evicted' AND (
            t.deferred_reason IS NOT NULL OR t.first_deferred_at IS NOT NULL
            OR t.last_seen_at IS NOT NULL OR t.quota_snapshot IS NOT NULL
            OR t.closure_evidence_kind IS NULL OR t.closure_evidence_at IS NULL
            OR t.was_canonical IS NULL OR t.first_seen_at IS NULL
            OR t.first_seen_at > t.closure_evidence_at))
           OR ((t.state = 'admitted') <> (t.admitted_at IS NOT NULL))
           OR (t.state = 'admitted' AND t.admitted_job_id IS NULL)
           OR t.expires_at <= t.created_at)
        AS tombstone_field_violations,
      (SELECT count(*) FROM job_tombstone t
        JOIN job j ON j.id = t.admitted_job_id
        WHERE t.kind = 'quota_deferred' AND t.state = 'admitted'
          AND (j.origin_source_id <> t.origin_source_id
               OR j.origin_external_id <> t.origin_external_id))
        AS deferred_admitted_job_mismatch,
      (SELECT count(*) FROM job_tombstone
        WHERE state = 'active' AND expires_at <= CAST(:now_ref AS timestamptz))
        AS active_past_expiry
    """
)


async def _assert_sweeps_clean(factory, *, now_ref: datetime) -> None:
    async with factory() as session:
        sweep = await invariant_sweep(session)
        row = (await session.execute(_COMPLETENESS_SQL, {"now_ref": now_ref})).one()
    assert sweep["clusters_without_canonical"] == 0, sweep
    assert sweep["multi_canonical_clusters"] == 0, sweep
    assert sweep["orphan_occurrences"] == 0, sweep
    assert sweep["dangling_merged_into"] == 0, sweep
    assert sweep["closed_with_live_occurrence"] == 0, sweep
    violations = {k: int(v) for k, v in row._mapping.items()}
    assert all(v == 0 for v in violations.values()), violations


async def test_g4_destructive_sequence_invariant_sweeps(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        async with factory() as session:
            c1_canon = _job(source_id, "c1c", JobStatus.CLOSED)
            c1_member = _job(source_id, "c1m", JobStatus.OPEN)
            c1 = await _seed_cluster(session, c1_canon, [c1_member])
            c2_canon = _job(source_id, "c2c", JobStatus.CLOSED)
            c2_member = _job(source_id, "c2m", JobStatus.CLOSED)
            c2 = await _seed_cluster(session, c2_canon, [c2_member])
            j3 = _job(source_id, "j3", JobStatus.CLOSED)
            session.add(j3)
            session.add_all(
                [
                    _occ(c1_canon, source_id, is_live=False),
                    _occ(c1_member, source_id, is_live=True),
                    _occ(c2_canon, source_id, is_live=False),
                    _occ(c2_member, source_id, is_live=False),
                    _occ(j3, source_id, is_live=False),
                ]
            )
            await session.commit()
            ids = {
                "c1": c1.id,
                "c2": c2.id,
                "c1m": c1_member.id,
            }

        # P2: prune non-live occurrences of closed jobs.
        p2 = await prune_closed_job_occurrences(factory, sleep=_no_sleep)
        assert p2.totals["pruned"] >= 4
        async with factory() as session:
            sweep = await invariant_sweep(session)
        assert sweep["eligible_p2_remaining"] == 0, sweep
        assert sweep["closed_with_live_occurrence"] == 0, sweep

        # P1: evict past-horizon closed jobs (promotion + cluster delete).
        report = await evict_closed_jobs(
            factory, now=NOW, approved_source_ids=[source_id], sleep=_no_sleep
        )
        assert report.totals["evicted"] == 4, report.totals
        assert report.totals["promotions"] == 1, report.totals
        assert report.totals["clusters_deleted"] == 1, report.totals
        async with factory() as session:
            member = (
                await session.execute(
                    text(
                        "SELECT is_canonical, cluster_id, merged_into_job_id "
                        "FROM job WHERE id = :jid"
                    ),
                    {"jid": ids["c1m"]},
                )
            ).one()
            pointer = (
                await session.execute(
                    text("SELECT canonical_job_id FROM job_cluster WHERE id = :cid"),
                    {"cid": ids["c1"]},
                )
            ).scalar_one()
            c2_gone = (
                await session.execute(
                    text("SELECT count(*) FROM job_cluster WHERE id = :cid"),
                    {"cid": ids["c2"]},
                )
            ).scalar_one()
            tombs = (
                await session.execute(
                    text(
                        "SELECT origin_external_id FROM job_tombstone "
                        "WHERE origin_source_id = :sid AND kind = 'closed_evicted' "
                        "AND state = 'active' ORDER BY 1"
                    ),
                    {"sid": source_id},
                )
            ).scalars()
            assert list(tombs) == ["c1c", "c2c", "c2m", "j3"]
        assert member.is_canonical is True
        assert member.cluster_id == ids["c1"]
        assert member.merged_into_job_id is None
        assert pointer == ids["c1m"]
        assert c2_gone == 0
        await _assert_sweeps_clean(factory, now_ref=NOW)

        # F1 through maintenance: expire one tombstone, shed to
        # stage 2, prune; unexpired rows are untouchable.
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE job_tombstone SET created_at = :created, "
                    "expires_at = :expires WHERE origin_source_id = :sid "
                    "AND origin_external_id = 'c2c' AND kind = 'closed_evicted'"
                ),
                {
                    "created": NOW - timedelta(days=1200),
                    "expires": NOW - timedelta(days=1),
                    "sid": source_id,
                },
            )
            await session.commit()
        maintenance = await run_storage_maintenance(factory, force=True, now=NOW)
        assert maintenance.ran and maintenance.errors == []
        assert maintenance.closed_evicted_pruned_total == 1
        async with factory() as session:
            remaining = list(
                (
                    await session.execute(
                        text(
                            "SELECT origin_external_id FROM job_tombstone "
                            "WHERE origin_source_id = :sid "
                            "AND kind = 'closed_evicted' ORDER BY 1"
                        ),
                        {"sid": source_id},
                    )
                ).scalars()
            )
        assert remaining == ["c1c", "c2m", "j3"]
        await _assert_sweeps_clean(factory, now_ref=NOW)
    finally:
        await _cleanup(factory, snap, sources)


async def test_g4_f1_prune_precision_and_batch_bound(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        created = datetime(2023, 1, 1, tzinfo=UTC)
        closed_sql = text(
            "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
            "kind, state, content_hash, description_hash, cluster_id, "
            "was_canonical, closure_evidence_kind, closure_evidence_at, "
            "first_seen_at, change_event_count, last_change_at, "
            "admitted_job_id, admitted_at, expires_at, shed_stage, "
            "created_at, updated_at) VALUES (:sid, :ext, 'closed_evicted', "
            ":state, '\\x01'::bytea, :dh, NULL, true, "
            "'absent_from_full_listing', :closed_at, :seen, 1, :closed_at, "
            ":ajob, :aat, :exp, :stage, :created, :created)"
        )
        base = {
            "sid": source_id,
            "closed_at": created + timedelta(days=30),
            "seen": created,
            "created": created,
        }
        async with factory() as session:
            for ext in ("exp2a", "exp2b", "exp2c"):
                await session.execute(
                    closed_sql,
                    {
                        **base,
                        "ext": ext,
                        "state": "expired",
                        "dh": None,
                        "ajob": None,
                        "aat": None,
                        "exp": created + timedelta(days=400),
                        "stage": 2,
                    },
                )
            await session.execute(
                closed_sql,
                {
                    **base,
                    "ext": "exp1",
                    "state": "expired",
                    "dh": None,
                    "ajob": None,
                    "aat": None,
                    "exp": created + timedelta(days=400),
                    "stage": 1,
                },
            )
            await session.execute(
                closed_sql,
                {
                    **base,
                    "ext": "exp0",
                    "state": "expired",
                    "dh": b"\x02" * 32,
                    "ajob": None,
                    "aat": None,
                    "exp": created + timedelta(days=400),
                    "stage": 0,
                },
            )
            await session.execute(
                closed_sql,
                {
                    **base,
                    "ext": "act2",
                    "state": "active",
                    "dh": None,
                    "ajob": None,
                    "aat": None,
                    "exp": created + timedelta(days=3000),
                    "stage": 2,
                },
            )
            await session.execute(
                closed_sql,
                {
                    **base,
                    "ext": "adm",
                    "state": "admitted",
                    "dh": b"\x02" * 32,
                    "ajob": uuid4(),
                    "aat": created + timedelta(days=60),
                    "exp": created + timedelta(days=3000),
                    "stage": 0,
                },
            )
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, "
                    "origin_external_id, kind, state, content_hash, "
                    "first_deferred_at, last_seen_at, seen_count, "
                    "deferred_reason, quota_snapshot, expires_at, "
                    "created_at, updated_at) VALUES (:sid, 'qexp', "
                    "'quota_deferred', 'expired', '\\x01'::bytea, :fd, :fd, 1, "
                    "'source_quota', '{}'::jsonb, :exp, :created, :created)"
                ),
                {
                    "sid": source_id,
                    "fd": created,
                    "exp": created + timedelta(days=30),
                    "created": created,
                },
            )
            await session.commit()

        async with factory() as session:
            first = await prune_expired_closed_evicted(session, batch_size=2, max_batches=1)
            await session.commit()
        assert first == 2  # batch bound respected
        async with factory() as session:
            second = await prune_expired_closed_evicted(session)
            await session.commit()
        assert second == 1
        async with factory() as session:
            remaining = sorted(
                (
                    await session.execute(
                        text(
                            "SELECT origin_external_id FROM job_tombstone "
                            "WHERE origin_source_id = :sid"
                        ),
                        {"sid": source_id},
                    )
                ).scalars()
            )
            unexpired = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone "
                        "WHERE origin_source_id = :sid "
                        "AND kind = 'closed_evicted' AND state <> 'expired'"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert remaining == ["act2", "adm", "exp0", "exp1", "qexp"]
        assert unexpired == 2  # unexpired count unchanged by the prune
    finally:
        await _cleanup(factory, snap, sources)


async def test_g4_op_record_growth_90d_simulated(db_engine) -> None:
    """Simulated 90 d: backdated rows + fake reconcile clock.

    Labels: simulated (no wall-time passage). Seeds 7 batch logs,
    3 terminal reservations, 4 deferred audit rows per simulated
    day for 90 days, then reconciles at day 90 and checks each
    operational record class sits inside its 30 d retention.
    """
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    base = datetime(2026, 9, 1, tzinfo=UTC)
    sim_now = base + timedelta(days=90)
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        async with factory() as session:
            epoch = (
                await session.execute(text("SELECT epoch FROM storage_budget_state WHERE id = 1"))
            ).scalar_one()
            await session.execute(
                text(
                    "INSERT INTO retention_batch_log (task_kind, run_id, "
                    "batch_seq, batch_size_before, batch_size_after, "
                    "duration_ms, est_bytes_reclaimed, created_at) "
                    "SELECT 'p1_evict', md5('g4p1-' || d)::uuid, g, 50, 50, "
                    "10, 0, CAST(:base AS timestamptz) + make_interval(days => d, hours => 1) "
                    "FROM generate_series(0, 89) AS d, generate_series(1, 5) AS g"
                ),
                {"base": base},
            )
            await session.execute(
                text(
                    "INSERT INTO retention_batch_log (task_kind, run_id, "
                    "batch_seq, batch_size_before, batch_size_after, "
                    "duration_ms, est_bytes_reclaimed, created_at) "
                    "SELECT 'tombstone_shed', md5('g4shed-' || d)::uuid, g, 50, 50, "
                    "10, 100, CAST(:base AS timestamptz) + make_interval(days => d, hours => 2) "
                    "FROM generate_series(0, 89) AS d, generate_series(1, 2) AS g"
                ),
                {"base": base},
            )
            await session.execute(
                text(
                    "INSERT INTO storage_admission_reservation (source_id, "
                    "worker_id, state, epoch, est_new_jobs, "
                    "est_new_occurrences, est_deferred, est_bytes, "
                    "actual_bytes, created_at, expires_at, committed_at, "
                    "delta_applied_at) SELECT :sid, 'g4-sim', 'reconciled', "
                    ":epoch, 1, 1, 0, 1000, 1000, "
                    "CAST(:base AS timestamptz) + make_interval(days => d), "
                    "CAST(:base AS timestamptz) + make_interval(days => d, secs => 300), "
                    "CAST(:base AS timestamptz) + make_interval(days => d), "
                    "CAST(:base AS timestamptz) + make_interval(days => d) "
                    "FROM generate_series(0, 89) AS d, generate_series(1, 3) AS g"
                ),
                {"sid": source_id, "epoch": int(epoch), "base": base},
            )
            await session.execute(
                text(
                    "INSERT INTO storage_admission_reservation (source_id, "
                    "worker_id, state, epoch, est_new_jobs, "
                    "est_new_occurrences, est_deferred, est_bytes, "
                    "created_at, expires_at) SELECT :sid, 'g4-sim', "
                    "'active', :epoch, 1, 1, 0, 1000, "
                    "CAST(:sim AS timestamptz) - interval '1 hour', "
                    "CAST(:sim AS timestamptz) + interval '1 day' "
                    "FROM generate_series(1, 5) AS g"
                ),
                {"sid": source_id, "epoch": int(epoch), "sim": sim_now},
            )
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, "
                    "origin_external_id, kind, state, content_hash, "
                    "first_deferred_at, last_seen_at, seen_count, "
                    "deferred_reason, quota_snapshot, admitted_job_id, "
                    "admitted_at, expires_at, created_at, updated_at) "
                    "SELECT :sid, 'adm-' || d || '-' || g, 'quota_deferred', "
                    "'admitted', '\\x01'::bytea, "
                    "CAST(:base AS timestamptz) + make_interval(days => d - 2), "
                    "CAST(:base AS timestamptz) + make_interval(days => d), 1, "
                    "'source_quota', '{}'::jsonb, md5('g4adm-' || d || '-' || g)::uuid, "
                    "CAST(:base AS timestamptz) + make_interval(days => d), "
                    "CAST(:base AS timestamptz) + make_interval(days => d + 28), "
                    "CAST(:base AS timestamptz) + make_interval(days => d - 2), "
                    "CAST(:base AS timestamptz) + make_interval(days => d) "
                    "FROM generate_series(0, 89) AS d, generate_series(1, 2) AS g"
                ),
                {"sid": source_id, "base": base},
            )
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, "
                    "origin_external_id, kind, state, content_hash, "
                    "first_deferred_at, last_seen_at, seen_count, "
                    "deferred_reason, quota_snapshot, expires_at, "
                    "created_at, updated_at) "
                    "SELECT :sid, 'exp-' || d || '-' || g, 'quota_deferred', "
                    "'expired', '\\x01'::bytea, "
                    "CAST(:base AS timestamptz) + make_interval(days => d - 40), "
                    "CAST(:base AS timestamptz) + make_interval(days => d - 40), 1, "
                    "'source_quota', '{}'::jsonb, "
                    "CAST(:base AS timestamptz) + make_interval(days => d - 10), "
                    "CAST(:base AS timestamptz) + make_interval(days => d - 40), "
                    "CAST(:base AS timestamptz) + make_interval(days => d) "
                    "FROM generate_series(0, 89) AS d, generate_series(1, 2) AS g"
                ),
                {"sid": source_id, "base": base},
            )
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, "
                    "origin_external_id, kind, state, content_hash, "
                    "first_deferred_at, last_seen_at, seen_count, "
                    "deferred_reason, quota_snapshot, expires_at, "
                    "created_at, updated_at) "
                    "SELECT :sid, 'act-' || g, 'quota_deferred', 'active', "
                    "'\\x01'::bytea, CAST(:sim AS timestamptz) - interval '2 days', "
                    "CAST(:sim AS timestamptz) - interval '2 days', 1, "
                    "'source_quota', '{}'::jsonb, "
                    "CAST(:sim AS timestamptz) + interval '28 days', "
                    "CAST(:sim AS timestamptz) - interval '2 days', "
                    "CAST(:sim AS timestamptz) - interval '2 days' "
                    "FROM generate_series(1, 10) AS g"
                ),
                {"sid": source_id, "sim": sim_now},
            )
            await session.commit()

        result = await reconcile_storage_budget(factory, now=sim_now)
        assert result.batch_logs_pruned == 7 * 60, result.batch_logs_pruned
        assert result.shed_est_pruned_bytes == 2 * 60 * 100
        assert result.pruned_reservations == 3 * 60
        assert result.carried_active_reservations == 5
        assert result.deferred_pruned == 4 * 60

        async with factory() as session:
            counts = (
                await session.execute(
                    text(
                        "SELECT "
                        "(SELECT count(*) FROM retention_batch_log "
                        " WHERE created_at >= CAST(:base AS timestamptz)) AS logs, "
                        "(SELECT count(*) FROM storage_admission_reservation "
                        " WHERE source_id = :sid AND state = 'reconciled') AS terminal, "
                        "(SELECT count(*) FROM storage_admission_reservation "
                        " WHERE source_id = :sid AND state = 'active') AS active_res, "
                        "(SELECT count(*) FROM job_tombstone "
                        " WHERE origin_source_id = :sid AND kind = 'quota_deferred' "
                        " AND state = 'admitted') AS admitted, "
                        "(SELECT count(*) FROM job_tombstone "
                        " WHERE origin_source_id = :sid AND kind = 'quota_deferred' "
                        " AND state = 'expired') AS expired, "
                        "(SELECT count(*) FROM job_tombstone "
                        " WHERE origin_source_id = :sid AND kind = 'quota_deferred' "
                        " AND state = 'active') AS active_def"
                    ),
                    {"base": base, "sid": source_id},
                )
            ).one()
        assert counts.logs == 7 * 30  # trailing 30 d retained
        assert counts.terminal == 3 * 30
        assert counts.active_res == 5
        assert counts.admitted == 2 * 30
        assert counts.expired == 2 * 30
        assert counts.active_def == 10  # active rows never audit-pruned

        # Shed-unreclaimed total survives batch-log pruning.
        prior_cumulative = int(
            ((snap["relation_bytes"] or {}).get("_s2") or {}).get("shed_unreclaimed_pruned_bytes")
            or 0
        )
        cumulative = int(result.relation_bytes["_s2"]["shed_unreclaimed_pruned_bytes"])
        assert cumulative == prior_cumulative + 12000
        async with factory() as session:
            evaluation = evaluate_pressure_transition(
                tombstone_bytes=0,
                config=AdmissionConfig(),
                previous_state=result.relation_bytes["_s2"],
                now=sim_now,
            )
            artifact = await build_retention_review_artifact(
                session,
                config=AdmissionConfig(),
                evaluation=evaluation,
                now=sim_now,
                shed_unreclaimed_pruned_bytes=cumulative,
                deferred_overflow=result.relation_bytes.get("_deferred_overflow") or {},
            )
        assert artifact["shed_unreclaimed"]["est_reusable_bytes"]["value"] == (
            18000 + prior_cumulative
        )
        assert artifact["deferred_overflow"]["presentations"]["value"] == 0
        artifact_bytes = len(json.dumps(artifact))
        print(f"G4 simulated-90d artifact jsonb bytes: {artifact_bytes}")
        assert 0 < artifact_bytes < 200_000

        # Artifact history is append-only across evaluations (G4 fix).
        async def _history_len() -> int:
            async with factory() as session:
                history = (
                    await session.execute(
                        text(
                            "SELECT relation_bytes -> '_s2' -> 'artifact_history' "
                            "FROM storage_budget_state WHERE id = 1"
                        )
                    )
                ).scalar_one()
                return len(history or [])

        before = await _history_len()
        await evaluate_tombstone_pressure(factory, drift_breach=True, now=sim_now)
        await evaluate_tombstone_pressure(
            factory, drift_breach=True, now=sim_now + timedelta(hours=1)
        )
        assert await _history_len() == before + 2
    finally:
        async with factory() as session:
            await session.execute(
                text(
                    "DELETE FROM retention_batch_log "
                    "WHERE created_at >= CAST(:base AS timestamptz) "
                    "AND created_at < CAST(:sim AS timestamptz) + interval '2 days'"
                ),
                {"base": base, "sim": sim_now},
            )
            await session.commit()
        await _cleanup(factory, snap, sources)


def _posting(external_id: str) -> RawPosting:
    return RawPosting(
        external_id=external_id,
        title=f"{external_id} specialist",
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


async def test_g4_deferred_resurrection_after_vanish_expiry(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    small_quota = AdmissionConfig(
        source_quota_bytes_override=1707
    )  # one deferred marginal: ceil(936*1.55)+256
    big_quota = AdmissionConfig(source_quota_bytes_override=10**12)
    try:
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
                tenant_key=f"g4-{uuid4().hex[:8]}",
                display_name="Acme Inc",
                entry_url="https://jobs.fakeats.example/acme",
                transport_class=TransportClass.API_JSON,
                connector=PLATFORM,
                tenant_status=TenantStatus.VALIDATED,
                enabled=True,
            )
            session.add(source)
            await session.commit()
            source_id = source.id
        sources.append((source_id, PLATFORM))
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET measured_db_bytes = :m, "
                    "measured_at = now(), reserved_bytes = 0, "
                    "relation_bytes = '{}'::jsonb, drift_bytes = 0, "
                    "drift_at = NULL WHERE id = 1"
                ),
                {"m": 10 * MIB},
            )
            await session.commit()

        async def _ingest(exts: list[str], cfg: AdmissionConfig):
            ctx = AdmissionContext(
                session_factory=factory,
                worker_id="g4-test",
                config=cfg,
                approved_source_ids=[],
            )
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

        await _ingest(["a"], small_quota)
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE job_tombstone SET last_seen_at = now() - interval '100 hours', "
                    "first_deferred_at = now() - interval '100 hours' "
                    "WHERE origin_source_id = :sid AND origin_external_id = 'a'"
                ),
                {"sid": source_id},
            )
            await session.commit()
        vanished = await _ingest([], big_quota)
        assert vanished.deferred_expired == 1
        # Re-presentation after expiry resurrects a fresh deferred
        # record (fairness clock restarts), then admits exactly once.
        again = await _ingest(["a"], small_quota)
        assert again.jobs_new == 0 and again.admission_deferred == 1
        async with factory() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT state, seen_count, first_deferred_at "
                        "FROM job_tombstone WHERE origin_source_id = :sid "
                        "AND origin_external_id = 'a' AND kind = 'quota_deferred'"
                    ),
                    {"sid": source_id},
                )
            ).one()
        assert row.state == "active" and row.seen_count == 1
        assert row.first_deferred_at > datetime.now(UTC) - timedelta(hours=1)
        admitted = await _ingest(["a"], big_quota)
        assert admitted.jobs_new == 1
        repeat = await _ingest(["a"], big_quota)
        assert repeat.jobs_new == 0
        async with factory() as session:
            jobs = (
                await session.execute(
                    text("SELECT count(*) FROM job WHERE origin_source_id = :sid"),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert jobs == 1
    finally:
        await _cleanup(factory, snap, sources)
