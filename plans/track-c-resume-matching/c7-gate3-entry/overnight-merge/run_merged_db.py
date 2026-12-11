"""Track C DB verification (disposable PG16 :55621 / PG17 :55622).

Final-assembly re-run (2026-12-11) of the overnight-merge DB
verification on the merged tree, integrated into the candidate
as INT-04 (JI-PROMPT-2026-12-11-02): assembled integrated chain
(run_chain.assemble) extended with
0045_c_epoch_suspect_atomicity + 0046_retry_after_quarantine
+ 0047_worker_grant_completion + 0048_c_singleton_self_canonical
+ 0049_c_epoch_manager; fresh DB per segment:
  A canonical db suite (-m db minus Gate 4 harness files and the sec
    PG battery, whose harness schemas are incompatible with a shared
    migrated DB) on merged_db
  B Gate 4 DB suite (test_match_api_db + test_quota_pg) on gate4_db
    (harness mirror schema, labelled)
  C sec PG battery (test_sec_pg) on sec_db (migrated chain to 0047)
  D m24res PG proofs (tests/skills/m24res/*_pg.py) on m24res_db —
    isolated fresh DB: the m24res proofs and the s11_m24 retention
    proofs mutually pollute shared dict-11 epoch state when run in
    one DB (final-assembly finding, 2026-12-11: segment A with
    m24res collected = 15 failures across both suites; each suite
    passes on its own fresh DB). Same isolation principle as
    segments B/C; no test dropped.
0045->0049 upgrade/downgrade-to-0044/re-upgrade lifecycle
asserted per migrated DB (epoch-suspect triggers + epoch-manager
functions counted at each stage). Disposable only; hosted never touched.
Usage: venv python run_merged_db.py [--engine 16|17|both] [--segment A|B|C|all]
Writes merged_db_results_pg{16,17}.json next to this file.
"""
from __future__ import annotations
import argparse, json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
import run_chain as rc  # noqa: E402

rc.SCRATCH = Q22 / "overnight-merge-scratch"
rc.PORTS = {16: 55581, 17: 55582}
CHAIN37 = rc.CHAIN + ["0045_c_epoch_suspect_atomicity",
                      "0046_retry_after_quarantine",
                      "0047_worker_grant_completion",
                      "0048_c_singleton_self_canonical",
                      "0049_c_epoch_manager"]
GRANTS = """
ALTER ROLE search_reader LOGIN PASSWORD 'search_reader';
ALTER ROLE search_limiter LOGIN PASSWORD 'search_limiter';
REVOKE ALL ON SCHEMA public FROM search_reader;
GRANT USAGE ON SCHEMA public TO search_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM search_reader;
GRANT SELECT (key, display_name) ON platform TO search_reader;
GRANT SELECT (id, platform_key, tenant_key, display_name, entry_url) ON source TO search_reader;
GRANT USAGE ON SCHEMA public TO search_limiter;
GRANT SELECT, INSERT, UPDATE, DELETE ON search_rate_limit_bucket TO search_limiter;
GRANT SELECT (id, title, company, company_normalized, city_raw, region_raw, country_code, location_raw, remote_status, employment_type, salary_min, salary_max, salary_currency, salary_period, salary_is_estimated, posted_at, first_seen_at, sort_at, origin_source_id, cluster_id, is_canonical, status, search_tsv_approved) ON job TO search_reader;
GRANT SELECT (id, job_id, source_id, source_url, apply_urls, title_as_posted, location_as_posted, first_seen_at, last_seen_at, is_live) ON job_occurrence TO search_reader;
ALTER ROLE search_reader SET statement_timeout = '10s';
ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s';
"""

def run(cmd, env=None, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd)
    return r

def must(cmd, env=None, cwd=None):
    r = run(cmd, env=env, cwd=cwd)
    if r.returncode != 0:
        print(r.stdout[-4000:]); print(r.stderr[-4000:])
        raise SystemExit(f"FAILED: {' '.join(map(str,cmd))}")
    return r

def psql(engine, db, sql):
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    r = must(["runuser","-u","postgres","--","env",f"LD_LIBRARY_PATH={lib}",
              str(rc.BIN[16]/"psql"),"-h","127.0.0.1","-p",str(rc.PORTS[engine]),
              "-U","postgres","-d",db,"-v","ON_ERROR_STOP=1","-At","-c",sql])
    return r.stdout.strip()

def alembic(tree, engine, db, *args):
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = f"postgresql+asyncpg://postgres@127.0.0.1:{rc.PORTS[engine]}/{db}"
    env["PYTHONPATH"] = str(WT/"src")
    must([str(rc.VENV_PY),"-m","alembic","-c",str(tree/"alembic.ini"),*args], env=env, cwd=str(tree))

def build_migrated(engine, db, tree, grants=True):
    psql(engine,"postgres",f"CREATE DATABASE {db}")
    # Roles are cluster-global: create idempotently (segment C reuses
    # the cluster segment A already provisioned).
    psql(engine,db,"DO $$ BEGIN "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='search_reader') THEN CREATE ROLE search_reader NOLOGIN; END IF; "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='search_limiter') THEN CREATE ROLE search_limiter NOLOGIN; END IF; "
        "END $$")
    psql(engine,"postgres",f"ALTER DATABASE {db} SET jit = off")
    for rev in CHAIN37:
        alembic(tree,engine,db,"upgrade",rev)
    applied = psql(engine,db,"SELECT version_num FROM alembic_version")
    assert "0049_c_epoch_manager" in applied, applied
    n = psql(engine,db,"SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%epoch_suspect%'")
    assert n == "5", n
    nfn = psql(engine,db,"SELECT count(*) FROM pg_proc WHERE proname IN ('skill_live_df','skill_epoch_resolve_suspect','skill_epoch_publish_fresh')")
    assert nfn == "3", nfn
    alembic(tree,engine,db,"downgrade","0044_c_skill_evidence")
    n = psql(engine,db,"SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%epoch_suspect%'")
    assert n == "0", n
    nfn = psql(engine,db,"SELECT count(*) FROM pg_proc WHERE proname IN ('skill_live_df','skill_epoch_resolve_suspect','skill_epoch_publish_fresh')")
    assert nfn == "0", nfn
    for rev in ("0045_c_epoch_suspect_atomicity",
                "0046_retry_after_quarantine",
                "0047_worker_grant_completion",
                "0048_c_singleton_self_canonical",
                "0049_c_epoch_manager"):
        alembic(tree,engine,db,"upgrade",rev)
    applied = psql(engine,db,"SELECT version_num FROM alembic_version")
    assert "0049_c_epoch_manager" in applied, applied
    if grants:
        psql(engine,db,GRANTS)
    print(f"[{engine}] {db} migrated to 0049, lifecycle OK")

def pytest_run(engine, db, args, label):
    env = dict(os.environ)
    for k in list(env):
        if k.lower() in ("http_proxy","https_proxy","all_proxy"): del env[k]
    env["NO_PROXY"]="127.0.0.1,localhost"
    env["PYTHONPATH"]=str(WT/"src")
    env["JOBINDEX_DATABASE_URL"]=f"postgresql+asyncpg://postgres@127.0.0.1:{rc.PORTS[engine]}/{db}"
    env["JOBINDEX_SEARCH_DATABASE_URL"]=f"postgresql+asyncpg://search_reader:search_reader@127.0.0.1:{rc.PORTS[engine]}/{db}"
    env["JOBINDEX_SEARCH_CURSOR_SECRET"]="merged-verify-cursor-secret-0123456789"
    r = run([str(rc.VENV_PY),"-m","pytest",*args,"-q","-p","no:cacheprovider"], env=env, cwd=str(WT))
    tail = (r.stdout + r.stderr)[-6000:]
    print(tail)
    m = re.search(r"(\d+) passed(?:, (\d+) failed)?(?:, (\d+) skipped)?(?:, (\d+) deselected)?", tail)
    summary = m.group(0) if m else "NO SUMMARY"
    print(f"[{engine}] {label}: {summary} (exit {r.returncode})")
    return {"label":label,"db":db,"summary":summary,"exit":r.returncode,"tail":tail[-2000:]}

EXTRA_A: list[str] = []

def run_engine(engine, segments):
    tree = rc.assemble()
    for _mig in ("0045_c_epoch_suspect_atomicity.py",
                 "0046_retry_after_quarantine.py",
                 "0047_worker_grant_completion.py",
                 "0048_c_singleton_self_canonical.py",
                 "0049_c_epoch_manager.py"):
        shutil.copy(WT/"migrations/versions"/_mig, tree/"migrations/versions"/_mig)
    rc.cluster(engine,"stop"); rc.cluster(engine,"init")
    out = {"engine":engine,"port":rc.PORTS[engine],"segments":{}}
    try:
        if "A" in segments:
            build_migrated(engine,"merged_db",tree)
            out["segments"]["A"] = pytest_run(engine,"merged_db",
                EXTRA_A or ["-m","db","--ignore=tests/skills/matching/test_match_api_db.py",
                 "--ignore=tests/skills/matching/test_quota_pg.py",
                 "--ignore=tests/skills/security/test_sec_pg.py",
                 "--ignore=tests/skills/m24res"],"canonical db suite")
        if "B" in segments:
            psql(engine,"postgres","CREATE DATABASE gate4_db")
            psql(engine,"postgres","ALTER DATABASE gate4_db SET jit = off")
            out["segments"]["B"] = pytest_run(engine,"gate4_db",
                ["tests/skills/matching/test_match_api_db.py","tests/skills/matching/test_quota_pg.py"],"gate4 db suite")
        if "C" in segments:
            build_migrated(engine,"sec_db",tree,grants=False)
            out["segments"]["C"] = pytest_run(engine,"sec_db",
                ["tests/skills/security/test_sec_pg.py"],"sec pg battery")
        if "D" in segments:
            build_migrated(engine,"m24res_db",tree,grants=False)
            out["segments"]["D"] = pytest_run(engine,"m24res_db",
                ["tests/skills/m24res/test_epoch_manager_pg.py",
                 "tests/skills/m24res/test_definer_derivation_pg.py",
                 "tests/skills/m24res/test_snapshot_concurrency_pg.py",
                 "tests/skills/m24res/test_kill_switch_vectors_pg.py",
                 "tests/skills/m24res/test_singleton_epoch_base_pg.py"],
                "m24res pg proofs")
    finally:
        # Persist whatever segments completed, even on failure.
        (HERE/f"merged_db_results_pg{engine}.json").write_text(json.dumps(out,indent=2))
        rc.cluster(engine,"stop")
    (HERE/f"merged_db_results_pg{engine}.json").write_text(json.dumps(out,indent=2))
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--engine",default="both"); ap.add_argument("--segment",default="all")
    ap.add_argument("--only-a",default="",help="comma-separated pytest args replacing segment A selection (diagnostics)")
    a = ap.parse_args()
    if a.only_a: EXTRA_A.extend(a.only_a.split(","))
    engines = [16,17] if a.engine=="both" else [int(a.engine)]
    segments = ["A","B","C","D"] if a.segment=="all" else [a.segment]
    for e in engines: run_engine(e,segments)

if __name__=="__main__": main()
