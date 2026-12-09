# Track C → Track E handoff (S11, M18 eight-field) — DRAFT, patch-ready for E G5

Source: `S11_MEASUREMENT_REPORT.md` (2026-12-09, disposable
PG16.16+PG17.12, A's `s11_schema.sql` @811a4d9+A2 amendments,
schema SHA `87aed91e…`; hosted not measured). Supersedes the S1
§8 handoff figures (16.727 MiB as-built) for all S11 planning.
Headline design point: weights retention exactly 2 epochs.

## 1. Fixed bytes (normal + coexistence)
One dictionary, 2-epoch retention: **0.625 MiB** (ceiling 8 —
PASS, 12.8× margin). Components: `skill_id_registry` 0.492
(6,309 rows, 80.5 B/row), `skill_weights_epoch` 0.063,
`skill_dictionary_version` 0.039, `skill_approval_record` 0.031
(empty; 417.8 B/record populated). Schema-only: 0.094 MiB.
Two-dictionary coexistence (simulated re-issue + 117 new
registry IDs): **0.633 MiB** (+8 KiB). 5-epoch sensitivity:
0.625 MiB (epoch rows ≈200 B; <1 page per 3 epochs). Full
11,952-ID registry allocation projects to 0.932 MiB registry /
≈1.07 MiB fixed (labelled linear projection). E G5 should
budget **0.63 MiB normal, 0.64 MiB coexistence, 1.1 MiB at full
ID allocation**.

## 2. Marginal s(p) at realized density (both densities measured)
p = fraction of jobs with populated skill evidence (eligible
52.8–53.7% of jobs in test corpora). Packed basis, p=0.5
measured directly.
- Density 5.911 skills/job (S1 corpus): s(0)=62.75,
  s(0.5)=132.06, **s(1)=196.12 (PG16) / 196.28 (PG17)** — PASS
  vs 200 by 3.7–3.9 B/job.
- Density 8.494 skills/job (W1): s(0)=62.75, s(0.5)=149.75,
  **s(1)=232.98 both engines — FAIL vs 200 (+32.98)**.
- 200 B/job crossing at ≈6.18 skills/job (labelled linear fit;
  slope 14.27 B/job per skill/job). s(0) slope (10k→50k):
  61.85 B/job.
- Priced remedy (decision pending, `MARGINAL_REDUCTION_PACKAGE.md`):
  occurrence delta-varint encoding measures −44.7 → 188.25
  B/job at W1 (PASS); +hash truncation → 162.53. E G5 must
  consume s(1) at the *realized* admitted-corpus density; if
  realized density >6.18 and no reduction option is adopted,
  the marginal ceiling fails regardless of displacement (§3).

## 3. Displacement (all four ceilings, M18 corpus-shrink)
Ceilings D1 7,900 / marg@400 8,400 / marg@340 7,300 /
REINDEX@340 11,200. Headline fixed 0.625 MiB:
- Density 5.911: p=0 → 2,118/2,250/1,915/3,093; p=0.5 →
  4,185/4,437/3,745/6,099; p=1 → 6,029/6,384/5,374/8,750.
- W1 8.494: p=0.5 → 4,700/4,982/4,201/6,843; **p=1 →
  7,062/7,472/6,286/10,223 — PASS all** (tightest headroom:
  D1, 838 jobs). Two-dict fixed: 7,065/7,475/6,288/10,226.
- With VA variant at W1 p=1: 5,806/6,148/5,177/8,430.
Displacement passes at every measured point; the W1 binding
constraint is the marginal ceiling (§2), not displacement.
Gate 5 sustainable-capacity re-measurement remains final
authority (D-2).

## 4. Correctness / coverage / latency summary
- Activation guard verified: v1 activation blocked (32,361
  pinned pending aliases) both engines. F-C7-1 fold fix
  verified (same-txn approve→revoke folds to revoke by
  `recorded_seq`). A2 retention trigger verified live: 26
  epoch rows → 24 dropped, exactly 2 servable; dropped epochs
  cannot be resurrected (guard). Array-validation trigger
  active across ≈110k corpus array writes/engine, zero false
  rejections (invalid-ID rejection is M24 scope).
- Coverage basis: p counts populated evidence; eligible
  (current+canonical+open+non-empty union) 52.8%/53.7%.
  GIN 35.7 B/eligible job @5.911 density, 46.7 @W1.
- Latency (contention-labelled, no timing verdicts): epoch
  publish median 96–106 ms/txn, WAL 1,963 B/publish (robust
  figure); dictionary flip 19–70 ms single samples; GIN churn
  wave (6,000 union updates) +89% index growth, REINDEX
  CONCURRENTLY workspace ≈ index size (0.91 MiB @50k density A,
  1.18 MiB @W1; scales with eligible corpus).

## 5. Artefact load / integrity / runtime costs (app-side, local)
Bundle (dictionary+registry+manifest+weights e1–e2):
24.44 MB raw / **1.544 MiB gz9**. Cold load+verify via A's
loader (SHA pin + count/gate recomputation + weights
recomputation): dictionary 2.10–2.87 s, weights 22–74 ms;
spawn→first lookup 3.2–4.2 s (contention-labelled); RSS delta
64–86 MiB. Integrity is fail-closed by construction (pointer
SHA equality; any mismatch refuses serving — A design §5).
Picker (240 queries, 38,885 entries): A `search_labels` p50
26–77 ms, p95 96–284 ms (linear scan, measured); indexed
trigram-equivalent p50 3.2–3.6 ms, p95 59–76 ms. E should
budget cold-start ≈3–4 s per instance per version flip and
treat picker indexing as an open optimization decision
(bisect over the already-sorted index).

## 6. Integrated limiter / staging / retention storage notes
- **Limiter:** epoch publish is one small txn (1,963 B WAL);
  publish rate is not storage-bound. GIN maintenance workspace
  (≈ index size per REINDEX) is the recurring transient E must
  hold inside the 400 MiB envelope alongside the corpus-shrink
  REINDEX regime (§3 already prices it).
- **Staging:** a `building` dictionary version costs 1 version
  row + its new registry IDs (≈80.5 B/ID) in PG; artefact bytes
  (≈1.54 MiB gz per dictionary generation incl. 2 weight
  epochs) live in the deployment bundle, not PG. Deploy-then-
  flip ordering (A §4.2) means bundle storage, not DB storage,
  bounds staging.
- **Retention:** PG retains epoch *rows* permanently (audit);
  artefact retention is exactly {current, predecessor} per
  dictionary chain (A2 trigger drops in the publish txn).
  Dictionary generations: current+1 artefact sets in bundle
  (≈3.1 MiB gz for two generations, labelled estimate from §5
  bundle size). Superseded-dictionary epoch rows remain until
  dictionary retirement (guard-ordered).

## 7. Concurrency bounds
Pointer flips are single-transaction (partial unique indexes
guarantee exactly one `active` version / one `current` epoch
at every instant; concurrent readers see old-or-new, never
neither/both). In-flight operations pin
`(dict_version, artifact_sha256, weights_epoch,
weights_artifact_sha256)` at start and complete on their
snapshot (A §4.3); cursor pages under a dropped epoch fail
closed to a page-1 restart (M22), never a silent re-score.
Stale-instance window is bounded by the pointer-cache TTL
(operational parameter; correctness — never serve unpinned
bytes — holds at any TTL). Publish-vs-publish races resolve
through the one-current partial unique index (loser txn
fails; measured publish cost §4 is the uncontended figure).

## 8. Dormant-generation bounds + stop-and-report status
- Dormant generations in PG: each superseded dictionary
  generation retains 1 version row + its registry IDs
  (80.5 B/ID, cumulative across generations — registry is
  append-only) + its epoch rows (≈200 B/epoch, permanent).
  10 dormant generations ≈ <0.05 MiB beyond registry growth.
  Bundle-side dormant cost is bounded by the retention rule
  (current+1 dictionary, 2 epochs/chain) — dormant artefacts
  beyond that are dropped, not accumulated.
- **Stop-and-report status: NOT triggered on fixed** (0.625 ≤
  8 MiB). **Marginal sensitivity flag ACTIVE:** s(1) fails at
  W1 density (232.98 > 200); decision package delivered
  (`MARGINAL_REDUCTION_PACKAGE.md`, VA recommended). E G5
  should plan on the realized-density s(1) and treat VA
  adoption as the contingency if realized density exceeds
  ≈6.18 skills/job. Hosted figures remain not measured;
  Step 6 integrated re-measurement retained.
