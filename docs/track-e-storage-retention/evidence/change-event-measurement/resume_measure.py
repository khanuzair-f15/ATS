"""Resume of measure_change_event.py after VACUUM-in-transaction failure at
the wave-6 maintained point (waves 0-6 committed). Fixes maintenance to use
an AUTOCOMMIT connection, extends waves to 14 (closure lags one wave: the
closure view needs a prior successful run after stale_since_at, so the
recent_closed class dropped at wave 11 closes at wave 13), then runs the
P2 / P1 / Greenhouse phases. Writes results.json (merged)."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from measure_change_event import (
    CLASSES, DSN, DESC, N_SOURCES, PER_SOURCE, T0, UPDATE_KINDS, WAVE,
    Connector, FetchRun, GreenhousePosting, Source, class_of,
    evict_closed_jobs, ingest_listing, persist_greenhouse_posts, posting,
    prune_closed_job_occurrences, sizes,
)

WAVES_0_6 = [  # from run.log (events, total bytes, status counts)
    (0, 8000, 2318336), (1, 13196, 4579328), (2, 19342, 7389184),
    (3, 20803, 7970816), (4, 24235, 9478144), (5, 27637, 11051008),
    (6, 29909, 12050432),
]


def updates_at(idx: int, wave: int) -> str | None:
    n = CLASSES[class_of(idx)][1]
    if n == 0 or wave == 0:
        return None
    sched = sorted({1 + (k * 9 // max(n, 1)) for k in range(n)})
    if wave in sched:
        return UPDATE_KINDS[(sched.index(wave) + idx) % len(UPDATE_KINDS)]
    return None


def present(idx: int, wave: int) -> bool:
    drop = CLASSES[class_of(idx)][2]
    return drop is None or wave < drop


async def maintain(engine) -> None:
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("VACUUM ANALYZE change_event"))
        await conn.execute(text("REINDEX TABLE change_event"))


async def class_stats(session: AsyncSession) -> dict:
    rows = (await session.execute(text("""
        SELECT split_part(j.origin_external_id, '-', 2) AS cls,
               count(DISTINCT j.id) AS jobs, count(ce.id) AS events,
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


async def main() -> None:
    engine = create_async_engine(DSN, pool_size=2, max_overflow=0)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    out: dict = {"waves": [{"wave": w, "events": e, "total": t, "source": "run.log"}
                           for w, e, t in WAVES_0_6],
                 "meta": {"sources": N_SOURCES, "per_source": PER_SOURCE,
                          "jobs_planned": N_SOURCES * PER_SOURCE,
                          "t0": T0.isoformat(), "wave_days": 7, "seed": 20261128,
                          "resume_note": "waves 0-6 from first run; VACUUM fix + "
                                         "waves extended to 14 for closure lag"}}
    async with factory() as s:
        assert (await s.execute(text("select current_database()"))).scalar_one() == \
            "jobindex_retention_disposable_change_event_20261209"
        source_ids = [r[0] for r in (await s.execute(
            select(Source.id).where(Source.tenant_key.like("ce-meas-%"))
            .where(Source.tenant_key != "ce-meas-gh").order_by(Source.tenant_key))).all()]
        gh_id = (await s.execute(select(Source.id).where(
            Source.tenant_key == "ce-meas-gh"))).scalar_one()
        n_runs = int((await s.execute(text("SELECT count(*) FROM fetch_run"))).scalar_one())
        await s.commit()
    assert n_runs == 32, n_runs  # waves 0-7 x 4 sources

    # maintained mid point at wave-6 state (recorded in resume run 1)
    out["maintained_mid"] = {"heap": 5357568, "total": 10690560, "idx": 5292032,
                             "toast": 0, "events": 29909, "jobs": 8000,
                             "db_bytes": 68639767}
    out["waves"].append({"wave": 7, "events": 32586, "total": 12664832,
                         "by_status": {"open": 7200, "stale": 800},
                         "source": "resume run 1 log"})

    rev_count: dict[int, int] = {}
    for idx in range(PER_SOURCE):
        rev_count[idx] = sum(1 for w in range(0, 8)
                             if present(idx, w) and updates_at(idx, w))

    # Clock-stamp compression (documented): generic ingestion stamps
    # stale_since_at/closure_evidence_at with real wall-clock, so elapsed
    # time is simulated by backdating ONLY those stamps between waves.
    # Stale/close transitions, the closure view, P2 and P1 all execute
    # through real code paths.
    async def backdate_stale(stale_wave: int) -> int:
        # Simulated stale stamp: the wave the job went stale, minus 4 d, so
        # the closure view's two conditions both hold in simulated time
        # (stale_since < DB now - 72h; a complete run started after it).
        sim = T0 + timedelta(days=stale_wave * 7 - 4)
        async with factory() as s:
            r = await s.execute(text(
                "UPDATE job SET stale_since_at = :sim "
                "WHERE status='stale' AND stale_since_at > now() - interval '1 day'"),
                {"sim": sim})
            await s.commit()
            return r.rowcount

    n_bd = await backdate_stale(4)  # eligible class staled at wave 4
    print(f"backdated stale_since_at for {n_bd} jobs (simulated)", flush=True)

    for wave in range(8, 15):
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
            snap["by_field"] = dict((await s.execute(text(
                "SELECT field, count(*) FROM change_event GROUP BY field"))).all())
            snap["by_status"] = dict((await s.execute(text(
                "SELECT status, count(*) FROM job GROUP BY status"))).all())
            await s.commit()
        snap.update({"wave": wave, "now": now.isoformat()})
        out["waves"].append(snap)
        print(f"wave {wave}: events={snap['events']} total={snap['total']} "
              f"status={snap['by_status']}", flush=True)
        n_bd = await backdate_stale(wave)
        if n_bd:
            print(f"  backdated stale_since_at for {n_bd} jobs", flush=True)

    async with factory() as s:
        out["pre_retention_raw"] = await sizes(s)
        await s.commit()
    await maintain(engine)
    async with factory() as s:
        out["maintained_final"] = await sizes(s)
        out["class_pre_retention"] = await class_stats(s)
        out["field_widths"] = {
            r[0]: {"n": int(r[1]), "avg_col_bytes": float(r[2]),
                   "avg_old_len": float(r[3] or 0), "avg_new_len": float(r[4] or 0)}
            for r in (await s.execute(text("""
                SELECT field, count(*), avg(pg_column_size(change_event.*)),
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
        out["closure_times"] = {
            r[0]: str(r[1]) for r in (await s.execute(text("""
                SELECT split_part(origin_external_id,'-',2), min(closure_evidence_at)
                FROM job WHERE status='closed' GROUP BY 1"""))).all()}
        await s.commit()
    print(f"maintained final: {out['maintained_final']}", flush=True)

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
        await s.commit()
    await maintain(engine)
    async with factory() as s:
        after_p2_maint = await sizes(s)
        await s.commit()
    out["p2"] = {"report": {**p2.totals, "scan_complete": p2.scan_complete,
                            "stop_reason": p2.stop_reason},
                 "before": before_p2, "after_raw": after_p2,
                 "after_maintained": after_p2_maint,
                 "occ_before": occ_before, "occ_after": occ_after,
                 "unlinked_before": unlinked_before, "unlinked_after": unlinked_after}
    print(f"P2: {out['p2']['report']} occ {occ_before}->{occ_after}", flush=True)

    # P1 evict (real path), approved = measurement sources (90 d horizon).
    # Clock compression: eligible-class closure_evidence_at backdated 120 d
    # (simulated elapsed time); recent_closed keeps its real stamp (~now),
    # so the 90 d horizon discriminates the classes inside real evict code.
    async with factory() as s:
        r = await s.execute(text(
            "UPDATE job SET closure_evidence_at = closure_evidence_at - interval '120 days' "
            "WHERE status='closed' AND split_part(origin_external_id,'-',2)='eligible'"))
        await s.commit()
        print(f"backdated eligible closure_evidence_at for {r.rowcount} jobs", flush=True)
    from datetime import UTC, datetime
    evict_now = datetime.now(UTC)
    async with factory() as s:
        before_p1 = await sizes(s)
        elig = int((await s.execute(text(
            "SELECT count(*) FROM job WHERE status='closed' AND closure_evidence_at < :cut"),
            {"cut": evict_now - timedelta(days=90)})).scalar_one())
        await s.commit()
    p1 = await evict_closed_jobs(factory, budget_s=600,
                                 approved_source_ids=source_ids, now=evict_now)
    async with factory() as s:
        after_p1 = await sizes(s)
        await s.commit()
    await maintain(engine)
    async with factory() as s:
        after_p1_maint = await sizes(s)
        tomb = int((await s.execute(text(
            "SELECT count(*) FROM job_tombstone WHERE kind='closed_evicted'"))).scalar_one())
        cap = (await s.execute(text(
            "SELECT coalesce(sum(change_event_count),0) FROM job_tombstone "
            "WHERE kind='closed_evicted'"))).scalar_one()
        out["class_post_retention"] = await class_stats(s)
        out["final"] = await sizes(s)
        out["final_status"] = dict((await s.execute(text(
            "SELECT status, count(*) FROM job GROUP BY status"))).all())
        await s.commit()
    out["p1"] = {"report": {**p1.totals, "scan_complete": p1.scan_complete,
                            "blocked": p1.blocked, "blocked_reason": p1.blocked_reason,
                            "pressure_band": str(p1.pressure_band)},
                 "eligible_closed_before": elig, "before": before_p1,
                 "after_raw": after_p1, "after_maintained": after_p1_maint,
                 "tombstones": tomb, "captured_event_count_sum": int(cap)}
    print(f"P1: {out['p1']['report']} tombstones={tomb}", flush=True)

    # Greenhouse-path side sample (300 jobs; salary/title/description updates)
    gh_counts: dict[str, int] = {}
    async def gh_wave(rev: int, kind: str) -> int:
        async with factory() as s:
            src = await s.get(Source, gh_id)
            run = FetchRun(id=uuid4(), source_id=gh_id,
                           started_at=T0 + timedelta(days=rev),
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
