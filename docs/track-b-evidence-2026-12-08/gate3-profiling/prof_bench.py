"""Gate 3 Step 1 (M8): persistence cost-model measurements.

JI-PROMPT-2026-12-08-01, Track D. Measurements only: drives the real
generic ingestion path (jobindex.db.ingestion.ingest_listing) read-only
against disposable PostgreSQL 16 databases with synthetic boards at
140 / 1,500 / 5,000 / 10,000 postings. No repo code is modified; phase
timing uses monkeypatched wrappers + SQLAlchemy cursor events inside
this harness process only.

Phases per run (wall clock, perf_counter):
  fetch_validate_s  connector list_page + validate_posting + detail
                    accounting (detail_budget=0: no detail fetches)
  persist_loop_s    from first persist-phase statement (live_before
                    count) to closure marker; sub-split:
    load_existing_s   the two FOR UPDATE selects (statement-classified)
    normalize_hash_s  normalize_posting + _content_hash wrappers
    db_write_s        INSERT/UPDATE/DELETE statement time in segment
    loop_python_s     residual (diff/event/assignment Python)
  closure_s         closure marker (other_live / closure-candidates
                    statement) to dedup start; sub-split stmt time
  dedup_s           _assign_dedup wrapper total (incl. its DB time);
                    candidate-select statement time reported inside
  finalize_s        dedup end to ingest return (run-row flush)
  commit_s          session.commit() (harness, like figma harness)
  total_s           ingest start to commit end
Closure Python before the marker (absent-list scan) is bounded by an
isolated microbenchmark and reported; it is included in persist_loop_s.

Synthetic generator (seed 20261208): single-company tenant board
(realistic ATS tenant shape; also the dedup candidate-scan worst case
because _assign_dedup selects by company_normalized). Titles are
combinatorial (level x role x team) with 2% intentional near-duplicate
pairs (same title+city, distinct external_id) to exercise clustering.
Descriptions: HTML paragraphs; standard variant lognormal median
7,000 chars sigma 0.5 capped 30,000 (Figma fixture: mean 9,174 chars,
median 9,320, p90 10,832, max 12,731); large variant median 35,000
capped 120,000. Locations: 12 city/country pairs + remote share 25%.
Salary raw on 40%. posted_at spread over 90 days.

Scenarios per size (standard variant):
  initial   empty board -> full listing (all new)
  identical same listing again x2 (all unchanged; warm reps)
  churn1    5% removed, 5% changed (title+description), 5% new added
  churn2    churn1 listing again (absent jobs become closable)
  paginated (1,500/5,000/10,000): 500-posting pages, one page per
            ingest_listing segment (worker-task shape), commit per
            segment; final segment carries whole-board closure
Large-description variant: initial + identical at 1,500 and 5,000.
Plus: isolated load_existing timing per size, EXPLAIN ANALYZE for the
dedup candidate query and load_existing selects at 10,000, and the
Figma 140 calibration via tests/benchmarks/figma_persistence.measure.

Environment: disposable PG16 cluster 127.0.0.1:55443 only. Databases
named prof_<tag>_<hex8>; dropped and drop-verified at the end.
Credentials are read from env.local into process env, never printed.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import os
import random
import re
import statistics
import sys
import time
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from uuid import uuid4

Q = Path("/home/hatch/workspace/jobindex-q22")
REPO = Q / "repo-integration"
OUT_DIR = Q / "integration/evidence/distributed-limiter-2026-12-08/gate3-profiling"
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

SEED = 20261208
TASK_BUDGET_S = 15.0
PAGE_SIZE = 500

# --- credentials (env only, never printed) ---------------------------------
for line in (Q / "env.local").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
for var in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
    os.environ.pop(var, None)
os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")
PW = os.environ["Q22_PG_ADMIN_PASSWORD"]
ADMIN_URL = f"postgresql+asyncpg://jobindex:{PW}@127.0.0.1:55443/postgres"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import event, func, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant  # noqa: E402
from jobindex.db import ingestion  # noqa: E402
from jobindex.db.enums import TenantStatus, TransportClass  # noqa: E402
from jobindex.db.ingestion import ingest_listing  # noqa: E402
from jobindex.db.models import Job, JobOccurrence, Source  # noqa: E402
from jobindex.settings import get_settings  # noqa: E402

# --- synthetic generator ----------------------------------------------------
LEVELS = ["", "Senior ", "Staff ", "Principal ", "Lead ", "Junior "]
ROLES = [
    "Software Engineer", "Backend Engineer", "Frontend Engineer", "Data Scientist",
    "Machine Learning Engineer", "Product Manager", "Product Designer",
    "DevOps Engineer", "QA Engineer", "Engineering Manager", "Data Engineer",
    "Security Engineer", "Mobile Engineer", "Platform Engineer", "Solutions Architect",
    "Technical Writer", "Recruiter", "Account Executive", "Customer Success Manager",
    "Marketing Manager", "Operations Analyst", "Support Specialist", "Sales Engineer",
    "Research Scientist",
]
TEAMS = ["Core", "Growth", "Platform", "Mobile", "Data", "Security", "Infra", "Payments", "Search", "AI", "Design Systems", "Enterprise"]
CITIES = [
    ("San Francisco, CA", "US"), ("New York, NY", "US"), ("Austin, TX", "US"),
    ("Seattle, WA", "US"), ("Denver, CO", "US"), ("Chicago, IL", "US"),
    ("London", "GB"), ("Berlin", "DE"), ("Toronto", "CA"), ("Bangalore", "IN"),
    ("Sydney", "AU"), ("Amsterdam", "NL"),
]
WORDS = (
    "build design ship scale mentor collaborate analyze deliver improve automate "
    "partner measure iterate prototype review launch support optimize document "
    "test deploy monitor refactor research prototype stakeholder roadmap quality "
    "reliability performance accessibility security compliance growth retention"
).split()


def _desc(rng: random.Random, median: float, cap: int) -> str:
    target = min(cap, max(400, int(rng.lognormvariate(math.log(median), 0.5))))
    parts = ["<div>"]
    n = 0
    while n < target:
        sent = " ".join(rng.choice(WORDS) for _ in range(rng.randint(8, 18))).capitalize() + "."
        parts.append(f"<p>{sent}</p>")
        n += len(sent) + 7
    parts.append("</div>")
    return "".join(parts)


def gen_board(n: int, variant: str, seed: int) -> list[RawPosting]:
    rng = random.Random(seed)
    median, cap = (35_000, 120_000) if variant == "large" else (7_000, 30_000)
    base_date = datetime(2026, 9, 1, tzinfo=UTC)
    postings: list[RawPosting] = []
    for i in range(n):
        title = rng.choice(LEVELS) + rng.choice(ROLES)
        if rng.random() < 0.4:
            title += f", {rng.choice(TEAMS)}"
        city, _cc = rng.choice(CITIES)
        remote = rng.random() < 0.25
        location = "Remote" if remote else city
        ext = str(1_000_000 + i)
        salary = None
        if rng.random() < 0.4:
            lo = rng.randrange(60, 220) * 1000
            salary = f"${lo:,} - ${lo + rng.randrange(10, 60) * 1000:,}"
        postings.append(
            RawPosting(
                external_id=ext,
                title=title,
                source_url=f"https://job-boards.greenhouse.io/syntheticco/jobs/{ext}",
                apply_urls=(f"https://job-boards.greenhouse.io/syntheticco/jobs/{ext}#app",),
                description_html=_desc(rng, median, cap),
                location_raw=location,
                salary_raw=salary,
                posted_at_raw=(base_date + timedelta(days=rng.randrange(90))).isoformat(),
                company_raw="SyntheticCo",
                employment_type_raw="Full-time",
                remote_raw="Remote" if remote else "On-site",
            )
        )
    # 2% intentional near-duplicate pairs: copy title+location of an earlier
    # posting onto a later one (distinct external_id) to exercise clustering.
    dup = max(1, n // 50)
    for k in range(dup):
        src = postings[rng.randrange(max(1, n // 2))]
        dst_i = n - 1 - k
        d = postings[dst_i]
        postings[dst_i] = RawPosting(
            external_id=d.external_id, title=src.title, source_url=d.source_url,
            apply_urls=d.apply_urls, description_html=d.description_html,
            location_raw=src.location_raw, salary_raw=d.salary_raw,
            posted_at_raw=d.posted_at_raw, company_raw=d.company_raw,
            employment_type_raw=d.employment_type_raw, remote_raw=d.remote_raw,
        )
    return postings


def churn(board: list[RawPosting], seed: int) -> list[RawPosting]:
    """5% removed, 5% changed (title suffix + new description), 5% new."""
    rng = random.Random(seed)
    n = len(board)
    k = max(1, n // 20)
    out = list(board[k:])  # drop first 5%
    for j in range(k):
        i = rng.randrange(len(out))
        p = out[i]
        out[i] = RawPosting(
            external_id=p.external_id, title=p.title + " (Updated)",
            source_url=p.source_url, apply_urls=p.apply_urls,
            description_html=_desc(rng, 7_000, 30_000),
            location_raw=p.location_raw, salary_raw=p.salary_raw,
            posted_at_raw=p.posted_at_raw, company_raw=p.company_raw,
            employment_type_raw=p.employment_type_raw, remote_raw=p.remote_raw,
        )
    start = 2_000_000
    extra = gen_board(k, "standard", seed + 7)
    for j, p in enumerate(extra):
        ext = str(start + j)
        out.append(
            RawPosting(
                external_id=ext, title=p.title,
                source_url=f"https://job-boards.greenhouse.io/syntheticco/jobs/{ext}",
                apply_urls=(f"https://job-boards.greenhouse.io/syntheticco/jobs/{ext}#app",),
                description_html=p.description_html, location_raw=p.location_raw,
                salary_raw=p.salary_raw, posted_at_raw=p.posted_at_raw,
                company_raw=p.company_raw, employment_type_raw=p.employment_type_raw,
                remote_raw=p.remote_raw,
            )
        )
    return out


class FakeConnector:
    platform_key = "greenhouse"
    transport = TransportClass.API_JSON  # type: ignore[attr-defined]
    completeness = Completeness.FULL

    def __init__(self, postings: list[RawPosting], page_size: int | None = None) -> None:
        self._postings = postings
        self._page_size = page_size or max(1, len(postings))
        self.context = None
        self.list_s = 0.0

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        t0 = perf_counter()
        idx = int(cursor) if cursor else 0
        chunk = self._postings[idx : idx + self._page_size]
        nxt = idx + self._page_size
        last = nxt >= len(self._postings)
        self.list_s += perf_counter() - t0
        return ListingPage(
            postings=tuple(chunk),
            next_cursor=None if last else str(nxt),
            is_last=last,
            total_expected=len(self._postings),
            http_status=200,
        )

    async def fetch_detail(self, tenant: Tenant, posting: RawPosting) -> RawPosting:
        return posting


# --- phase instrumentation --------------------------------------------------
class Recorder:
    def __init__(self) -> None:
        self.stmts: list[tuple[float, float, str]] = []  # start, end, sql
        self._pending: dict[int, float] = {}
        self.normalize_s = 0.0
        self.hash_s = 0.0
        self.validate_s = 0.0
        self.dedup_span: tuple[float, float] | None = None
        self.t0 = 0.0

    def reset(self) -> None:
        self.stmts.clear()
        self._pending.clear()
        self.normalize_s = self.hash_s = self.validate_s = 0.0
        self.dedup_span = None
        self.t0 = perf_counter()


REC = Recorder()


def _before(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
    REC._pending[id(cursor)] = perf_counter()


def _after(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
    t1 = perf_counter()
    t0 = REC._pending.pop(id(cursor), t1)
    REC.stmts.append((t0, t1, statement))


_real_normalize = ingestion.normalize_posting
_real_hash = ingestion._content_hash
_real_validate = ingestion.validate_posting
_real_dedup = ingestion._assign_dedup


def _timed_normalize(*a, **kw):  # noqa: ANN002, ANN003
    t0 = perf_counter()
    try:
        return _real_normalize(*a, **kw)
    finally:
        REC.normalize_s += perf_counter() - t0


def _timed_hash(*a, **kw):  # noqa: ANN002, ANN003
    t0 = perf_counter()
    try:
        return _real_hash(*a, **kw)
    finally:
        REC.hash_s += perf_counter() - t0


def _timed_validate(*a, **kw):  # noqa: ANN002, ANN003
    t0 = perf_counter()
    try:
        return _real_validate(*a, **kw)
    finally:
        REC.validate_s += perf_counter() - t0


async def _timed_dedup(session, touched):  # noqa: ANN001
    t0 = perf_counter()
    try:
        return await _real_dedup(session, touched)
    finally:
        REC.dedup_span = (t0, perf_counter())


ingestion.normalize_posting = _timed_normalize  # type: ignore[misc]
ingestion._content_hash = _timed_hash  # type: ignore[misc]
ingestion.validate_posting = _timed_validate  # type: ignore[misc]
ingestion._assign_dedup = _timed_dedup  # type: ignore[misc]

RE_LOAD_JOBS = re.compile(r"FROM job\b.*origin_source_id.*FOR UPDATE", re.S | re.I)
RE_LOAD_OCC = re.compile(r"FROM job_occurrence\b.*source_id.*FOR UPDATE", re.S | re.I)
RE_DEDUP_CAND = re.compile(r"FROM job\b.*company_normalized", re.S | re.I)
RE_LIVE_BEFORE = re.compile(r"count\(\*\).*job_occurrence", re.S | re.I)
RE_CLOSURE_MARK = re.compile(r"job_closure_candidates|JOIN job ON.*is_live|JOIN job\b.*origin_source_id", re.S | re.I)
RE_WRITE = re.compile(r"^\s*(INSERT|UPDATE|DELETE)\b", re.I)


def phases(t_ingest_end: float, t_commit_end: float, connector: FakeConnector) -> dict:
    stmts = REC.stmts
    t0 = REC.t0
    first_stmt = stmts[0][0] if stmts else t_ingest_end
    persist_start = next((s[0] for s in stmts if RE_LIVE_BEFORE.search(s[2])), first_stmt)
    closure_start = next(
        (s[0] for s in stmts if s[0] >= persist_start and RE_CLOSURE_MARK.search(s[2])),
        None,
    )
    dedup_start, dedup_end = REC.dedup_span if REC.dedup_span else (t_ingest_end, t_ingest_end)
    if closure_start is None:
        closure_start = dedup_start

    def stmt_time(pred, lo, hi):  # noqa: ANN001
        return sum(e - s for s, e, sql in stmts if lo <= s < hi and pred(sql))

    load_s = stmt_time(
        lambda q: bool(RE_LOAD_JOBS.search(q) or RE_LOAD_OCC.search(q)), persist_start, closure_start
    )
    write_s = stmt_time(lambda q: bool(RE_WRITE.search(q)), persist_start, closure_start)
    closure_stmt_s = stmt_time(lambda q: True, closure_start, dedup_start)
    dedup_cand_s = stmt_time(lambda q: bool(RE_DEDUP_CAND.search(q)), dedup_start, dedup_end)
    dedup_stmt_s = stmt_time(lambda q: True, dedup_start, dedup_end)
    persist_loop_s = closure_start - persist_start
    norm_hash = REC.normalize_s + REC.hash_s
    return {
        "fetch_validate_s": round(persist_start - t0, 4),
        "list_page_s": round(connector.list_s, 4),
        "validate_s": round(REC.validate_s, 4),
        "persist_loop_s": round(persist_loop_s, 4),
        "load_existing_s": round(load_s, 4),
        "normalize_hash_s": round(norm_hash, 4),
        "normalize_s": round(REC.normalize_s, 4),
        "content_hash_s": round(REC.hash_s, 4),
        "db_write_s": round(write_s, 4),
        "loop_python_s": round(max(0.0, persist_loop_s - load_s - norm_hash - write_s), 4),
        "closure_s": round(dedup_start - closure_start, 4),
        "closure_stmt_s": round(closure_stmt_s, 4),
        "dedup_s": round(dedup_end - dedup_start, 4),
        "dedup_candidate_stmt_s": round(dedup_cand_s, 4),
        "dedup_stmt_s": round(dedup_stmt_s, 4),
        "dedup_python_s": round(max(0.0, (dedup_end - dedup_start) - dedup_stmt_s), 4),
        "finalize_s": round(t_ingest_end - dedup_end, 4),
        "commit_s": round(t_commit_end - t_ingest_end, 4),
        "total_s": round(t_commit_end - t0, 4),
        "stmt_count": len(stmts),
        "persist_plus_closure_dedup_commit_s": round(
            (t_commit_end - persist_start), 4
        ),
    }


async def make_source(sessions, tenant_key: str):  # noqa: ANN001
    sid = uuid4()
    async with sessions.begin() as session:
        session.add(
            Source(
                id=sid, platform_key="greenhouse", connector="greenhouse",
                transport_class=TransportClass.API_JSON, tenant_key=tenant_key,
                entry_url="https://job-boards.greenhouse.io/syntheticco",
                enabled=True, tenant_status=TenantStatus.VALIDATED,
            )
        )
    return sid


async def run_once(sessions, sid, postings, *, page_size=None, max_pages=None,  # noqa: ANN001
                   start_cursor=None, seen=()):
    connector = FakeConnector(postings, page_size=page_size)
    async with sessions() as session:
        source = await session.get(Source, sid)
        assert source is not None
        REC.reset()
        result = await ingest_listing(
            session, source=source, connector=connector, detail_budget=0,
            max_pages=max_pages, start_cursor=start_cursor, seen_external_ids=seen,
        )
        t_end = perf_counter()
        await session.commit()
        t_commit = perf_counter()
    ph = phases(t_end, t_commit, connector)
    return result, ph


async def board_counts(sessions, sid) -> dict:  # noqa: ANN001
    async with sessions() as session:
        jobs = await session.scalar(
            select(func.count()).select_from(Job).where(Job.origin_source_id == sid))
        live = await session.scalar(
            select(func.count()).select_from(JobOccurrence).where(
                JobOccurrence.source_id == sid, JobOccurrence.is_live.is_(True)))
        clusters = await session.scalar(
            select(func.count(func.distinct(Job.cluster_id))).where(
                Job.origin_source_id == sid, Job.cluster_id.is_not(None)))
    return {"jobs": jobs, "live_occurrences": live, "clusters": clusters}


async def load_existing_isolated(sessions, sid, reps: int = 3) -> dict:  # noqa: ANN001
    times = []
    for _ in range(reps):
        async with sessions() as session:
            t0 = perf_counter()
            jobs = {
                j.origin_external_id: j
                for j in await session.scalars(
                    select(Job).where(Job.origin_source_id == sid)
                    .with_for_update().execution_options(populate_existing=True))
            }
            t1 = perf_counter()
            occs = {
                o.external_id: o
                for o in await session.scalars(
                    select(JobOccurrence).where(JobOccurrence.source_id == sid)
                    .with_for_update().execution_options(populate_existing=True))
            }
            t2 = perf_counter()
            await session.rollback()
        times.append({"jobs_s": round(t1 - t0, 4), "occ_s": round(t2 - t1, 4),
                      "total_s": round(t2 - t0, 4), "n_jobs": len(jobs), "n_occ": len(occs)})
    return {"reps": times,
            "median_total_s": round(statistics.median(t["total_s"] for t in times), 4)}


def result_row(label: str, n: int, ph: dict, result, counts: dict, warm: str) -> dict:  # noqa: ANN001
    return {
        "scenario": label, "postings": n, "warmth": warm,
        **ph,
        "jobs_new": result.jobs_new, "jobs_updated": result.jobs_updated,
        "jobs_unchanged": result.jobs_unchanged, "jobs_rejected": result.jobs_rejected,
        "jobs_stale": result.jobs_stale, "jobs_closed": result.jobs_closed,
        "listing_complete": result.listing_complete,
        "counts": counts,
        "within_15s": ph["total_s"] <= TASK_BUDGET_S,
    }


FLUSH = lambda: None  # noqa: E731  (set by main; persists partial results per run)


async def scenario_board(sessions, n: int, variant: str, results: list) -> None:  # noqa: ANN001
    tag = f"{variant}-{n}"
    print(f"[{tag}] generating board...", flush=True)
    board = gen_board(n, variant, SEED + n)
    desc_bytes = [len(p.description_html.encode()) for p in board]
    sid = await make_source(sessions, f"syntheticco-{tag}-{uuid4().hex[:6]}")

    r, ph = await run_once(sessions, sid, board)
    c = await board_counts(sessions, sid)
    results.append(result_row(f"{tag}/initial", n, ph, r, c, "cold")); FLUSH()
    print(f"[{tag}] initial total={ph['total_s']}s persist_loop={ph['persist_loop_s']} "
          f"dedup={ph['dedup_s']} closure={ph['closure_s']}", flush=True)

    for rep in (1, 2):
        r, ph = await run_once(sessions, sid, board)
        c = await board_counts(sessions, sid)
        results.append(result_row(f"{tag}/identical-{rep}", n, ph, r, c, "warm")); FLUSH()
        print(f"[{tag}] identical-{rep} total={ph['total_s']}s dedup={ph['dedup_s']}", flush=True)

    iso = await load_existing_isolated(sessions, sid)
    results.append({"scenario": f"{tag}/load_existing_isolated", "postings": n, **iso})
    print(f"[{tag}] load_existing median={iso['median_total_s']}s", flush=True)

    if variant == "standard":
        ch = churn(board, SEED + 99 + n)
        r, ph = await run_once(sessions, sid, ch)
        c = await board_counts(sessions, sid)
        results.append(result_row(f"{tag}/churn1", len(ch), ph, r, c, "warm")); FLUSH()
        print(f"[{tag}] churn1 total={ph['total_s']}s stale={r.jobs_stale} closure={ph['closure_s']}", flush=True)
        r, ph = await run_once(sessions, sid, ch)
        c = await board_counts(sessions, sid)
        results.append(result_row(f"{tag}/churn2", len(ch), ph, r, c, "warm")); FLUSH()
        print(f"[{tag}] churn2 total={ph['total_s']}s closed={r.jobs_closed} closure={ph['closure_s']}", flush=True)

    results.append({
        "scenario": f"{tag}/generator", "postings": n,
        "desc_bytes_min": min(desc_bytes), "desc_bytes_median": int(statistics.median(desc_bytes)),
        "desc_bytes_mean": int(statistics.mean(desc_bytes)),
        "desc_bytes_p90": sorted(desc_bytes)[int(0.9 * n)], "desc_bytes_max": max(desc_bytes),
        "desc_bytes_total": sum(desc_bytes),
    })


async def scenario_paginated(sessions, n: int, results: list) -> None:  # noqa: ANN001
    tag = f"paginated-{n}"
    board = gen_board(n, "standard", SEED + n)
    sid = await make_source(sessions, f"syntheticco-{tag}-{uuid4().hex[:6]}")
    cursor, seen, seg = None, (), 0
    seg_rows = []
    while True:
        seg += 1
        r, ph = await run_once(
            sessions, sid, board, page_size=PAGE_SIZE, max_pages=1,
            start_cursor=cursor, seen=seen,
        )
        c = await board_counts(sessions, sid)
        row = result_row(f"{tag}/segment-{seg}", n, ph, r, c, "warm" if seg > 1 else "cold")
        row["segment"] = seg
        row["is_final"] = bool(r.listing_complete)
        seg_rows.append(row)
        results.append(row); FLUSH()
        print(f"[{tag}] segment {seg} total={ph['total_s']}s load={ph['load_existing_s']} "
              f"closure={ph['closure_s']} complete={r.listing_complete}", flush=True)
        if r.listing_complete or r.next_cursor is None:
            break
        cursor, seen = r.next_cursor, tuple(r.seen_external_ids)
        if seg > 40:
            raise RuntimeError("pagination did not converge")
    results.append({
        "scenario": f"{tag}/summary", "postings": n, "segments": seg,
        "sum_total_s": round(sum(s_["total_s"] for s_ in seg_rows), 4),
        "max_segment_total_s": max(s_["total_s"] for s_ in seg_rows),
        "final_segment_total_s": seg_rows[-1]["total_s"],
        "final_segment_closure_s": seg_rows[-1]["closure_s"],
        "final_segment_load_existing_s": seg_rows[-1]["load_existing_s"],
        "all_segments_within_15s": all(s_["total_s"] <= TASK_BUDGET_S for s_ in seg_rows),
    })


async def explain_plans(sessions, sid) -> dict:  # noqa: ANN001
    plans = {}
    async with sessions() as session:
        for name, sql in (
            ("load_jobs_for_update",
             "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM job WHERE origin_source_id = :s FOR UPDATE"),
            ("load_occ_for_update",
             "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM job_occurrence WHERE source_id = :s FOR UPDATE"),
            ("dedup_candidates",
             "EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM job WHERE company_normalized = 'syntheticco' "
             "AND status <> 'closed'"),
        ):
            rows = (await session.execute(text(sql), {"s": sid})).scalars().all()
            plans[name] = "\n".join(str(r) for r in rows)
        await session.rollback()
    return plans


async def fresh_db(tag: str):  # noqa: ANN202
    name = f"prof_{tag}_{uuid4().hex[:8]}"
    admin = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.exec_driver_sql(f'CREATE DATABASE "{name}" OWNER jobindex')
    await admin.dispose()
    url = ADMIN_URL.rsplit("/", 1)[0] + f"/{name}"
    os.environ["JOBINDEX_DATABASE_URL"] = url
    get_settings.cache_clear()
    await asyncio.to_thread(command.upgrade, Config(str(REPO / "alembic.ini")), "0024_s7_coverage")
    engine = create_async_engine(url)
    event.listen(engine.sync_engine, "before_cursor_execute", _before)
    event.listen(engine.sync_engine, "after_cursor_execute", _after)
    return name, engine


async def drop_db(name: str) -> bool:
    admin = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        gone = not await conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": name})
    await admin.dispose()
    return bool(gone)


async def env_info() -> dict:
    admin = create_async_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        ver = await conn.scalar(text("SHOW server_version"))
        sb = await conn.scalar(text("SHOW shared_buffers"))
        wm = await conn.scalar(text("SHOW work_mem"))
        fsync = await conn.scalar(text("SHOW fsync"))
    await admin.dispose()
    cpu = ""
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    return {"pg_version": ver, "shared_buffers": sb, "work_mem": wm, "fsync": fsync,
            "cpu": cpu, "cpus_visible": os.cpu_count(),
            "python": sys.version.split()[0], "repo_head": "42d1d16 (local, incl. checkpoint §36; code = 15754f5)",
            "migration": "0024_s7_coverage", "seed": SEED,
            "environment_label": "local-disposable PG16 (M29: hosted latency NOT measured)"}


class _SkipCal(Exception):
    pass


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results: list = []
    meta = {"started_at": datetime.now(UTC).isoformat(), "env": await env_info(),
            "task_budget_s": TASK_BUDGET_S, "page_size": PAGE_SIZE}
    dropped: dict[str, bool] = {}

    def flush(tag: str) -> None:
        payload = {"meta": meta, "results": results, "databases_dropped": dropped}
        (OUT_DIR / f"prof_results_{tag}.json").write_text(json.dumps(payload, indent=2))

    global FLUSH
    FLUSH = lambda: flush("partial")  # noqa: E731
    skip_cal = os.environ.get("GATE3_SKIP_CAL") == "1"
    sizes = [int(x) for x in os.environ.get("GATE3_SIZES", "140,1500,5000,10000").split(",")]
    prior = OUT_DIR / "prof_results_standard-140.json"
    if skip_cal and prior.exists():
        results.extend(json.loads(prior.read_text())["results"])
        print(f"[resume] loaded {len(results)} prior result rows", flush=True)
    # ---- calibration: Figma 140 via the existing benchmark measure() ----
    if skip_cal:
        print("[calibration] skipped (resume; prior calibration retained)", flush=True)
    else:
        print("[calibration] figma measure() on fresh DB...", flush=True)
    name, engine = (None, None) if skip_cal else await fresh_db("figma")
    try:
        if skip_cal:
            raise _SkipCal
        get_settings.cache_clear()
        get_settings().request_jitter_ms = 0  # type: ignore[attr-defined]
        from tests.benchmarks.figma_persistence import measure as figma_measure

        buf = io.StringIO()
        t0 = perf_counter()
        with redirect_stdout(buf):
            await figma_measure(engine)
        wall = perf_counter() - t0
        rows = [json.loads(ln) for ln in buf.getvalue().splitlines() if ln.startswith("{")]
        results.append({"scenario": "calibration/figma140", "wall_s": round(wall, 4), "rows": rows})
        print(f"[calibration] figma rows={len(rows)} wall={wall:.2f}s", flush=True)
    except _SkipCal:
        pass
    finally:
        if engine is not None:
            await engine.dispose()
            dropped[name] = await drop_db(name)
    flush("calibration")

    # ---- main boards ------------------------------------------------------
    name, engine = await fresh_db("main")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        for n in sizes:
            await scenario_board(sessions, n, "standard", results)
            flush(f"standard-{n}")
        for n in (1500, 5000):
            await scenario_board(sessions, n, "large", results)
            flush(f"large-{n}")
        for n in (1500, 5000, 10000):
            await scenario_paginated(sessions, n, results)
            flush(f"paginated-{n}")
        # EXPLAIN at 10,000: rebuild a 10k board source reference — use the
        # paginated-10000 source (last created). Re-derive: newest source.
        async with sessions() as session:
            sid = await session.scalar(
                select(Source.id).where(Source.tenant_key.like("syntheticco-paginated-10000%"))
                .order_by(Source.created_at.desc()).limit(1))
        plans = await explain_plans(sessions, sid)
        (OUT_DIR / "prof_explain_10000.txt").write_text(
            "\n\n".join(f"=== {k} ===\n{v}" for k, v in plans.items()))
        results.append({"scenario": "explain/10000", "file": "prof_explain_10000.txt"})
    finally:
        await engine.dispose()
        dropped[name] = await drop_db(name)

    meta["finished_at"] = datetime.now(UTC).isoformat()
    flush("final")
    print("DONE", json.dumps({"dropped": dropped}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
