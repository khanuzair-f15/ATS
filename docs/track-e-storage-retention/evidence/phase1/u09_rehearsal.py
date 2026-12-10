"""U-09 maintenance rehearsal — B2 recovery edition (JI-PROMPT-2026-12-08-02 Phase 1).

Recovery changes vs the interrupted workstream-B script (original preserved as
u09_rehearsal_orig.py.bak):
  * Persistence: each run writes ONLY its own JSON file
    (runA2_results.json / runB_results.json), dumped incrementally after every
    step. No shared results dict is loaded or merged across invocations, so a
    later stage can never clobber an earlier run's numbers (the original bug
    that lost Run A telemetry).
  * Generator: launched as a background subprocess and polled; NO 3600s cap
    (safety deadline 14400s). The original subprocess.run(timeout=3600) killed
    generation at ~100k/125k jobs.
  * Stage a2: fresh clone jobindex_retention_phase1_u09m2 from
    jobindex_retention_phase1_p0backup (Phase 0 maintained state), recapturing
    Run A decomposition + per-batch telemetry.
  * Stage b3: drop + recreate jobindex_benchmark_disposable @0024, regenerate
    the as-generated 125K dataset, then P2 batched prune + DELETE/VACUUM/
    VACUUM FULL decomposition + REINDEX DATABASE comparison + invariant sweeps.

Safety: every DROP / CREATE ... TEMPLATE / VACUUM FULL / REINDEX runs in a
psql session whose first statement is a fail-closed DO-block identity check
(current_database, port=55442, data_directory .../harness/pg16-fresh,
server_version major 16). Protected names (q26_deployment_125k, trackd2_*)
are never targets. The prune's DELETEs run on a SQLAlchemy engine whose
target DB is identity-checked immediately before.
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
PORT = 55442  # deviation: 55436 occupied by sibling pg16-data cluster post-restart; data_directory guard unchanged
DD_SUFFIX = "harness/pg16-fresh"
PROTECTED = ("q26_deployment_125k",)
GEN_DEADLINE_S = 14400  # safety bound only; expected ~3600-4500s under load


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
        "OR split_part(current_setting('server_version'), '.', 1) <> '16' "
        "THEN RAISE EXCEPTION 'identity mismatch: % % % %', current_database(), "
        "current_setting('port'), current_setting('data_directory'), "
        "current_setting('server_version'); END IF; END $$;"
    )


def psql(db: str, sql: str, *, guard: bool = False, timeout: int = 3600) -> str:
    script = (guard_sql(db) + "\n" if guard else "") + sql
    proc = subprocess.run(
        [PSQL, "-h", "127.0.0.1", "-p", str(PORT), "-U", "postgres", "-d", db,
         "-v", "ON_ERROR_STOP=1", "-At"],
        input=script, capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"psql on {db} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def db_exists(name: str) -> bool:
    out = psql("postgres", f"SELECT count(*) FROM pg_database WHERE datname = '{name}';")
    return out == "1"


def drop_db(name: str) -> None:
    assert name not in PROTECTED and not name.startswith("trackd2_"), name
    psql("postgres", f"DROP DATABASE IF EXISTS {name} WITH (FORCE);", guard=True)
    log(f"dropped {name} (if existed)")


async def identity(conn: asyncpg.Connection, expected_db: str) -> dict:
    row = await conn.fetchrow(
        "SELECT current_database() AS db, current_setting('data_directory') AS dd, "
        "current_setting('port') AS port, current_setting('server_version') AS ver"
    )
    info = dict(row)
    assert info["db"] == expected_db, info
    assert info["port"] == str(PORT), info
    assert info["dd"].endswith(DD_SUFFIX), info
    assert info["ver"].split(".")[0] == "16", info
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
        out["occ_total_mib"] = round(out["occ_total"] / 1048576, 2)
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
    durations = [float(b["duration_ms"]) for b in report.batches]
    ms_per_row = [b["duration_ms"] / b["rows_selected"] for b in report.batches if b["rows_selected"]]
    by_size: dict[str, list[float]] = {}
    for b in report.batches:
        if b["rows_selected"]:
            by_size.setdefault(str(b["batch_size_before"]), []).append(float(b["duration_ms"]))
    ewma_traj = [b["ewma_ms_per_row"] for b in report.batches]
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
            "duration_ms_sum": round(sum(durations), 1) if durations else None,
            "ms_per_row_median": round(statistics.median(ms_per_row), 4) if ms_per_row else None,
            "ms_per_row_mean": round(statistics.mean(ms_per_row), 4) if ms_per_row else None,
            "ms_per_row_min": round(min(ms_per_row), 4) if ms_per_row else None,
            "ms_per_row_max": round(max(ms_per_row), 4) if ms_per_row else None,
            "ewma_ms_per_row_trajectory": ewma_traj,
            "ewma_ms_per_row_final": ewma_traj[-1] if ewma_traj else None,
            "batch_size_trajectory": [b["batch_size_before"] for b in report.batches],
            "batch_size_after_trajectory": [b["batch_size_after"] for b in report.batches],
            "pause_ms_trajectory": [b["pause_ms"] for b in report.batches],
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


SIZE_KEYS = ("db_bytes", "occ_total", "occ_heap", "occ_indexes",
             "job_total", "job_heap", "job_indexes")


def decomposition(run: dict) -> dict:
    steps = [("pre", "post_delete", "DELETE"),
             ("post_delete", "post_vacuum", "VACUUM"),
             ("post_vacuum", "post_vacuum_full", "VACUUM_FULL"),
             ("post_vacuum_full", "post_reindex", "REINDEX")]
    out: dict = {}
    for a, b, label in steps:
        if a in run and b in run:
            out[label] = {
                k: {"delta_bytes": int(run[b][k]) - int(run[a][k]),
                    "delta_mib": round((int(run[b][k]) - int(run[a][k])) / 1048576, 3)}
                for k in SIZE_KEYS
            }
    if "pre" in run:
        last = "post_reindex" if "post_reindex" in run else "post_vacuum_full"
        if last in run:
            out["TOTAL_pre_to_final"] = {
                k: {"delta_bytes": int(run[last][k]) - int(run["pre"][k]),
                    "delta_mib": round((int(run[last][k]) - int(run["pre"][k])) / 1048576, 3)}
                for k in SIZE_KEYS
            }
    return out


async def run_sequence(db: str, label: str, out_path: Path, *, reindex: bool) -> dict:
    run: dict = {
        "prompt": "JI-PROMPT-2026-12-08-02 Phase 1 (Track E workstream B2 recovery)",
        "environment": "disposable PG16 harness 127.0.0.1:55442 (55436 occupied by sibling cluster; see phase1_summary.md) (harness/pg16-fresh)",
        "label": label,
        "database": db,
        "started_utc": datetime.now(timezone.utc).isoformat(),
    }

    def dump() -> None:
        out_path.write_text(json.dumps(run, indent=2, default=str))

    dump()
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
    run["decomposition"] = decomposition(run)
    run["finished_utc"] = datetime.now(timezone.utc).isoformat()
    dump()
    log(f"== {label}: done -> {out_path.name}")
    return run


def run_cmd(cmd: list[str], env: dict, logfile: Path, timeout: int | None = None) -> None:
    log(f"run: {' '.join(cmd)}")
    with logfile.open("w") as fh:
        proc = subprocess.run(cmd, cwd=REPO, env=env, stdout=fh, stderr=subprocess.STDOUT,
                              timeout=timeout)
    if proc.returncode != 0:
        tail = logfile.read_text()[-3000:]
        raise RuntimeError(f"command failed ({proc.returncode}): {cmd}\n{tail}")


def run_generator_background(env: dict, logfile: Path) -> float:
    """Launch the dataset generator as a background process and poll.

    No fixed short cap: polls every 30s until exit, with only a 4h safety
    deadline. Progress (last JSON line of the generator log) is echoed.
    """
    py = str(Path.home() / "workspace/jobindex-q22/venv/bin/python")
    cmd = [py, "scripts/benchmark/generate_dataset.py"]
    log(f"run (background, deadline {GEN_DEADLINE_S}s): {' '.join(cmd)}")
    t0 = time.perf_counter()
    with logfile.open("w") as fh:
        proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdout=fh, stderr=subprocess.STDOUT)
        last_line = ""
        while True:
            rc = proc.poll()
            elapsed = time.perf_counter() - t0
            try:
                lines = [ln for ln in logfile.read_text().splitlines() if ln.strip()]
                if lines and lines[-1] != last_line:
                    last_line = lines[-1]
                    log(f"gen progress @{elapsed:.0f}s: {last_line[:300]}")
            except OSError:
                pass
            if rc is not None:
                break
            if elapsed > GEN_DEADLINE_S:
                proc.kill()
                raise RuntimeError(f"generator exceeded safety deadline {GEN_DEADLINE_S}s")
            time.sleep(30)
    wall = time.perf_counter() - t0
    if proc.returncode != 0:
        tail = logfile.read_text()[-3000:]
        raise RuntimeError(f"generator failed ({proc.returncode})\n{tail}")
    log(f"generator finished in {wall:.1f}s")
    return wall


def base_env() -> dict:
    env = {k: v for k, v in os.environ.items()
           if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
    env["NO_PROXY"] = "localhost,127.0.0.1"
    env["PYTHONPATH"] = f"{REPO}/src:{REPO}"
    return env


async def stage_a2() -> None:
    assert db_exists("jobindex_retention_phase1_p0backup"), "p0backup missing"
    src = psql("jobindex_retention_phase1_p0backup",
               "SELECT (SELECT count(*) FROM job) || '/' || (SELECT count(*) FROM job_occurrence);")
    log(f"p0backup jobs/occurrences = {src}")
    if db_exists("jobindex_retention_phase1_u09m2"):
        drop_db("jobindex_retention_phase1_u09m2")
    psql("postgres",
         "CREATE DATABASE jobindex_retention_phase1_u09m2 "
         "TEMPLATE jobindex_retention_phase1_p0backup;", guard=True)
    log("cloned jobindex_retention_phase1_u09m2 from jobindex_retention_phase1_p0backup")
    await run_sequence("jobindex_retention_phase1_u09m2", "A2_maintained_clone",
                       EVID / "runA2_results.json", reindex=False)


async def stage_b3() -> None:
    py = str(Path.home() / "workspace/jobindex-q22/venv/bin/python")
    # Record pre-drop state of the partial-generation DB for the summary.
    pre_state = "absent"
    if db_exists("jobindex_benchmark_disposable"):
        try:
            pre_state = psql(
                "jobindex_benchmark_disposable",
                "SELECT (SELECT count(*) FROM job) || '/' || (SELECT count(*) FROM job_occurrence) "
                "|| ' ver=' || (SELECT version_num FROM alembic_version);")
        except Exception as exc:  # noqa: BLE001 - recorded, drop proceeds guarded
            pre_state = f"unreadable: {exc}"
    log(f"pre-drop jobindex_benchmark_disposable state: {pre_state}")
    drop_db("jobindex_benchmark_disposable")
    psql("postgres", "CREATE DATABASE jobindex_benchmark_disposable;", guard=True)
    log("recreated jobindex_benchmark_disposable empty")
    env = base_env()
    env["JOBINDEX_DATABASE_URL"] = sa_dsn("jobindex_benchmark_disposable")
    run_cmd([py, "-m", "alembic", "upgrade", "0024_s7_coverage"], env,
            EVID / "alembic_125k_phase1_b3.log", timeout=1800)
    ver = psql("jobindex_benchmark_disposable", "SELECT version_num FROM alembic_version;")
    jobs = psql("jobindex_benchmark_disposable", "SELECT count(*) FROM job;")
    assert ver == "0024_s7_coverage" and jobs == "0", (ver, jobs)
    log(f"alembic ok: {ver}, jobs={jobs}")
    env["JOBINDEX_BENCHMARK_DATABASE"] = "disposable"
    env["JOBINDEX_BENCHMARK_DIAGNOSTIC_JOBS"] = "125000"
    env["JOBINDEX_BENCHMARK_SEED"] = "20261128"
    env["JOBINDEX_BENCHMARK_DISTRIBUTION_OUT"] = str(EVID / "dist_125k_phase1_b3.json")
    gen_wall = run_generator_background(env, EVID / "gen_125k_phase1_b3.log")
    counts = psql("jobindex_benchmark_disposable",
                  "SELECT (SELECT count(*) FROM job) || '/' || (SELECT count(*) FROM job_occurrence) "
                  "|| '/' || (SELECT count(*) FROM job_cluster) || '/' || (SELECT count(*) FROM source);")
    log(f"125K as-generated dataset regenerated: jobs/occ/clusters/sources = {counts}")
    run = await run_sequence("jobindex_benchmark_disposable", "B_as_generated",
                             EVID / "runB_results.json", reindex=True)
    run["setup"] = {"pre_drop_state": pre_state, "alembic_version": ver,
                    "generator_wall_s": round(gen_wall, 1), "post_gen_counts": counts}
    (EVID / "runB_results.json").write_text(json.dumps(run, indent=2, default=str))
    log("runB setup recorded")


async def main() -> None:
    stage = sys.argv[1] if len(sys.argv) > 1 else "all"
    # Cluster identity gate before anything destructive.
    gate = psql("postgres",
                "SELECT current_setting('port') || ' ' || current_setting('data_directory') "
                "|| ' ' || current_setting('server_version');")
    log(f"cluster gate: {gate}")
    assert gate.startswith(f"{PORT} ") and DD_SUFFIX in gate, gate
    if stage in ("all", "a2"):
        await stage_a2()
    if stage in ("all", "b3"):
        await stage_b3()
    log("rehearsal complete")


if __name__ == "__main__":
    asyncio.run(main())
