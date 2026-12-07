# WIP STATUS — Track B evidence preservation snapshot (2026-12-08)

**Status: WORK IN PROGRESS — preservation snapshot, not a gate verdict.**
Prompt: JI-PROMPT-2026-12-08-01 (distributed limiter + extraction performance).
Snapshot taken 2026-12-07T21:11:45Z (2026-12-08 02:41 IST) from
`~/workspace/jobindex-q22/integration/evidence/distributed-limiter-2026-12-08/`
onto branch `track-b/gate1b-b1-2026-12-08` (base `0ccba171…`, milestone B1).
Milestone preservation ≠ track completion. PERF-06/07/08 remain OPEN.
**Gate 1B domain/mechanism decision: pending Uzair.**
Hosted behaviour is NOT measured anywhere in this tree (M29); all Gate 3
numbers below are local disposable PG16 on a contended cell unless labelled
otherwise. Fetch in Gate 3 harnesses is in-memory (zero HTTP latency); real
tasks add listing HTTP + limiter waits.

## What this snapshot contains

- `gate0/` — baseline pin verification (Gate 0), incl. raw API responses.
- `gate1a/` — limiter prototype + correctness bench (11/11 pass, PG16/17).
- `gate1b/` — quota-domain evidence (78/78 platforms), Gate 1B selection
  document, coordination notes (Tracks C/D/E/F), enrichment contract draft,
  throughput model + outputs, B1 preservation milestone record.
- `gate3/` — Gate 3 Step 1 measurement harnesses and results (see below).
- Excluded from this snapshot: `gate3/__pycache__/*.pyc` (2 files, bytecode)
  and `gate1b/b1_paths.bin` (NUL-delimited B1 push manifest, not evidence).

## Gate 3 Step 1 — measured findings (isolation run complete)

Sources: `gate3/gate3_analysis.json`, `gate3/gate3_isolation_results.json`,
`gate3/gate3_iso.log`. Phase-isolation run completed; analysis written.
Dedup was excluded from the isolation persist loops and modelled separately
from dedup micro-benchmarks; figures combining both are labelled estimated.

### Reserve insufficiency (measured + estimated)

Current reserve formula: `1.5 + 0.008 × postings` seconds.

| Board N | Formula reserve (s) | Measured persist+closure+commit, dedup excluded (s) | Measured + modelled dedup (s, estimated) |
|---|---|---|---|
| 140 | 2.62 | 0.215 | 1.9 |
| 1,500 | 13.5 | 20.49 | 1,112.9 |
| 5,000 | 41.5 | 37.68 | 9,333.3 |
| 10,000 | 81.5 | 36.79 | 27,447.9 |

- Measured: at N=1,500 the formula under-reserves even with dedup excluded
  (13.5 s reserved vs 20.49 s measured).
- Estimated (dedup modelled as k·N², k_median = 3.23e-04 s/row): with dedup
  included the formula under-reserves by ~82× at N=1,500, ~225× at N=5,000
  and ~337× at N=10,000. Dedup alone reaches 15 s at N≈216 (k-range
  176–413, estimated).
- Dedup per-job cost (measured, micro-benchmark medians): 0.0123 s @140,
  0.728 s @1,500, 1.859 s @5,000, 2.741 s @10,000. One @10,000 repetition
  measured 12.74 s/job under a contention spike; the model uses the median k.
- Largest board fitting a single-task refresh (estimated from fits):
  n_max ≈ 881 with dedup excluded; n_max ≈ 91 with dedup included.
- Pagination does not fix the dedup term (estimated): modelled final-segment
  totals incl. dedup are 368.7 s @1,500, 934.3 s @5,000, 1,403.7 s @10,000.
- Refresh totals ex-dedup (measured): 22.25 s @1,500, 41.08 s @5,000,
  39.25 s @10,000. Closure stays sub-second (≤0.80 s measured);
  load-existing isolated medians 1.53 s / 1.79 s / 2.22 s.
- Calibration: local 140-job reproduction runs at 0.624× the recorded
  2026-12-07 basis and 3.102× the CI S1 run 47900828363 timing (measured
  ratios; cell contention differs across environments).

### Quiet rerun — attempt 1 FAILED; attempt 2 in progress at snapshot time

- Attempt 1 (`gate3/gate3_quiet.log`, 2026-12-07T21:06Z): **FAILED** with
  `AssertionError` at `tests/benchmarks/figma_persistence.py:273`
  (`assert (run.jobs_new, run.jobs_unchanged) == (0, 140)`), raised via
  `gate3_quiet.py:100` (`await figma_measure(engine)`). Results file held
  zero rows at failure time. Disposition of this failure is pending.
- Attempt 2 (`gate3/gate3_quiet2.log`, started 2026-12-07T21:09Z) was
  **still running when this snapshot was taken**; the staged
  `gate3_quiet2.log` / `gate3_quiet_results.json` are point-in-time partial
  copies. Completed so far in attempt 2 (measured):
  - `quiet/calibration-figma140`: 4 passes complete, no error
    (persistence-initial total 7.41 s; enrichment-initial 10.87 s).
  - `quiet-std-1500` initial total 40.11 s and identical total 18.12 s,
    dedup excluded (harness stub), both `within_15s=false`.
  - Load averages during attempt 2 were 13.3–15.5 — the cell was heavily
    contended, so the "quiet" condition was **not** achieved; treat these
    numbers as contended-cell measurements, not quiet baselines.
  - Remaining attempt-2 scenarios (large-description variant,
    full-identical-1500 with dedup) had not completed at snapshot time.

## Next steps (in order)

1. Disposition the attempt-1 AssertionError and complete/accept the quiet
   rerun evidence (attempt 2 final results supersede the partial copies here).
2. Write the B2 report (Gate 3 Step 1 findings + reserve/dedup disposition).
   B2 is **not written** yet.
3. Update checkpoint §40.
4. Push #2: B2 report + final quiet-rerun results onto this branch.
5. Gate 1B decision by Uzair gates Gate 2/2B implementation work.

Nothing in this snapshot authorises hosted changes, extraction activation,
publication approvals, or merges into `main` / `final-backend-integration`.
