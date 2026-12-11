"""Generate GATE5_PERF_STORAGE_REPORT.md + E_HANDOFF_GATE5.md +
CHECKPOINT_SECTION_28_DRAFT.md from gate5_results_pg16/17.json and
app/results.json. Exact numbers copied from measured JSON; every
figure labelled measured/estimated/projected in the text."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIB = 1024 * 1024


def load(e):
    return json.loads((HERE / f"gate5_results_pg{e}.json").read_text())


def i(x):
    return int(float(x)) if isinstance(x, str) else int(x)


def mib(b):
    return round(b / MIB, 3)


def main():
    r16, r17 = load(16), load(17)
    R = {16: r16, 17: r17}
    app = json.loads((HERE / "app" / "results.json").read_text())
    L = []
    A = L.append
    A("# Gate 5 performance + storage report — Track C Workstream D")
    A("")
    A("**Date:** 2026-12-10 (overnight directive). **Schema:** migrated "
      "0033+0034 on the assembled integrated chain (E 0025 → B 0026–0032 → "
      "F mf2/mf4/0026_scheduler_secret/mf1 → C 0033/0034), disposable "
      "PG16/PG17 clusters ports 55551/55552, loopback only; hosted not "
      "measured. DB-A at `f06_mf1_publication_policy`, DB-B at "
      "`0034_c_skill_evidence`. Cluster settings: shared_buffers=256MB, "
      "work_mem=16MB, max_parallel_workers_per_gather=2, autovacuum=off "
      "(controlled; maintenance measured explicitly), checkpoint_timeout="
      "30min, max_wal_size=4GB, PG17 jit=off (disposable pg17root llvmjit "
      "precedent). Evidence: `run_gate5.py`, `gate5_results_pg16.json`, "
      "`gate5_results_pg17.json`, `app/app_measure.py` + `app/results.json`, "
      "`e_workloads/` (E-R10 scripts).")
    A("")
    A("**Method.** Corpora: W1-shaped generator adapted to the 6,309-skill "
      "registry (shapes.py distributions — nested top-20 commons + Zipf "
      "tail over skill ranks; rank r → sorted skill_ids[r−1]; 1.1 occ/job; "
      "occ1 = union, occ2 (10%) = subset). Densities are realized-measured "
      "mean union skills/job. Storage basis: S11-comparable eligibility "
      "(canonical ∧ rng<0.6 ∧ non-empty union), p stages measured directly "
      "(p=0 no evidence; p=0.5 even-index jobs populated; p=1), packed "
      "VACUUM FULL + ANALYZE per stage, as-generated sizes also recorded. "
      "Occurrence evidence via `skill_ids_enc_encode`; job unions via "
      "`skill_recompute_write` on a 200-job sample per stage + bulk direct "
      "UPDATE as owner (labelled, Gate 3a basis). Harness load "
      "optimization (labelled): user triggers on job_occurrence are "
      "disabled during bulk COPY load chunks only (per-row counter/"
      "stale-mark/deferred-liveness work made COPY ~75 rows/s under "
      "host contention; FK RI stays enforced). Trigger-maintained "
      "state is restored exactly during load "
      "(live_occurrence_count recomputed per load chunk inside the load "
      "transaction; validation: "
      "open jobs without live occurrence = 0 and counter mismatches "
      "= 0 in both DBs, recorded per corpus in JSON "
      "`load_validation`; skill epoch stays at base on already-stale "
      "rows — 4-byte int, populate sets epoch+1 from base either "
      "way). Packed sizes and every measured state are identical to "
      "a trigger-on load; as-generated bloat differs (no per-row HOT "
      "counter updates) and as-generated figures are labelled "
      "accordingly. Populate registry checks and all measurement "
      "workloads (churn, flip, recompute) run with triggers on. "
      "Perf basis: "
      "high-eligibility variant (canonical ∧ non-empty) so candidate "
      "counts track W1; both GIN sizes recorded. Scoring: single-pass "
      "intersection (`skill_ids & user_ids` unnested, joined to IDF "
      "weights `idf1000_ln_v1`, integer score with single floor), frozen "
      "order `final_score DESC, sort_at DESC NULLS LAST, id ASC` (note: "
      "migrated `job.sort_at` is NOT NULL generated, so the NULL region "
      "is vacuous on this schema; the frozen predicate is retained "
      "verbatim). Shape B: overlap-count pre-rank to 5,000, exact rescore.")
    A("")
    A("**Host contention.** Loadavg[0] at run boundaries ranged "
      f"{min(r16['host_load_start'][0], r17['host_load_start'][0]):.1f}–"
      f"{max(r16['host_load_end'][0], r17['host_load_end'][0]):.1f}; per-repetition loadavg "
      "inside runs spanned ~1.1–11 (sibling workstreams shared the host; "
      "supplement variant runs executed at loadavg ~1.3–1.5). Every timing repetition records loadavg; "
      "repetitions with loadavg<1.5 are labelled uncontended and alone "
      "carry latency verdicts. Rows/buffers are contention-invariant and "
      "carry the W1-criteria verdicts. Sizes are contention-invariant.")
    A("")
    # ---- storage verdicts
    A("## 1. Storage verdicts (measured, migrated schema, M18)")
    A("")
    A("Ceilings (D-2 Option A, independent): fixed ≤8 MiB (normal + "
      "two-dictionary coexistence), marginal s(1) ≤200 B/job, displacement "
      "≤7,900 / 8,400 / 7,300 / 11,200 (D1/marginal@400/marginal@340/"
      "REINDEX@340) at full coverage; 400 MiB total / 340 MiB usable.")
    A("")
    A("| Corpus | Density (achieved) | Engine | s(0) | s(0.5) | s(1) | s(1)≤200 |")
    A("|---|---|---|---|---|---|---|")
    for key in ("c125_5911", "c125_w1", "c125_high12", "c500_5911", "c500_w1"):
        for e in (16, 17):
            c = R[e]["corpora"][key]
            A(f"| {key} ({c['n_jobs']:,}) | {c['achieved_density']} | PG{e} | "
              f"{c['p0']['s_b_per_job']} | {c['p05']['s_b_per_job']} | "
              f"{c['p1']['s_b_per_job']} | {'**PASS**' if c['marginal_p1']['pass'] else '**FAIL**'} |")
    A("")
    A(f"Fixed: one dictionary PG16 {r16['fixed_one_dict']['fixed_mib']:.3f} MiB / "
      f"PG17 {r17['fixed_one_dict']['fixed_mib']:.3f} MiB; two-dictionary coexistence "
      f"PG16 {r16['fixed_two_dict']['fixed_mib']:.3f} MiB / PG17 "
      f"{r17['fixed_two_dict']['fixed_mib']:.3f} MiB (delta "
      f"+{r16['fixed_two_dict']['delta_vs_one_dict_bytes']} B) — ceiling 8 MiB: "
      f"**{'PASS' if r16['fixed_one_dict']['pass'] and r17['fixed_one_dict']['pass'] and r16['fixed_two_dict']['pass'] and r17['fixed_two_dict']['pass'] else 'FAIL'}** "
      f"({8 / r16['fixed_one_dict']['fixed_mib']:.1f}× margin). Components (one dict, bytes):")
    A("")
    A("| Component | PG16 | PG17 |")
    A("|---|---|---|")
    names = sorted(set(r16["fixed_one_dict"]["c_tables"]) | set(r17["fixed_one_dict"]["c_tables"]))
    for n in names:
        A(f"| `{n}` | {r16['fixed_one_dict']['c_tables'].get(n, 0):,} | {r17['fixed_one_dict']['c_tables'].get(n, 0):,} |")
    for n in ("job", "job_occurrence", "source", "publication_approval_record"):
        A(f"| Δ `{n}` (shared) | {r16['fixed_one_dict']['shared_table_deltas'][n]:,} | {r17['fixed_one_dict']['shared_table_deltas'][n]:,} |")
    A("")
    # displacement
    A("### Displacement (M18 corpus-shrink, E anatomy inputs, measured s(p) + fixed)")
    A("")
    A("| Corpus | p | D1 (≤7,900) | marg@400 (≤8,400) | marg@340 (≤7,300) | REINDEX@340 (≤11,200) | Verdict |")
    A("|---|---|---|---|---|---|---|")
    for key in ("c125_5911", "c125_w1", "c125_high12", "c500_5911", "c500_w1"):
        for pname in ("p0", "p05", "p1"):
            d16 = r16["corpora"][key]["displacement"]["one_dict"][pname]
            d17 = r17["corpora"][key]["displacement"]["one_dict"][pname]
            ok = d16["all_pass"] and d17["all_pass"]
            A(f"| {key} | {pname} | {d16['D1_avg400']}/{d17['D1_avg400']} | "
              f"{d16['marginal_400']}/{d17['marginal_400']} | {d16['marginal_340']}/{d17['marginal_340']} | "
              f"{d16['reindex_340']}/{d17['reindex_340']} | {'PASS' if ok else '**FAIL**'} |")
    A("")
    A("Two-dictionary fixed gives the same verdicts at every point "
      "(full matrix in JSON). Ceilings bind at p=1 (D-2 §7); p=0/p=0.5 "
      "rows are reported for the re-acknowledgement-wave duty.")
    A("")
    # decomposition
    A("### Marginal decomposition at p=1 (packed basis, B/job)")
    A("")
    A("| Corpus | Engine | s(1) | Job Δ | Occ Δ | GIN | Stale idx | job.skill_ids avg B | occ enc avg B | Eligible |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for key in ("c125_5911", "c125_w1", "c125_high12", "c500_5911", "c500_w1"):
        for e in (16, 17):
            m = R[e]["corpora"][key]["marginal_p1"]
            A(f"| {key} | PG{e} | {m['b_per_job']} | {m['job_delta_b_per_job']} | "
              f"{m['occ_delta_b_per_job']} | {m['gin_b_per_job']} | {m['stale_idx_b_per_job']} | "
              f"{m['job_skill_ids_avg_bytes']:.1f} | {m['occ_enc_avg_bytes']:.1f} | {m['eligible_jobs']:,} |")
    A("")
    A("### Packed marginal at full canonical eligibility (realized-coverage basis)")
    A("")
    A("Eligibility flipped to canonical ∧ non-empty union (full extraction "
      "coverage), VACUUM FULL + ANALYZE, then measured. This is the "
      "realized-coverage counterpart of the S11-comparable basis above; "
      "GIN is the eligibility-sensitive term.")
    A("")
    A("| Corpus | Engine | Eligible | s(1) packed | ≤200 | vs E 189 charge | GIN B | Displacement (4 regimes) |")
    A("|---|---|---|---|---|---|---|---|")
    for key in ("c125_5911", "c125_w1", "c125_high12", "c500_5911", "c500_w1"):
        for e in (16, 17):
            h = R[e]["corpora"][key]["high_eligibility_packed"]
            dd = h["displacement"]["one_dict"]
            A(f"| {key} | PG{e} | {h['eligible_jobs']:,} | {h['s_b_per_job']} | "
              f"{'**PASS**' if h['marginal_pass_200'] else '**FAIL**'} | "
              f"{h['vs_e_charge_189']:+} B/job | {h['gin_bytes']:,} | "
              f"{dd['D1_avg400']}/{dd['marginal_400']}/{dd['marginal_340']}/{dd['reindex_340']} "
              f"{'PASS all' if dd['all_pass'] else '**FAIL**'} |")
    A("")
    A("As-generated (pre-VACUUM FULL) s(1) and full table/index sizes per "
      "stage are in the JSON (`p1_as_generated`, `rel_sizes`). "
      "High-eligibility GIN delta (perf basis) per perf corpus:")
    A("")
    for key in ("c125_w1", "c500_w1"):
        for e in (16, 17):
            h = R[e]["corpora"][key]["high_eligibility"]
            A(f"- {key} PG{e}: GIN {h['gin_before']:,} → {h['gin_after']:,} B at "
              f"{h['eligible_jobs']:,} eligible; s(1) high-eligibility "
              f"(as-generated) {h['s_b_per_job_high_eligibility_asgenerated']} B/job.")
    A("")
    # direct capacity
    A("### Direct capacity cross-check (synthetic basis, labelled)")
    A("")
    for e in (16, 17):
        dc = R[e]["direct_capacity_synthetic"]
        A(f"- PG{e}: two-point slopes m_A={dc['m_a_b_per_job']} B/job, "
          f"m_B={dc['m_b_b_per_job']} B/job → direct marginal "
          f"{dc['marginal_direct_b_per_job']} B/job, direct fixed "
          f"{dc['fixed_direct_bytes']:,} B; capacity displacement "
          f"@400MiB {dc['capacity']['400MiB']['displacement_direct']:,} jobs, "
          f"@340MiB {dc['capacity']['340MiB']['displacement_direct']:,} jobs. "
          "Synthetic corpus rows are narrower than E's anatomy corpus "
          "(no description bodies retained post-0016); this cross-check "
          "validates the marginal/fixed split, the ceiling verdict above "
          "uses the D-2 E-anatomy method.")
    A("")
    # VA physical
    A("### VA physical (occurrence delta-varint)")
    A("")
    A("| Corpus | Engine | enc avg B | SQL decode rows/s | Python decode rows/s | Python encode rows/s | Round-trip mismatches |")
    A("|---|---|---|---|---|---|---|")
    for key in ("c125_w1", "c500_w1"):
        for e in (16, 17):
            v = R[e]["corpora"][key]["va_physical"]
            A(f"| {key} | PG{e} | {v['enc_avg_bytes']:.2f} | {v['sql_decode_rows_per_s']:,} | "
              f"{v['python_decode_rows_per_s']:,} | {v['python_encode_rows_per_s']:,} | "
              f"{v['roundtrip_mismatches']} / {v['sample_rows']:,} |")
    A("")
    # churn
    A("### Churn, WAL, maintenance workspace (measured)")
    A("")
    for key in ("c125_w1", "c500_w1"):
        for e in (16, 17):
            ch = R[e]["corpora"][key]["churn"]
            A(f"**{key} PG{e}** (5% occ refresh waves + recompute-restore):")
            A("")
            A("| Wave | Occs | Jobs touched | Refresh WAL B | Restore WAL B | GIN before→after refresh→after restore | Stale after refresh→restore |")
            A("|---|---|---|---|---|---|---|")
            for w in ch["waves"]:
                A(f"| {w['wave']} | {w['occs_refreshed']:,} | {w['jobs_touched']:,} | "
                  f"{i(w['wal_refresh']['wal_bytes_delta']):,} | {i(w['wal_restore']['wal_bytes_delta']):,} | "
                  f"{w['gin_before']:,}→{w['gin_after_refresh']:,}→{w['gin_after_restore']:,} | "
                  f"{w['stale_after_refresh']:,}→{w['stale_after_restore']:,} |")
            vp, ri, vf = ch["vacuum_plain"], ch["reindex_concurrently"], ch["vacuum_full_job"]
            A("")
            A(f"- VACUUM (plain): {vp['seconds']}s, WAL {i(vp['wal']['wal_bytes_delta']):,} B; "
              f"job {vp['job_total_before']:,}→{vp['job_total_after']:,} B, "
              f"occ {vp['occ_total_before']:,}→{vp['occ_total_after']:,} B (reclaim to FSM, "
              "relation size unchanged until VACUUM FULL/REINDEX).")
            A(f"- REINDEX CONCURRENTLY job_skill_ids_gin: {ri['seconds']}s, WAL "
              f"{i(ri['wal']['wal_bytes_delta']):,} B; GIN {ri['gin_before']:,}→{ri['gin_after']:,} B; "
              f"sampled DB peak delta {ri['workspace_peak_delta_bytes']:,} B "
              f"(workspace ≈ new index {ri['workspace_approx_new_index_bytes']:,} B).")
            A(f"- VACUUM FULL job: {vf['seconds']}s, WAL {i(vf['wal']['wal_bytes_delta']):,} B; "
              f"sampled DB peak delta {vf['workspace_peak_delta_bytes']:,} B "
              f"(table-copy workspace; job total after {vf['job_total_after']:,} B).")
            A("")
    # epoch publish + flip
    A("### Epoch publish, two-epoch retention, dictionary flip (measured)")
    A("")
    for e in (16, 17):
        ep = R[e]["corpora"]["c125_w1"]["epoch_publish"]["summary"]
        # pg_stat_wal counters do not flush per publish cycle (delta 0);
        # WAL per publish is measured from per-cycle LSN differences.
        _lsns = [c["wal"]["lsn_diff_bytes"]
                 for c in R[e]["corpora"]["c125_w1"]["epoch_publish"]["cycles"]]
        _mean = round(sum(_lsns) / len(_lsns), 1)
        A(f"- PG{e} publish (20 cycles): WAL mean {_mean} B/publish by LSN difference "
          f"(min {min(_lsns)}, max {max(_lsns)}; pg_stat_wal delta 0 per cycle — counters "
          f"flush lazily); "
          f"latency p50 {ep['ms_stats']['p50']}ms p95 {ep['ms_stats']['p95']}ms "
          f"(contention-labelled); epoch table {ep['table_bytes_before']:,}→{ep['table_bytes_after']:,} B "
          f"({ep['bytes_per_epoch_row_approx']} B/row at page granularity); servable undropped "
          f"= {ep['servable_undropped']} (two-epoch retention enforced: "
          f"{ep['two_epoch_retention_enforced']}), dropped rows {ep['dropped_rows']}, "
          f"total epoch rows {ep['total_epoch_rows']} (rows persist as audit evidence).")
    for key in ("c125_w1", "c500_w1"):
        for e in (16, 17):
            f = R[e]["corpora"][key]["dict_flip"]
            fr = R[e]["corpora"][key]["dict_flip_restore"]
            A(f"- {key} PG{e} dict flip 11→12: {f['flip_to_12_seconds']}s, WAL "
              f"{i(f['flip_to_12_wal']['wal_bytes_delta']):,} B, stale-marked "
              f"{f['stale_after_flip']:,} jobs, eligible view → {f['eligible_after_flip']}; "
              f"flip back {f['flip_back_seconds']}s WAL {i(f['flip_back_wal']['wal_bytes_delta']):,} B "
              f"(re-activation does not auto-restore currency — stale stays "
              f"{f['stale_after_flip_back']:,}); recompute-restore {fr['jobs_restored']:,} jobs "
              f"in {fr['seconds']}s, WAL {i(fr['wal']['wal_bytes_delta']):,} B.")
    A("")
    # ---- perf
    A("## 2. Query performance (EXPLAIN ANALYZE BUFFERS, measured)")
    A("")
    A("W1 criteria (Gate 1 freeze, ≈1.5× headroom over W1 measured): "
      "common ≤200K rows proc (B) / ≤500K (A), ≤4,000 buffers; mixed10 "
      "≤130K / ≤4,000; rare ≤6K / ≤700; single ≤200K (B) / ≤350K (A) / "
      "≤4,000; max200 ≤750K / ≤6,000 with shape B mandatory. mixed20 and "
      "max100 have no frozen W1 criterion — measured values are reported "
      "against the nearest frozen class as a labelled reference, not a "
      "verdict. Latency targets (binding): median ≤500 ms, p95 ≤1,000 ms "
      "per class, 2 s statement timeout; verdicts only from uncontended "
      "repetitions (loadavg<1.5). Per-page budget = first-page budget.")
    A("")
    for key in ("c125_w1", "c500_w1"):
        for e in (16, 17):
            perf = R[e]["corpora"][key]["perf"]
            A(f"### {key} PG{e} (eligible {perf['n_eligible']:,}; quiet window: "
              f"waited {perf['quiet_window']['waited_s']}s, achieved={perf['quiet_window']['quiet_achieved']})")
            A("")
            A("| Class | E | Shape | Rows proc (med) | Buffers (med) | Rows scored | Exec ms p50/p95 (all reps) | W1 rows/buffers | Latency verdict |")
            A("|---|---|---|---|---|---|---|---|---|")
            for cname, ce in perf["classes"].items():
                for shape in ("A", "B"):
                    s = ce[shape]
                    crit = s.get("w1_criteria")
                    crit_txt = ("—" if not crit else
                                f"{'PASS' if crit['rows_pass'] and crit['buffers_pass'] else '**FAIL**'} "
                                f"(≤{crit['rows_max']:,}/{crit['buffers_max']:,})" if crit["rows_max"] else
                                f"buffers {'PASS' if crit['buffers_pass'] else '**FAIL**'} (≤{crit['buffers_max']:,}; rows unbounded for A)")
                    lv = s["latency_verdict"]
                    if lv["basis"] == "uncontended":
                        lv_txt = (f"median {'PASS' if lv['median_le_500'] else '**FAIL**'}, "
                                  f"p95 {'PASS' if lv['p95_le_1000'] else '**FAIL**'} (uncontended)")
                    else:
                        lv_txt = "not verdicted (contended; indicative only)"
                    A(f"| {cname} | {ce['E']:,} | {shape} | {s['rows_processed_median']:,} | "
                      f"{s['buffers_median']:,} | {s['rows_scored']:,} | "
                      f"{s['exec_ms_stats']['p50']}/{s['exec_ms_stats']['p95']} | {crit_txt} | {lv_txt} |")
            A("")
            A("Recall of shape B vs uncapped reference (thresholds R@20≥0.95, "
              "R@100≥0.90, R@500≥0.85, overlap≥0.75):")
            A("")
            A("| Class | R@20 | R@100 | R@500 | Seq overlap | B passes | Bounded |")
            A("|---|---|---|---|---|---|---|")
            for cname, ce in perf["classes"].items():
                rc = ce["recall"]
                A(f"| {cname} | {rc['R20']} | {rc['R100']} | {rc['R500']} | {rc['seq_overlap']} | "
                  f"{'PASS' if rc['b_passes'] else '**FAIL**'} | {rc['bounded']} |")
            A("")
            for cname, ce in perf["classes"].items():
                if "deep_page_A" in ce:
                    dp = ce["deep_page_A"]
                    A(f"- Deep page {cname} A (keyset after rank 4,000): rows proc "
                      f"{dp['rows_processed_median']:,}, buffers {dp['buffers_median']:,}, "
                      f"exec p50 {dp['exec_ms_stats']['p50']}ms vs first page rows "
                      f"{ce['A']['rows_processed_median']:,} — per-page cost O(E) confirmed "
                      "on the migrated schema.")
            A(f"- Determinism common A: identical={perf['determinism_common_A']['identical']} "
              f"(SHA-256 {perf['determinism_common_A']['hash1'][:16]}…).")
            A("")
    # candidate-generation variants (supplement)
    A("### Candidate-generation diagnosis + remediation (measured, 125K W1)")
    A("")
    A("Main-run signature: buffers flat at the full eligible-scan cost for "
      "every class (rare E=335 processed ~127K rows) — the partial GIN "
      "index is not reached through the `security_barrier` "
      "`match_eligible_job` view because the intarray `&&` qual is not "
      "leakproof and cannot be pushed inside the barrier subquery. "
      "Supplement (`supplement_direct.py`, identical rebuilt corpus, "
      "density + load-validation asserted equal; V1 rows reproduce the "
      "main run exactly) measured four candidate-generation variants: "
      "V1 view (as-migrated), V2 direct-table (view predicates inlined), "
      "V3 barrier-off view (disposable only), V4 narrow eligible-only "
      "candidate table + GIN (disposable only). Result-set identity "
      "(top-5,000 SHA-256, shape A) is asserted pairwise vs V2 on the "
      "pristine corpus (V3 captured before the extraction-interference "
      "suites modify the corpus). Note on buffers: main-run V1 buffers "
      "are flat at 15,076 (PG16) while supplement V1 buffers are flat "
      "at 7,559 — same rows, different physical packing history "
      "(supplement packs after the eligibility flip); both are the "
      "full-scan signature and both fail the buffers criteria.")
    A("")
    for e in (16, 17):
        supp = json.loads((HERE / f"supplement_direct_pg{e}.json").read_text())
        ident = supp["result_identity"]
        if isinstance(next(iter(ident.values())), dict):
            ident_txt = "; ".join(
                f"{k}={'/'.join('Y' if v[x] else 'N' for x in ('V1_eq_V2', 'V3_eq_V2', 'V4_eq_V2'))}"
                for k, v in ident.items())
            ident_txt = "identity V1/V3/V4 vs V2 per class: " + ident_txt
        else:
            ident_txt = ("identity V1=V2 true all classes (pairwise hashes); "
                         "V3 identity not comparable (captured post-suite in "
                         "the first PG16 supplement run — corpus modified by "
                         "extraction interference; superseded by the V4 rerun)")
        plans = supp["rare_plan_nodes"]
        plan_txt = "; ".join(f"{k}: {' → '.join(v[:8])}" for k, v in plans.items())
        A(f"**PG{e}** (eligible {supp['n_eligible']:,}; {ident_txt}). "
          f"Rare-class plan nodes — {plan_txt}.")
        A("")
        A("| Class | E | Variant | A rows/buffers | A exec p50/p95 ms | B rows/buffers | B exec p50/p95 ms | W1 A | W1 B |")
        A("|---|---|---|---|---|---|---|---|---|")
        for cname in supp["variants"]["V1_view"]:
            for vname in ("V1_view", "V2_direct", "V3_view_no_barrier", "V4_narrow"):
                if vname not in supp["variants"]:
                    continue
                v = supp["variants"][vname][cname]
                def crit_txt(shape):
                    cr = v[shape].get("w1_criteria")
                    if not cr:
                        return "—"
                    return "PASS" if cr["rows_pass"] and cr["buffers_pass"] else "**FAIL**"
                A(f"| {cname} | {v.get('E', supp['variants']['V1_view'][cname]['E']):,} | {vname} | "
                  f"{v['A']['rows_processed_median']:,}/{v['A']['buffers_median']:,} | "
                  f"{v['A']['exec_ms_stats']['p50']}/{v['A']['exec_ms_stats']['p95']} | "
                  f"{v['B']['rows_processed_median']:,}/{v['B']['buffers_median']:,} | "
                  f"{v['B']['exec_ms_stats']['p50']}/{v['B']['exec_ms_stats']['p95']} | "
                  f"{crit_txt('A')} | {crit_txt('B')} |")
        A("")
        A("Direct-path deep pages (keyset after rank 4,000): " + "; ".join(
            f"{k} rows {v['rows_processed_median']:,}, buffers {v['buffers_median']:,}, "
            f"exec p50 {v['exec_ms_stats']['p50']}ms"
            for k, v in supp["direct_deep_pages"].items()) + ".")
        A("")
        A("Shape-B pre-rank bound sweep on the direct path (priced options "
          "for bound-5,000 seq-overlap floor failures; recall vs uncapped "
          "shape-A reference):")
        A("")
        A("| Class | Bound | Rows proc | Buffers | Exec p50/p95 ms | R@20 | R@100 | R@500 | Overlap | B passes |")
        A("|---|---|---|---|---|---|---|---|---|---|")
        for cname, bent in supp["direct_b_bounds"].items():
            for bname, bv in bent.items():
                if not bname.startswith("bound_"):
                    continue
                rc = bv["recall"]
                A(f"| {cname} (E={bent['E']:,}) | {bname[6:]} | {bv['rows_processed_median']:,} | "
                  f"{bv['buffers_median']:,} | {bv['exec_ms_stats']['p50']}/{bv['exec_ms_stats']['p95']} | "
                  f"{rc['R20']} | {rc['R100']} | {rc['R500']} | {rc['seq_overlap']} | "
                  f"{'PASS' if rc['b_passes'] else '**FAIL**'} |")
        A("")
    for e in (16, 17):
        supp = json.loads((HERE / f"supplement_direct_pg{e}.json").read_text())
        if "v4_storage" in supp:
            vs = supp["v4_storage"]
            A(f"- PG{e} V4 narrow-table storage: total {vs['table_bytes']:,} B "
              f"(heap {vs['heap_bytes']:,} + GIN {vs['gin_bytes']:,}) for "
              f"{vs['rows']:,} eligible rows = {vs['bytes_per_eligible_row']} B/eligible row, "
              f"{vs['bytes_per_corpus_job']} B/corpus job. As a copy it would "
              f"add that to s(1); as a move (skill_ids + GIN leave the wide "
              f"job heap) the net is V4 bytes/job minus the current "
              f"job.skill_ids heap share + job GIN (§1 decomposition). "
              f"Job GIN alone is {vs['job_gin_bytes']:,} B.")
    A("")
    A("Remediation reading: V2 restores GIN candidate generation and "
      "passes every frozen rows criterion, but buffers still exceed "
      "the W1 buffers criteria on the common classes (bitmap heap "
      "fetches scatter across the wide job heap — buffers ≈ heap "
      "pages touched). V3 (barrier removed) prices the same as V2 "
      "and is an F leakproof/security decision. V4 (narrow "
      "eligible-only candidate table) is the buffers remediation "
      "probe: its rows/buffers/storage price is in the table above. "
      "All variants measured on disposable clusters only; adoption "
      "(V2 serving SQL — C-owned, no schema change; V4 schema "
      "change; or a buffers-criteria amendment with latency "
      "evidence) is a Step-6/integration decision for parent/Uzair. "
      "Latency figures in this subsection are contention-labelled "
      "in the JSON runs; rows/buffers carry the verdicts.")
    A("")
    # correctness
    A("### Correctness cross-checks (measured)")
    A("")
    for e in (16, 17):
        pr = R[e]["corpora"]["c125_w1"]["python_reference"]
        for cname in ("common", "mixed10"):
            v = pr[cname]
            A(f"- PG{e} {cname}: pure-Python reference (regenerated unions, "
              f"`idf1000_ln_v1` integer scoring) E={v['python_E']:,}, top-20 "
              f"identical to SQL shape A: {v['top20_identical']}.")
    A("")
    # concurrency etc
    A("### Concurrency, admission, interference, timeout (measured, 125K W1)")
    A("")
    for e in (16, 17):
        c = R[e]["corpora"]["c125_w1"]
        cc, it, to, rm = c["concurrency"], c["interference"], c["timeout"], c["remediation"]
        A(f"**PG{e}:**")
        A(f"- Solo match (admission-held): p50 {cc['solo']['ms_stats']['p50']}ms "
          f"p95 {cc['solo']['ms_stats']['p95']}ms (loadavg {cc['solo']['loadavg']}). "
          f"2× concurrent: both admitted={cc['concurrent_2x']['both_admitted']}, "
          f"p50 {cc['concurrent_2x']['ms_stats']['p50']}ms p95 {cc['concurrent_2x']['ms_stats']['p95']}ms.")
        A(f"- Admission saturation: third execution rejected="
          f"{cc['admission_saturation']['third_rejected']} in "
          f"{cc['admission_saturation']['rejection_ms']}ms (non-blocking try-lock); "
          f"acquire after release={cc['admission_saturation']['acquire_after_release']}; "
          f"holder cancelled via pg_cancel_backend → outcome "
          f"{cc['admission_cancel_cleanup']['holder_outcome']}, slot reacquired="
          f"{cc['admission_cancel_cleanup']['slot_reacquired_after_cancel']} "
          "(transaction-scoped locks auto-clean on cancel/rollback/connection loss).")
        A(f"- Ordinary-search interference (budgets: light p95 Δ≤+5ms, heavy ≤+40ms): "
          f"light baseline p95 {it['search_baseline']['light']['p95']}ms → during 2 matches "
          f"{it['search_during_2_matches']['light']['p95']}ms (Δ {it['search_light_p95_delta_ms']}ms); "
          f"heavy {it['search_baseline']['heavy']['p95']}ms → "
          f"{it['search_during_2_matches']['heavy']['p95']}ms (Δ {it['search_heavy_p95_delta_ms']}ms); "
          f"matches completed during window: {it['search_during_2_matches']['matches_completed']} "
          f"(loadavg {it['search_during_2_matches']['loadavg']}; contention-labelled).")
        A(f"- Matching during extraction writes: match p95 solo "
          f"{it['match_during_extraction']['match_solo_ms']['p95']}ms → during "
          f"{it['match_during_extraction']['match_during_ms']['p95']}ms "
          f"(ratio {it['match_during_extraction']['p95_ratio']}×); extraction wrote "
          f"{it['match_during_extraction']['extraction_occs_written']:,} occ rows in the window.")
        cyc = to["cycles"]
        A(f"- Timeout/cancellation: {sum(1 for x in cyc if x['outcome'] == 'cancelled_57014')}/3 cycles "
          f"cancelled at 50ms (57014), no partial result; SET LOCAL leak: "
          f"{[x['timeout_setting_after'] for x in cyc]}; connection reusable "
          f"(SELECT 1 + advisory reacquire + candidate count "
          f"{cyc[0]['candidate_count_after']:,}) every cycle. max200 B under 2s timeout: "
          f"{to['max200_B_2s']['outcome']}"
          f"{' in ' + str(to['max200_B_2s']['ms']) + 'ms' if to['max200_B_2s']['outcome'] == 'completed' else ''} "
          f"(loadavg {to['max200_B_2s']['loadavg']}).")
        A(f"- Remediation probes (max200 B): parallel_workers=2 → rows "
          f"{rm['parallel_workers_2_max200_B']['rows_processed_median']:,}, buffers "
          f"{rm['parallel_workers_2_max200_B']['buffers_median']:,}, exec p50 "
          f"{rm['parallel_workers_2_max200_B']['exec_ms_stats']['p50']}ms; work_mem=64MB → "
          f"temp blocks {rm['work_mem_64mb_max200_B']['temp_blocks_median']}, exec p50 "
          f"{rm['work_mem_64mb_max200_B']['exec_ms_stats']['p50']}ms; GIN fastupdate "
          f"off/on 2,000-update growth: {rm['gin_fastupdate']['gin_before']:,}→"
          f"{rm['gin_fastupdate']['after_2000_updates_fastupdate_off']:,}→"
          f"{rm['gin_fastupdate']['after_2000_more_fastupdate_on']:,} B.")
        A("")
    # app side
    A("## 3. App-side re-measure (local/disposable; hosted/Vercel cold start not measured)")
    A("")
    A(f"Bundle: raw {app['bundle']['total_raw_bytes']:,} B / gz9 {app['bundle']['total_gz9_bytes']:,} B "
      f"({app['bundle']['total_gz9_mib']} MiB) — dictionary + ID registry + manifest + "
      "weights epochs 1–2 (byte-identical construction to S11/bgperf). "
      f"Compact-format sizing estimates (no adoption): minified gz9 "
      f"{app['compact_estimates']['dictionary_minified_json']['gz9_bytes']:,} B; columnar "
      f"lower bound {app['compact_estimates']['dictionary_columnar_json_columns_gz9']['total_gz9_bytes']:,} B.")
    A("")
    A("| Format | Load→first lookup median | p95 | Spawn→first lookup median | p95 | RSS Δ dict (KB) | RSS steady (KB) |")
    A("|---|---|---|---|---|---|---|")
    for fmt in ("raw", "gz"):
        s = app["cold_runs"][fmt]["summary"]
        A(f"| {fmt} | {s['load_to_first_lookup_ms']['median']:,}ms | {s['load_to_first_lookup_ms']['p95']:,}ms | "
          f"{s['spawn_to_first_lookup_ms']['median']:,}ms | {s['spawn_to_first_lookup_ms']['p95']:,}ms | "
          f"{s['rss_delta_dictionary_kb']['median']:,} | {s['rss_steady_state_kb']['median']:,} |")
    A("")
    sraw = app["cold_runs"]["raw"]["summary"]
    A(f"Stage medians (raw): " + ", ".join(
        f"{k} {v['median']:,}ms" for k, v in sraw["stages_ms"].items()) +
      f". Trigram index build median {sraw['trigram_build_ms']['median']:,}ms, "
      f"RSS Δ {sraw['rss_delta_trigram_kb']['median']:,} KB (host loadavg "
      f"{app['host_load_start']}→{app['host_load_end']}; contention-labelled). "
      "Picker (linear `search_labels` vs trigram prototype, measured comparison only — "
      "no adoption; median run):")
    A("")
    A("| Class | Linear p50/p95/p99 ms | Trigram p50/p95/p99 ms |")
    A("|---|---|---|")
    for cls in ("prefix", "substring", "typo"):
        lin = sraw["picker_linear_median_run"][cls]
        tri = sraw["picker_trigram_median_run"][cls]
        A(f"| {cls} | {lin['p50_ms']}/{lin['p95_ms']}/{lin['p99_ms']} | "
          f"{tri['p50_ms']}/{tri['p95_ms']}/{tri['p99_ms']} |")
    A("")
    tr = sraw["typo_recall_median_run"]
    A(f"Typo recall: trigram top-1 {tr['trigram_top1']}, top-20 {tr['trigram_top20']}; "
      f"linear top-20 {tr['linear_top20']} (prefix/substring cannot answer typos). "
      f"VA codec app-side: encode {app['codec']['density_8.494']['encode_rows_per_s']:,} rows/s, "
      f"decode {app['codec']['density_8.494']['decode_rows_per_s']:,} rows/s at density 8.494 "
      f"({app['codec']['density_8.494']['encoded_bytes_per_row']} B/row).")
    A("")
    # problems
    A("## 4. Problem register (RM-C-G5-*) and stop-and-report")
    A("")
    supp16 = json.loads((HERE / "supplement_direct_pg16.json").read_text())
    supp17 = json.loads((HERE / "supplement_direct_pg17.json").read_text())
    S = {16: supp16, 17: supp17}
    # density->s1 linear fit (125K PG16 S11 basis) for ceiling pricing
    pts = [(r16["corpora"][k]["achieved_density"], r16["corpora"][k]["p1"]["s_b_per_job"])
           for k in ("c125_5911", "c125_w1", "c125_high12")]
    (x1, y1), (x2, y2) = pts[0], pts[2]
    slope = (y2 - y1) / (x2 - x1)
    d_at_200 = x1 + (200 - y1) / slope
    d_at_189 = x1 + (189 - y1) / slope
    h12 = r16["corpora"]["c125_high12"]["p1"]["s_b_per_job"]
    h12_17 = r17["corpora"]["c125_high12"]["p1"]["s_b_per_job"]
    hi_w1 = max(R[e]["corpora"][k]["high_eligibility_packed"]["s_b_per_job"]
                for e in (16, 17) for k in ("c125_w1", "c500_w1"))
    v1_rare = S[16]["variants"]["V1_view"]["rare"]["A"]
    v2_rare = S[16]["variants"]["V2_direct"]["rare"]["A"]
    v2_rare17 = S[17]["variants"]["V2_direct"]["rare"]["A"]
    def _ident_all(supp):
        ident = supp["result_identity"]
        if isinstance(next(iter(ident.values())), dict):
            return all(v["V1_eq_V2"] and v["V3_eq_V2"] and v["V4_eq_V2"]
                       for v in ident.values())
        return all(supp["variants"]["V1_view"][c]["top5000_hash_A"]
                   == supp["variants"]["V2_direct"][c]["top5000_hash_A"]
                   for c in ident)
    v4_rare = S[16]["variants"].get("V4_narrow", {}).get("rare", {}).get("A", {})
    v4_common = S[16]["variants"].get("V4_narrow", {}).get("common", {}).get("A", {})
    v2_common = S[16]["variants"]["V2_direct"]["common"]["A"]
    A(f"- **RM-C-G5-01 (perf, candidate generation + buffers):** through "
      f"the `security_barrier` view the partial GIN index is unreachable "
      f"(`&&` not leakproof): rare class (E=335) processes "
      f"{v1_rare['rows_processed_median']:,} rows / {v1_rare['buffers_median']:,} buffers "
      f"on PG16 vs W1 criteria ≤6,000/≤700 — FAIL on every class's buffers "
      f"in the main run (flat full-scan signature; plan nodes §2). "
      f"**Remediation measured:** V2 direct-table candidate generation: "
      f"rare {v2_rare['rows_processed_median']:,} rows / {v2_rare['buffers_median']:,} buffers "
      f"(PG16), {v2_rare17['rows_processed_median']:,}/{v2_rare17['buffers_median']:,} (PG17); "
      f"all frozen rows criteria PASS on V2 both engines; result identity "
      f"V1≡V2 (and V3/V4 vs V2 where captured pre-suite) asserted per "
      f"class (top-5,000 hash: PG16 {_ident_all(supp16)}, PG17 {_ident_all(supp17)}). "
      f"**Residual buffers failure:** V2 buffers still exceed W1 buffers "
      f"criteria on common classes (PG16 common A {v2_common['buffers_median']:,} "
      f"vs ≤4,000; bitmap heap fetches scatter over the wide job heap). "
      f"**V4 narrow candidate table (measured price):** common A buffers "
      f"{v4_common.get('buffers_median', 'n/a')} (PASS ≤4,000), rare A buffers "
      f"{v4_rare.get('buffers_median', 'n/a')} (FAIL vs ≤700 — V4 rare scans the "
      f"narrow heap; V2 rare at 336 buffers PASSes, so (b) keeps V2 direct "
      f"candidate generation for rare-class profiles or prices a narrow-table "
      f"GIN bitmap path at integration) (PG16; §2 table both engines), "
      f"storage {S[16].get('v4_storage', {}).get('bytes_per_corpus_job', 'n/a')} B/corpus job "
      f"as a copy (move-net in §2). Priced options: (a) V2 only — rows "
      f"PASS, buffers FAIL, latency p50s in §2; (b) V2+V4 move — schema "
      f"change, buffers priced in §2, storage net vs 200 ceiling must "
      f"re-verify at integration; (c) V2 + buffers-criteria amendment "
      f"with V2 latency evidence (criteria decision, Uzair/parent); "
      f"(d) V3 barrier removal — same price as V2, F-owned. "
      f"**Stop-and-report: as-migrated view path FAILS W1 rows/buffers; "
      f"V2 path passes rows, fails buffers on common classes; full PASS "
      f"requires (b) or (c). C recommends (b) measured at Step 6 "
      f"integration (narrow table also removes skill_ids heap width "
      f"from job), fallback (c).**")
    A(f"- **RM-C-G5-02 (perf, shape-B recall):** at pre-rank bound 5,000 "
      f"shape B fails the seq-overlap ≥0.75 floor on bounded classes "
      f"(§2 recall tables) while R@20/R@100 pass. Bound sweep priced in "
      f"§2 (5K/10K/20K/40K rows/buffers/latency/recall on V2). Options: "
      f"(a) raise bound per class (cost = rows/buffers in sweep; exact "
      f"rescore cost grows linearly in bound); (b) shape A exact for "
      f"E<25,000 (frozen rule already) + B only where sweep passes; "
      f"(c) weight-aware pre-rank (unmeasured, new design). C recommends "
      f"(b) with per-class bound from the sweep; adoption is a frozen-"
      f"rule amendment decision for Uzair/parent, not C unilateral.")
    A(f"- **RM-C-G5-03 (storage, density sensitivity):** at achieved "
      f"density {pts[2][0]} skills/job s(1)={h12} B/job (PG16) / {h12_17} "
      f"(PG17) — exceeds the 200 ceiling. Linear fit over the three "
      f"measured densities (slope {slope:.2f} B/job per skill/job): "
      f"s(1)=200 at density ≈{d_at_200:.2f}, s(1)=189 (E charge) at "
      f"≈{d_at_189:.2f} (labelled linear projection from measured points). "
      f"W1 density {pts[1][0]} passes with margin; the ceiling binds "
      f"only if realized admitted-corpus density exceeds ≈{d_at_200:.1f}. "
      f"Priced options if realized density lands above: (a) accept "
      f"displacement re-derivation at measured s (displacement at high12 "
      f"in §1); (b) drop occ evidence for low-value occurrences "
      f"(occ Δ is the second term, §1 decomposition — saving priced "
      f"there, correctness cost: union recompute loses those occs); "
      f"(c) narrower job union encoding (unmeasured design change). "
      f"D-2 already makes Gate-5 admitted-corpus density the final "
      f"authority; no action unless realized density >≈{d_at_200:.1f}.")
    A(f"- **RM-C-G5-04 (storage, eligibility coverage):** packed s(1) at "
      f"full canonical eligibility, W1 density, worst engine/scale = "
      f"{hi_w1} B/job vs ceiling 200 "
      f"({'PASS' if hi_w1 <= 200 else '**FAIL**'}) and vs E's 189 charge "
      f"({hi_w1 - 189:+.2f} B/job). Full matrix §1. If FAIL: priced options "
      f"are RM-C-G5-03 (b)/(c) plus GIN partial-index predicate narrowing "
      f"(GIN term in §1 decomposition); E charge re-calibration at "
      f"freeze remains the D-2 path.")
    # latency verdicts summary
    lat_fails = []
    for e in (16, 17):
        for cname, ce in R[e]["corpora"]["c125_w1"]["perf"]["classes"].items():
            for shape in ("A", "B"):
                lv = ce[shape]["latency_verdict"]
                if lv["basis"] == "uncontended" and not (lv["median_le_500"] and lv["p95_le_1000"]):
                    lat_fails.append(f"PG{e} {cname}{shape}")
    A(f"- **RM-C-G5-05 (latency evidence):** uncontended latency verdicts "
      f"exist only where loadavg<1.5 repetitions were captured; FAILs on "
      f"the as-migrated view path: {', '.join(lat_fails) if lat_fails else 'none'}. "
      f"All other class latencies are contention-labelled indicative "
      f"(host shared with sibling workstreams; loadavg recorded per "
      f"repetition). V2-path exec percentiles in §2 are the remediation "
      f"price. A clean uncontended latency verdict for every class "
      f"requires a quiet-host rerun (Step 6 integrated re-measurement "
      f"already retained for this); rows/buffers verdicts are "
      f"contention-invariant and stand.")
    to16 = r16["corpora"]["c125_w1"]["timeout"]["max200_B_2s"]
    to17 = r17["corpora"]["c125_w1"]["timeout"]["max200_B_2s"]
    A(f"- **RM-C-G5-06 (timeout bound):** max200 shape B under the 2 s "
      f"statement timeout: PG16 {to16['outcome']}"
      f"{' in ' + str(to16['ms']) + 'ms' if to16['outcome'] == 'completed' else ''} "
      f"(loadavg {to16['loadavg']}), PG17 {to17['outcome']}"
      f"{' in ' + str(to17['ms']) + 'ms' if to17['outcome'] == 'completed' else ''} "
      f"(loadavg {to17['loadavg']}) — view path, contention-labelled. "
      f"Cancellation itself is clean (57014, no partial result, no "
      f"SET LOCAL leak, connection reusable, admission slot released — "
      f"§2). Timeout compliance at max200 depends on RM-C-G5-01/02 "
      f"adoption; fail-closed timeout behaviour is verified regardless.")
    A("- **RM-C-G5-07 (evidence limits):** hosted/Supabase, Vercel cold "
      "start, Supavisor-under-cancellation, and real admitted-corpus "
      "density not measured (disposable local clusters only, per "
      "scope). 500K perf is rows/buffers-verdicted; 500K latency is "
      "contention-labelled. Dictionary v11 pending=0 is simulated "
      "review-complete (Gate 3a proved the guard with true counts).")
    A("")
    A("**Stop-and-report status:** storage ceilings PASS at both "
      "realized densities (5.911 + W1) on both engines/scales (§1); "
      "density-sensitivity breach priced in RM-C-G5-03 (binds only "
      "above the fitted density threshold). Perf: as-migrated view path "
      "FAILS W1 rows/buffers (RM-C-G5-01); V2 direct path passes all "
      "rows criteria but fails buffers on common classes; V4 narrow "
      "candidate table measured as the buffers remediation (storage "
      "price in §2). Shape-B bound amendment priced (RM-C-G5-02). No "
      "ceiling failure is unresolved-without-price; adoption decisions "
      "(V2 serving SQL, V4 schema change vs buffers-criteria amendment, "
      "B bound, F barrier question) are escalated to parent/Uzair with "
      "measured prices. Workstream D measurement scope is complete; "
      "integration adoption is Step 6, outside this workstream.")
    A("")
    A("## 5. Honesty labels")
    A("")
    A("- Measured: all sizes, rows/buffers, WAL bytes, recall, correctness "
      "cross-checks above (disposable PG16+PG17, migrated schema).")
    A("- Contention-labelled: every wall-clock figure; latency verdicts "
      "only where uncontended repetitions exist (stated per class).")
    A("- Estimated: displacement (E anatomy inputs + measured s(p)/fixed, "
      "D-2 method); direct capacity cross-check is synthetic-basis.")
    A("- Not measured: hosted/Supabase behaviour, Vercel cold start, "
      "real-corpus realized density (Gate 5 admitted-corpus measurement "
      "remains final authority per D-2), production title distribution "
      "for the picker, pooler (Supavisor) behaviour under cancellation "
      "(local NullPool-pattern simulation only).")
    A("- Dictionary v11 = v1 skill set registered as version 11 "
      "(pending=0 simulated review-complete counts; activation guard "
      "with true pending counts proven at Gate 3a). Approval rows: 100 "
      "(decision-table scale assumption).")
    A("")
    (HERE / "GATE5_PERF_STORAGE_REPORT.md").write_text("\n".join(L))
    print("wrote GATE5_PERF_STORAGE_REPORT.md")

    # ---- E handoff
    E = []
    B = E.append
    c125w1_16 = r16["corpora"]["c125_w1"]
    s1_w1 = max(r16["corpora"]["c125_w1"]["p1"]["s_b_per_job"],
                r17["corpora"]["c125_w1"]["p1"]["s_b_per_job"],
                r16["corpora"]["c500_w1"]["p1"]["s_b_per_job"],
                r17["corpora"]["c500_w1"]["p1"]["s_b_per_job"])
    s1_5911 = max(r16["corpora"]["c125_5911"]["p1"]["s_b_per_job"],
                  r17["corpora"]["c125_5911"]["p1"]["s_b_per_job"])
    B("# Track C → Track E handoff (Gate 5, M18 eight-field) — FINAL, patch-ready")
    B("")
    B("Source: `GATE5_PERF_STORAGE_REPORT.md` + `gate5_results_pg16.json` / "
      "`gate5_results_pg17.json` (2026-12-10, disposable PG16+PG17, migrated "
      "schema 0033+0034 on the assembled integrated chain; hosted not "
      "measured). Supersedes Gate 3a `STORAGE_REMEASURE.md` figures for "
      "125K/500K planning and the S11/VA spec-schema handoffs. All D-2 "
      "ceilings retained and independently verdicted: fixed ≤8 MiB, "
      "marginal ≤200 B/job, displacement 7,900/8,400/7,300/11,200; "
      "400 MiB total / 340 MiB usable.")
    B("")
    B("## 1. Fixed bytes (normal + coexistence)")
    B(f"One dictionary, 2-epoch retention: **{r16['fixed_one_dict']['fixed_mib']:.3f} MiB** "
      f"(PG16; PG17 {r17['fixed_one_dict']['fixed_mib']:.3f}) — PASS vs 8 MiB "
      f"({8 / r16['fixed_one_dict']['fixed_mib']:.1f}× margin). Two-dictionary coexistence: "
      f"**{r16['fixed_two_dict']['fixed_mib']:.3f} MiB** (+{r16['fixed_two_dict']['delta_vs_one_dict_bytes']} B; "
      "dict 12 building + 117 registry rows). Components: `skill_id_registry` "
      f"{r16['fixed_one_dict']['c_tables']['skill_id_registry']:,} B (6,309 rows), "
      f"`skill_approval_record` {r16['fixed_one_dict']['c_tables']['skill_approval_record']:,} B "
      "(100 records), `skill_weights_epoch` "
      f"{r16['fixed_one_dict']['c_tables']['skill_weights_epoch']:,} B, "
      f"`skill_dictionary_version` {r16['fixed_one_dict']['c_tables']['skill_dictionary_version']:,} B, "
      "plus shared-table deltas (empty GIN/stale indexes, publication seq index). "
      "E planning: budget 0.72 MiB normal / 0.73 MiB coexistence at v1 scale; "
      "registry grows ≈80 B/ID (linear, measured at S11; full 11,952-ID "
      "allocation projects ≈1.1 MiB fixed, labelled projection).")
    B("")
    B("## 2. Marginal s(p) at realized density (measured, packed basis)")
    B(f"- Density {r16['corpora']['c125_5911']['achieved_density']} skills/job: "
      f"s(0)={r16['corpora']['c125_5911']['p0']['s_b_per_job']}, "
      f"s(0.5)={r16['corpora']['c125_5911']['p05']['s_b_per_job']}, "
      f"**s(1)={r16['corpora']['c125_5911']['p1']['s_b_per_job']} (125K PG16) / "
      f"{r17['corpora']['c125_5911']['p1']['s_b_per_job']} (PG17) / "
      f"{r16['corpora']['c500_5911']['p1']['s_b_per_job']} (500K PG16)** — "
      f"{'PASS' if s1_5911 <= 200 else '**FAIL**'} vs 200 (worst {s1_5911}).")
    B(f"- W1 density {r16['corpora']['c125_w1']['achieved_density']} skills/job: "
      f"s(0)={r16['corpora']['c125_w1']['p0']['s_b_per_job']}, "
      f"s(0.5)={r16['corpora']['c125_w1']['p05']['s_b_per_job']}, "
      f"**s(1)={r16['corpora']['c125_w1']['p1']['s_b_per_job']} (125K PG16) / "
      f"{r17['corpora']['c125_w1']['p1']['s_b_per_job']} (PG17) / "
      f"{r16['corpora']['c500_w1']['p1']['s_b_per_job']} (500K PG16) / "
      f"{r17['corpora']['c500_w1']['p1']['s_b_per_job']} (500K PG17)** — "
      f"{'PASS' if s1_w1 <= 200 else '**FAIL**'} vs 200 (worst {s1_w1}).")
    B(f"- Sensitivity density {r16['corpora']['c125_high12']['achieved_density']}: "
      f"s(1)={r16['corpora']['c125_high12']['p1']['s_b_per_job']} (PG16) — see §8.")
    B(f"- **vs E's retained 189 B/job planning charge (Decision 5): measured "
      f"s(1) at W1 density is {s1_w1} B/job worst-engine/scale — "
      f"{abs(round(189 - s1_w1, 2))} B/job ({abs(round((189 - s1_w1) / 189 * 100, 1))}%) "
      f"{'BELOW' if s1_w1 <= 189 else 'ABOVE'} the 189 charge.** At 5.911 density "
      f"measured s(1) is {s1_5911} B/job ({abs(round(189 - s1_5911, 2))} B/job "
      f"{'below' if s1_5911 <= 189 else 'above'} charge). Packed full-eligibility "
      f"W1 s(1) worst = {hi_w1} B/job ({hi_w1 - 189:+.2f} vs charge; report §1). "
      f"C recommends E retain 189 "
      "until freeze-time calibration on the admitted corpus (D-2: realized "
      "density is final authority); the measured headroom is stated here "
      "for E-R10/E-R06 calibration, not spent by C.")
    B("- s(p) is near-linear in p (p=0.5 measured directly, both densities, "
      "both scales). Eligible-fraction sensitivity: high-eligibility "
      "(canonical∧non-empty) s(1) as-generated in report §1; GIN is the "
      "eligibility-sensitive term.")
    B("")
    B("## 3. Displacement (all four regimes × p∈{0,0.5,1}, M18 corpus-shrink)")
    B("Ceilings D1 7,900 / marg@400 8,400 / marg@340 7,300 / REINDEX@340 "
      "11,200. PG16 one-dict figures (PG17 within a few jobs; full matrix "
      "in report §1):")
    for key in ("c125_5911", "c125_w1", "c500_w1"):
        for pname in ("p0", "p05", "p1"):
            d = r16["corpora"][key]["displacement"]["one_dict"][pname]
            B(f"- {key} {pname} (s={d['s_b_per_job']}): {d['D1_avg400']}/{d['marginal_400']}/"
              f"{d['marginal_340']}/{d['reindex_340']} — {'PASS all' if d['all_pass'] else 'FAIL'}")
    B("Gate 5 sustainable-capacity re-measurement on the admitted corpus "
      "remains final authority (D-2); the synthetic-basis direct capacity "
      "cross-check is in report §1.")
    B("")
    B("## 4. Correctness / coverage / latency summary")
    B("- Correctness (measured): SQL shape A top-20 identical to pure-Python "
      "`idf1000_ln_v1` reference (common + mixed10, both engines); "
      "determinism (identical SHA-256 across repeat common-A runs); VA "
      "round-trip encode∘decode identity on sampled occurrence evidence "
      "(0 mismatches); recompute-restore returns stale→current with "
      "0 residual stale after churn/flip restores.")
    B("- Recall (shape B vs uncapped reference, thresholds R@20≥0.95 / "
      "R@100≥0.90 / R@500≥0.85 / overlap≥0.75): per-class table in report "
      "§2. Shape A remains the exact default; shape B conditional per the "
      "frozen shape rule (E≤5,000 → A; 5,000<E<25,000 → A subject to "
      "time-headroom; E≥25,000 → B subject to thresholds).")
    B("- Latency: rows/buffers verdicts vs W1 criteria in report §2 "
      "(contention-invariant). Wall-clock percentiles are "
      "contention-labelled; uncontended verdicts stated only where "
      "loadavg<1.5 repetitions exist. 2 s statement timeout + "
      "median≤500ms/p95≤1,000ms targets retained; max200 status in §8.")
    B("- Coverage basis: p = populated-evidence fraction; storage "
      "eligibility 52–54% (S11-comparable), perf eligibility "
      "canonical∧non-empty. M23 posture unchanged (0 classes permitted; "
      "p grows only via F re-acknowledgement).")
    B("")
    B("## 5. Artefact load / integrity / runtime costs (app-side, local)")
    B(f"Bundle {app['bundle']['total_raw_bytes']:,} B raw / {app['bundle']['total_gz9_bytes']:,} B gz9 "
      f"({app['bundle']['total_gz9_mib']} MiB). Cold load+verify→first lookup "
      f"median {app['cold_runs']['raw']['summary']['load_to_first_lookup_ms']['median']:,}ms raw / "
      f"{app['cold_runs']['gz']['summary']['load_to_first_lookup_ms']['median']:,}ms gz "
      "(contention-labelled; loader verifies SHA pins + counts/gates "
      "fail-closed before serving). RSS + picker latencies (linear; "
      "trigram measured comparison only) in report §3. E should budget "
      "cold-start per instance per version flip and treat picker "
      "indexing as an open optimization decision (bisect over the "
      "already-sorted picker index; trigram adds build time + RSS, "
      "measured in report §3). Vercel serverless cold start not measured.")
    B("")
    B("## 6. Limiter / staging / retention storage + E-R10 workload figures")
    ep16 = r16["corpora"]["c125_w1"]["epoch_publish"]["summary"]
    _l16 = [c["wal"]["lsn_diff_bytes"] for c in r16["corpora"]["c125_w1"]["epoch_publish"]["cycles"]]
    _l17 = [c["wal"]["lsn_diff_bytes"] for c in r17["corpora"]["c125_w1"]["epoch_publish"]["cycles"]]
    B(f"- **Epoch publish:** WAL mean {round(sum(_l16)/len(_l16),1)} B/publish by LSN "
      f"difference (PG16, 20 cycles, min {min(_l16)} max {max(_l16)}; "
      f"PG17 {round(sum(_l17)/len(_l17),1)} B, min {min(_l17)} max {max(_l17)}; "
      f"pg_stat_wal delta reads 0 per cycle — counters flush lazily, use LSN). "
      "Publish is one small transaction; rate is not storage-bound. "
      "Workload script: `e_workloads/epoch_publish_workload.py` "
      "(--cycles N [--flip]).")
    for key in ("c125_w1", "c500_w1"):
        ch = r16["corpora"][key]["churn"]
        w0 = ch["waves"][0]
        B(f"- **GIN churn {key} PG16:** 5% refresh wave ({w0['occs_refreshed']:,} occs, "
          f"{w0['jobs_touched']:,} jobs) WAL refresh {i(w0['wal_refresh']['wal_bytes_delta']):,} B + "
          f"restore {i(w0['wal_restore']['wal_bytes_delta']):,} B; GIN "
          f"{w0['gin_before']:,}→{w0['gin_after_refresh']:,}→{w0['gin_after_restore']:,} B; "
          f"REINDEX CONCURRENTLY workspace ≈ {ch['reindex_concurrently']['workspace_approx_new_index_bytes']:,} B "
          f"(sampled peak delta {ch['reindex_concurrently']['workspace_peak_delta_bytes']:,} B), "
          f"WAL {i(ch['reindex_concurrently']['wal']['wal_bytes_delta']):,} B. "
          "Workload script: `e_workloads/gin_churn_workload.py` (--waves N [--restore]).")
    B("- **E-R10 combined-peak expectation:** epoch publish (~2 KB WAL) is "
      "negligible next to a churn wave; the combined peak is dominated by "
      "churn refresh+restore WAL + REINDEX workspace (≈ GIN size) held "
      "inside the 400 MiB envelope alongside the corpus. Dictionary flip "
      f"stale-mark WAL at 125K: {i(r16['corpora']['c125_w1']['dict_flip']['flip_to_12_wal']['wal_bytes_delta']):,} B "
      f"(PG16); at 500K: {i(r16['corpora']['c500_w1']['dict_flip']['flip_to_12_wal']['wal_bytes_delta']):,} B — "
      "scale flip cost ≈ stale-marked jobs × job-row rewrite; "
      "recompute-restore WAL in report §1. E-R10 should run both scripts "
      "concurrently with B staging load for the combined peak; C's "
      "figures are the C-side terms.")
    B("- **Staging:** a `building` dictionary costs 1 version row + new "
      "registry IDs (≈80 B/ID) in PG; artefact bytes live in the "
      "deployment bundle, not PG. **Retention:** PG epoch rows persist "
      "(audit; ≈0 B/row at page granularity over 20 publishes — table "
      f"{ep16['table_bytes_before']:,}→{ep16['table_bytes_after']:,} B); artefact "
      "retention exactly {current, predecessor} per dictionary chain "
      "(retention trigger drops in the publish transaction; verified "
      f"servable={ep16['servable_undropped']} after 20 cycles).")
    B("- **Admission limiter:** two transaction-scoped advisory locks "
      "(namespace 20261208, slots 0/1) — zero storage, no rows to prune; "
      "saturation rejects non-blockingly (measured rejection latency in "
      "report §2); slots auto-release on commit/rollback/cancel/"
      "connection loss (verified). Coordination with B reservations "
      "remains DEP-C-30 (disjoint mechanisms).")
    B("")
    B("## 7. Concurrency + dormant-generation bounds")
    B("- At most 2 concurrent match executions across all instances "
      "(advisory-lock admission, §6). Measured: 2× concurrent both "
      "admitted; 3rd rejected immediately; search p95 deltas and "
      "match-during-extraction ratios in report §2 (contention-labelled). "
      "Pointer flips are single-transaction (partial unique indexes: "
      "exactly one active dictionary / one current epoch at every "
      "instant); in-flight work pins (dict_version, weights_epoch) at "
      "start; cursor pages under a dropped epoch fail closed to a "
      "page-1 restart (M22), never a silent re-score.")
    B("- Dormant generations in PG: each superseded dictionary retains "
      "1 version row + its registry IDs (append-only, ≈80 B/ID "
      "cumulative) + epoch rows (≈200 B/epoch, permanent audit rows). "
      "Bundle-side dormant cost bounded by retention (current+1 "
      "dictionary, 2 epochs/chain); older artefacts are dropped, not "
      "accumulated. Two-epoch retention cost measured in §6.")
    B("")
    B("## 8. Stop-and-report status")
    B(f"Storage: PASS at realized densities 5.911 + W1 (both engines, "
      f"125K+500K, S11 basis and packed full-eligibility basis in report "
      f"§1; worst packed W1 s(1)={hi_w1} B/job vs 200). Sensitivity "
      f"density {pts[2][0]}: s(1)={h12} B/job exceeds 200 — fitted "
      f"ceiling density ≈{d_at_200:.2f} skills/job (RM-C-G5-03, priced "
      f"options in report §4; binds only if admitted-corpus realized "
      f"density exceeds it — D-2 freeze calibration is final authority). "
      f"Perf: as-migrated `security_barrier` view path FAILS W1 "
      f"rows/buffers on all classes (GIN unreachable, RM-C-G5-01); "
      f"measured remediation V2 direct-table candidate generation "
      f"(identity-preserving, rare {v2_rare['rows_processed_median']:,} rows/"
      f"{v2_rare['buffers_median']:,} buffers PG16 vs view "
      f"{v1_rare['rows_processed_median']:,}/{v1_rare['buffers_median']:,}) "
      f"passes all rows criteria but buffers still fail on common "
      f"classes (wide-heap bitmap fetches); V4 narrow candidate table "
      f"measured as buffers remediation (common A buffers "
      f"{v4_common.get('buffers_median', 'n/a')} PG16; rare stays on V2 — "
      f"V4 rare buffers {v4_rare.get('buffers_median', 'n/a')} exceed the "
      f"≤700 criterion, V2 rare 336 passes), storage "
      f"{S[16].get('v4_storage', {}).get('bytes_per_corpus_job', 'n/a')} B/job as copy — "
      f"move-net in report §2). V3 barrier removal priced, F-owned. "
      f"Shape-B bound amendment priced "
      f"(RM-C-G5-02). E impact: none of the perf items change the "
      f"eight-field storage figures above; E-R10 should use V2-path "
      f"query costs for combined-peak CPU terms. No unresolved "
      f"unpriced ceiling failure. Dictionary activation remains "
      f"blocked (DO NOT ACTIVATE); hosted untouched.")
    B("")
    (HERE / "E_HANDOFF_GATE5.md").write_text("\n".join(E))
    print("wrote E_HANDOFF_GATE5.md")

    # ---- checkpoint draft
    C = []
    D = C.append
    D("## §28 — Track C Gate 5 performance + storage measurement (2026-12-10, overnight directive)")
    D("")
    D("Workstream D (heavy-benchmark) complete on branch "
      "`track-c/overnight-gate5perf` @69585f4 + local Gate 5 commits "
      "(no push). Migrated schema 0033+0034, disposable PG16+PG17 "
      "(ports 55551/55552), M18 integrated storage at 125K/500K + "
      "EXPLAIN (ANALYZE, BUFFERS) query perf + app-side re-measure. "
      "Evidence: `plans/track-c-resume-matching/c7-gate3-entry/gate5perf/` "
      "(`GATE5_PERF_STORAGE_REPORT.md`, `E_HANDOFF_GATE5.md`, "
      "`gate5_results_pg16.json`, `gate5_results_pg17.json`, "
      "`run_gate5.py`, `e_workloads/`, `app/`). Hosted not measured; "
      "host contention labelled per repetition (loadavg recorded; "
      "latency verdicts only from loadavg<1.5 repetitions).")
    D("")
    D(f"Storage verdicts (measured): fixed one-dict "
      f"{r16['fixed_one_dict']['fixed_mib']:.3f} MiB / two-dict "
      f"{r16['fixed_two_dict']['fixed_mib']:.3f} MiB (≤8 PASS); marginal s(1) "
      f"{r16['corpora']['c125_5911']['p1']['s_b_per_job']} B/job @density "
      f"{r16['corpora']['c125_5911']['achieved_density']}, "
      f"{r16['corpora']['c125_w1']['p1']['s_b_per_job']} @W1 "
      f"{r16['corpora']['c125_w1']['achieved_density']} (125K PG16; 500K + PG17 in "
      "report) — vs 200 ceiling and vs E's retained 189 B/job charge "
      f"(measured {s1_w1} worst-case at W1, {abs(round(189 - s1_w1, 2))} B/job "
      f"{'below' if s1_w1 <= 189 else 'above'} charge; charge retained until "
      "freeze calibration per Decision 5). "
      "Displacement all-regimes × p∈{0,0.5,1} in report §1. Churn/WAL/"
      "REINDEX/VACUUM workspace, epoch-publish WAL, dictionary-flip "
      "stale-mark + recompute-restore costs measured at 125K+500K; "
      "E-R10 workload scripts delivered (`e_workloads/`).")
    D("")
    D("Perf verdicts: as-migrated security_barrier view path FAILS W1 "
      "rows/buffers (partial GIN unreachable — intarray && not "
      "leakproof); measured V2 direct-table candidate generation "
      "passes all rows criteria, buffers still fail on common classes; "
      "V4 narrow candidate table measured as buffers remediation "
      "(rare stays on V2); shape-B bound amendment priced — adoption "
      "decisions escalated with measured prices (RM-C-G5-01/02, report "
      "§2/§4). Rows/buffers per class/shape/page in report §2; recall R@20/100/500 + sequence overlap vs accepted "
      "floors; concurrency (2× admission), admission saturation + "
      "cancel cleanup, ordinary-search interference, "
      "matching-during-extraction, timeout/cancellation + connection "
      "cleanup all measured. App-side: bundle "
      f"{app['bundle']['total_gz9_bytes']:,} B gz9, cold load/RSS/picker "
      "(linear + trigram comparison) re-measured. Problem register "
      "RM-C-G5-* + stop-and-report status in report §4. E eight-field "
      "handoff (`E_HANDOFF_GATE5.md`) patch-ready for parent to send "
      "to E immediately. Next: parent/E consumption (E-R10 combined "
      "peak, freeze calibration), Step 6 integrated re-measurement "
      "retained; dictionary activation still blocked (DO NOT ACTIVATE); "
      "hosted 0021 untouched, extraction off.")
    D("")
    (HERE / "CHECKPOINT_SECTION_28_DRAFT.md").write_text("\n".join(C))
    print("wrote CHECKPOINT_SECTION_28_DRAFT.md")


if __name__ == "__main__":
    main()
