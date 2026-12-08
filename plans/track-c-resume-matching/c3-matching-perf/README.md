# C3 — Matching performance (JI-PROMPT-2026-12-08-07 / C3)

Worktree `track-c/c3-matching-perf` from `2b99601`. Disposable PG16 only
(harness 127.0.0.1:55436, database `trackc_c3_20261208`); hosted not
measured. Thresholds untouched: R@20≥0.95, R@100≥0.90, R@500≥0.85,
capped-sequence overlap≥0.75; median ≤500 ms / p95 ≤1,000 ms binding;
2 s statement timeout.

## Contents

- `proto_prerank.py` / `proto_results.json` — Python pre-rank design
  evaluation (B, B-wide, B-mw, B-strat) on frozen + alternate seeds,
  W1 five classes + broader candidate sets.
- `proto_guarded.py` / `proto_guarded_results.json` — guarded B-wide
  (rare-skill union) + width sensitivity.
- `bench_c3.py` / `bench_c3_results.json` — PG16 benchmark: Shape A
  exactness vs Python reference, rows/buffers via
  EXPLAIN (ANALYZE, BUFFERS), times with host load recorded.
- `C3_REPORT.md` — findings, verdicts, quota-class proposal if needed.

## Reproduce

```bash
~/workspace/jobindex-q22/venv/bin/python proto_prerank.py
~/workspace/jobindex-q22/venv/bin/python proto_guarded.py
JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55436/trackc_c3_20261208 \
  ~/workspace/jobindex-q22/venv/bin/python bench_c3.py --load-db
```
