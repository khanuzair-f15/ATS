"""Gate 6 prep: migration lifecycle verification (Workstream F).

Assembles the integrated migration tree in scratch (copies only;
sibling trees untouched):

  C 0001..0024 (this worktree) -> E 0025_storage_retention
  -> B 0026..0034_lone_reservation_token (0026 relinked 0024->0025)
  -> F f06_mf2 (relinked 0024->0034_lone_reservation_token)
  -> f06_mf4 -> 0041_scheduler_secret -> f06_mf1
  -> C 0043_c_skill_dictionary (R-a) -> C 0044_c_skill_evidence (R-b)

Explicit-revision upgrades only (never bare ``alembic upgrade head``);
0018 is excluded from the assembled tree and asserted never applied.
Per engine: fresh upgrade to 0024, seed data-preservation probe rows,
upgrade to 0034, verify probe hashes, seed skill-side rows, downgrade
R-b, downgrade R-a (object-absence assertions), re-upgrade to 0034,
verify probe hashes again. Disposable databases only.

Usage: venv python run_lifecycle.py [--engine 16|17|both]
Writes lifecycle_results_pg{16,17}.json next to this script.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[2]  # worktree root
Q22 = WT.parents[1]
SCRATCH = Path("/tmp/wsf/lifecycle")  # noqa: S108 - disposable harness scratch
VENV_PY = Q22 / "venv/bin/python"
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
PORTS = {16: 55571, 17: 55572}

CHAIN_C = [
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
]
CHAIN_REST = [
    "0025_storage_retention",
    "0027_limiter", "0028_enrichment", "0029_cluster_canonical_fix",
    "0030_limiter_wal_opt", "0031_staged_ingestion",
    "0032_partitioned_dedup_proto", "0033_staging_bound",
    "0034_lone_reservation_token",
    "0039_f06_mf2_privilege_hardening", "0040_f06_mf4_operational_roles",
    "0041_scheduler_secret", "0042_f06_mf1_publication_policy",
    "0043_c_skill_dictionary", "0044_c_skill_evidence",
]
FILE_FOR = {"0011_live_occurrence_counter": "0011_parent_live_occurrence_counter"}

RESULTS: dict = {"checks": [], "applied": []}


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS["checks"].append({"name": name, "ok": bool(ok), "detail": detail[:300]})
    print(("PASS" if ok else "FAIL"), name, detail[:160])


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
    for rev in CHAIN_C:
        copy(cver / f"{FILE_FOR.get(rev, rev)}.py")
    copy(Q22 / "repo-ji02-storage/migrations/versions/0025_storage_retention.py")
    bver = Q22 / "worktrees/track-b-gate5/migrations/versions"
    copy(bver / "0027_limiter.py", ("0024_s7_coverage", "0025_storage_retention"))
    for rev in ("0028_enrichment", "0029_cluster_canonical_fix",
                "0030_limiter_wal_opt", "0031_staged_ingestion",
                "0032_partitioned_dedup_proto", "0033_staging_bound",
                "0034_lone_reservation_token"):
        copy(bver / f"{rev}.py")
    fver = Q22 / "wt-f06-wse/migrations/versions"
    copy(fver / "0039_f06_mf2_privilege_hardening.py",
         ("0024_s7_coverage", "0034_lone_reservation_token"))
    copy(fver / "0040_f06_mf4_operational_roles.py")
    copy(fver / "0041_scheduler_secret.py")
    copy(fver / "0042_f06_mf1_publication_policy.py")
    copy(cver / "0043_c_skill_dictionary.py")
    copy(cver / "0044_c_skill_evidence.py")
    return tree


def psql(engine: int, db: str, sql: str) -> str:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    env = dict(os.environ, LD_LIBRARY_PATH=str(lib))
    r = subprocess.run(  # noqa: S603 - fixed argv, local disposable clusters
        [str(BIN[16] / "psql"), "-h", "127.0.0.1", "-p", str(PORTS[engine]),
         "-U", "jobindex", "-d", db, "-v", "ON_ERROR_STOP=1", "-Atc", sql],
        capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise SystemExit(f"psql failed: {sql[:80]} :: {r.stderr[-500:]}")
    return r.stdout.strip()


def alembic(tree: Path, engine: int, db: str, *args: str) -> None:
    url = f"postgresql+asyncpg://jobindex@127.0.0.1:{PORTS[engine]}/{db}"
    env = dict(os.environ, JOBINDEX_DATABASE_URL=url,
               PYTHONPATH=f"{WT / 'src'}:{WT}")
    r = subprocess.run([str(VENV_PY), "-m", "alembic", "-c",  # noqa: S603
                        str(tree / "alembic.ini"), *args],
                       capture_output=True, text=True, env=env, cwd=tree)
    if r.returncode != 0:
        print(r.stdout[-2500:])
        print(r.stderr[-2500:])
        raise SystemExit(f"alembic {' '.join(args)} failed on pg{engine}")


def current_rev(engine: int, db: str) -> str:
    return psql(engine, db,
                "SELECT version_num FROM alembic_version ORDER BY 1")


def probe_hash(engine: int, db: str) -> str:
    rows = psql(engine, db,
                "SELECT (SELECT string_agg(id::text||platform_key||tenant_key"
                "||entry_url, ',' ORDER BY id) FROM source"
                " WHERE tenant_key='wsf-probe')"
                "||'|'||(SELECT string_agg(id::text||title||company"
                "||encode(content_hash,'hex'), ',' ORDER BY id) FROM job"
                " WHERE origin_external_id LIKE 'wsf%')"
                "||'|'||(SELECT string_agg(id::text||external_id"
                "||source_url, ',' ORDER BY id) FROM job_occurrence"
                " WHERE external_id LIKE 'wsf%')")
    return hashlib.sha256(rows.encode()).hexdigest()


async def seed_probe(engine: int, db: str) -> None:
    import asyncpg
    c = await asyncpg.connect(host="127.0.0.1", port=PORTS[engine],
                              user="jobindex", database=db)
    try:
        await c.execute(
            "INSERT INTO platform(key,display_name,family,class,wave,"
            "coverage_state) VALUES('wsf-p','wsf-p','ats','C1','w1',"
            "'implemented') ON CONFLICT (key) DO NOTHING")
        sid = uuid.UUID("11111111-1111-4111-8111-111111111111")
        jid = uuid.UUID("22222222-2222-4222-8222-222222222222")
        oid = uuid.UUID("33333333-3333-4333-8333-333333333333")
        await c.execute(
            "INSERT INTO source(id,platform_key,tenant_key,entry_url,"
            "transport_class,connector) VALUES($1,'wsf-p','wsf-probe',"
            "'https://example.invalid/x','api_json','wsf')", sid)
        async with c.transaction():
            await c.execute(
                "INSERT INTO job(id,origin_source_id,origin_external_id,"
                "title,company,company_normalized,content_hash,"
                "description_hash,status,is_canonical) VALUES($1,$2,"
                "'wsf-job-1','Probe Title','Probe Co','probe co',$3,$4,"
                "'open',true)", jid, sid, b"\x01" * 8, b"\x02" * 16)
            await c.execute(
                "INSERT INTO job_occurrence(id,job_id,source_id,"
                "external_id,source_url,apply_urls,title_as_posted,"
                "last_seen_at,is_live) VALUES($1,$2,$3,'wsf-occ-1',"
                "'https://example.invalid/j',$4,'Probe Title',now(),true)",
                oid, jid, sid, ["https://apply.example/x"])
    finally:
        await c.close()


async def seed_skill(engine: int, db: str) -> None:
    import asyncpg
    c = await asyncpg.connect(host="127.0.0.1", port=PORTS[engine],
                              user="jobindex", database=db)
    try:
        sha = "a" * 64
        await c.execute(
            "INSERT INTO skill_dictionary_version(dict_version,status,"
            "normalization_version,build_manifest_sha256,artifact_sha256,"
            "id_registry_sha256,artifact_format_version,skill_count,"
            "alias_count,mapping_count,pending_alias_count,gate_q1_count,"
            "gate_q6_count) VALUES(11,'building',1,$1,$1,$1,1,2,0,0,0,0,0)",
            sha)
        await c.execute(
            "INSERT INTO skill_id_registry(skill_id,introduced_in,"
            "retired_in) VALUES(1,11,NULL),(2,11,NULL)")
    finally:
        await c.close()


def run_engine(tree: Path, engine: int) -> None:
    db = f"wsf_lifecycle{engine}"
    psql(engine, "postgres", f"DROP DATABASE IF EXISTS {db}")
    psql(engine, "postgres", f"CREATE DATABASE {db}")
    RESULTS["engine"] = engine
    RESULTS["database"] = db

    for rev in CHAIN_C:
        alembic(tree, engine, db, "upgrade", rev)
        RESULTS["applied"].append(rev)
    check("upgrade to 0024 explicit-revision", current_rev(engine, db) == "0024_s7_coverage",
          current_rev(engine, db))
    check("0018 never applied", "0018_task_e_eligibility_flag" not in RESULTS["applied"]
          and not (tree / "migrations/versions/0018_task_e_eligibility_flag.py").exists())

    asyncio.run(seed_probe(engine, db))
    h0 = probe_hash(engine, db)
    RESULTS["probe_hash_at_0024"] = h0

    for rev in CHAIN_REST:
        alembic(tree, engine, db, "upgrade", rev)
        RESULTS["applied"].append(rev)
    check("upgrade to 0034", current_rev(engine, db) == "0044_c_skill_evidence",
          current_rev(engine, db))
    h1 = probe_hash(engine, db)
    check("probe rows preserved 0024->0034", h1 == h0, h1[:16])

    asyncio.run(seed_skill(engine, db))
    n = psql(engine, db, "SELECT count(*) FROM skill_id_registry")
    check("skill rows seeded at 0034", n == "2", n)

    alembic(tree, engine, db, "downgrade", "0043_c_skill_dictionary")
    check("downgrade R-b", current_rev(engine, db) == "0043_c_skill_dictionary")
    gone = psql(engine, db,
                "SELECT count(*) FROM information_schema.columns WHERE"
                " (table_name='job' AND column_name='skill_ids')"
                " OR (table_name='job_occurrence'"
                " AND column_name='skill_ids_enc')"
                " OR (table_name='source'"
                " AND column_name='skill_permission_basis')")
    check("R-b columns dropped", gone == "0", gone)
    kept = psql(engine, db, "SELECT count(*) FROM skill_id_registry")
    check("R-a tables survive R-b downgrade", kept == "2", kept)
    check("probe preserved after R-b downgrade", probe_hash(engine, db) == h0)

    alembic(tree, engine, db, "downgrade", "0042_f06_mf1_publication_policy")
    check("downgrade R-a", current_rev(engine, db) == "0042_f06_mf1_publication_policy")
    gone = psql(engine, db,
                "SELECT count(*) FROM information_schema.tables WHERE"
                " table_name LIKE 'skill_%'")
    check("R-a tables dropped", gone == "0", gone)
    check("probe preserved after R-a downgrade", probe_hash(engine, db) == h0)

    alembic(tree, engine, db, "upgrade", "0044_c_skill_evidence")
    check("re-upgrade to 0034", current_rev(engine, db) == "0044_c_skill_evidence")
    check("probe preserved after re-upgrade", probe_hash(engine, db) == h0)
    n = psql(engine, db, "SELECT count(*) FROM skill_id_registry")
    check("skill evidence discarded by downgrade (by design)", n == "0", n)
    RESULTS["probe_hash_final"] = probe_hash(engine, db)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["16", "17", "both"], default="both")
    args = ap.parse_args()
    engines = [16, 17] if args.engine == "both" else [int(args.engine)]
    tree = assemble()
    for e in engines:
        RESULTS["checks"] = []
        RESULTS["applied"] = []
        run_engine(tree, e)
        out = HERE / f"lifecycle_results_pg{e}.json"
        out.write_text(json.dumps(RESULTS, indent=2))
        failed = [c for c in RESULTS["checks"] if not c["ok"]]
        print(f"pg{e}: {len(RESULTS['checks']) - len(failed)}/"
              f"{len(RESULTS['checks'])} checks pass -> {out}")
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()
