"""Gate 3 Step 1 analysis: fits, reserve re-derivation, operating points.

Reads gate3_results_standard-140.json (full real runs at 140 +
calibration), gate3_isolation_results.json (phase-isolation at
1500/5000/10000 + dedup unit-cost microbenchmark), and the CI Figma
calibration constants supplied by the lead (S1 run 47900828363,
disposable CI PG16, user-reported from raw CI logs).

Outputs gate3_analysis.json + prints tables for the report.
All local numbers: local-disposable PG16, contended shared-CPU cell
(load averages 3-17 on 1.5 CPU during runs; see report). Hosted
latency: NOT measured (M29).
"""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

D = Path(__file__).parent
BUDGET = 15.0

CI = {  # S1 run 47900828363, disposable CI PG16 (user-reported, raw CI logs)
    "initial": {"listing_s": 0.081792, "persist_s": 0.156866, "commit_s": 0.009677, "total_s": 0.248334},
    "identical": {"listing_s": 0.071441, "persist_s": 0.077080, "commit_s": 0.000684, "total_s": 0.149205},
    "jobs": 140,
}
RECORDED_BASIS = {"persist_140_s": 0.78, "commit_140_s": 0.10, "ingest_1500_total_s": 8.6,
                  "reserve": "1.5 + 0.008 x postings"}


def load(name):
    p = D / name
    return json.loads(p.read_text()) if p.exists() else {"results": []}


def find(results, scenario):
    return next((r for r in results if r.get("scenario") == scenario), None)


def linfit(xs, ys):
    n = len(xs)
    mx, my = statistics.mean(xs), statistics.mean(ys)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    a = my - b * mx
    pred = [a + b * x for x in xs]
    ss_res = sum((y - p) ** 2 for y, p in zip(ys, pred))
    ss_tot = sum((y - my) ** 2 for y in ys)
    r2 = 1 - ss_res / ss_tot if ss_tot else float("nan")
    return a, b, r2


def main():
    full = load("gate3_results_standard-140.json")["results"]
    iso = load("gate3_isolation_results.json")["results"]
    out = {}

    # --- calibration ---------------------------------------------------
    cal = find(full, "calibration/figma140")
    cal_rows = {r["pass"]: r for r in cal["rows"]} if cal else {}
    out["calibration"] = {
        "recorded_basis_2026-12-07": RECORDED_BASIS,
        "local_reproduction": {
            "persistence_initial_persist_s": cal_rows.get("persistence-initial", {}).get("persist_s"),
            "persistence_initial_commit_s": cal_rows.get("persistence-initial", {}).get("commit_s"),
            "persistence_identical_persist_s": cal_rows.get("persistence-identical", {}).get("persist_s"),
            "persistence_identical_commit_s": cal_rows.get("persistence-identical", {}).get("commit_s"),
            "enrichment_initial_total_s": cal_rows.get("enrichment-initial", {}).get("total_s"),
        },
        "ci_s1_47900828363": CI,
    }
    lp = cal_rows.get("persistence-initial", {}).get("persist_s")
    if lp:
        out["calibration"]["ratios"] = {
            "local_vs_recorded_basis_initial": round(lp / 0.78, 3),
            "local_vs_ci_initial": round(lp / CI["initial"]["persist_s"], 3),
            "ci_vs_recorded_basis_initial": round(CI["initial"]["persist_s"] / 0.78, 3),
        }

    # --- phase table (refresh = identical; initial separate) -----------
    def row140(label):
        return find(full, f"standard-140/{label}")

    def rowiso(n, label):
        return find(iso, f"iso-{n}/{label}")

    table = []
    for n, src in ((140, "full"), (1500, "iso"), (5000, "iso"), (10000, "iso")):
        if src == "full":
            ini, ide = row140("initial"), row140("identical-1")
            ide2 = row140("identical-2")
            dedup_ide = statistics.median([ide["dedup_s"], ide2["dedup_s"]])
            entry = {
                "n": n, "source": "full real ingest (generic path)",
                "initial_total_s": ini["total_s"], "initial_persist_loop_s": ini["persist_loop_s"],
                "initial_dedup_s": ini["dedup_s"],
                "refresh_total_s": round(statistics.median([ide["total_s"], ide2["total_s"]]), 4),
                "refresh_fetch_validate_s": ide["fetch_validate_s"],
                "refresh_persist_loop_s": ide["persist_loop_s"],
                "refresh_load_existing_s": ide["load_existing_s"],
                "refresh_normalize_hash_s": ide["normalize_hash_s"],
                "refresh_db_write_s": ide["db_write_s"],
                "refresh_closure_s": ide["closure_s"],
                "refresh_dedup_s": dedup_ide,
                "refresh_commit_s": ide["commit_s"],
            }
        else:
            ini = rowiso(n, "initial-nodedup")
            ide = rowiso(n, "identical-nodedup")
            micro = find(iso, f"dedup-micro/board-{n}")
            entry = {
                "n": n, "source": "phase-isolation (dedup excluded) + dedup unit-cost model",
                "initial_total_ex_dedup_s": ini["total_s"],
                "initial_persist_loop_s": ini["persist_loop_s"],
                "initial_normalize_hash_s": ini["normalize_hash_s"],
                "initial_db_write_s": ini["db_write_s"],
                "refresh_total_ex_dedup_s": ide["total_s"],
                "refresh_fetch_validate_s": ide["fetch_validate_s"],
                "refresh_persist_loop_s": ide["persist_loop_s"],
                "refresh_load_existing_s": ide["load_existing_s"],
                "refresh_normalize_hash_s": ide["normalize_hash_s"],
                "refresh_db_write_s": ide["db_write_s"],
                "refresh_loop_python_s": ide["loop_python_s"],
                "refresh_closure_s": ide["closure_s"],
                "refresh_commit_s": ide["commit_s"],
                "dedup_per_touched_job_s": micro["median_per_touched_job_s"] if micro else None,
                "dedup_modelled_refresh_s": micro["modelled_full_refresh_dedup_s"] if micro else None,
            }
            if micro:
                entry["refresh_total_modelled_s"] = round(
                    ide["total_s"] + micro["modelled_full_refresh_dedup_s"], 2)
                entry["initial_total_modelled_s"] = round(
                    ini["total_s"] + micro["modelled_full_refresh_dedup_s"] / 2, 2)
                entry["initial_dedup_model_note"] = (
                    "initial dedup modelled at half the refresh figure "
                    "(candidate board grows 0->N during first ingest; average B=N/2)")
        table.append(entry)
    out["phase_table"] = table

    # --- dedup scaling law ---------------------------------------------
    pts = []
    r140 = row140("identical-1")
    pts.append((140, r140["dedup_s"] / 140))
    for n in (1500, 5000, 10000):
        m = find(iso, f"dedup-micro/board-{n}")
        if m:
            pts.append((n, m["median_per_touched_job_s"]))
    # per-job = k * B  =>  dedup_total = k * N^2
    ks = [per / b for b, per in pts]
    k_med = statistics.median(ks)
    out["dedup_scaling"] = {
        "points_board_perjob_s": pts,
        "k_per_row_s": ks,
        "k_median_s": k_med,
        "model": "dedup_refresh_s ~= k * N^2, k = median per-row cost",
        "n_where_dedup_alone_hits_15s": round(math.sqrt(BUDGET / k_med)),
        "n_where_dedup_alone_hits_15s_k_range": [
            round(math.sqrt(BUDGET / max(ks))), round(math.sqrt(BUDGET / min(ks)))],
    }

    # --- persist (ex-dedup) scaling + reserve re-derivation ------------
    # Reserve must cover persist_loop + closure + dedup + commit +
    # finalize before optional enrichment. Two reserves reported:
    # (a) ex-dedup (what the current formula implicitly assumed),
    # (b) incl. modelled dedup (what correctness requires today).
    xs, ys_ex, ys_in = [], [], []
    for e in table:
        n = e["n"]
        if n == 140:
            ex = e["refresh_persist_loop_s"] + e["refresh_closure_s"] + e["refresh_commit_s"]
            inc = ex + e["refresh_dedup_s"]
        else:
            ex = e["refresh_persist_loop_s"] + e["refresh_closure_s"] + e["refresh_commit_s"]
            inc = ex + (e["dedup_modelled_refresh_s"] or 0)
        xs.append(n); ys_ex.append(ex); ys_in.append(inc)
    a_ex, b_ex, r2_ex = linfit(xs, ys_ex)
    out["reserve"] = {
        "measured_persist_closure_commit_ex_dedup_s": dict(zip(map(str, xs), [round(y, 3) for y in ys_ex])),
        "measured_incl_dedup_s": dict(zip(map(str, xs), [round(y, 1) for y in ys_in])),
        "ex_dedup_linear_fit": {"a_s": round(a_ex, 3), "b_s_per_posting": round(b_ex, 6), "r2": round(r2_ex, 4)},
        "current_formula": "1.5 + 0.008 x postings",
        "current_formula_at": {str(n): round(1.5 + 0.008 * n, 2) for n in xs},
        "incl_dedup_model": f"{round(a_ex,2)} + {round(b_ex,5)}*N + {k_med:.2e}*N^2 (dedup quadratic term dominates)",
    }

    # --- largest board within 15s (single task, refresh) ---------------
    # ex-dedup: solve a + b*N + fetch(N) <= 15 using measured totals fit
    tot_ex = []
    for e in table:
        tot_ex.append(e["refresh_total_s"] if e["n"] == 140 else e["refresh_total_ex_dedup_s"])
    a_t, b_t, r2_t = linfit(xs, tot_ex)
    n_ex = (BUDGET - a_t) / b_t if b_t > 0 else float("inf")
    # incl dedup: a_t + b_t*N + k*N^2 = 15
    disc = b_t * b_t + 4 * k_med * (BUDGET - a_t)
    n_in = (-b_t + math.sqrt(disc)) / (2 * k_med) if disc > 0 else float("nan")
    out["largest_board_single_task_refresh"] = {
        "ex_dedup_fit": {"a_s": round(a_t, 3), "b_s_per_posting": round(b_t, 6), "r2": round(r2_t, 4),
                         "n_max": round(n_ex)},
        "incl_dedup_n_max": round(n_in),
        "note": "local contended cell; fetch is in-memory (zero HTTP latency). "
                "Real tasks add listing HTTP + limiter waits, reducing n_max.",
    }

    # --- closure + load_existing ---------------------------------------
    out["closure_and_load"] = {}
    for n in (1500, 5000, 10000):
        c1, cc = rowiso(n, "churn1-nodedup"), rowiso(n, "churn-close-nodedup")
        iso_load = find(iso, f"iso-{n}/load_existing_isolated")
        out["closure_and_load"][str(n)] = {
            "churn1_closure_s": c1["closure_s"], "churn1_stale": c1["jobs_stale"],
            "churn_close_closure_s": cc["closure_s"], "churn_close_closed": cc["jobs_closed"],
            "load_existing_isolated_median_s": iso_load["median_total_s"] if iso_load else None,
        }
    out["closure_and_load"]["140"] = {
        "churn1_closure_s": row140("churn1")["closure_s"],
        "churn2_closed": row140("churn2")["jobs_closed"],
        "note": "churn2 closes 0: closure view requires stale_since_at < now()-72h",
    }

    # --- paginated ------------------------------------------------------
    out["paginated"] = {}
    for n in (1500, 5000, 10000):
        s = find(iso, f"iso-paginated-{n}/summary")
        if s:
            micro = find(iso, f"dedup-micro/board-{n}")
            per_seg_dedup = round(500 * micro["median_per_touched_job_s"], 1) if micro else None
            out["paginated"][str(n)] = {
                **{k: s[k] for k in ("segments", "sum_total_s", "max_segment_total_s",
                                     "final_segment_total_s", "final_segment_closure_s",
                                     "final_segment_load_existing_s")},
                "dedup_excluded": True,
                "modelled_dedup_per_final_segment_s": per_seg_dedup,
                "modelled_final_segment_total_s": round(s["final_segment_total_s"] + (per_seg_dedup or 0), 1),
            }

    (D / "gate3_analysis.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
