"""Track E Phase 3 S-1 calibration measurements (disposable PG16 only).

Measures, on jobindex_retention_phase3_cal_20261208 @0025:
A. realized relation-size slope per admitted posting (job+occurrence+event)
B. update churn: relation growth + dead tuples per updated job
C. realized quota_deferred tombstone slope
D. persist durations (reserve->true-up) for listing sizes 10/100/1000/5000
E. reconciliation drift vs injected bypass growth
F. per-source count cost at scale (EXPLAIN ANALYZE)

Writes calibration.json next to this script. Local disposable evidence;
hosted values remain not measured.
"""
import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.connectors.base import Completeness, ListingPage, RawPosting, Tenant
from jobindex.db.enums import TenantStatus, TransportClass
from jobindex.db.ingestion import ingest_listing
from jobindex.db.models import FetchRun, Platform, Source
from jobindex.db.retention import (
    AdmissionConfig,
    AdmissionContext,
    estimate_admission_bytes,
    finalize_admission,
    reconcile_storage_budget,
)
from jobindex.db.url_policies import register_platform_policy
from jobindex.db.url_security import SourceUrlPolicy

URL = "postgresql+asyncpg://postgres@127.0.0.1:55436/jobindex_retention_phase3_cal_20261208"
OUT = Path(__file__).with_name("calibration.json")
MIB = 1024 * 1024


async def sizes(factory):
    async with factory() as s:
        row = (await s.execute(text(
            "SELECT pg_total_relation_size('job') j, pg_total_relation_size('job_occurrence') o, "
            "pg_total_relation_size('change_event') e, pg_total_relation_size('job_tombstone') tb, "
            "pg_database_size(current_database()) db"
        ))).one()
        return {"job": int(row.j), "occurrence": int(row.o), "change_event": int(row.e),
                "tombstone": int(row.tb), "db": int(row.db)}


async def seed_source(factory, key):
    async with factory() as s:
        if await s.get(Platform, key) is None:
            from jobindex.db.enums import PlatformClass
            s.add(Platform(key=key, display_name=key, family="ats", platform_class=PlatformClass.C1,
                           wave="S3", transport=TransportClass.API_JSON, auth_kind="none",
                           coverage_state="outstanding", coverage_reason="cal", notes="cal"))
            await s.flush()
        src = Source(platform_key=key, tenant_key=f"t-{uuid4().hex[:8]}", display_name="Cal Co",
                     entry_url="https://jobs.fakeats.example/cal", transport_class=TransportClass.API_JSON,
                     connector=key, tenant_status=TenantStatus.VALIDATED, enabled=True)
        s.add(src)
        await s.flush()
        run = FetchRun(id=uuid4(), source_id=src.id, started_at=datetime.now(UTC),
                       worker_id="calibration", listing_complete=True)
        s.add(run)
        await s.commit()
        return src.id, run.id


async def bulk_jobs(factory, sid, run_id, start, n, prefix):
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO job (id, origin_source_id, origin_external_id, title, company, "
            "company_normalized, city_raw, region_raw, country_code, location_raw, "
            "content_hash, description_hash, status) "
            "SELECT gen_random_uuid(), :sid, :p || g, 'Senior Software Engineer ' || g, "
            "'Company ' || (g % 500), 'company ' || (g % 500), 'Austin', 'TX', 'US', "
            "'Austin, TX, US', decode(md5(g::text) || md5((g+7)::text), 'hex'), "
            "decode(md5((g+13)::text) || md5((g+17)::text), 'hex'), 'open' "
            "FROM generate_series(CAST(:a AS integer), CAST(:b AS integer)) AS g"), {"sid": sid, "p": prefix, "a": start, "b": start + n - 1})
        await s.execute(text(
            "INSERT INTO job_occurrence (id, job_id, source_id, external_id, source_url, "
            "apply_urls, title_as_posted, location_as_posted, fetch_run_id, last_seen_at, is_live) "
            "SELECT gen_random_uuid(), j.id, :sid, j.origin_external_id, "
            "'https://jobs.fakeats.example/cal/jobs/' || j.origin_external_id, "
            "ARRAY['https://jobs.fakeats.example/cal/jobs/' || j.origin_external_id || '/apply'], "
            "j.title, 'Austin, TX, US', :run, now(), true FROM job j "
            "WHERE j.origin_source_id = :sid AND j.origin_external_id LIKE :like "
            "AND NOT EXISTS (SELECT 1 FROM job_occurrence o2 WHERE o2.job_id = j.id)"),
            {"sid": sid, "run": run_id, "like": prefix + "%"})
        await s.execute(text(
            "INSERT INTO change_event (job_id, occurrence_id, fetch_run_id, field, old_value, new_value) "
            "SELECT o.job_id, o.id, :run, 'status', NULL, 'open' FROM job_occurrence o "
            "WHERE o.source_id = :sid AND o.external_id LIKE :like "
            "AND NOT EXISTS (SELECT 1 FROM change_event ce WHERE ce.occurrence_id = o.id)"),
            {"sid": sid, "run": run_id, "like": prefix + "%"})
        await s.commit()


class Conn:
    platform_key = "fakeats"
    transport = TransportClass.API_JSON
    completeness = Completeness.FULL

    def __init__(self, postings):
        self.postings = postings

    async def list_page(self, tenant: Tenant, cursor=None):
        return ListingPage(postings=tuple(self.postings), is_last=True)

    async def fetch_detail(self, tenant, posting):
        return posting


def posting(i):
    return RawPosting(
        external_id=f"p{i}", title=f"Role {i} engineer",
        source_url=f"https://jobs.fakeats.example/cal/jobs/p{i}",
        apply_urls=(f"https://jobs.fakeats.example/cal/jobs/p{i}/apply",),
        description_html="<p>Build things</p>", location_raw="Austin, TX, US",
        salary_raw="$120,000 - $150,000 per year", posted_at_raw="2026-12-01T10:00:00+00:00",
        company_raw=f"Company {i}", employment_type_raw="Full-time", remote_raw=None,
        raw={"id": f"p{i}"})


async def main():
    register_platform_policy("fakeats", SourceUrlPolicy(
        approved_hosts=frozenset({"jobs.fakeats.example"}),
        board_hosts=frozenset({"jobs.fakeats.example"})))
    engine = create_async_engine(URL, pool_size=5, max_overflow=0)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    out = {"db": "jobindex_retention_phase3_cal_20261208", "measured_at": datetime.now(UTC).isoformat()}
    sid, run_id = await seed_source(factory, "calats")
    # A. realized slope
    s0 = await sizes(factory)
    await bulk_jobs(factory, sid, run_id, 1, 2000, "a-")
    s1 = await sizes(factory)
    await bulk_jobs(factory, sid, run_id, 2001, 2000, "a-")
    s2 = await sizes(factory)
    slope = {k: (s2[k] - s1[k]) / 2000 for k in ("job", "occurrence", "change_event", "db")}
    slope["job_occ_event"] = slope["job"] + slope["occurrence"] + slope["change_event"]
    est = estimate_admission_bytes(new_jobs=1, new_occurrences=1, deferred=0, accepted_count=1, config=AdmissionConfig())
    out["A_realized_slope_bytes_per_posting"] = {**slope, "estimate": est,
        "error_pct_vs_estimate": 100.0 * (slope["job_occ_event"] - est) / est,
        "batch1_slope_job_occ_event": ((s1["job"]+s1["occurrence"]+s1["change_event"]) - (s0["job"]+s0["occurrence"]+s0["change_event"])) / 2000}
    # B. churn
    async with factory() as s:
        await s.execute(text("UPDATE job SET title = title || ' updated', "
                             "content_hash = decode(md5(title) || md5(title || 'x'), 'hex') "
                             "WHERE origin_source_id = :sid"), {"sid": sid})
        await s.commit()
    s3 = await sizes(factory)
    async with factory() as s:
        await s.execute(text("SELECT pg_stat_force_next_flush()"))
        dead = (await s.execute(text(
            "SELECT n_dead_tup FROM pg_stat_user_tables WHERE relname='job'"))).scalar_one()
    out["B_churn"] = {"updated_rows": 4000, "job_relation_growth_bytes": s3["job"] - s2["job"],
                      "growth_bytes_per_update": (s3["job"] - s2["job"]) / 4000,
                      "dead_tuples_job": int(dead)}
    # C. deferred slope
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO job_tombstone (origin_source_id, origin_external_id, kind, state, "
            "content_hash, description_hash, first_deferred_at, last_seen_at, seen_count, "
            "deferred_reason, quota_snapshot, expires_at) "
            "SELECT :sid, 'd-' || g, 'quota_deferred', 'active', "
            "decode(md5(g::text) || md5((g+3)::text), 'hex'), "
            "decode(md5((g+5)::text) || md5((g+9)::text), 'hex'), now(), now(), 1, "
            "'source_quota', jsonb_build_object('tier','warm','quota_bytes',1000000,'band','normal'), "
            "now() + interval '30 days' FROM generate_series(1, 2000) AS g"), {"sid": sid})
        await s.commit()
    s4 = await sizes(factory)
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO job_tombstone (origin_source_id, origin_external_id, kind, state, "
            "content_hash, description_hash, first_deferred_at, last_seen_at, seen_count, "
            "deferred_reason, quota_snapshot, expires_at) "
            "SELECT :sid, 'd-' || g, 'quota_deferred', 'active', "
            "decode(md5(g::text) || md5((g+3)::text), 'hex'), "
            "decode(md5((g+5)::text) || md5((g+9)::text), 'hex'), now(), now(), 1, "
            "'source_quota', jsonb_build_object('tier','warm','quota_bytes',1000000,'band','normal'), "
            "now() + interval '30 days' FROM generate_series(2001, 4000) AS g"), {"sid": sid})
        await s.commit()
    s5 = await sizes(factory)
    out["C_deferred_slope_bytes_per_row"] = {"slope": (s5["tombstone"] - s4["tombstone"]) / 2000,
                                             "estimate": 600}
    # D. persist durations
    async with factory() as s:
        await s.execute(text(
            "UPDATE storage_budget_state SET measured_db_bytes = pg_database_size(current_database()), "
            "measured_at = now(), reserved_bytes = 0 WHERE id = 1"))
        await s.commit()
    durations = {}
    for n in (10, 100, 1000, 5000):
        src_id, _ = await seed_source(factory, "fakeats")
        ctx = AdmissionContext(session_factory=factory, worker_id="cal",
                               config=AdmissionConfig(source_quota_bytes_override=10**12),
                               approved_source_ids=[])
        wall = time.monotonic()
        async with factory() as s:
            source = await s.get(Source, src_id)
            result = await ingest_listing(s, source=source, connector=Conn([posting(i) for i in range(n)]),
                                          admission_context=ctx)
            await s.commit()
        wall_s = time.monotonic() - wall
        if result.admission_plan is not None:
            await finalize_admission(ctx, result.admission_plan, committed=True)
        durations[str(n)] = {"persist_duration_ms": result.admission_persist_duration_ms,
                             "wall_s": wall_s, "jobs_new": result.jobs_new,
                             "source_count_ms": result.admission_plan.source_count_ms if result.admission_plan else None}
        print(f"size {n}: persist_ms={result.admission_persist_duration_ms} wall={wall_s:.2f}s new={result.jobs_new}", flush=True)
    out["D_persist_durations"] = durations
    # E. drift
    async with factory() as s:
        await s.execute(text(
            "UPDATE storage_budget_state SET measured_db_bytes = pg_database_size(current_database()), "
            "measured_at = now(), reserved_bytes = 0 WHERE id = 1"))
        await s.commit()
    rel_before = await sizes(factory)
    await bulk_jobs(factory, sid, run_id, 10001, 3000, "drift-")
    rel_after = await sizes(factory)
    injected = (rel_after["job"] + rel_after["occurrence"] + rel_after["change_event"]) - \
               (rel_before["job"] + rel_before["occurrence"] + rel_before["change_event"])
    rec = await reconcile_storage_budget(factory)
    out["E_drift"] = {"injected_relation_bytes": injected, "drift_bytes": rec.drift_bytes,
                      "drift_level": rec.drift_level,
                      "error_pct": 100.0 * (rec.drift_bytes - injected) / injected if injected else None}
    # F. count cost at scale: target source counts among many sources
    async with factory() as s:
        plan = (await s.execute(text(
            "EXPLAIN (ANALYZE, COSTS OFF) SELECT "
            "(SELECT count(*) FROM job WHERE origin_source_id = :sid), "
            "(SELECT count(*) FROM job_occurrence WHERE source_id = :sid), "
            "(SELECT count(*) FROM job_tombstone WHERE origin_source_id = :sid "
            "AND kind='quota_deferred' AND state='active')"), {"sid": sid})).scalars().all()
    plan_text = "\n".join(str(r) for r in plan)
    exec_ms = None
    for line in plan:
        if "Execution Time:" in str(line):
            exec_ms = float(str(line).split(":")[1].strip().split()[0])
    async with factory() as s:
        total_jobs = int((await s.execute(text("SELECT count(*) FROM job"))).scalar_one())
    out["F_count_cost"] = {"total_jobs": total_jobs, "exec_ms": exec_ms,
                           "index_scan": "Index" in plan_text, "plan": plan_text}
    OUT.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str)[:4000])
    await engine.dispose()


asyncio.run(main())
