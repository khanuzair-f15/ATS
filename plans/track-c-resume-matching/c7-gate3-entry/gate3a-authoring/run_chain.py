"""Gate 3a full-chain verification: assembled integrated tree on
disposable PG16+PG17.

Assembles (in scratch, copies only — sibling trees untouched):
  C worktree 0001..0024 + 0043_c_skill_dictionary + 0044_c_skill_evidence
  E 0025_storage_retention (repo-ji02-storage)
  B 0026..0032 (track-b-gate5; 0026 down relinked 0024 -> 0025 in copy)
  F mf2 -> mf4 -> 0041_scheduler_secret -> mf1 (wt-f06-wse;
  mf2 down relinked 0024 -> 0033_staging_bound in copy)

Explicit-revision upgrades only (never bare `alembic upgrade head`);
applied-set assertion after every step; 0018 never applied. Then
downgrade R-b, downgrade R-a, object-absence assertions, re-upgrade.

Usage: venv python run_chain.py [--engine 16|17|both]
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]  # worktree root
Q22 = WT.parents[1]
SCRATCH = Q22 / "gate3a-scratch"
VENV_PY = Q22 / "venv/bin/python"
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
PORTS = {16: 55531, 17: 55532}
DB = "gate3a"

CHAIN = [
    "0001_baseline", "0002_seed_platforms", "0003_occurrence_fetch_run",
    "0004_serverless_execution", "0005_fetch_run_attempt",
    "0006_greenhouse_ingestion", "0007_strategy_coordination",
    "0008_optimize_liveness_triggers", "0009_dispatcher_insert_conflict",
    "0010_search_approved_vector", "0011_live_occurrence_counter",
    "0012_hydration_indexes", "0013_source_directory_indexes",
    "0014_keyword_trgm_indexes", "0015_dead_column_removal",
    "0016_transient_descriptions", "0017_search_performance_indexes",
    "0019_combined_filter_index", "0020_retire_0018",
    "0021_search_rate_limit_bucket", "0022_publication_approval_record",
    "0023_greenhouse_coverage", "0024_s7_coverage",
    "0025_storage_retention",
    "0027_limiter", "0028_enrichment", "0029_cluster_canonical_fix",
    "0030_limiter_wal_opt", "0031_staged_ingestion",
    "0032_partitioned_dedup_proto", "0033_staging_bound",
    "0039_f06_mf2_privilege_hardening", "0040_f06_mf4_operational_roles",
    "0041_scheduler_secret", "0042_f06_mf1_publication_policy",
    "0043_c_skill_dictionary", "0044_c_skill_evidence",
]


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd[:6]), "..." if len(cmd) > 6 else "")
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        raise SystemExit(f"FAILED: {' '.join(cmd)}")
    return r


def server_cmd(engine: int, *args: str) -> list[str]:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    env = f"LD_LIBRARY_PATH={lib}"
    return ["runuser", "-u", "postgres", "--", "env", env,
            str(BIN[engine] / args[0]), *args[1:]]


def psql(engine: int, db: str, *args: str) -> str:
    # PG16 psql client for both engines (pg17root ships no libpq;
    # the wire protocol is compatible for these admin queries).
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    r = run(["runuser", "-u", "postgres", "--", "env",
             f"LD_LIBRARY_PATH={lib}", str(BIN[16] / "psql"),
             "-h", "127.0.0.1", "-p", str(PORTS[engine]), "-U", "postgres",
             "-d", db, "-v", "ON_ERROR_STOP=1", "-At", *args])
    return r.stdout.strip()


def assemble() -> Path:
    tree = SCRATCH / "tree"
    if tree.exists():
        shutil.rmtree(tree)
    (tree / "migrations/versions").mkdir(parents=True)
    shutil.copy(WT / "migrations/env.py", tree / "migrations/env.py")
    shutil.copy(WT / "migrations/script.py.mako", tree / "migrations/script.py.mako")
    ini = (WT / "alembic.ini").read_text()
    ini = ini.replace("script_location = migrations",
                      f"script_location = {tree / 'migrations'}")
    (tree / "alembic.ini").write_text(ini)

    def copy(src: Path, relink: tuple[str, str] | None = None) -> None:
        text = src.read_text()
        if relink:
            old, new = relink
            assert f'down_revision = "{old}"' in text, f"{src}: relink source missing"
            text = text.replace(f'down_revision = "{old}"',
                                f'down_revision = "{new}"')
        (tree / "migrations/versions" / src.name).write_text(text)

    cver = WT / "migrations/versions"
    file_for = {"0011_live_occurrence_counter": "0011_parent_live_occurrence_counter"}
    for rev in CHAIN:
        if rev.startswith(("000", "001", "002")) and rev not in (
                "0025_storage_retention", "0027_limiter", "0041_scheduler_secret",
                "0028_enrichment", "0029_cluster_canonical_fix",
                "0030_limiter_wal_opt"):
            copy(cver / f"{file_for.get(rev, rev)}.py")
    copy(Q22 / "repo-ji02-storage/migrations/versions/0025_storage_retention.py")
    bver = Q22 / "worktrees/track-b-gate5/migrations/versions"
    copy(bver / "0027_limiter.py", ("0024_s7_coverage", "0025_storage_retention"))
    for rev in ("0028_enrichment", "0029_cluster_canonical_fix",
                "0030_limiter_wal_opt", "0031_staged_ingestion",
                "0032_partitioned_dedup_proto", "0033_staging_bound"):
        copy(bver / f"{rev}.py")
    fver = Q22 / "wt-f06-wse/migrations/versions"
    copy(fver / "0039_f06_mf2_privilege_hardening.py",
         ("0024_s7_coverage", "0033_staging_bound"))
    copy(fver / "0040_f06_mf4_operational_roles.py")
    copy(fver / "0041_scheduler_secret.py")
    copy(fver / "0042_f06_mf1_publication_policy.py")
    copy(cver / "0043_c_skill_dictionary.py")
    copy(cver / "0044_c_skill_evidence.py")
    # 0018 stays in the raw graph (retired terminal), never applied.
    copy(cver / "0018_task_e_eligibility_flag.py")

    # Linearity assertion over the assembled graph.
    downs = {}
    for f in (tree / "migrations/versions").glob("*.py"):
        m = re.search(r'^revision[^=]*= "([^"]+)"', f.read_text(), re.M)
        d = re.search(r'^down_revision[^=]*= (?:"([^"]+)"|None)',
                      f.read_text(), re.M)
        downs[m.group(1)] = d.group(1) if d else None
    prev = None
    for rev in CHAIN:
        assert downs[rev] == prev, f"{rev}: down={downs[rev]} != prev={prev}"
        prev = rev
    heads = set(downs) - {d for d in downs.values() if d}
    assert heads == {"0018_task_e_eligibility_flag", CHAIN[-1]}, heads
    print(f"assembled: {len(downs)} revisions, heads={sorted(heads)}")
    return tree


def alembic(tree: Path, engine: int, *args: str) -> str:
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = (
        f"postgresql+asyncpg://postgres@127.0.0.1:{PORTS[engine]}/{DB}")
    env["PYTHONPATH"] = str(WT / "src")
    r = run([str(VENV_PY), "-m", "alembic", "-c", str(tree / "alembic.ini"),
             *args], env=env, cwd=str(tree))
    return r.stdout


def applied(engine: int) -> list[str]:
    out = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
    return [x for x in out.splitlines() if x]


def cluster(engine: int, action: str) -> None:
    data = SCRATCH / f"pg{engine}"
    if action == "init":
        shutil.rmtree(data, ignore_errors=True)
        data.mkdir(parents=True)
        run(["chown", "-R", "postgres:postgres", str(SCRATCH)])
        run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                       "--auth=trust", "-E", "UTF8"))
        run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l",
                       str(data / "log"), "-o",
                       f"-p {PORTS[engine]} -h 127.0.0.1 -k /tmp", "start"))
    elif action == "stop":
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data),
                                  "-m", "immediate", "stop"),
                       capture_output=True)


def run_engine(tree: Path, engine: int) -> dict:
    results = {"engine": engine, "steps": []}
    cluster(engine, "init")
    try:
        psql(engine, "postgres", "-c", f"CREATE DATABASE {DB}")
        # Supabase-shaped cluster: B 0027 revokes from anon/authenticated/
        # search_reader/search_limiter unguarded; emulate the hosted role
        # set on disposable clusters. (Integration note: F mf2 creates
        # search_reader/search_limiter but lands after B in the reserved
        # order — B 0027's unguarded REVOKE needs the roles pre-created
        # or a B-side guard at landing.)
        psql(engine, DB, "-c",
             "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
             "CREATE ROLE service_role NOLOGIN; "
             "CREATE ROLE search_reader NOLOGIN; "
             "CREATE ROLE search_limiter NOLOGIN")
        for rev in CHAIN:
            alembic(tree, engine, "upgrade", rev)
            got = applied(engine)
            ok = got == [rev]
            results["steps"].append({"upgrade": rev, "applied": got, "ok": ok})
            assert ok, f"after upgrade {rev}: applied={got}"
            print(f"[{engine}] upgrade {rev} OK")
        assert "0018_task_e_eligibility_flag" not in str(results)
        # Downgrade R-b, then R-a.
        alembic(tree, engine, "downgrade", "0043_c_skill_dictionary")
        assert applied(engine) == ["0043_c_skill_dictionary"]
        absent = psql(engine, DB, "-c",
                      "SELECT count(*) FROM information_schema.columns "
                      "WHERE table_name='job' AND column_name='skill_ids'")
        assert absent == "0", absent
        print(f"[{engine}] downgrade R-b OK (job.skill_ids absent)")
        alembic(tree, engine, "downgrade", "0042_f06_mf1_publication_policy")
        assert applied(engine) == ["0042_f06_mf1_publication_policy"]
        absent = psql(engine, DB, "-c",
                      "SELECT count(*) FROM pg_tables WHERE tablename LIKE 'skill_%'")
        assert absent == "0", absent
        print(f"[{engine}] downgrade R-a OK (no skill_% tables)")
        # Re-upgrade to head.
        alembic(tree, engine, "upgrade", "0044_c_skill_evidence")
        assert applied(engine) == ["0044_c_skill_evidence"]
        present = psql(engine, DB, "-c",
                       "SELECT count(*) FROM pg_tables WHERE tablename IN "
                       "('skill_dictionary_version','skill_id_registry',"
                       "'skill_weights_epoch','skill_approval_record')")
        assert present == "4", present
        print(f"[{engine}] re-upgrade to 0034 OK")
        results["verdict"] = "PASS"
    finally:
        cluster(engine, "stop")
    return results


def main() -> None:
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = assemble()
    for engine in engines:
        res = run_engine(tree, engine)
        (HERE / f"chain_results_pg{engine}.json").write_text(
            json.dumps(res, indent=2))
        print(f"PG{engine}: {res['verdict']}")


if __name__ == "__main__":
    main()
