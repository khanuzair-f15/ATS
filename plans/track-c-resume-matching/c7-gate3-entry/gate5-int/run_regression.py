"""Gate 5 integration regression repeat on disposable PG16 :55591 /
PG17 :55592: merged-tree DB segments A/B/C + Gate 3c harness (40) +
Gate 3b full M24 matrix (121), re-run on the Gate 5 integrated
chain (B head 0036_reconcile_sweep + C provisional 0035; see
run_gate5int.assemble35). Wraps the overnight-merge runners with
Gate 5 ports/scratch/chain; results land next to this file
(harness JSONs also refresh their home directories, as in the
merge run).

Usage: venv python run_regression.py db|harnesses [--engine 16|17|both]
       [--segment A|B|C|all] [--which gate3c|matrix|both]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
WT = ENTRY.parents[2]
Q22 = WT.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ENTRY / "overnight-merge"))
sys.path.insert(0, str(ENTRY / "gate3a-authoring"))

PORTS = {16: 55591, 17: 55592}
SCRATCH = Q22 / "gate5int-scratch"


def _gate5_chain():
    import run_chain as rc
    import run_gate5int as g5  # patches run_chain: assemble35 + CHAIN35

    rc.SCRATCH = SCRATCH
    rc.PORTS = dict(PORTS)
    return g5, rc


def db(engines, segments):
    g5, rc = _gate5_chain()
    import run_merged_db as rmd

    rmd.HERE = HERE
    rmd.CHAIN35 = list(g5.CHAIN35)
    rc.SCRATCH = SCRATCH
    rc.PORTS = dict(PORTS)
    rc.CHAIN = list(g5.CHAIN35)
    rc.assemble = g5.assemble35
    for e in engines:
        rmd.run_engine(e, segments)


def harnesses(engines, which):
    g5, rc = _gate5_chain()
    import run_merged_harnesses as rmh

    rmh.HERE = HERE
    rmh.PORTS = dict(PORTS)
    rmh.SCRATCH = SCRATCH
    rmh.CHAIN35 = list(g5.CHAIN35)
    rmh.assemble35 = g5.assemble35
    if which in ("gate3c", "both"):
        rmh.gate3c(engines)
    if which in ("matrix", "both"):
        rmh.matrix(engines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["db", "harnesses"])
    ap.add_argument("--engine", default="both")
    ap.add_argument("--segment", default="all")
    ap.add_argument("--which", default="both")
    a = ap.parse_args()
    engines = [16, 17] if a.engine == "both" else [int(a.engine)]
    if a.mode == "db":
        segments = ["A", "B", "C"] if a.segment == "all" else [a.segment]
        db(engines, segments)
    else:
        harnesses(engines, a.which)


if __name__ == "__main__":
    main()
