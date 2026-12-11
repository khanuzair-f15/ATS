"""B-CAND-01 route (b) PG regression scenarios (disposable PG16+PG17).

Runs against the candidate chain + 0046 overlay
(apply_singleton_overlay.py) with candidate src:
  S1 singleton ingest -> current+eligible inline; refresh stays fresh
  S2 duplicate loser -> never eligible (recompute + CHECK)
  S3 promotion: singleton -> cluster canonical (union widens, one
     eligible job per skill); loser transition clears eligibility
     in-tx via the widened seam trigger
Usage: JOBINDEX_GATE3C_SRC=<candidate>/src venv/bin/python test_singleton_recompute.py
"""

import asyncio, json, sys
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "gate3a-authoring"))
import run_gate3c_candidate as g  # noqa: E402
import run_chain as rc  # noqa: E402

CHECKS = []


def check(cid, ok, detail=""):
    CHECKS.append((cid, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'} {cid} {detail}")


async def run_engine(engine):
    from sqlalchemy import select, text, update
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from jobindex.connectors.base import Completeness, ListingPage, RawPosting
    from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass
    from jobindex.db.ingestion import ingest_listing
    from jobindex.db.models import (Job, JobCluster, Platform,
                                    PublicationApprovalRecord, SkillApprovalRecord, Source)
    from jobindex.db.search import source_key_for
    from jobindex.db.url_policies import register_platform_policy
    from jobindex.db.url_security import SourceUrlPolicy
    from jobindex.skills import worker as W

    url = g.build_db(engine)
    eng = create_async_engine(url)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    register_platform_policy("fakeats", SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"})))

    async def make_source(s):
        tenant = f"t-{uuid4().hex[:8]}"
        if await s.get(Platform, "fakeats") is None:
            s.add(Platform(key="fakeats", display_name="fakeats", family="ats",
                           platform_class=PlatformClass.C1, wave="S3",
                           transport=TransportClass.API_JSON, auth_kind="none",
                           coverage_state="outstanding", coverage_reason="singleton-test",
                           notes="singleton-test"))
            await s.flush()
        src = Source(platform_key="fakeats", tenant_key=tenant, display_name="Acme Inc",
                     entry_url=f"https://jobs.fakeats.example/{tenant}",
                     transport_class=TransportClass.API_JSON, connector="fakeats",
                     tenant_status=TenantStatus.VALIDATED, enabled=True,
                     skill_permission_basis="permitted",
                     skill_permission_evidence_ref="singleton-test")
        s.add(src); await s.flush()
        key = source_key_for("fakeats", tenant)
        s.add_all([PublicationApprovalRecord(platform_key="fakeats", tenant_key=tenant,
                   source_key=key, decision="approve", decided_by="singleton-test",
                   evidence_ref="singleton-test", rationale="singleton-test"),
                   SkillApprovalRecord(platform_key="fakeats", tenant_key=tenant,
                   source_key=key, decision="approve", decided_by="singleton-test",
                   evidence_ref="singleton-test", rationale="singleton-test")])
        await s.flush()
        return src

    def posting(ext, title="Backend Engineer", company="Acme Inc",
                desc="<p>Requirements: strong Python experience with Kubernetes and SQL in production.</p>"):
        return RawPosting(external_id=ext, title=title,
                          source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
                          apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{ext}/apply",),
                          description_html=desc, location_raw="Austin, TX, US",
                          salary_raw="$120,000 - $150,000 per year",
                          posted_at_raw="2026-12-01T10:00:00+00:00",
                          company_raw=company, employment_type_raw="Full-time",
                          raw={"id": ext})

    class FC:
        platform_key = "fakeats"; transport = TransportClass.API_JSON
        completeness = Completeness.FULL
        def __init__(self, ps): self.postings = ps
        async def list_page(self, tenant, cursor=None):
            return ListingPage(postings=tuple(self.postings), is_last=True,
                               total_expected=len(self.postings))
        async def fetch_detail(self, tenant, p): return p

    async def job_of(s, src_id, ext):
        return await s.scalar(select(Job).where(Job.origin_source_id == src_id,
                              Job.origin_external_id == ext)
                              .execution_options(populate_existing=True))

    async with maker() as s:
        await s.execute(text(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count) "
            "VALUES(1,'building',1,:sha,:sha,:sha,1,6309,32576,0,0,0,0)"), {"sha": "a" * 64})
        await s.execute(text(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
            "WHERE dict_version=1"))
        registry = json.loads((g.WT / "data/skill_dictionary/build/id_registry.json").read_text())
        await s.execute(text(
            "INSERT INTO skill_id_registry(skill_id,introduced_in) "
            "SELECT (e->>'skill_id')::int,(e->>'allocated_in')::int "
            "FROM jsonb_array_elements(CAST(:e AS jsonb)) e ON CONFLICT DO NOTHING"),
            {"e": json.dumps(registry["entries"])})
        await s.commit()
    W._runtime_cache.clear()

    # S1: singleton ingest -> inline current+eligible; refresh fresh.
    async with maker() as s:
        src = await make_source(s); src_id = src.id
        # Multi-posting run (G1 shape): the partition clears the
        # canonical flag on singleton-group members, leaving them
        # clusterless with is_canonical=false (the B-CAND-01 state).
        r = await ingest_listing(s, source=src, connector=FC([
            posting("s1"),
            posting("s1b", title="Platform Engineer",
                    desc="<p>Requirements: Kubernetes experience required. Java experience a plus.</p>"),
            posting("s1c", title="Office Manager", desc="<p>We need a friendly office manager.</p>")]))
        await s.commit()
        j = await job_of(s, src_id, "s1b")
        check(f"S1-{engine}-singleton-eligible",
              j.cluster_id is None and not j.is_canonical and j.merged_into_job_id is None
              and j.skill_provenance_state == "current" and j.skill_match_eligible
              and r.skill_recomputed >= 1,
              f"cluster={j.cluster_id} prov={j.skill_provenance_state} eligible={j.skill_match_eligible} recomputed={r.skill_recomputed}")
        fp = j.skill_input_fingerprint
    async with maker() as s:
        src = await s.get(Source, src_id)
        await ingest_listing(s, source=src, connector=FC([
            posting("s1"),
            posting("s1b", title="Platform Engineer",
                    desc="<p>Requirements: Kubernetes experience required. Java experience a plus.</p>"),
            posting("s1c", title="Office Manager", desc="<p>We need a friendly office manager.</p>")]))
        await s.commit()
        j = await job_of(s, src_id, "s1b")
        check(f"S1-{engine}-refresh-fresh",
              j.skill_provenance_state == "current" and j.skill_match_eligible
              and j.skill_input_fingerprint == fp,
              f"prov={j.skill_provenance_state} eligible={j.skill_match_eligible}")

    # S2: duplicate loser never eligible.
    async with maker() as s:
        src2 = await make_source(s); src2_id = src2.id
        await ingest_listing(s, source=src2, connector=FC([
            posting("s2dup", desc="<p>Requirements: strong Python experience with Kubernetes and SQL in production. Java experience required.</p>")]))
        await s.commit()
        winner = await job_of(s, src_id, "s1")
        loser = await job_of(s, src2_id, "s2dup")
        check(f"S2-{engine}-loser-not-eligible",
              loser.merged_into_job_id == winner.id and not loser.skill_match_eligible
              and winner.is_canonical and winner.skill_match_eligible,
              f"loser_merged={loser.merged_into_job_id == winner.id} loser_eligible={loser.skill_match_eligible}")
        runtime = await W.load_runtime(s)
        await W.recompute_jobs(s, [loser.id], runtime)
        await s.commit()
        loser = await job_of(s, src2_id, "s2dup")
        check(f"S2-{engine}-loser-recompute-stays-ineligible",
              not loser.skill_match_eligible, f"eligible={loser.skill_match_eligible}")
        try:
            async with s.begin_nested():
                await s.execute(update(Job).where(Job.id == loser.id)
                                .values(skill_match_eligible=True))
            check(f"S2-{engine}-check-rejects-loser-eligible", False, "UPDATE succeeded")
        except Exception:
            check(f"S2-{engine}-check-rejects-loser-eligible", True, "CHECK raised")
        await s.rollback()

    # S3a: promotion widened the winner union with loser-only skill (Java).
    async with maker() as s:
        winner = await job_of(s, src_id, "s1")
        loser = await job_of(s, src2_id, "s2dup")
        from jobindex.skills.occurrence_codec import decode
        from jobindex.db.models import JobOccurrence
        occ = await s.scalar(select(JobOccurrence).where(
            JobOccurrence.source_id == src2_id, JobOccurrence.external_id == "s2dup"))
        loser_ids = set(decode(occ.skill_ids_enc) if occ.skill_ids_enc else [])
        winner_ids = set(winner.skill_ids or [])
        # No double-count within the promoted cluster: exactly one
        # eligible job (the canonical) carries the loser's skills.
        n_eligible_with = await s.scalar(text(
            "SELECT count(*) FROM job WHERE skill_match_eligible "
            "AND skill_provenance_state='current' AND skill_ids && CAST(:ids AS int[]) "
            "AND id IN (:winner, :loser)"),
            {"ids": sorted(loser_ids), "winner": winner.id, "loser": loser.id}) if loser_ids else 0
        check(f"S3-{engine}-promotion-union-no-double-count",
              loser_ids <= winner_ids and winner.skill_provenance_state == "current"
              and winner.skill_match_eligible and n_eligible_with == 1,
              f"loser_ids={sorted(loser_ids)} winner_ids={sorted(winner_ids)} eligible_with={n_eligible_with}")

    # S3b: eligible singleton -> loser transition clears in-tx (seam,
    # cluster_id/merged_into only in the SET list).
    async with maker() as s:
        src3 = await make_source(s); src3_id = src3.id
        await ingest_listing(s, source=src3, connector=FC([
            posting("s3", title="Data Engineer", company="Zeta LLC",
                    desc="<p>Requirements: SQL experience required. Python experience required.</p>"),
            posting("s3b", title="Office Manager", company="Zeta LLC",
                    desc="<p>We need a friendly office manager.</p>")]))
        await s.commit()
        solo = await job_of(s, src3_id, "s3")
        print(f"S3 precondition solo cluster={solo.cluster_id} canon={solo.is_canonical} "
              f"merged={solo.merged_into_job_id} eligible={solo.skill_match_eligible}")
        if solo.cluster_id is not None:
            # Detach to a true clusterless singleton, then recompute.
            await s.execute(update(Job).where(Job.id == solo.id).values(
                cluster_id=None, merged_into_job_id=None, is_canonical=False))
            await s.commit()
            runtime = await W.load_runtime(s)
            await W.recompute_jobs(s, [solo.id], runtime)
            await s.commit()
            solo = await job_of(s, src3_id, "s3")
        assert solo.cluster_id is None and solo.skill_match_eligible, \
            "precondition: clusterless eligible singleton"
        epoch0 = solo.skill_provenance_epoch
        # Promotion-to-loser against the S1 winner cluster; the SET
        # list omits is_canonical, proving the widened seam trigger.
        winner = await job_of(s, src_id, "s1")
        await s.execute(update(Job).where(Job.id == solo.id).values(
            cluster_id=winner.cluster_id, merged_into_job_id=winner.id))
        solo2 = await job_of(s, src3_id, "s3")
        check(f"S3-{engine}-loser-transition-seam-clears",
              not solo2.skill_match_eligible
              and solo2.skill_provenance_state == "stale"
              and solo2.skill_provenance_epoch == epoch0 + 1,
              f"eligible={solo2.skill_match_eligible} prov={solo2.skill_provenance_state} epoch {epoch0}->{solo2.skill_provenance_epoch}")
        await s.commit()
    await eng.dispose()
    rc.cluster(engine, "stop")


async def main():
    for engine in (16, 17):
        await run_engine(engine)
    failed = [c for c, ok in CHECKS if not ok]
    print(f"TOTAL {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS; failed={failed}")
    sys.exit(1 if failed else 0)


asyncio.run(main())
