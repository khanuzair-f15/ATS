"""Run S11 M24 proofs on disposable PG16 + PG17 clusters.

Per engine: fresh initdb cluster (loopback only), two databases —
``s11m24_base`` (gate3a-s1 schema only; baseline m24_subset.sql
regression) and ``s11m24_s11`` (A's s11/design/s11_schema.sql;
pytest proofs 1-6 + retention a-d). Offline loader proofs run once. Writes
results_pg16.json / results_pg17.json next to this file.

Usage (venv python): run_proofs.py [--engine 16|17|both]
Requires fixtures staged (stage_fixtures.py). Disposable only.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[4]
GATE3A = WORKTREE / "plans/track-c-resume-matching/c7-gate3-entry/gate3a-s1"
SCRATCH = Path.home() / "workspace/jobindex-q22/s11m24-scratch"  # /tmp tmpfs is 512M
PORTS = {16: 55441, 17: 55442}
BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
       17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
MODE = {"token": 0, "ngram": 1, "exact_case_sensitive": 2, "context_required": 3}
REV = {"auto_generated_pending": 0, "single_reviewed": 1, "double_reviewed": 2}
MANIFEST_SHA = "3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e"


def pg_env(engine: int) -> dict:
    # pg17root ships no x86_64 lib dir; its binaries resolve libpq.so.5
    # from the pg16 root (verified via ldd).
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return {**os.environ, "LD_LIBRARY_PATH": str(lib)}


def server_cmd(engine: int, *args: str) -> list[str]:
    # initdb/postgres refuse root; run server-side binaries as postgres.
    lib = Path.home() / "workspace/pg16root/usr/lib/x86_64-linux-gnu"
    return ["runuser", "-u", "postgres", "--", "env", f"LD_LIBRARY_PATH={lib}",
            str(BIN[engine] / args[0]), *args[1:]]


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)  # noqa: S603 - fixed argv, no shell


def psql(engine: int, db: str, *args: str) -> str:
    # PG16 psql client for both engines: pg17 psql needs PG17 libpq
    # symbols absent from this VM; the wire protocol is compatible.
    return run([str(BIN[16] / "psql"), "-h", "127.0.0.1", "-p", str(PORTS[engine]),
                "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1", *args],
               env=pg_env(engine)).stdout


async def baseline_load(engine: int) -> None:
    import asyncpg

    d = json.loads((WORKTREE / "data/skill_dictionary/build/dictionary_v1.json").read_text())
    conn = await asyncpg.connect(
        f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/s11m24_base")
    try:
        await conn.execute(
            "INSERT INTO skill_dictionary_version (dict_version, status,"
            " normalization_version, esco_version, onet_version, build_manifest_sha256)"
            " VALUES (1,'building',$1,$2,$3,$4)",
            d["normalization_version"], d["esco_version"], d["onet_version"], MANIFEST_SHA)
        await conn.copy_records_to_table(
            "skill_dictionary",
            records=[(s["skill_id"], s["introduced_in"], s["retired_in"], None,
                      s["wave_introduced"], s["retired_in"] is not None,
                      s["label"], s["label_normalized"], s["domain"],
                      "out_of_scope" if s["retired_in"] is not None else None)
                     for s in d["skills"]],
            columns=["skill_id", "introduced_in", "retired_in", "merged_into_skill_id",
                     "wave_introduced", "is_retired", "label", "label_normalized",
                     "domain", "retired_reason"])
        await conn.copy_records_to_table(
            "skill_upstream_mapping",
            records=[(m["skill_id"], m["include_in_seed"], m["source"], m["source_version"],
                      m["upstream_concept_id"], m["upstream_label"], m["modification_type"],
                      m["licence"], m["segregation_flag"], m["curation_status"])
                     for m in d["mappings"]],
            columns=["skill_id", "include_in_seed", "source", "source_version",
                     "upstream_concept_id", "upstream_label", "modification_type",
                     "licence", "segregation_flag", "curation_status"])
        await conn.copy_records_to_table(
            "skill_alias",
            records=[(a["skill_id"], d["normalization_version"], 1, None,
                      MODE[a["match_mode"]], REV[a["review_status"]],
                      a["surface_form_normalized"],
                      a["surface_form"] if a["match_mode"] == "exact_case_sensitive" else None,
                      a["context_rule_ref"]) for a in d["aliases"]],
            columns=["skill_id", "normalization_version", "introduced_in", "retired_in",
                     "match_mode", "review_status", "surface_form_normalized",
                     "surface_form_case", "context_rule_ref"])
        visible = [s["skill_id"] for s in d["skills"]
                   if s["introduced_in"] <= 1 and (s["retired_in"] is None or s["retired_in"] > 1)]
        fp = b"\x00" * 32
        await conn.execute(
            "INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,"
            " input_fingerprint, permission_fingerprint, df_vector_hash,"
            " eligible_job_count, trigger_kind, superseded_at, retired_at)"
            " VALUES (1,0,'superseded',$1,$1,$1,0,'sentinel',now(),now())", fp)
        w0 = math.floor(1000 * math.log(30001 / 1)) + 1
        for epoch in range(1, 6):
            status = "current" if epoch == 5 else "superseded"
            await conn.execute(
                "INSERT INTO skill_weights_epoch (dict_version, weights_epoch, status,"
                " input_fingerprint, permission_fingerprint, df_vector_hash,"
                " eligible_job_count, trigger_kind, superseded_at)"
                " VALUES (1,$1,$2,$3,$3,$3,30000,'freshness_refresh',"
                " CASE WHEN $2='superseded' THEN now() END)",
                epoch, status, hashlib.sha256(f"base-{epoch}".encode()).digest())
            await conn.copy_records_to_table(
                "skill_weights",
                records=[(1, epoch, sid, 0, w0) for sid in visible],
                columns=["dict_version", "weights_epoch", "skill_id", "df_count", "weight"])
    finally:
        await conn.close()


def parse_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()  # noqa: S314 - own pytest junit output
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    cases = {}
    for case in suite.iter("testcase"):
        name = case.get("name")
        if case.find("failure") is not None:
            cases[name] = "FAIL"
        elif case.find("error") is not None:
            cases[name] = "ERROR"
        elif case.find("skipped") is not None:
            cases[name] = "SKIP"
        else:
            cases[name] = "PASS"
    return {"tests": cases,
            "passed": sum(1 for v in cases.values() if v == "PASS"),
            "failed": sum(1 for v in cases.values() if v in ("FAIL", "ERROR"))}


def run_pytest(engine: int | None, target: str, junit: Path) -> dict:
    env = {**os.environ, "PYTHONPATH": str(WORKTREE / "src"), "TMPDIR": str(SCRATCH / "pytest-tmp")}
    if engine is not None:
        env["JOBINDEX_DATABASE_URL"] = (
            f"postgresql://postgres@127.0.0.1:{PORTS[engine]}/s11m24_s11")
    proc = subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, "-m", "pytest", target, "-q", f"--junitxml={junit}"],
        cwd=WORKTREE, env=env, capture_output=True, text=True)
    result = parse_junit(junit)
    result["exit_code"] = proc.returncode
    result["tail"] = proc.stdout.strip().splitlines()[-3:]
    return result


def run_engine(engine: int) -> dict:
    data = SCRATCH / f"pg{engine}data"
    sock = SCRATCH / f"pg{engine}sock"
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True)
    sock.mkdir(parents=True, exist_ok=True)
    run(["chown", "-R", "postgres:postgres", str(data), str(sock)])
    shutil.rmtree(SCRATCH / "pytest-tmp", ignore_errors=True)
    (SCRATCH / "pytest-tmp").mkdir(parents=True, exist_ok=True)
    run(server_cmd(engine, "initdb", "-D", str(data), "-U", "postgres",
                   "--locale=C", "-E", "UTF8", "--auth=trust"))
    run(server_cmd(engine, "pg_ctl", "-D", str(data), "-l", str(data / "log"),
                   "-o", f"-p {PORTS[engine]} -k {sock} -c listen_addresses=127.0.0.1",
                   "start"))
    try:
        version = psql(engine, "postgres", "-tAc", "SELECT version()").strip()
        psql(engine, "postgres", "-c", "CREATE DATABASE s11m24_base")
        psql(engine, "s11m24_base", "-f", str(GATE3A / "build_schema.sql"))
        psql(engine, "postgres", "-c", "CREATE DATABASE s11m24_s11")
        schema = WORKTREE / "plans/track-c-resume-matching/c7-gate3-entry/s11/design/s11_schema.sql"
        psql(engine, "s11m24_s11", "-f", str(schema))
        asyncio.run(baseline_load(engine))
        out = psql(engine, "s11m24_base", "-f", str(GATE3A / "m24_subset.sql"))
        summary = [line for line in out.splitlines() if "M24_SUBSET_SUMMARY" in line]
        fails = [line for line in out.splitlines() if "| FAIL" in line or "|FAIL" in line]
        baseline = {"summary_line": summary, "fail_rows": fails}
        s11 = run_pytest(engine, "tests/skills/s11_m24/test_m24_pg.py",
                         SCRATCH / f"junit_pg{engine}.xml")
        return {"engine": engine, "pg_version": version,
                "baseline_m24_subset": baseline, "s11_pg_proofs": s11}
    finally:
        subprocess.run(server_cmd(engine, "pg_ctl", "-D", str(data), "-m", "immediate", "stop"),  # noqa: S603
                       capture_output=True, text=True)


def main() -> int:
    engines = [16, 17]
    if "--engine" in sys.argv:
        engines = [int(sys.argv[sys.argv.index("--engine") + 1])]
    offline = run_pytest(None, "tests/skills/s11_m24/test_artifact_loader.py",
                         SCRATCH / "junit_offline.xml")
    print("offline:", offline["passed"], "passed,", offline["failed"], "failed")
    for engine in engines:
        result = run_engine(engine)
        result["offline_loader_proofs"] = offline
        (HERE / f"results_pg{engine}.json").write_text(json.dumps(result, indent=1) + "\n")
        print(f"pg{engine}:", result["baseline_m24_subset"]["summary_line"],
              "s11:", result["s11_pg_proofs"]["passed"], "passed,",
              result["s11_pg_proofs"]["failed"], "failed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
