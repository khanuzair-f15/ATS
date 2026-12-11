"""Track C M24 residual harness: disposable PG16 :55621 / PG17 :55622
(final-assembly ports, 2026-12-11; originally :55611/:55612).

Assembles the integrated chain (run_chain.assemble extended with B's
0033-0035 head + C provisional 0035, as in gate5-int) plus provisional
0036_c_singleton_self_canonical + 0037_c_epoch_manager (renumbered
from 0036 at final assembly), verifies the 0036+0037
upgrade/downgrade/re-upgrade lifecycle, then runs:
  - the sec battery (tests/skills/security/test_sec_pg.py) — item (4)
    definer re-verification on the merged tree;
  - the m24res PG proofs (tests/skills/m24res/*_pg.py) — items (1),
    (3) kill-switch vectors, (4) derivation extension, (5) snapshot.

Disposable loopback clusters only; synthetic data; synthetic secrets.
Writes m24res_results_pg{16,17}.json next to this file.
Usage: venv python run_m24res.py [--engine 16|17|both]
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
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
import run_chain as rc  # noqa: E402

rc.SCRATCH = Q22 / "m24res-scratch"
rc.PORTS = {16: 55621, 17: 55622}
rc.DB = "m24res"
SCRATCH = rc.SCRATCH
PORTS = rc.PORTS
DB = rc.DB
BIN = rc.BIN
VENV_PY = rc.VENV_PY

B_HEAD = ["0033_lone_reservation_token", "0034_poll_anchor", "0035_reconcile_sweep"]
_base_chain = list(rc.CHAIN)
CHAIN36 = (_base_chain[:_base_chain.index("0032_staging_bound") + 1]
           + B_HEAD
           + _base_chain[_base_chain.index("0032_staging_bound") + 1:]
           + ["0035_c_epoch_suspect_atomicity",
              "0036_c_singleton_self_canonical", "0037_c_epoch_manager"])
_orig_assemble = rc.assemble


def assemble36() -> Path:
    saved = rc.CHAIN
    rc.CHAIN = list(_base_chain)
    try:
        tree = _orig_assemble()
    finally:
        rc.CHAIN = saved
    # B head migrations into the assembled copy (gate5-int pattern).
    bwt = Q22 / "worktrees/track-b-gate5"
    for name in B_HEAD:
        shutil.copy(bwt / "migrations/versions" / f"{name}.py",
                    tree / "migrations/versions" / f"{name}.py")
    mf2 = tree / "migrations/versions/f06_mf2_privilege_hardening.py"
    text = mf2.read_text()
    text = text.replace('down_revision = "0032_staging_bound"',
                        'down_revision = "0035_reconcile_sweep"')
    mf2.write_text(text)
    for name in ("0035_c_epoch_suspect_atomicity.py",
                 "0036_c_singleton_self_canonical.py",
                 "0037_c_epoch_manager.py"):
        shutil.copy(WT / "migrations/versions" / name,
                    tree / "migrations/versions" / name)
    return tree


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
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m",
                                  "immediate", "stop"), capture_output=True)


def alembic(tree: Path, engine: int, *args: str) -> str:
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = f"postgresql+asyncpg://postgres@127.0.0.1:{PORTS[engine]}/{DB}"
    env["PYTHONPATH"] = str(WT / "src")
    r = _run([str(VENV_PY), "-m", "alembic", "-c", str(tree / "alembic.ini"), *args],
             env=env, cwd=str(tree))
    return r.stdout


def pytest_run(engine: int, files: list[str], label: str) -> dict:
    env = dict(os.environ)
    env["JOBINDEX_DATABASE_URL"] = f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/{DB}"
    env["PYTHONPATH"] = str(WT / "src")
    for key in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
                "all_proxy", "ALL_PROXY"):
        env.pop(key, None)
    junit = SCRATCH / f"junit_{label}_pg{engine}.xml"
    r = subprocess.run(
        [str(VENV_PY), "-m", "pytest", *files, "-q", "--no-header",
         "-p", "no:cacheprovider", f"--junitxml={junit}"],
        capture_output=True, text=True, env=env, cwd=str(WT))
    tail = "\n".join((r.stdout + r.stderr).splitlines()[-30:])
    print(f"--- PG{engine} {label} ---\n{tail}")
    import xml.etree.ElementTree as ET

    root = ET.parse(junit).getroot()
    suite = root.find("testsuite") if root.tag == "testsuites" else root
    cases = [
        {"name": case.get("name"),
         "status": ("failed" if case.find("failure") is not None
                    else "error" if case.find("error") is not None
                    else "skipped" if case.find("skipped") is not None else "passed")}
        for case in suite.iter("testcase")
    ]
    return {
        "label": label,
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "cases": cases,
        "pytest_tail": tail,
    }


def run_engine(tree: Path, engine: int) -> dict:
    cluster(engine, "stop")
    cluster(engine, "init")
    try:
        psql(engine, "postgres", "-c", f"CREATE DATABASE {DB}")
        psql(engine, DB, "-c",
             "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
             "CREATE ROLE service_role NOLOGIN; "
             "CREATE ROLE search_reader NOLOGIN; "
             "CREATE ROLE search_limiter NOLOGIN")
        for rev in CHAIN36[:-1]:
            alembic(tree, engine, "upgrade", rev)
        applied = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
        assert "0036_c_singleton_self_canonical" in applied, applied
        # 0036+0037 lifecycle: upgrade both -> downgrade 0035 ->
        # re-upgrade both (final assembly renumber verification).
        alembic(tree, engine, "upgrade", "0037_c_epoch_manager")
        n_fn = psql(engine, DB, "-c",
                    "SELECT count(*) FROM pg_proc WHERE proname IN"
                    " ('skill_live_df','skill_epoch_resolve_suspect',"
                    "'skill_epoch_publish_fresh')")
        assert n_fn == "3", n_fn
        alembic(tree, engine, "downgrade", "0035_c_epoch_suspect_atomicity")
        n_fn = psql(engine, DB, "-c",
                    "SELECT count(*) FROM pg_proc WHERE proname IN"
                    " ('skill_live_df','skill_epoch_resolve_suspect',"
                    "'skill_epoch_publish_fresh')")
        assert n_fn == "0", n_fn
        alembic(tree, engine, "upgrade", "0036_c_singleton_self_canonical")
        alembic(tree, engine, "upgrade", "0037_c_epoch_manager")
        applied = psql(engine, DB, "-c", "SELECT version_num FROM alembic_version")
        assert "0037_c_epoch_manager" in applied, applied
        print(f"[{engine}] 0036+0037 upgrade/downgrade/re-upgrade lifecycle OK")
        version = psql(engine, DB, "-c", "SHOW server_version")
        sec = pytest_run(engine, ["tests/skills/security/test_sec_pg.py"], "sec_battery")
        m24 = pytest_run(engine, [
            "tests/skills/m24res/test_epoch_manager_pg.py",
            "tests/skills/m24res/test_definer_derivation_pg.py",
            "tests/skills/m24res/test_snapshot_concurrency_pg.py",
            "tests/skills/m24res/test_kill_switch_vectors_pg.py",
            "tests/skills/m24res/test_singleton_epoch_base_pg.py",
        ], "m24res")
        result = {
            "engine": engine, "server_version": version, "port": PORTS[engine],
            "chain_head": "0037_c_epoch_manager",
            "lifecycle_0036_0037": "PASS",
            "sec_battery": sec, "m24res": m24,
        }
        (HERE / f"m24res_results_pg{engine}.json").write_text(
            json.dumps(result, indent=2))
        return result
    finally:
        cluster(engine, "stop")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=("16", "17", "both"), default="both")
    args = ap.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    tree = assemble36()
    engines = (16, 17) if args.engine == "both" else (int(args.engine),)
    results = [run_engine(tree, e) for e in engines]
    bad = sum(
        r["sec_battery"]["failures"] + r["sec_battery"]["errors"]
        + r["m24res"]["failures"] + r["m24res"]["errors"] for r in results)
    print(json.dumps(
        [{"engine": r["engine"],
          "sec": f"{r['sec_battery']['tests'] - r['sec_battery']['failures'] - r['sec_battery']['errors']}/{r['sec_battery']['tests']}",
          "m24res": f"{r['m24res']['tests'] - r['m24res']['failures'] - r['m24res']['errors']}/{r['m24res']['tests']}"}
         for r in results], indent=2))
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
