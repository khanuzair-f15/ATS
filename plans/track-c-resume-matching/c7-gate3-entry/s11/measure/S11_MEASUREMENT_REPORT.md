# S11 measurement report — fixed PASS, marginal corpus-conditional (W1 sensitivity FAIL)

**Date:** 2026-12-09. **Engines:** disposable PG16.16 + PG17.12
(local clusters, ports 55491/55492, loopback only; hosted not
measured). **Schema under measurement:** workstream A
`s11/design/s11_schema.sql` @811a4d9 + A2 two-epoch-retention
amendments (working-tree SHA-256 `87aed91e…` at measurement time;
A amendments were in flight — re-pin at integration). **Headline
design point (Uzair Decision 2):** weights retention exactly
2 epochs; 5-epoch figures are sensitivity only. **Evidence:**
`results_pg16.json`, `results_pg17.json`, `app_results.json`,
`load_and_measure_s11.py`, `app_side_measure.py`, `run_all.sh`.
Host load 1.4–5.9 during runs (sibling contention) — sizes
unaffected; all timings labelled, no timing verdicts taken.

## 1. Verdicts (measured, both engines agree unless noted)

| Criterion | Ceiling | PG16 | PG17 | Verdict |
|---|---|---|---|---|
| Fixed, one dictionary, **2-epoch retention (headline)** | ≤ 8 MiB | **0.625 MiB** | **0.625 MiB** | **PASS** (12.8× margin) |
| Fixed, two-dictionary coexistence, 2-epoch | report | 0.633 MiB | 0.633 MiB | — (+8 KiB vs one-dict) |
| Fixed, 5-epoch retention (sensitivity) | report | 0.625 MiB | 0.625 MiB | — (registry rows < 1 page/3 epochs) |
| Marginal s(1), S1 corpus density (achieved 5.911 skills/job) | ≤ 200 B/job | 196.12 | 196.28 | PASS (thin: 3.7–3.9 B/job) |
| Marginal s(1), **W1 density (achieved 8.494 skills/job)** | ≤ 200 B/job | **232.98** | **232.98** | **SENSITIVITY FAIL** (+32.98) |
| Displacement @p=1, W1 density, headline fixed | 7,900/8,400/7,300/11,200 | 7,062/7,472/6,286/10,223 | identical | **PASS all** |

**Stop-and-report language (marginal sensitivity):** the marginal
ceiling passes only at realized density ≤ ≈6.18 skills/job
(linear fit between the two measured densities, labelled). At W1
density (8.52) s(1) measures 232.98 B/job on both engines. Gate 5
realized-density measurement on the admitted corpus remains final
authority (D-2). A priced reduction package is delivered in
`MARGINAL_REDUCTION_PACKAGE.md` (decision only, nothing adopted):
occurrence delta-varint encoding alone measures −44.7 B/job →
188.3 B/job at W1 density. Displacement passes at W1 density even
without any reduction option, because the fixed collapse dominates
the corpus-shrink arithmetic.

## 2. Fixed components (measured, MiB, one dictionary, 2-epoch retention)

| Component | Total |
|---|---|
| `skill_id_registry` (6,309 rows; heap 0.336 + PK 0.156) | **0.492** |
| `skill_weights_epoch` (sentinel + 2 epochs) | 0.063 |
| `skill_dictionary_version` (1 row) | 0.039 |
| `skill_approval_record` (empty) | 0.031 |
| **Total** | **0.625** |

Schema-only fixed (empty tables): 0.094 MiB. Registry cost:
80.5 B/row at v1; linear projection to the full 11,952-ID
allocation = 0.932 MiB (labelled projection) → fixed ≈ 1.07 MiB
at full allocation, still PASS. Two-dictionary coexistence adds
one version row + 117 simulated registry IDs + 3 epoch rows =
+8 KiB measured (page granularity) — the C5 two-dictionary
penalty (+9.695 MiB) is gone. Epoch registry rows measure
0.0 B/epoch at page granularity over 3 added epochs (rows
≈200 B; a page holds ~40). Approval records cost 417.8 B/record
(1,000-record probe, heap+indexes).

## 3. Marginal (measured; corpus caveat binding)

Corpora (seed 20261209, S1 generator): 50,000 jobs, 1.1 occ/job,
eligible 52.8% (density A) / 53.7% (W1). Achieved union means:
5.911 (A) and 8.494 (W1) skills/job — S1 labelled its corpus
6.03; the generator here is S1's code verbatim and s(1) replicates
S1 to 0.0–0.16 B/job, so the corpora are byte-equivalent and the
5.911 figure is the achieved union mean under that generator.
W1 achieved 8.494 vs 8.52 target (−0.3%; ≈ +0.4 B/job at exactly
8.52 by the measured slope, labelled). Packed basis (VACUUM FULL
both DBs); p=0.5 measured directly (not interpolated).

| Density | s(0) | s(0.5) direct | s(1) | s(0) slope (10k→50k) |
|---|---|---|---|---|
| 5.911 skills/job | 62.75 | 132.06 | 196.12 / 196.28 | 61.85 |
| 8.494 skills/job (W1) | 62.75 | 149.75 | **232.98** | 61.85 |

s(0) decomposition (measured): job-side 46.69 + occurrence-side
16.06 B/job; the stale partial index is 1,433,600 B at p=0
(28.7 B/job) shrinking to 8,192 B at p=1 (self-shrinking as
rows leave `stale`). s(1) at W1: job delta 129.27 (array avg
55.4 B + fingerprint 17 B + GIN 25.07 B/job) + occurrence delta
103.71 (array avg 51.9 B × 1.1 occ/job + hash 17 B × 1.1 +
columns). GIN: 942,080 B @26,390 eligible (35.7 B/eligible) at
density A; 1,253,376 B @26,838 (46.7 B/eligible) at W1.
Per-skill marginal slope between densities: 14.27 B/job per
additional skill/job (labelled linear fit).

## 4. Displacement (M18 corpus-shrink, S1 §4 inputs, headline fixed 0.625 MiB)

Ceilings: D1 7,900 / marg@400 8,400 / marg@340 7,300 / REINDEX@340 11,200.

| Scenario | D1 | marg@400 | marg@340 | REINDEX@340 | Verdict |
|---|---|---|---|---|---|
| Density 5.911, p=0 | 2,118 | 2,250 | 1,915 | 3,093 | PASS |
| Density 5.911, p=0.5 | 4,185 | 4,437 | 3,745 | 6,099 | PASS |
| Density 5.911, p=1 | 6,029 | 6,384 | 5,374 | 8,750 | PASS |
| W1 8.494, p=0.5 | 4,700 | 4,982 | 4,201 | 6,843 | PASS |
| W1 8.494, p=1 | 7,062 | 7,472 | 6,286 | 10,223 | PASS |
| W1 p=1, two-dict fixed 0.633 | 7,065 | 7,475 | 6,288 | 10,226 | PASS |
| W1 p=1 + VA variant (s=188.25) | 5,806 | 6,148 | 5,177 | 8,430 | PASS |

Displacement is insensitive to the marginal sensitivity FAIL:
even at 232.98 B/job the tightest regime (D1) holds 838 jobs of
headroom. The binding constraint at W1 density is the 200 B/job
marginal ceiling itself, not displacement.

## 5. Churn, publish cost, retention enforcement (measured)

- GIN churn: 942,080 → 1,777,664 B (+88.7%) after updating 6,000
  eligible unions (density A); 1,253,376 → 2,375,680 B (+89.5%)
  at W1; REINDEX CONCURRENTLY restores 958,464 / 1,236,992 B.
  Maintenance workspace ≈ new index size (0.91 / 1.18 MiB at 50k
  scale; scales with eligible corpus).
- Epoch publish (stage row → set SHA → flip, 1 txn): median
  96–106 ms, p95 159–277 ms under contention (fsync-bound;
  labelled, no timing verdict); mean WAL 1,963 B/publish — the
  robust cost figure. Dictionary activation flip: 19–70 ms
  (single samples, contention-labelled).
- A2 retention trigger verified live: after 20 publish cycles on
  v2, 26 epoch rows exist, 24 dropped, exactly 2 servable
  (current + predecessor). Rows persist as audit evidence;
  fixed cost is unaffected by drops.
- Activation guard: v1 activation blocked with the true pinned
  count (32,361 pending-review aliases) on both engines.
- F-C7-1 fold fix verified: same-transaction approve→revoke
  folds to `revoke` by `recorded_seq` on both engines.
- Array-validation trigger (A §2.8) was active for every corpus
  write (≈110k occurrence/job array writes per engine): zero
  violations on valid data; invalid-ID rejection is A's M24
  territory, not re-proven here.

## 6. App-side (local/disposable, A's real loader; hosted not measured)

Bundle (dictionary + ID registry + manifest + weights epochs
1–2): 24,435,756 B raw / **1,618,975 B gz9 (1.544 MiB)**;
dictionary alone 21,661,302 / 1,277,499 B; each weights artefact
≈107.6 KB raw / ≈28 KB gz.

| Measure (median of 5 cold processes) | Raw bundle | Gz bundle |
|---|---|---|
| Load+verify dictionary (A `load_dictionary`, incl. SHA + count/gate recomputation) | 2,874 ms | 2,098 ms (+386 ms decompress) |
| Load+verify weights epoch | 22 ms | 74 ms |
| Load → first skill lookup | 2,893 ms | 2,689 ms |
| Spawn → first lookup (incl. interpreter/imports) | 4,206 ms | 3,214 ms |
| RSS delta (load + indexes) | 64.1 MiB | 86.4 MiB |

Picker latency (240 seeded queries; 6,309 labels, 38,885 picker
entries incl. aliases; contention-labelled):

| Search | p50 | p95 | max |
|---|---|---|---|
| A `search_labels`, prefix queries | 26–71 ms | 96–111 ms | 158–220 ms |
| A `search_labels`, fuzzy (1-char-drop) queries | 77 ms | 167–284 ms | 264–520 ms |
| Trigram-equivalent index (comparison), fuzzy | 3.2–3.6 ms | 59–76 ms | 179–193 ms |

Finding (measured, for A/E decision — not adopted here): A's
picker is a linear scan over the sorted picker index; p95
≈100–280 ms under contention. The index is already sorted, so a
bisect prefix range would cut prefix queries by ~2 orders of
magnitude (trigram comparison shows the indexed regime); the
substring fallback would remain a scan. Cold-start ≈3–4 s is
dominated by A's full verification recomputation over the 21 MB
payload — correct-by-design (fail-closed), but E should budget
it in worker/API cold paths (warm instances pay it once per
version flip).

## 7. Method notes / honesty labels

- Two-dictionary coexistence simulated (v2 = re-issued v1
  content, review-complete counts simulated, +117 registry IDs
  simulated for the 6,426-skill v2 candidate). PG cost of a real
  v2 differs only in registry row count.
- Weights artefacts synthetic (S1 df distribution, A canonical
  format); sizes are row-count driven.
- Marginal variants (VA/VD/VB) measured on the disposable DB
  with shape CHECKs dropped where a variant requires it —
  measurement-only deviations, labelled in the package.
- First PG16 run showed corpus-A s(1)=398.79 from incomplete
  VACUUM FULL reclamation under concurrent cluster activity
  (sibling work on the same disposable cluster); a clean rerun
  reproduced 196.12, byte-consistent with PG17 and S1. Rerun
  results are the recorded ones; the anomaly is noted here
  rather than silently discarded.
- Displacement uses E Phase-0 inputs (S1 §4); Gate 5 measured
  sustainable-capacity difference remains final authority (D-2).
- Hosted behaviour **not measured**. Locally-supported labels
  only; integrated (Step 6) + hosted verification retained.
