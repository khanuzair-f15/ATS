"""INT-04 DEP-E-I7 seam re-proof on the merged candidate tree.

Basis: int-merge-c worktree migrations directly (explicit revisions,
0001..0049_c_epoch_manager; B77 0046_retry_after_quarantine and F
0047_worker_grant_completion are in this tree, C singleton/epoch
manager renumbered to 0048/0049 — INT-04 merge re-run).
Disposable PG16 :55731 / PG17 :55732, scratch ~/workspace/jobindex-q22/int04merge-scratch/seam (/tmp tmpfs is 512M).

Two parts per engine:
 1. Migration lifecycle: fresh chain to 0049, downgrade
    0049->0047_worker_grant_completion->re-upgrade 0049, then
    downgrade to 0044 and re-upgrade to 0049; epoch-suspect trigger
    count + epoch-manager function/view counts asserted at each stage.
 2. X1-X14 seam + Gate 3c duties on the real persist path, reusing
    plans/.../candidate-prep/run_gate3c_candidate.py run_engine with
    run_chain pointed at this tree (assemble = this tree, CHAIN =
    merged chain to 0049).

Usage: venv python run_int04_seam.py [--engine 16|17|both]
Writes seam_results_pg{16,17}.json next to this file.
Dictionary activation inside the harness is a disposable-cluster
synthetic; production dictionary v1 remains DO NOT ACTIVATE.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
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
# /home/hatch is 2770 on this VM image: the postgres user cannot
# traverse to ~/workspace/pg16root. Use the system PG16 binaries and
# the /tmp PG17 binaries (same versions the sibling INT clusters use).
rc.BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
          17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
rc.SCRATCH = Q22 / "int04merge-scratch/seam"
rc.PORTS = {16: 55731, 17: 55732}
rc.DB = "int04_seam"
CHAIN49 = [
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
    "0025_storage_retention", "0026_fetch_run_deferred_overflow",
    "0027_limiter", "0028_enrichment", "0029_cluster_canonical_fix",
    "0030_limiter_wal_opt", "0031_staged_ingestion",
    "0032_partitioned_dedup_proto", "0033_staging_bound",
    "0034_lone_reservation_token", "0035_poll_anchor",
    "0036_reconcile_sweep", "0037_change_event_index_diet",
    "0038_wave1a_coverage", "0039_f06_mf2_privilege_hardening",
    "0040_f06_mf4_operational_roles", "0041_scheduler_secret",
    "0042_f06_mf1_publication_policy", "0043_c_skill_dictionary",
    "0044_c_skill_evidence", "0045_c_epoch_suspect_atomicity",
    "0046_retry_after_quarantine", "0047_worker_grant_completion",
    "0048_c_singleton_self_canonical", "0049_c_epoch_manager",
]
rc.CHAIN = list(CHAIN49)
rc.assemble = lambda: WT  # noqa: E731 - candidate tree is the tree

ROLES = (
    "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; "
    "CREATE ROLE service_role NOLOGIN; CREATE ROLE search_reader NOLOGIN; "
    "CREATE ROLE search_limiter NOLOGIN"
)
EPOCH_FNS = ("'skill_live_df','skill_epoch_resolve_suspect',"
             "'skill_epoch_publish_fresh'")


def lifecycle(engine: int) -> dict:
    out: dict = {"engine": engine, "stages": []}
    rc.cluster(engine, "init")
    try:
        rc.psql(engine, "postgres", "-c", "CREATE DATABASE int04_lifecycle")
        rc.DB = "int04_lifecycle"
        rc.psql(engine, rc.DB, "-c", ROLES)
        rc.alembic(WT, engine, "upgrade", "0045_c_epoch_suspect_atomicity")
        n_trig = rc.psql(engine, rc.DB, "-c",
                         "SELECT count(*) FROM pg_trigger "
                         "WHERE tgname LIKE '%epoch_suspect%'")
        out["stages"].append({"at": "0045", "applied": rc.applied(engine),
                              "epoch_suspect_triggers": n_trig})
        assert rc.applied(engine) == ["0045_c_epoch_suspect_atomicity"]
        assert n_trig == "5", n_trig
        rc.alembic(WT, engine, "upgrade", "0049_c_epoch_manager")
        n_fn = rc.psql(engine, rc.DB, "-c",
                       f"SELECT count(*) FROM pg_proc WHERE proname IN ({EPOCH_FNS})")
        n_view = rc.psql(engine, rc.DB, "-c",
                         "SELECT count(*) FROM pg_views "
                         "WHERE viewname='match_candidate_job'")
        out["stages"].append({"at": "0049", "applied": rc.applied(engine),
                              "epoch_manager_fns": n_fn,
                              "match_candidate_job_view": n_view})
        assert rc.applied(engine) == ["0049_c_epoch_manager"]
        assert n_fn == "3" and n_view == "1", (n_fn, n_view)
        # INT-04 merge requirement: downgrade 0049->0047 (worker grant
        # completion) and re-upgrade; C objects absent at 0047 while
        # the 0045 suspect triggers and B77/F posture remain.
        rc.alembic(WT, engine, "downgrade", "0047_worker_grant_completion")
        n_trig = rc.psql(engine, rc.DB, "-c",
                         "SELECT count(*) FROM pg_trigger "
                         "WHERE tgname LIKE '%epoch_suspect%'")
        n_fn = rc.psql(engine, rc.DB, "-c",
                       f"SELECT count(*) FROM pg_proc WHERE proname IN ({EPOCH_FNS})")
        n_view = rc.psql(engine, rc.DB, "-c",
                         "SELECT count(*) FROM pg_views "
                         "WHERE viewname='match_candidate_job'")
        out["stages"].append({"at": "0047-after-downgrade",
                              "applied": rc.applied(engine),
                              "epoch_suspect_triggers": n_trig,
                              "epoch_manager_fns": n_fn,
                              "match_candidate_job_view": n_view})
        assert rc.applied(engine) == ["0047_worker_grant_completion"]
        assert n_trig == "5" and n_fn == "0" and n_view == "0", (n_trig, n_fn, n_view)
        rc.alembic(WT, engine, "upgrade", "0049_c_epoch_manager")
        out["stages"].append({"at": "0049-reupgrade-from-0047",
                              "applied": rc.applied(engine)})
        assert rc.applied(engine) == ["0049_c_epoch_manager"]
        rc.alembic(WT, engine, "downgrade", "0044_c_skill_evidence")
        n_trig = rc.psql(engine, rc.DB, "-c",
                         "SELECT count(*) FROM pg_trigger "
                         "WHERE tgname LIKE '%epoch_suspect%'")
        n_fn = rc.psql(engine, rc.DB, "-c",
                       f"SELECT count(*) FROM pg_proc WHERE proname IN ({EPOCH_FNS})")
        out["stages"].append({"at": "0044-after-downgrade",
                              "applied": rc.applied(engine),
                              "epoch_suspect_triggers": n_trig,
                              "epoch_manager_fns": n_fn})
        assert rc.applied(engine) == ["0044_c_skill_evidence"]
        assert n_trig == "0" and n_fn == "0", (n_trig, n_fn)
        rc.alembic(WT, engine, "upgrade", "0049_c_epoch_manager")
        out["stages"].append({"at": "0049-reupgrade",
                              "applied": rc.applied(engine)})
        assert rc.applied(engine) == ["0049_c_epoch_manager"]
        out["verdict"] = "PASS"
    finally:
        rc.cluster(engine, "stop")
    return out


def seam(engine: int) -> dict:
    sys.path.insert(0, str(ENTRY / "candidate-prep"))
    import run_gate3c_candidate as g

    # Re-point the candidate harness at this tree/ports/chain. The
    # harness module mutates run_chain at import (candprep scratch,
    # repo-integration-candidate WT), so set every field explicitly.
    g.rc.WT = WT
    g.rc.BIN = {16: Path.home() / "workspace/pg16root/usr/lib/postgresql/16/bin",
                17: Path.home() / "workspace/pg17root/usr/lib/postgresql/17/bin"}
    g.rc.SCRATCH = Q22 / "int04merge-scratch/seam"
    g.rc.PORTS = {16: 55731, 17: 55732}
    g.rc.DB = "int04_seam"
    g.rc.CHAIN = list(CHAIN49)
    g.rc.assemble = lambda: WT  # noqa: E731
    g.CHECKS.clear()
    try:
        result = asyncio.run(g.run_engine(engine))
    finally:
        rc.cluster(engine, "stop")
    checks = result.get("checks", g.CHECKS)
    passed = sum(1 for c in checks if c.get("pass"))
    return {"engine": engine, "passed": passed, "total": len(checks),
            "checks": checks,
            "failed": [c for c in checks if not c.get("pass")]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="both")
    args = ap.parse_args()
    engines = [16, 17] if args.engine == "both" else [int(args.engine)]
    for engine in engines:
        res = {"engine": engine, "loadavg_start": os.getloadavg(),
               "head_revision": "0049_c_epoch_manager",
               "b77_0046_in_tree": True}
        res["lifecycle"] = lifecycle(engine)
        print(f"[{engine}] lifecycle PASS", flush=True)
        res["seam"] = seam(engine)
        print(f"[{engine}] seam {res['seam']['passed']}/{res['seam']['total']}",
              flush=True)
        res["loadavg_end"] = os.getloadavg()
        out = HERE / f"seam_results_pg{engine}.json"
        out.write_text(json.dumps(res, indent=2, default=str))
        print(f"[{engine}] -> {out}", flush=True)


if __name__ == "__main__":
    main()
