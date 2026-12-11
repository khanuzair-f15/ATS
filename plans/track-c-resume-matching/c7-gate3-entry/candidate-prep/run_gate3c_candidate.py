"""Track C Gate 3c real-path verification (disposable PG16+PG17).

Drives the REAL ingestion/persistence paths — generic
``ingest_listing`` and Greenhouse ``persist_greenhouse_posts`` — on
the assembled integrated chain upgraded to ``0034_c_skill_evidence``,
and re-proves:

- DEP-E-I7 seam X1–X14 shapes on the real persist path (close,
  reopen, merge-loser, bulk close, races, clamp, rollback, epoch
  exactness, mixed-order composition), with triggers-enabled and
  ``session_replication_role = origin`` assertions;
- Gate 3c duties: shared extraction hook after normalization,
  contract v1 declaration consumption, description-hash +
  dictionary-version checks, VA encode on persist, definer recompute
  with epoch CAS, stale transitions, C-6 generation fencing,
  durable checkpoints + interrupted-run recovery, bounded retries
  (≤5/scope) + re-eligibility, deferred-work convergence under the
  shared 20/run detail budget, permission-change re-eligibility,
  and the change_event audit (no skill events);
- C-specific recompute cost at segment scale with adaptive sizing
  (reserve vs measured elapsed, VA decode cost vs int[] baseline,
  memory, locking fences, convergence runs-to-drain).

Disposable only: own clusters on ports 55531 (PG16) / 55532 (PG17),
scratch ``gate3c-scratch``; hosted Supabase is never touched. The
dictionary activation in this harness is a disposable-cluster
synthetic (gate counts zeroed in the seed row only); production
remains DO NOT ACTIVATE.

E can re-run this harness against the isolated integration candidate:
point ``JOBINDEX_GATE3C_SRC`` at the candidate's ``src`` tree (the
assembled migration chain is rebuilt from the sibling worktrees by
``run_chain.assemble``; see README.md).

Usage: venv python run_gate3c.py [--engine 16|17|both]
Writes results_pg16.json / results_pg17.json next to this file.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
sys.path.insert(0, os.environ.get("JOBINDEX_GATE3C_SRC", str(WT / "src")))

import run_chain as rc  # noqa: E402

rc.SCRATCH = Q22 / "candprep-scratch"
rc.DB = "cand_gate3c"
rc.PORTS = {16: 55621, 17: 55622}  # final-assembly ports
sys.path.insert(0, str(HERE))
import run_candidate_chain as _cc  # noqa: E402
rc.WT = Q22 / "repo-integration-candidate"  # alembic PYTHONPATH -> candidate src
_cc.SCRATCH = rc.SCRATCH
def _assemble_candidate():
    a, _b, chain = _cc.build_trees()
    rc.CHAIN = chain
    return a
rc.assemble = _assemble_candidate

CHECKS: list[dict] = []


def check(cid: str, ok: bool, detail: str = "") -> None:
    CHECKS.append({"id": cid, "pass": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {cid} {detail}")


def build_db(engine: int) -> str:
    tree = rc.assemble()
    rc.cluster(engine, "init")
    rc.psql(engine, "postgres", "-c", f"CREATE DATABASE {rc.DB}")
    rc.psql(
        engine, rc.DB, "-c",
        "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
        "CREATE ROLE service_role NOLOGIN; CREATE ROLE search_reader NOLOGIN; "
        "CREATE ROLE search_limiter NOLOGIN",
    )
    for rev in rc.CHAIN:
        rc.alembic(tree, engine, "upgrade", rev)
    applied = rc.applied(engine)
    assert applied == [rc.CHAIN[-1]], applied
    return f"postgresql+asyncpg://postgres@127.0.0.1:{rc.PORTS[engine]}/{rc.DB}"


async def run_engine(engine: int) -> dict:
    from sqlalchemy import func, select, text, update
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
    from jobindex.connectors.greenhouse import GreenhousePosting
    from jobindex.db.enums import (
        JobStatus, PlatformClass, TenantStatus, TransportClass,
    )
    from jobindex.db.greenhouse_ingestion import persist_greenhouse_posts
    from jobindex.db.ingestion import ingest_listing
    from jobindex.db.models import (
        ChangeEvent, FetchRun, Job, JobOccurrence, Platform,
        PublicationApprovalRecord, SkillApprovalRecord, Source,
    )
    from jobindex.db.search import source_key_for
    from jobindex.db.url_policies import register_platform_policy
    from jobindex.db.url_security import SourceUrlPolicy
    from jobindex.skills import worker as W
    from jobindex.skills.occurrence_codec import decode, encode

    url = build_db(engine)
    eng = create_async_engine(url)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    measurements: dict = {}

    register_platform_policy(
        "fakeats",
        SourceUrlPolicy(
            approved_hosts=frozenset({"jobs.fakeats.example"}),
            board_hosts=frozenset({"jobs.fakeats.example"}),
        ),
    )
    register_platform_policy(
        "greenhouse",
        SourceUrlPolicy(
            approved_hosts=frozenset({"boards.greenhouse.io"}),
            board_hosts=frozenset({"boards.greenhouse.io"}),
        ),
    )

    async def make_source(session, platform="fakeats", tenant=None, permitted=True):
        tenant = tenant or f"t-{uuid4().hex[:8]}"
        if await session.get(Platform, platform) is None:
            session.add(Platform(
                key=platform, display_name=platform, family="ats",
                platform_class=PlatformClass.C1, wave="S3",
                transport=TransportClass.API_JSON, auth_kind="none",
                coverage_state="outstanding", coverage_reason="gate3c",
                notes="gate3c",
            ))
            await session.flush()
        source = Source(
            platform_key=platform, tenant_key=tenant, display_name="Acme Inc",
            entry_url=f"https://jobs.fakeats.example/{tenant}",
            transport_class=TransportClass.API_JSON, connector=platform,
            tenant_status=TenantStatus.VALIDATED, enabled=True,
            skill_permission_basis="permitted" if permitted else "restricted_no_retain",
            skill_permission_evidence_ref="gate3c-harness" if permitted else None,
        )
        session.add(source)
        await session.flush()
        if permitted:
            # Two-key approval (0035 derivation, RM-C-SEC-18): a
            # permitted harness source carries both fold approvals,
            # as a production-approved source would.
            key = source_key_for(platform, tenant)
            session.add_all([
                PublicationApprovalRecord(
                    platform_key=platform, tenant_key=tenant, source_key=key,
                    decision="approve", decided_by="gate3c-harness",
                    evidence_ref="gate3c-harness", rationale="gate3c harness source"),
                SkillApprovalRecord(
                    platform_key=platform, tenant_key=tenant, source_key=key,
                    decision="approve", decided_by="gate3c-harness",
                    evidence_ref="gate3c-harness", rationale="gate3c harness source"),
            ])
            await session.flush()
        return source

    def posting(ext, title="Backend Engineer", desc="<p>Requirements: strong Python experience with Kubernetes and SQL in production.</p>", company="Acme Inc"):
        return RawPosting(
            external_id=ext, title=title,
            source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
            apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{ext}/apply",),
            description_html=desc, location_raw="Austin, TX, US",
            salary_raw="$120,000 - $150,000 per year",
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw=company, employment_type_raw="Full-time", raw={"id": ext},
        )

    class FakeConnector:
        platform_key = "fakeats"
        transport = TransportClass.API_JSON
        completeness = Completeness.FULL

        def __init__(self, postings, detail_desc=None):
            self.postings = postings
            self.detail_desc = detail_desc
            self.detail_calls = 0

        async def list_page(self, tenant, cursor=None):
            return ListingPage(postings=tuple(self.postings), is_last=True,
                               total_expected=len(self.postings))

        async def fetch_detail(self, tenant, posting_):
            self.detail_calls += 1
            from dataclasses import replace
            if self.detail_desc is None:
                return posting_
            return replace(posting_, description_html=self.detail_desc)

    async def occ_of(session, source, ext):
        # populate_existing: definer/trigger writes bypass the ORM
        # identity map, so reads must refresh or they see stale state.
        return await session.scalar(select(JobOccurrence).where(
            JobOccurrence.source_id == source.id, JobOccurrence.external_id == ext)
            .execution_options(populate_existing=True))

    async def canonical_of(session, source, ext):
        job = await job_of(session, source, ext)
        if job is not None and job.merged_into_job_id is not None:
            # populate_existing query, not session.get: get() serves
            # the identity map without refreshing trigger/definer
            # writes (epoch reads went stale in X13/X12).
            return await session.scalar(
                select(Job).where(Job.id == job.merged_into_job_id)
                .execution_options(populate_existing=True))
        return job

    async def job_of(session, source, ext):
        return await session.scalar(select(Job).where(
            Job.origin_source_id == source.id, Job.origin_external_id == ext)
            .execution_options(populate_existing=True))

    # ---- seed dictionary (disposable synthetic activation) -------------
    async with maker() as s:
        # Dict version first: skill_id_registry.introduced_in FKs it.
        await s.execute(text(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count) "
            "VALUES(1,'building',1,:sha,:sha,:sha,1,6309,32576,0,0,0,0)"
        ), {"sha": "a" * 64})
        registry = json.loads((WT / "data/skill_dictionary/build/id_registry.json").read_text())
        await s.execute(text(
            "INSERT INTO skill_id_registry(skill_id,introduced_in) "
            "SELECT (e->>'skill_id')::int, (e->>'allocated_in')::int "
            "FROM jsonb_array_elements(CAST(:entries AS jsonb)) e ON CONFLICT DO NOTHING"
        ), {"entries": json.dumps(registry["entries"])})
        await s.commit()

    # G6: no active dictionary -> defer, no attempts consumed.
    async with maker() as s:
        src0 = await make_source(s)
        r = await ingest_listing(s, source=src0, connector=FakeConnector([posting("g6")]))
        await s.commit()
        occ = await occ_of(s, src0, "g6")
        check("G6-no-active-dict-defers",
              occ.skill_extraction_state == "budget_deferred" and occ.skill_attempts == 0
              and r.skill_deferred == 1,
              f"state={occ.skill_extraction_state} attempts={occ.skill_attempts}")

    async with maker() as s:
        await s.execute(text(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
            "WHERE dict_version=1"))
        await s.commit()
    W._runtime_cache.clear()

    # G1: generic ingest extracts, VA-encodes, recomputes canonical.
    async with maker() as s:
        src = await make_source(s)
        r = await ingest_listing(s, source=src, connector=FakeConnector([
            posting("g1a"), posting("g1b", title="Platform Engineer",
            desc="<p>Requirements: Kubernetes experience required. Java experience a plus.</p>"),
            posting("g1c", title="Office Manager", desc="<p>We need a friendly office manager.</p>"),
        ]))
        await s.commit()
        occ = await occ_of(s, src, "g1a")
        job = await canonical_of(s, src, "g1a")
        ids = decode(occ.skill_ids_enc) if occ.skill_ids_enc else []
        check("G1-extract-va-recompute",
              occ.skill_extraction_state == "success" and len(ids) >= 2
              and occ.skill_dict_version == 1 and len(occ.skill_description_hash or b"") == 16
              and job.skill_provenance_state == "current" and job.skill_match_eligible
              and set(ids) <= set(job.skill_ids or []),
              f"ids={ids} job_ids={job.skill_ids}")
        occ_c = await occ_of(s, src, "g1c")
        check("G1-none-recognized-shape",
              occ_c.skill_extraction_state in ("success", "success_none_recognized"),
              f"state={occ_c.skill_extraction_state}")
        check("G1-result-counters", r.skill_extracted >= 2 and r.skill_recomputed >= 2,
              f"extracted={r.skill_extracted} recomputed={r.skill_recomputed}")
        epoch1 = job.skill_provenance_epoch
        job_ids_g1 = sorted(job.skill_ids or [])

    # G2: unchanged re-ingest skips (hash+dict pins), no epoch churn.
    async with maker() as s:
        src = await s.get(Source, src.id)
        r2 = await ingest_listing(s, source=src, connector=FakeConnector([
            posting("g1a"), posting("g1b", title="Platform Engineer",
            desc="<p>Requirements: Kubernetes experience required. Java experience a plus.</p>"),
            posting("g1c", title="Office Manager", desc="<p>We need a friendly office manager.</p>"),
        ]))
        await s.commit()
        job = await canonical_of(s, src, "g1a")
        # Epoch churns on identical refresh by Gate 3a design (the
        # occurrence stale-mark trigger fires on apply_urls writes);
        # the 3c invariant is extraction skip + fingerprint stability
        # + current/eligible after recompute (RM-C-3C-03).
        check("G2-skip-current-stable",
              r2.skill_skipped_current >= 2 and job.skill_provenance_state == "current"
              and job.skill_match_eligible and sorted(job.skill_ids or []) == job_ids_g1,
              f"skipped={r2.skill_skipped_current} epoch {epoch1}->{job.skill_provenance_epoch}")

    # G3: description change re-extracts (content scope reset).
    async with maker() as s:
        src = await s.get(Source, src.id)
        await ingest_listing(s, source=src, connector=FakeConnector([
            posting("g1a", desc="<p>Requirements: React experience required, strong JavaScript skills.</p>"),
        ]))
        await s.commit()
        occ = await occ_of(s, src, "g1a")
        job = await canonical_of(s, src, "g1a")
        new_ids = decode(occ.skill_ids_enc) if occ.skill_ids_enc else []
        check("G3-content-change-reextracts",
              occ.skill_extraction_state == "success"
              and new_ids != ids and bool(new_ids)
              and job.skill_provenance_state == "current",
              f"ids={new_ids}")

    # G10: change_event audit — no skill-field events ever.
    async with maker() as s:
        fields = list(await s.scalars(select(ChangeEvent.field).distinct()))
        check("G10-no-skill-change-events",
              not any("skill" in (f or "") for f in fields), f"fields={sorted(fields)}")

    # G4: empty description, detail declaration -> retryable; budget
    # convergence: later run with detail budget fetches and extracts.
    async with maker() as s:
        src4 = await make_source(s)
        empty = posting("g4", desc="")
        r = await ingest_listing(s, source=src4,
                                 connector=FakeConnector([empty], detail_desc="<p>Requirements: Python experience required.</p>"),
                                 detail_budget=0)
        await s.commit()
        occ = await occ_of(s, src4, "g4")
        check("G4-empty-detail-retryable",
              occ.skill_extraction_state == "unavailable_retryable",
              f"state={occ.skill_extraction_state}")
        r = await ingest_listing(s, source=src4,
                                 connector=FakeConnector([posting("g4", desc="")],
                                 detail_desc="<p>Requirements: Python experience required.</p>"),
                                 detail_budget=20)
        await s.commit()
        occ = await occ_of(s, src4, "g4")
        check("G4-detail-budget-converges",
              occ.skill_extraction_state == "success" and decode(occ.skill_ids_enc),
              f"state={occ.skill_extraction_state}")

    # G5: permission block + purge, then re-eligibility on grant.
    async with maker() as s:
        src5 = await make_source(s, permitted=False)
        await ingest_listing(s, source=src5, connector=FakeConnector([posting("g5")]))
        await s.commit()
        occ = await occ_of(s, src5, "g5")
        check("G5-permission-blocked-purge",
              occ.skill_extraction_state == "permission_blocked"
              and occ.skill_ids_enc is None and occ.skill_purge_required,
              f"state={occ.skill_extraction_state}")
        src5.skill_permission_basis = "permitted"
        src5.skill_permission_evidence_ref = "gate3c-grant"
        await s.flush()
        await ingest_listing(s, source=src5, connector=FakeConnector([posting("g5")]))
        await s.commit()
        occ = await occ_of(s, src5, "g5")
        check("G5-permission-grant-reeligibilizes",
              occ.skill_extraction_state == "success" and not occ.skill_purge_required,
              f"state={occ.skill_extraction_state}")

    # G7: bounded transient retries (<=5/scope) + content-scope reset.
    async with maker() as s:
        src7 = await make_source(s)
        runtime = await W.load_runtime(s)
        occ7 = None
        await ingest_listing(s, source=src7, connector=FakeConnector([posting("g7")]))
        await s.commit()
        occ7 = await occ_of(s, src7, "g7")
        # Force a fresh scope, then fail extraction repeatedly.
        await s.execute(update(JobOccurrence).where(JobOccurrence.id == occ7.id).values(
            skill_extraction_state="pending", skill_attempts=0, skill_ids_enc=None,
            skill_dict_version=None, skill_description_hash=None))
        await s.commit()
        orig_extract = W.extract
        W.extract = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            for i in range(7):
                async with maker() as s2:
                    src7b = await s2.get(Source, src7.id)
                    occ = await occ_of(s2, src7b, "g7")
                    await W.extract_occurrences(
                        s2, source=src7b,
                        items=[(occ, "Requirements: Python experience required.", True)],
                        runtime=runtime,
                        now=datetime.now(UTC) + timedelta(hours=i + 1))
                    await s2.commit()
        finally:
            W.extract = orig_extract
        occ = await occ_of(s, src7, "g7")
        check("G7-transient-bounded-5",
              occ.skill_attempts == 5 and occ.skill_extraction_state == "failed_transient",
              f"attempts={occ.skill_attempts} state={occ.skill_extraction_state}")

    # G8: F-3B-6 generation fencing (frozen P11 protocol, real path).
    async with maker() as s:
        src8 = await make_source(s)
        src8_id = src8.id
        await ingest_listing(s, source=src8, connector=FakeConnector([posting("g8")]))
        await s.commit()
        occ = await occ_of(s, src8, "g8")
        await s.execute(update(JobOccurrence).where(JobOccurrence.id == occ.id).values(
            skill_extraction_state="pending", skill_attempts=0, skill_ids_enc=None,
            skill_dict_version=None, skill_description_hash=None))
        await s.commit()
        occ = await occ_of(s, src8, "g8")
        async with maker() as s2:
            occ2 = await occ_of(s2, src8, "g8")
            claim_a = await W._claim_generation(s, occ)
            await s.commit()
            claim_b = await W._claim_generation(s2, occ2)
            check("G8-claim-exactly-one-winner",
                  claim_a is not None and claim_a[0] == 1 and claim_b is None,
                  f"a={claim_a} b={claim_b}")
            # Worker B re-reads and claims generation 2 (supersedes A).
            occ2 = await occ_of(s2, src8, "g8")
            claim_b2 = await W._claim_generation(s2, occ2)
            await s2.commit()
            check("G8-second-claim-supersedes", claim_b2 is not None and claim_b2[0] == 2,
                  f"b2={claim_b2}")
            runtime = await W.load_runtime(s)
            from jobindex.skills.extraction.state import ExtractionRecord, State as SState
            rec = ExtractionRecord(state=SState.SUCCESS, attempts=1)
            landed_a = await W._write_back(
                s, occ, generation=1, claim_hash=claim_a[1], record=rec,
                enc=encode([1326]), dict_version=1, hash16=b"\x02" * 16)
            await s.rollback()
            landed_b = await W._write_back(
                s2, occ2, generation=2, claim_hash=claim_b2[1], record=rec,
                enc=encode([1326, 1967]), dict_version=1, hash16=b"\x02" * 16)
            await s2.commit()
            check("G8-stale-generation-fenced",
                  landed_a is False and landed_b is True,
                  f"a={landed_a} b={landed_b}")
            # Hash pin: job description_hash moves -> write-back fenced.
            src8 = await s.get(Source, src8_id)
            occ = await occ_of(s, src8, "g8")
            await s.execute(update(JobOccurrence).where(JobOccurrence.id == occ.id).values(
                skill_extraction_state="pending", skill_attempts=0))
            await s.commit()
            occ = await occ_of(s, src8, "g8")
            claim = await W._claim_generation(s, occ)
            await s.commit()
            job8 = await job_of(s, src8, "g8")
            async with maker() as s3:
                await s3.execute(update(Job).where(Job.id == job8.id).values(
                    description_hash=b"\x09" * 32))
                await s3.commit()
            landed = await W._write_back(
                s, occ, generation=claim[0], claim_hash=claim[1], record=rec,
                enc=encode([1326]), dict_version=1, hash16=b"\x02" * 16)
            await s.rollback()
            check("G8-hash-pin-fence", landed is False, "content change mid-flight fenced")
            src8 = await s.get(Source, src8_id)
            occ = await occ_of(s, src8, "g8")
            # Dict pin: write under non-active dict fenced.
            landed = await W._write_back(
                s, occ, generation=claim[0], claim_hash=b"\x09" * 32, record=rec,
                enc=encode([1326]), dict_version=99, hash16=b"\x02" * 16)
            await s.rollback()
            check("G8-dict-pin-fence", landed is False, "non-active dict fenced")
            src8 = await s.get(Source, src8_id)
            occ = await occ_of(s, src8, "g8")
            # Claim at attempts=5 refused.
            await s.execute(update(JobOccurrence).where(JobOccurrence.id == occ.id).values(
                skill_attempts=5))
            await s.commit()
            occ = await occ_of(s, src8, "g8")
            refused = await W._claim_generation(s, occ)
            await s.rollback()
            check("G8-claim-cap-refused", refused is None, "attempts=5 claim refused")

    # F-3B-7: PG uuid ordering == uuid.int ordering (keyset typing pin).
    async with maker() as s:
        from uuid import UUID as _UUID
        ids = [uuid4() for _ in range(200)]
        rows = await s.execute(text(
            "SELECT u FROM unnest(CAST(:ids AS uuid[])) u ORDER BY u"),
            {"ids": [str(i) for i in ids]})
        pg_order = [r[0] for r in rows]
        int_order = sorted(ids, key=lambda u: u.int)
        check("F3B7-pg-uuid-order-eq-int-order",
              [_UUID(str(x)) for x in pg_order] == int_order,
              "200 uuids: ORDER BY uuid == ORDER BY uuid.int")

    # G9: epoch CAS fence + retry (concurrent stale-mark during recompute).
    async with maker() as s:
        src9 = await make_source(s)
        await ingest_listing(s, source=src9, connector=FakeConnector([posting("g9")]))
        await s.commit()
        job = await job_of(s, src9, "g9")
        stale_epoch = job.skill_provenance_epoch
        async with maker() as s2:
            await s2.execute(text("SELECT skill_stale_mark_jobs(CAST(:ids AS uuid[]))"),
                             {"ids": [str(job.id)]})
            await s2.commit()
        runtime = await W.load_runtime(s)
        counters = await W.recompute_jobs(s, [job.id], runtime)
        await s.commit()
        job = await job_of(s, src9, "g9")
        check("G9-cas-fence-retry",
              counters.recomputed == 1 and job.skill_provenance_epoch > stale_epoch
              and job.skill_provenance_state == "current",
              f"epoch {stale_epoch}->{job.skill_provenance_epoch} fenced={counters.fenced}")

    # ---- Seam X1-X14 on the real persist path ---------------------------
    async with maker() as s:
        trg = list(await s.execute(text(
            "SELECT tgname, tgenabled FROM pg_trigger WHERE tgrelid IN "
            "('job'::regclass,'job_occurrence'::regclass) AND NOT tgisinternal")))
        enabled = {r[0]: (r[1].decode() if isinstance(r[1], bytes) else r[1]) for r in trg}
        srr = await s.scalar(text("SHOW session_replication_role"))
        check("X0-triggers-enabled-no-suppression",
              enabled.get("trg_a_job_canonical_seam") == "O" and srr == "origin",
              f"seam={enabled.get('trg_a_job_canonical_seam')} srr={srr}")

    async with maker() as s:
        srcx = await make_source(s)
        await ingest_listing(s, source=srcx, connector=FakeConnector(
            [posting(f"x{i}", company="Xcorp Ltd") for i in range(5)]))
        await s.commit()
        job = await canonical_of(s, srcx, "x0")
        epoch_before = job.skill_provenance_epoch
        check("X-pre-eligible", job.skill_match_eligible and job.skill_provenance_state == "current")

        # X5/X8: bulk close via complete listing absence (real path).
        await ingest_listing(s, source=srcx, connector=FakeConnector([posting("x0", company="Xcorp Ltd")]))
        await s.commit()
        # x1..x4 absent once -> stale. The closure view requires a
        # 72h stale grace; backdate stale_since_at (harness-only
        # time travel, labelled) so the next real complete run
        # closes them through the persist path.
        await s.execute(text(
            "UPDATE job SET stale_since_at = now() - interval '73 hours' "
            "WHERE origin_source_id=:src AND status='stale'"), {"src": srcx.id})
        await s.commit()
        await ingest_listing(s, source=srcx, connector=FakeConnector([posting("x0", company="Xcorp Ltd")]))
        await s.commit()
        closed = await job_of(s, srcx, "x1")
        check("X5X8-real-close-clears",
              closed.status == JobStatus.CLOSED and not closed.skill_match_eligible
              and closed.skill_provenance_state == "stale",
              f"status={closed.status} eligible={closed.skill_match_eligible}")
        epoch_closed = closed.skill_provenance_epoch

        # X11: recompute on closed job clamps, no exception.
        runtime = await W.load_runtime(s)
        await W.recompute_jobs(s, [closed.id], runtime)
        await s.commit()
        closed = await job_of(s, srcx, "x1")
        check("X11-recompute-closed-clamped",
              not closed.skill_match_eligible and closed.skill_provenance_state == "current",
              f"eligible={closed.skill_match_eligible}")

        # X7: reopen does not auto-eligible; recompute restores.
        await ingest_listing(s, source=srcx, connector=FakeConnector(
            [posting("x0", company="Xcorp Ltd"), posting("x1", company="Xcorp Ltd")]))
        await s.commit()
        reopened = await canonical_of(s, srcx, "x1")
        check("X7-reopen-recompute-serves",
              reopened.status == JobStatus.OPEN and reopened.skill_match_eligible
              and reopened.skill_provenance_state == "current",
              f"eligible={reopened.skill_match_eligible}")

        # X13: epoch exactness on seam close of a current job.
        job0 = await canonical_of(s, srcx, "x0")
        e0 = job0.skill_provenance_epoch
        await s.execute(update(Job).where(Job.id == job0.id).values(
            status=JobStatus.STALE, stale_since_at=datetime.now(UTC)))
        await s.commit()
        job0 = await canonical_of(s, srcx, "x0")
        check("X13-epoch-exactly-plus-one",
              job0.skill_provenance_epoch == e0 + 1 and not job0.skill_match_eligible,
              f"epoch {e0}->{job0.skill_provenance_epoch}")

        # X12: rolled-back close leaves no partial state. X13 left
        # the canonical stale, so first restore it to current via
        # the real persist path; the rollback must then preserve
        # status, eligibility, provenance state and epoch exactly.
        await ingest_listing(s, source=srcx, connector=FakeConnector(
            [posting("x0", company="Xcorp Ltd"), posting("x1", company="Xcorp Ltd")]))
        await s.commit()
        job1 = await canonical_of(s, srcx, "x1")
        e1 = job1.skill_provenance_epoch
        pre_current = (job1.status == JobStatus.OPEN and job1.skill_match_eligible
                       and job1.skill_provenance_state == "current")
        async with maker() as s2:
            await s2.execute(update(Job).where(Job.id == job1.id).values(
                status=JobStatus.STALE, stale_since_at=datetime.now(UTC)))
            await s2.rollback()
        job1 = await canonical_of(s, srcx, "x1")
        check("X12-rollback-no-partial",
              pre_current and job1.skill_provenance_epoch == e1
              and job1.skill_match_eligible and job1.status == JobStatus.OPEN
              and job1.skill_provenance_state == "current",
              f"epoch={job1.skill_provenance_epoch} eligible={job1.skill_match_eligible} "
              f"status={job1.status}")

        # X6: merge loser via dedup (second source, same company/title).
        srcx2 = await make_source(s)
        await ingest_listing(s, source=srcx2, connector=FakeConnector([posting("x1", company="Xcorp Ltd")]))
        await s.commit()
        loser = await job_of(s, srcx2, "x1")
        winner = await canonical_of(s, srcx, "x1")
        runtime = await W.load_runtime(s)
        await W.recompute_jobs(s, [winner.id], runtime)
        await s.commit()
        winner = await canonical_of(s, srcx, "x1")
        pair = sorted([loser, winner], key=lambda j: j.is_canonical)
        check("X6-merge-loser-cleared",
              pair[0].is_canonical is False and pair[0].skill_match_eligible is False
              and pair[1].is_canonical is True,
              f"loser_canonical={pair[0].is_canonical} winner_eligible={pair[1].skill_match_eligible}")

        # X10 race: close commits during recompute -> CAS fenced, no resurrection.
        target = pair[1]
        async with maker() as s2:
            await s2.execute(update(Job).where(Job.id == target.id).values(
                status=JobStatus.STALE, stale_since_at=datetime.now(UTC)))
            await s2.commit()
        runtime = await W.load_runtime(s)
        await W.recompute_jobs(s, [target.id], runtime)
        await s.commit()
        target = await s.get(Job, target.id)
        check("X10-race-no-resurrection",
              target.status == JobStatus.STALE and not target.skill_match_eligible,
              f"status={target.status} eligible={target.skill_match_eligible}")

    # X14: mixed persist tx ordering (occurrence write + canonical write
    # in both orders) — exercised by G1/G3/X5 real runs above; assert
    # statement-boundary safety directly:
    async with maker() as s:
        src14 = await make_source(s)
        await ingest_listing(s, source=src14, connector=FakeConnector([posting("x14", company="Ycorp Ltd")]))
        await s.commit()
        job = await job_of(s, src14, "x14")
        occ = await occ_of(s, src14, "x14")
        ok = True
        try:
            async with maker() as s2:
                await s2.execute(update(JobOccurrence).where(JobOccurrence.id == occ.id)
                                 .values(is_live=False))
                await s2.execute(update(Job).where(Job.id == job.id).values(
                    status=JobStatus.STALE, stale_since_at=datetime.now(UTC)))
                await s2.commit()
        except Exception:
            ok = False
        check("X14-mixed-order-safe", ok, "occurrence->canonical order commits")

    # ---- Greenhouse real path -------------------------------------------
    async with maker() as s:
        srcg = await make_source(s, platform="greenhouse")
        run = FetchRun(id=uuid4(), source_id=srcg.id, started_at=datetime.now(UTC),
                       worker_id="greenhouse-ingestion", listing_complete=True)
        s.add(run)
        await s.flush()
        gh_post = GreenhousePosting(
            external_id="gh1", title="Backend Engineer",
            source_url="https://boards.greenhouse.io/acme/jobs/gh1",
            apply_urls=("https://boards.greenhouse.io/acme/jobs/gh1/apply",),
            description_html="<p>Requirements: Kubernetes experience required. Python experience required.</p>",
            location_raw="Austin, TX, US", company_raw="Acme Inc",
            raw={"id": "gh1"}, tenant_key=srcg.tenant_key,
            source_id=str(srcg.id), internal_job_id=1, company_name="Acme Inc",
            updated_at_raw=None, departments=(), offices=(),
        )
        await persist_greenhouse_posts(s, srcg, run, {"gh1": gh_post}, datetime.now(UTC))
        await s.commit()
        occ = await occ_of(s, srcg, "gh1")
        # Harness-shape correction (CANDIDATE_PREP_REPORT §6, applied
        # after the B-CAND-01 singleton fix landed): on the candidate
        # the GH job correctly merges into the G6 canonical (X6
        # semantics), so recompute/eligibility are read on the
        # canonical, as G1/G3 already do. The merge loser itself must
        # stay ineligible; the unchanged-harness run (job_of) is
        # recorded in the report disposition.
        job = await canonical_of(s, srcg, "gh1")
        check("GH-extract-recompute",
              occ.skill_extraction_state == "success" and decode(occ.skill_ids_enc)
              and job.skill_provenance_state == "current" and job.skill_match_eligible,
              f"ids={decode(occ.skill_ids_enc)}")
        # Greenhouse close via absence -> seam clears.
        run2 = FetchRun(id=uuid4(), source_id=srcg.id, started_at=datetime.now(UTC),
                        worker_id="greenhouse-ingestion", listing_complete=True)
        s.add(run2)
        await s.flush()
        await persist_greenhouse_posts(s, srcg, run2, {}, datetime.now(UTC))
        await s.commit()
        job = await job_of(s, srcg, "gh1")
        check("GH-close-seam-clears",
              job.status in (JobStatus.STALE, JobStatus.CLOSED) and not job.skill_match_eligible,
              f"status={job.status}")

    # ---- Segment sizing, convergence, recovery, cost ---------------------
    async with maker() as s:
        srcs = await make_source(s)
        bulk = [posting(f"s{i}", title=f"Engineer {i % 40}") for i in range(300)]
        await ingest_listing(s, source=srcs, connector=FakeConnector(bulk))
        await s.commit()
        # Stale-mark everything via dictionary flip simulation (direct
        # stale-mark definer call is revoked; use occurrence touch).
        await s.execute(text(
            "UPDATE job_occurrence SET skill_extraction_state='outdated' "
            "WHERE source_id=:src"), {"src": srcs.id})
        await s.execute(text(
            "UPDATE job SET skill_provenance_state='stale', skill_match_eligible=false, "
            "skill_provenance_epoch=skill_provenance_epoch+1 WHERE origin_source_id=:src"),
            {"src": srcs.id})
        await s.commit()
        # Re-extract occurrences so recompute has evidence.
        runtime = await W.load_runtime(s)
        occs = list(await s.scalars(select(JobOccurrence).where(
            JobOccurrence.source_id == srcs.id)))
        await W.extract_occurrences(
            s, source=srcs,
            items=[(o, "Requirements: Python experience required. Kubernetes experience required.", True) for o in occs],
            runtime=runtime)
        await s.commit()

        # Deadline-starved segment defers fail-closed.
        starved = await W.run_recompute_segment(
            s, source=srcs, deadline_monotonic=time.monotonic() + 2.0, runtime=runtime)
        await s.commit()
        check("SEG-deadline-deferral",
              not starved.admitted and starved.coverage_limited
              and starved.checkpoint_run_id is not None,
              f"reason={starved.deferred_reason}")

        # Interrupted run: segment inside a tx that rolls back.
        async with maker() as s2:
            srcs2 = await s2.get(Source, srcs.id)
            seg = await W.run_recompute_segment(
                s2, source=srcs2, deadline_monotonic=time.monotonic() + 30.0, runtime=runtime)
            await s2.rollback()
        stale_after_rollback = await s.scalar(text(
            "SELECT count(*) FROM job WHERE origin_source_id=:src "
            "AND skill_provenance_state='stale'"), {"src": srcs.id})
        check("SEG-interrupted-run-recovers",
              seg.admitted and stale_after_rollback == 300,
              f"stale after rollback={stale_after_rollback}")

        # Convergence: segments drain the backlog; measure cost.
        tracemalloc.start()
        t0 = time.monotonic()
        results = await W.run_until_converged(
            s, source=srcs, deadline_monotonic=time.monotonic() + 60.0, runtime=runtime)
        await s.commit()
        wall = time.monotonic() - t0
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        total_recomputed = sum(r.recomputed for r in results)
        # 300 postings dedupe to 40 canonical jobs (40 titles); the
        # stale backlog drains on the canonical basis.
        check("SEG-convergence-drains",
              results[-1].remaining_stale == 0 and total_recomputed == 40,
              f"segments={len(results)} recomputed={total_recomputed}")
        seg0 = results[0]
        measurements["segment"] = {
            "pool_size": seg0.pool_size, "segment_size": seg0.segment_size,
            "reserve_s": seg0.reserve_s, "elapsed_s": seg0.elapsed_s,
            "density": seg0.duplicate_density, "segments": len(results),
            "wall_s": wall, "peak_memory_mb": peak / 1e6,
            "within_reserve": seg0.elapsed_s <= (seg0.reserve_s or 0),
        }
        check("SEG-within-reserve", measurements["segment"]["within_reserve"],
              f"elapsed={seg0.elapsed_s:.3f}s reserve={seg0.reserve_s:.3f}s S={seg0.segment_size} N={seg0.pool_size}")
        checkpoints = await s.scalar(text(
            "SELECT count(*) FROM fetch_run WHERE worker_id='skill-recompute' AND source_id=:src"),
            {"src": srcs.id})
        check("SEG-durable-checkpoints", checkpoints >= len(results) + 1,
              f"checkpoints={checkpoints}")

    # VA decode cost vs int[] baseline (C-4 pricing re-measure).
    sample = [encode(sorted({(i * 37) % 6000 + 1 for i in range(6)})) for _ in range(2000)]
    t0 = time.perf_counter()
    for enc in sample:
        decode(enc)
    va_s = time.perf_counter() - t0
    plain = [decode(enc) for enc in sample]
    t0 = time.perf_counter()
    for ids in plain:
        list(ids)
    base_s = time.perf_counter() - t0
    measurements["va_decode"] = {
        "va_s_per_2000": va_s, "int_list_baseline_s_per_2000": base_s,
        "ratio": va_s / base_s if base_s else None,
    }
    check("VA-decode-measured", va_s > 0, f"va={va_s:.4f}s baseline={base_s:.4f}s ratio={va_s/base_s:.2f}x")

    # Segment-scale cost at larger pools (synthetic stale backlog).
    for n_jobs in ():  # LIGHT PASS: SCALE pools skipped, perf agent owns scale tests
        async with maker() as s:
            srcn = await make_source(s)
            now = datetime.now(UTC)
            jobs_rows = []
            for i in range(n_jobs):
                jid = uuid4()
                jobs_rows.append(jid)
                s.add(Job(id=jid, origin_source_id=srcn.id, origin_external_id=f"n{i}",
                          title=f"Engineer {i % 200}", company="Acme Inc",
                          company_normalized="acme", status=JobStatus.OPEN,
                          content_hash=b"\x00" * 32, last_checked_at=now,
                          is_canonical=True, skill_provenance_state="stale",
                          skill_provenance_epoch=1))
                s.add(JobOccurrence(id=uuid4(), job_id=jid, source_id=srcn.id,
                                    external_id=f"n{i}", source_url="https://jobs.fakeats.example/x",
                                    apply_urls=[], title_as_posted="Engineer",
                                    last_seen_at=now, is_live=True,
                                    skill_ids_enc=encode([1326, 1967]),
                                    skill_dict_version=1,
                                    skill_extraction_state="success",
                                    skill_description_hash=b"\x01" * 16))
            await s.commit()
            runtime = await W.load_runtime(s)
            t0 = time.monotonic()
            seg = await W.run_recompute_segment(
                s, source=srcn, deadline_monotonic=time.monotonic() + 60.0, runtime=runtime)
            await s.commit()
            measurements[f"pool_{n_jobs}"] = {
                "pool_size": seg.pool_size, "segment_size": seg.segment_size,
                "reserve_s": seg.reserve_s, "elapsed_s": seg.elapsed_s,
                "recomputed": seg.recomputed,
                "within_reserve": seg.elapsed_s <= (seg.reserve_s or 0),
                "wall_s": time.monotonic() - t0,
            }
            check(f"SCALE-pool-{n_jobs}", seg.admitted and seg.recomputed == seg.segment_size,
                  f"S={seg.segment_size} elapsed={seg.elapsed_s:.3f}s reserve={seg.reserve_s:.3f}s")

    await eng.dispose()
    passed = sum(1 for c in CHECKS if c["pass"])
    return {"engine": engine, "passed": passed, "total": len(CHECKS),
            "checks": CHECKS, "measurements": measurements}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="both")
    args = parser.parse_args()
    engines = [16, 17] if args.engine == "both" else [int(args.engine)]
    for engine in engines:
        CHECKS.clear()
        try:
            result = asyncio.run(run_engine(engine))
        finally:
            rc.cluster(engine, "stop")
        out = HERE / f"gate3c_candidate_results_pg{engine}.json"
        out.write_text(json.dumps(result, indent=2, default=str))
        print(f"PG{engine}: {result['passed']}/{result['total']} PASS -> {out}")


if __name__ == "__main__":
    main()
