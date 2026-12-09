# Phase D Benchmark Refresh under B24 Union Semantics (B25)

**Prompt:** JI-PROMPT-2026-12-08-01. **Code under test:** B24
`6fb4696` (full duplicate-component union with signature-grouped
scoring, §39.26). **Environment:** disposable PostgreSQL 16.16
(port 55470) + 17.12 spot (port 55471), migration chain to 0030,
local VM; hosted NOT measured. **Method:** each segment in a
fresh subprocess (independent invocation; index construction
charged per invocation). Segment durations are in-process persist
times (`duration_s`); subprocess startup excluded from segment
durations, included in totals.

## Why this refresh

B20's reserve coefficients — including the pairs term
`0.001·pairs`, still pending Uzair approval as a material
operating-point change — were fitted under first-match union.
B24 changed the duplicate-dense cost profile (full-component
union, neighbours scored once per signature). This refresh
re-validates the re-derived reserve

R = 1.25 × (1.0 + 0.0045·S + 0.00047·N +
T·(0.005 + 0.0000006·N + 0.001·pairs))

against the 12 s reserve ceiling and 15 s task budget under B24
semantics. Coefficient changes are reported only; adoption
returns to Uzair.

## Results (all finalized, exact job counts)

| Run | PG | Segments | Median s | p95 s | Max s | Worst measured/reserve | Segments > reserve | Peak RSS MB |
|---|---|---|---|---|---|---|---|---|
| duplicates 5,000 (bench2 refresh) | 16 | 16 | 2.02 | 2.65 | 3.47 | 0.30 | 0 | 112 |
| duplicates 10,000 (bench2 refresh) | 16 | 67 | 4.26 | 6.71 | 7.51 | 0.65 | 0 | 142 |
| duplicates 5,000 (bench2 refresh, spot) | 17 | 16 | 2.03 | 2.58 | 2.83 | 0.24 | 0 | 111 |
| initial 10,000 (control) | 16 | 45 | 1.67 | 2.55 | 2.85 | 0.28 | 0 | 139 |
| duplicates 10,000 initial (supplementary) | 16 | 449 | 1.17 | 2.22 | 3.12 | 0.27 | 0 | 139 |

Reserve maximum per run ≈ 11.83–11.90 s (≤ 12 s ceiling by
construction). Every measured segment is within its reserve,
the 12 s ceiling, and the 15 s task budget. Zero deadline
deferrals in the bench.py runs.

Method note: bench2 stages a unique-title board first
(in-process setup), then measures a second generation whose
titles collapse to 50 distinct values — a refresh into a
duplicate-dense state touching all postings. The supplementary
bench.py duplicates run is the B20-comparable initial
duplicate-dense ingestion.

## Reserve-bound verdict

**The pairs coefficient 0.001 still bounds measured times under
B24 union semantics; no upward adjustment is needed.** Worst
measured/reserve ratio across all duplicate-dense segments is
0.65 (bench2 duplicates 10,000); median ratios 0.10–0.37.
Headroom factor 1.5×–4.2× depending on scenario.

Comparison with B20 (first-match union, same reserve):
initial duplicates 10,000 improved from 458 segments /
median 1.77 s / max 8.12 s to 449 segments / median 1.17 s /
max 3.12 s. Signature-grouped scoring cut the worst segment by
~62% while unioning full components (strictly more union work
than first-match). The control is unchanged in character
(initial 10,000: 45 segments, max 2.85 s vs B20 42 / 4.46 s).

**Conservatism note (report only):** the coefficient is now
conservative — segment counts in duplicate-dense pools remain
high (449) because the pairs term shrinks segments (min 16)
even though measured cost per segment is well under reserve.
Lowering the coefficient (e.g. toward the fitted ~0.0003 that
would put the worst observed ratio near 1.0 on the initial-
duplicates run) would enlarge segments and cut invocation
count, but it is a material operating-point change requiring
Uzair approval; it is NOT adopted here. The binding worst case
remains the bench2 refresh shape (ratio 0.65), so any future
re-fit must be validated against refresh-into-duplicates, not
only initial ingestion.

## Memory

Peak RSS 139–142 MB at N=10,000 (baseline ≈77 MB from the B20
140-board run; segment-attributable ≈62–65 MB, at the 64 MB
target boundary as in B20). No change under B24.

## Environment incidents (recorded, not hidden)

- /tmp tmpfs (512 MB) filled during the first PG17 attempt;
  clusters were relocated to workspace disk and restarted.
  PG16 duplicate results were already persisted and unaffected.
- A VM/service restart interrupted the first supplementary
  bench.py duplicates run at 13 segments / 384 postings; the
  run was restarted cleanly from a truncated database. The
  interrupted partial state was discarded, not measured.

## Labels

All results: **measured, local disposable PG16/PG17, synthetic
boards**. Hosted: NOT measured. Integrated Step 6 verification:
outstanding. Pairs coefficient 0.001: bounds all measured B24
segments locally; still pending Uzair approval as a material
operating-point change (DEP-C-32 / SEC-18 remain open until
approved). Raw data: `phased_results2_b24_pg16.json`,
`phased_results2_b24_pg17.json`, `phased_results_b24ctrl_pg16.json`,
`phased_results_b24dup_pg16.json`; consolidated
`b24_bench_summary.json`.
