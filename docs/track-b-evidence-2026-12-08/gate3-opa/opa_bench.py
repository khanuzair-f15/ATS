"""OP-A Phase C benchmark: operating-point re-derivation.

Measures, on disposable PG16 (hosted NOT measured):
- initial + identical 1,500-job runs through successful commits
  (the Step 1 validation blocked by PERF-02/-03),
- full ingest at 140/1,500/5,000/10,000 with representative touched
  ratios (initial=100%, identical=0%, churn=10%), duplicate rates
  and description sizes,
- V3fix index construction cost + peak memory (tracemalloc + RSS),
- ex-dedup persistence cost for reserve derivation.

Boards are synthetic (seed 20261208): combinatorial titles with a
controlled duplicate fraction. Real-board match rates not measured.
"""

from __future__ import annotations

import asyncio
import gc
import json
import os
import random
import resource
import time
import tracemalloc
from pathlib import Path

os.environ.setdefault(
    "JOBINDEX_DATABASE_URL",
    "postgresql+asyncpg://jobindex@127.0.0.1:55462/jobindex_test_disposable",
)
os.environ.setdefault(
    "JOBINDEX_SEARCH_DATABASE_URL",
    "postgresql+asyncpg://search_reader:search_reader@127.0.0.1:55462/jobindex_test_disposable",
)
for v in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
          "all_proxy", "ALL_PROXY", "no_proxy", "NO_PROXY"):
    os.environ.pop(v, None)

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant  # noqa: E402
from jobindex.db.enums import PlatformClass, TenantStatus, TransportClass  # noqa: E402
from jobindex.db.ingestion import ingest_listing  # noqa: E402
from jobindex.db.models import Platform, Source  # noqa: E402
from jobindex.db.url_policies import register_platform_policy  # noqa: E402
from jobindex.db.url_security import SourceUrlPolicy  # noqa: E402

PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
    SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"}),
    ),
)

ROLES = ["Backend", "Frontend", "Data", "Platform", "ML", "Security", "Mobile",
         "DevOps", "QA", "Product", "Design", "Analytics"]
LEVELS = ["Senior", "Staff", "Principal", "Lead", "", "Junior"]
SKILLS = ["Python", "Java", "Go", "Rust", "React", "Kubernetes", "SQL", "Spark"]


def make_board(n: int, *, dup_rate: float = 0.05, desc_kb: int = 2,
               seed: int = 20261208) -> list[RawPosting]:
    rng = random.Random(seed)
    titles: list[str] = []
    postings: list[RawPosting] = []
    desc = "<p>" + ("Build reliable systems at scale. " * (desc_kb * 30)) + "</p>"
    for i in range(n):
        if titles and rng.random() < dup_rate:
            title = rng.choice(titles)
        else:
            title = " ".join(
                x for x in [rng.choice(LEVELS), rng.choice(ROLES),
                            rng.choice(SKILLS), "Engineer", str(i % 97)] if x
            )
            titles.append(title)
        postings.append(RawPosting(
            external_id=f"job-{i}",
            title=title,
            source_url=f"https://jobs.fakeats.example/acme/jobs/job-{i}",
            apply_urls=(f"https://jobs.fakeats.example/acme/jobs/job-{i}/apply",),
            description_html=desc,
            location_raw="Austin, TX, US",
            salary_raw=None,
            posted_at_raw="2026-12-01T10:00:00+00:00",
            company_raw="Acme Inc",
            employment_type_raw="Full-time",
            remote_raw=None,
            raw={"id": f"job-{i}"},
        ))
    return postings


def churn(board: list[RawPosting], fraction: float = 0.10,
          seed: int = 99) -> list[RawPosting]:
    rng = random.Random(seed)
    out = []
    for p in board:
        if rng.random() < fraction:
            out.append(RawPosting(
                external_id=p.external_id, title=p.title + " Updated",
                source_url=p.source_url, apply_urls=p.apply_urls,
                description_html=p.description_html + "<p>Updated.</p>",
                location_raw=p.location_raw, salary_raw=p.salary_raw,
                posted_at_raw=p.posted_at_raw, company_raw=p.company_raw,
                employment_type_raw=p.employment_type_raw,
                remote_raw=p.remote_raw, raw=p.raw,
            ))
        else:
            out.append(p)
    return out


class FakeConnector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings: list[RawPosting]):
        self.postings = postings

    async def list_page(self, tenant: Tenant, cursor: str | None = None) -> ListingPage:
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant: Tenant, posting_: RawPosting) -> RawPosting:
        return posting_


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


async def fresh_source(factory) -> Source:
    async with factory() as session:
        await session.execute(text(
            "TRUNCATE job_enrichment, job_occurrence, change_event, "
            "job, job_cluster, fetch_run, source CASCADE"
        ))
        if await session.get(Platform, PLATFORM) is None:
            session.add(Platform(
                key=PLATFORM, display_name="Fake ATS", family="ats",
                platform_class=PlatformClass.C1, wave="S3",
                transport=TransportClass.API_JSON, auth_kind="none",
                coverage_state="outstanding", coverage_reason="bench", notes="bench",
            ))
            await session.flush()
        source = Source(
            platform_key=PLATFORM, tenant_key="acme-bench", display_name="Acme Inc",
            entry_url="https://jobs.fakeats.example/acme-bench",
            transport_class=TransportClass.API_JSON, connector=PLATFORM,
            tenant_status=TenantStatus.VALIDATED, enabled=True,
        )
        session.add(source)
        await session.commit()
        return source


async def run_ingest(factory, source_id, board) -> dict:
    async with factory() as session:
        source = await session.get(Source, source_id)
        gc.collect()
        tracemalloc.start()
        rss_before = rss_mb()
        t0 = time.perf_counter()
        result = await ingest_listing(
            session, source=source, connector=FakeConnector(board)
        )
        await session.commit()
        elapsed = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        violations = int(await session.scalar(text(
            "SELECT count(*) FROM job_cluster c WHERE NOT EXISTS "
            "(SELECT 1 FROM job j WHERE j.id = c.canonical_job_id "
            "AND j.cluster_id = c.id AND j.is_canonical)"
        )))
        clusters = int(await session.scalar(text("SELECT count(*) FROM job_cluster")))
    return {
        "elapsed_s": round(elapsed, 3),
        "jobs_new": result.jobs_new,
        "jobs_updated": result.jobs_updated,
        "jobs_unchanged": result.jobs_unchanged,
        "clusters": clusters,
        "canonical_violations": violations,
        "tracemalloc_peak_mb": round(peak / 1048576, 2),
        "rss_delta_mb": round(rss_mb() - rss_before, 2),
    }


async def index_cost(factory, source_id) -> dict:
    """Measure V3fix pool fetch + tokenization + index build alone."""
    from jobindex.db.ingestion import _assign_dedup
    from jobindex.db.models import Job
    from sqlalchemy import select

    async with factory() as session:
        jobs = list(await session.scalars(
            select(Job).where(Job.origin_source_id == source_id).limit(1)
        ))
        gc.collect()
        tracemalloc.start()
        t0 = time.perf_counter()
        await _assign_dedup(session, jobs)  # builds pool+index for 1 touched job
        elapsed = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        await session.rollback()
    return {"pool_index_s": round(elapsed, 4),
            "tracemalloc_peak_mb": round(peak / 1048576, 2)}


async def main() -> None:
    engine = create_async_engine(os.environ["JOBINDEX_DATABASE_URL"])
    factory = async_sessionmaker(engine, expire_on_commit=False)
    results: dict = {"loadavg_start": os.getloadavg(), "runs": {}}
    for n in (140, 1500, 5000, 10000):
        source = await fresh_source(factory)
        board = make_board(n)
        initial = await run_ingest(factory, source.id, board)
        identical = await run_ingest(factory, source.id, board)
        churned = await run_ingest(factory, source.id, churn(board))
        idx = await index_cost(factory, source.id)
        results["runs"][str(n)] = {
            "initial": initial, "identical": identical,
            "churn10": churned, "index_cost_1_touched": idx,
            "loadavg": os.getloadavg(),
        }
        print(f"N={n} initial={initial['elapsed_s']}s identical="
              f"{identical['elapsed_s']}s churn10={churned['elapsed_s']}s "
              f"violations={initial['canonical_violations']}/"
              f"{identical['canonical_violations']}/{churned['canonical_violations']}")
    # Description-size sensitivity at 1500.
    source = await fresh_source(factory)
    big = make_board(1500, desc_kb=20)
    results["desc20kb_1500"] = await run_ingest(factory, source.id, big)
    # Duplicate-rate sensitivity at 1500.
    source = await fresh_source(factory)
    dup = make_board(1500, dup_rate=0.30)
    results["dup30_1500"] = await run_ingest(factory, source.id, dup)
    results["loadavg_end"] = os.getloadavg()
    out = Path(__file__).parent / "opa_bench_results.json"
    out.write_text(json.dumps(results, indent=1))
    print("wrote", out)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
