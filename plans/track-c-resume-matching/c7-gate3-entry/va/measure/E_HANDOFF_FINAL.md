# Track C → Track E handoff (S11 + VA, M18 eight-field) — FINAL, patch-ready for E G5

Source: `VA_MEASUREMENT_REPORT.md` + `va_results_pg16.json` /
`va_results_pg17.json` (2026-12-09, disposable PG16.16 + PG17.12,
S11 schema + VA delta `va/schema/va_schema_delta.sql` SHA-256
`c0f6891e…`; hosted **not measured**; integrated Step-6 verification
retained). Supersedes `s11/measure/E_HANDOFF_DRAFT.md` §2–§4 figures.
Headline design point: weights retention exactly 2 epochs; VA
occurrence delta-varint encoding adopted (Uzair 2026-12-09 19:20 IST).
All ceilings retained: fixed ≤8 MiB, marginal ≤200 B/job,
displacement 7,900 / 8,400 / 7,300 / 11,200 — every ceiling passes
independently at both measured densities.

## 1. Fixed bytes (normal + coexistence)
One dictionary, 2-epoch retention: **0.625 MiB** (PASS, 12.8×
margin; VA−OLD delta 0 B — VA adds functions/view only). Components:
`skill_id_registry` 0.492 MiB (6,309 rows), `skill_weights_epoch`
0.063, `skill_dictionary_version` 0.039, `skill_approval_record`
0.031 (417.8 B/record populated). Two-dictionary coexistence
(simulated re-issue + 117 IDs): **0.6328 MiB**. Schema-only
0.094 MiB. Full 11,952-ID allocation projects ≈1.07 MiB fixed
(labelled linear projection). E G5 budgets: **0.63 MiB normal,
0.64 MiB coexistence, 1.1 MiB at full ID allocation** (unchanged
from S11 draft).

## 2. Marginal s(p) — both densities measured (packed basis, p=0.5 direct)
VA encoding (occ `bytea`, avg column 9.66 B @5.911 / 12.94 B @W1
vs int[] 42.39 / 51.93 B):
- Density 5.911 skills/job: s(0)=62.75, s(0.5)=113.70,
  **s(1)=159.42 (PG16) / 159.25 (PG17) — PASS** (40.6–40.8 B/job
  headroom).
- Density 8.494 skills/job (W1): s(0)=62.75, s(0.5)=127.47,
  **s(1)=188.25 / 188.42 — PASS** (11.6–11.8 B/job headroom).
- VA saving at p=1: −36.9 / −44.7 B/job. 200 B/job crossing moves
  from ≈6.18 to ≈9.3 skills/job (labelled linear fit between
  measured densities). Pre-VA W1 s(1)=232.98 FAIL is superseded by
  the VA figures above; the pre-VA measurement stands as the record
  for the int[] encoding. Gate 5 realized-density measurement on
  the admitted corpus remains final authority (D-2).

## 3. Displacement (all four regimes × p ∈ {0, 0.5, 1} × both densities)
M18 corpus-shrink (S1 §4 inputs), headline fixed 0.625 MiB:
- Density 5.911: p=0 → 2,118/2,250/1,915/3,093; p=0.5 →
  3,645/3,866/3,267/5,317; p=1 → 4,980/5,277/4,448/7,245.
- W1 8.494: p=0 → 2,118/2,250/1,915/3,093; p=0.5 →
  4,051/4,295/3,626/5,904; **p=1 → 5,806/6,148/5,177/8,430 —
  PASS all** (tightest: D1, 2,094 jobs headroom).
- Two-dict coexistence fixed: same verdicts (all_pass in results
  JSON). Displacement passes at every measured point.

## 4. Correctness / latency summary
- Lossless: decode∘encode identity over all 54,972 / 55,102 occ
  rows (Python + SQL); recompute of job unions from decoded occ
  evidence: 0 mismatches on 50,000 jobs pre- and post-churn, both
  engines. Differential ranking parity: identical Shape A scores
  and orderings vs int[] path (offline test, 4,000-job corpus, 5
  query classes) and identical top-50 SQL results VA vs OLD every
  run.
- Guards: bytea-aware registry trigger rejects invalid IDs +
  malformed encodings (9/9 probes: truncated/overlong/zero-delta/
  trailing varints, missing dict version); shape CHECKs preserve
  NULL-vs-empty + M23 purge semantics (`permission_blocked`
  requires enc NULL); epoch servability VA = OLD (current /
  superseded_safe / unknown / retired via real publish flip) —
  M22 cursor behaviour unchanged. Activation guard still blocks v1
  (32,361 pinned pending aliases).
- Latency (contention-labelled, no timing verdict): matching
  medians at parity VA vs OLD (PG16 98.9 vs 97.7 ms @5.911,
  114.2 vs 111.3 ms @W1; PG17 within noise) — job path untouched,
  GIN byte-identical. VA cost lands on recompute: SQL decode
  38–53k rows/s (vs 2.7–3.3M int[] scan), Python codec
  140–175k rows/s; union recompute 2.3–3.6× slower (2,650 vs
  744 ms @W1 PG16, 50k jobs). Recompute is a background path
  (epoch publish / dictionary flip), not request-path.

## 5. Churn / maintenance workspace
Churn wave (6,000 occ rewrites + ~5.4k union rewrites): job-side
growth identical VA/OLD; occ heap growth lower under VA (−221 KB
@5.911, −246 KB @W1 per wave). WAL delta density-dependent
(+2.2 MB @5.911, −0.24 MB @W1; mechanism not isolated, reported
as measured). GIN churn + REINDEX CONCURRENTLY workspace ≈ new
index size (1.02–1.33 MiB at 50k scale) — E holds it inside the
400 MiB envelope as before.

## 6. Artefact / runtime costs (S11 figures re-confirmed, unchanged by VA)
Bundle 24,435,756 B raw / 1,618,975 B gz9 (1.544 MiB); cold
load+verify 2,098–2,874 ms dictionary, 22–74 ms weights epoch;
RSS delta 64–86 MiB; picker p95 96–284 ms (linear scan; bisect
optimization remains an open A/E decision, not adopted). VA adds
no artefact bytes (codec is code, ~200 lines Python + PL/pgSQL
decode); Python decode throughput 140–175k rows/s above.

## 7. Coverage / permission posture
p = fraction of jobs with populated permitted-source evidence;
s(p) measured at p=0/0.5/1 directly. No coverage cap adopted (S8
rejected); M23 enforcement unchanged (0 classes permitted; purge
granularity remains per-occurrence under VA — VB not adopted).
Restricted-source evidence never enters encodings (permission_blocked
shape forces enc NULL).

## 8. Remaining dependencies / honesty labels
Gate 5 realized-density s(1) + sustainable-capacity difference is
final authority (D-2). Hosted behaviour not measured; locally
supported labels only. Reserved migration must batch the VA
backfill + per-row decode verification before dropping the int[]
column. WAL +2.2 MB @5.911 churn delta unexplained (candidates:
full-page writes / page layout post-VACUUM FULL) — flagged for
Gate 5 re-measurement, not a ceiling risk at measured scale.
Dictionary DO NOT ACTIVATE; v2 candidate unapproved.
