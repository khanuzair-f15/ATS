"""INT-04 DB-suite run on the merged tree (INT-04 merge re-run).

Disposable PG16 :55731 / PG17 :55732. Per engine: fresh cluster,
explicit alembic upgrade to 0049_c_epoch_manager, then pytest DB
suites against that database (serialized segments, fresh DB per
segment where suites pollute shared epoch state — m24res isolated
per the final-assembly finding).

Segments:
 A canonical skills/db PG suites (s11_m24, singleton,
   index parity, b63 head)
 A2 sec PG battery (isolated fresh DB)
 B m24res PG proofs (isolated fresh DB)
 C gate4 match API DB suite (harness mirror schema)
 D privilege hardening suite at 0049 (isolated fresh DB)
 E B77 Retry-After quarantine suite at 0049 (isolated fresh DB)
 F INT-06b adversarial probe spot-check at 0049 (LOGIN roles)

Usage: venv python run_int04_dbtests.py [--engine 16|17|both]
Writes dbtests_results_pg{16,17}.json next to this file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WT = HERE.parents[2]
Q22 = WT.parents[1]
ENTRY = WT / "plans/track-c-resume-matching/c7-gate3-entry"
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
sys.path.insert(0, str(WT / "src"))

import run_chain as rc  # noqa: E402

rc.WT = WT
rc.BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
          17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
rc.SCRATCH = Q22 / "int04merge-scratch/dbtests"
rc.PORTS = {16: 55731, 17: 55732}
ROLES = (
    "DO $$ BEGIN "
    "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; "
    "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF; "
    "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF; "
    "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_reader') THEN CREATE ROLE search_reader NOLOGIN; END IF; "
    "IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='search_limiter') THEN CREATE ROLE search_limiter NOLOGIN; END IF; "
    "END $$"
)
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


def build(engine: int, db: str, grants: bool = True) -> None:
    rc.DB = db
    rc.psql(engine, "postgres", "-c", f"CREATE DATABASE {db}")
    rc.psql(engine, db, "-c", ROLES)
    rc.psql(engine, "postgres", "-c", f"ALTER DATABASE {db} SET jit = off")
    rc.alembic(WT, engine, "upgrade", "0049_c_epoch_manager")
    assert rc.applied(engine) == ["0049_c_epoch_manager"], rc.applied(engine)
    if grants:
        rc.psql(engine, db, "-c", GRANTS)
    print(f"[{engine}] {db} at 0049", flush=True)


def pytest_run(engine: int, db: str, args: list[str], label: str) -> dict:
    env = dict(os.environ)
    for k in list(env):
        if k.lower() in ("http_proxy", "https_proxy", "all_proxy"):
            del env[k]
    env["NO_PROXY"] = "127.0.0.1,localhost"
    # /tmp is a 512M tmpfs shared with sibling workers; pytest tmp
    # (S11 dictionary bundles) must live on disk.
    tmpdir = Q22 / "int04merge-scratch/pytest-tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(tmpdir)
    env["PYTHONPATH"] = str(WT / "src")
    env["JOBINDEX_DATABASE_URL"] = (
        f"postgresql+asyncpg://postgres@127.0.0.1:{rc.PORTS[engine]}/{db}")
    env["JOBINDEX_SEARCH_DATABASE_URL"] = (
        f"postgresql+asyncpg://search_reader:search_reader@127.0.0.1:"
        f"{rc.PORTS[engine]}/{db}")
    env["JOBINDEX_SEARCH_CURSOR_SECRET"] = "int04-verify-cursor-secret-0123456789"
    r = subprocess.run(
        [str(rc.VENV_PY), "-m", "pytest", *args, "-q", "-p", "no:cacheprovider"],
        capture_output=True, text=True, env=env, cwd=str(WT))
    tail = (r.stdout + r.stderr)[-8000:]
    print(tail[-3000:], flush=True)
    m = re.search(r"(\d+) passed(?:, (\d+) failed)?(?:, (\d+) skipped)?"
                  r"(?:, (\d+) deselected)?", tail)
    summary = m.group(0) if m else "NO SUMMARY"
    print(f"[{engine}] {label}: {summary} (exit {r.returncode})", flush=True)
    return {"label": label, "db": db, "summary": summary,
            "exit": r.returncode, "tail": tail[-3000:]}


PROBE_LOGIN_SETUP = """
ALTER ROLE anon LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE authenticated LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE service_role LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE search_reader LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE search_limiter LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE jobindex_worker LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE jobindex_readiness LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE jobindex_scheduler LOGIN PASSWORD 'intf-test-pw';
ALTER ROLE skill_worker LOGIN PASSWORD 'intf-test-pw';
-- publication_policy_owner stays NOLOGIN: the probe expects its
-- LOGIN to be denied (28000), matching the INT-06b setup.
ALTER ROLE search_reader SET statement_timeout = '10s';
ALTER ROLE search_reader SET idle_in_transaction_session_timeout = '60s';
"""


def probe_run(engine: int, db: str) -> dict:
    """INT-06b adversarial probe spot-check against the 0049 DB."""
    rc.psql(engine, db, "-c", PROBE_LOGIN_SETUP)
    out_json = HERE / f"probe_results_pg{engine}.json"
    env = dict(os.environ)
    for k in list(env):
        if k.lower() in ("http_proxy", "https_proxy", "all_proxy"):
            del env[k]
    env["NO_PROXY"] = "127.0.0.1,localhost"
    r = subprocess.run(
        [str(rc.VENV_PY), str(WT / "docs/track-f-security/int06b_probe.py"),
         str(rc.PORTS[engine]), db, f"pg{engine}-0049", str(out_json)],
        capture_output=True, text=True, env=env, cwd=str(WT))
    tail = (r.stdout + r.stderr)[-8000:]
    print(tail[-3000:], flush=True)
    ok = fail = 0
    if out_json.exists():
        data = json.loads(out_json.read_text())
        results = data.get("probes", data if isinstance(data, list) else [])
        ok = sum(1 for x in results if x.get("ok"))
        fail = sum(1 for x in results if not x.get("ok"))
    print(f"[{engine}] F probe: {ok} ok / {fail} fail (exit {r.returncode})", flush=True)
    return {"label": "F int06b probe at 0049", "db": db,
            "summary": f"{ok} ok / {fail} fail", "exit": r.returncode,
            "tail": tail[-3000:]}


def run_engine(engine: int, segments: str = "A,A2,B,C,D,E,F") -> dict:
    want = set(segments.split(","))
    out: dict = {"engine": engine, "port": rc.PORTS[engine],
                 "head_revision": "0049_c_epoch_manager",
                 "loadavg_start": os.getloadavg(), "segments": {}}
    rc.cluster(engine, "init")
    try:
        if "A" in want:
            build(engine, "int04_a")
            out["segments"]["A"] = pytest_run(engine, "int04_a", [
                "tests/skills/s11_m24/test_m24_pg.py",
                "tests/skills/test_singleton_self_canonical.py",
                "tests/db/test_index_parity_db.py",
                "tests/db/test_migration_b63_db.py",
            ], "A canonical PG suites")
        if "A2" in want:
            # sec_pg seeds its own active dictionary; s11_m24 leaves one
            # active in a shared DB (uq one_active) — isolated fresh DB.
            # grants=False: the search GRANTS block revokes ALL TABLES
            # from search_reader, stripping migration grants on the
            # skill views/tables (run_merged_db C/D use grants=False).
            build(engine, "int04_a2", grants=False)
            out["segments"]["A2"] = pytest_run(engine, "int04_a2", [
                "tests/skills/security/test_sec_pg.py",
            ], "A2 sec PG battery")
        if "B" in want:
            build(engine, "int04_b", grants=False)
            out["segments"]["B"] = pytest_run(engine, "int04_b", [
                "tests/skills/m24res",
            ], "B m24res PG proofs")
        if "C" in want:
            build(engine, "int04_c")
            out["segments"]["C"] = pytest_run(engine, "int04_c", [
                "tests/skills/matching/test_match_api_db.py",
                "tests/skills/matching/test_quota_pg.py",
            ], "C gate4 match API DB")
        if "D" in want:
            build(engine, "int04_d", grants=False)
            out["segments"]["D"] = pytest_run(engine, "int04_d", [
                "tests/db/test_privilege_hardening.py",
            ], "D privilege hardening at 0049")
        if "E" in want:
            build(engine, "int04_e", grants=False)
            out["segments"]["E"] = pytest_run(engine, "int04_e", [
                "tests/db/test_retry_after_quarantine_db.py",
            ], "E B77 quarantine at 0049")
        if "F" in want:
            build(engine, "int04_f", grants=False)
            out["segments"]["F"] = probe_run(engine, "int04_f")
    finally:
        rc.cluster(engine, "stop")
    out["loadavg_end"] = os.getloadavg()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="both")
    ap.add_argument("--segments", default="A,A2,B,C,D,E,F")
    args = ap.parse_args()
    engines = [16, 17] if args.engine == "both" else [int(args.engine)]
    for engine in engines:
        res = run_engine(engine, args.segments)
        out = HERE / f"dbtests_results_pg{engine}.json"
        out.write_text(json.dumps(res, indent=2, default=str))
        print(f"[{engine}] -> {out}", flush=True)


if __name__ == "__main__":
    main()
