"""Phase 3 drift calibration follow-up: clean epoch sync, then bypass growth."""
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.db.retention import reconcile_storage_budget

URL = "postgresql+asyncpg://postgres@127.0.0.1:55436/jobindex_retention_phase3_cal_20261208"


async def sizes(factory):
    async with factory() as s:
        row = (await s.execute(text(
            "SELECT pg_total_relation_size('job') j, pg_total_relation_size('job_occurrence') o, "
            "pg_total_relation_size('change_event') e"))).one()
        return int(row.j) + int(row.o) + int(row.e)


async def main():
    engine = create_async_engine(URL, pool_size=3, max_overflow=0)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    sync = await reconcile_storage_budget(factory)  # epoch reset absorbs ledger
    async with factory() as s:
        sid = (await s.execute(text(
            "SELECT origin_source_id FROM job GROUP BY 1 ORDER BY count(*) DESC LIMIT 1"))).scalar_one()
        run_id = (await s.execute(text(
            "SELECT id FROM fetch_run WHERE source_id = :sid LIMIT 1"), {"sid": sid})).scalar_one()
    before = await sizes(factory)
    async with factory() as s:
        await s.execute(text(
            "INSERT INTO job (id, origin_source_id, origin_external_id, title, company, "
            "company_normalized, city_raw, region_raw, country_code, location_raw, "
            "content_hash, description_hash, status) "
            "SELECT gen_random_uuid(), :sid, 'drift2-' || g, 'Senior Software Engineer ' || g, "
            "'Company ' || (g % 500), 'company ' || (g % 500), 'Austin', 'TX', 'US', "
            "'Austin, TX, US', decode(md5(g::text) || md5((g+7)::text), 'hex'), "
            "decode(md5((g+13)::text) || md5((g+17)::text), 'hex'), 'open' "
            "FROM generate_series(1, 3000) AS g"), {"sid": sid})
        await s.execute(text(
            "INSERT INTO job_occurrence (id, job_id, source_id, external_id, source_url, "
            "apply_urls, title_as_posted, location_as_posted, fetch_run_id, last_seen_at, is_live) "
            "SELECT gen_random_uuid(), j.id, :sid, j.origin_external_id, "
            "'https://jobs.fakeats.example/cal/jobs/' || j.origin_external_id, "
            "ARRAY['https://jobs.fakeats.example/cal/jobs/' || j.origin_external_id || '/apply'], "
            "j.title, 'Austin, TX, US', :run, now(), true FROM job j "
            "WHERE j.origin_source_id = :sid AND j.origin_external_id LIKE 'drift2-%'"),
            {"sid": sid, "run": run_id})
        await s.execute(text(
            "INSERT INTO change_event (job_id, occurrence_id, fetch_run_id, field, old_value, new_value) "
            "SELECT o.job_id, o.id, :run, 'status', NULL, 'open' FROM job_occurrence o "
            "WHERE o.source_id = :sid AND o.external_id LIKE 'drift2-%'"),
            {"sid": sid, "run": run_id})
        await s.commit()
    after = await sizes(factory)
    injected = after - before
    rec = await reconcile_storage_budget(factory)
    # count cost with index path forced (production selectivity is lower)
    async with factory() as s:
        await s.execute(text("SET LOCAL enable_seqscan = off"))
        plan = (await s.execute(text(
            "EXPLAIN (ANALYZE, COSTS OFF) SELECT "
            "(SELECT count(*) FROM job WHERE origin_source_id = :sid), "
            "(SELECT count(*) FROM job_occurrence WHERE source_id = :sid)"),
            {"sid": sid})).scalars().all()
        await s.rollback()
    plan_text = "\n".join(str(r) for r in plan)
    exec_ms = None
    for line in plan:
        if "Execution Time:" in str(line):
            exec_ms = float(str(line).split(":")[1].strip().split()[0])
    out = {
        "sync_epoch": sync.epoch_after,
        "injected_relation_bytes": injected,
        "drift_bytes": rec.drift_bytes,
        "drift_level": rec.drift_level,
        "error_pct": 100.0 * (rec.drift_bytes - injected) / injected if injected else None,
        "count_cost_index_forced": {"exec_ms": exec_ms, "index_scan": "Index" in plan_text, "plan": plan_text},
        "measured_at": datetime.now(UTC).isoformat(),
    }
    Path(__file__).with_name("calibration_drift.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2)[:3000])
    await engine.dispose()


asyncio.run(main())
