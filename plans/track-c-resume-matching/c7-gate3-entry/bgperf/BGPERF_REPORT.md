# BGPERF report — Track C background-perf verification Part 1

Disposable clusters 55501 (PG16.16) / 55502 (PG17.12), loopback only,
`autovacuum=off`, `checkpoint_timeout=30min`, `max_wal_size=4GB`
(PG17 `jit=off` after an llvmjit load failure in the disposable
pg17root). Hosted not measured. Timings contention-labelled: host
loadavg PG16 run 7.6→5.0 (sibling workstreams shared the host),
PG17 run 6.9→2.8. PG16 absolute times are inflated relative to PG17
by that contention; VA-vs-OLD deltas within a run are the evidence.

Schema: `s11/design/s11_schema.sql` + `va/schema/va_schema_delta.sql`
(`bg_va`) vs s11 only (`bg_old`). Corpora: S11/VA generator seed
20261209, 50,000 jobs; W1 (8.494 skills/job) primary, 5.911 for WAL
isolation replication. Canonical recompute: one transaction locking
the segment's job rows in id order, then UPDATE `job.skill_ids` to
the union of decoded occurrence skills for exactly those jobs.

Headline structural finding (both encodings): the S11 schema has no
index on `job_occurrence(job_id)`, so segment recompute seq-scans all
~55k occurrence rows — segment cost is O(corpus), not O(segment)
(single-job recompute median 74–148 ms). VA decode cost is real but
secondary at segment scale; the scan dominates. Remediation measured
below.

## (a) B reserve consumption — PASS for recompute; R ceiling fails at N≥5000 (formula-side)

Segment (S=500) recompute, W1, median/p95 ms:

| path | PG16 VA | PG16 OLD | PG17 VA | PG17 OLD |
|---|---|---|---|---|
| SQL incremental | 1431 / 2776 | 1305 / 1534 | 1068 / 1500 | 724 / 1018 |
| Python-codec incremental | 526 / — | 497 / — | 377 / — | 282 / — |
| full-view (GROUP BY all, update 500) | 10679 / — | 2087 / — | 6083 / — | 2283 / — |
| occ refresh + recompute | 1925 / 2996 | 1577 / 1992 | 1302 / 1500 | 915 / 1284 |

R = 1.25·(1.0 + 0.0045S + 0.00047N + T(0.005 + 0.0000006N + 0.001·pairs)),
T = N/pairs, S=500:

| N | pairs | R (s) | R ≤ 12s | R+combined p95 PG16 VA/OLD | PG17 VA/OLD |
|---|---|---|---|---|---|
| 1500 | 10 | 7.925 | yes | 10.92 / 9.92 | 9.43 / 9.21 |
| 1500 | 50 | 7.040 | yes | 10.04 / 9.03 | 8.54 / 8.32 |
| 1500 | 200 | 6.874 | yes | 9.87 / 8.87 | 8.38 / 8.16 |
| 5000 | 10 | 18.250 | **no** | 21.25 / 20.24 | 19.75 / 19.53 |
| 5000 | 50 | 14.250 | **no** | 17.25 / 16.24 | 15.75 / 15.53 |
| 5000 | 200 | 13.500 | **no** | 16.50 / 15.49 | 15.00 / 14.78 |
| 10000 | 10 | 36.187 | **no** | 39.18 / 38.18 | 37.69 / 37.47 |
| 10000 | 50 | 25.188 | **no** | 28.19 / 27.18 | 26.69 / 26.47 |
| 10000 | 200 | 23.125 | **no** | 26.12 / 25.12 | 24.63 / 24.41 |

Verdict: VA segment recompute (p95 ≤2.78 s) fits inside R and inside
the 15 s budget in **every** scenario, both engines; refresh+recompute
p95 ≤3.0 s also fits 15 s alone. The 12 s reserve ceiling is violated
by R itself at N≥5000 for all pairs values — encoding-independent
(OLD exceeds identically; VA adds ≤1.0 s PG16 / ≤0.2 s PG17 of
combined p95 over OLD). This is a B reserve-model limit, not a VA
cost. Remediation prototype measured (below) because a limit is
violated and segment cost is scan-bound.

## (b) Large-board throughput — fetch budget binds, recompute does not

Per run: 20 detail fetches simulated as occ-evidence rewrites +
recompute of the 20 touched jobs (network fetch not measured).
Median run ms (VA/OLD): board 500: 328/374 PG16, 139/140 PG17;
2000: 299/424, 145/157; 10000: 294/276, 151/147. Recompute share of
the 15 s budget <1% (0.77% PG16, ~0.47% PG17 at board 10000).
Cycles to full coverage at 20/run: 25 / 100 / 500 (both encodings);
total DB time to converge at board 10000: 147 s VA PG16 (76 s PG17).
Freshness f≈0.19: runs/cycle to hold freshness = ceil(0.19·B/20) =
5 / 19 / 95. Verdict: the 20/run detail budget is the binding
constraint at every board size; recompute cost never binds. VA ≈ OLD
within contention noise (20-job recompute is scan-bound, decode of
~22 occ rows is negligible).

## (c) Concurrent recomputation — deadlock-free; overlapping serializes

2/4 workers × 10 iterations × 500-job segments (refresh+recompute),
throughput jobs/s and speedup vs 1 worker:

| config | PG16 VA | PG16 OLD | PG17 VA | PG17 OLD |
|---|---|---|---|---|
| 1w disjoint | 261 | 293 | 559 | 541 |
| 2w disjoint | 433 (1.66×) | 614 (2.09×) | 962 (1.72×) | 846 (1.57×) |
| 4w disjoint | 701 (2.69×) | 697 (2.38×) | 800 (1.43×) | 1020 (1.89×) |
| 2w overlapping | 304 (1.17×) | 294 (1.00×) | 541 (0.97×) | 668 (1.24×) |
| 4w overlapping | 338 (1.30×) | 280 (0.95×) | 495 (0.89×) | 606 (1.12×) |

Deadlocks: **0 in all 20 configurations** (both engines/encodings)
under ordered (id-order) locking. Overlapping workers: lock-wait in
89–97% of monitor samples, max 3 ungranted locks — throughput is
lock-serialized on the shared segment, as expected; disjoint workers
scale until host CPU contention (loadavg-labelled). No VA-specific
concurrency penalty.

## (d) Transaction duration + locking — ordered access deadlock-free

Recompute txn duration median ms (1 / 20 / 500 jobs): PG16 VA
120/162/497, OLD 148/152/489; PG17 VA 74/99/304, OLD 81/105/273.
500-job p95 ≤1.76 s (PG16, contention). Durations are scan-dominated
at every size (1-job ≈ 20-job), consistent with the missing
`job_id` index.

Deadlock probe (two txns, same 2 jobs): adversarial opposite lock
order → deadlock detected (40P01) in all 4 engine×encoding cells,
one txn aborted, other committed. Ordered (id-order) access → both
commit in all 4 cells, second txn waits 0.12–0.29 s. Verdict:
deadlock-free under ordered access; adversarial ordering deadlocks
safely (detected + aborted, no corruption) identically for VA/OLD.

## (e) CPU + WAL per 1000 refreshed; WAL-delta mechanism — VA writes less WAL; +2.2 MB not reproduced

Per 1000 jobs refreshed (occ rewrite + recompute, median of 5):
WAL PG16 W1 VA 1,165,064 B vs OLD 1,215,248 B; PG17 W1 1,172,536 vs
1,195,312; 5.911 PG16 1,299,144 vs 1,329,208; PG17 1,474,288 vs
1,340,840 (contention-labelled). Backend CPU per 1000: PG16 W1 VA
1.15 s vs OLD 1.04 s; PG17 1.17 vs 0.39 (noisy under shared host;
direction VA≥OLD from decode+trigger). Wall per 1000: PG16 VA
3280 ms vs OLD 2609 ms; PG17 2488 vs 689 ms (PG17 OLD wall is
contention-sensitive; CPU is the steadier signal).

WAL isolation (6000-occ churn wave, VA-report shape; WAL bytes /
FPI count from `pg_stat_wal`), VA−OLD delta negative in **every**
controlled cell (14/14, both densities, both engines), −0.19…−0.64 MB:

| variant | PG16 5.911 Δ | PG17 5.911 Δ | PG16 W1 Δ | PG17 W1 Δ |
|---|---|---|---|---|
| V1 checkpoint before wave | −586,768 | −636,448 | −518,624 | −494,712 |
| V2 no checkpoint (VA-report conditions) | −199,352 | −211,648 | −231,408 | −237,912 |
| V3 full_page_writes=off + checkpoint | −198,784 | −194,728 | −236,976 | −237,808 |
| V4 wave A (post-checkpoint) | −428,048 | −428,664 | −488,296 | −499,072 |
| V4 wave B (same checkpoint cycle) | −194,304 | −218,104 | −244,472 | −234,024 |
| V5 occ-only + checkpoint | −462,248 | −398,576 | −470,200 | −487,816 |
| V6 occ-only, registry trigger disabled | −414,400 | −413,752 | −489,352 | −472,080 |

Mechanism evidence: checkpoint state swings absolute WAL by ~9.2 MB
for **both** encodings (V1 VA 16.85 MB / 1211 FPI vs V2 7.64 MB /
~0 FPI, PG16 5.911); V4 wave B FPI ≈2–3 after wave A's ~1210–1253.
FPW-off (V3) delta ≈ V2 delta → the VA−OLD delta is tuple-size
(smaller VA occ tuples → fewer WAL bytes), not FPW count (FPI delta
VA−OLD is −55…0). Trigger-decode-writes hypothesis **rejected**:
V6 ≈ V5 WAL bytes (trigger is SELECT-only); disabling the trigger
roughly halves occ-wave wall time (decode CPU only, e.g. PG16 5.911
VA 1821→910 ms).

Verdict on the VA report's +2.2 MB @5.911: **not reproduced** under
controlled checkpoint state at either density on either engine
(V2, the closest replication, gives −0.20 MB). The +2.2 MB is
consistent with uncontrolled background WAL in the VA run — shared
clusters with default autovacuum/checkpoint timing and cluster-wide
LSN-diff measurement, where FPW exposure differs between the VA and
OLD wave windows (FPW state alone moves absolute WAL ~9 MB). It is
not a VA encoding cost: under matched conditions VA consistently
writes **less** WAL than OLD. (Measured anomaly, labelled: V6 FPI
counter delta read 0 in 5 of 8 cells while WAL bytes matched V5 —
consistent with WAL-size-triggered checkpoints during resets moving
the redo LSN before VACUUM FULL page writes; the VA−OLD byte delta
is unaffected.)

## (f) Dictionary-version reprocessing — completes in 4–13 invocations; scan-bound

Full-corpus (50k jobs) re-extract under dict v2 (occ evidence rewrite
+ 100×500-job recompute segments + job dv flip):

| | PG16 VA | PG16 OLD | PG17 VA | PG17 OLD |
|---|---|---|---|---|
| occ rewrite s | 32.4 | 19.4 | 17.7 | 9.8 |
| recompute segments s | 136.6 | 125.0 | 24.4 | 20.9 |
| job dv flip s | 23.4 | 21.9 | 12.8 | 12.5 |
| total s | 192.4 | 166.3 | 55.0 | 43.2 |
| 15 s-budget invocations | 13 | 12 | 4 | 3 |
| WAL MB | 119.4 | 121.5 | 119.2 | 121.2 |
| mismatches after | 0 | 0 | 0 | 0 |

Recompute segments dominate and are scan-bound (100 segments × full
occ scan). Python-codec recompute: 50.5 s PG16 / 23.7 s PG17 (vs SQL
136.6 / 24.4 s), mismatches 0. Detail-fetch budget not consumed
(re-extract from stored descriptions assumed), so cycles = the
15 s-budget invocation counts above. PG16 totals are
contention-inflated (loadavg 7.6 start); PG17 is the cleaner bound.
Extraction CPU app-side not measured (same-skill rewrite simulated).

## (g) Deferred work + convergence — re-eligibility verified, no corruption

Queue 2500 jobs (5% of corpus). Detail-budget model (20/cycle):
125 cycles both encodings, both engines; 2480 jobs in
`budget_deferred` after cycle 1, 0 remaining at convergence;
per-cycle median 292 ms VA PG16 / 154 ms PG17. Tight time-slice
model (25 ms/cycle): also 125 cycles — per-batch txn cost
(~150–300 ms) exceeds the slice, so exactly one 20-job batch runs
per cycle; batch granularity, not the slice, binds. Deferred jobs
remain re-eligible (`budget_deferred` → processed next cycles),
final union mismatches 0 in all cells. Verdict: convergence is
detail-budget-bound (125 cycles), encoding-neutral, no state
corruption.

## (h) Cancellation + recovery — clean rollback, retry correct

`statement_timeout=5ms` mid-recompute (5000-job segment): statement
cancelled (57014) both encodings, both engines; job `skill_ids`
hash identical to pre-state after cancel (zero partial union state);
retry without timeout completes (VA 2824 ms PG16 / 1710 ms PG17),
post-retry mismatches 0. PASS.

## Remediation prototype (triggered by (a) ceiling + scan-bound segment cost)

Two measured prototypes; full-view recompute rejected (10.7 s PG16
VA per 500-job segment — recomputes the whole corpus per segment).

1. **Python-codec incremental** (no schema/contract change): segment
   500 median VA 526 ms PG16 W1 (SQL 1431), 377 ms PG17 (SQL 1068);
   dict-bump recompute 50.5 s vs 136.6 s PG16. Decode moves app-side
   at ~140–175k rows/s vs SQL 38–53k. Still scan-bound on fetch.
2. **`job_occurrence(job_id)` index** (contract-changing: schema +
   storage; adoption flagged for Uzair): plan Seq Scan → Bitmap Index
   Scan; segment 500 SQL VA 1040→285 ms PG16, 652→162 ms PG17
   (3.6–4.0×); single-job 89→26 ms PG16, 61→19 ms PG17; index build
   0.22–0.38 s; index size 1,679,360 B = **33.59 B/job** both engines.
   Storage trade-off: the index consumes most of VA's measured
   saving (36.9 B/job @5.911, 44.7 B/job @W1) — at 5.911 VA+index ≈
   OLD without index. Combined index+Python: 245 ms PG16 / 154 ms
   PG17 per segment (then write-bound: job UPDATE + registry trigger
   + GIN). Estimated dict-bump recompute with index: ~16–29 s
   (100 × probe segment medians; labelled estimate, not a re-run of
   (f)).

Recommendation: adopt Python-codec incremental recompute (no
contract change, 2.7× segment, 2.7× dict-bump recompute); the
`job_id` index is the larger structural fix (removes O(corpus) scan
for every background path incl. single-job refresh) but its
33.59 B/job must be priced against the 400 MiB budget and VA saving
by Uzair before adoption. Neither remediation changes the (a)
ceiling verdict (R formula-side) or any (b)–(h) PASS.

## Accepted-limit verdicts

- 15 s budget: **PASS** — worst measured invocation component
  (refresh+recompute p95 3.0 s PG16) fits; R+combined exceeds 15 s
  only where R alone exceeds the 12 s ceiling (N≥5000).
- 12 s reserve ceiling: **FAIL at N≥5000** (R = 13.5–36.2 s),
  encoding-independent; B reserve model decision for Uzair.
  **Disposition (B §39.48, 2026-12-09):** the reserve is applied
  via adaptive `choose_segment_size` (S≈230–250 @N=10,000; all
  segments inside the reserve, B20/B25); fixed S=500 at N≥5,000 is
  outside the approved operating point, so this exceedance is
  expected outside that point, not a reserve failure. C's Gate 3c
  worker contract (F-3B-4) adopts `choose_segment_size` (B
  publishes it in the Gate 5 contract); DEP-C-32 locally supported
  under adaptive sizing; segment re-proof Step 6/Gate 5 retained.
  The `job_occurrence(job_id)` index cost (33.59 B/job) goes
  through the Track E budget process if Gate 3c profiling
  requires it. Measured evidence above unchanged.
- 2 s matching timeout: not re-measured (per task). Unaffected by
  construction: `job.skill_ids` int[] + GIN untouched by VA; VA
  report measured parity (98.9 vs 97.7 ms PG16 @5.911, identical
  result sets). bgperf writes `job.skill_ids` identically under both
  encodings (mismatches 0 everywhere).
- Freshness tier convergence: **PASS** — detail budget binds;
  25/100/500 cycles to full coverage at boards 500/2000/10000.
- Deadlock-free under ordered access: **PASS** — 0 deadlocks in 20
  concurrency configs + ordered probe commits both engines;
  adversarial ordering deadlocks safely (40P01, detected).

## Files

- `load_and_measure_bgperf.py`, `run_bgperf.sh`
- `bgperf_results_pg16.json`, `bgperf_results_pg17.json`
  (PG17: first run lost to an llvmjit load failure at (f); rerun
  with `jit=off` + per-section checkpointing, final section
  completed standalone after a service restart — see
  `completion_note` in the JSON)
- `remediation_index_probe.py`, `remediation_pg16.json`,
  `remediation_pg17.json`
- `BGPERF_REPORT.md` (this file), `README.md`
