# Gate 5 integration verification (X3 + X4 + end-to-end)

Overnight directive §9. Verdicts and evidence:
`GATE5_INTEGRATION_REPORT.md`. Checkpoint §33 draft:
`CHECKPOINT_33_DRAFT.md`. Register delta: `REGISTER_DELTA.md`.

## Contents

- `run_gate5int.py` — Gate 5 harness (PIN-01, V1-01…04,
  X3-01…13, X4-00…08, E2E-01…14 + E2E-10b). Disposable
  PG16 :55591 / PG17 :55592, synthetic data only, integrated
  chain (E 0025 → B 0026…0035 → F → C 0033/0034 → C
  provisional 0035). `--skip-x3` / `--skip-v1` are debug fast
  paths only; evidence runs are full.
- `run_regression.py` — merged-tree regression repeat on the
  integrated chain (DB segments A/B/C; Gate 3c 40; M24 matrix
  121), wrapping `overnight-merge/` runners with Gate 5
  ports/scratch/chain.
- `results_pg16.json`, `results_pg17.json` — Gate 5 harness
  results (41/41 both engines).
- `v1_fresh_partition.json` — V1 fresh-partition (seed
  20261210) simulated-metrics record.
- `merged_db_results_pg{16,17}.json`,
  `gate3c_results_pg{16,17}.json`,
  `matrix_results_pg{16,17}.json` — regression repeat results
  (harness JSONs also refresh their home directories).

## Reproduction

```
~/workspace/jobindex-q22/venv/bin/python run_gate5int.py --engine both
~/workspace/jobindex-q22/venv/bin/python run_regression.py db --engine both
~/workspace/jobindex-q22/venv/bin/python run_regression.py harnesses --engine both
```

Scratch (disposable): `~/workspace/jobindex-q22/gate5int-scratch/`.
Local commits only; no push. Hosted untouched.
