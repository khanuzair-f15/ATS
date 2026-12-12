"""DB tests for S-2 pressure operation (Track E Phase 3, T-S2-01/03/05/06).

U-6 Option A is frozen: soft 24 MiB / hard 40 MiB, early review at
measured lambda_hat >= 100/day, 3-year horizon until explicit policy
decision, Option D field-shedding authorized. Band mechanics are
exercised at small test-scale caps via AdmissionConfig overrides
(overrides do not change the production freeze). Physical vs reusable
storage is distinguished throughout: shedding creates reusable space,
physical reclaim requires maintenance.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import Job, JobOccurrence, Source
from jobindex.db.enums import ClosureEvidence, JobStatus, TenantStatus, TransportClass
from jobindex.db.retention import (
    TOMBSTONE_HORIZON_YEARS,
    AdmissionConfig,
    AdmissionContext,
    PressureBand,
    build_retention_review_artifact,
    evaluate_pressure_transition,
    evaluate_tombstone_pressure,
    evict_closed_jobs,
    record_deferred_posting,
    reserve_admission,
    shed_tombstone_fields,
    tombstone_pressure,
    tombstone_storage_breakdown,
)

pytestmark = pytest.mark.db
MIB = 1024 * 1024
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_source(session: AsyncSession) -> tuple[UUID, str]:
    platform_key = f"press_{uuid4().hex}"
    source_id = uuid4()
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, transport, "
            "auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, 'Pressure Test Platform', 'ats', 'C1', 'S3', "
            "'api_json', 'none', 'outstanding', 'test', 'test') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": platform_key},
    )
    session.add(
        Source(
            id=source_id,
            platform_key=platform_key,
            tenant_key="pressure_tenant",
            display_name="Pressure Test Tenant",
            entry_url="https://pressure.example.com/careers",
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
                "ewma_ms_per_row = NULL, batch_seq = 0, run_started_at = NULL "
                "WHERE task_kind IN ('p1_evict', 'tombstone_shed')"
            )
        )
        await session.execute(
            text(
                "DELETE FROM retention_batch_log "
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


async def _seed_closed_evicted(
    factory: async_sessionmaker[AsyncSession],
    source_id: UUID,
    n: int,
    prefix: str,
    *,
    created_at: datetime | None = None,
) -> None:
    created = created_at or datetime.now(UTC)
    # Chunked commits (1000): bound each fixture COMMIT/statement
    # under the 30 s conftest cap (JI-PROMPT-2026-12-12-01 audit;
    # 3,000-row single-transaction seed). Rows identical:
    # external ids prefix+1..prefix+n via offset ranges.
    for lo in range(1, n + 1, 1000):
        hi = min(lo + 999, n)
        async with factory() as session:
            await session.execute(
                text(
                    "INSERT INTO job_tombstone (origin_source_id, origin_external_id, "
                    "kind, state, content_hash, description_hash, cluster_id, "
                    "was_canonical, closure_evidence_kind, closure_evidence_at, "
                    "first_seen_at, change_event_count, last_change_at, expires_at, "
                    "created_at, updated_at) "
                    "SELECT :sid, :prefix || g, 'closed_evicted', 'active', "
                    "'\\x01'::bytea, '\\x02'::bytea, NULL, true, "
                    "'absent_from_full_listing', :closed_at, :first_seen, 1, :closed_at, "
                    ":expires, :created, :created "
                    "FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) AS g"
                ),
                {
                    "sid": source_id,
                    "prefix": prefix,
                    "lo": lo,
                    "hi": hi,
                    "closed_at": created - timedelta(days=100),
                    "first_seen": created - timedelta(days=200),
                    "expires": created + timedelta(days=900),
                    "created": created,
                },
            )
            await session.commit()


async def _tombstone_total(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        pressure = await tombstone_pressure(session)
        return int(pressure["total_bytes"])


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_t_s2_01_band_crossings_and_hysteresis(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _seed_closed_evicted(factory, source_id, 300, "ce-")
        total = await _tombstone_total(factory)
        # Caps scaled so current total sits in Watch (50-75% of soft).
        soft = int(total / 0.6)
        cfg = AdmissionConfig(
            tombstone_soft_cap_bytes=soft, tombstone_hard_cap_bytes=soft * 2
        )
        evaluation, artifact = await evaluate_tombstone_pressure(factory, config=cfg, now=NOW)
        assert evaluation.band is PressureBand.WATCH
        assert evaluation.trigger == "band_entry:watch"
        assert artifact is not None
        # Same band again: hysteresis prevents re-fire.
        evaluation2, artifact2 = await evaluate_tombstone_pressure(
            factory, config=cfg, now=NOW
        )
        assert evaluation2.trigger is None and artifact2 is None
        # Grow into Pressure (>=75% of soft, below hard): one new
        # artifact. Physical growth per batch varies with reusable
        # space, so seed adaptively in batches until the band target
        # is reached without overshooting the hard cap.
        total2 = total
        batch = 0
        while total2 < soft * 0.8 and batch < 20:
            await _seed_closed_evicted(factory, source_id, 500, f"ce2-{batch}-")
            total2 = await _tombstone_total(factory)
            batch += 1
        assert soft * 0.75 <= total2 < soft * 2, (total, total2, soft)
        evaluation3, artifact3 = await evaluate_tombstone_pressure(
            factory, config=cfg, now=NOW
        )
        assert evaluation3.band in (PressureBand.PRESSURE, PressureBand.OVER_SOFT)
        assert evaluation3.trigger is not None and artifact3 is not None
        # Automatic response at Pressure: unapproved sources tighten.
        ctx = AdmissionContext(
            session_factory=factory,
            worker_id="pressure-test",
            config=AdmissionConfig(
                tombstone_soft_cap_bytes=soft,
                tombstone_hard_cap_bytes=soft * 2,
                source_quota_bytes_override=10**12,
            ),
            approved_source_ids=[],
        )
        async with factory() as session:
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET measured_at = :at, "
                    "measured_db_bytes = :m, reserved_bytes = 0 WHERE id = 1"
                ),
                {"at": datetime.now(UTC), "m": 10 * MIB},
            )
            await session.commit()
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["new-1"]
        )
        if evaluation3.band is PressureBand.PRESSURE:
            assert plan.quota_snapshot["tightening_factor"] == 0.75
        else:  # over_soft tightens approved sources too
            assert plan.quota_snapshot["tightening_factor"] == 0.75
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s2_03_hard_cap_pauses_eviction_admission(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        now = datetime.now(UTC)
        async with factory() as session:
            job = Job(
                id=uuid4(),
                origin_source_id=source_id,
                origin_external_id="old-closed",
                title="Old Closed",
                company="Pressure Co",
                company_normalized="pressure co",
                content_hash=b"\x01" * 32,
                status=JobStatus.CLOSED,
                closure_evidence_kind=ClosureEvidence.ABSENT_FROM_FULL_LISTING,
                closure_evidence_at=now - timedelta(days=100),
            )
            session.add(job)
            await session.flush()
            session.add(
                JobOccurrence(
                    id=uuid4(),
                    job_id=job.id,
                    source_id=source_id,
                    external_id="old-closed",
                    source_url="https://pressure.example.com/jobs/old-closed",
                    apply_urls=[],
                    title_as_posted="Old Closed",
                    last_seen_at=now - timedelta(days=100),
                    is_live=False,
                )
            )
            await session.commit()
            job_id = job.id
        await _seed_closed_evicted(factory, source_id, 50, "ce-")
        total = await _tombstone_total(factory)
        cfg = AdmissionConfig(
            tombstone_soft_cap_bytes=max(1, total // 2),
            tombstone_hard_cap_bytes=max(2, total - 1),
            source_quota_bytes_override=10**12,
        )
        report = await evict_closed_jobs(
            factory, now=now, approved_source_ids=[], storage_config=cfg, sleep=_no_sleep
        )
        assert report.blocked is True
        assert report.blocked_reason == "blocked_tombstone_budget"
        assert report.totals["evicted"] == 0
        async with factory() as session:
            still = (
                await session.execute(
                    text("SELECT count(*) FROM job WHERE id = :jid"), {"jid": job_id}
                )
            ).scalar_one()
            closed_count = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone "
                        "WHERE origin_source_id = :sid AND kind = 'closed_evicted' "
                        "AND state = 'active'"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
            await session.execute(
                text(
                    "UPDATE storage_budget_state SET measured_at = :at, "
                    "measured_db_bytes = :m, reserved_bytes = 0 WHERE id = 1"
                ),
                {"at": now, "m": 10 * MIB},
            )
            await session.commit()
        assert still == 1  # eviction paused, nothing deleted
        assert closed_count == 50  # unexpired closed_evicted never deleted
        # New-job admission paused, deferred writes still succeed.
        ctx = AdmissionContext(
            session_factory=factory,
            worker_id="pressure-test",
            config=cfg,
            approved_source_ids=[],
        )
        plan = await reserve_admission(
            ctx, source_id=source_id, fetch_run_id=None, external_ids=["new-1"], now=now
        )
        assert plan.pressure_band is PressureBand.OVER_HARD
        assert plan.est_new_jobs == 0 and plan.est_deferred == 1
        async with factory() as session:
            await record_deferred_posting(
                session,
                plan=plan,
                external_id="new-1",
                content_hash=b"\x03" * 32,
                description_hash=None,
                fetch_run_id=None,
                now=now,
            )
            await session.commit()
            deferred = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM job_tombstone "
                        "WHERE origin_source_id = :sid AND kind = 'quota_deferred' "
                        "AND state = 'active'"
                    ),
                    {"sid": source_id},
                )
            ).scalar_one()
        assert deferred == 1
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s2_05_artifact_completeness(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        await _seed_closed_evicted(factory, source_id, 120, "ce-")
        cfg = AdmissionConfig()
        evaluation = evaluate_pressure_transition(
            tombstone_bytes=await _tombstone_total(factory),
            config=cfg,
            previous_state=None,
            now=NOW,
            drift_breach=True,
        )
        async with factory() as session:
            artifact = await build_retention_review_artifact(
                session, config=cfg, evaluation=evaluation, now=NOW, drift_bytes=9 * MIB
            )
            storage = await tombstone_storage_breakdown(session)
        assert artifact["caps"]["frozen"] is True
        assert artifact["caps"]["soft_cap_bytes"] == 24 * MIB
        assert artifact["caps"]["hard_cap_bytes"] == 40 * MIB
        assert artifact["u6_caps_decision"]["status"] == "resolved"
        assert artifact["u6_caps_decision"]["option"] == "A"
        assert artifact["decision"]["status"] == "pending"
        assert artifact["horizon_values_changed"] is False
        assert artifact["tombstone_bytes"]["label"] == "measured"
        assert artifact["counts_by_kind_state"]["value"]["closed_evicted|active"] == 120
        growth = artifact["growth_monitoring"]
        assert growth["lambda_hat_per_day"]["label"] == "measured"
        assert growth["hosted_lambda"]["label"] == "not measured"
        assert "not measured hosted traffic" in growth["breach_scenario_label"]
        assert growth["early_review_lambda_per_day"] == 100
        space = artifact["storage_space"]
        assert space["physical_total_bytes"]["label"] == "measured"
        assert space["reusable_within_relation_bytes"]["label"] == "not measured"
        assert space["physically_reclaimed_bytes"]["label"] == "not measured"
        assert storage["physical_total_bytes"]["value"] == artifact["tombstone_bytes"]["value"]
        displaced = artifact["jobs_displaced"]
        expected = displaced["tombstone_mib"] * displaced["jobs_per_mib"]
        assert abs(displaced["jobs_displaced"] - expected) < 1e-6
        assert artifact["duplicate_cluster_incidents"]["label"] == "not measured"
        assert artifact["projected_days_to_hard_cap"]["current_horizons"]["label"] == "estimated"
    finally:
        await _cleanup(factory, snap, sources)


async def test_t_s2_06_horizon_never_changes_automatically(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        old_created = datetime.now(UTC) - timedelta(days=400)
        await _seed_closed_evicted(factory, source_id, 5, "old-", created_at=old_created)
        cfg = AdmissionConfig(
            tombstone_soft_cap_bytes=1024, tombstone_hard_cap_bytes=10 * MIB
        )
        for _ in range(2):
            _evaluation, artifact = await evaluate_tombstone_pressure(
                factory, config=cfg, now=datetime.now(UTC)
            )
            assert TOMBSTONE_HORIZON_YEARS == 3
            if artifact is not None:
                assert artifact["horizon_values_changed"] is False
        report = await shed_tombstone_fields(factory, config=cfg, sleep=_no_sleep)
        assert report.totals["shed_stage1"] == 5
        assert report.physically_reclaimed_bytes is None
        assert report.totals["est_reusable_bytes"] > 0
        async with factory() as session:
            rows = (
                await session.execute(
                    text(
                        "SELECT state, shed_stage, description_hash, "
                        "closure_evidence_kind, closure_evidence_at, expires_at "
                        "FROM job_tombstone WHERE origin_source_id = :sid "
                        "AND kind = 'closed_evicted' ORDER BY origin_external_id"
                    ),
                    {"sid": source_id},
                )
            ).all()
        assert len(rows) == 5  # shedding never deletes unexpired rows
        for row in rows:
            assert row.state == "active"
            assert row.shed_stage == 1
            assert row.description_hash is None
            assert row.closure_evidence_kind is not None
            assert row.expires_at > datetime.now(UTC)
    finally:
        await _cleanup(factory, snap, sources)


async def test_u6_early_review_lambda_from_realized_growth(db_engine) -> None:
    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        # 3,000 evictions in the trailing 30d => lambda_hat = 100/day.
        await _seed_closed_evicted(factory, source_id, 3000, "lam-")
        cfg = AdmissionConfig(
            tombstone_soft_cap_bytes=100 * MIB, tombstone_hard_cap_bytes=200 * MIB
        )
        evaluation, artifact = await evaluate_tombstone_pressure(
            factory, config=cfg, now=datetime.now(UTC)
        )
        assert evaluation.band is PressureBand.NORMAL
        assert evaluation.trigger == "early_review_lambda"
        assert evaluation.lambda_hat_per_day == pytest.approx(100.0)
        assert artifact is not None
        growth = artifact["growth_monitoring"]
        assert growth["lambda_hat_per_day"]["value"] == pytest.approx(100.0)
        assert growth["projected_days_to_soft_sustained"]["label"] == "estimated"
    finally:
        await _cleanup(factory, snap, sources)


async def test_f1_expired_prune_and_f2_maintenance_sink(db_engine) -> None:
    """E4 F1/F2: expired+shed rows prune; unexpired never deleted.

    Maintenance (shed -> reconcile -> evict) sheds expired rows to
    stage 2, reconcile prunes them in batches, and the review
    artifact persists in the append-only _s2 history.
    """
    from jobindex.db.retention import run_storage_maintenance

    factory = _factory(db_engine)
    snap = await _snapshot_budget(factory)
    sources: list[tuple[UUID, str]] = []
    try:
        async with factory() as session:
            sources.append(await _seed_source(session))
        source_id = sources[0][0]
        past = datetime.now(UTC) - timedelta(days=1200)
        await _seed_closed_evicted(factory, source_id, 3, "exp-", created_at=past)
        await _seed_closed_evicted(factory, source_id, 2, "act-")
        async with factory() as session:
            # exp- rows: horizon elapsed; one already stage 2, others
            # stage 0 (shed must lift them to the prune gate).
            await session.execute(
                text(
                    "UPDATE job_tombstone SET expires_at = :past "
                    "WHERE origin_source_id = :sid "
                    "AND origin_external_id LIKE 'exp-%'"
                ),
                {"sid": source_id, "past": datetime.now(UTC) - timedelta(days=1)},
            )
            await session.execute(
                text(
                    "UPDATE job_tombstone SET shed_stage = 2, "
                    "description_hash = NULL WHERE origin_source_id = :sid "
                    "AND origin_external_id = 'exp-1'"
                ),
                {"sid": source_id},
            )
            await session.commit()

        report = await run_storage_maintenance(factory, force=True)
        assert report.ran and report.errors == []
        assert report.reconciliation is not None
        assert report.closed_evicted_pruned_total == 3
        assert report.summary()["closed_evicted_pruned"] == 3

        async with factory() as session:
            remaining = (
                await session.execute(
                    text(
                        "SELECT origin_external_id, state FROM job_tombstone "
                        "WHERE origin_source_id = :sid ORDER BY 1"
                    ),
                    {"sid": source_id},
                )
            ).all()
            assert [r.origin_external_id for r in remaining] == ["act-1", "act-2"]
            assert all(r.state == "active" for r in remaining)
            history = (
                await session.execute(
                    text(
                        "SELECT relation_bytes -> '_s2' -> 'artifact_history' "
                        "FROM storage_budget_state WHERE id = 1"
                    )
                )
            ).scalar_one()
        # Artifact sink: history exists iff a trigger fired; when it
        # did, records are append-only with a pending decision slot.
        if history:
            assert history[-1]["decision"] is None
            assert "expired_prune" in history[-1]["artifact"]
            assert "shed_unreclaimed" in history[-1]["artifact"]

        # Cadence gate: immediate second run skips (fresh measured_at,
        # normal band, no expired pending).
        second = await run_storage_maintenance(factory)
        assert second.ran is False
        assert second.skipped_reason == "cadence_not_due"
    finally:
        await _cleanup(factory, snap, sources)
