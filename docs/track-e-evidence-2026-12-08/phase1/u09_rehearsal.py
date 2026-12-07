"""U-09 maintenance rehearsal (JI-PROMPT-2026-12-08-02 Phase 1, Track E workstream B).

Run A (maintained clone): template-clone the Phase 0 VACUUM-FULL-maintained
125K DB, prune P2 batched, decompose reclaim DELETE vs VACUUM vs VACUUM FULL.
Run B (as-generated, D2-comparable): preserve Phase 0 state as a backup clone,
regenerate a fresh as-generated 125K dataset under the generator's allowlisted
name, prune P2 batched (closes D2's not-measured batched timing), decompose,
then REINDEX DATABASE comparison.

Safety: every DROP / CREATE ... TEMPLATE / VACUUM FULL / REINDEX runs in a
psql session whose first statement is a fail-closed DO-block identity check
(current_database, port=55436, data_directory .../harness/pg16-fresh). The
prune's DELETEs run on a SQLAlchemy engine whose target DB is identity-checked
in the same engine immediately before. Protected names (q26_deployment_125k,
trackd2_*) are never targets.
"""

from __future__ import annotations

import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from jobindex.db.retention import BatchController, invariant_sweep, prune_closed_job_occurrences

REPO = Path.home() / "workspace/jobindex-q22/repo-ji02-storage"
EVID = Path.home() / "workspace/jobindex-q22/integration/evidence/storage-retention-2026-12-08/phase1"
PSQL = "/usr/lib/postgresql/16/bin/psql"
PORT = 55436
DD_SUFFIX = "harness/pg16-fresh"
PROTECTED = ("q26_deployment_125k",)
RESULTS_PATH = EVID / "u09_results.json"

results: dict = {
    "prompt": "JI-PROMPT-2026-12-08-02 Phase 1 (Track E workstream B)",
    "environment": "disposable PG16.15 harness 127.0.0.1:55436 (harness/pg16-fresh)",
    "started_utc": datetime.now(timezone.utc).isoformat(),
    "runs": {},
}
if RESULTS_PATH.exists():  # accumulate across stage invocations, never clobber
    results = json.loads(RESULTS_PATH.read_text())


def dump() -> None:
    RESULTS_PATH.write_text(json.dumps(results, indent=2, default=str))


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def dsn(db: str) -> str:
    return f"postgresql://postgres@127.0.0.1:{PORT}/{db}"


def sa_dsn(db: str) -> str:
    return f"postgresql+asyncpg://postgres@127.0.0.1:{PORT}/{db}"


def guard_sql(db: str) -> str:
    assert db not in PROTECTED and not db.startswith("trackd2_"), db
    return (
        "DO $$ BEGIN "
        f"IF current_database() <> '{db}' "
        f"OR current_setting('port') <> '{PORT}' "
        f"OR current_setting('data_directory') NOT LIKE '%{DD_SUFFIX}' "
        "THEN RAISE EXCEPTION 'identity mismatch: % % %', current_database(), "
        "current_setting('port'), current_setting('data_directory'); END IF; END $$;"
    )


def psql(db: str, sql: str, *, guard: bool = False) -> str:
    """One psql session; when guard=True the fail-closed identity DO block runs first."""
    script = (guard_sql(db) + "\n" if guard else "") + sql
    proc = subprocess.run(
        [PSQL, "-h", "127.0.0.1", "-p", str(PORT), "-U", "postgres", "-d", db,
         "-v", "ON_ERROR_STOP=1", "-At"],
        input=script, capture_output=True, text=True, timeout=3600,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"psql on {db} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


async def identity(conn: asyncpg.Connection, expected_db: str) -> dict:
    row = await conn.fetchrow(
        "SELECT current_database() AS db, current_setting('data_directory') AS dd, "
        "current_setting('port') AS port, current_setting('server_version') AS ver"
    )
    info = dict(row)
    assert info["db"] == expected_db, info
    assert info["port"] == str(PORT), info
    assert info["dd"].endswith(DD_SUFFIX), info
    assert expected_db not in PROTECTED and not expected_db.startswith("trackd2_")
    return info


async def measure(db: str) -> dict:
    conn = await asyncpg.connect(dsn(db))
    try:
        info = await identity(conn, db)
        sizes = await conn.fetchrow(
            """
            SELECT pg_database_size(current_database()) AS db_bytes,
              pg_total_relation_size('job_occurrence') AS occ_total,
              pg_relation_size('job_occurrence') AS occ_heap,
              pg_indexes_size('job_occurrence') AS occ_indexes,
              pg_total_relation_size('job') AS job_total,
              pg_relation_size('job') AS job_heap,
              pg_indexes_size('job') AS job_indexes,
              (SELECT count(*) FROM job) AS jobs,
              (SELECT count(*) FROM job_occurrence) AS occurrences,
              (SELECT count(*) FROM job_cluster) AS clusters,
              (SELECT count(*) FROM source) AS sources,
              (SELECT count(*) FROM job_occurrence o JOIN job j ON j.id = o.job_id
                WHERE NOT o.is_live AND j.status = 'closed') AS eligible_p2,
              (SELECT count(*) FROM change_event) AS change_events
            """
        )
        stat = await conn.fetchrow(
            "SELECT n_live_tup, n_dead_tup, last_vacuum, last_autovacuum, last_analyze "
            "FROM pg_stat_user_tables WHERE relname = 'job_occurrence'"
        )
        mix = await conn.fetch(
            "SELECT status, is_canonical, count(*) AS n FROM job "
            "GROUP BY status, is_canonical ORDER BY status, is_canonical"
        )
        out = dict(sizes)
        out["identity"] = info
        out["occ_stat"] = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                           for k, v in dict(stat).items()}
        out["status_mix"] = [dict(r) for r in mix]
        out["db_mib"] = round(out["db_bytes"] / 1048576, 2)
        return out
    finally:
        await conn.close()


async def sweep(db: str) -> dict:
    engine = create_async_engine(sa_dsn(db), pool_pre_ping=False)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            return await invariant_sweep(session)
    finally:
        await engine.dispose()


def jsonable_batch(b: dict) -> dict:
    out = {}
    for k, v in b.items():
        if isinstance(v, tuple):
            out[k] = [v[0].isoformat(), str(v[1])]
        else:
            out[k] = v
    return out


async def prune(db: str) -> dict:
    engine = create_async_engine(sa_dsn(db), pool_pre_ping=False,
                                 connect_args={"timeout": 10, "command_timeout": 120})
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        # Identity-check on the same engine immediately before the DELETEs.
        conn = await asyncpg.connect(dsn(db))
        try:
            info = await identity(conn, db)
        finally:
            await conn.close()
        controller = BatchController()
        t0 = time.perf_counter()
        report = await prune_closed_job_occurrences(factory, budget_s=600.0, controller=controller)
        wall = time.perf_counter() - t0
    finally:
        await engine.dispose()
    batches = [jsonable_batch(b) for b in report.batches]
    durations = [b["duration_ms"] for b in report.batches]
    ms_per_row = [b["duration_ms"] / b["rows_selected"] for b in report.batches if b["rows_selected"]]
    by_size: dict[str, list[float]] = {}
    for b in report.batches:
        if b["rows_selected"]:
            by_size.setdefault(str(b["batch_size_before"]), []).append(float(b["duration_ms"]))
    return {
        "identity": info,
        "budget_s": 600.0,
        "wall_s": round(wall, 3),
        "elapsed_s": report.elapsed_s,
        "scan_complete": report.scan_complete,
        "reschedule": report.reschedule,
        "totals": report.totals,
        "controller_state": report.controller_state,
        "batch_stats": {
            "count": len(durations),
            "duration_ms_min": min(durations) if durations else None,
            "duration_ms_median": statistics.median(durations) if durations else None,
            "duration_ms_max": max(durations) if durations else None,
            "duration_ms_mean": round(statistics.mean(durations), 2) if durations else None,
            "ms_per_row_median": round(statistics.median(ms_per_row), 4) if ms_per_row else None,
            "ms_per_row_mean": round(statistics.mean(ms_per_row), 4) if ms_per_row else None,
            "batch_size_trajectory": [b["batch_size_before"] for b in report.batches],
            "median_duration_by_size": {
                k: {"n": len(v), "median_ms": statistics.median(v),
                    "median_ms_per_row": round(statistics.median(v) / int(k), 4)}
                for k, v in sorted(by_size.items(), key=lambda kv: int(kv[0]))
            },
            "lock_wait_backends_max": max((b["lock_wait_backends"] for b in report.batches), default=0),
            "lock_wait_ms_max": max((b["lock_wait_ms"] for b in report.batches), default=0),
            "pause_ms_final": report.batches[-1]["pause_ms"] if report.batches else None,
        },
        "batches": batches,
    }


async def run_sequence(db: str, label: str, *, reindex: bool) -> None:
    run: dict = {"database": db, "label": label}
    results["runs"][label] = run
    log(f"== {label}: pre sizes on {db}")
    run["pre"] = await measure(db)
    run["sweep_pre"] = await sweep(db)
    dump()
    log(f"== {label}: prune (budget 600s, default controller)")
    run["prune"] = await prune(db)
    dump()
    log(f"== {label}: post-DELETE sizes")
    run["post_delete"] = await measure(db)
    run["sweep_post_delete"] = await sweep(db)
    dump()
    log(f"== {label}: VACUUM (ANALYZE) job_occurrence")
    t0 = time.perf_counter()
    psql(db, "VACUUM (ANALYZE) job_occurrence;", guard=True)
    run["vacuum_s"] = round(time.perf_counter() - t0, 3)
    run["post_vacuum"] = await measure(db)
    dump()
    log(f"== {label}: VACUUM FULL job_occurrence")
    t0 = time.perf_counter()
    psql(db, "VACUUM FULL job_occurrence;", guard=True)
    run["vacuum_full_s"] = round(time.perf_counter() - t0, 3)
    run["post_vacuum_full"] = await measure(db)
    run["sweep_post_vacuum_full"] = await sweep(db)
    dump()
    if reindex:
        log(f"== {label}: REINDEX DATABASE")
        t0 = time.perf_counter()
        psql(db, "REINDEX DATABASE;", guard=True)
        run["reindex_s"] = round(time.perf_counter() - t0, 3)
        run["post_reindex"] = await measure(db)
        run["sweep_post_reindex"] = await sweep(db)
        dump()
    log(f"== {label}: done")


def run_cmd(cmd: list[str], env: dict, logfile: Path) -> None:
    log(f"run: {' '.join(cmd)}")
    with logfile.open("w") as fh:
        proc = subprocess.run(cmd, cwd=REPO, env=env, stdout=fh, stderr=subprocess.STDOUT,
                              timeout=3600)
    if proc.returncode != 0:
        tail = logfile.read_text()[-3000:]
        raise RuntimeError(f"command failed ({proc.returncode}): {cmd}\n{tail}")


def base_env() -> dict:
    env = {k: v for k, v in os.environ.items()
           if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    env["NO_PROXY"] = "localhost,127.0.0.1"
    env["PYTHONPATH"] = f"{REPO}/src:{REPO}"
    return env


async def main() -> None:
    py = str(Path.home() / "workspace/jobindex-q22/venv/bin/python")
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"

    if stage in ("all", "a"):
        # --- Run A: maintained clone -------------------------------------
        psql("postgres",
             "CREATE DATABASE jobindex_retention_phase1_u09m "
             "TEMPLATE jobindex_benchmark_disposable;", guard=True)
        log("cloned jobindex_retention_phase1_u09m from jobindex_benchmark_disposable")
        await run_sequence("jobindex_retention_phase1_u09m", "A_maintained_clone", reindex=False)

    if stage in ("all", "b"):
        # --- Run B: as-generated regeneration -----------------------------
        psql("postgres",
             "CREATE DATABASE jobindex_retention_phase1_p0backup "
             "TEMPLATE jobindex_benchmark_disposable;", guard=True)
        log("cloned jobindex_retention_phase1_p0backup (Phase 0 state preserved)")
        psql("postgres", "DROP DATABASE jobindex_benchmark_disposable;", guard=True)
        psql("postgres", "CREATE DATABASE jobindex_benchmark_disposable;", guard=True)
        log("recreated jobindex_benchmark_disposable empty")
        env = base_env()
        env["JOBINDEX_DATABASE_URL"] = sa_dsn("jobindex_benchmark_disposable")
        run_cmd([py, "-m", "alembic", "upgrade", "0024_s7_coverage"], env,
                EVID / "alembic_125k_phase1.log")
        ver = psql("jobindex_benchmark_disposable", "SELECT version_num FROM alembic_version;")
        results["runs"]["B_setup"] = {"alembic_version": ver}
        dump()
        assert ver == "0024_s7_coverage", ver
        env["JOBINDEX_BENCHMARK_DATABASE"] = "disposable"
        env["JOBINDEX_BENCHMARK_DIAGNOSTIC_JOBS"] = "125000"
        env["JOBINDEX_BENCHMARK_SEED"] = "20261128"
        env["JOBINDEX_BENCHMARK_DISTRIBUTION_OUT"] = str(EVID / "dist_125k_phase1.json")
        run_cmd([py, "scripts/benchmark/generate_dataset.py"], env,
                EVID / "gen_125k_phase1.log")
        log("125K as-generated dataset regenerated")
        await run_sequence("jobindex_benchmark_disposable", "B_as_generated", reindex=True)

    if stage == "b2":
        # Resume after the exec-dispatch SIGTERM killed stage B mid-generation:
        # p0backup exists, jobindex_benchmark_disposable is empty @0024
        # (generator transaction rolled back). Regenerate + run B sequence.
        env = base_env()
        env["JOBINDEX_DATABASE_URL"] = sa_dsn("jobindex_benchmark_disposable")
        ver = psql("jobindex_benchmark_disposable", "SELECT version_num FROM alembic_version;")
        jobs = psql("jobindex_benchmark_disposable", "SELECT count(*) FROM job;")
        assert ver == "0024_s7_coverage" and jobs == "0", (ver, jobs)
        env["JOBINDEX_BENCHMARK_DATABASE"] = "disposable"
        env["JOBINDEX_BENCHMARK_DIAGNOSTIC_JOBS"] = "125000"
        env["JOBINDEX_BENCHMARK_SEED"] = "20261128"
        env["JOBINDEX_BENCHMARK_DISTRIBUTION_OUT"] = str(EVID / "dist_125k_phase1.json")
        run_cmd([py, "scripts/benchmark/generate_dataset.py"], env,
                EVID / "gen_125k_phase1.log")
        log("125K as-generated dataset regenerated (b2)")
        await run_sequence("jobindex_benchmark_disposable", "B_as_generated", reindex=True)

    if stage == "a2":
        # Run A telemetry re-run: the first stage-B invocation overwrote
        # u09_results.json (fresh dict) before the merge fix above. Fresh
        # clone from p0backup (identical Phase 0 maintained state).
        psql("postgres",
             "CREATE DATABASE jobindex_retention_phase1_u09m2 "
             "TEMPLATE jobindex_retention_phase1_p0backup;", guard=True)
        log("cloned jobindex_retention_phase1_u09m2 from jobindex_retention_phase1_p0backup")
        await run_sequence("jobindex_retention_phase1_u09m2", "A_maintained_clone", reindex=False)

    results["finished_utc"] = datetime.now(timezone.utc).isoformat()
    dump()
    log("rehearsal complete")


if __name__ == "__main__":
    asyncio.run(main())
