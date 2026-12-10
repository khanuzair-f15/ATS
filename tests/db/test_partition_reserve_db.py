"""B53 partitioned-reserve instrumentation + admission revalidation.

Covers: frontier-closure estimate over-estimate property on a
token chain (estimate >= actual fetched >= round-1 COUNT, with
strict expansion), partitioned reserve monotonicity, giant chain
component blocking via mid-segment node-cap revalidation
(oversized_component, rollback, no partial apply), and
partitioned progress on a 25,000 diverse pool under the new
admission. Disposable PostgreSQL only.
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select, text
from tests.db.test_partitioned_dedup_db import (
    COMPANY_NORM,
    _bulk_jobs,
    _factory,
    _posting,
    _reset_clusters,
    _source_run,
)

from jobindex.db.dedup_partitioned import (
    PartitionedComponentTooLarge,
    _count_bounds,
    assign_dedup_partitioned,
    estimate_frontier_closure,
    estimate_partition_rows,
)
from jobindex.db.enums import JobStatus
from jobindex.db.models import IngestGeneration, IngestStagedPosting, Job, JobCluster
from jobindex.db.staged import (
    create_generation,
    generation_status,
    partitioned_pairs_est,
    persist_next_segment,
    reserve_partitioned_s,
    stage_postings,
)
from jobindex.dedup import prefix_tokens

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
async def _cleanup(db_session_commit):
    yield
    await db_session_commit.rollback()
    await db_session_commit.execute(
        text(
            "TRUNCATE ingest_staged_posting, ingest_generation, job_enrichment, "
            "job_occurrence, change_event, job, job_cluster, fetch_run, source CASCADE"
        )
    )
    await db_session_commit.commit()


def _chain_title(i: int, width: int = 20) -> str:
    """Sliding-window token chain: consecutive titles share 19/21
    tokens (Jaccard 0.905, duplicates); distance-2 titles share
    18/22 (0.818, not duplicates). The whole chain is one
    duplicate-connected component, but round-1 prefix fetch from
    the head sees only the first few links."""
    return " ".join(f"t{k:03d}" for k in range(i, i + width))


# ---------------------------------------------------------------------------
# (b) Partitioned reserve monotonicity (pure)
# ---------------------------------------------------------------------------


def test_reserve_partitioned_monotonic() -> None:
    base = reserve_partitioned_s(100, 50, 1000, 500.0)
    assert reserve_partitioned_s(100, 50, 2000, 500.0) > base  # F
    assert reserve_partitioned_s(100, 80, 1000, 500.0) > base  # T
    assert reserve_partitioned_s(200, 50, 1000, 500.0) > base  # S
    assert reserve_partitioned_s(100, 50, 1000, 900.0) > base  # P
    # Fitted anchor (B53 fit 2026-12-10): F alone crosses the
    # 12 s ceiling at F=3680 for a 1-posting segment.
    assert reserve_partitioned_s(1, 1, 3680, 0.0) <= 12.0
    assert reserve_partitioned_s(1, 1, 3700, 0.0) > 12.0
    # Pairs estimate: formula, cap, degenerate inputs.
    assert partitioned_pairs_est(10, 1000, 10) == 1000.0
    assert partitioned_pairs_est(10, 1000, 1) == 10000.0
    assert partitioned_pairs_est(100, 1000, 1) == 20000.0  # capped at F*20
    assert partitioned_pairs_est(5, 1000, 0) == 5000.0  # seed 0 -> 1 bucket
    assert partitioned_pairs_est(0, 1000, 5) == 0.0
    assert partitioned_pairs_est(5, 0, 5) == 0.0


# ---------------------------------------------------------------------------
# (a) Frontier estimate >= actual fetched >= round-1 estimate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_frontier_estimate_overestimates_chain(db_session_commit) -> None:
    session = db_session_commit
    source, _run = await _source_run(session, "t-chain")
    await session.commit()
    factory = _factory(session)
    specs = [{"title": _chain_title(i), "country": "US"} for i in range(12)]
    specs += [
        {"title": f"Zebra{i} Quokka{i}", "country": "US"} for i in range(30)
    ]
    async with factory() as s:
        async with s.begin():
            ids = await _bulk_jobs(s, source, specs)
    seed_tokens = set(prefix_tokens(_chain_title(0)))
    async with factory() as s:
        round1 = await estimate_partition_rows(
            s, {COMPANY_NORM}, seed_tokens, _count_bounds({20}, 0.85)
        )
        est = await estimate_frontier_closure(
            s, {COMPANY_NORM}, [(_chain_title(0), COMPANY_NORM)]
        )
    # Round-1 COUNT sees only links whose prefix intersects the
    # head prefix (i <= 3); the frontier closure expands through
    # the whole chain.
    assert round1 == 4
    assert est["est_fetched"] == 12
    assert est["est_fetched"] > round1
    assert est["stable"] is True
    assert est["est_nodes_upper"] == est["est_fetched"]
    assert est["rounds"] >= 2 and est["round_trips"] >= est["rounds"]

    async with factory() as s:
        async with s.begin():
            head = await s.get(Job, ids[0])
            assert head is not None
            stats = await assign_dedup_partitioned(s, [head])
    # Over-estimate property: estimate >= actual fetched rows.
    assert est["est_fetched"] >= stats["fetched_rows"]
    assert stats["fetched_rows"] == 12
    assert stats["nodes"] == 12
    assert stats["max_component_nodes"] == 12
    assert stats["sigs"] == 12
    assert stats["fetch_rounds"] >= 2
    assert stats["round_trips"] >= stats["fetch_rounds"]
    assert stats["pairs_scored"] > 0
    assert stats["fetch_s"] >= 0.0 and stats["partition_s"] > 0.0

    # Node-cap revalidation raises before any writes.
    async with factory() as s:
        await _reset_clusters(s)
    async with factory() as s:
        async with s.begin():
            head = await s.get(Job, ids[0])
            assert head is not None
            with pytest.raises(PartitionedComponentTooLarge) as excinfo:
                await assign_dedup_partitioned(s, [head], node_cap=5)
    assert excinfo.value.stats["max_component_nodes"] == 12
    assert excinfo.value.stats["node_cap"] == 5
    async with factory() as s:
        clusters = await s.scalar(select(func.count()).select_from(JobCluster))
        assert clusters == 0
        clustered = await s.scalar(
            select(func.count()).select_from(Job).where(Job.cluster_id.is_not(None))
        )
        assert clustered == 0


# ---------------------------------------------------------------------------
# (c) Giant chain component blocks explicitly, never partially applies
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_giant_component_blocks(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session, "t-giant")
    pool_source, _pool_run = await _source_run(session, "t-giant-pool")
    await session.commit()
    factory = _factory(session)
    # 400-link chain: the frontier estimate truncates at the round
    # cap (8) far below the true closure, so the admission-derived
    # node cap (fitted factor 1.5*F+100) is below the actual
    # 401-node component and mid-segment revalidation must block.
    specs = [
        {"title": _chain_title(i), "country": "US", "source_id": pool_source.id}
        for i in range(400)
    ]
    async with factory() as s:
        async with s.begin():
            await _bulk_jobs(s, source, specs)
    async with factory() as s:
        async with s.begin():
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            gen_id = gen.id
            await stage_postings(
                s,
                generation=gen,
                postings=[_posting(0, _chain_title(0))],
                source=source,
                next_cursor=None,
                pagination_complete=True,
                total_expected=1,
            )
    result = await persist_next_segment(
        factory,
        generation_id=gen_id,
        claim_token=None,
        deadline=None,
        partitioned_dedup=True,
    )
    assert result.state == "blocked"
    assert "oversized_component" in result.detail
    assert "component=401" in result.detail
    assert result.n_pool == 400
    assert result.dedup_stats["max_component_nodes"] == 401
    assert result.dedup_stats["nodes"] == 401
    assert result.n_eff < result.dedup_stats["node_cap"] < 401
    async with factory() as s:
        gen = await s.get(IngestGeneration, gen_id)
        assert gen is not None
        assert gen.blocked_reason == "oversized_component"
        assert gen.blocked_pool_size == 400
        assert gen.blocked_attempts == 1
        assert gen.next_retry_at is not None
        status = await generation_status(s, gen_id)
        assert status is not None and status["coverage_limited"] is True
        # Rollback: staged rows retained, segment job not persisted.
        staged = await s.scalar(
            select(func.count())
            .select_from(IngestStagedPosting)
            .where(
                IngestStagedPosting.generation_id == gen_id,
                IngestStagedPosting.state == "staged",
            )
        )
        assert staged == 1
        new_job = await s.scalar(
            select(Job.id).where(Job.origin_external_id == "new-0").limit(1)
        )
        assert new_job is None
        # No cluster writes; pool jobs neither clustered nor closed.
        clusters = await s.scalar(select(func.count()).select_from(JobCluster))
        assert clusters == 0
        clustered = await s.scalar(
            select(func.count()).select_from(Job).where(Job.cluster_id.is_not(None))
        )
        assert clustered == 0
        closed = await s.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.status == JobStatus.CLOSED)
        )
        assert closed == 0


# ---------------------------------------------------------------------------
# (e) Forged conflicting-cluster split: canonical ordering (B53 bench
# finding: new-cluster insert must not reuse a claimed survivor's
# canonical_job_id before reassignment)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_forged_conflicting_cluster_split(db_session_commit) -> None:
    from uuid import uuid4

    from sqlalchemy import insert as sa_insert
    from sqlalchemy import update as sa_update

    from jobindex.db.ingestion import DEDUP_VERSION

    session = db_session_commit
    source, run = await _source_run(session, "t-split")
    pool_source, _pool_run = await _source_run(session, "t-split-pool")
    await session.commit()
    factory = _factory(session)
    title = " ".join(sorted(["c000", "golf", "hotel", "india", "juliet", "kilo"]))
    specs = [
        {"title": title, "country": "US", "source_id": pool_source.id},
        {"title": title, "country": "US", "source_id": pool_source.id},
        {"title": title, "country": "BR", "source_id": pool_source.id},
        {"title": title, "country": "BR", "source_id": pool_source.id},
    ]
    async with factory() as s:
        async with s.begin():
            ids = await _bulk_jobs(s, source, specs)
            cid = uuid4()
            await s.execute(
                sa_insert(JobCluster),
                [{"id": cid, "canonical_job_id": ids[0],
                  "dedup_version": DEDUP_VERSION}],
            )
            await s.execute(
                sa_update(Job).where(Job.id.in_(ids)).values(
                    cluster_id=cid, is_canonical=False)
            )
            await s.execute(
                sa_update(Job).where(Job.id == ids[0]).values(is_canonical=True)
            )
    async with factory() as s:
        async with s.begin():
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            gen_id = gen.id
            await stage_postings(
                s, generation=gen, postings=[_posting(0, title)],
                source=source, next_cursor=None, pagination_complete=True,
                total_expected=1,
            )
    result = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None,
        partitioned_dedup=True,
    )
    assert result.state in ("persisted", "finalized")
    async with factory() as s:
        rows = (
            await s.execute(
                select(Job.country_code, Job.cluster_id, Job.is_canonical)
                .where(Job.id.in_(ids))
            )
        ).all()
        by_country: dict[str, set] = {}
        for country, cluster_id, _canon in rows:
            by_country.setdefault(country, set()).add(cluster_id)
        # Split into conflict-free clusters: US members share one
        # cluster, BR members another, none unclustered.
        assert len(by_country["US"]) == 1 and None not in by_country["US"]
        assert len(by_country["BR"]) == 1 and None not in by_country["BR"]
        assert by_country["US"] != by_country["BR"]
        canonicals = [r for r in rows if r.is_canonical]
        assert len(canonicals) == 2


# ---------------------------------------------------------------------------
# (d) Partitioned progress on a 25k diverse pool under new admission
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_partitioned_progresses_25k_new_admission(db_session_commit) -> None:
    session = db_session_commit
    source, run = await _source_run(session, "t-big53")
    pool_source, _pool_run = await _source_run(session, "t-big53-pool")
    await session.commit()
    factory = _factory(session)
    roles = ["Engineer", "Designer", "Analyst", "Manager", "Scientist",
             "Architect", "Recruiter", "Writer", "Lawyer", "Nurse",
             "Teacher", "Accountant", "Consultant", "Operator", "Planner"]
    specs = [
        {"title": f"{roles[i % 15]} Specialist {i % 977} Track {i}", "country": "US",
         "source_id": pool_source.id}
        for i in range(25000)
    ]
    async with factory() as s:
        async with s.begin():
            await _bulk_jobs(s, source, specs)
    async with factory() as s:
        async with s.begin():
            gen = await create_generation(s, source=source, run=run, claim_token=None)
            gen_id = gen.id
            await stage_postings(
                s, generation=gen,
                postings=[_posting(i, specs[i]["title"]) for i in range(20)],
                source=source, next_cursor=None, pagination_complete=True,
                total_expected=20,
            )
    result = await persist_next_segment(
        factory, generation_id=gen_id, claim_token=None, deadline=None,
        partitioned_dedup=True,
    )
    assert result.state in ("persisted", "finalized")
    assert result.n_pool >= 25000
    assert result.n_eff < result.n_pool
    assert 0 < result.reserve_s <= 12.0
    assert result.duration_s < 15.0
    # B53 instrumentation surfaced on the result; actual fetched
    # rows stay within the frontier estimate plus segment slack.
    stats = result.dedup_stats
    for key in (
        "fetched_rows", "fetch_rounds", "round_trips", "fetch_s",
        "partition_s", "nodes", "max_component_nodes", "pairs_scored",
        "sigs", "node_cap",
    ):
        assert key in stats, key
    assert stats["fetched_rows"] <= result.n_eff + result.segment_size
    assert stats["max_component_nodes"] <= stats["node_cap"]
    assert stats["round_trips"] >= stats["fetch_rounds"] >= 1
    async with factory() as s:
        status = await generation_status(s, gen_id)
        assert status is not None and status["blocked"] is False
