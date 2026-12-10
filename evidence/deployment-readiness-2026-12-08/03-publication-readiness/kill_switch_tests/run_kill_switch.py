"""Kill-switch verification (Track F, Workstream D, JI-PROMPT-2026-12-08-04).

Disposable-DB only. Exercises the publication kill-switch end to end:
record approve -> visible (search / detail / sources / HTTP) -> record
revoke -> invisible everywhere, across cursors, caches/snapshots,
concurrent extraction, and republication guards.

Identity held constant: one disposable DB (jobindex_test_disposable on
127.0.0.1:55433), source keys kstest-alpha / kstest-beta, one HTTP
client, search reads via the least-privilege search_reader role.
Policy is loaded from publication_approval_record on the operational
session (search_reader cannot read the record table — asserted).

Writes results.json next to this script. Exit code 0 always; verdicts
live in the JSON (a failed row is a defect report, not a crash).
"""

from __future__ import annotations

import asyncio
import json
import os
import traceback
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps as _json
from pathlib import Path
from uuid import UUID, uuid4

os.environ.setdefault(
    "JOBINDEX_DATABASE_URL",
    "postgresql+asyncpg://postgres@127.0.0.1:55433/jobindex_test_disposable",
)
os.environ.setdefault(
    "JOBINDEX_SEARCH_DATABASE_URL",
    "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55433/jobindex_test_disposable",
)
os.environ.setdefault("JOBINDEX_SEARCH_CURSOR_SECRET", "killswitch-test-secret")
os.environ.setdefault("JOBINDEX_SEARCH_LIMITER_MODE", "local")

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.exc import DBAPIError, IntegrityError  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.db.enums import (  # noqa: E402
    EmploymentType,
    JobStatus,
    RemoteStatus,
    SalaryPeriod,
    SourceHealth,
    TenantStatus,
    TransportClass,
)
from jobindex.db.models import (  # noqa: E402
    FetchRun,
    Job,
    JobOccurrence,
    Platform,
    PublicationApprovalRecord,
    Source,
)
from jobindex.db.publication_policy import default_policy  # noqa: E402
from jobindex.db.publication_recording import (  # noqa: E402
    PublicationDecision,
    load_publication_policy,
    record_publication_decision,
)
from jobindex.db.search import (  # noqa: E402
    get_canonical_job,
    list_approved_sources,
    resolve_approved_source_ids,
    search_canonical_jobs,
    source_key_for,
)
from jobindex.db.search_session import (  # noqa: E402
    create_test_search_engine,
    create_test_search_session_factory,
)
from jobindex.db.url_security import SOURCE_URL_POLICIES, SourceUrlPolicy  # noqa: E402

HERE = Path(__file__).resolve().parent
PLATFORM = "kstest"
HOST = "jobs.kstest.example"
T0 = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)

URL_POLICY = SourceUrlPolicy(
    approved_hosts=frozenset({HOST}),
    board_hosts=frozenset({HOST}),
    require_https=True,
    allow_userinfo=False,
)
URL_POLICIES = {
    source_key_for(PLATFORM, "alpha"): URL_POLICY,
    source_key_for(PLATFORM, "beta"): URL_POLICY,
    source_key_for(PLATFORM, "synthetic-validation"): URL_POLICY,
}
SOURCE_URL_POLICIES.update(URL_POLICIES)

op_engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
OpSession = async_sessionmaker(op_engine, expire_on_commit=False)
search_engine = create_test_search_engine()
SearchSession = create_test_search_session_factory(search_engine)

RESULTS: dict = {"rows": {}, "checks": []}


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return bool(ok)


async def op_session():
    return OpSession()


async def record(tenant: str, decision: PublicationDecision, *, decided_at: datetime,
                 platform: str = PLATFORM) -> None:
    async with OpSession() as s:
        await record_publication_decision(
            s,
            platform_key=platform,
            tenant_key=tenant,
            decision=decision,
            decided_by="killswitch-test-operator",
            evidence_ref="03-publication-readiness/kill_switch_tests",
            rationale="disposable kill-switch verification (synthetic)",
            decided_at=decided_at,
        )
        await s.commit()


async def load_policy():
    async with OpSession() as s:
        return await load_publication_policy(s)


async def search_ids(policy) -> tuple[list[UUID], dict]:
    async with SearchSession() as s:
        result = await search_canonical_jobs(
            s, policy=policy, limit=50, url_policies=URL_POLICIES
        )
        ids = [j.id for j in result.jobs]
        return ids, {"total_returned": result.total_returned,
                     "next_cursor": result.next_cursor_payload is not None}


async def detail(policy, job_id: UUID):
    async with SearchSession() as s:
        return await get_canonical_job(s, policy=policy, job_id=job_id)


async def sources_list(policy) -> list[str]:
    async with SearchSession() as s:
        rows, _ = await list_approved_sources(
            s, policy=policy, limit=50, url_policies=URL_POLICIES)
        return [r.source_key for r in rows]


def _job(job_id, source_id, title, posted_at, ext):
    return Job(
        id=job_id,
        origin_source_id=source_id,
        origin_external_id=ext,
        title=title,
        company="Killswitch Co",
        company_normalized="killswitch co",
        city_raw="Berlin",
        region_raw="Berlin",
        country_code="DE",
        location_raw="Berlin, Germany",
        remote_status=RemoteStatus.HYBRID,
        employment_type=EmploymentType.FULL_TIME,
        salary_min=None,
        salary_max=None,
        salary_currency=None,
        salary_period=SalaryPeriod.YEAR,
        salary_is_estimated=False,
        posted_at=posted_at,
        status=JobStatus.OPEN,
        is_canonical=True,
        content_hash=sha256(_json({"j": str(job_id)}).encode()).digest(),
    )


def _occ(occ_id, job_id, source_id, tenant, ext, seen_at):
    url = f"https://{HOST}/{tenant}/jobs/{ext}"
    return JobOccurrence(
        id=occ_id,
        job_id=job_id,
        source_id=source_id,
        external_id=ext,
        source_url=url,
        apply_urls=[url],
        title_as_posted="Killswitch Role",
        location_as_posted="Berlin, Germany",
        first_seen_at=seen_at,
        last_seen_at=seen_at,
        is_live=True,
    )


async def seed() -> dict:
    ids = {
        "alpha_source": uuid4(), "beta_source": uuid4(),
        "a1": uuid4(), "a2": uuid4(), "a3": uuid4(),
        "b1": uuid4(), "b2": uuid4(),
    }
    async with OpSession() as s:
        s.add(Platform(
            key=PLATFORM, display_name="Killswitch Test ATS", family="ats",
            platform_class="C1", wave="S3", transport=TransportClass.API_JSON,
            auth_kind="none", coverage_state="outstanding",
            coverage_reason="synthetic kill-switch test", notes="test",
        ))
        await s.flush()
        for tenant, sid in (("alpha", ids["alpha_source"]), ("beta", ids["beta_source"])):
            s.add(Source(
                id=sid, platform_key=PLATFORM, tenant_key=tenant,
                display_name=f"Killswitch {tenant}",
                entry_url=f"https://{HOST}/{tenant}",
                transport_class=TransportClass.API_JSON, connector=PLATFORM,
                tenant_status=TenantStatus.VALIDATED, health=SourceHealth.HEALTHY,
                enabled=True,
            ))
        await s.flush()
        base = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
        a_jobs = [("a1", 2, "ext-a1"), ("a2", 1, "ext-a2"), ("a3", 0, "ext-a3")]
        b_jobs = [("b1", -2, "ext-b1"), ("b2", -3, "ext-b2")]
        for name, off, ext in a_jobs:
            s.add(_job(ids[name], ids["alpha_source"], f"Alpha Engineer {name}",
                       base + timedelta(days=off), ext))
            s.add(_occ(uuid4(), ids[name], ids["alpha_source"], "alpha", ext,
                       base + timedelta(days=off)))
        for name, off, ext in b_jobs:
            s.add(_job(ids[name], ids["beta_source"], f"Beta Engineer {name}",
                       base + timedelta(days=off), ext))
            s.add(_occ(uuid4(), ids[name], ids["beta_source"], "beta", ext,
                       base + timedelta(days=off)))
        await s.commit()
    return ids


async def main() -> None:
    # ---- Phase 0: environment proof -------------------------------------
    async with OpSession() as s:
        pgver = (await s.execute(text("SHOW server_version"))).scalar()
        rev = (await s.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        nplat = (await s.execute(text("SELECT count(*) FROM platform"))).scalar()
        dbname = (await s.execute(text("SELECT current_database()"))).scalar()
    RESULTS["environment"] = {
        "pg_version": pgver, "alembic_revision": rev,
        "platform_count": nplat, "database": dbname,
        "endpoint": "127.0.0.1:55433 (fresh /tmp/trackf-killswitch-pg16 cluster)",
    }
    check("env.pg16", str(pgver).startswith("16."), f"pg={pgver}")
    check("env.revision_0024", rev == "0024_s7_coverage", f"rev={rev}")
    check("env.platforms_78", nplat == 78, f"platforms={nplat}")

    # search_reader must not read publication records (42501)
    denied = False
    try:
        async with SearchSession() as s:
            await s.execute(text("SELECT count(*) FROM publication_approval_record"))
    except DBAPIError as exc:
        denied = "permission denied" in str(exc).lower() or "42501" in str(exc)
    check("env.search_reader_denied_records", denied)

    # default_policy: empty + lru-cached identity
    p_a, p_b = default_policy(), default_policy()
    check("env.default_policy_empty", p_a.approved_keys == frozenset())
    check("env.default_policy_lru_identity", p_a is p_b)

    ids = await seed()
    A = {ids["a1"], ids["a2"], ids["a3"]}
    B = {ids["b1"], ids["b2"]}
    async with OpSession() as s:
        total_jobs = (await s.execute(text("SELECT count(*) FROM job"))).scalar()
    check("seed.population_nonzero", total_jobs == 5, f"jobs={total_jobs}")

    # ---- Phase 1: deny by default ---------------------------------------
    pol0 = await load_policy()
    got, _ = await search_ids(pol0)
    check("deny.search_empty", got == [], f"got={len(got)}")
    check("deny.detail_none", await detail(pol0, ids["a1"]) is None)
    check("deny.sources_empty", await sources_list(pol0) == [])

    # ---- Phase 2: approve both -> visible --------------------------------
    await record("alpha", PublicationDecision.APPROVE, decided_at=T0)
    await record("beta", PublicationDecision.APPROVE, decided_at=T0)
    pol1 = await load_policy()
    got, meta = await search_ids(pol1)
    check("approve.search_all_5", set(got) == A | B, f"got={len(got)} meta={meta}")
    check("approve.detail_a1", await detail(pol1, ids["a1"]) is not None)
    check("approve.detail_b1", await detail(pol1, ids["b1"]) is not None)
    srcs = await sources_list(pol1)
    check("approve.sources_both",
          set(srcs) == {"kstest-alpha", "kstest-beta"}, f"srcs={srcs}")

    # ---- Phase 3: HTTP, current production wiring (no override) ----------
    from httpx import ASGITransport, AsyncClient

    from jobindex.api.app import create_local_search_app
    from jobindex.api.search_routes import default_policy as route_default_policy
    from jobindex.settings import get_search_settings

    class _Settings:
        def require_search_cursor_secret(self) -> str:
            return "killswitch-test-secret"

        def require_search_database_url(self) -> str:
            return os.environ["JOBINDEX_SEARCH_DATABASE_URL"]

    app_b1 = create_local_search_app()
    app_b1.dependency_overrides[get_search_settings] = lambda: _Settings()
    async with AsyncClient(transport=ASGITransport(app=app_b1),
                           base_url="http://test") as client:
        r = await client.get("/v1/jobs")
        RESULTS["http_b1_search_status"] = r.status_code
        RESULTS["http_b1_search_jobs"] = len(r.json().get("jobs", []))
        check("http_b1.approve_record_invisible_without_wiring",
              r.status_code == 200 and r.json().get("jobs") == [],
              f"status={r.status_code} jobs={RESULTS['http_b1_search_jobs']}")
        r = await client.get(f"/v1/jobs/{ids['a1']}")
        RESULTS["http_b1_detail_status"] = r.status_code
        check("http_b1.detail_404_without_wiring", r.status_code == 404,
              f"status={r.status_code}")
        RESULTS["http_cache_control"] = r.headers.get("cache-control")
    app_b1.dependency_overrides.clear()

    # ---- Phase 4: HTTP, record-loaded policy at dependency seam ----------
    async def record_loaded_policy():
        return await load_policy()

    app = create_local_search_app()
    app.dependency_overrides[get_search_settings] = lambda: _Settings()
    app.dependency_overrides[route_default_policy] = record_loaded_policy

    cursor = None
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as client:
        r = await client.get("/v1/jobs?limit=2")
        page1 = [UUID(j["id"]) for j in r.json().get("jobs", [])]
        cursor = r.json().get("next_cursor")
        RESULTS["http_page1"] = [str(x) for x in page1]
        check("http.page1_two_alpha", len(page1) == 2 and set(page1) <= A,
              f"page1={page1}")
        check("http.cursor_present", bool(cursor))
        RESULTS["http_cache_control_search"] = r.headers.get("cache-control")
        r = await client.get(f"/v1/jobs/{ids['a1']}")
        check("http.detail_a1_200", r.status_code == 200, f"status={r.status_code}")

        # ---- Phase 5a: snapshot boundary (in-flight attempt) -------------
        async with SearchSession() as s:
            before = await resolve_approved_source_ids(s, pol1)
            check("snapshot.before_includes_alpha",
                  ids["alpha_source"] in before)
            await record("alpha", PublicationDecision.REVOKE,
                         decided_at=T0 + timedelta(days=1))
            during = await resolve_approved_source_ids(s, pol1)
            check("snapshot.inflight_keeps_alpha", ids["alpha_source"] in during)
            inflight = await search_canonical_jobs(
                s, policy=pol1, limit=50, url_policies=URL_POLICIES)
            check("snapshot.inflight_search_sees_alpha",
                  A <= {j.id for j in inflight.jobs})
            await s.rollback()
        pol2 = await load_policy()
        check("revoke.policy_excludes_alpha",
              not pol2.is_source_approved("kstest-alpha")
              and pol2.is_source_approved("kstest-beta"))

        # stale policy object on a fresh snapshot still authorizes (the
        # window a process-cached policy would leave open)
        stale_ids, _ = await search_ids(pol1)
        check("cache.stale_policy_object_still_authorizes",
              A <= set(stale_ids), f"stale_got={len(stale_ids)}")

        # ---- Phase 5b: post-revoke visibility ----------------------------
        got, _ = await search_ids(pol2)
        check("revoke.search_alpha_zero_beta_intact",
              set(got) == B, f"got={len(got)}")
        check("revoke.detail_a1_none", await detail(pol2, ids["a1"]) is None)
        check("revoke.detail_b1_intact", await detail(pol2, ids["b1"]) is not None)
        srcs = await sources_list(pol2)
        check("revoke.sources_excludes_alpha", srcs == ["kstest-beta"], f"{srcs}")

        r = await client.get("/v1/jobs?limit=50")
        http_ids = {UUID(j["id"]) for j in r.json().get("jobs", [])}
        check("http.after_revoke_alpha_zero",
              http_ids == B and r.status_code == 200,
              f"status={r.status_code} got={len(http_ids)}")
        r = await client.get(f"/v1/jobs/{ids['a1']}")
        RESULTS["http_after_revoke_detail_status"] = r.status_code
        check("http.after_revoke_detail_404", r.status_code == 404,
              f"status={r.status_code}")
        r = await client.get(f"/v1/jobs?limit=2&cursor={cursor}")
        cur_ids = {UUID(j["id"]) for j in r.json().get("jobs", [])} \
            if r.status_code == 200 else set()
        RESULTS["cursor_after_revoke_status"] = r.status_code
        RESULTS["cursor_after_revoke_jobs"] = [str(x) for x in cur_ids]
        check("cursor.after_revoke_no_alpha_no_500",
              r.status_code in (200, 400) and not (cur_ids & A),
              f"status={r.status_code} jobs={len(cur_ids)}")
    app.dependency_overrides.clear()

    # ---- Phase 6: concurrent extraction ----------------------------------
    from dataclasses import replace as dc_replace

    from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
    from jobindex.db.ingestion import ingest_listing
    from jobindex.db.url_policies import register_platform_policy

    register_platform_policy(PLATFORM, URL_POLICY)

    def posting(ext: str, title: str) -> RawPosting:
        return RawPosting(
            external_id=ext, title=title,
            source_url=f"https://{HOST}/alpha/jobs/{ext}",
            apply_urls=(f"https://{HOST}/alpha/jobs/{ext}",),
            description_html="<p>Build things</p>",
            location_raw="Austin, TX, US",
            salary_raw="$120,000 - $150,000 per year",
            posted_at_raw="2026-12-04T10:00:00+00:00",
            company_raw="Killswitch Co",
            employment_type_raw="Full-time", remote_raw=None,
            raw={"id": ext},
        )

    class GatedConnector:
        platform_key = PLATFORM
        transport = TransportClass.API_JSON
        completeness = Completeness.FULL

        def __init__(self, pages, gate: asyncio.Event, reached: asyncio.Event,
                     fail_on=None):
            self.pages = pages
            self.gate = gate
            self.reached = reached
            self.fail_on = fail_on

        async def list_page(self, tenant: Tenant, cursor=None) -> ListingPage:
            if cursor == "c2":
                self.reached.set()
                await self.gate.wait()
                if self.fail_on == "c2":
                    raise RuntimeError("upstream exploded (synthetic)")
            return self.pages[cursor]

        async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
            return dc_replace(posting_, description_html="<p>Detailed</p>")

    await record("alpha", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=2))
    pol3 = await load_policy()
    got, _ = await search_ids(pol3)
    check("extract.reapproved_alpha_visible", A <= set(got), f"got={len(got)}")

    gate, reached = asyncio.Event(), asyncio.Event()
    conn = GatedConnector(
        {None: ListingPage(postings=(posting("ext-a1", "Alpha Engineer a1"),
                                      posting("ext-a9", "Alpha Engineer a9")),
                            next_cursor="c2"),
         "c2": ListingPage(postings=(posting("ext-a10", "Alpha Engineer a10"),),
                           is_last=True)},
        gate, reached,
    )
    async with OpSession() as s:
        alpha_src = await s.get(Source, ids["alpha_source"])

        async def run_ingest():
            result = await ingest_listing(s, source=alpha_src, connector=conn)
            await s.commit()
            return result

        task = asyncio.create_task(run_ingest())
        await asyncio.wait_for(reached.wait(), timeout=30)
        # de-publish mid-run, from an independent connection
        await record("alpha", PublicationDecision.REVOKE,
                     decided_at=T0 + timedelta(days=3))
        gate.set()
        result = await asyncio.wait_for(task, timeout=60)
    RESULTS["extract_midrun"] = {
        "outcome": str(getattr(result, "outcome", None)),
        "complete": getattr(result, "complete", None),
    }
    async with OpSession() as s:
        exts = (await s.execute(
            select(Job.origin_external_id, Job.status).where(
                Job.origin_source_id == ids["alpha_source"]))).all()
        runs = (await s.execute(
            select(FetchRun.outcome).where(
                FetchRun.source_id == ids["alpha_source"]))).scalars().all()
    ext_map = {e: str(st) for e, st in exts}
    RESULTS["extract_midrun"]["jobs_in_db"] = ext_map
    RESULTS["extract_midrun"]["fetch_run_outcomes"] = [str(o) for o in runs]
    check("extract.midrun_new_jobs_persisted",
          "ext-a9" in ext_map and "ext-a10" in ext_map, f"{sorted(ext_map)}")
    pol4 = await load_policy()
    got, _ = await search_ids(pol4)
    alpha_visible = [g for g in got if g in A]
    async with OpSession() as s:
        alpha_job_ids = set((await s.execute(
            select(Job.id).where(
                Job.origin_source_id == ids["alpha_source"]))).scalars().all())
    check("extract.midrun_nothing_alpha_visible",
          not (set(got) & alpha_job_ids) and B <= set(got),
          f"got={len(got)} alpha_in_db={len(alpha_job_ids)}")
    check("extract.midrun_a1_detail_none",
          await detail(pol4, ids["a1"]) is None)

    # incomplete run closes nothing (closure semantics intact)
    await record("alpha", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=4))
    gate2, reached2 = asyncio.Event(), asyncio.Event()
    gate2.set()
    conn2 = GatedConnector(
        {None: ListingPage(postings=(posting("ext-a9", "Alpha Engineer a9"),),
                            next_cursor="c2"),
         "c2": ListingPage(postings=(), is_last=True)},
        gate2, reached2, fail_on="c2",
    )
    async with OpSession() as s:
        alpha_src = await s.get(Source, ids["alpha_source"])
        try:
            await ingest_listing(s, source=alpha_src, connector=conn2)
        except Exception as exc:  # ingestion may record failure instead
            RESULTS["extract_incomplete_exception"] = type(exc).__name__
        await s.commit()
    async with OpSession() as s:
        a1_status = (await s.execute(
            select(Job.status).where(Job.id == ids["a1"]))).scalar()
    check("extract.incomplete_closes_nothing",
          str(a1_status) in ("open", "JobStatus.OPEN"), f"a1_status={a1_status}")
    await record("alpha", PublicationDecision.REVOKE,
                 decided_at=T0 + timedelta(days=5))
    pol5 = await load_policy()
    got, _ = await search_ids(pol5)
    check("extract.after_final_revoke_alpha_zero",
          not (set(got) & alpha_job_ids), f"got={len(got)}")

    # ---- Phase 7: republication guards ------------------------------------
    # backdated approve (decided before the latest revoke) must not reactivate
    await record("alpha", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=4, hours=12))
    pol6 = await load_policy()
    check("repub.backdated_approve_does_not_reactivate",
          not pol6.is_source_approved("kstest-alpha"))
    # duplicate approves, same decided_at -> deterministic approve
    await record("alpha", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=6))
    await record("alpha", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=6))
    pol7 = await load_policy()
    check("repub.duplicate_approve_deterministic",
          pol7.is_source_approved("kstest-alpha"))
    await record("alpha", PublicationDecision.REVOKE,
                 decided_at=T0 + timedelta(days=7))

    # append-only enforcement
    append_only = True
    async with OpSession() as s:
        rec = (await s.execute(
            select(PublicationApprovalRecord).limit(1))).scalar_one()
        try:
            async with s.begin_nested():
                await s.execute(text(
                    "UPDATE publication_approval_record SET decision='approve' "
                    "WHERE id=:id"), {"id": rec.id})
            append_only = False
        except DBAPIError:
            pass
        try:
            async with s.begin_nested():
                await s.execute(text(
                    "DELETE FROM publication_approval_record WHERE id=:id"),
                    {"id": rec.id})
            append_only = False
        except DBAPIError:
            pass
    check("repub.append_only_trigger", append_only)

    # unknown decision rejected by DB check
    bad_decision_blocked = False
    async with OpSession() as s:
        try:
            async with s.begin_nested():
                s.add(PublicationApprovalRecord(
                    platform_key=PLATFORM, tenant_key="alpha",
                    source_key="kstest-alpha", decision="maybe",
                    decided_by="killswitch-test-operator",
                    evidence_ref="x", rationale="synthetic",
                ))
                await s.flush()
        except IntegrityError:
            bad_decision_blocked = True
    check("repub.unknown_decision_rejected", bad_decision_blocked)

    # disabled source (extraction off) while approved: publication behavior
    async with OpSession() as s:
        await s.execute(text(
            "UPDATE source SET enabled=false WHERE id=:id"),
            {"id": ids["beta_source"]})
        await s.commit()
    pol8 = await load_policy()
    got, _ = await search_ids(pol8)
    RESULTS["disabled_source_beta_visible"] = B <= set(got)
    check("repub.disabled_source_behavior_recorded", True,
          f"beta_visible_while_disabled={RESULTS['disabled_source_beta_visible']}")
    async with OpSession() as s:
        await s.execute(text(
            "UPDATE source SET enabled=true, tenant_status='candidate' WHERE id=:id"),
            {"id": ids["beta_source"]})
        await s.commit()
    got, _ = await search_ids(pol8)
    RESULTS["candidate_tenant_beta_visible"] = B <= set(got)
    check("repub.candidate_tenant_behavior_recorded", True,
          f"beta_visible_while_candidate={RESULTS['candidate_tenant_beta_visible']}")
    async with OpSession() as s:
        await s.execute(text(
            "UPDATE source SET tenant_status='validated' WHERE id=:id"),
            {"id": ids["beta_source"]})
        await s.commit()

    # synthetic validation source: no record -> invisible; approve -> ?
    synth_source = uuid4()
    synth_job = uuid4()
    async with OpSession() as s:
        s.add(Source(
            id=synth_source, platform_key=PLATFORM,
            tenant_key="synthetic-validation", display_name="Synthetic Validation",
            entry_url=f"https://{HOST}/synthetic-validation",
            transport_class=TransportClass.API_JSON, connector=PLATFORM,
            tenant_status=TenantStatus.VALIDATED, health=SourceHealth.HEALTHY,
            enabled=False,
        ))
        await s.flush()
        s.add(_job(synth_job, synth_source, "Synthetic Validation Engineer",
                   datetime(2026, 12, 5, 9, 0, tzinfo=UTC), "ext-synth1"))
        s.add(_occ(uuid4(), synth_job, synth_source, "synthetic-validation",
                   "ext-synth1", datetime(2026, 12, 5, 9, 0, tzinfo=UTC)))
        await s.commit()
    got, _ = await search_ids(pol8)
    check("synthetic.no_record_invisible", synth_job not in got)
    await record("synthetic-validation", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=8))
    pol9 = await load_policy()
    got, _ = await search_ids(pol9)
    RESULTS["synthetic_visible_after_approve_record"] = synth_job in got
    check("synthetic.approve_record_behavior_recorded", True,
          f"visible_after_approve={RESULTS['synthetic_visible_after_approve_record']}")
    await record("synthetic-validation", PublicationDecision.REVOKE,
                 decided_at=T0 + timedelta(days=9))
    pol10 = await load_policy()
    got, _ = await search_ids(pol10)
    check("synthetic.revoke_invisible_again", synth_job not in got)

    # PENDING_PUBLICATION_SOURCES enforcement (figma key, disposable only)
    await record("figma", PublicationDecision.APPROVE,
                 decided_at=T0 + timedelta(days=8), platform="greenhouse")
    pol11 = await load_policy()
    RESULTS["pending_figma_approved_by_record"] = pol11.is_source_approved(
        "greenhouse-figma")
    check("pending.figma_record_behavior_recorded", True,
          f"figma_approved={RESULTS['pending_figma_approved_by_record']}")
    await record("figma", PublicationDecision.REVOKE,
                 decided_at=T0 + timedelta(days=9), platform="greenhouse")

    # ---- final counts ------------------------------------------------------
    async with OpSession() as s:
        RESULTS["final_counts"] = {
            "jobs": (await s.execute(text("SELECT count(*) FROM job"))).scalar(),
            "records": (await s.execute(text(
                "SELECT count(*) FROM publication_approval_record"))).scalar(),
            "fetch_runs": (await s.execute(text(
                "SELECT count(*) FROM fetch_run"))).scalar(),
        }
    polf = await load_policy()
    got, _ = await search_ids(polf)
    RESULTS["final_visible"] = len(got)
    check("final.beta_only_visible", set(got) == B, f"got={len(got)}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:
        RESULTS["fatal"] = traceback.format_exc()
        print(RESULTS["fatal"])
    failed = [c["name"] for c in RESULTS["checks"] if not c["ok"]]
    RESULTS["failed_checks"] = failed
    (HERE / "results.json").write_text(json.dumps(RESULTS, indent=2, default=str))
    print(f"\n{len(RESULTS['checks'])} checks, failed: {failed}")
