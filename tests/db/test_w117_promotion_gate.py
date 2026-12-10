"""W1-W17 promotion gate (JI-PROMPT-2026-12-08-02 Phase 2, W5).

D2 measured P1 promotion surfacing +509 visible jobs at 125K; U-10b accepts
that result-set change gated on the W1-W17 search validators passing on a
frozen candidate whose corpus exercises promotion. This module is that gate
at disposable-corpus scale: it builds a representative corpus at revision
0025 (benchmark source contract, so the real ``run_benchmark`` validators
apply verbatim), runs every W1-W17 workload through the public HTTP routes
before eviction, evicts closed canonicals past the horizon with
``evict_closed_jobs`` (promotion surfaces the live members), then re-runs
every workload and applies its validator plus promotion-specific assertions
(member visible exactly once, visible delta == promotion count, evicted
canonical gone, unapproved source never visible, invalid-URL candidates
never returned, pagination terminates exactly at exhaustion).

Latency acceptance (CAPACITY_AND_PERFORMANCE section 7.4, p95 < 300 ms at
scale) is NOT measured here; that remains the section 7 benchmark under its
own approval. This gate covers the correctness/visibility validators only.

Real commits throughout (async_sessionmaker on db_engine) so the search
session on its own connection sees the corpus, exactly as in production.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from json import dumps as _json
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from scripts.benchmark.benchmark_app import create_benchmark_app
from scripts.benchmark.config import (
    GREENHOUSE_BENCHMARK_SOURCES,
    LEVERCO_BENCHMARK_SOURCE,
    BenchmarkSource,
)
from scripts.benchmark.run_benchmark import ALL_WORKLOADS, WorkloadSpec
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from jobindex.db import Job, JobCluster, JobOccurrence, Source
from jobindex.db.enums import (
    ClosureEvidence,
    EmploymentType,
    JobStatus,
    RemoteStatus,
    SalaryPeriod,
    SourceHealth,
    TenantStatus,
    TransportClass,
)
from jobindex.db.retention import evict_closed_jobs, invariant_sweep
from jobindex.settings import get_search_settings

pytestmark = pytest.mark.db

NOW = datetime(2026, 6, 1, tzinfo=UTC)
G1: BenchmarkSource = GREENHOUSE_BENCHMARK_SOURCES[0]
G2: BenchmarkSource = GREENHOUSE_BENCHMARK_SOURCES[1]
L1: BenchmarkSource = LEVERCO_BENCHMARK_SOURCE
# Unapproved control source: a benchmark-shaped key that is NOT in
# BENCHMARK_SOURCE_KEYS, so the benchmark app's policy denies it.
UNAPPROVED = BenchmarkSource(
    "greenhouse", "benchmark-secret", "Benchmark Secret",
    "boards.greenhouse.io", "/benchmark-secret/jobs/", "boards.greenhouse.io",
)
SOURCES = (G1, G2, L1, UNAPPROVED)
BULK_COUNT = 55


def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _no_sleep(_seconds: float) -> None:
    return None


class _Settings:
    def require_search_cursor_secret(self) -> str:
        return "test-secret"

    def require_search_database_url(self) -> str:
        return os.environ.get(
            "JOBINDEX_SEARCH_DATABASE_URL",
            "postgresql+asyncpg://search_reader@127.0.0.1:55432/jobindex_test_disposable",
        )


def _client() -> AsyncClient:
    app = create_benchmark_app()
    app.dependency_overrides[get_search_settings] = lambda: _Settings()
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _cleanup(factory: async_sessionmaker[AsyncSession]) -> None:
    """Remove every row this module may have seeded (crash-safe, by key)."""
    async with factory() as session:
        for src in SOURCES:
            sid = (
                await session.execute(
                    text(
                        "SELECT id FROM source WHERE platform_key = :pk "
                        "AND tenant_key = :tk"
                    ),
                    {"pk": src.platform_key, "tk": src.tenant_key},
                )
            ).scalar_one_or_none()
            if sid is None:
                continue
            for stmt in (
                "DELETE FROM serverless_task_queue WHERE source_id = :sid",
                "DELETE FROM job_tombstone WHERE origin_source_id = :sid",
                "DELETE FROM change_event WHERE job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job_occurrence WHERE source_id = :sid "
                "OR job_id IN (SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM fetch_run WHERE source_id = :sid",
                "UPDATE job SET merged_into_job_id = NULL WHERE origin_source_id = :sid",
                "UPDATE job SET cluster_id = NULL WHERE origin_source_id = :sid",
                "DELETE FROM job_cluster WHERE canonical_job_id IN "
                "(SELECT id FROM job WHERE origin_source_id = :sid)",
                "DELETE FROM job WHERE origin_source_id = :sid",
                "DELETE FROM source WHERE id = :sid",
            ):
                await session.execute(text(stmt), {"sid": sid})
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


async def _seed_source(session: AsyncSession, src: BenchmarkSource) -> UUID:
    await session.execute(
        text(
            "INSERT INTO platform (key, display_name, family, class, wave, "
            "transport, auth_kind, coverage_state, coverage_reason, notes) "
            "VALUES (:key, :name, 'ats', 'C1', 'S3', 'api_json', 'none', "
            "'outstanding', 'test', 'test') ON CONFLICT (key) DO NOTHING"
        ),
        {"key": src.platform_key, "name": src.display_name},
    )
    source_id = uuid4()
    session.add(
        Source(
            id=source_id,
            platform_key=src.platform_key,
            tenant_key=src.tenant_key,
            display_name=src.display_name,
            entry_url=src.entry_url,
            transport_class=TransportClass.API_JSON,
            connector=src.platform_key,
            tenant_status=TenantStatus.VALIDATED,
            health=SourceHealth.HEALTHY,
        )
    )
    await session.flush()
    # Record-backed publication approval (F M-F1): the benchmark
    # app loads policy from publication_effective_policy, so
    # approved benchmark sources need an approve record (the
    # unapproved control deliberately gets none).
    from scripts.benchmark.config import APPROVED_BENCHMARK_SOURCES

    if src in APPROVED_BENCHMARK_SOURCES:
        await session.execute(
            text(
                "INSERT INTO publication_approval_record ("
                "platform_key, tenant_key, source_key, decision, "
                "decided_by, evidence_ref, rationale) "
                "SELECT :pk, :tk, :sk, 'approve', 'w117-gate', "
                "'w117-promotion-gate', 'benchmark approved source' "
                "WHERE NOT EXISTS (SELECT 1 FROM publication_approval_record "
                "WHERE source_key = :sk)"
            ),
            {"pk": src.platform_key, "tk": src.tenant_key, "sk": src.source_key},
        )
        await session.flush()
    return source_id


def _job(
    source_id: UUID,
    ext: str,
    *,
    title: str,
    company: str = "Acme Corp",
    company_normalized: str = "acme corp",
    city: str = "Berlin",
    posted_days_ago: int = 10,
    status: JobStatus = JobStatus.OPEN,
    closure_days_ago: int | None = None,
    salary_min: str = "75000.00",
    salary_is_estimated: bool = False,
    remote: RemoteStatus = RemoteStatus.HYBRID,
) -> Job:
    job = Job(
        id=uuid4(),
        origin_source_id=source_id,
        origin_external_id=ext,
        title=title,
        company=company,
        company_normalized=company_normalized,
        city_raw=city,
        region_raw=city,
        country_code="DE",
        location_raw=f"{city}, Germany",
        remote_status=remote,
        employment_type=EmploymentType.FULL_TIME,
        salary_min=Decimal(salary_min),
        salary_max=Decimal(salary_min) + Decimal("20000.00"),
        salary_currency="USD",
        salary_period=SalaryPeriod.YEAR,
        salary_is_estimated=salary_is_estimated,
        posted_at=NOW - timedelta(days=posted_days_ago),
        status=status,
        is_canonical=True,
        content_hash=sha256(_json({"ext": ext, "sid": str(source_id)}).encode()).digest(),
    )
    job.first_seen_at = NOW - timedelta(days=posted_days_ago + 30)
    if status is JobStatus.CLOSED:
        job.closure_evidence_kind = ClosureEvidence.ABSENT_FROM_FULL_LISTING
        job.closure_evidence_at = NOW - timedelta(days=closure_days_ago or 120)
    return job


def _occ(job: Job, src: BenchmarkSource, source_id: UUID, *, is_live: bool,
         valid_url: bool = True, ext_suffix: str = "") -> JobOccurrence:
    ext = f"{job.origin_external_id}{ext_suffix}"
    apply_url = src.apply_url(ext) if valid_url else f"https://{src.apply_host}/company"
    return JobOccurrence(
        id=uuid4(),
        job_id=job.id,
        source_id=source_id,
        external_id=ext,
        source_url=src.source_url(valid_url, ext),
        apply_urls=[apply_url],
        title_as_posted=job.title,
        location_as_posted=job.location_raw,
        first_seen_at=NOW - timedelta(days=40),
        last_seen_at=NOW - timedelta(days=1),
        is_live=is_live,
    )


async def _seed_cluster(
    session: AsyncSession, canonical: Job, members: list[Job]
) -> JobCluster:
    canonical.is_canonical = True
    session.add(canonical)
    await session.flush()
    cluster = JobCluster(id=uuid4(), canonical_job_id=canonical.id, dedup_version="w5")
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


async def _build_corpus(factory: async_sessionmaker[AsyncSession]) -> dict[str, Any]:
    """Seed the gate corpus; returns the id registry used by assertions."""
    ids: dict[str, Any] = {"members": {}, "canonicals": {}, "controls": {}}
    async with factory() as session:
        sids = {src.source_key: await _seed_source(session, src) for src in SOURCES}
        ids["source_ids"] = sids
        g1, g2, l1, un = (sids[s.source_key] for s in SOURCES)

        # Baseline bulk: pagination depth + broad-filter positives.
        for i in range(BULK_COUNT):
            job = _job(g1, f"bulk-{i:03d}", title=f"Software Engineer {i:03d}",
                       posted_days_ago=5 + (i % 20))
            session.add(job)
            await session.flush()
            session.add(_occ(job, G1, g1, is_live=True))
        # Selective-keyword positives.
        for i in range(3):
            job = _job(g1, f"niche-{i}", title="Niche Role 001", posted_days_ago=6 + i)
            session.add(job)
            await session.flush()
            session.add(_occ(job, G1, g1, is_live=True))
        # Controls: unrelated company, other city, estimated/low salary,
        # non-hybrid remote, lever-only platform.
        controls = [
            ("globex", _job(g1, "globex-0", title="Software Engineer",
                            company="Globex Corporation",
                            company_normalized="globex corporation"), G1, g1),
            ("munich", _job(g1, "munich-0", title="Software Engineer",
                            city="Munich"), G1, g1),
            ("estimated", _job(g1, "est-0", title="Software Engineer",
                               salary_min="90000.00", salary_is_estimated=True), G1, g1),
            ("low_salary", _job(g1, "low-0", title="Software Engineer",
                                salary_min="50000.00"), G1, g1),
            ("remote_ctl", _job(g1, "rem-0", title="Software Engineer",
                                remote=RemoteStatus.REMOTE), G1, g1),
            ("lever_only", _job(l1, "lev-0", title="Software Engineer"), L1, l1),
            ("g2_job", _job(g2, "g2-0", title="Software Engineer"), G2, g2),
        ]
        for name, job, src, sid in controls:
            session.add(job)
            await session.flush()
            session.add(_occ(job, src, sid, is_live=True))
            ids["controls"][name] = job.id
        # Invalid-URL candidates: newest control + interspersed rejects.
        invalid = _job(g1, "invalid-0", title="Software Engineer",
                       company="Invalid Url Corp",
                       company_normalized="invalid url corp", posted_days_ago=1)
        session.add(invalid)
        await session.flush()
        session.add(_occ(invalid, G1, g1, is_live=True, valid_url=False))
        ids["controls"]["invalid_url"] = invalid.id
        for i in range(4):
            job = _job(g1, f"invalid-{i + 1}", title="Software Engineer",
                       posted_days_ago=3 + i * 4)
            session.add(job)
            await session.flush()
            session.add(_occ(job, G1, g1, is_live=True, valid_url=False))
            ids["controls"][f"invalid_url_{i + 1}"] = job.id
        # Unapproved-source job: must never be visible.
        hidden = _job(un, "secret-0", title="Software Engineer")
        session.add(hidden)
        await session.flush()
        session.add(_occ(hidden, UNAPPROVED, un, is_live=True))
        ids["controls"]["unapproved"] = hidden.id

        # Promotion clusters: closed canonical (120d, past 90d approved
        # horizon) hides a live open member until P1 eviction promotes it.
        promo_specs = [
            ("pa", "Senior Software Engineer", "80000.00", False),
            ("pb", "Niche Role 001 Engineer", "82000.00", False),
            ("pc", "Platform Engineer", "85000.00", True),
        ]
        for name, title, salary, multi in promo_specs:
            canonical = _job(g1, f"{name}-canon", title=title,
                             status=JobStatus.CLOSED, closure_days_ago=120,
                             posted_days_ago=200)
            member = _job(g1, f"{name}-member", title=title, salary_min=salary,
                          posted_days_ago=2)
            await _seed_cluster(session, canonical, [member])
            session.add(_occ(canonical, G1, g1, is_live=False))
            session.add(_occ(member, G1, g1, is_live=True))
            if multi:
                session.add(_occ(member, L1, l1, is_live=True, ext_suffix="-lev"))
            ids["canonicals"][name] = canonical.id
            ids["members"][name] = member.id
        # Fully-evicted cluster: both closed past horizon -> cluster deleted.
        fc = _job(g1, "full-canon", title="Software Engineer",
                  status=JobStatus.CLOSED, closure_days_ago=120, posted_days_ago=200)
        fm = _job(g1, "full-member", title="Software Engineer",
                  status=JobStatus.CLOSED, closure_days_ago=120, posted_days_ago=190)
        await _seed_cluster(session, fc, [fm])
        session.add(_occ(fc, G1, g1, is_live=False))
        session.add(_occ(fm, G1, g1, is_live=False))
        ids["canonicals"]["full"] = fc.id
        ids["controls"]["full_member"] = fm.id
        # Closed-recent canonical (5d): inside horizon, survives eviction,
        # cluster stays hidden before and after.
        rc = _job(g1, "recent-canon", title="Software Engineer",
                  status=JobStatus.CLOSED, closure_days_ago=5, posted_days_ago=60)
        rm = _job(g1, "recent-member", title="Software Engineer", posted_days_ago=3)
        await _seed_cluster(session, rc, [rm])
        session.add(_occ(rc, G1, g1, is_live=False))
        session.add(_occ(rm, G1, g1, is_live=True))
        ids["canonicals"]["recent"] = rc.id
        ids["controls"]["recent_member"] = rm.id
        await session.commit()
    # Visible baseline: bulk + niche + 7 controls (invalid/unapproved/closed
    # clusters contribute 0). Members add exactly 3 after promotion.
    ids["visible_baseline"] = BULK_COUNT + 3 + 7
    ids["visible_after"] = ids["visible_baseline"] + 3
    return ids


def _spec(name: str) -> WorkloadSpec:
    return next(s for s in ALL_WORKLOADS if s.name == name)


async def _get(client: AsyncClient, spec: WorkloadSpec,
               params: dict[str, str] | None = None) -> dict[str, Any]:
    resp = await client.get(f"/v1{spec.endpoint}", params=params or spec.build_params(0))
    assert resp.status_code == 200, f"{spec.name}: HTTP {resp.status_code} {resp.text[:200]}"
    return resp.json()


async def _walk_jobs(client: AsyncClient, spec: WorkloadSpec,
                     params: dict[str, str]) -> list[dict[str, Any]]:
    """Walk a cursor chain to exhaustion, validating every page."""
    seen: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(100):
        page_params = dict(params)
        if cursor:
            page_params["cursor"] = cursor
        body = await _get(client, spec, page_params)
        assert spec.validate is not None and spec.validate(body), (
            f"{spec.name}: validator failed on page {len(seen)}"
        )
        seen.extend(body["jobs"])
        cursor = body.get("next_cursor")
        if not cursor:
            return seen
    raise AssertionError(f"{spec.name}: cursor chain did not terminate in 100 pages")


def _ids(jobs: list[dict[str, Any]]) -> list[str]:
    return [str(j["id"]) for j in jobs]


async def test_w117_promotion_gate(db_engine) -> None:
    factory = _factory(db_engine)
    await _cleanup(factory)
    try:
        ids = await _build_corpus(factory)
        members = {k: str(v) for k, v in ids["members"].items()}
        controls = {k: str(v) for k, v in ids["controls"].items()}
        never_visible = {
            controls["invalid_url"], controls["unapproved"],
            controls["recent_member"], controls["full_member"],
            *(controls[f"invalid_url_{i}"] for i in range(1, 5)),
            *(str(v) for v in ids["canonicals"].values()),
        }
        async with _client() as client:
            w1 = _spec("1_unfiltered_newest_jobs")
            # --- Pre-eviction baseline: members hidden, validators hold. ---
            pre = await _walk_jobs(client, w1, {"sort": "newest", "limit": "20"})
            pre_ids = _ids(pre)
            assert len(pre_ids) == ids["visible_baseline"]
            assert len(set(pre_ids)) == len(pre_ids), "W12: duplicate ids pre-eviction"
            assert not (set(members.values()) & set(pre_ids)), "members visible pre-eviction"
            assert not (never_visible & set(pre_ids))

            # --- P1 eviction: 5 evictions, 3 promotions. ---
            sids = ids["source_ids"]
            report = await evict_closed_jobs(
                factory, now=NOW,
                approved_source_ids=[sids[G1.source_key], sids[G2.source_key],
                                     sids[L1.source_key]],
                sleep=_no_sleep,
            )
            assert report.totals["evicted"] == 5, report.totals
            assert report.totals["promotions"] == 3, report.totals

            # --- W1 newest + W12 deep pagination (limit 20 and limit 5). ---
            post = await _walk_jobs(client, w1, {"sort": "newest", "limit": "20"})
            post_ids = _ids(post)
            assert len(post_ids) == ids["visible_after"]
            assert len(set(post_ids)) == len(post_ids), "W12: duplicate ids post-eviction"
            for name, mid in members.items():
                assert post_ids.count(mid) == 1, f"{name} member count != 1"
            assert not (never_visible & set(post_ids))
            assert set(pre_ids) < set(post_ids), "promotion must only add visibility"
            assert len(post_ids) - len(pre_ids) == 3
            deep = await _walk_jobs(client, _spec("12_deep_keyset_pagination"),
                                    {"sort": "newest", "limit": "5"})
            assert _ids(deep) == post_ids, "W12: limit-5 chain diverges from limit-20"

            # --- W2 broad keyword / W3 selective / W4 relevance. ---
            broad = await _walk_jobs(client, _spec("2_broad_keyword_search"),
                                     {"q": "engineer", "sort": "newest", "limit": "20"})
            assert set(members.values()) <= set(_ids(broad))
            selective = await _walk_jobs(client, _spec("3_selective_keyword_search"),
                                         {"q": "Niche Role 001", "sort": "newest",
                                          "limit": "20"})
            sel_ids = _ids(selective)
            assert members["pb"] in sel_ids and members["pa"] not in sel_ids
            relevance = await _walk_jobs(client, _spec("4_relevance_ordering"),
                                         {"q": "engineer", "sort": "relevance",
                                          "limit": "20"})
            rel_ids = _ids(relevance)
            assert len(set(rel_ids)) == len(rel_ids), "W4: duplicate ids in relevance walk"
            assert set(members.values()) <= set(rel_ids)

            # --- W5 exact company / W6 trigram fallback. ---
            exact = await _walk_jobs(client, _spec("5_exact_company_search"),
                                     {"company": "acme corp", "sort": "newest",
                                      "limit": "20"})
            assert set(members.values()) <= set(_ids(exact))
            assert controls["globex"] not in _ids(exact)
            fuzzy_body = await _get(client, _spec("6_trigram_company_fallback"))
            assert _spec("6_trigram_company_fallback").validate(fuzzy_body)  # type: ignore[misc]
            fuzzy = await _walk_jobs(client, _spec("6_trigram_company_fallback"),
                                     {"company": "acme cor", "sort": "newest",
                                      "limit": "20"})
            assert members["pa"] in _ids(fuzzy)
            assert controls["globex"] not in _ids(fuzzy)

            # --- W7 location / W8 platform / W9 remote+employment. ---
            berlin = await _walk_jobs(client, _spec("7_location_filtering"),
                                      {"location": "Berlin", "sort": "newest",
                                       "limit": "20"})
            assert set(members.values()) <= set(_ids(berlin))
            assert controls["munich"] not in _ids(berlin)
            platform = await _walk_jobs(client, _spec("8_platform_filtering"),
                                        {"platform": "greenhouse", "sort": "newest",
                                         "limit": "20"})
            assert members["pc"] in _ids(platform)
            assert controls["lever_only"] not in _ids(platform)
            remote = await _walk_jobs(client, _spec("9_remote_employment_type_filtering"),
                                      {"remote": "hybrid",
                                       "employment_type": "full_time",
                                       "sort": "newest", "limit": "20"})
            assert set(members.values()) <= set(_ids(remote))
            assert controls["remote_ctl"] not in _ids(remote)

            # --- W10 salary / W11 combined. ---
            salary = await _walk_jobs(client, _spec("10_salary_filtering"),
                                      {"salary_min": "70000.00", "salary_currency": "USD",
                                       "salary_period": "year", "sort": "newest",
                                       "limit": "20"})
            assert set(members.values()) <= set(_ids(salary))
            assert controls["estimated"] not in _ids(salary)
            assert controls["low_salary"] not in _ids(salary)
            combined = await _walk_jobs(client, _spec("11_combined_filters"),
                                        {"q": "engineer", "location": "Berlin",
                                         "remote": "hybrid",
                                         "employment_type": "full_time",
                                         "salary_min": "70000.00",
                                         "salary_currency": "USD",
                                         "salary_period": "year",
                                         "sort": "newest", "limit": "20"})
            assert set(members.values()) <= set(_ids(combined))
            for excluded in ("munich", "estimated", "low_salary", "remote_ctl"):
                assert controls[excluded] not in _ids(combined)

            # --- W13 pagination across rejected-URL candidates. ---
            rejected = await _walk_jobs(
                client, _spec("13_pagination_across_rejected_url_candidates"),
                {"sort": "newest", "limit": "7"})
            assert _ids(rejected) == post_ids, "W13: chain must reach true exhaustion"
            assert not (never_visible & set(_ids(rejected)))

            # --- W14 multi-source detail; evicted canonical is gone. ---
            detail_spec = _spec("14_job_detail_multiple_source_occurrences")
            resp = await client.get(f"/v1/jobs/{members['pc']}")
            assert resp.status_code == 200
            assert detail_spec.validate(resp.json())  # type: ignore[misc]
            resp = await client.get(f"/v1/jobs/{ids['canonicals']['pa']}")
            assert resp.status_code == 404, "evicted canonical must not resolve"

            # --- W15 source directory pagination (limit 1 -> 2 pages). ---
            src_spec = _spec("15_approved_source_directory_pagination")
            keys: list[str] = []
            cursor = None
            for _ in range(10):
                params = {"platform": "greenhouse", "limit": "1"}
                if cursor:
                    params["cursor"] = cursor
                body = await _get(client, src_spec, params)
                assert src_spec.validate(body)  # type: ignore[misc]
                keys.extend(s["key"] for s in body["sources"])
                cursor = body.get("next_cursor")
                if not cursor:
                    break
            assert len(keys) == len(set(keys)), "W15: duplicate source keys"
            assert G1.source_key in keys and G2.source_key in keys
            assert UNAPPROVED.source_key not in keys

            # --- W16 coverage / W17 zero results. ---
            cov_spec = _spec("16_coverage_endpoint")
            assert cov_spec.validate(await _get(client, cov_spec))  # type: ignore[misc]
            zero_spec = _spec("17_valid_search_zero_matching_results")
            assert zero_spec.validate(await _get(client, zero_spec))  # type: ignore[misc]
            contradictory = await _get(
                client, zero_spec,
                {"q": "engineer", "company": "acme corp", "location": "Munich",
                 "salary_min": "999999.00", "salary_currency": "USD",
                 "salary_period": "year", "sort": "newest", "limit": "20"})
            assert contradictory["jobs"] == [] and contradictory["total_returned"] == 0

        async with factory() as session:
            sweep = await invariant_sweep(session)
            for defect in ("clusters_without_canonical", "multi_canonical_clusters",
                           "dangling_merged_into", "orphan_occurrences"):
                assert sweep[defect] == 0, sweep
            # visible_core ignores publication/URL eligibility: the 5
            # invalid-URL jobs + 1 unapproved-source job sit on top of the
            # publicly visible set.
            assert sweep["visible_core"] == ids["visible_after"] + 6, sweep
    finally:
        await _cleanup(factory)


async def test_w117_no_promotion_result_set_invariance(db_engine) -> None:
    """Eviction with zero evictable jobs must not change any W result set."""
    factory = _factory(db_engine)
    await _cleanup(factory)
    try:
        async with factory() as session:
            g1 = await _seed_source(session, G1)
            for i in range(12):
                job = _job(g1, f"inv-{i:02d}", title=f"Software Engineer {i:02d}",
                           posted_days_ago=4 + i)
                session.add(job)
                await session.flush()
                session.add(_occ(job, G1, g1, is_live=True))
            recent = _job(g1, "inv-recent", title="Software Engineer",
                          status=JobStatus.CLOSED, closure_days_ago=5,
                          posted_days_ago=60)
            member = _job(g1, "inv-member", title="Software Engineer",
                          posted_days_ago=3)
            await _seed_cluster(session, recent, [member])
            session.add(_occ(recent, G1, g1, is_live=False))
            session.add(_occ(member, G1, g1, is_live=True))
            await session.commit()
        async with _client() as client:
            w1 = _spec("1_unfiltered_newest_jobs")
            before = _ids(await _walk_jobs(client, w1, {"sort": "newest", "limit": "5"}))
            assert len(before) == 12
            report = await evict_closed_jobs(
                factory, now=NOW, approved_source_ids=[g1], sleep=_no_sleep
            )
            assert report.totals["evicted"] == 0 and report.totals["promotions"] == 0
            after = _ids(await _walk_jobs(client, w1, {"sort": "newest", "limit": "5"}))
            assert after == before, "W1 result set changed without any eviction"
            broad_before = _ids(await _walk_jobs(
                client, _spec("2_broad_keyword_search"),
                {"q": "engineer", "sort": "newest", "limit": "5"}))
            assert broad_before == before
    finally:
        await _cleanup(factory)
