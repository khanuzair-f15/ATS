"""Merged-tree re-runs of the Gate 3c harness (40 checks) and the
Gate 3b full M24 matrix (121 checks) on disposable PG16 :55581 /
PG17 :55582 with the assembled chain extended to provisional
0049_c_epoch_manager (final-assembly re-run, 2026-12-11; INT-04 merge numbering).
Usage: venv python run_merged_harnesses.py gate3c|matrix [--engine 16|17|both]
Results JSONs are written by the wrapped harnesses next to their
own files (merged-tree evidence supersedes the branch-local runs).
"""
from __future__ import annotations
import argparse, asyncio, json, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))
sys.path.insert(0, str(WT / "src"))
import run_chain as rc  # noqa: E402

PORTS = {16: 55581, 17: 55582}
SCRATCH = Q22 / "overnight-merge-scratch"
CHAIN37 = rc.CHAIN + ["0045_c_epoch_suspect_atomicity",
                      "0046_retry_after_quarantine",
                      "0047_worker_grant_completion",
                      "0048_c_singleton_self_canonical",
                      "0049_c_epoch_manager"]
_orig_assemble = rc.assemble

def assemble37():
    # run_chain.assemble() validates linearity over rc.CHAIN; the
    # 0035 file only enters the tree via the copy below, so assemble
    # against the base chain first, then extend.
    saved = rc.CHAIN
    rc.CHAIN = [r for r in saved if r not in ("0045_c_epoch_suspect_atomicity",
                 "0046_retry_after_quarantine", "0047_worker_grant_completion",
                 "0048_c_singleton_self_canonical", "0049_c_epoch_manager")]
    try:
        tree = _orig_assemble()
    finally:
        rc.CHAIN = saved
    for _mig in ("0045_c_epoch_suspect_atomicity.py",
                 "0046_retry_after_quarantine.py",
                 "0047_worker_grant_completion.py",
                 "0048_c_singleton_self_canonical.py",
                 "0049_c_epoch_manager.py"):
        shutil.copy(WT / "migrations/versions" / _mig,
                    tree / "migrations/versions" / _mig)
    return tree

def patch_rc():
    rc.SCRATCH = SCRATCH
    rc.PORTS = dict(PORTS)
    rc.CHAIN = list(CHAIN37)
    rc.assemble = assemble37

def gate3c(engines):
    patch_rc()
    sys.path.insert(0, str(ENTRY / "gate3c"))
    import run_gate3c as g
    patch_rc()  # run_gate3c import resets SCRATCH/DB
    rc.DB = "gate3c"
    for engine in engines:
        g.CHECKS.clear()
        try:
            result = asyncio.run(g.run_engine(engine))
        finally:
            rc.cluster(engine, "stop")
        out = ENTRY / "gate3c" / f"results_pg{engine}.json"
        out.write_text(json.dumps(result, indent=2, default=str))
        print(f"gate3c PG{engine}: {result.get('passed')}/{result.get('total')} -> {out}")
        shutil.copy(out, HERE / f"gate3c_results_pg{engine}.json")

def matrix(engines):
    patch_rc()
    sys.path.insert(0, str(ENTRY / "m24-3b-full"))
    import run_reproof as rr
    import run_full as rf
    # ensure_tree copies rc.SCRATCH/tree into rr.SCRATCH/tree; the
    # two must differ or the copy deletes its own source.
    rr.SCRATCH = SCRATCH / "reproof"
    rr.PORTS = dict(PORTS)
    rr.CHAIN = list(CHAIN37)
    _orig_ensure = rr.ensure_tree
    def ensure37():
        tree = _orig_ensure()
        for _mig in ("0045_c_epoch_suspect_atomicity.py",
                     "0046_retry_after_quarantine.py",
                     "0047_worker_grant_completion.py",
                     "0048_c_singleton_self_canonical.py",
                     "0049_c_epoch_manager.py"):
            shutil.copy(WT / "migrations/versions" / _mig,
                        tree / "migrations/versions" / _mig)
        return tree
    rr.ensure_tree = ensure37
    SCRATCH.mkdir(parents=True, exist_ok=True)
    assemble37()  # ensure_tree copies rc.SCRATCH/tree; build it first
    tree = ensure37()
    for engine in engines:
        res = rf.run_engine(tree, engine)
        res["schema"] = "migrated 0049_c_epoch_manager (merged chain, INT-04 merge tree)"
        out = ENTRY / "m24-3b-full" / f"results_pg{engine}.json"
        out.write_text(json.dumps(res, indent=2))
        t = res["totals"]
        print(f"matrix PG{engine}: {t['passed']} passed, {t['failed']} failed -> {out}")
        shutil.copy(out, HERE / f"matrix_results_pg{engine}.json")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("which"); ap.add_argument("--engine", default="both")
    a = ap.parse_args()
    engines = [16, 17] if a.engine == "both" else [int(a.engine)]
    {"gate3c": gate3c, "matrix": matrix}[a.which](engines)

if __name__ == "__main__":
    main()
