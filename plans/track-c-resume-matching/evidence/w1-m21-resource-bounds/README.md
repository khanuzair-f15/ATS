# W1 — M21 Computational-Bounds Prototypes (Track C, JI-PROMPT-2026-12-08-05)

Schema-free Gate-1-input workstream. Disposable prototypes only: no repo code,
no branch, no download, no hosted/Supabase access. All numbers are
**disposable-PG16-local**; hosted performance is **not measured** (Track B M29
evidence separation).

## Environment (measured)

- PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1), scratch cluster at
  `/tmp/trackc-w1-pg` (port 55441, `shared_buffers=256MB`, `work_mem=16MB`,
  `max_parallel_workers_per_gather=2`), stopped after the run.
- Host cell: 1.5 shared CPUs, 6 GiB shared memory. **Load average during
  measurement was 5–10** (concurrent Track B/E workstreams on the same cell).
  Absolute wall times are therefore inflated several-fold versus an
  uncontended machine and vary run to run (e.g. common shape A runs:
  979–2,561 ms). Rows-processed and buffer counts are hardware-independent
  and are the primary basis for the recommended Gate 1 criteria; times are
  reported with this caveat and must be re-measured at Gate 4/5.
- References applied (read as text before prototyping):
  `monitor-explain-analyze`, `query-partial-indexes`, `data-pagination`,
  `conn-pooling`, `conn-prepared-statements`, `query-index-types` from
  `~/workspace/custom-skills/supabase_postgres_best_practices/references/`.

## Corpus (synthetic, seed recorded)

Generator: `scripts/gen.py`, **seed 20261208**.

- 125,000 jobs; 112,618 eligible (90.1% `open` + canonical +
  provenance-current); mean 8.52 skills/job (bands 4.26/8.38/13.92 mixed
  30/45/25 with Gaussian spread, clipped 0–30).
- Skill universe 14,000. Popularity Zipf-like `1/(r+5)^0.95` for ranks ≥21;
  top-20 cross-cutting skills use partially-nested inclusion (85% shared
  latent factor) so the top skill sits in 24.7% of eligible jobs while the
  union {1,2,3} yields 31,622 candidates — matching the investigation's
  measured 31,042 @125K (independent sampling cannot satisfy both numbers;
  real corpora have correlated commons).
- Weights: `w = round(1000·ln((E+1)/(df+1)) + 1000)` over eligible df
  (IDF×1000 smoothed, integer; min df in corpus = 3, no df=0 skills — the
  zero-df case was tested with a synthetic dictionary row, see RESULTS §6).
- Schema (`scripts/schema.sql`): `jobs(id, status, is_canonical, sort_at,
  skill_ids int[], skill_count, provenance_current)`, `weights(skill_id,
  weight, df)`; partial GIN `gin__int_ops` on `skill_ids` WHERE
  `status='open' AND is_canonical AND provenance_current` (intarray
  extension); heap 15 MB, GIN 4,624 kB.

## Query classes

| class | user skills | candidates E | bounded |
|---|---|---:|---|
| common | {1,2,3} (3 highest-df) | 31,622 | true |
| mixed10 | {21,45,90,180,350,700,1200,2000,3200,5000} | 8,925 | true |
| rare | {1018,1060,1091} (df ≈0.096% each) | 317 | false |
| single | {1} | 27,787 | true |
| max200 | {1..200} | 103,157 | true |

Investigation comparison (measured, -03): mixed 5,854 / common 31,042
candidates @125K. This corpus: mixed 8,925 (same order; my mixed set spans
ranks 21–5000) / common 31,622 (+1.9%). Warm local matching in the
investigation was 17 ms mixed / 97 ms common on its own disposable setup;
this run's absolute times are not comparable (contended 1.5-CPU cell, wider
synthetic rows) — rows/buffers are the transferable quantities.

## Files

- `RESULTS.md` — tables per class/shape, recall, timeout/cleanup verdict,
  interference deltas, recommended Gate 1 numeric criteria, shape decision.
- `explain/*.txt` — `EXPLAIN (ANALYZE, BUFFERS)` text per class×shape
  (optimized scoring) + deep-page keyset plan.
- `bench_results.json` — machine-readable metrics (primary, optimized
  scoring: intarray intersection + weights join).
- `bench_results_naive.json` — rejected implementation pattern (per-row
  correlated scoring subqueries), kept as evidence of its cost.
- `interference.json`, `base_*.txt`, `load_*.txt`, `load2_*.txt` — pgbench
  search-interference runs.
- `timeout_session.out`, `timeout_fifo_session.out` — cancellation/cleanup
  session transcripts.
- `score_checks.txt` — hand-computed score verification (guard boundary,
  zero-df).
- `scripts/` — generator, schema, query shapes, benchmark and load scripts.
- `MANIFEST.sha256` — SHA-256 of every file above.

## Reproduction

```bash
su postgres -c "/usr/lib/postgresql/16/bin/initdb -D /tmp/trackc-w1-pg/data -U postgres --auth=trust"
# append port/socket/shared_buffers settings (see RESULTS §1), start cluster
python3 scripts/gen.py            # writes /tmp/trackc-w1/{jobs,weights}.csv
psql -f scripts/schema.sql
python3 -u scripts/bench2.py      # primary benchmark
```

## Limitations (stated plainly)

1. Synthetic distribution: Zipf + nested-commons approximation, not real
   posting text; skill co-occurrence beyond the top-20 nesting is
   independent. Recall and candidate counts are distribution-sensitive.
2. Disposable local only, contended 1.5-CPU cell: absolute times inflated;
   hosted/cold behaviour **not measured**.
3. Rows are narrower than production `job` rows (no tsvector, no wide
   text columns); buffer counts will scale up on the real schema. Criteria
   are therefore expressed with headroom factors and a Gate 4/5
   re-measurement duty.
4. Search interference uses tsvector-free proxy queries (indexed
   `ORDER BY sort_at DESC LIMIT 20`, light and GIN-filtered heavy variants),
   not the real `/v1/jobs` relevance path.
5. Pool behaviour is a local simulation (reused psql connections +
   fresh-connection NullPool pattern); the Supabase pooler leg is
   **not measured**.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/w1-m21-resource-bounds`: W1 — M21 Computational-Bounds Prototypes (Track C, JI-PROMPT-2026-12-08-05).

### Files contained in this directory

- `MANIFEST.sha256`
- `README.md`
- `RESULTS.md`
- `bench_results.json`
- `bench_results_naive.json`
- `interference.json`
- `load2_heavy.txt`
- `load2_match.txt`
- `load_heavy.txt`
- `load_match.txt`
- `score_checks.txt`
- `timeout_fifo_session.out`
- `timeout_session.out`

### Subdirectories and their responsibilities

- `explain/` — see its README.md
- `scripts/` — see its README.md

### Interfaces

Documents and evidence consumed by the Track C coordinator and Gate 6 integration; no runtime interface.

### Configuration

No configuration; contents are records. Reproduction commands, where applicable, are in the individual reports/scripts.

### Operation

Read-only records. Scripts in this tree, where present, run only against disposable local databases (loopback).

### Testing

Evidence is verified by re-running the recorded harness/script against a disposable database and comparing the recorded result files; see the folder's reports.

### Dependencies

Depends on the Track C code at the recorded commit and, for measurement folders, disposable PostgreSQL 16/17 clusters.

### Known limitations

- Contents reflect the Track C baseline at commit `69585f4`
  (2026-12-10); sibling workstream changes land through Gate 6
  integration and are not reflected here until merged.
- Hosted/production behaviour is not measured by anything in this
  directory; all database evidence is local/disposable.

### Change history

- 2026-12-10: directory record added by Track C Workstream F README
  audit (baseline `69585f4`); pre-existing content above is
  unchanged.
