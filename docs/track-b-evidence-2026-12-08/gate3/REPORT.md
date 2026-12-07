# Gate 3 Step 1 — Persistence Cost-Model Measurements (M8)

**Prompt:** JI-PROMPT-2026-12-08-01 (approved with M22–M29), Track D.
**Gate 0:** PASSED — S1 run 47900828363 green at pin
`e17b5633cc5d720f7e91a4737274c40c62271520` (PG16+PG17). Step 2
(operating-point approval) still gates any staged implementation;
this report is measurements only. No repo code was changed.
**Date:** 2026-12-08. **Repo code measured:** local HEAD `42d1d16`
(code = `15754f5`), migration `0024_s7_coverage`.
**Supersession:** this Track D final report supersedes the lead
closeout draft of 21:34 UTC in this directory (corrections:
quiet-rerun attempt 2 was partial, not completed; the current
reserve does **not** cover measured ex-dedup persistence at 1,500
under contended-local conditions; least-contended paginated
segment evidence added).

## 0. Evidence labels and the one-paragraph result

Labels: **measured** (directly observed in a named run), **modelled**
(arithmetic over measured unit costs), **estimated** (anchored
extrapolation), **not measured**. Every local number is
**local-disposable PG16** on a contended shared-CPU cell (1.5 CPU;
load averages 3–19 during runs — per-run load recorded where the
harness captured it). Hosted (Supabase/Vercel) latency is
**not measured** (M29). Listing HTTP is in-memory (zero network
latency); real tasks add HTTP + limiter waits.

**Result:** the persistence *loop* is not the binding constraint at
scale — **deduplication is**. Measured refresh persistence
(excluding dedup) fits the 15s task budget up to roughly
1,100–1,600 postings on this contended cell (≈3,000–5,000
CI-anchored, estimated), and 500-posting paginated segments fit at
every measured size in least-contended runs. Modelled dedup
refresh cost (`k·N²`, k ≈ 0.9–4.9×10⁻⁴ s/row², contended-local)
alone crosses 15s at **≈176–413 postings** (≈309–727 CI-anchored,
estimated) and reaches ≈1,092s at 1,500 / ≈9,296s at 5,000 /
≈27,411s at 10,000 (median unit costs). Closure itself is cheap
(≤0.63s at 10,000 postings / 500 closes, measured);
`load_existing` is 0.4–2.2s at 1,500–10,000 (measured,
contention-dependent). The current reserve formula
`1.5 + 0.008·N` omits dedup entirely and misestimates the
ex-dedup term at both ends (§5).

## 1. Measured persistence results (per size / phase)

Method in brief (§6 for reproduction): real generic ingestion
(`ingest_listing`, detail_budget=0) against disposable PG16;
synthetic single-company boards, seed 20261208; standard
descriptions lognormal median ≈7.2KB (140-board: median 7,214 B,
mean 8,486 B, p90 14,917 B; Figma fixture mean 9,174 chars);
large variant median ≈35.5–35.9KB. Phase timing by harness
wrappers + SQLAlchemy cursor events (no repo change). Two run
families: **full** (real dedup) at 140, and **phase-isolation**
(dedup stubbed in harness only) at 1,500/5,000/10,000, each run
twice (isolation + quiet rerun); table uses **min-of-runs**
(least-contended) per cell, with the other run in the JSON.

### 1.1 Refresh (identical listing) — measured, dedup excluded except 140

| N | fetch+validate | persist loop | load_existing | normalize+hash | DB write | closure | commit | total ex-dedup | dedup |
|---|---|---|---|---|---|---|---|---|---|
| 140 (full) | 0.019 | 0.195 | 0.005 | 0.092 | 0.044 | 0.005 | 0.015 | 0.23 | **1.69 measured** |
| 1,500 | 0.71 | 17.21 | 0.26 | 8.39 | 4.40 | ~0.06 | 0.027 | 18.0 | modelled §2 |
| 5,000 | 3.20 | 37.59 | 0.41 | 16.26 | 12.10 | 0.07 | 0.017 | 40.9 | modelled §2 |
| 10,000 | 2.33 | 36.57 | 0.56 | 17.77 | 9.19 | 0.06 | 0.017 | 39.1 | modelled §2 |

Seconds, min-of-runs, local-disposable PG16, contended cell.
140 total incl. dedup measured: **1.91s** (two reps 1.96/1.85).
Per-posting ex-dedup refresh: 140→1.7ms, 1,500→12.0ms,
5,000→8.2ms, 10,000→3.9ms — non-monotonic because contention
varied (load 3–19); treat absolutes as contended upper bounds,
phase shares and scaling as primary evidence. Normalize+hash is
the largest ex-dedup phase at scale (≈45% of persist loop),
DB write second (≈25–30%).

### 1.2 Initial ingest (empty board) — measured, dedup excluded except 140

| N | total ex-dedup (min) | persist loop | normalize+hash | DB write | dedup |
|---|---|---|---|---|---|
| 140 (full) | 0.54 | 0.458 | 0.156 | 0.196 | 1.41 measured (total 1.94) |
| 1,500 | 40.1 | 36.89 | 9.29 | 19.32 | modelled ≈546 (½ refresh) |
| 5,000 | 81.5 | 75.10 | 15.61 | 43.98 | modelled ≈4,648 (½ refresh) |
| 10,000 | 78.8 | 71.57 | 18.20 | 36.52 | modelled ≈13,705 (½ refresh) |

Initial DB write ≫ refresh DB write (insert + GIN/trgm/tsv index
maintenance vs update). Initial dedup modelled at half the refresh
figure (candidate board grows 0→N; average B=N/2) — modelled, not
measured; the one attempted full 1,500 initial run exceeded 20 min
in dedup and was stopped (§3).

### 1.3 Closure and load_existing — measured

| N | churn1 closure (stale) | churn-close closure (closed) | load_existing isolated median | load_existing in refresh |
|---|---|---|---|---|
| 140 | 0.011s (7 stale) | 0 closes* | 0.011s | 0.005s |
| 1,500 | 0.294s (75) | 0.614s (75) | 1.53s | 0.26–0.40s |
| 5,000 | 0.593s (250) | 0.796s (250) | 1.79s | 0.41s |
| 10,000 | 0.625s (500) | 0.631s (500) | 2.22s | 0.56s |

\* Closure view requires `stale_since_at < now() − 72h`; churn-close
runs backdated stale jobs 96h (harness-only, disclosed) so closes
actually occur. Closure cost is dominated by fixed scans, not
close count (500 closes ≈ 75 closes in time). `load_existing`
EXPLAIN (10,500 rows): jobs Seq Scan+LockRows 188ms, occurrences
Bitmap Scan+LockRows 373ms (DB-side, warm, `gate3_explain_10000.txt`);
end-to-end isolated medians above include ORM materialization.
Final-task closure load after pagination (§1.5) is small.

### 1.4 Large-description variant — measured (dedup excluded)

| N | scenario | total | persist loop | normalize+hash | DB write |
|---|---|---|---|---|---|
| 1,500 | initial | 27.35 | 23.20 | 11.24 | 7.72 |
| 1,500 | identical | 17.23 | 15.66 | 11.52 | 1.56 |
| 5,000 | initial | 153.21 | 135.62 | 46.34 | 69.73 |
| 5,000 | identical | 144.26 | 131.18 | 93.80 | 17.00 |

Description median 35.5–35.9KB (≈5× standard). Normalize+hash
scales sublinearly-to-linearly with bytes (≈1.3× at 1,500,
≈3.4× at 5,000 vs standard identical, contention differs);
DB write is largely byte-insensitive (hash-only storage).
Description bytes do not change the operating-point conclusion;
they widen the normalize term the reserve must cover.

### 1.5 Paginated segments (500/page, dedup excluded) — measured

| N | segments | max segment (least-contended run) | final segment | final load_existing | final closure |
|---|---|---|---|---|---|
| 1,500 | 3 | 8.00s | 4.60s | 0.04s | 0.02s |
| 5,000 | 10 | 5.10s | 4.73s | 0.29s | 0.04s |
| 10,000 | 20 | 36.59s† | 33.09s† | 2.36s | 0.30s |

† 10,000 segments ran at load 12–18; the 5,000 run at load ≈3
(≈4.7s/segment) is the least-contended segment evidence.
`load_existing` grows with board size per segment
(10,000: 0.02s→2.36s across segments) — O(board) per segment,
O(N²/page) per board — but stays ≤2.4s at 10,000. Final-segment
closure load is **not** a deadline risk ex-dedup.

### 1.6 Calibration (140 postings, Figma fixture, Greenhouse path)

| source | environment | persist initial | persist identical | commit initial | total initial |
|---|---|---|---|---|---|
| Recorded basis 2026-12-07 | local disposable PG16 | 0.780s | — | 0.100s | — |
| This track, run 1 | local PG16, load low | 0.487s | 0.310s | 0.043s | 0.830s |
| This track, quiet rerun | local PG16, load 13–15 | 3.976s | 3.307s | 0.960s | 7.412s |
| CI S1 47900828363 (lead-supplied) | disposable CI PG16 | 0.157s | 0.077s | 0.010s | 0.248s |

Reconciliation (not averaged): all four use the same fixture, code
path and persist timer (`persist_greenhouse_posts` wrapper), so
differences are environment, not method: CI runner ≈3.1× faster
than this cell's quiet run 1 and ≈25× faster than the contended
quiet rerun; run 1 is 0.62× the 2026-12-07 recorded basis
(faster cell state that day). Commit varies most (fsync/IO
contention). The 0.78s basis remains a *conservative* local
calibration; CI shows the same code at 0.16s uncontended. Local
absolutes in §1.1–1.5 should be read with a ≈3× CI-speed divisor
as an estimate, and the quiet-rerun row as the contention ceiling.

## 2. Measured vs modelled — explicit separation

**Measured (full real runs):** all 140 figures; Figma calibration
rows; every ex-dedup phase at 1,500/5,000/10,000 (isolation runs
execute the real persist/closure/commit code; only
`_assign_dedup` is stubbed, in the harness process only);
`load_existing` isolated timings; closure timings incl. real
closes after disclosed 96h backdating; paginated segment timings
ex-dedup; dedup **unit costs** (real `_assign_dedup` over
100-job touched samples, 3 reps/board, cluster writes rolled
back): median per-touched-job **0.728s @B=1,500, 1.859s @B=5,000,
2.741s @B=10,000** (rep ranges in JSON; B=10,000 rep2 12.74s is a
load-19 outlier, median used).

**Modelled (arithmetic over measured unit costs):** full-refresh
dedup at ≥1,500 = N × unit(B=N): **1,092s @1,500; 9,296s @5,000;
27,411s @10,000**; initial dedup ≈ ½ refresh; per-segment dedup
= 500 × unit(B): 364s / 930s / 1,371s for final segments at
1,500/5,000/10,000; all "total modelled" figures; the
`k·N²` dedup law (k per-row: 8.8×10⁻⁵ @140 measured-full,
4.9×10⁻⁴ @1,500, 3.7×10⁻⁴ @5,000, 2.7×10⁻⁴ @10,000;
median 3.2×10⁻⁴). Model cross-check at 140: k-median predicts
6.3s vs measured 1.69s (overpredicts 3.7× — match-rate and
contention differences, §4); k is therefore reported as a range,
never a point.

**Estimated (anchored extrapolation):** CI-speed equivalents
(local ÷ 3.1, from §1.6 run-1 anchor); largest-board ranges in §5.

**Not measured:** §7 list (hosted latency, listing HTTP, dedup
full runs ≥1,500, PG17, multi-source contention, …).

## 3. Run disposition (including both quiet-rerun attempts)

- **Bench run 1** (`gate3_run.log`): killed by service restart
  (SIGTERM) during standard-1500. Calibration + 140 results
  flushed before the kill and retained.
- **Bench run 2** (`gate3_run2.log`): stopped by Track D after the
  1,500 initial run exceeded 20 min inside `_assign_dedup`
  (method pivot to phase isolation + unit-cost microbenchmark).
  Its database was dropped and drop-verified.
- **Isolation run** (`gate3_iso.log`): completed 1,500/5,000/
  10,000 (initial/identical/churn/churn-close, dedup microbench,
  paginated, EXPLAIN); database dropped, verified.
- **Quiet-rerun attempt 1** (`gate3_quiet.log`): **FAILED** in the
  Figma calibration at `figma_persistence.py:273`
  (`jobs_new/jobs_unchanged != (0,140)` on enrichment-identical).
  Root-cause status: **suspected, not verified** — under load
  13–18 the 15s enrichment deadline shifts which postings the
  initial pass enriches, so the identical pass enriches new ones
  (`jobs_updated > 0`), breaking the assert. Supporting evidence:
  attempt 2 at similar load passed all 4 rows (timing-sensitive
  set selection). No isolated reproduction was run (closeout).
  Persistence rows from attempt 1 were lost (exception before
  capture); attempt 2 supersedes them.
- **Quiet-rerun attempt 2** (`gate3_quiet2.log`): completed Figma
  rerun (4 rows, no error), std/large board runs at 1,500/5,000,
  paginated 5,000 (complete) and paginated 10,000 segments 1–14
  of 20; then **stopped by the lead's preservation-closeout
  directive** (process killed, DB `gate3_quiet_2fee55ba` dropped,
  0 gate3 databases remain). Dedup-micro rerun at 1,500 and the
  full-real identical-1,500 validation run were **not executed**
  (closeout) — the dedup model therefore rests on the isolation
  microbenchmark + the 140 full-run anchor.

## 4. Suspected dedup bottleneck — evidence, root cause not verified

**Suspected mechanism:** `_assign_dedup` (`ingestion.py:244`)
executes, per touched job, an unbounded same-company candidate
SELECT materializing the whole board as ORM rows, then
reconstructs a `NormalizedPosting` per candidate
(`_job_normalized`) and scores title similarity until first match.
Cost per touched job is therefore O(board), refresh cost O(N²),
and pagination does not help (candidate set is board-wide).

Evidence **for**: per-touched-job cost grows with B
(0.012s @140 full-run → 0.73/1.86/2.74s @1.5k/5k/10k microbench);
microbench Python time ≈75% of dedup time vs candidate-statement
≈25% (reps: 1500 → stmt 15–19s of 65–78s; 10000 → stmt 78–87s of
259–274s, rep2 outlier excluded); statement count only
≈2.1–4.6 per touched job (1 candidate SELECT + cluster-path
statements), so DB round-trips alone cannot explain the total;
EXPLAIN shows the candidate query itself is a 200ms seq scan at
33k rows — materialization + Python reconstruction dominates.
Code-confirmed aggravator: the `blocking_key` prefilter in
`_assign_dedup` is a no-op (`pass`) — every same-company candidate
is scored.

Evidence **against / limits**: no function-level profile
(cProfile/py-spy) was run, so the split among ORM materialization,
`_job_normalized` reconstruction, `is_duplicate` scoring and
cluster-write flushes is **not separately measured**; match rate
in microbench samples was not recorded (cluster-path share
unknown); synthetic title-collision rate (combinatorial titles,
2% intentional duplicates) may exceed real-board match rates,
inflating the cluster-path share (candidate-scan share is
match-independent). **Root cause status: suspected, not
verified.** Step 3 should profile the microbench before choosing
the fix (candidate prefilter in SQL by blocking key, candidate
cap, incremental dedup on changed jobs only, or normalized-cache
reuse are candidate directions — none measured here).

## 5. Reserve re-derivation and operating-point candidates

Current reserve `1.5 + 0.008·N` vs measured refresh
persist+closure+commit (min-of-runs, ex-dedup / incl. dedup):

| N | current formula | measured ex-dedup | incl. dedup (modelled ≥1,500) |
|---|---|---|---|
| 140 | 2.62s | 0.22s | 1.90s measured |
| 1,500 | 13.5s | 17.3s | ≈1,110s |
| 5,000 | 41.5s | 37.7s | ≈9,333s |
| 10,000 | 81.5s | 36.8s | ≈27,448s |

The current formula **under-reserves at 1,500** under
contended-local conditions (13.5s vs 17.3s min / 20.5s isolation
run), over-reserves at 10,000, and omits dedup at every size.

**Re-derived reserve (candidate for Step 2):**
`reserve(N) ≈ 0.5 + 0.0045·N + k·N²`, where the linear term fits
least-contended ex-dedup points (per-posting 3.7–7.5ms at
5,000/10,000; contended 1,500 point 11.5ms — present 0.0045 as
central, 0.012 as contended ceiling) and `k ≈ 3.2×10⁻⁴`
contended-local (≈1×10⁻⁴ CI-anchored estimate) is the dedup term
the current formula omits. Once dedup is bounded (OP-1), replace
`k·N²` with its measured bounded cost. Detail-budget derivation
must subtract the dedup term or enrichment overruns persistence.

**Largest board in one 15s task (refresh, incl. listing parse,
excl. HTTP):** ex-dedup ≈1,100–1,600 contended-local (fit
`9.23 + 0.00369·N`, R²=0.67 — contention-noisy; direct points:
1,500→18.0s contended), ≈3,000–5,000 CI-anchored estimated.
Incl. dedup: **≈176–413 contended-local** (dedup-alone crossing),
≈309–727 CI-anchored estimated; 140 measured pass at 1.91s.

**Operating-point candidates (Step 2 decides; none adopted here):**

- **OP-1 — Dedup bound first (recommended precondition):**
  single-task full refresh only ≤≈250 postings (conservative
  inside the 176–413 crossing range) until dedup candidate scan
  is bounded and re-measured; persistence staging alone cannot
  meet 15s beyond that because dedup is O(N²) per refresh and
  per paginated segment (modelled final-segment dedup
  364s/930s/1,371s at 1,500/5,000/10,000).
- **OP-2 — Persistence staging (ex-dedup, after OP-1):**
  500-posting segments (measured max segment 5.1s @5,000
  least-contended; 10,000 segments need a low-load re-measure —
  contended evidence 19–37s). Final segment keeps closure
  (measured final closure ≤0.30s, final load_existing ≤2.36s at
  10,000); a separate closure task is not required by these
  measurements at ≤10,000. Single-task (unsegmented) persistence
  operating point ≈1,100–1,600 contended-local.
- **OP-3 — Reserve adoption:** adopt the re-derived reserve above
  with the dedup term explicit; re-measure on hosted before
  activation (hosted not measured).

## 6. Reproduction (exact commands + environment)

Environment: disposable PostgreSQL **16.15** cluster at
`127.0.0.1:55432`, data dir `~/workspace/jobindex-q22/pg16-data`,
`shared_buffers=256MB`, `work_mem=4MB`, `fsync=on`; CPU AMD EPYC
9D64, 4 vCPU visible / 1.5 shared-CPU cell; Python 3.12.3,
venv `~/workspace/jobindex-q22/venv`; repo
`~/workspace/jobindex-q22/repo-integration` @ `42d1d16`;
credentials from `~/workspace/jobindex-q22/env.local` (env only).
Server start (if down): `su postgres -c "/usr/lib/postgresql/16/bin/pg_ctl -D ~/workspace/jobindex-q22/pg16-data -l ~/workspace/jobindex-q22/pgrun/pg16.log start"` (postgres uid 103; `/home/hatch` needs o+x).

```bash
Q=~/workspace/jobindex-q22
cd $Q/repo-integration
# full runs (calibration + 140; sizes via GATE3_SIZES, GATE3_SKIP_CAL=1 to resume)
HOME=$Q/runner-home PYTHONUNBUFFERED=1 $Q/venv/bin/python \
  $Q/integration/evidence/distributed-limiter-2026-12-08/gate3/gate3_bench.py
# phase isolation + dedup microbenchmark (1500/5000/10000)
HOME=$Q/runner-home PYTHONUNBUFFERED=1 GATE3_ISO_SIZES=1500,5000,10000 \
  $Q/venv/bin/python $Q/integration/evidence/distributed-limiter-2026-12-08/gate3/gate3_isolation.py
# quiet reruns + large-description variant
HOME=$Q/runner-home PYTHONUNBUFFERED=1 $Q/venv/bin/python \
  $Q/integration/evidence/distributed-limiter-2026-12-08/gate3/gate3_quiet.py
# analysis
$Q/venv/bin/python $Q/integration/evidence/distributed-limiter-2026-12-08/gate3/gate3_analyze.py
```

Each script creates `gate3_<tag>_<hex8>` databases, migrates to
`0024_s7_coverage`, and drops + drop-verifies its databases.
Generator seed 20261208 (parameters in `gate3_bench.py` docstring).

## 7. Skipped / not measured

- Hosted Supabase/Vercel latency, pooler behaviour, hosted CPU —
  **not measured** (M29); CI PG16 figures are disposable-CI, not hosted.
- Listing HTTP + limiter waits (in-memory connector) — not measured;
  real task totals will be higher.
- Full real-ingest dedup runs at 1,500/5,000/10,000 — not measured
  (modelled from unit costs; 1,500 initial attempt stopped >20 min).
- Dedup microbench rerun at 1,500 and full-real identical-1,500
  validation — not executed (closeout).
- Paginated 10,000 quiet rerun segments 15–20 — not executed (closeout).
- Function-level dedup profile (materialization vs reconstruction
  vs scoring split) — not measured; root cause suspected only.
- PostgreSQL 17 — not measured (Gate 3 scope was PG16; M20 matrix
  belongs to implementation verification).
- Multi-source / multi-company boards, concurrent workers,
  dedup match-rate sensitivity — not measured (single-company
  boards; match rate not recorded).
- Enrichment-phase persistence interaction (detail_budget=0
  throughout) — not measured here (Gate 4 scope).
- Low-load (load <2) absolutes — not measured; cell load was 3–19
  throughout. Min-of-runs + CI anchor bound the estimates.
