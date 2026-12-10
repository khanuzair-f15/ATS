# Gate 2 T3 — Independent tests + matching prototypes

Track C Gate 2 workstream T3 (JI-PROMPT-2026-12-08-05): cursor codec,
NULLS LAST keyset, IDF weights, scoring shapes A/B, M21 re-measurement
and the global admission bound. Schema-free prototypes only; the
coordinator owns freeze/checkpoint/register updates and all commits.

## Purpose and responsibilities

Design records and benchmark evidence for the matching prototypes in
`src/jobindex/skills/matching/` and their tests in
`tests/skills/matching/`. Every number is labelled measured / estimated
/ not measured / simulated with its environment; hosted behaviour is
not measured anywhere in this folder.

## Files contained in this directory

- `README.md` — this file.
- `CURSOR_KEYSET_IDF_DESIGN.md` — bound-field enumeration, domain
  separation, W4 validation/restart mapping, NULL-aware keyset
  predicate, IDF bounds and rounding/versioning decisions.
- `ADMISSION_DESIGN.md` — ≤2 global match executions via two
  transaction-scoped advisory locks; 503 semantics; Track B coordination
  (provisional until DEP-C-30); M18 accounting.
- `M21_REMEASUREMENT.md` — disposable-PG16 re-run of the W1 benchmark
  subset with contention labels, per-class verdicts against the frozen
  criteria, and the 200-skill status.
- `bench_m21.py` — the re-measurement script (corpus load, EXPLAIN
  ANALYZE measurements, timeout/cleanup, interference, admission
  overhead).
- `bench_results_t3.json` — machine-readable output of `bench_m21.py`,
  including the Python shape metrics for the frozen corpus.

## Subdirectories and their responsibilities

None.

## How the components work

`bench_m21.py` generates the frozen 125K corpus via
`jobindex.skills.matching.shapes`, loads it into a fresh disposable
database, and measures both scoring shapes per W1 class with
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`. Rows processed is the sum of
Actual Rows × Actual Loops over all plan nodes (W1 definition); buffers
are shared hit+read at the top node. Host load is recorded around every
block so contended times are never presented as uncontended.

## Dependencies and interfaces

- Disposable PostgreSQL harness (Track E S8): PG16.15 on
  127.0.0.1:55436, fresh database per run; `intarray` extension for the
  GIN `gin__int_ops` index and `&` intersection operator.
- `JOBINDEX_DATABASE_URL` selects the disposable database.
- Accepted thresholds (binding, never lowered to fit prototypes):
  R@20 ≥ 0.95, R@100 ≥ 0.90, R@500 ≥ 0.85, capped-sequence overlap
  ≥ 0.75; median ≤ 500 ms, p95 ≤ 1,000 ms, 2 s statement timeout.

## Configuration

Benchmark session settings mirror W1: `work_mem=16MB`,
`max_parallel_workers_per_gather=2`. Corpus seed 20261208.

## Usage, development and testing instructions

```bash
JOBINDEX_DATABASE_URL=postgresql://postgres@127.0.0.1:55436/<fresh_db> \
  python bench_m21.py --out bench_results_t3.json
python -m pytest tests/skills/matching -m "not db"
JOBINDEX_DATABASE_URL=... python -m pytest tests/skills/matching -m db
```

## Known limitations and maintenance information

- Synthetic corpus (Zipf + nested commons, 3% NULL `sort_at`); recall
  and candidate counts are distribution-sensitive and must be
  re-proven at Gates 4/5 on the integrated corpus.
- Disposable-cell times are contention-inflated; rows/buffers are the
  transferable quantities. The 200-skill worst case stays UNRESOLVED
  until an uncontended measured pass.
- Production rows are wider than the synthetic schema; buffer counts
  will grow on the real schema.

## Change history

- 2026-12-08 — Folder created (Gate 2 T3): design docs, benchmark
  script and results.
