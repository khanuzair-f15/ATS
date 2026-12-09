# B24 addendum — PERF-2026-12-08-02 union-completeness fix

Fixes the residual recorded in this directory's README (B23): after
a canonical flip, untouched identical-title job A remained
unclustered because `_assign_dedup` unioned only the first match
(first-match-wins). The 0028 abort fix was already effective; this
is union completeness, not an abort recurrence.

## Fix (`src/jobindex/db/ingestion.py`)

- `_assign_dedup` now computes each touched job's full duplicate
  component — transitive closure over duplicate edges plus
  existing cluster co-membership — and unions the whole component
  via `_union_component` (generalized from `_union_clusters`).
  Every pool member duplicate-linked to any component member is
  pulled in, including members never touched by the ingest.
- The duplicate decision is unchanged: `is_duplicate_with_tokens`
  at threshold 0.85 (contract C-3). Sub-threshold pairs never
  link; no threshold or matching-semantics change.
- Gate C lock order preserved (job rows by id, then job_cluster
  rows by id, single ordered `SELECT ... FOR UPDATE` each);
  canonical ownership transfers to the deterministic
  `choose_canonical` winner; loser clusters deleted after all
  members move (no orphans).
- Performance: duplicate decisions depend only on (company,
  tokens, country, employment, city, remote), so neighbours are
  scored once per signature via the existing prefix-filtered
  inverted index and expanded by group — duplicate-dense pools
  stay linear instead of quadratic. Components already unioned
  in the same call are not re-unioned.

## Harness verdicts (D's `perf_repro.py`, logic untouched)

Disposable PG16 @55470 chain to 0030 (port-only /tmp adaptation,
as B23) — `perf_results_b24.json`; PG17 @55471 (native port) —
`perf_results_b24_pg17.json`. Identical verdicts both majors:

| PERF | Verdict | State |
|---|---|---|
| 2026-12-08-02 | **pass** | Committed; {A,B,C} one cluster, canonical C, exactly one canonical overall. Residual fixed. |
| 2026-12-08-03 (organic) | fail (harness criteria) | {A2,B} clustered — the only pair ≥0.85 (J=1.0). A↔A2/B score 0.75 and A2/B↔B2 score 0.80, below the 0.85 C-3 threshold, so A and B2 correctly stay unclustered. Harness all-4 expectation exceeds contract semantics; disposition recorded, threshold not chased. |
| 2026-12-08-03b | pass | Atomic union of two pre-existing clusters unchanged. |
| 2026-12-08-04 | pass | Greenhouse dedup invocation unchanged. |

## Suite results (disposable, chain to 0030)

- PG16: dedup-OPA 14/14 (11 existing + 3 new: untouched-identical
  pull-in, transitive chain 7/8/9/10-token completeness,
  sub-threshold 0.80 stays unclustered; reference partition
  updated to connected-components semantics). Combined
  dedup + greenhouse-ingestion + enrichment + staged +
  ingestion-generic: 63/63.
- PG17 spot: dedup-OPA 14/14; harness verdicts identical.
- `ruff`: 1 pre-existing S311 (seeded `random.Random` in the B15
  adversarial fixture); no new findings. Hosted not measured.

PERF-2026-12-08-02 residual: FIXED locally. PERF-03 organic:
threshold-scope disposition (C-3), not a defect under current
semantics. Integrated Step 6 re-run by D remains the closure
gate.
