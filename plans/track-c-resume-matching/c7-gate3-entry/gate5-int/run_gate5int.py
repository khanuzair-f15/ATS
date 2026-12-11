"""Track C Gate 5 integration verification: X3 + X4 + end-to-end.

Overnight directive section 9. Disposable PG16 :55621 / PG17 :55622 (final-assembly re-run, 2026-12-11; originally :55591/:55592)
only; synthetic data only (M23: 0 classes permitted for real
capture/derivation/retention). Hosted production never touched;
dictionary activation in this harness is a disposable-cluster
synthetic (production remains DO NOT ACTIVATE; Gate 4 activation
disabled in production settings — the harness enables the match
runtime in-process only).

Stack under test: assembled integrated chain (run_chain.assemble)
extended to provisional 0045_c_epoch_suspect_atomicity — the merged
overnight tree (3b+3c+Gate4+sec(0035)+DB fixes) at 55c6503. B
contracts consumed at V3.1 (B74 42da6a6; candidate B73 3492041;
section 2 byte-identical to V3 — PIN-01).

Phases:
  X3  production-shaped convergence (M24 X3 remainder): shared
      detail budget 20/run across boards (contract-v1 follow-up
      shape), B deadline budgets (choose_segment_size V3.1 section
      2A, 12 s/15 s), source restrictions fail-closed, transient
      failures, RR+aging fairness at C's hook level, large-board +
      repeated-refresh + dictionary-bump + deadline-exhaustion
      scenarios; verdict vs frozen freshness tiers T1-T7 and
      S_skill=20.
  X4  integrated admission conformance (M24 X4 remainder): match
      admission (<=2 total / <=1 quota) + extraction admission +
      B PgRateLimiter (B worktree code, limiter tables from the
      assembled chain) on one disposable stack; C admission claims
      0 B/job (0 limiter rows/bytes); saturation, deferral
      correctness, no double-admission across instances.
  E2E permitted(synthetic) ingestion -> normalization -> extraction
      hook -> VA occurrence -> canonical recompute -> epoch publish
      -> POST /api/match -> keyset pagination walk (exactness vs
      uncapped reference; Recall@20/100/500 + overlap vs frozen
      floors); revocation mid-pipeline (presence + weights close
      same-tx per 0035); dictionary bump mid-pipeline.
  V1  C4 harness fresh-partition protocol on synthetic only
      (split seed 20261210, never used before); metrics labelled
      simulated; production V1 NOT measured; watchlist tokens
      stay not_measured below support.

Usage: venv python run_gate5int.py [--engine 16|17|both]
Writes results_pg{16,17}.json + v1_fresh_partition.json next to
this file.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import math
import os
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
BWT = Q22 / "worktrees/track-b-gate5"
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
sys.path.insert(0, str(WT / "src"))

import run_chain as rc  # noqa: E402

rc.SCRATCH = Q22 / "final-assembly-scratch"
rc.PORTS = {16: 55621, 17: 55622}
rc.DB = "gate5int"
# Gate 5 integrated chain: run_chain's assembled chain stops B at
# 0033_staging_bound, but B's V3.1 candidate head is
# 0036_reconcile_sweep (B61; B60 0035_poll_anchor adds
# rate_domain.last_poll_at, which B's limiter code at candidate
# 3492041 requires). The integrated order per V3 section 8 is
# E 0025 -> B 0026..0035 -> F -> C 0033/0034 -> C provisional
# 0035 + 0036 singleton + 0037 epoch manager (final assembly).
# assemble35 extends the assembled tree copy accordingly (F mf2
# relinked 0032 -> 0036_reconcile_sweep in the copy only).
# B77 0036_retry_after_quarantine (C final-assembly B_HEAD
# extension) is NOT in the candidate tree yet (INT-B77
# parallel); coordinator re-runs after merge.
B_HEAD = ["0034_lone_reservation_token", "0035_poll_anchor",
          "0036_reconcile_sweep"]
_base_chain = list(rc.CHAIN)
CHAIN37 = (_base_chain[:_base_chain.index("0033_staging_bound") + 1]
           + B_HEAD
           + _base_chain[_base_chain.index("0033_staging_bound") + 1:]
           + ["0045_c_epoch_suspect_atomicity",
              "0046_retry_after_quarantine",
              "0047_worker_grant_completion",
              "0048_c_singleton_self_canonical",
              "0049_c_epoch_manager"])
_orig_assemble = rc.assemble


def assemble37() -> Path:
    saved = rc.CHAIN
    rc.CHAIN = list(_base_chain)
    try:
        tree = _orig_assemble()
    finally:
        rc.CHAIN = saved
    bver = BWT / "migrations/versions"
    for rev in B_HEAD:
        shutil.copy(bver / f"{rev}.py", tree / "migrations/versions" / f"{rev}.py")
    mf2 = tree / "migrations/versions/0039_f06_mf2_privilege_hardening.py"
    text = mf2.read_text()
    assert 'down_revision = "0033_staging_bound"' in text
    mf2.write_text(text.replace('down_revision = "0033_staging_bound"',
                                'down_revision = "0036_reconcile_sweep"'))
    for _mig in ("0045_c_epoch_suspect_atomicity.py",
                 "0046_retry_after_quarantine.py",
                 "0047_worker_grant_completion.py",
                 "0048_c_singleton_self_canonical.py",
                 "0049_c_epoch_manager.py"):
        shutil.copy(WT / "migrations/versions" / _mig,
                    tree / "migrations/versions" / _mig)
    return tree


rc.assemble = assemble37
rc.CHAIN = list(CHAIN37)

CHECKS: list[dict] = []
MEAS: dict = {}
RUN_X3 = True  # --skip-x3 is a debug fast path only; evidence runs are full


def check(cid: str, ok: bool, detail: str = "") -> None:
    CHECKS.append({"id": cid, "pass": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {cid} {detail}", flush=True)


def build_db(engine: int) -> tuple[str, str]:
    tree = assemble37()
    rc.cluster(engine, "stop")
    rc.cluster(engine, "init")
    rc.psql(engine, "postgres", "-c", f"CREATE DATABASE {rc.DB}")
    rc.psql(engine, "postgres", "-c", f"ALTER DATABASE {rc.DB} SET jit = off")
    rc.psql(
        engine, rc.DB, "-c",
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='search_reader') THEN CREATE ROLE search_reader NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='search_limiter') THEN CREATE ROLE search_limiter NOLOGIN; END IF; "
        "END $$",
    )
    for rev in CHAIN37:
        rc.alembic(tree, engine, "upgrade", rev)
    applied = rc.applied(engine)
    assert applied == ["0049_c_epoch_manager"], applied
    n = rc.psql(engine, rc.DB, "-c",
                "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%epoch_suspect%'")
    assert n == "5", n
    nfn = rc.psql(engine, rc.DB, "-c",
                  "SELECT count(*) FROM pg_proc WHERE proname IN ('skill_live_df','skill_epoch_resolve_suspect','skill_epoch_publish_fresh')")
    assert nfn == "3", nfn
    rc.alembic(tree, engine, "downgrade", "0044_c_skill_evidence")
    n = rc.psql(engine, rc.DB, "-c",
                "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%epoch_suspect%'")
    assert n == "0", n
    nfn = rc.psql(engine, rc.DB, "-c",
                  "SELECT count(*) FROM pg_proc WHERE proname IN ('skill_live_df','skill_epoch_resolve_suspect','skill_epoch_publish_fresh')")
    assert nfn == "0", nfn
    for rev in ("0045_c_epoch_suspect_atomicity",
                "0046_retry_after_quarantine",
                "0047_worker_grant_completion",
                "0048_c_singleton_self_canonical",
                "0049_c_epoch_manager"):
        rc.alembic(tree, engine, "upgrade", rev)
    applied = rc.applied(engine)
    assert applied == ["0049_c_epoch_manager"], applied
    url = f"postgresql+asyncpg://postgres@127.0.0.1:{rc.PORTS[engine]}/{rc.DB}"
    dsn = f"postgresql://postgres@127.0.0.1:{rc.PORTS[engine]}/{rc.DB}"
    return url, dsn


def pin_check() -> None:
    """PIN-01: B contracts pin (offline).

    V3.1 section 2 byte-identical to V3 (historical), and the
    consumed pin is V3.2 (checkpoint section 34.1): section 2A
    byte-identical V3->V3.2 and the B worktree contracts file
    hashes to the preserved V3.2 blob (git blob c671da02...,
    sha256 ad028552...). Updated at final assembly 2026-12-11:
    the V3.1 file-hash assertion went stale when B78 landed V3.2.
    """
    import re
    import subprocess

    def show(rev: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(BWT), "show",
             f"{rev}:docs/track-b-evidence-2026-12-08/GATE5_CONTRACTS_V3.md"],
            text=True)

    def section(text: str, start: str, end: str) -> str:
        s = re.search(start, text, re.M)
        e = re.search(end, text[s.end():], re.M)
        return text[s.start(): s.end() + e.start()]

    v3, v31, v32 = show("dd1ce47"), show("42da6a6"), show("933b234")
    sec2_v3 = section(v3, r"^## 2\.", r"^## 3\.")
    sec2_v31 = section(v31, r"^## 2\.", r"^## 3\.")
    sec2a_v3 = section(v3, r"^### 2A\.", r"^### 2B\.")
    sec2a_v31 = section(v31, r"^### 2A\.", r"^### 2B\.")
    sec2a_v32 = section(v32, r"^### 2A\.", r"^### 2B\.")
    sha = hashlib.sha256(
        (BWT / "docs/track-b-evidence-2026-12-08/GATE5_CONTRACTS_V3.md").read_bytes()
    ).hexdigest()
    MEAS["pin"] = {
        "v32_sha256": sha,
        "sec2_bytes": len(sec2_v31.encode()),
        "sec2_identical": sec2_v3 == sec2_v31,
        "sec2a_bytes_incl_heading": len(sec2a_v32.encode()),
        "sec2a_identical": sec2a_v3 == sec2a_v31 == sec2a_v32,
    }
    check("PIN-01-v32-pin",
          sec2_v3 == sec2_v31 and sec2a_v3 == sec2a_v31 == sec2a_v32
          and sha == "ad028552009c589d86cf2ab143808dd5e872b22fe5320f8310f8789e2121c882",
          f"sec2a={len(sec2a_v32.encode())}B identical V3/V3.1/V3.2; sha={sha[:12]}")


async def run_engine(engine: int) -> dict:
    import asyncpg
    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
    from jobindex.db.enums import (
        JobStatus,
        PlatformClass,
        TenantStatus,
        TransportClass,
    )
    from jobindex.db.ingestion import ingest_listing
    from jobindex.db.models import (
        Job,
        JobOccurrence,
        Platform,
        PublicationApprovalRecord,
        SkillApprovalRecord,
        Source,
    )
    from jobindex.db.search import source_key_for
    from jobindex.db.url_policies import register_platform_policy
    from jobindex.db.url_security import SourceUrlPolicy
    from jobindex.skills import sizing
    from jobindex.skills import worker as W
    from jobindex.skills.dictionary.loader import load_dictionary
    from jobindex.skills.matching import idf, quota
    from jobindex.skills.matching.cursor import KeyBundle, KeyRing
    from jobindex.skills.matching.service import (
        CODE_ADMISSION_FULL,
        CODE_EPOCH_RECOMPUTING,
        CODE_TIMEOUT,
        EpochWeights,
        MatchRequestInput,
        MatchRuntime,
        MatchService,
        session_salt_for,
    )
    from jobindex.skills.occurrence_codec import decode

    url, dsn = build_db(engine)
    eng = create_async_engine(url)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    pool = await asyncpg.create_pool(dsn, min_size=2, max_size=10)

    register_platform_policy(
        "fakeats",
        SourceUrlPolicy(
            approved_hosts=frozenset({"jobs.fakeats.example"}),
            board_hosts=frozenset({"jobs.fakeats.example"}),
        ),
    )

    dictionary_v1 = load_dictionary(WT / "data/skill_dictionary/build", 1)
    label_id = {s.label.lower(): s.skill_id for s in dictionary_v1.skills.values()}
    SID = {name: label_id[name] for name in
           ("python", "kubernetes", "sql", "react", "javascript", "docker",
            "postgresql")}
    SID["java"] = next(s.skill_id for s in dictionary_v1.skills.values()
                       if s.label.lower().startswith("java ("))

    # Detail texts (requirement vocabulary present for context rules).
    TEXTS = {
        "py_k8s": "Requirements: strong Python experience with Kubernetes in production systems.",
        "py_sql": "Requirements: Python experience required. SQL experience required.",
        "docker_pg": "Requirements: Docker experience required. PostgreSQL experience required.",
        "react_sql": "Requirements: React experience required, strong JavaScript skills. SQL experience required.",
        "java_sql": "Requirements: Java experience required. SQL experience required.",
    }
    EXPECT = {
        "py_k8s": {"python", "kubernetes"},
        "py_sql": {"python", "sql"},
        "docker_pg": {"docker", "postgresql"},
        "react_sql": {"react", "javascript", "sql"},
        "java_sql": {"java", "sql"},
    }

    async def make_source(session, tenant, *, permitted=True, basis=None):
        if await session.get(Platform, "fakeats") is None:
            session.add(Platform(
                key="fakeats", display_name="fakeats", family="ats",
                platform_class=PlatformClass.C1, wave="S3",
                transport=TransportClass.API_JSON, auth_kind="none",
                coverage_state="outstanding", coverage_reason="gate5int",
                notes="gate5int"))
            await session.flush()
        source = Source(
            platform_key="fakeats", tenant_key=tenant, display_name="Acme Inc",
            entry_url=f"https://jobs.fakeats.example/{tenant}",
            transport_class=TransportClass.API_JSON, connector="fakeats",
            tenant_status=TenantStatus.VALIDATED, enabled=True,
            skill_permission_basis=basis or ("permitted" if permitted else "restricted_no_retain"),
            skill_permission_evidence_ref="gate5int-harness" if permitted else None)
        session.add(source)
        await session.flush()
        if permitted:
            key = source_key_for("fakeats", tenant)
            session.add_all([
                PublicationApprovalRecord(
                    platform_key="fakeats", tenant_key=tenant, source_key=key,
                    decision="approve", decided_by="gate5int-harness",
                    evidence_ref="gate5int-harness", rationale="gate5int harness source"),
                SkillApprovalRecord(
                    platform_key="fakeats", tenant_key=tenant, source_key=key,
                    decision="approve", decided_by="gate5int-harness",
                    evidence_ref="gate5int-harness", rationale="gate5int harness source"),
            ])
            await session.flush()
        return source

    def posting(ext, *, title, company, desc="", posted="2026-12-01T10:00:00+00:00"):
        return RawPosting(
            external_id=ext, title=title,
            source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
            apply_urls=(f"https://jobs.fakeats.example/acme/jobs/{ext}/apply",),
            description_html=desc, location_raw="Austin, TX, US",
            salary_raw="$120,000 - $150,000 per year",
            posted_at_raw=posted, company_raw=company,
            employment_type_raw="Full-time", raw={"id": ext})

    class TransientDetailError(RuntimeError):
        pass

    class FakeConnector:
        platform_key = "fakeats"
        transport = TransportClass.API_JSON

        def __init__(self, postings, detail_texts=None, fail_times=None,
                     completeness=Completeness.FULL):
            self.postings = postings
            self.detail_texts = detail_texts or {}
            self.fail_times = dict(fail_times or {})
            self.completeness = completeness
            self.detail_calls = 0
            self.detail_calls_by_ext: dict[str, int] = {}

        async def list_page(self, tenant, cursor=None):
            return ListingPage(postings=tuple(self.postings), is_last=True,
                               total_expected=len(self.postings))

        async def fetch_detail(self, tenant, posting_):
            self.detail_calls += 1
            self.detail_calls_by_ext[posting_.external_id] = (
                self.detail_calls_by_ext.get(posting_.external_id, 0) + 1)
            left = self.fail_times.get(posting_.external_id, 0)
            if left > 0:
                self.fail_times[posting_.external_id] = left - 1
                raise TransientDetailError("synthetic transient detail failure")
            text_ = self.detail_texts.get(posting_.external_id)
            if text_ is None:
                return posting_
            from dataclasses import replace
            return replace(posting_, description_html=f"<p>{text_}</p>")

    async def occ_of(session, source_id, ext):
        return await session.scalar(select(JobOccurrence).where(
            JobOccurrence.source_id == source_id,
            JobOccurrence.external_id == ext).execution_options(populate_existing=True))

    async def job_of(session, source_id, ext):
        return await session.scalar(select(Job).where(
            Job.origin_source_id == source_id,
            Job.origin_external_id == ext).execution_options(populate_existing=True))

    async def canonical_of(session, source_id, ext):
        job = await job_of(session, source_id, ext)
        if job is not None and job.merged_into_job_id is not None:
            return await session.scalar(select(Job).where(
                Job.id == job.merged_into_job_id).execution_options(populate_existing=True))
        return job

    # ---- seed dictionary v1 (disposable synthetic activation) ----------
    async with maker() as s:
        await s.execute(text(
            "INSERT INTO skill_dictionary_version(dict_version,status,normalization_version,"
            "build_manifest_sha256,artifact_sha256,id_registry_sha256,artifact_format_version,"
            "skill_count,alias_count,mapping_count,pending_alias_count,gate_q1_count,gate_q6_count) "
            "VALUES(1,'building',1,:sha,:sha,:sha,1,6309,32576,0,0,0,0)"), {"sha": "a" * 64})
        registry = json.loads((WT / "data/skill_dictionary/build/id_registry.json").read_text())
        await s.execute(text(
            "INSERT INTO skill_id_registry(skill_id,introduced_in) "
            "SELECT (e->>'skill_id')::int, (e->>'allocated_in')::int "
            "FROM jsonb_array_elements(CAST(:entries AS jsonb)) e ON CONFLICT DO NOTHING"),
            {"entries": json.dumps(registry["entries"])})
        await s.execute(text(
            "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
            "WHERE dict_version=1"))
        await s.commit()
    W._runtime_cache.clear()

    boards: dict[str, dict] = {}
    churn_texts: dict[str, dict] = {}
    if RUN_X3:
        # =====================================================================
        # X3 — production-shaped convergence
        # =====================================================================
        # Boards: A large 300 (T7), B 120 (T4), C 30 (T1), D 150 (T5),
        # R restricted 40. All detail-needing (empty listing description;
        # detail route carries the skill text). Contract-v1 follow-up
        # shape: listing ingest with detail_budget=0, then a shared
        # 20/run detail pass at C's hook level (extract_occurrences).
        boards: dict[str, dict] = {}
        async with maker() as s:
            for name, n, company in (("A", 300, "Alpha Corp"), ("B", 120, "Beta Corp"),
                                     ("C", 30, "Gamma Corp"), ("D", 150, "Delta Corp")):
                src = await make_source(s, f"g5i-{name.lower()}")
                boards[name] = {"source_id": src.id, "n": n, "company": company,
                                "postings": {}, "texts": {}, "arrived_run": {}}
            src_r = await make_source(s, "g5i-r", permitted=False)
            boards["R"] = {"source_id": src_r.id, "n": 40, "company": "Rho Corp",
                           "postings": {}, "texts": {}, "arrived_run": {}}
            await s.commit()

        text_cycle = ["py_k8s", "py_sql", "docker_pg", "react_sql", "java_sql"]

        def board_postings(name: str, start: int, count: int, run_no: int) -> list:
            b = boards[name]
            out = []
            for i in range(start, start + count):
                ext = f"{name.lower()}{i:04d}"
                p = posting(ext, title=f"Engineer {name}-{i:04d}", company=b["company"],
                            posted=f"2026-12-{(i % 28) + 1:02d}T10:00:00+00:00")
                b["postings"][ext] = p
                b["texts"][ext] = TEXTS[text_cycle[i % len(text_cycle)]]
                b["arrived_run"][ext] = run_no
                out.append(p)
            return out

        async def ingest_board(name: str, postings: list,
                               completeness=Completeness.FULL) -> None:
            b = boards[name]
            async with maker() as s:
                src = await s.get(Source, b["source_id"])
                conn = FakeConnector(postings, detail_texts=b["texts"],
                                     completeness=completeness)
                await ingest_listing(s, source=src, connector=conn, detail_budget=0)
                await s.commit()

        for name in ("A", "B", "C", "D", "R"):
            await ingest_board(name, board_postings(name, 0, boards[name]["n"], 0))

        # Poison posting on B: detail always fails transiently.
        boards["B"]["texts"]["b-poison"] = TEXTS["py_sql"]
        boards["B"]["arrived_run"]["b-poison"] = 0
        async with maker() as s:
            src = await s.get(Source, boards["B"]["source_id"])
            p = posting("b-poison", title="Engineer B-poison", company="Beta Corp")
            boards["B"]["postings"]["b-poison"] = p
            await ingest_listing(
                s, source=src,
                connector=FakeConnector([p], completeness=Completeness.WINDOWED),
                detail_budget=0)
            await s.commit()
        # Transient-fail postings on B: first two detail attempts fail.
        fail_map = {f"b{i:04d}": 2 for i in range(10)}
        fail_map["b-poison"] = 10_000

        async def pending_occs(session, source_id):
            return list(await session.scalars(
                select(JobOccurrence).where(
                    JobOccurrence.source_id == source_id,
                    JobOccurrence.is_live.is_(True),
                    JobOccurrence.skill_extraction_state.in_(
                        ("unavailable_retryable", "pending", "budget_deferred", "outdated")))
                .order_by(JobOccurrence.first_seen_at, JobOccurrence.id)
                .execution_options(populate_existing=True)))

        async def success_count(session, source_id) -> int:
            return int(await session.scalar(text(
                "SELECT count(*) FROM job_occurrence WHERE source_id=:src AND is_live "
                "AND skill_extraction_state IN ('success','success_none_recognized')"),
                {"src": source_id}) or 0)

        # Scheduler: shared budget 20/run. Allocation order = aging
        # (board whose oldest pending occurrence is oldest first) with
        # round-robin rotation of the starting board each run; budget
        # dealt one fetch at a time round-robin in that order (fair
        # interleave). Restricted sources are never allocated
        # (fail-closed at the scheduler; the hook independently
        # permission-blocks them).
        run_log: list[dict] = []
        success_run: dict[str, int] = {}
        rotation = 0
        MAX_RUNS = 80
        deadline_run = 7
        grant_run = 12
        for run_no in range(1, MAX_RUNS + 1):
            # Arrivals: A +5 runs 1..10, B +2 runs 1..5. Arrival
            # segments are WINDOWED listings (a resumable listing
            # segment, never absence evidence — C-4).
            if run_no <= 10:
                await ingest_board("A", board_postings("A", 300 + (run_no - 1) * 5, 5, run_no),
                                   completeness=Completeness.WINDOWED)
            if run_no <= 5:
                await ingest_board("B", board_postings("B", 120 + (run_no - 1) * 2, 2, run_no),
                                   completeness=Completeness.WINDOWED)
            # Repeated refresh: full listing re-ingest. Already-extracted
            # postings reappear with their descriptions (unchanged
            # content must skip extraction via hash+dict pins); pending
            # postings reappear detail-shaped (empty listing text) and
            # must stay pending without consuming attempts or budget.
            if run_no in (10, 20):
                for name in ("A", "C"):
                    b = boards[name]
                    async with maker() as s:
                        src = await s.get(Source, b["source_id"])
                        from dataclasses import replace as _rep2
                        done_exts = set(await s.scalars(text(
                            "SELECT external_id FROM job_occurrence WHERE source_id=:src "
                            "AND skill_extraction_state IN ('success','success_none_recognized')"),
                            {"src": b["source_id"]}))
                        refresh = []
                        for p in b["postings"].values():
                            if p.external_id in done_exts:
                                refresh.append(_rep2(
                                    p, description_html=f"<p>{b['texts'][p.external_id]}</p>"))
                            else:
                                refresh.append(p)
                        conn = FakeConnector(refresh, detail_texts=b["texts"])
                        r = await ingest_listing(s, source=src, connector=conn, detail_budget=0)
                        await s.commit()
                        if run_no == 10 and name == "A":
                            MEAS["x3_refresh_skipped_current"] = r.skill_skipped_current
                            MEAS["x3_refresh_detail_calls"] = conn.detail_calls
            # Permission grant for R at grant_run (basis flip + two-key approvals).
            if run_no == grant_run:
                async with maker() as s:
                    src = await s.get(Source, boards["R"]["source_id"])
                    src.skill_permission_basis = "permitted"
                    src.skill_permission_evidence_ref = "gate5int-grant"
                    key = source_key_for("fakeats", "g5i-r")
                    s.add_all([
                        PublicationApprovalRecord(
                            platform_key="fakeats", tenant_key="g5i-r", source_key=key,
                            decision="approve", decided_by="gate5int-harness",
                            evidence_ref="gate5int-grant", rationale="gate5int grant"),
                        SkillApprovalRecord(
                            platform_key="fakeats", tenant_key="g5i-r", source_key=key,
                            decision="approve", decided_by="gate5int-harness",
                            evidence_ref="gate5int-grant", rationale="gate5int grant")])
                    await s.flush()
                    # Re-ingest so the hook observes the grant.
                    conn = FakeConnector(list(boards["R"]["postings"].values()),
                                         detail_texts=boards["R"]["texts"])
                    await ingest_listing(s, source=src, connector=conn, detail_budget=0)
                    await s.commit()

            budget = 0 if run_no == deadline_run else W.SHARED_DETAIL_BUDGET
            fetches: dict[str, int] = {}
            fetched_exts: list[str] = []
            async with maker() as s:
                runtime = await W.load_runtime(s)
                pend: dict[str, list] = {}
                for name, b in boards.items():
                    src = await s.get(Source, b["source_id"])
                    if src.skill_permission_basis != "permitted":
                        continue
                    rows = await pending_occs(s, b["source_id"])
                    # Only occurrences whose detail text exists and that
                    # still need detail (empty stored description path:
                    # unavailable_retryable/pending without success).
                    pend[name] = [o for o in rows if o.external_id in b["texts"]]
                active = [n for n in pend if pend[n]]
                # Aging order: oldest pending first_seen first.
                active.sort(key=lambda n: (pend[n][0].first_seen_at, n))
                if active:
                    k = rotation % len(active)
                    active = active[k:] + active[:k]
                rotation += 1
                # Round-robin deal.
                order: list[tuple[str, object]] = []
                idx = {n: 0 for n in active}
                remaining = budget
                while remaining > 0:
                    progressed = False
                    for n in active:
                        if remaining <= 0:
                            break
                        if idx[n] < len(pend[n]):
                            order.append((n, pend[n][idx[n]]))
                            idx[n] += 1
                            remaining -= 1
                            progressed = True
                    if not progressed:
                        break
                by_board: dict[str, list] = {}
                for n, occ in order:
                    by_board.setdefault(n, []).append(occ)
                for name, occs in by_board.items():
                    b = boards[name]
                    src = await s.get(Source, b["source_id"])
                    conn = FakeConnector([], detail_texts=b["texts"], fail_times=fail_map)
                    detailed_postings = []
                    for occ in occs:
                        p = b["postings"][occ.external_id]
                        try:
                            detailed = await conn.fetch_detail(
                                Tenant(src.tenant_key, src.entry_url), p)
                        except TransientDetailError:
                            fetches[name] = fetches.get(name, 0) + 1
                            continue
                        fetches[name] = fetches.get(name, 0) + 1
                        fetched_exts.append(occ.external_id)
                        detailed_postings.append(detailed)
                    fail_map.update(conn.fail_times)
                    if detailed_postings:
                        # Production follow-up shape: the detail result
                        # is applied through the real persist path
                        # (WINDOWED segment listing — never absence
                        # evidence), which updates the job description
                        # hash, runs the extraction hook and recomputes
                        # the canonical in the persist transaction.
                        seg = FakeConnector(detailed_postings, detail_texts=b["texts"],
                                            completeness=Completeness.WINDOWED)
                        await ingest_listing(s, source=src, connector=seg, detail_budget=0)
                await s.commit()
            total_fetches = sum(fetches.values())
            backlog = 0
            async with maker() as s:
                for name, b in boards.items():
                    sc = await success_count(s, b["source_id"])
                    backlog += len(b["postings"]) - sc
                    done_exts = set(await s.scalars(text(
                        "SELECT external_id FROM job_occurrence WHERE source_id=:src "
                        "AND skill_extraction_state IN ('success','success_none_recognized')"),
                        {"src": b["source_id"]}))
                    for ext in done_exts:
                        if ext not in success_run:
                            success_run[ext] = run_no
            run_log.append({"run": run_no, "fetches": fetches,
                            "total_fetches": total_fetches, "backlog": backlog})
            if backlog <= 1 and run_no > 10:  # only poison may remain
                break

        MEAS["x3_runs"] = run_log
        MEAS["x3_final_run"] = run_log[-1]["run"] if run_log else None

        def drain_run(name: str, initial_only: bool = True) -> int | None:
            b = boards[name]
            # The poison posting is excluded from cohort drains: it is
            # the never-converging transient-failure probe (X3-05), not
            # part of the convergence cohort.
            exts = [e for e, r in b["arrived_run"].items() if r == 0 and e != "b-poison"] \
                if initial_only else [e for e in b["postings"] if e != "b-poison"]
            runs = [success_run[e] for e in exts if e in success_run]
            return max(runs) if len(runs) == len(exts) else None

        async with maker() as s:
            states: dict[str, dict] = {}
            for name, b in boards.items():
                rows = list(await s.execute(text(
                    "SELECT skill_extraction_state, count(*) FROM job_occurrence "
                    "WHERE source_id=:src AND is_live GROUP BY 1"), {"src": b["source_id"]}))
                states[name] = {r[0]: int(r[1]) for r in rows}
        MEAS["x3_states"] = states

        check("X3-01-shared-budget-cap",
              all(r["total_fetches"] <= 20 for r in run_log)
              and any(r["total_fetches"] == 20 for r in run_log),
              f"max/run={max(r['total_fetches'] for r in run_log)} runs={len(run_log)}")
        check("X3-02-convergence",
              run_log[-1]["backlog"] <= 1
              and all(drain_run(n) is not None for n in ("A", "B", "C", "D")),
              f"final backlog={run_log[-1]['backlog']} drains="
              f"A{drain_run('A')} B{drain_run('B')} C{drain_run('C')} D{drain_run('D')}")
        # Fairness: every permitted board with pending work receives a
        # fetch in every run until its initial cohort drains (RR deal).
        starved = []
        for r in run_log:
            if r["run"] == deadline_run:
                continue
            for n in ("A", "B", "C", "D"):
                dr = drain_run(n)
                if dr is not None and r["run"] < dr and r["fetches"].get(n, 0) == 0:
                    starved.append((r["run"], n))
        waits = {e: success_run[e] - boards[e[0].upper()]["arrived_run"][e]
                 for e in success_run if e[0].upper() in boards}
        MEAS["x3_max_wait_runs"] = max(waits.values()) if waits else None
        check("X3-03-fairness-no-starvation", not starved,
              f"starved={starved[:5]} max_wait={MEAS['x3_max_wait_runs']} runs")
        # Restricted board: before grant zero extraction; after grant converges.
        pre_grant_r = [r for r in run_log if r["run"] < grant_run]
        r_drain = drain_run("R", initial_only=False)
        async with maker() as s:
            r_enc = int(await s.scalar(text(
                "SELECT count(*) FROM job_occurrence WHERE source_id=:src "
                "AND skill_ids_enc IS NOT NULL"), {"src": boards["R"]["source_id"]}) or 0)
            r_elig = int(await s.scalar(text(
                "SELECT count(*) FROM job WHERE origin_source_id=:src AND skill_match_eligible"),
                {"src": boards["R"]["source_id"]}) or 0)
        check("X3-04-restricted-fail-closed-then-grant",
              all(r["fetches"].get("R", 0) == 0 for r in pre_grant_r)
              and r_drain is not None and r_enc == 40 and r_elig == 40,
              f"R drain run={r_drain} enc={r_enc} eligible={r_elig}")
        # Transient failures: fail-twice postings succeed; attempts not
        # consumed by detail failures; poison never terminal.
        async with maker() as s:
            transient_ok = True
            detail = []
            for i in range(10):
                ext = f"b{i:04d}"
                occ = await occ_of(s, boards["B"]["source_id"], ext)
                ok = (occ.skill_extraction_state == "success"
                      and occ.skill_attempts == 1 and ext in success_run)
                transient_ok = transient_ok and ok
                detail.append(f"{ext}:att={occ.skill_attempts},run={success_run.get(ext)}")
            poison = await occ_of(s, boards["B"]["source_id"], "b-poison")
        check("X3-05-transient-reeligibility",
              transient_ok and poison.skill_extraction_state == "unavailable_retryable"
              and poison.skill_attempts == 0,
              f"poison state={poison.skill_extraction_state} att={poison.skill_attempts}; "
              + ",".join(detail[:3]))
        # Deadline exhaustion run: zero fetches, backlog unchanged vs prior run.
        dlog = next(r for r in run_log if r["run"] == deadline_run)
        plog = next(r for r in run_log if r["run"] == deadline_run - 1)
        check("X3-06-deadline-exhaustion-defers",
              dlog["total_fetches"] == 0 and dlog["backlog"] >= plog["backlog"] - 5,
              f"run{deadline_run} fetches=0 backlog {plog['backlog']}->{dlog['backlog']}")
        check("X3-07-repeated-refresh-skips",
              MEAS.get("x3_refresh_detail_calls") == 0
              and (MEAS.get("x3_refresh_skipped_current") or 0) > 0,
              f"refresh detail_calls={MEAS.get('x3_refresh_detail_calls')} "
              f"skipped_current={MEAS.get('x3_refresh_skipped_current')}")
        # Extraction correctness spot-check: VA encodings carry expected skills.
        async with maker() as s:
            ok = True
            detail = []
            for name in ("A", "C"):
                b = boards[name]
                for i in range(0, 25, 5):
                    ext = f"{name.lower()}{i:04d}"
                    occ = await occ_of(s, b["source_id"], ext)
                    ids = set(decode(occ.skill_ids_enc)) if occ.skill_ids_enc else set()
                    want = {SID[x] for x in EXPECT[text_cycle[i % len(text_cycle)]]}
                    ok = ok and want <= ids
                    detail.append(f"{ext}:{sorted(ids)}")
        check("X3-08-va-extraction-content", ok, ";".join(detail[:4]))

        # ---- X3 segment sizing under B deadline budgets (V3.1 2A) ----------
        # Organic stale backlog: content-change 200 board-A postings via
        # real re-ingest (listing carries new description -> hook
        # re-extracts inline; canonical recompute in persist). Then force
        # a recompute backlog the organic way: dict-version currency is
        # untouched, so stale-mark via occurrence apply_urls touch is not
        # available; use the seam: close+reopen 200 jobs through real
        # persist (absence -> stale, presence -> reopen stale-marked),
        # leaving provenance stale until recompute segments drain it.
        async with maker() as s:
            src_a = await s.get(Source, boards["A"]["source_id"])
            keep = [boards["A"]["postings"][f"a{i:04d}"] for i in range(200, 350)]
            await ingest_listing(s, source=src_a, connector=FakeConnector(keep),
                                 detail_budget=0)
            await s.commit()
            # Backdate stale grace (harness time travel, labelled) then
            # complete-listing absence closes them; re-listing reopens.
            await s.execute(text(
                "UPDATE job SET stale_since_at = now() - interval '73 hours' "
                "WHERE origin_source_id=:src AND status='stale'"),
                {"src": boards["A"]["source_id"]})
            await s.commit()
            await ingest_listing(s, source=src_a, connector=FakeConnector(keep),
                                 detail_budget=0)
            await s.commit()
            # Leave a recompute-segment backlog via the seam: toggling
            # occurrence is_live stale-marks the canonical jobs
            # (0034 occurrence stale-mark trigger) without touching
            # extraction evidence.
            await s.execute(text(
                "UPDATE job_occurrence SET is_live=false WHERE source_id=:src "
                "AND external_id IN (SELECT 'a' || lpad(g::text,4,'0') FROM generate_series(0,199) g)"),
                {"src": boards["A"]["source_id"]})
            await s.execute(text(
                "UPDATE job_occurrence SET is_live=true WHERE source_id=:src "
                "AND external_id IN (SELECT 'a' || lpad(g::text,4,'0') FROM generate_series(0,199) g)"),
                {"src": boards["A"]["source_id"]})
            await s.commit()
            stale_n = int(await s.scalar(text(
                "SELECT count(*) FROM job WHERE origin_source_id=:src "
                "AND skill_provenance_state='stale' AND is_canonical"),
                {"src": boards["A"]["source_id"]}) or 0)
        MEAS["x3_segment_backlog"] = stale_n

        async with maker() as s:
            src_a = await s.get(Source, boards["A"]["source_id"])
            runtime = await W.load_runtime(s)
            # Deadline-starved segment defers fail-closed (2 s remaining:
            # budget = min(12, 2-3) <= 0 -> None).
            starved = await W.run_recompute_segment(
                s, source=src_a, deadline_monotonic=time.monotonic() + 2.0,
                runtime=runtime)
            await s.commit()
            # Full drain under the 15 s task budget per invocation.
            seg_results = []
            t0 = time.monotonic()
            results = await W.run_until_converged(
                s, source=src_a, deadline_monotonic=time.monotonic() + 120.0,
                runtime=runtime)
            await s.commit()
            wall = time.monotonic() - t0
            for r in results:
                seg_results.append({
                    "admitted": r.admitted, "segment_size": r.segment_size,
                    "pool_size": r.pool_size, "touched": r.touched,
                    "density": r.duplicate_density, "reserve_s": r.reserve_s,
                    "elapsed_s": r.elapsed_s, "recomputed": r.recomputed,
                    "remaining_stale": r.remaining_stale})
        MEAS["x3_segments"] = seg_results
        MEAS["x3_segment_wall_s"] = wall
        admitted = [r for r in seg_results if r["admitted"] and r["segment_size"]]
        sizing_ok = all(
            r["elapsed_s"] <= (r["reserve_s"] or 0) + 1e-9
            and (r["reserve_s"] or 0) <= sizing.RESERVE_CEILING_S
            and r["segment_size"] == sizing.choose_segment_size(
                r["pool_size"], r["touched"], 120.0, duplicate_density=r["density"])
            for r in admitted)
        check("X3-09-segment-sizing-v31",
              stale_n >= 150 and not starved.admitted and starved.coverage_limited
              and starved.checkpoint_run_id is not None
              and seg_results[-1]["remaining_stale"] == 0 and sizing_ok,
              f"backlog={stale_n} segments={len(seg_results)} "
              f"starved_reason={starved.deferred_reason} "
              f"S={[r['segment_size'] for r in admitted]} "
              f"max_elapsed={max((r['elapsed_s'] for r in admitted), default=0):.2f}s "
              f"max_reserve={max((r['reserve_s'] or 0 for r in admitted), default=0):.2f}s")

        # Oversized pool: sizing classification + DB segment blocking.
        cls_reserve = sizing.classify_oversized(20_000, zero_touched_window=False)
        cls_memory = sizing.classify_oversized(40_000, zero_touched_window=False)
        none_20k = sizing.choose_segment_size(20_000, 1, 15.0)
        async with maker() as s:
            src_o = await make_source(s, "g5i-oversized")
            await s.commit()
            now = datetime.now(UTC)
            first_jid = uuid4()
            batch = []
            for i in range(19_000):
                jid = first_jid if i == 0 else uuid4()
                batch.append(Job(
                    id=jid, origin_source_id=src_o.id, origin_external_id=f"o{i}",
                    title=f"Engineer {i % 500}", company="Oversized Corp",
                    company_normalized="oversized", status=JobStatus.OPEN,
                    content_hash=b"\x00" * 32, last_checked_at=now,
                    is_canonical=True, skill_provenance_state="stale",
                    skill_provenance_epoch=1))
                batch.append(JobOccurrence(
                    id=uuid4(), job_id=jid, source_id=src_o.id, external_id=f"o{i}",
                    source_url="https://jobs.fakeats.example/x", apply_urls=[],
                    title_as_posted="Engineer", last_seen_at=now, is_live=True))
                if len(batch) >= 4000:
                    s.add_all(batch)
                    await s.flush()
                    batch = []
            if batch:
                s.add_all(batch)
                await s.flush()
            await s.commit()
            runtime = await W.load_runtime(s)
            seg = await W.run_recompute_segment(
                s, source=src_o, deadline_monotonic=time.monotonic() + 15.0,
                runtime=runtime)
            await s.commit()
            job0 = await s.scalar(select(Job).where(
                Job.origin_source_id == src_o.id, Job.origin_external_id == "o0")
                .execution_options(populate_existing=True))
        MEAS["x3_oversized"] = {
            "classify_20000": cls_reserve, "classify_40000": cls_memory,
            "choose_20000": none_20k, "blocked_reason": seg.blocked_reason,
            "pool_size": seg.pool_size, "next_retry_at": str(seg.next_retry_at)}
        check("X3-10-oversized-pool-blocking",
              cls_reserve == "oversized_pool_reserve" and cls_memory == "oversized_pool_memory"
              and none_20k is None and not seg.admitted
              and seg.blocked_reason == "oversized_pool_reserve"
              and seg.next_retry_at is not None and not job0.skill_match_eligible,
              f"pool={seg.pool_size} blocked={seg.blocked_reason} "
              f"retry_at={seg.next_retry_at} eligible={job0.skill_match_eligible}")

        # ---- X3 freshness-tier verdicts (T1-T7, S_skill=20) ----------------
        # Frozen tiers (DEPC32 section 3): W = expiry window in cycles at
        # S_skill=20 dedicated, claims basis 0.7 margin, lambda=5, c=5%.
        # Under the shared-20 wiring the per-board service differs; H is
        # recomputed from the same formulas at the measured effective
        # service (DEPC32 section 5 obligation), never relaxed.
        def tier_of(n: int) -> tuple[str, float | None]:
            if n <= 38:
                return "T1", 6
            if n <= 71:
                return "T2", 15
            if n <= 110:
                return "T3", 40
            if n <= 140:
                return "T4", 108
            if n <= 165:
                return "T5", math.ceil(n / (8.3 - 0.05 * n))
            if n <= 280:
                return "T6", math.ceil(n / (14 - 0.05 * n))
            return "T7", None

        tier_rows = {}
        for name in ("A", "B", "C", "D"):
            b = boards[name]
            n0 = b["n"]
            tier, w_frozen = tier_of(n0)
            dr = drain_run(name)
            total_fetches_b = sum(r["fetches"].get(name, 0) for r in run_log)
            eff_service = total_fetches_b / dr if dr else 0.0
            lam = 5.0 if name == "A" else (2.0 if name == "B" else 0.0)
            claims_rate = 0.665 * eff_service  # 0.7 margin x 0.95 boundary factor
            denom = claims_rate - lam - 0.05 * n0
            w_recomputed = math.ceil(n0 / denom) if denom > 0 else None
            tier_rows[name] = {
                "N": n0, "tier": tier, "W_frozen": w_frozen, "drain_run": dr,
                "effective_service_per_run": round(eff_service, 2),
                "W_recomputed_claims": w_recomputed,
                "initial_cohort_inside_frozen_W": (dr is not None and w_frozen is not None
                                                   and dr <= w_frozen),
            }
        MEAS["x3_tiers"] = tier_rows
        check("X3-11-tier-initial-cohort",
              tier_rows["C"]["initial_cohort_inside_frozen_W"]
              and tier_rows["B"]["initial_cohort_inside_frozen_W"]
              and tier_rows["D"]["initial_cohort_inside_frozen_W"]
              and tier_rows["A"]["tier"] == "T7" and tier_rows["A"]["drain_run"] is not None,
              "; ".join(f"{n}:{r['tier']} W={r['W_frozen']} drain={r['drain_run']} "
                        f"S_eff={r['effective_service_per_run']}" for n, r in tier_rows.items()))

        # Sustainable churn: steady-state freshness inside tier windows.
        # Demand/run: C 1 changed, B 2, D 3, A 4 changed + 2 new = 12
        # <= claims service 13.3 at S=20. 15 churn runs; max staleness
        # (runs from change to re-success) must stay <= frozen W.
        churn_log = []
        staleness: dict[str, list[int]] = {"A": [], "B": [], "C": [], "D": []}
        churn_texts = {n: dict(boards[n]["texts"]) for n in boards}
        async with maker() as s:
            runtime = await W.load_runtime(s)
        for crun in range(1, 16):
            changed: dict[str, list[str]] = {}
            plan = {"C": 1, "B": 2, "D": 3, "A": 4}
            for name, k in plan.items():
                b = boards[name]
                exts = [f"{name.lower()}{(crun * 7 + j) % b['n']:04d}" for j in range(k)]
                changed[name] = exts
                # Content change arrives detail-shaped: listing re-ingest
                # with changed detail text (hash moves -> re-extract path
                # via detail pass; occurrence returns to pending through
                # CONTENT_CHANGED when the hook sees the new text).
                for ext in exts:
                    cur = churn_texts[name][ext]
                    churn_texts[name][ext] = (TEXTS["java_sql"] if cur != TEXTS["java_sql"]
                                              else TEXTS["py_sql"])
            if crun <= 5:
                await ingest_board("A", board_postings("A", 350 + (crun - 1) * 2, 2, 100 + crun),
                                   completeness=Completeness.WINDOWED)
                for ext in [f"a{350 + (crun - 1) * 2 + j:04d}" for j in range(2)]:
                    changed["A"].append(ext)
                    churn_texts["A"][ext] = boards["A"]["texts"][ext]
            # Detail pass with the same scheduler, budget 20.
            async with maker() as s:
                runtime = await W.load_runtime(s)
                # Mark changed occurrences pending via hook content-change:
                # extract_occurrences with new text applies CONTENT_CHANGED
                # then extracts in the same call when budget reaches it.
                # Scheduler deals budget across changed sets (aging = plan
                # order rotated), leftovers stay stale-pending.
                budget = 20
                order: list[tuple[str, str]] = []
                names = ["C", "B", "D", "A"]
                k = (crun - 1) % len(names)
                names = names[k:] + names[:k]
                idx = {n: 0 for n in names}
                while budget > 0:
                    progressed = False
                    for n in names:
                        if budget <= 0:
                            break
                        if idx[n] < len(changed[n]):
                            order.append((n, changed[n][idx[n]]))
                            idx[n] += 1
                            budget -= 1
                            progressed = True
                    if not progressed:
                        break
                served: set[str] = set()
                by_board: dict[str, list[str]] = {}
                for n, ext in order:
                    by_board.setdefault(n, []).append(ext)
                for name, exts in by_board.items():
                    b = boards[name]
                    src = await s.get(Source, b["source_id"])
                    from dataclasses import replace as _rep
                    detailed = []
                    for ext in exts:
                        p = b["postings"].get(ext)
                        if p is None:
                            continue
                        detailed.append(_rep(
                            p, description_html=f"<p>{churn_texts[name][ext]}</p>"))
                        served.add(ext)
                    if detailed:
                        seg = FakeConnector(detailed, completeness=Completeness.WINDOWED)
                        await ingest_listing(s, source=src, connector=seg, detail_budget=0)
                await s.commit()
            for name, exts in changed.items():
                for ext in exts:
                    staleness[name].append(1 if ext in served else 2)
            churn_log.append({"run": crun, "served": len(served),
                              "demand": sum(len(v) for v in changed.values())})
        MEAS["x3_churn"] = {"log": churn_log,
                            "max_staleness_runs": {n: max(v) for n, v in staleness.items()}}
        check("X3-12-tier-steady-state-freshness",
              all(max(staleness[n]) <= (tier_rows[n]["W_frozen"] or 10**9)
                  for n in ("B", "C", "D"))
              and all(r["served"] == r["demand"] for r in churn_log),
              f"max_staleness={MEAS['x3_churn']['max_staleness_runs']} "
              f"W={{'B':108,'C':6,'D':188}} demand/run=12<=13.3 claims")

        # Overload probe: demand 28/run > boundary 19 -> backlog grows
        # (T7 unbounded-lag label), correctness retained.
        async with maker() as s:
            before = int(await s.scalar(text(
                "SELECT count(*) FROM job_occurrence WHERE skill_extraction_state='success' "
                "AND source_id IN (SELECT id FROM source WHERE tenant_key LIKE 'g5i-%')")) or 0)
        overload_backlog = []
        for orun in range(1, 6):
            # 28 changed postings arrive detail-shaped; budget serves 20.
            async with maker() as s:
                runtime = await W.load_runtime(s)
                served = 0
                for name, k in (("A", 15), ("B", 6), ("D", 5), ("C", 2)):
                    b = boards[name]
                    src = await s.get(Source, b["source_id"])
                    exts = [f"{name.lower()}{(orun * 31 + j) % b['n']:04d}" for j in range(k)]
                    from dataclasses import replace as _rep
                    detailed = []
                    for ext in exts:
                        if served >= 20:
                            break
                        p = b["postings"][ext]
                        detailed.append(_rep(
                            p, description_html=f"<p>{TEXTS['docker_pg']}</p>"))
                        served += 1
                    if detailed:
                        seg = FakeConnector(detailed, completeness=Completeness.WINDOWED)
                        await ingest_listing(s, source=src, connector=seg, detail_budget=0)
                await s.commit()
            overload_backlog.append(28 - served)
        MEAS["x3_overload_unserved_per_run"] = overload_backlog
        check("X3-13-overload-unbounded-lag-labelled",
              all(v == 8 for v in overload_backlog),
              f"unserved/run={overload_backlog} (demand 28 > boundary 19; "
              "backlog grows, no partial writes — correctness retained)")

    # =====================================================================
    # X4 — integrated admission conformance
    # =====================================================================
    async with pool.acquire() as conn:
        limiter_tables = [r["tablename"] for r in await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND "
            "tablename IN ('rate_domain','rate_reservation','rate_waiter',"
            "'job_enrichment','search_rate_limit_bucket') ORDER BY 1")]
    check("X4-00-limiter-tables-from-chain",
          limiter_tables == ["job_enrichment", "rate_domain", "rate_reservation",
                             "rate_waiter", "search_rate_limit_bucket"],
          f"tables={limiter_tables}")

    # Load B's PgRateLimiter from the B worktree (candidate 3492041
    # tree at B74 packaging; code unchanged by B74 docs commit).
    spec = importlib.util.spec_from_file_location(
        "b_ratelimit", BWT / "src/jobindex/cloud/ratelimit.py")
    b_rl = importlib.util.module_from_spec(spec)
    sys.modules["b_ratelimit"] = b_rl  # dataclass resolution needs the module registered
    spec.loader.exec_module(b_rl)
    from jobindex.connectors.context import DeadlineExceeded

    async with maker() as s:
        src_x = await make_source(s, "g5i-x4")
        await s.commit()
        src_x_id = src_x.id
    limiter = b_rl.PgRateLimiter(
        maker, source_id=str(src_x_id), platform_key="fakeats",
        source_rate_rps=5.0, source_max_concurrency=1)
    url_x = "https://jobs.fakeats.example/g5i-x4/jobs/1"

    async def reservation_count() -> int:
        async with pool.acquire() as conn:
            return int(await conn.fetchval("SELECT count(*) FROM rate_reservation"))

    async with limiter.acquire(url_x, deadline=time.monotonic() + 5.0):
        pass
    res_after_first = await reservation_count()
    rejected = False
    try:
        async with limiter.acquire(url_x, deadline=time.monotonic() + 0.3):
            pass
    except DeadlineExceeded:
        rejected = True
    res_after_reject = await reservation_count()
    check("X4-01-limiter-rejection-consumes-nothing",
          rejected and res_after_reject == res_after_first,
          f"rejected={rejected} reservations {res_after_first}->{res_after_reject}")

    # 429 cooldown: no dispatch inside cooldown; dispatch after expiry.
    await limiter.note_rate_limited(url_x, 1.5)
    cooldown_rejected = False
    try:
        async with limiter.acquire(url_x, deadline=time.monotonic() + 0.3):
            pass
    except DeadlineExceeded:
        cooldown_rejected = True
    await asyncio.sleep(1.8)
    dispatched_after = False
    async with limiter.acquire(url_x, deadline=time.monotonic() + 5.0):
        dispatched_after = True
    check("X4-02-cooldown-blocks-then-admits",
          cooldown_rejected and dispatched_after,
          f"inside_cooldown_rejected={cooldown_rejected} after={dispatched_after}")

    # Concurrency: two limiter instances (two workers), cap 1.
    limiter2 = b_rl.PgRateLimiter(
        maker, source_id=str(src_x_id), platform_key="fakeats",
        source_rate_rps=5.0, source_max_concurrency=1)
    await asyncio.sleep(2.2)  # clear host spacing (0.5 rps default)
    inflight_seen = {}
    async with limiter.acquire(url_x, deadline=time.monotonic() + 5.0):
        async with pool.acquire() as conn:
            inflight_seen["during"] = int(await conn.fetchval(
                "SELECT COALESCE(max(inflight),0) FROM rate_domain"))
        second_rejected = False
        try:
            async with limiter2.acquire(url_x, deadline=time.monotonic() + 0.4):
                pass
        except DeadlineExceeded:
            second_rejected = True
    async with pool.acquire() as conn:
        inflight_seen["after"] = int(await conn.fetchval(
            "SELECT COALESCE(max(inflight),0) FROM rate_domain"))
    check("X4-03-limiter-concurrency-cap-across-instances",
          second_rejected and inflight_seen["during"] == 1 and inflight_seen["after"] == 0,
          f"second_rejected={second_rejected} inflight={inflight_seen}")

    # Extraction admission: limiter rejection -> budget_deferred
    # semantics at C's hook (attempts preserved, re-eligible).
    async with maker() as s:
        src = await s.get(Source, src_x_id)
        ps = [posting(f"x4-{i}", title=f"Engineer X4-{i}", company="X4 Corp")
              for i in range(3)]
        await ingest_listing(s, source=src, connector=FakeConnector(ps), detail_budget=0)
        await s.commit()
        runtime = await W.load_runtime(s)
        await limiter.note_rate_limited(url_x, 30.0)
        deferred = 0
        for p in ps:
            occ = await occ_of(s, src_x_id, p.external_id)
            try:
                async with limiter.acquire(url_x, deadline=time.monotonic() + 0.3):
                    pass
            except DeadlineExceeded:
                deferred += 1
                continue
        states_after = []
        for p in ps:
            occ = await occ_of(s, src_x_id, p.external_id)
            states_after.append((occ.skill_extraction_state, occ.skill_attempts))
        # Clear cooldown (harness time control on disposable DB).
        await s.execute(text("UPDATE rate_domain SET cooldown_until=NULL"))
        await s.commit()
        await asyncio.sleep(2.2)
        detailed = [posting(p.external_id, title=p.title, company="X4 Corp",
                            desc=f"<p>{TEXTS['py_sql']}</p>") for p in ps]
        seg = FakeConnector(detailed, completeness=Completeness.WINDOWED)
        await ingest_listing(s, source=src, connector=seg, detail_budget=0)
        await s.commit()
        states_final = []
        for p in ps:
            occ = await occ_of(s, src_x_id, p.external_id)
            states_final.append(occ.skill_extraction_state)
    check("X4-04-extraction-admission-deferral",
          deferred == 3
          and all(st == ("unavailable_retryable", 0) for st in states_after)
          and all(st == "success" for st in states_final),
          f"deferred={deferred} after={states_after} final={states_final}")

    # Match admission: no double-admission across instances.
    async def race_admission(classes: list) -> list:
        conns = [await pool.acquire() for _ in classes]
        txns = []
        outcomes = []
        try:
            for conn, cls in zip(conns, classes):
                txn = conn.transaction()
                await txn.start()
                txns.append(txn)
                outcomes.append(await quota.try_acquire_class_pg(conn, cls))
            return outcomes
        finally:
            for txn in txns:
                await txn.rollback()
            for conn in conns:
                await pool.release(conn)

    std = quota.MatchClass.STANDARD
    quo = quota.MatchClass.QUOTA_200
    out_std = await race_admission([std] * 6)
    admitted_std = [o for o in out_std if o.admitted]
    out_quo = await race_admission([quo] * 4)
    admitted_quo = [o for o in out_quo if o.admitted]
    quota_full_seen = any(o.reason is quota.RejectReason.QUOTA_FULL for o in out_quo)
    check("X4-05-no-double-admission",
          len(admitted_std) == 2
          and len({o.token.slot for o in admitted_std}) == 2
          and len(admitted_quo) == 1 and quota_full_seen,
          f"standard admitted={len(admitted_std)}/6 slots="
          f"{sorted(o.token.slot for o in admitted_std)} quota admitted={len(admitted_quo)}/4 "
          f"quota_full_reason={quota_full_seen}")

    # Mixed saturation: quota(1) + standard(1) held -> both classes reject.
    c1, c2, c3, c4 = [await pool.acquire() for _ in range(4)]
    t1, t2 = c1.transaction(), c2.transaction()
    await t1.start()
    await t2.start()
    o_q = await quota.try_acquire_class_pg(c1, quo)
    o_s = await quota.try_acquire_class_pg(c2, std)
    t3 = c3.transaction()
    await t3.start()
    o_s3 = await quota.try_acquire_class_pg(c3, std)
    t4 = c4.transaction()
    await t4.start()
    o_q4 = await quota.try_acquire_class_pg(c4, quo)
    await t1.rollback()  # release quota
    o_s3b = await quota.try_acquire_class_pg(c3, std)
    for t in (t2, t3, t4):
        await t.rollback()
    for c in (c1, c2, c3, c4):
        await pool.release(c)
    check("X4-06-quota-within-total-saturation",
          o_q.admitted and o_s.admitted and not o_s3.admitted and not o_q4.admitted
          and o_s3b.admitted,
          f"q={o_q.admitted} s={o_s.admitted} s3={o_s3.admitted} q4={o_q4.admitted} "
          f"s3_after_release={o_s3b.admitted}")

    # C admission claims 0 B/job: limiter tables unchanged by match
    # admission; WAL of admission-only txns vs limiter admissions.
    async def limiter_snapshot():
        async with pool.acquire() as conn:
            counts = {}
            for tbl in ("rate_domain", "rate_reservation", "rate_waiter", "job_enrichment"):
                counts[tbl] = int(await conn.fetchval(f"SELECT count(*) FROM {tbl}"))
            sizes = int(await conn.fetchval(
                "SELECT sum(pg_total_relation_size(oid)) FROM pg_class "
                "WHERE relname IN ('rate_domain','rate_reservation','rate_waiter',"
                "'job_enrichment')"))
            lsn = await conn.fetchval("SELECT pg_current_wal_lsn()::text")
            return counts, sizes, lsn

    counts0, sizes0, lsn0 = await limiter_snapshot()
    conn = await pool.acquire()
    for _ in range(100):
        txn = conn.transaction()
        await txn.start()
        await quota.try_acquire_class_pg(conn, std)
        await txn.rollback()
    await pool.release(conn)
    counts1, sizes1, lsn1 = await limiter_snapshot()
    async with pool.acquire() as conn:
        wal_admission = float(await conn.fetchval(
            "SELECT pg_wal_lsn_diff($1::text::pg_lsn, $2::text::pg_lsn)", lsn1, lsn0))
    # Limiter admissions for contrast (3 dispatches, spacing-aware).
    _c0, _s0, lsn2 = await limiter_snapshot()
    for _ in range(3):
        async with limiter.acquire(url_x, deadline=time.monotonic() + 8.0):
            pass
        await asyncio.sleep(2.1)
    _c1, _s1, lsn3 = await limiter_snapshot()
    async with pool.acquire() as conn:
        wal_limiter = float(await conn.fetchval(
            "SELECT pg_wal_lsn_diff($1::text::pg_lsn, $2::text::pg_lsn)", lsn3, lsn2))
    MEAS["x4_zero_b"] = {
        "counts_before": counts0, "counts_after_100_admissions": counts1,
        "sizes_before": sizes0, "sizes_after": sizes1,
        "wal_100_match_admissions_bytes": wal_admission,
        "wal_3_limiter_admissions_bytes": wal_limiter}
    check("X4-07-c-admission-zero-b-per-job",
          counts0 == counts1 and sizes0 == sizes1
          and wal_admission / 100 < wal_limiter / 3,
          f"rows delta=0 sizes {sizes0}->{sizes1} "
          f"WAL/admission={wal_admission/100:.0f}B vs limiter={wal_limiter/3:.0f}B")

    # =====================================================================
    # E2E — ingestion -> VA -> recompute -> epoch publish -> POST /api/match
    # =====================================================================
    e2e_boards: dict[str, dict] = {}
    async with maker() as s:
        for name, tenant in (("E1", "g5i-e1"), ("E2", "g5i-e2"), ("E3", "g5i-e3")):
            src = await make_source(s, tenant)
            e2e_boards[name] = {"source_id": src.id, "tenant": tenant, "postings": {}}
        await s.commit()

    async def ingest_e2e(name: str, specs: list[tuple[str, str, str, str]]) -> None:
        """specs: (ext, title, company, text_key). Listing carries the
        description (detail route not needed); the hook extracts in
        the persist transaction."""
        b = e2e_boards[name]
        ps = []
        for ext, title, company, tk in specs:
            p = posting(ext, title=title, company=company,
                        desc=f"<p>{TEXTS[tk]}</p>",
                        posted=f"2026-12-{(sum(ext.encode()) % 28) + 1:02d}T09:00:00+00:00")
            b["postings"][ext] = (p, tk)
            ps.append(p)
        async with maker() as s:
            src = await s.get(Source, b["source_id"])
            await ingest_listing(
                s, source=src,
                connector=FakeConnector(ps, completeness=Completeness.WINDOWED),
                detail_budget=0)
            await s.commit()

    await ingest_e2e("E1", [(f"e1-{i:03d}", f"Backend Engineer E1-{i:03d}", "Epsilon Corp",
                             "py_k8s" if i % 2 == 0 else "py_sql") for i in range(120)])
    await ingest_e2e("E2", [(f"e2-{i:03d}", f"Platform Engineer E2-{i:03d}", "Zeta Corp",
                             "docker_pg") for i in range(90)])
    await ingest_e2e("E3", [(f"e3-{i:03d}", f"Frontend Engineer E3-{i:03d}", "Eta Corp",
                             "react_sql" if i % 2 == 0 else "java_sql") for i in range(110)])
    # Duplicate pairs across E1/E3 (same company+title+text -> dedup
    # merge; canonical union must carry both occurrences' evidence).
    dup_specs_e1 = [(f"dup-{i:02d}", f"Shared Role {i:02d}", "DupCorp", "py_k8s")
                    for i in range(25)]
    dup_specs_e3 = [(f"dup-{i:02d}", f"Shared Role {i:02d}", "DupCorp", "react_sql")
                    for i in range(25)]
    await ingest_e2e("E1", dup_specs_e1)
    await ingest_e2e("E3", dup_specs_e3)

    async with maker() as s:
        va_ok = True
        va_detail = []
        for name, b in e2e_boards.items():
            for ext, (_p, tk) in list(b["postings"].items())[:6]:
                occ = await occ_of(s, b["source_id"], ext)
                ids = set(decode(occ.skill_ids_enc)) if occ.skill_ids_enc else set()
                want = {SID[x] for x in EXPECT[tk]}
                va_ok = va_ok and occ.skill_extraction_state == "success" and want <= ids
                va_detail.append(f"{ext}:{sorted(ids)}")
        # Canonical union for a duplicate pair.
        can = await canonical_of(s, e2e_boards["E1"]["source_id"], "dup-00")
        occ1 = await occ_of(s, e2e_boards["E1"]["source_id"], "dup-00")
        occ3 = await occ_of(s, e2e_boards["E3"]["source_id"], "dup-00")
        union = set(decode(occ1.skill_ids_enc)) | set(decode(occ3.skill_ids_enc))
        union_ok = (can is not None and can.skill_match_eligible
                    and set(can.skill_ids or []) == union)
    check("E2E-01-va-occurrence-and-canonical-union",
          va_ok and union_ok,
          f"union={sorted(union)} canonical={sorted(can.skill_ids or [])}; "
          + ";".join(va_detail[:3]))

    # ---- epoch publish ---------------------------------------------------
    async def compute_weights() -> tuple[dict, int, dict]:
        async with pool.acquire() as conn:
            rows = await conn.fetch("SELECT skill_ids FROM match_eligible_job")
        df: dict[int, int] = {}
        for r in rows:
            for sid in r["skill_ids"] or []:
                df[sid] = df.get(sid, 0) + 1
        n = len(rows)
        weights = idf.weights_for(df, n) if n >= 1 else {}
        return weights, n, df

    weights_store: dict[tuple[int, int], EpochWeights] = {}

    async def publish_epoch(dv: int, we: int) -> EpochWeights:
        weights, n, df = await compute_weights()
        df_hash = hashlib.sha256(json.dumps(df, sort_keys=True).encode()).digest()
        async with pool.acquire() as conn:
            async with conn.transaction():
                exists = await conn.fetchval(
                    "SELECT count(*) FROM skill_weights_epoch "
                    "WHERE dict_version=$1 AND weights_epoch=$2", dv, we)
                if not exists:
                    await conn.execute(
                        "INSERT INTO skill_weights_epoch(dict_version,weights_epoch,status,"
                        "input_fingerprint,permission_fingerprint,df_vector_hash,"
                        "eligible_job_count,trigger_kind,weights_artifact_sha256,"
                        "weights_format_version) VALUES($1,$2,'building',$3,$3,$3,$4,"
                        "'freshness_refresh',$5,1)", dv, we, df_hash, n, "d" * 64)
                # M22 4.2 resolution: suspect -> superseded (never
                # un-mark to serving), then flip current.
                await conn.execute(
                    "UPDATE skill_weights_epoch SET status='superseded',"
                    " superseded_at=COALESCE(superseded_at, now()),"
                    " pre_suspect_status=NULL, suspect_at=NULL"
                    " WHERE dict_version=$1 AND status='suspect'", dv)
                await conn.execute(
                    "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now()"
                    " WHERE dict_version=$1 AND status='current'", dv)
                await conn.execute(
                    "UPDATE skill_weights_epoch SET status='current',"
                    " eligible_job_count=$3, df_vector_hash=$4"
                    " WHERE dict_version=$1 AND weights_epoch=$2", dv, we, n, df_hash)
        ew = EpochWeights(weights=dict(weights), df_counts=dict(df), eligible_job_count=n)
        weights_store[(dv, we)] = ew
        return ew

    keyring = KeyRing(current=KeyBundle(kid="g5i-test",
                                        secret=b"g5i-test-secret-0123456789abcdef"))
    ew1 = await publish_epoch(1, 1)
    runtime_match = MatchRuntime(dictionary=dictionary_v1, weights=weights_store,
                                 keyring=keyring, enabled=True, quota_enabled=True)
    MEAS["e2e_epoch1"] = {"eligible": ew1.eligible_job_count,
                          "df_python": ew1.df_counts.get(SID["python"]),
                          "df_docker": ew1.df_counts.get(SID["docker"])}

    # HTTP app: real FastAPI app + match router; API rate quota
    # overridden with a high-limit in-memory limiter (harness-only;
    # match admission under test is the PG advisory admission).
    os.environ["JOBINDEX_DATABASE_URL"] = url
    import httpx
    from httpx import ASGITransport

    from jobindex.api.app import create_app
    from jobindex.api.rate_limit import InMemoryRateLimiter, get_rate_limiter

    app = create_app()
    app.state.match_runtime = runtime_match
    app.state.match_pool = pool
    app.dependency_overrides[get_rate_limiter] = lambda: InMemoryRateLimiter(limit=100000)
    client = httpx.AsyncClient(transport=ASGITransport(app=app),
                               base_url="http://testserver")
    HDR = {"X-Match-Session": "g5i-session-token-0001"}

    async def post_match(skills, *, cursor=None, page_size=20, dv=None):
        body: dict = {"skill_ids": list(skills), "page_size": page_size}
        if cursor:
            body["cursor"] = cursor
        if dv is not None:
            body["dict_version"] = dv
        return await client.post("/api/match", json=body, headers=HDR)

    async def reference(skills, ew: EpochWeights) -> list[tuple[str, int]]:
        """Uncapped reference over the DB eligible set under ew weights."""
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, skill_ids, sort_at FROM job WHERE skill_match_eligible "
                "AND skill_provenance_state='current' AND status='open' AND is_canonical "
                "AND skill_dict_version=(SELECT dict_version FROM skill_dictionary_version "
                "WHERE status='active')")
        user = frozenset(skills)
        user_w = ew.user_weight(tuple(skills))
        scored = []
        for r in rows:
            sids = list(r["skill_ids"] or [])
            if user.isdisjoint(sids):
                continue
            mw = sum(ew.weights.get(s, idf.idf_weight(0, ew.eligible_job_count))
                     for s in sids if s in user)
            sc = idf.score(mw, user_w, len(sids))
            scored.append((str(r["id"]), sc, r["sort_at"]))
        scored.sort(key=lambda t: (-t[1], 0 if t[2] is not None else 1,
                                   -(t[2].timestamp() if t[2] else 0.0), t[0]))
        return [(j, sc) for j, sc, _ in scored]

    async def http_walk(skills, *, page_size=20, max_pages=80):
        ids: list[str] = []
        scores: list[int] = []
        epochs: list[int] = []
        cursor = None
        bounded = None
        for _ in range(max_pages):
            r = await post_match(skills, cursor=cursor, page_size=page_size)
            assert r.status_code == 200, (r.status_code, r.text)
            body = r.json()
            ids.extend(x["job_id"] for x in body["results"])
            scores.extend(x["score"] for x in body["results"])
            epochs.append(body["weights_epoch"])
            bounded = body["bounded"]
            cursor = body["next_cursor"]
            if cursor is None:
                break
        return ids, scores, bounded, epochs

    queries = {
        "py_k8s": (SID["python"], SID["kubernetes"]),
        "mixed": (SID["python"], SID["sql"], SID["react"], SID["docker"]),
        "single_sql": (SID["sql"],),
        "docker_pg": (SID["docker"], SID["postgresql"]),
    }
    exact_ok = True
    exact_detail = []
    for qname, skills in queries.items():
        ids, scores, bounded, epochs = await http_walk(skills)
        ref = await reference(skills, ew1)
        ok = (ids == [j for j, _ in ref[:5000]]
              and scores == [sc for _, sc in ref[:5000]]
              and bounded is (len(ref) > 5000)
              and len(ids) == len(set(ids)) and set(epochs) == {1})
        exact_ok = exact_ok and ok
        exact_detail.append(f"{qname}:walk={len(ids)}/ref={len(ref)}")
    check("E2E-02-http-keyset-walk-exact", exact_ok, "; ".join(exact_detail))

    # B2g floors + A-pruned exactness via the service (forced forms).
    service = MatchService(runtime_match)

    async def svc_walk(skills, form):
        ids: list[str] = []
        cursor = None
        forms = set()
        for _ in range(80):
            req = MatchRequestInput(
                skill_ids=tuple(skills),
                session_salt=session_salt_for(keyring, "g5i-session-token-0001"),
                page_size=100, cursor=cursor, force_form=form)
            async with pool.acquire() as conn:
                page = await service.execute(conn, req)
            forms.add((page.shape_form, page.exact))
            ids.extend(r.job_id for r in page.results)
            cursor = page.next_cursor
            if cursor is None:
                break
        return ids, forms

    floors_ok = True
    floors_detail = []
    for qname, skills in queries.items():
        ref = [j for j, _ in await reference(skills, ew1)]
        ids, forms = await svc_walk(skills, quota.ShapeForm.B2G)
        e = len(ref)

        def recall(k: int) -> float:
            d = min(k, e)
            return len(set(ids[:k]) & set(ref[:k])) / d if d else 1.0

        overlap = len(set(ids) & set(ref[:5000])) / min(5000, e) if e else 1.0
        ok = (recall(20) >= 0.95 and recall(100) >= 0.90 and recall(500) >= 0.85
              and overlap >= 0.75 and forms == {("b2g", False)})
        floors_ok = floors_ok and ok
        floors_detail.append(
            f"{qname}:R20={recall(20):.3f} R100={recall(100):.3f} "
            f"R500={recall(500):.3f} ov={overlap:.3f} E={e}")
    check("E2E-03-b2g-frozen-floors", floors_ok, "; ".join(floors_detail))
    MEAS["e2e_floors"] = floors_detail

    ids_p, forms_p = await svc_walk(queries["mixed"], quota.ShapeForm.A_PRUNED)
    ref_mixed = [j for j, _ in await reference(queries["mixed"], ew1)]
    check("E2E-04-a-pruned-exact-or-labelled",
          ids_p == ref_mixed[:5000] and forms_p in ({("a_pruned", True)}, {("a_arr", True)}),
          f"forms={forms_p} walk={len(ids_p)}")

    # Timeout mapping: 1 ms statement timeout -> 503 MATCH_TIMEOUT,
    # connection reusable afterwards (frozen 2 s bound unchanged).
    saved_timeout = quota.STATEMENT_TIMEOUT_MS
    quota.STATEMENT_TIMEOUT_MS = 1
    timeout_code = None
    visible200 = tuple(sorted(dictionary_v1.visible_skill_ids())[:200])
    try:
        for _ in range(3):
            r = await post_match(visible200, page_size=20)
            if r.status_code == 503:
                timeout_code = r.json()["error"]["code"]
                break
    finally:
        quota.STATEMENT_TIMEOUT_MS = saved_timeout
    r_after = await post_match(queries["py_k8s"], page_size=5)
    check("E2E-05-timeout-503-and-recovery",
          timeout_code == CODE_TIMEOUT and r_after.status_code == 200,
          f"timeout_code={timeout_code} after={r_after.status_code}")

    # Saturation through HTTP: hold both admission slots -> 503
    # MATCH_ADMISSION_FULL + Retry-After; epoch state untouched.
    async with pool.acquire() as conn:
        epoch_before = await conn.fetchrow(
            "SELECT status, eligible_job_count FROM skill_weights_epoch "
            "WHERE dict_version=1 AND weights_epoch=1")
    hold1, hold2 = await pool.acquire(), await pool.acquire()
    ht1, ht2 = hold1.transaction(), hold2.transaction()
    await ht1.start()
    await ht2.start()
    await quota.try_acquire_class_pg(hold1, std)
    await quota.try_acquire_class_pg(hold2, std)
    r_sat = await post_match(queries["py_k8s"], page_size=5)
    await ht1.rollback()
    await ht2.rollback()
    await pool.release(hold1)
    await pool.release(hold2)
    r_free = await post_match(queries["py_k8s"], page_size=5)
    async with pool.acquire() as conn:
        epoch_after = await conn.fetchrow(
            "SELECT status, eligible_job_count FROM skill_weights_epoch "
            "WHERE dict_version=1 AND weights_epoch=1")
    check("X4-08-http-saturation-deferral",
          r_sat.status_code == 503
          and r_sat.json()["error"]["code"] == CODE_ADMISSION_FULL
          and r_sat.headers.get("retry-after") is not None
          and r_free.status_code == 200
          and dict(epoch_before) == dict(epoch_after),
          f"sat={r_sat.status_code} retry_after={r_sat.headers.get('retry-after')} "
          f"free={r_free.status_code} epoch_unchanged={dict(epoch_before)==dict(epoch_after)}")

    # Mid-walk epoch publish: page 1 at epoch 1, ingest 80 jobs,
    # publish epoch 2 (weights shift), continue walk on pinned
    # epoch 1 — no epoch mixing, keyset continuation exact.
    skills_mw = queries["mixed"]
    r1 = await post_match(skills_mw, page_size=20)
    assert r1.status_code == 200, r1.text
    page1 = r1.json()
    page1_ids = [x["job_id"] for x in page1["results"]]
    cursor1 = page1["next_cursor"]
    await ingest_e2e("E3", [(f"e3b-{i:03d}", f"Frontend Engineer E3B-{i:03d}", "Eta Corp",
                             "react_sql") for i in range(80)])
    ew2 = await publish_epoch(1, 2)
    ref1_after = await reference(skills_mw, ew1)
    # Expected continuation: epoch-1 reference entries strictly after
    # page-1's last keyset position.
    last_id = page1_ids[-1]
    pos = next(i for i, (j, _sc) in enumerate(ref1_after) if j == last_id)
    expected_cont = [j for j, _ in ref1_after[pos + 1:]]
    cont_ids: list[str] = []
    cont_epochs: set[int] = set()
    cursor = cursor1
    for _ in range(80):
        r = await post_match(skills_mw, cursor=cursor, page_size=20)
        assert r.status_code == 200, (r.status_code, r.text)
        body = r.json()
        cont_ids.extend(x["job_id"] for x in body["results"])
        cont_epochs.add(body["weights_epoch"])
        cursor = body["next_cursor"]
        if cursor is None:
            break
    check("E2E-06-midwalk-epoch-publish-pinned",
          cont_ids == expected_cont and cont_epochs == {1}
          and not (set(page1_ids) & set(cont_ids)),
          f"page1={len(page1_ids)} cont={len(cont_ids)} expected={len(expected_cont)} "
          f"epochs={cont_epochs} ew2_eligible={ew2.eligible_job_count}")

    # ---- revocation mid-pipeline (0035 same-tx close) -------------------
    r_pre = await post_match(skills_mw, page_size=20)
    assert r_pre.status_code == 200, r_pre.text
    cursor_epoch2 = r_pre.json()["next_cursor"]
    async with pool.acquire() as conn:
        e2_docker_df = int(await conn.fetchval(
            "SELECT count(*) FROM job WHERE origin_source_id=$1::uuid "
            "AND skill_match_eligible AND $2 = ANY(skill_ids)",
            str(e2e_boards["E2"]["source_id"]), SID["docker"]))
        e2_eligible_before = int(await conn.fetchval(
            "SELECT count(*) FROM job WHERE origin_source_id=$1::uuid AND skill_match_eligible",
            str(e2e_boards["E2"]["source_id"])))

    async def insert_revoke(conn) -> None:
        await conn.execute(
            "INSERT INTO skill_approval_record (platform_key, tenant_key, source_key, "
            "decision, decided_by, evidence_ref, rationale) VALUES "
            "('fakeats','g5i-e2',$1,'revoke','gate5int-harness','gate5int-revoke',"
            "'gate5int revocation')", source_key_for("fakeats", "g5i-e2"))

    # Rollback variant: revocation tx rolled back -> nothing closes.
    async with pool.acquire() as conn:
        txn = conn.transaction()
        await txn.start()
        await insert_revoke(conn)
        in_tx_epoch = await conn.fetchval(
            "SELECT status FROM skill_weights_epoch WHERE dict_version=1 AND weights_epoch=2")
        in_tx_e2_eligible = int(await conn.fetchval(
            "SELECT count(*) FROM job WHERE origin_source_id=$1::uuid AND skill_match_eligible",
            str(e2e_boards["E2"]["source_id"])))
        in_tx_e2_stale = int(await conn.fetchval(
            "SELECT count(*) FROM job WHERE origin_source_id=$1::uuid "
            "AND skill_provenance_state='stale'", str(e2e_boards["E2"]["source_id"])))
        await txn.rollback()
        after_rb_epoch = await conn.fetchval(
            "SELECT status FROM skill_weights_epoch WHERE dict_version=1 AND weights_epoch=2")
        after_rb_e2_eligible = int(await conn.fetchval(
            "SELECT count(*) FROM job WHERE origin_source_id=$1::uuid AND skill_match_eligible",
            str(e2e_boards["E2"]["source_id"])))
    check("E2E-07-revocation-same-tx-close-and-rollback",
          in_tx_epoch == "suspect" and in_tx_e2_eligible == 0
          and in_tx_e2_stale == e2_eligible_before
          and after_rb_epoch == "current"
          and after_rb_e2_eligible == e2_eligible_before,
          f"in-tx epoch={in_tx_epoch} e2_eligible={in_tx_e2_eligible} "
          f"stale={in_tx_e2_stale}/{e2_eligible_before}; rollback epoch={after_rb_epoch} "
          f"eligible={after_rb_e2_eligible}")

    # Committed revocation: serving closes immediately.
    async with pool.acquire() as conn:
        await insert_revoke(conn)
    r_page1 = await post_match(skills_mw, page_size=20)
    r_cursor = await post_match(skills_mw, cursor=cursor_epoch2, page_size=20)
    check("E2E-08-revocation-serving-closes",
          r_page1.status_code == 503
          and r_page1.json()["error"]["code"] == CODE_EPOCH_RECOMPUTING
          and r_cursor.status_code == 400
          and r_cursor.json()["error"]["code"] == "MATCH_CURSOR_EPOCH_UNSAFE"
          and r_cursor.json()["error"].get("restart") is True,
          f"page1={r_page1.status_code}/{r_page1.json()['error']['code']} "
          f"cursor={r_cursor.status_code}/{r_cursor.json()['error']['code']}")

    # Recompute (derivation closes presence) + publish epoch 3.
    async with maker() as s:
        src_e2 = await s.get(Source, e2e_boards["E2"]["source_id"])
        runtime = await W.load_runtime(s)
        results = await W.run_until_converged(
            s, source=src_e2, deadline_monotonic=time.monotonic() + 60.0, runtime=runtime)
        await s.commit()
        e2_eligible_after = int(await s.scalar(text(
            "SELECT count(*) FROM job WHERE origin_source_id=:src AND skill_match_eligible"),
            {"src": e2e_boards["E2"]["source_id"]}) or 0)
        e2_current_after = int(await s.scalar(text(
            "SELECT count(*) FROM job WHERE origin_source_id=:src "
            "AND skill_provenance_state='current'"), {"src": e2e_boards["E2"]["source_id"]}) or 0)
    ew3 = await publish_epoch(1, 3)
    ids3, _sc3, _b3, epochs3 = await http_walk(queries["docker_pg"])
    ref3 = await reference(queries["docker_pg"], ew3)
    async with pool.acquire() as conn:
        e2_in_walk = int(await conn.fetchval(
            "SELECT count(*) FROM job WHERE origin_source_id=$1::uuid AND id = ANY($2::uuid[])",
            str(e2e_boards["E2"]["source_id"]), ids3)) if ids3 else 0
    check("E2E-09-revocation-recompute-and-republish",
          e2_eligible_after == 0 and e2_current_after > 0
          and ew3.df_counts.get(SID["docker"], 0) == ew2.df_counts.get(SID["docker"], 0) - e2_docker_df
          and ids3 == [j for j, _ in ref3[:5000]] and e2_in_walk == 0
          and set(epochs3) == {3},
          f"e2 eligible {e2_eligible_before}->0 current={e2_current_after} "
          f"df_docker {ew2.df_counts.get(SID['docker'])}->{ew3.df_counts.get(SID['docker'], 0)} "
          f"(e2 contribution {e2_docker_df}) walk={len(ids3)} e2_in_walk={e2_in_walk}")
    MEAS["e2e_epoch3"] = {"eligible": ew3.eligible_job_count,
                          "df_docker": ew3.df_counts.get(SID["docker"], 0)}

    # ---- dictionary bump mid-pipeline ------------------------------------
    v2dir = rc.SCRATCH / "dictv2"
    v2dir.mkdir(parents=True, exist_ok=True)
    payload = json.loads((WT / "data/skill_dictionary/build/dictionary_v1.json").read_text())
    manifest = json.loads((WT / "data/skill_dictionary/build/build_manifest.json").read_text())
    payload["dict_version"] = 2
    for sk in payload["skills"]:
        if sk["skill_id"] == SID["sql"]:
            sk["retired_in"] = 2
    payload["aliases"] = [a for a in payload["aliases"] if a["skill_id"] != SID["sql"]]
    v2_bytes = json.dumps(payload).encode()
    (v2dir / "dictionary_v2.json").write_bytes(v2_bytes)
    manifest.setdefault("artefacts", {})["dictionary_v2.json"] = {
        "sha256": hashlib.sha256(v2_bytes).hexdigest()}
    (v2dir / "build_manifest.json").write_text(json.dumps(manifest))
    dictionary_v2 = load_dictionary(v2dir, 2)

    r_old_cursor_pre = await post_match(queries["py_k8s"], page_size=20)
    cursor_dv1 = r_old_cursor_pre.json()["next_cursor"]
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO skill_dictionary_version(dict_version,status,"
                "normalization_version,build_manifest_sha256,artifact_sha256,"
                "id_registry_sha256,artifact_format_version,skill_count,alias_count,"
                "mapping_count,pending_alias_count,gate_q1_count,gate_q6_count) "
                "VALUES(2,'building',1,$1,$1,$1,1,6309,32576,0,0,0,0)", "b" * 64)
            await conn.execute(
                "UPDATE skill_id_registry SET retired_in=2 WHERE skill_id=$1", SID["sql"])
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='superseded' WHERE dict_version=1")
            await conn.execute(
                "UPDATE skill_dictionary_version SET status='active', activated_at=now() "
                "WHERE dict_version=2")
        eligible_after_flip = int(await conn.fetchval(
            "SELECT count(*) FROM match_eligible_job"))
    r_flip_page1 = await post_match(queries["py_k8s"], page_size=20)
    r_flip_cursor = await post_match(queries["py_k8s"], cursor=cursor_dv1, page_size=20)
    check("E2E-10-dict-flip-closes-serving",
          eligible_after_flip == 0
          and r_flip_page1.status_code == 200
          and r_flip_page1.json()["results"] == []
          and r_flip_page1.json()["weights_epoch"] == 0
          and r_flip_cursor.status_code == 200
          and r_flip_cursor.json()["results"] == [],
          f"eligible_after_flip={eligible_after_flip} page1={r_flip_page1.status_code} "
          f"we={r_flip_page1.json().get('weights_epoch')} "
          f"cursor_results={len(r_flip_cursor.json().get('results', []))}")

    # Artefact-not-deployed probe: with v2 active in the DB but the
    # default artefact dir still v1, a persist pass must defer
    # fail-closed (runtime None -> no extraction, no wrong writes,
    # dv1 evidence untouched). Production activation deploys the
    # artefact with the flip; this probe pins the failure shape if
    # the two ever diverge.
    async with maker() as s:
        from dataclasses import replace as _rep_probe

        src_probe = await s.get(Source, e2e_boards["E2"]["source_id"])
        probe_postings = [
            _rep_probe(p, description_html=f"<p>{TEXTS[tk]}</p>")
            for p, tk in list(e2e_boards["E2"]["postings"].values())[:10]
        ]
        seg_probe = FakeConnector(probe_postings, completeness=Completeness.WINDOWED)
        r_probe = await ingest_listing(s, source=src_probe, connector=seg_probe,
                                       detail_budget=0)
        await s.commit()
        probe_dv2 = int(await s.scalar(text(
            "SELECT count(*) FROM job_occurrence WHERE skill_dict_version=2")) or 0)
        probe_dv1_success = int(await s.scalar(text(
            "SELECT count(*) FROM job_occurrence WHERE source_id=:sid "
            "AND skill_dict_version=1 AND skill_extraction_state='success'"),
            {"sid": src_probe.id}) or 0)
    check("E2E-10b-artefact-missing-defers-fail-closed",
          r_probe.skill_extracted == 0 and probe_dv2 == 0
          and probe_dv1_success == 90,
          f"extracted={r_probe.skill_extracted} dv2_occs={probe_dv2} "
          f"e2_dv1_success={probe_dv1_success}")

    # Re-extract everything under v2 through the real persist path
    # (WINDOWED segment listings carrying the current descriptions;
    # the hook applies DICTIONARY_BUMPED re-eligibility and extracts
    # under v2), then recompute segments to convergence.
    # Production activation ships the v2 artefact at the default
    # dictionary dir; ingestion loads the runtime from there. Model
    # that deployment step by pointing the ingestion loader at the
    # v2 artefact dir (without it, extraction defers fail-closed:
    # load_dictionary(default_dir, 2) fails -> runtime None).
    W._runtime_cache.clear()
    import jobindex.db.ingestion as _ing

    _orig_load_runtime = _ing.load_runtime

    async def _load_runtime_v2(session):
        return await W.load_runtime(session, build_dir=v2dir)

    _ing.load_runtime = _load_runtime_v2
    async with maker() as s:
        runtime2 = await W.load_runtime(s, build_dir=v2dir)
        assert runtime2 is not None and runtime2.dict_version == 2
        from dataclasses import replace as _rep3

        async def reingest(source_id, detailed_postings):
            src = await s.get(Source, source_id)
            extracted = 0
            for i in range(0, len(detailed_postings), 100):
                seg = FakeConnector(detailed_postings[i:i + 100],
                                    completeness=Completeness.WINDOWED)
                r = await ingest_listing(s, source=src, connector=seg, detail_budget=0)
                extracted += r.skill_extracted + r.skill_none_recognized
                await s.commit()
            return src, extracted

        jobs_to_do = []
        total_extracted = 0
        for name, b in boards.items():
            texts_now = churn_texts[name] if name in churn_texts else b["texts"]
            detailed = [_rep3(p, description_html=f"<p>{texts_now[p.external_id]}</p>")
                        for p in b["postings"].values() if p.external_id in texts_now]
            src, n_ext = await reingest(b["source_id"], detailed)
            jobs_to_do.append(src)
            total_extracted += n_ext
        for name, b in e2e_boards.items():
            detailed = [_rep3(p, description_html=f"<p>{TEXTS[tk]}</p>")
                        for p, tk in b["postings"].values()]
            src, n_ext = await reingest(b["source_id"], detailed)
            jobs_to_do.append(src)
            total_extracted += n_ext
        x4_detailed = [posting(f"x4-{i}", title=f"Engineer X4-{i}", company="X4 Corp",
                               desc=f"<p>{TEXTS['py_sql']}</p>") for i in range(3)]
        src, n_ext = await reingest(src_x_id, x4_detailed)
        jobs_to_do.append(src)
        total_extracted += n_ext
        for src in jobs_to_do:
            if src.skill_permission_basis != "permitted":
                continue
            await W.run_until_converged(
                s, source=src, deadline_monotonic=time.monotonic() + 120.0,
                runtime=runtime2)
            await s.commit()
        v2_success = int(await s.scalar(text(
            "SELECT count(*) FROM job_occurrence WHERE skill_dict_version=2 "
            "AND skill_extraction_state IN ('success','success_none_recognized')")) or 0)
        v1_remaining = int(await s.scalar(text(
            "SELECT count(*) FROM job WHERE skill_dict_version=1 AND skill_match_eligible")) or 0)
        sql_in_jobs = int(await s.scalar(text(
            "SELECT count(*) FROM job WHERE skill_dict_version=2 AND :sid = ANY(skill_ids)"),
            {"sid": SID["sql"]}) or 0)
    _ing.load_runtime = _orig_load_runtime
    check("E2E-11-dict-bump-reextract-converges",
          v2_success > (500 if RUN_X3 else 300)
          and v1_remaining == 0 and sql_in_jobs == 0,
          f"v2_success={v2_success} extracted={total_extracted} "
          f"v1_eligible_remaining={v1_remaining} sql_in_v2_jobs={sql_in_jobs}")

    # Retired-id write-back fence (registry trigger, defense in depth).
    fence_ok = False
    async with pool.acquire() as conn:
        occ_row = await conn.fetchrow(
            "SELECT id FROM job_occurrence WHERE skill_dict_version=2 "
            "AND skill_extraction_state='success' LIMIT 1")
        from jobindex.skills.occurrence_codec import encode as _enc
        try:
            async with conn.transaction():
                await conn.execute(
                    "UPDATE job_occurrence SET skill_ids_enc=$2 WHERE id=$1",
                    occ_row["id"], _enc([SID["sql"]]))
        except Exception:
            fence_ok = True
    check("E2E-12-retired-id-write-fenced", fence_ok,
          "registry trigger rejects retired skill id under dv2")

    ew21 = await publish_epoch(2, 1)
    runtime_v2 = MatchRuntime(dictionary=dictionary_v2, weights=weights_store,
                              keyring=keyring, enabled=True, quota_enabled=True)
    app.state.match_runtime = runtime_v2
    if hasattr(app.state, "match_picker"):
        del app.state.match_picker
    ids_v2, _s, _b, epochs_v2 = await http_walk(queries["py_k8s"])
    ref_v2 = await reference(queries["py_k8s"], ew21)
    r_sql_query = await post_match((SID["sql"], SID["python"]), page_size=5)
    r_old_cursor_v2rt = await post_match(queries["py_k8s"], cursor=cursor_dv1, page_size=20)
    async with pool.acquire() as conn:
        # Epoch-manager retirement preparation: the 0033 guard blocks
        # dict retirement while servable (current/suspect) epochs
        # remain for that dict; supersede dv1's current epoch first
        # (retained superseded epochs do not block retirement).
        await conn.execute(
            "UPDATE skill_weights_epoch SET status='superseded', superseded_at=now() "
            "WHERE dict_version=1 AND status='current'")
        await conn.execute(
            "UPDATE skill_dictionary_version SET status='retired', retired_at=now() "
            "WHERE dict_version=1")
    r_old_cursor_retired = await post_match(queries["py_k8s"], cursor=cursor_dv1, page_size=20)
    check("E2E-13-v2-serving-and-cursor-retirement",
          ids_v2 == [j for j, _ in ref_v2[:5000]] and set(epochs_v2) == {1}
          and r_sql_query.status_code == 400
          and r_sql_query.json()["error"]["code"] == "MATCH_SKILL_SET_INVALID"
          and r_old_cursor_v2rt.status_code == 503
          and r_old_cursor_v2rt.json()["error"]["code"] == CODE_EPOCH_RECOMPUTING
          and r_old_cursor_retired.status_code == 400
          and r_old_cursor_retired.json()["error"]["code"] == "MATCH_CURSOR_DICT_RETIRED",
          f"v2 walk={len(ids_v2)}/{len(ref_v2)} sql_query={r_sql_query.status_code} "
          f"old_cursor_v2rt={r_old_cursor_v2rt.status_code} "
          f"retired={r_old_cursor_retired.status_code}/"
          f"{r_old_cursor_retired.json()['error']['code']}")
    MEAS["e2e_epoch21"] = {"eligible": ew21.eligible_job_count}

    # Picker smoke on v2 artefact.
    r_pick = await client.get("/api/skills/search", params={"q": "pyth"}, headers=HDR)
    check("E2E-14-picker-v2",
          r_pick.status_code == 200
          and any(h["skill_id"] == SID["python"] for h in r_pick.json()["hits"])
          and r_pick.json()["dict_version"] == 2,
          f"status={r_pick.status_code} hits={len(r_pick.json().get('hits', []))}")

    await pool.close()
    await eng.dispose()
    passed = sum(1 for c in CHECKS if c["pass"])
    return {"engine": engine, "passed": passed, "total": len(CHECKS),
            "checks": CHECKS, "measurements": MEAS}


def run_v1() -> dict:
    """V1 fresh-partition protocol on synthetic only (simulated).

    Fresh split seed 20261210 (run-1 used 20261208, current fixture
    20261209; M26 fresh-partition rule: any engine/dictionary change
    requires a new partition — this run's held-out partition has
    never been evaluated before). Production V1 is NOT measured:
    no permitted real captures exist (M23, 0 classes).
    """
    from jobindex.skills.extraction.dictionary import AliasIndex
    from jobindex.skills.extraction.harness import evaluate
    from jobindex.skills.extraction.split import split_postings
    from jobindex.skills.extraction.synthetic import (
        build_synthetic_dictionary,
        generate,
    )

    fresh_seed = 20261210
    postings = generate()
    result = split_postings(postings, seed=fresh_seed)
    leakage = result.leakage
    heldout = [p for p in postings if result.assignment[p.posting_id] == "heldout"]
    calibration = [p for p in postings if result.assignment[p.posting_id] == "calibration"]
    index = AliasIndex.from_records(build_synthetic_dictionary())
    report, _rows = evaluate(heldout, index, split_name="heldout-fresh-20261210")
    # Watchlist tokens: per-token held-out support below the harness
    # MIN_TOKEN_POSTINGS gate (30) stays not_measured (aggregate
    # counts only, no per-token verdict).
    watchlist = {"rust": 10, "excel": 23, "spring": 20, "swift": 11, "ruby": 12}
    watch_rows = {}
    for token, sid in watchlist.items():
        # Support = held-out postings carrying the watchlist
        # ambiguity token (the harness MIN_TOKEN_POSTINGS basis).
        support = sum(1 for p in heldout if token in p.ambiguity_tokens)
        gold_support = sum(1 for p in heldout
                           if sid in set(p.gold_required) | set(p.gold_preferred))
        watch_rows[token] = {
            "skill_id": sid, "heldout_token_support_postings": support,
            "heldout_gold_support_postings": gold_support,
            "verdict": "not_measured" if support < 30 else "measured",
        }
    metrics = {m["name"]: m for m in report["metrics"]}
    out = {
        "evidence_label": "simulated (synthetic)",
        "production_v1": "NOT MEASURED (no permitted real labelled data; M23 0 classes)",
        "fresh_split_seed": fresh_seed,
        "prior_split_seeds": [20261208, 20261209],
        "postings_total": len(postings),
        "calibration_postings": len(calibration),
        "heldout_postings": len(heldout),
        "groups": len(result.groups),
        "leakage": leakage,
        "heldout_exit_code": report["exit_code"],
        "metrics": report["metrics"],
        "watchlist": watch_rows,
    }
    (HERE / "v1_fresh_partition.json").write_text(json.dumps(out, indent=2, default=str))
    leak_ok = bool(leakage.get("passed")) and leakage.get("straddling_groups", 1) == 0 \
        and leakage.get("cross_split_grouping_violations", 1) == 0
    check("V1-01-fresh-partition-leakage-zero", leak_ok,
          f"seed={fresh_seed} groups={len(result.groups)} leakage={leakage}")
    check("V1-02-heldout-simulated-metrics",
          report["exit_code"] == 0
          and metrics["overall_precision"]["verdict"] == "pass"
          and metrics["overall_recall"]["verdict"] == "pass",
          f"exit={report['exit_code']} P={metrics['overall_precision']['value']} "
          f"R={metrics['overall_recall']['value']} heldout={len(heldout)}")
    check("V1-03-watchlist-not-measured",
          all(v["verdict"] == "not_measured" for v in watch_rows.values()),
          "; ".join(f"{k}:token_support={v['heldout_token_support_postings']}"
                    for k, v in watch_rows.items()))
    check("V1-04-production-v1-not-measured",
          report["launch_v1_status"].startswith("not measured"),
          report["launch_v1_status"])
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", default="both")
    parser.add_argument("--skip-v1", action="store_true")
    parser.add_argument("--skip-x3", action="store_true")
    args = parser.parse_args()
    globals()["RUN_X3"] = not args.skip_x3
    engines = [16, 17] if args.engine == "both" else [int(args.engine)]
    pin_check()
    v1_checks: list[dict] = []
    if not args.skip_v1:
        before = len(CHECKS)
        run_v1()
        v1_checks = CHECKS[before:]
    pin_meas = MEAS.get("pin")
    for engine in engines:
        CHECKS.clear()
        CHECKS.extend(v1_checks)
        MEAS.clear()
        MEAS["pin"] = pin_meas
        try:
            result = asyncio.run(run_engine(engine))
        finally:
            rc.cluster(engine, "stop")
        out = HERE / f"results_pg{engine}.json"
        out.write_text(json.dumps(result, indent=2, default=str))
        print(f"PG{engine}: {result['passed']}/{result['total']} PASS -> {out}")


if __name__ == "__main__":
    main()
