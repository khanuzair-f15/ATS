# B28 — Matched-Baseline Memory, Full-Invocation Timing, Convergence

**Prompt:** JI-PROMPT-2026-12-08-01; Uzair directive 2026-12-09
§39.28 outstanding verification items 1 (memory), 2 (full
invocation timing), 5 (convergence). **Code under test:** B26
`d6b7618` (B24 union semantics + approved pairs coefficient).
**Environment:** disposable PostgreSQL 16.16, migration chain to
0030, local VM (1.5 shared CPUs); hosted NOT measured. Port 55472
(55470 held by a sibling agent's cluster — deviation recorded;
same disposable-DB discipline). Harness:
`memory_timing_bench.py`; consolidated data:
`memory_timing_summary.json`.

**Method.** Each segment is a fresh subprocess (independent
invocation). The child records, in order: imports, connection,
limiter acquire (0.5 rps source domain, `PgRateLimiter`), a
synthetic local fetch+validation of one 500-posting page,
`persist_next_segment` (persistence + checkpoint commit +
finalization when proven). RSS (VmRSS, /proc/self/status) is
sampled post-import, post-connection, post-fetch, and every
20 ms during persistence. **Incremental memory = sampled peak
during persistence − post-connection RSS of the same process**
(matched baseline, replacing B20/B25's cross-run ~77 MB
estimate). Two deadline anchorings: *honest* (15 s budget from
process start; startup counts) and *persist-anchored* (B25-
comparable; parent still measures full wall). VM load varied
(loadavg recorded per run); honest runs executed at load ≈2.2,
persist-anchored runs at load 1.6–8.6. Memory is load-robust;
timing is not — both are labelled with their load.

## 1. Memory verdict vs the strict 64 MB segment-attributable target

**NOT MET for the finalizing invocation at N=10,000; met for
every non-finalizing segment and at N≤5,000.** The bound is not
relaxed.

| Run (honest) | Baseline RSS post-connect (MB) | Incremental median / p95 / max (MB) | Non-finalizing max (MB) | Peak RSS max (MB) |
|---|---|---|---|---|
| initial 1,500 | 67.0 | 18.3 / 18.3 / 23.9 | 18.3 | 91 |
| initial 10,000 | 67.1 | 24.4 / 34.3 / **74.5** | 36.0 | 142 |
| duplicates 1,500 | 67.0 | 15.2 / 15.4 / 19.9 | 15.4 | 87 |
| duplicates 10,000 | 67.2 | 23.0 / 28.6 / **73.0** | 29.3 | 140 |

Persist-anchored runs agree (finalize incremental 74.1 / 73.0 MB
at 10,000; 40.9 / 42.9 MB at 5,000; non-finalizing max 34.9 MB).
The matched baseline is 67 MB, not ~77 MB — B25's "62–65 MB,
at the boundary" was an artefact of the approximate baseline;
the true finalize incremental at N=10,000 is **73–75 MB,
exceeding 64 MB by ~10 MB (~16%)**.

**Attribution (tracemalloc peak snapshot, finalize probe).**
Live allocations at peak are dominated by whole-board ORM
materialization in `_finalize_locked`: ~10,000–10,700 live
objects each in SQLAlchemy `loading.py`, `state.py`,
`identity.py` (Job + JobOccurrence rows for the entire source),
plus asyncpg row buffers (`selector_events.py`). Non-finalizing
segments are dominated by the dedup pool load
(`ingestion.py:503/521/567/579`, counts ≈ pool size) and stay
≤36 MB. The segment memory model in `choose_segment_size`
(index 2.1 KB/job + payloads) does not price the finalization
load, which rides the last segment.

**Bounded-memory change needed (report only, not implemented):**
finalization should load closure inputs column-light (id,
external_id, is_live, cluster/canonical fields) or stream them,
instead of full ORM entities — the same column-light pattern
V3fix applied to dedup. Estimated effect: finalize incremental
falls toward the non-finalizing range (≤36 MB at N=10,000).
Alternatively the finalizing invocation needs its own memory
admission term (~7.3 KB/job measured). Either change is a
material operating-point change for Uzair approval; the 64 MB
target stands meanwhile, and finalization at N=10,000 must be
reported as exceeding it.

## 2. Full invocation timing and the SEC-18 timeout basis

Honest-deadline runs (15 s from process start, load ≈2.2); all
finalized, zero deferrals:

| Run | Segments | Invocation wall median / p95 / max (s) | Persist median / max (s) | Overhead fraction |
|---|---|---|---|---|
| initial 1,500 | 3 | 3.01 / 3.01 / 3.07 | 1.57 / 1.74 | 0.46 |
| initial 10,000 | 56 | 2.32 / 2.66 / 3.52 | 1.05 / 2.15 | 0.53 |
| duplicates 1,500 | 8 | 3.03 / 3.29 / 4.03 | 1.79 / 2.81 | 0.41 |
| duplicates 10,000 | 580 | 2.59 / 2.99 / 4.11 | 1.30 / 2.61 | 0.51 |

Phase medians (all honest runs): imports 0.86–0.95 s (max
1.35), connection 0.05 s, limiter acquire 0.06–0.07 s (max
0.50; waits ≈0 because invocation spacing exceeds the 2 s
pacing interval — concurrent workers will see real waits),
synthetic fetch+validate 0.04–0.05 s (**local synthetic; no
network — hosted fetch cost not measured**). Non-persist child
time ("subsequent operations" as measured locally): median
1.02–1.13 s, max 1.51 s. **The provisional 3.0 s subsequent
allowance covers all locally measured subsequent operations
with ≥1.5 s headroom**, but it does not yet price hosted
network fetch, cold-start variance, or multi-worker limiter
waits; it remains provisional for hosted use.

Under heavy VM contention (load 4–13, persist-anchored runs)
invocation walls reached 33.5 s and honest-deadline segments
correctly **deferred** (fail-closed) when imports consumed the
budget (`memory_timing_results_honest_contended.json`) — the
deadline machinery behaves as designed; those timings are
contention artefacts, not acceptance evidence.

**Rollback/cleanup measurements** (`memory_timing_rollback.json`):
segment-scale write-transaction rollback 0.60–1.66 ms (5 probes);
finalize-time failure (tombstone hook raises after closure
writes) 0.337 s end-to-end including work-to-failure and
rollback.

**SEC-18 timeout basis (derived, local):** timeout for starting
new work = operation deadline − cleanup headroom, where cleanup
headroom ≥ max(rollback, finalize-failure cleanup) ≈ 0.35 s
locally → **abort/rollback must begin by ≈14.65 s of a 15 s
budget**; a 0.5 s headroom (timeout 14.5 s) covers the measured
cleanup with margin. SEC-18 is NOT verified by this alone:
hosted rollback latency (pooler, network) must re-measure the
headroom before the timeout is final.

## 3. Convergence

| Run (honest) | Invocations | Total wall | Overhead fraction | Per-invocation overhead median |
|---|---|---|---|---|
| initial 10,000 | 56 | 133 s | 0.53 | ~1.26 s |
| duplicates 10,000 | 580 | 1,487 s (24.8 min) | 0.51 | ~1.3 s |

Duplicate-dense convergence is invocation-count-bound: 580
invocations (honest anchoring shrinks segments vs B25's 449)
at ~2.6 s median wall, half of it startup/connect/limiter/fetch
overhead. This is provisional-correctness evidence, not an
efficiency guarantee (per §39.28). The pairs coefficient is
conservative (B25); enlarging duplicate-dense segments would
cut invocation count but requires separate approval — not
adopted here.

## Labels and incidents

All results: **measured, local disposable PG16, synthetic
boards; hosted NOT measured**. A VM restart interrupted the
first persist-anchored suite (4 scenarios preserved; duplicates
5,000/10,000 re-run cleanly; partial state discarded). Raw data:
`memory_timing_results_b28.json`, `memory_timing_results_b28dup.json`,
`memory_timing_results_honest.json`,
`memory_timing_results_honest_contended.json`,
`memory_timing_results_contended_partial.json`,
`memory_timing_memprobe_finalize.json`,
`memory_timing_rollback.json`, `memory_timing_summary.json`.
tracemalloc runs distort RSS/timing and are used for attribution
shape only.

## B33 — Column-light closure inputs: 64 MB finalize target met

**Fix (B33).** `_finalize_locked` no longer materializes the
whole board as ORM `Job` + `JobOccurrence` entities.
`_load_closure_inputs` (ingestion.py) selects only the columns
closure evaluation needs — job `id, origin_external_id, status,
stale_since_at`; occurrence `id, external_id, job_id, is_live` —
with the same rows locked `FOR UPDATE` in the same order (job
rows by id, then occurrence rows by id). `_evaluate_closures`
now operates on those light records; its three transitions are
uniform bulk Core UPDATEs applied at the same points the ORM
flushes previously made them visible (absent occurrences
non-live → `other_live` query; OPEN→STALE → closure-candidates
view query; →CLOSED with evidence). Job updates include
`updated_at=now()` (the ORM `onupdate` the entity flush
previously applied). ORM objects already in the session are
synced via `set_committed_value` (`updated_at` expired) so
same-transaction readers observe the transitions. Closure
semantics, complete-generation proof, tombstone seam, lock
order, mass-closure guard and event order are unchanged; the
single-shot `ingest_listing` caller converts its ORM dicts to
the same light records. No bound was relaxed.

**Re-measurement (B28 method: matched same-process baseline,
sampled peak − post-connection RSS; disposable PG16 @55470,
chain 0030; hosted NOT measured).** Consolidated data:
`memory_timing_b33_summary.json`.

| Run | Finalize incremental before (B28) | After (B33) | Non-finalizing max after |
|---|---|---|---|
| initial 10,000 (full run, persist-anchored) | 74.5 MB | **33.2 MB** | 36.4 MB |
| duplicates 10,000 (drain + probe) | 73.0 MB | **28.5 MB** | 21.1 MB (mid-pool probe) |
| initial 5,000 (full run, honest) | 40.9 MB | **24.5 MB** | 25.8 MB |
| duplicates 5,000 (drain + probe) | 42.9 MB | **19.1 MB** | 17.0 MB (mid-pool probe) |

Finalize peak RSS at 10,000: 100.6 MB (initial) / 95.8 MB
(duplicates) against the 67 MB matched baseline. **The strict
64 MB segment-attributable target is now met by the finalizing
invocation at N=10,000 locally**, with ~31 MB headroom; the
finalize incremental now sits inside the non-finalizing range,
as B28 estimated for this fix. The `choose_segment_size` memory
model (index 2.1 KB/job + payloads) again bounds the
finalizing invocation without a separate finalize term at these
scales; hosted re-measurement remains required before
activation.

**Verification.** PG16: staged + ingestion-generic +
dedup-OPA + enrichment 46/46; dedup-adversarial + greenhouse
35/35. PG17 spot: staged + ingestion-generic + dedup-OPA
35/35. Ruff clean; mypy clean on staged.py/ingestion.py (2
pre-existing greenhouse union-attr errors unchanged).

**Incidents (environment, not code).** A VM restart killed the
first PG16 cluster mid-suite (tests re-run cleanly); the
replacement VM lacked `libpq` for the extracted PG binaries
(`LD_LIBRARY_PATH` into the extracted root) and /tmp tmpfs
filled during one bench run (cluster relocated to workspace
disk; the partial duplicates-5,000 honest run deferred
fail-closed under load 3–7 and is preserved as
`memory_timing_results_b33dup5k.json` — non-finalizing max
16.3 MB; finalize measured via the drain+probe harness
`memory_probe_b33.py`, whose segment measurement is B28's
unchanged). VM load during B33 runs ranged 0.4–15.5 (sibling
agents); memory is load-robust, timings are not acceptance
evidence. Hosted NOT measured.
