# Track C overnight merge evidence

Merged-tree verification for the 2026-12-10 overnight merge
(checkpoint §32). Disposable PG16/PG17 only; hosted never touched.

- `MERGE_REPORT.md` — merge SHAs, conflicts, reconciliations,
  merge-induced defects (RM-C-MERGE-01..03), exact counts vs
  baselines, remaining xfails (none), open items.
- `run_merged_db.py` — DB verification on :55581/:55582, assembled
  chain incl. provisional 0035 (lifecycle asserted): segment A
  canonical db suite, B Gate 4 DB suite, C sec PG battery.
  `--only-a` selects a diagnostic subset of segment A.
- `run_merged_harnesses.py` — Gate 3c harness (40 checks) and
  Gate 3b M24 matrix (121 checks) on the merged 0035 tree.
- `merged_db_results_pg{16,17}.json`, `gate3c_results_pg{16,17}.json`,
  `matrix_results_pg{16,17}.json` — merged-tree results (supersede
  branch-local runs; canonical copies also in `gate3c/` and
  `m24-3b-full/`).
