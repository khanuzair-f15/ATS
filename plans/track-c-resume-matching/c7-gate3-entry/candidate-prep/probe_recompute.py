"""Probe: why G1 recomputed=1 / GH not eligible on candidate (PG16)."""
import asyncio, json, sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "gate3a-authoring"))
import run_gate3c_candidate as g  # noqa: E402
import run_chain as rc  # noqa: E402


async def main():
    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from jobindex.connectors.base import Completeness, ListingPage, RawPosting
    from jobindex.connectors.greenhouse import GreenhousePosting
    from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
    from jobindex.db.greenhouse_ingestion import persist_greenhouse_posts
    from jobindex.db.ingestion import ingest_listing
    from jobindex.db.models import (FetchRun, Job, JobOccurrence, Platform,
                                    PublicationApprovalRecord, SkillApprovalRecord, Source)
    from jobindex.db.search import source_key_for
    from jobindex.db.url_policies import register_platform_policy
    from jobindex.db.url_security import SourceUrlPolicy
    from jobindex.skills import worker as W

    url = g.build_db(16)
    eng = create_async_engine(url)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    for p, h in (("fakeats", "jobs.fakeats.example"), ("greenhouse", "boards.greenhouse.io")):
        register_platform_policy(p, SourceUrlPolicy(
            approved_hosts=frozenset({h}), board_hosts=frozenset({h})))

    async def make_source(s, platform="fakeats"):
        tenant = f"t-{uuid4().hex[:8]}"
        if await s.get(Platform, platform) is None:
            s.add(Platform(key=platform, display_name=platform, family="ats",
                           platform_class=PlatformClass.C1, wave="S3",
                           transport=TransportClass.API_JSON, auth_kind="none",
                           coverage_state="outstanding", coverage_reason="probe",
                           notes="probe"))
            await s.flush()
        src = Source(platform_key=platform, tenant_key=tenant, display_name="Acme Inc",
                     entry_url=f"https://jobs.fakeats.example/{tenant}",
                     transport_class=TransportClass.API_JSON, connector=platform,
                     tenant_status=TenantStatus.VALIDATED, enabled=True,
                     skill_permission_basis="permitted",
                     skill_permission_evidence_ref="probe")
        s.add(src); await s.flush()
        key = source_key_for(platform, tenant)
        s.add_all([PublicationApprovalRecord(platform_key=platform, tenant_key=tenant,
                   source_key=key, decision="approve", decided_by="probe",
                   evidence_ref="probe", rationale="probe"),
                   SkillApprovalRecord(platform_key=platform, tenant_key=tenant,
                   source_key=key, decision="approve", decided_by="probe",
                   evidence_ref="probe", rationale="probe")])
        await s.flush()
        return src

    def posting(ext, title="Backend Engineer",
                desc="<p>Requirements: strong Python experience with Kubernetes and SQL in production.</p>"):
        return RawPosting(external_id=ext, title=title,
                          source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
                          apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{ext}/apply",),
                          description_html=desc, location_raw="Austin, TX, US",
                          salary_raw="$120,000 - $150,000 per year",
                          posted_at_raw="2026-12-01T10:00:00+00:00",
                          company_raw="Acme Inc", employment_type_raw="Full-time",
                          raw={"id": ext})

    class FC:
        platform_key = "fakeats"; transport = TransportClass.API_JSON
        completeness = Completeness.FULL
        def __init__(self, ps): self.postings = ps
        async def list_page(self, tenant, cursor=None):
            return ListingPage(postings=tuple(self.postings), is_last=True,
                               total_expected=len(self.postings))
        async def fetch_detail(self, tenant, p): return p

    async def dump(s, src, ext):
        j = await s.scalar(select(Job).where(Job.origin_source_id == src.id,
                           Job.origin_external_id == ext)
                           .execution_options(populate_existing=True))
        o = await s.scalar(select(JobOccurrence).where(
            JobOccurrence.source_id == src.id, JobOccurrence.external_id == ext)
            .execution_options(populate_existing=True))
        print(f"{ext}: occ_state={o.skill_extraction_state} job canon={j.is_canonical} "
              f"merged_into={j.merged_into_job_id} prov={j.skill_provenance_state} "
              f"eligible={j.skill_match_eligible} epoch={j.skill_provenance_epoch} "
              f"cluster={j.cluster_id} status={j.status}")

    async with maker() as s:
        await s.execute(text(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count) "
            "VALUES(1,'building',1,:sha,:sha,:sha,1,6309,32576,0,0,0,0)"), {"sha": "a" * 64})
        registry = json.loads((g.WT / "data/skill_dictionary/build/id_registry.json").read_text())
        await s.execute(text(
            "INSERT INTO skill_id_registry(skill_id,introduced_in) "
            "SELECT (e->>'skill_id')::int,(e->>'allocated_in')::int "
            "FROM jsonb_array_elements(CAST(:e AS jsonb)) e ON CONFLICT DO NOTHING"),
            {"e": json.dumps(registry["entries"])})
        await s.commit()
    async with maker() as s:  # G6 first, as harness does
        src0 = await make_source(s)
        r0 = await ingest_listing(s, source=src0, connector=FC([posting("g6")]))
        await s.commit()
        print(f"G6 deferred={r0.skill_deferred}")
    async with maker() as s:
        await s.execute(text("UPDATE skill_dictionary_version SET status='active', "
                             "activated_at=now() WHERE dict_version=1"))
        await s.commit()
    W._runtime_cache.clear()

    async with maker() as s:
        src = await make_source(s)
        r = await ingest_listing(s, source=src, connector=FC([
            posting("g1a"),
            posting("g1b", title="Platform Engineer",
                    desc="<p>Requirements: Kubernetes experience required. Java experience a plus.</p>"),
            posting("g1c", title="Office Manager", desc="<p>We need a friendly office manager.</p>")]))
        await s.commit()
        print(f"G1 counters extracted={r.skill_extracted} recomputed={r.skill_recomputed}")
        for ext in ("g1a", "g1b", "g1c"):
            await dump(s, src, ext)
    async with maker() as s:  # second identical ingest (refresh)
        r2 = await ingest_listing(s, source=src, connector=FC([
            posting("g1a"),
            posting("g1b", title="Platform Engineer",
                    desc="<p>Requirements: Kubernetes experience required. Java experience a plus.</p>"),
            posting("g1c", title="Office Manager", desc="<p>We need a friendly office manager.</p>")]))
        await s.commit()
        print(f"G1-refresh counters extracted={r2.skill_extracted} recomputed={r2.skill_recomputed}")
        for ext in ("g1a", "g1b", "g1c"):
            await dump(s, src, ext)

    async with maker() as s:
        srcg = await make_source(s, platform="greenhouse")
        run = FetchRun(id=uuid4(), source_id=srcg.id, started_at=datetime.now(UTC), worker_id="greenhouse-ingestion", listing_complete=True)
        s.add(run); await s.flush()
        gh = GreenhousePosting(
            external_id="gh1", title="Backend Engineer",
            source_url="https://boards.greenhouse.io/acme/jobs/gh1",
            apply_urls=("https://boards.greenhouse.io/acme/jobs/gh1/apply",),
            description_html="<p>Requirements: Kubernetes experience required. Python experience required.</p>",
            location_raw="Austin, TX, US", company_raw="Acme Inc",
            raw={"id": "gh1"}, tenant_key=srcg.tenant_key,
            source_id=str(srcg.id), internal_job_id=1, company_name="Acme Inc",
            updated_at_raw=None, departments=(), offices=())
        await persist_greenhouse_posts(s, srcg, run, {"gh1": gh}, datetime.now(UTC))
        await s.commit()
        await dump(s, srcg, "gh1")
        gh_job = await s.scalar(select(Job).where(Job.origin_source_id == srcg.id,
                                Job.origin_external_id == "gh1")
                                .execution_options(populate_existing=True))
        if gh_job.merged_into_job_id is not None:
            canon = await s.scalar(select(Job).where(Job.id == gh_job.merged_into_job_id)
                                   .execution_options(populate_existing=True))
            print(f"gh1-canonical: canon={canon.is_canonical} prov={canon.skill_provenance_state} "
                  f"eligible={canon.skill_match_eligible} skill_ids={canon.skill_ids}")
    rc.cluster(16, "stop")


asyncio.run(main())
