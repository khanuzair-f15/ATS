"""Track E Decision 3: retained change_event bytes/job under lifecycle churn.

Disposable PG16 harness only (db jobindex_retention_disposable_change_event_20261209,
schema 0026 via explicit 0024->0025->0026). Real code paths:
- seed + update + stale/close waves: jobindex.db.ingestion.ingest_listing
  (generic multi-platform path) with a fake in-memory connector;
- small Greenhouse-path side sample: persist_greenhouse_posts (normalized-field
  events, e.g. salary) to bound field-mix sensitivity;
- P2: retention.prune_closed_job_occurrences; P1: retention.evict_closed_jobs.

Simulated timeline: all ingest `now` values are past-dated (T0=2026-01-05,
7-day waves) so the DB-clock closure view (stale > 72 h) and the 90 d
approved-source eviction horizon fire without wall-clock waiting. This is
time compression, labelled simulated; event emission is the real code path.

Seed 20261128 style: deterministic class assignment + field values.
Output: results.json next to this script. No commits; evidence only.
"""

from __future__ import annotations

import asyncio
import json
import random
import statistics
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "repo-ji02-storage" / "src"))

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant  # noqa: E402
from jobindex.connectors.greenhouse import GreenhousePosting  # noqa: E402
from jobindex.db.enums import TenantStatus, TransportClass  # noqa: E402
from jobindex.db.greenhouse_ingestion import persist_greenhouse_posts  # noqa: E402
from jobindex.db.ingestion import ingest_listing  # noqa: E402
from jobindex.db.models import FetchRun, Platform, Source  # noqa: E402
from jobindex.db.retention import evict_closed_jobs, prune_closed_job_occurrences  # noqa: E402
from jobindex.db.url_policies import register_platform_policy  # noqa: E402
from jobindex.db.url_security import SourceUrlPolicy  # noqa: E402

DSN = "postgresql+asyncpg://postgres@127.0.0.1:55436/jobindex_retention_disposable_change_event_20261209"
PLATFORM = "fakeats"
register_platform_policy(
    PLATFORM,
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

T0 = datetime(2026, 1, 5, tzinfo=UTC)
WAVE = timedelta(days=7)
N_SOURCES = 4
PER_SOURCE = 2000
# class -> (share, n_updates, drop_wave or None) ; waves 0..12, close = drop+1
CLASSES = {
    "stable": (0.35, 0, None),
    "upd1": (0.15, 1, None),
    "upd3": (0.15, 3, None),
    "upd5": (0.10, 5, None),
    "longlived": (0.05, 10, None),
    "recent_closed": (0.10, 2, 11),
    "eligible": (0.10, 3, 4),
}
UPDATE_KINDS = ["title", "description", "salary", "location", "apply_url", "title_desc"]
TITLES = ["Backend Engineer", "Data Analyst", "Product Manager", "ML Engineer",
          "Frontend Developer", "DevOps Engineer", "QA Engineer", "Data Scientist"]
LOCATIONS = ["Austin, TX, US", "Remote - US", "New York, NY, US", "Seattle, WA, US",
             "Denver, CO, US", "Chicago, IL, US"]
DESC = ("<p>We are hiring. You will build and operate production systems, "
        "partner with product and design, write tests, review code, and own "
        "features end to end. Requirements include strong fundamentals, "
        "communication skills, and a track record of shipping. Benefits "
        "include health coverage, 401k matching, and flexible PTO. "
        "Revision {rev} of this posting clarifies team scope and stack.</p>")


class Connector:
    platform_key = PLATFORM
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings):
        self.postings = postings

    async def list_page(self, tenant, cursor=None):
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant, posting_):
        return posting_


def class_of(idx: int) -> str:
    frac = (idx % 1000) / 1000.0
    acc = 0.0
    for name, (share, _, _) in CLASSES.items():
        acc += share
        if frac < acc:
            return name
    return "eligible"


TEAMS = ["Platform", "Growth", "Core", "Data", "Mobile", "Web", "Infra", "ML",
         "Security", "Payments", "Search", "Cloud", "API", "Design", "QA"]


def posting(src: int, idx: int, rev: int, kind: str | None) -> RawPosting:
    rng = random.Random(20261128 + src * 100000 + idx)
    # Company/title diversity keeps dedup candidate sets corpus-realistic
    # (single-company corpora make _assign_dedup quadratic).
    # Unique requisition token keeps pairwise title Jaccard < 0.85 so dedup
    # never merges distinct synthetic jobs (exact repeats merged + broke the
    # canonical trigger in run 2).
    title = f"{rng.choice(TITLES)}, {TEAMS[idx % len(TEAMS)]} {idx % 40} Req{src}x{idx}"
    company = f"Company {(idx * 7 + src * 131) % 200} Inc"
    loc = rng.choice(LOCATIONS)
    sal_lo = rng.choice([90000, 110000, 130000, 150000])
    desc_rev, sal_add, title_sfx = 0, 0, ""
    if kind == "title":
        title_sfx = f" (rev {rev})"
    elif kind == "description":
        desc_rev = rev
    elif kind == "salary":
        sal_add = rev * 5000
    elif kind == "location":
        loc = LOCATIONS[(LOCATIONS.index(loc) + rev) % len(LOCATIONS)]
    elif kind == "title_desc":
        title_sfx, desc_rev = f" (rev {rev})", rev
    ext = f"s{src}-{class_of(idx)}-{idx}"
    apply = f"https://jobs.fakeats.example/acme/jobs/{ext}/apply"
    if kind == "apply_url":
        apply += f"?v={rev}"
    return RawPosting(
        external_id=ext,
        title=title + title_sfx,
        source_url=f"https://jobs.fakeats.example/acme/jobs/{ext}",
        apply_urls=(apply,),
        description_html=(DESC.format(rev=desc_rev) + f"<p>Requisition {src}-{idx}.</p>") * 3,
        location_raw=loc,
        salary_raw=f"${sal_lo + sal_add:,} - ${sal_lo + sal_add + 30000:,} per year",
        posted_at_raw="2026-01-02T10:00:00+00:00",
        company_raw=company,
        employment_type_raw="Full-time",
        remote_raw=None,
        raw={"id": ext},
    )


async def sizes(session: AsyncSession) -> dict:
    row = (await session.execute(text("""
        SELECT pg_relation_size('change_event') AS heap,
               pg_total_relation_size('change_event') AS total,
               (SELECT coalesce(sum(pg_relation_size(indexrelid)),0)
                  FROM pg_index WHERE indrelid='change_event'::regclass) AS idx,
               (SELECT pg_relation_size(reltoastrelid) FROM pg_class
                  WHERE oid='change_event'::regclass) AS toast,
               (SELECT count(*) FROM change_event) AS events,
               (SELECT count(*) FROM job) AS jobs,
               pg_database_size(current_database()) AS db_bytes
    """))).mappings().one()
    return {k: int(v) for k, v in row.items()}


async def maintain(session: AsyncSession) -> None:
    await session.execute(text("VACUUM ANALYZE change_event"))
    await session.execute(text("REINDEX TABLE change_event"))
    await session.commit()


async def main() -> None:
    engine = create_async_engine(DSN, pool_size=2, max_overflow=0)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    out: dict = {"waves": [], "meta": {}}

    async with factory() as s:
        assert (await s.execute(text("select current_database()"))).scalar_one() == \
            "jobindex_retention_disposable_change_event_20261209"
        for key, name in ((PLATFORM, "Fake ATS"), ("greenhouse", "Greenhouse")):
            if await s.get(Platform, key) is None:
                s.add(Platform(key=key, display_name=name, family="ats",
                               platform_class="C1", wave="S3", transport="api_json",
                               auth_kind="none", coverage_state="outstanding",
                               coverage_reason="measurement", notes="measurement"))
        await s.flush()
        source_ids = []
        for i in range(N_SOURCES):
            src = Source(platform_key=PLATFORM, tenant_key=f"ce-meas-{i}",
                         display_name="Acme Inc",
                         entry_url="https://jobs.fakeats.example/acme",
                         transport_class=TransportClass.API_JSON, connector=PLATFORM,
                         tenant_status=TenantStatus.VALIDATED, enabled=True)
            s.add(src)
            await s.flush()
            source_ids.append(src.id)
        gh = Source(platform_key="greenhouse", tenant_key="ce-meas-gh",
                    display_name="Acme Inc",
                    entry_url="https://boards.greenhouse.io/acme",
                    transport_class=TransportClass.API_JSON, connector="greenhouse",
                    tenant_status=TenantStatus.VALIDATED, enabled=True)
        s.add(gh)
        await s.commit()
        gh_id = gh.id
    out["meta"] = {"sources": N_SOURCES, "per_source": PER_SOURCE,
                   "jobs_planned": N_SOURCES * PER_SOURCE, "t0": T0.isoformat(),
                   "wave_days": 7, "seed": 20261128}

    # per-job update schedule: updates spread over waves 1..10
    def updates_at(idx: int, wave: int) -> str | None:
        cls = class_of(idx)
        n = CLASSES[cls][1]
        if n == 0 or wave == 0:
            return None
        sched = sorted({1 + (k * 9 // max(n, 1)) for k in range(n)})
        if wave in sched:
            return UPDATE_KINDS[(sched.index(wave) + idx) % len(UPDATE_KINDS)]
        return None

    def present(idx: int, wave: int) -> bool:
        drop = CLASSES[class_of(idx)][2]
        return drop is None or wave < drop

    rev_count: dict[int, int] = {}
    for wave in range(0, 13):
        now = T0 + wave * WAVE
        for si, sid in enumerate(source_ids):
            posts = []
            for idx in range(PER_SOURCE):
                if not present(idx, wave):
                    continue
                kind = updates_at(idx, wave)
                if kind:
                    rev_count[idx] = rev_count.get(idx, 0) + 1
                posts.append(posting(si, idx, rev_count.get(idx, 0), kind))
            async with factory() as s:
                src = await s.get(Source, sid)
                await ingest_listing(s, source=src, connector=Connector(posts), now=now)
                await s.commit()
        async with factory() as s:
            snap = await sizes(s)
            by_field = dict((await s.execute(text(
                "SELECT field, count(*) FROM change_event GROUP BY field"))).all())
            by_status = dict((await s.execute(text(
                "SELECT status, count(*) FROM job GROUP BY status"))).all())
            await s.commit()
        snap.update({"wave": wave, "now": now.isoformat(), "by_field": by_field,
                     "by_status": by_status})
        out["waves"].append(snap)
        print(f"wave {wave}: events={snap['events']} total={snap['total']} "
              f"status={by_status}", flush=True)
        if wave == 6:  # mid-run maintained point for two-point slope
            async with factory() as s:
                await maintain(s)
                mid = await sizes(s)
                await s.commit()
            out["maintained_mid"] = mid
            print(f"  maintained mid: events={mid['events']} total={mid['total']}", flush=True)

    async with factory() as s:
        pre = await sizes(s)
        await maintain(s)
        post_maint = await sizes(s)
        await s.commit()
    out["pre_retention_raw"] = pre
    out["maintained_final"] = post_maint
    print(f"maintained final: events={post_maint['events']} total={post_maint['total']}", flush=True)

    # per-class retained events/job, pre-retention
    async def class_stats(session: AsyncSession) -> dict:
        rows = (await session.execute(text("""
            SELECT split_part(j.origin_external_id, '-', 2) AS cls,
                   count(DISTINCT j.id) AS jobs,
                   count(ce.id) AS events,
                   coalesce(avg(cnt),0) AS mean_ev,
                   coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY cnt),0) AS p50,
                   coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY cnt),0) AS p95,
                   coalesce(max(cnt),0) AS mx
            FROM job j
            LEFT JOIN LATERAL (SELECT count(*) AS cnt FROM change_event ce2
                               WHERE ce2.job_id = j.id) c ON true
            LEFT JOIN change_event ce ON ce.job_id = j.id
            GROUP BY cls ORDER BY cls
        """))).mappings().all()
        return {r["cls"]: {k: (float(v) if k in ("mean_ev", "p50", "p95") else int(v))
                            for k, v in r.items() if k != "cls"} for r in rows}

    async with factory() as s:
        out["class_pre_retention"] = await class_stats(s)
        out["field_widths"] = {
            r[0]: {"n": int(r[1]), "avg_col_bytes": float(r[2]),
                   "avg_old_len": float(r[3] or 0), "avg_new_len": float(r[4] or 0)}
            for r in (await s.execute(text("""
                SELECT field, count(*),
                       avg(pg_column_size(change_event.*)),
                       avg(length(old_value)), avg(length(new_value))
                FROM change_event GROUP BY field"""))).all()}
        out["class_field_events"] = {}
        for r in (await s.execute(text("""
                SELECT split_part(j.origin_external_id, '-', 2) AS cls, ce.field, count(*)
                FROM change_event ce JOIN job j ON j.id = ce.job_id
                GROUP BY cls, ce.field ORDER BY cls, ce.field"""))).all():
            out["class_field_events"].setdefault(r[0], {})[r[1]] = int(r[2])
        out["status_transitions"] = {
            f"{r[0]}->{r[1]}": int(r[2]) for r in (await s.execute(text("""
                SELECT coalesce(old_value,'NULL'), new_value, count(*) FROM change_event
                WHERE field='status' GROUP BY 1,2"""))).all()}
        await s.commit()

    # P2 prune (real path)
    async with factory() as s:
        before_p2 = await sizes(s)
        occ_before = int((await s.execute(text("SELECT count(*) FROM job_occurrence"))).scalar_one())
        unlinked_before = int((await s.execute(text(
            "SELECT count(*) FROM change_event WHERE occurrence_id IS NULL"))).scalar_one())
        await s.commit()
    p2 = await prune_closed_job_occurrences(factory, budget_s=600)
    async with factory() as s:
        after_p2 = await sizes(s)
        occ_after = int((await s.execute(text("SELECT count(*) FROM job_occurrence"))).scalar_one())
        unlinked_after = int((await s.execute(text(
            "SELECT count(*) FROM change_event WHERE occurrence_id IS NULL"))).scalar_one())
        await maintain(s)
        after_p2_maint = await sizes(s)
        await s.commit()
    out["p2"] = {"report": {**p2.totals, "scan_complete": p2.scan_complete,
                            "stop_reason": p2.stop_reason},
                 "before": before_p2, "after_raw": after_p2, "after_maintained": after_p2_maint,
                 "occ_before": occ_before, "occ_after": occ_after,
                 "unlinked_before": unlinked_before, "unlinked_after": unlinked_after}
    print(f"P2: {out['p2']['report']} occ {occ_before}->{occ_after}", flush=True)

    # P1 evict (real path), now = T0+150d; approved = all measurement sources (90 d)
    async with factory() as s:
        before_p1 = await sizes(s)
        elig = int((await s.execute(text(
            "SELECT count(*) FROM job WHERE status='closed' AND closure_evidence_at < :cut"),
            {"cut": T0 + timedelta(days=60)})).scalar_one())
        await s.commit()
    p1 = await evict_closed_jobs(factory, budget_s=600,
                                 approved_source_ids=source_ids,
                                 now=T0 + timedelta(days=150))
    async with factory() as s:
        after_p1 = await sizes(s)
        await maintain(s)
        after_p1_maint = await sizes(s)
        tomb = int((await s.execute(text(
            "SELECT count(*) FROM job_tombstone WHERE kind='closed_evicted'"))).scalar_one())
        cap = (await s.execute(text(
            "SELECT coalesce(sum(change_event_count),0), count(*) FROM job_tombstone "
            "WHERE kind='closed_evicted'"))).one()
        await s.commit()
    out["p1"] = {"report": {**p1.totals, "scan_complete": p1.scan_complete,
                            "blocked": p1.blocked, "blocked_reason": p1.blocked_reason,
                            "pressure_band": str(p1.pressure_band)},
                 "eligible_closed_before": elig, "before": before_p1,
                 "after_raw": after_p1, "after_maintained": after_p1_maint,
                 "tombstones": tomb, "captured_event_count_sum": int(cap[0])}
    print(f"P1: {out['p1']['report']} tombstones={tomb}", flush=True)

    async with factory() as s:
        out["class_post_retention"] = await class_stats(s)
        fin = await sizes(s)
        await s.commit()
    out["final"] = fin

    # Greenhouse-path side sample: salary/title/description updates, 300 jobs
    gh_counts: dict[str, int] = {}
    async def gh_wave(rev: int, kind: str) -> int:
        async with factory() as s:
            src = await s.get(Source, gh_id)
            run = FetchRun(id=uuid4(), source_id=gh_id, started_at=T0 + timedelta(days=rev),
                           listing_complete=True, outcome="success")
            s.add(run)
            await s.flush()
            posts = {}
            for i in range(300):
                sal = 120000 + (rev * 5000 if kind == "salary" else 0)
                posts[f"gh-{i}"] = GreenhousePosting(
                    external_id=f"gh-{i}",
                    title=f"GH Engineer {i}" + (f" rev{rev}" if kind == "title" else ""),
                    source_url=f"https://boards.greenhouse.io/acme/jobs/gh-{i}",
                    apply_urls=(f"https://boards.greenhouse.io/acme/jobs/gh-{i}/apply",),
                    description_html=DESC.format(rev=rev if kind == "description" else 0),
                    location_raw="Austin, TX, US",
                    salary_raw=f"${sal:,} - ${sal + 30000:,} per year",
                    posted_at_raw="2026-01-02T10:00:00+00:00",
                    company_raw="Acme Inc", employment_type_raw="Full-time",
                    raw={"id": f"gh-{i}"}, tenant_key="ce-meas-gh", source_id=str(gh_id),
                    internal_job_id=i, company_name="Acme Inc", updated_at_raw=None,
                    departments=(), offices=("Austin",))
            before = int((await s.execute(text("SELECT count(*) FROM change_event"))).scalar_one())
            await persist_greenhouse_posts(s, src, run, posts, T0 + timedelta(days=rev))
            await s.commit()
            after = int((await s.execute(text("SELECT count(*) FROM change_event"))).scalar_one())
            return after - before
    gh_counts["seed_300"] = await gh_wave(0, "seed")
    gh_counts["salary_update_300"] = await gh_wave(1, "salary")
    gh_counts["title_update_300"] = await gh_wave(2, "title")
    gh_counts["description_update_300"] = await gh_wave(3, "description")
    out["greenhouse_side_sample"] = gh_counts
    print(f"GH side sample: {gh_counts}", flush=True)

    Path(__file__).with_name("results.json").write_text(json.dumps(out, indent=1, default=str))
    await engine.dispose()
    print("done")


if __name__ == "__main__":
    asyncio.run(main())
