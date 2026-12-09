# Step 6 PERF harness re-run on Track B Phase D candidate (B23)

Track D's `perf_repro.py` (integration/evidence/step6-2026-12-09/
coverage-perf-operator/) re-run unchanged in logic against Track B
candidate `6f233b4` (B18+B21+B22+B19/B20 merged) on disposable
PostgreSQL 16.16, 127.0.0.1:55470, db `jobindex_test_disposable`,
migrated to explicit `0030_staged_ingestion` (chain
0026→0027→0028→0029→0030). Only the hardcoded port was adapted
(55471→55470) in a /tmp copy; scenario logic and verdict criteria
untouched. Raw output: `perf_results_b23.json`.

## Verdicts (harness criteria, exact)

| PERF | Harness verdict | Mechanism adjudication |
|---|---|---|
| 2026-12-08-02 | fail (defect reproduced) | Commit ABORT fixed (committed=true, canonical flip to C correct, 0028 working). Residual: identical-title job A, never touched, remains unclustered — first-match-wins union pulls in only {B,C}; harness requires exactly one canonical overall. Finding for lead/D adjudication (matching-policy scope), not an abort reproduction. |
| 2026-12-08-03 (organic) | fail (defect reproduced) | Scenario pairs A↔A2 (Jaccard 0.75) and A2↔B2 (0.80) are below the production duplicate threshold 0.85 (contract C-3); only A2↔B (1.0) is a duplicate. All-4-clustered expectation cannot hold under current threshold semantics. |
| 2026-12-08-03b (two pre-existing clusters) | pass | Atomic union works: one survivor, 4/4 clustered, one canonical (B15 `_union_clusters`). |
| 2026-12-08-04 | pass | Greenhouse persist now invokes dedup (B19): 9001 clustered by the Greenhouse path; reverse generic path clusters all 3. |

PERF-02 abort mechanism and PERF-03 union mechanism are fixed on
this candidate; PERF-04 fixed. Two harness verdicts remain fail
for the adjudicated reasons above — recorded as findings, harness
not edited. G6/G7 closure needs lead/D disposition of the
first-match neighbourhood question (PERF-02 residual) and the
threshold-scope question (PERF-03 organic). Hosted not measured.

**B24 update:** the PERF-02 first-match residual is fixed
(union completeness) — see `ADDENDUM_B24.md`. PERF-03 organic
remains threshold-scope under C-3.
