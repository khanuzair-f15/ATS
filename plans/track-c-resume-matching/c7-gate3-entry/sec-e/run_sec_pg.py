"""Workstream E PG harness: disposable clusters (PG16 :55561, PG17 :55562),
assembled chain tree upgraded revision-by-revision to 0035 (with a
0035 downgrade-to-0034 / re-upgrade lifecycle check), then the
security PG battery (tests/skills/security/test_sec_pg.py).

Disposable only; own scratch (gate3a-sec-scratch), isolated from the
Gate 3a chain/reproof scratches. Writes sec_results_pg{16,17}.json.
Usage: venv python run_sec_pg.py [--engine 16|17|both]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gate3a-authoring"))
import run_chain as rc  # noqa: E402

SCRATCH = rc.Q22 / "gate3a-sec-scratch"
PORTS = {16: 55561, 17: 55562}
DB = "sec_e"
BIN = rc.BIN
VENV_PY = rc.VENV_PY
CHAIN = rc.CHAIN


def _run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        raise SystemExit(f"FAILED: {' '.join(map(str, cmd))}")
    return r


def server_cmd(engine: int, *args: str) -> list[str]:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return ["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
            str(BIN[engine] / args[0]), *args[1:]]


def psql(engine: int, db: str, *args: str) -> str:
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    r = _run(["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
              str(BIN[16] / "psql"), "-h", "127.0.0.1", "-p", str(PORTS[engine]),
              "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", "-At", *args])
    return r.stdout.strip()


def cluster(engine: int, action: str) -> None:
    data = SCRATCH / f"pg{engine}"
    if action == "init":
        shutil.rmtree(data, ignore_errors=True)
        data.mkdir(parents=True)
        _run(["chown", "-R", "postgres:postgres", str(SCRATCH)])
        _run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                        "--auth=trust", "-E", "UTF8"))
        _run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l", str(data / "log"),
                        "-o", f"-p {PORTS[engine]} -h 127.0.0.1 -k /tmp", "start"))
    elif action == "stop":
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m", "immediate", "stop"),
                       capture_output=True)


def ensure_tree() -> Path:
    tree = SCRATCH / "tree"
    src = rc.SCRATCH / "tree"
    if tree.exists():
        shutil.rmtree(tree)
    shutil.copytree(src, tree)
    for name in ("0043_c_skill_dictionary.py", "0044_c_skill_evidence.py",
                 "0045_c_epoch_suspect_atomicity.py"):
        shutil.copy(rc.WT / "migrations/versions" / name, tree / "migrations/versions" / name)
    ini = (tree / "alembic.ini").read_text()
    ini = ini.replace(f"script_location = {src / 'migrations'}",
                      f"script_location = {tree / 'migrations'}")
    (tree / "alembic.ini").write_text(ini)
    return tree


def alembic(tree: Path, engine: int, *args: str) -> str:
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = f"postgresql+asyncpg://postgres@127.0.0.1:{PORTS[engine]}/{DB}"
    env["PYTHONPATH"] = str(rc.WT / "src")
    r = _run([str(VENV_PY), "-m", "alembic", "-c", str(tree / "alembic.ini"), *args],
             env=env, cwd=str(tree))
    return r.stdout


def run_engine(tree: Path, engine: int) -> dict:
    cluster(engine, "stop")
    cluster(engine, "init")
    try:
        psql(engine, "postgres", "-c", f"CREATE DATABASE {DB}")
        # Supabase-shaped role set (mirrors run_chain: B 0027 revokes
        # from anon/authenticated/... unguarded).
        psql(engine, DB, "-c",
             "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
             "CREATE ROLE service_role NOLOGIN; "
             "CREATE ROLE search_reader NOLOGIN; "
             "CREATE ROLE search_limiter NOLOGIN")
        for rev in CHAIN:
            alembic(tree, engine, "upgrade", rev)
        applied = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
        assert "0044_c_skill_evidence" in applied, applied
        # 0035 lifecycle: upgrade -> downgrade to 0034 (0035 objects
        # gone, 0034 bodies restored) -> re-upgrade to 0035.
        alembic(tree, engine, "upgrade", "0045_c_epoch_suspect_atomicity")
        applied = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
        assert "0045_c_epoch_suspect_atomicity" in applied, applied
        n_suspect = psql(engine, DB, "-c",
                         "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%epoch_suspect%'")
        assert n_suspect == "5", n_suspect
        alembic(tree, engine, "downgrade", "0044_c_skill_evidence")
        applied = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
        assert "0044_c_skill_evidence" in applied, applied
        n_suspect = psql(engine, DB, "-c",
                         "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%epoch_suspect%'")
        assert n_suspect == "0", n_suspect
        n_derive = psql(engine, DB, "-c",
                        "SELECT count(*) FROM pg_proc WHERE proname='skill_derive_eligible_union'")
        assert n_derive == "0", n_derive
        alembic(tree, engine, "upgrade", "0045_c_epoch_suspect_atomicity")
        applied = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
        assert "0045_c_epoch_suspect_atomicity" in applied, applied
        print(f"[{engine}] 0035 upgrade/downgrade/re-upgrade lifecycle OK")
        version = psql(engine, DB, "-c", "SHOW server_version")
        env = dict(os.environ)
        env["JOBINDEX_DATABASE_URL"] = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB}"
        env["PYTHONPATH"] = str(rc.WT / "src")
        junit = SCRATCH / f"junit_pg{engine}.xml"
        r = subprocess.run(
            [str(VENV_PY), "-m", "pytest", "tests/skills/security/test_sec_pg.py",
             "-q", "--no-header", "-p", "no:cacheprovider", f"--junitxml={junit}"],
            capture_output=True, text=True, env=env, cwd=str(rc.WT))
        tail = "\n".join((r.stdout + r.stderr).splitlines()[-25:])
        print(f"--- PG{engine} ({version}) ---\n{tail}")
        import xml.etree.ElementTree as ET

        root = ET.parse(junit).getroot()
        suite = root.find("testsuite") if root.tag == "testsuites" else root
        result = {
            "engine": engine,
            "server_version": version,
            "port": PORTS[engine],
            "tests": int(suite.get("tests", 0)),
            "failures": int(suite.get("failures", 0)),
            "errors": int(suite.get("errors", 0)),
            "skipped": int(suite.get("skipped", 0)),
            "pytest_tail": tail,
        }
        (HERE / f"sec_results_pg{engine}.json").write_text(json.dumps(result, indent=2))
        return result
    finally:
        cluster(engine, "stop")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=("16", "17", "both"), default="both")
    args = ap.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = ensure_tree()
    engines = (16, 17) if args.engine == "both" else (int(args.engine),)
    results = [run_engine(tree, e) for e in engines]
    bad = sum(r["failures"] + r["errors"] for r in results)
    print(json.dumps(results, indent=2))
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
