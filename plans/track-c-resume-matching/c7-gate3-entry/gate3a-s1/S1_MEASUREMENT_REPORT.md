# Gate 3a S1 measurement report — STOP-AND-REPORT (fixed > 8 MiB measured)

**Date:** 2026-12-09. **Engines:** disposable PG16.16 + PG17.12
(local clusters, ports 55491/55492; hosted not measured). **Build:**
C5 schema design (`build_schema.sql`, spec build — not a migration)
loaded with dictionary v1 artefact `3b9f3598…` (6,309 skills /
32,576 aliases / 6,828 mappings). **Evidence:**
`results_pg16.json`, `results_pg17.json`, `load_and_measure.py`,
`m24_subset.sql`. Host load during runs 7.8–12.0 (sibling
contention) — sizes unaffected; no timing verdicts taken.

## 1. Verdicts (measured, both engines agree)

| Criterion | Ceiling | PG16 | PG17 | Verdict |
|---|---|---|---|---|
| Fixed, one dictionary (5 epochs retained) | ≤ 8 MiB | **16.727 MiB** | **16.727 MiB** | **FAIL** |
| Fixed, two-dictionary coexistence (simulated re-issue) | report | 26.422 MiB | 26.422 MiB | — |
| Marginal s(1), full coverage | ≤ 200 B/job | 196.12 | 196.77 | PASS (thin, corpus-dependent §3) |
| Displacement @p=1 D1/marg400/marg340/REINDEX | 7,900/8,400/7,300/11,200 | 10,418/11,079/10,069/14,528 | 10,436/11,097/10,085/14,553 | **FAIL all** |
| M24 pre-reservation subset | 22 assertions | 22 PASS | 22 PASS | PASS |

**STOP-AND-REPORT applies** (Decision 2, strict 8 MiB retained):
measured fixed 16.727 MiB > 8 MiB ⇒ no dependent schema
implementation; this report is the optimization decision package.
No option is adopted by Track C. The C5 bottom-up estimate
(10.91 MiB) understated fixed by ~5.8 MiB — the trigram index
(3.305 MiB measured vs ~1.2 estimated) and alias index stack are
the main deltas.

## 2. Fixed components (measured, MiB, one dictionary)

| Component | Heap | Indexes | Total |
|---|---|---|---|
| `skill_alias` (32,576 rows) | 3.19 | 2.98 (pk 0.711 + `uq_skill_alias_active` 2.273) | **6.203** |
| `skill_dictionary` (6,309 rows) | 1.00 | 3.88 (label_trgm **3.305**, label_norm 0.414, pk 0.156) | **4.906** |
| `skill_upstream_mapping` (6,828 rows) | 1.66 | 1.18 (concept unique 1.000) | **2.867** |
| `skill_weights` (5 epochs × 6,309) | 1.65 | 0.96 | **2.609** (0.522/epoch) |
| version/epoch/history/approval | — | — | 0.140 |
| **Total** | | | **16.727** |

Schema-only fixed (empty tables): 204,800 B (0.195 MiB).
Two-dictionary coexistence adds 9.695 MiB (second alias set +
second weights stack; simulated by re-issuing v1 content — the
unapproved v2 candidate is ~2% larger, noted).

## 3. Marginal (measured; corpus caveat binding)

Synthetic corpus (seed 20261209): 50,000 jobs, 1.1 occ/job, mean
union **6.03 skills/job**, eligible 26,390 (52.8%). Packed basis
(VACUUM FULL both DBs; raw pre-vacuum full total 79,470,592 B
recorded in results).

- s(0) = 62.1 B/job (two-size slope 61.0) — schema overhead +
  stale partial index. C5 estimated 30; measured is 2×.
- s(1) = 196.12 B/job — PASS vs 200 by 3.9 B/job.
- s(0.5) = 129.11 (linear interpolation, labelled).
- **Corpus sensitivity (projection, labelled):** the W1 corpus
  mean was 8.52 skills/job. Scaling the populated component
  linearly, s(1) at W1 density ≈ 62 + 134×(8.52/6.03) ≈
  **251 B/job — would FAIL**. The marginal pass is therefore
  corpus-conditional, not a production guarantee; Gate 5 realized
  measurement on the admitted corpus remains final authority
  (D-2). GIN at 50k: 942,080 B (≈35.7 B/eligible job).

## 4. Displacement on measured basis (corpus-shrink, E inputs)

Ceilings (Option A): D1 7,900 / marg@400 8,400 / marg@340 7,300 /
REINDEX@340 11,200.

| Scenario | D1 | marg@400 | marg@340 | REINDEX@340 | Verdict |
|---|---|---|---|---|---|
| As-built fixed 16.727, p=1 | 10,418 | 11,079 | 10,069 | 14,528 | FAIL all |
| As-built, p=0.5 | 8,566 | 9,130 | 8,453 | 11,888 | FAIL all |
| S3+S5 fixed 9.511, p=1 | 8,451 | 8,975 | 7,965 | 11,939 | FAIL all |
| S3+S5, p=0.5 | 6,564 | 6,986 | 6,309 | 9,238 | PASS all |
| S11 fixed ≈2.8, p=1 | 6,622 | 7,018 | 6,009 | 9,530 | PASS all |
| S11+2-epoch weights ≈1.25, p=1 | 6,199 | 6,566 | 5,557 | 8,974 | PASS all |

## 5. Churn / maintenance workspace (measured)

GIN: 942,080 B → 1,777,664 B after updating 6,000 eligible unions
(+88.7%) → 958,464 B after REINDEX CONCURRENTLY. Maintenance
workspace ≈ new index size (~0.91 MiB at 50k scale; scales with
eligible corpus). Epoch publish inserts 6,309 rows/epoch
(0.522 MiB/epoch retained).

## 6. M24 pre-reservation subset (22/22 PASS, PG16+PG17)

Ran: S3 (intarray/GIN shape), S4/S4b (deny-by-default defaults),
S5a–d (ID immutability, delete rejection, **activation guard
blocks pending-review dictionary**, FK integrity), P3a–c (two-key
fold: absence=deny, both-approve, revoke-latest), P10
(eligible-without-current unrepresentable), P12 (purge shape),
E1a/E1b (single current epoch; zero-df completeness 6,309 rows),
E6 (second current rejected), C6/C6b (IDF extremes + stored
weights match frozen formula), X1/X2 (state vocabulary, success
shape), R1a/R1b (reader cannot read skill columns/mapping), R3
(skill labels absent from `search_tsv_approved`).

**Finding F-C7-1 (spec defect candidate):** the approval fold
orders by `(decided_at, recorded_at, id-uuid)`; same-transaction
approve+revoke ties on both timestamps, leaving order to the
random UUID — ordering-undefined. 3a candidate fix: add
`recorded_seq bigint GENERATED ALWAYS AS IDENTITY` to
`skill_approval_record`, fold by `recorded_seq` (deviation from
the 0022 mirror, justified; 0022's production fold carries the
same tie hazard at operator pace — flagged for F/B awareness).

**Not run pre-reservation (labelled):** S1/S6 migration parity
(no migration authored), P1/P2/P5/P8 concurrency races (need
recompute worker), P11/X4 (need B fencing context), X3/X5
convergence (3c), R2 view differential at scale (3b), C1–C5
cursor suite (C6 evidence exists; DB-integrated in 3b), E2–E5
epoch lifecycle under recompute (3b). Full matrix repeated at
Gate 5 per M24.

## 7. Optimization decision package (no option adopted)

Measured pricing from §2 components. Provenance enforcement,
dictionary identity stability, and M22 historical-epoch security
must be preserved by any adopted option (Decision 2).

| Option | Fixed (MiB) | vs 8 | Displacement p=1 | Notes |
|---|---|---|---|---|
| S2 mapping artefact-only | 13.859 | FAIL | FAIL | C5 S2; loses DB-side segregation CHECKs (artefact manifest carries them) |
| S3 = S2 + drop label_trgm | 10.555 | FAIL | FAIL | loses trigram label search (picker UX only; matching unaffected) |
| S5 retention 5→3 epochs | −1.044 saving | — | — | cursor TTL must fit retained window (M22 fail-closed restart covers older) |
| S3+S5 | 9.511 | **FAIL** | FAIL p=1 / PASS p=0.5 | C5's best combo is insufficient measured |
| S6 = S3+S5 + drop label_norm idx, expression index | ≈9.10 | FAIL | FAIL p=1 | label_normalized column derivable; small |
| S7 = S6 + weights retention current+1 (2 epochs) | ≈8.58 | FAIL | FAIL p=1 | still short |
| S8 = S7 + alias slimming (drop surrogate PK 0.711; natural-key PK) | ≈7.87 | PASS (barely) | ~FAIL p=1 marginals | alias heap 3.19 is the floor driver; integrity redesign needed |
| **S11 artefact-residency**: alias/mapping/dictionary labels live in the signed build artefact (worker-loaded); DB holds version row (manifest SHA), weights, epochs, approvals, history counts | **≈2.8** (weights 5ep 2.609 + small) / **≈1.25** (2ep) | **PASS** | **PASS all p=1** | Extraction already worker-side Python; matching needs only `job.skill_ids` + weights. Activation guard reads artefact manifest counts (pending-alias count pinned by manifest SHA). Identity stability: version row pins `build_manifest_sha256`; ID registry artefact-versioned. M22 unaffected (weights/epochs stay in DB). Cost: DB-side alias audit/review queries move to artefact tooling; two-key approval records stay in DB |
| S4 ceiling amendment (Option B style) | 16.727 as-built | n/a | FAIL unless ceilings also move | Uzair product decision; displacement ceilings would need re-derivation |

**Track C recommendation (for Uzair's decision, not adopted):**
S11 is the only option passing fixed + all displacement ceilings
at p=1 with margin, and it aligns residency with where the data
is actually consumed (extraction worker). S8 passes fixed only
barely and still fails displacement at full coverage. If S11 is
rejected, S3+S5+S6+S7+S8 stacking (≈7.9 MiB) plus a p≤0.5
coverage posture passes displacement but caps coverage — a
product-visible trade. S4 (ceiling amendment) remains available
as a separate decision. Dependent schema implementation stays
stopped until Uzair decides.

## 8. M18 eight-field handoff to Track E (measured basis)

1. **Fixed bytes:** 16.727 MiB as-built (two-dict 26.422);
   S11 ≈2.8 MiB. Schema-only 0.195 MiB.
2. **Marginal s(p):** s(0)=62.1, s(0.5)=129.1 (linear),
   s(1)=196.1 B/job on mean-6.03 corpus; W1-density projection
   ≈251 (labelled projection).
3. **Per-component:** §2 table (alias 6.203 / dictionary 4.906 /
   mapping 2.867 / weights 2.609 @5ep).
4. **GIN:** 942,080 B @26,390 eligible (≈35.7 B/eligible job);
   churn +88.7% per 6,000-union update wave; REINDEX workspace
   ≈ index size.
5. **Epoch retention:** 0.522 MiB/epoch/dictionary.
6. **Displacement:** §4 table (as-built FAIL all at p=1 and
   p=0.5; S11 PASS all).
7. **Coverage basis:** p = fraction of jobs with populated skill
   evidence; eligible fraction 52.8% in test corpus.
8. **Stop-and-report status:** TRIGGERED (fixed > 8 MiB);
   optimization decision pending Uzair; E Phase 4 G5 should
   consume the post-decision fixed figure, not 16.727, once
   decided — interim planning warnings (10.91/13.06) superseded
   by measured 16.727/26.422 as-built.

## 9. Method notes / honesty labels

- Two-dictionary coexistence **simulated** by re-issuing v1
  content as v2 (v2 candidate unapproved; +~2% size delta noted).
- Epoch df distribution synthetic (zipf-ish, N_eligible=30,000);
  weights sizes are row-count-driven, df values do not affect
  bytes materially.
- Corpus synthetic; marginal verdict corpus-conditional (§3).
- Displacement uses E Phase-0 inputs (m=3,400.0/2,725.7,
  avg 3,650.3, F_job 31.30/9.84 MiB) — corpus-shrink planning
  method; Gate 5 measured sustainable-capacity difference is
  final authority (D-2).
- Hosted behaviour **not measured**. Locally-supported labels
  only; integrated (Step 6) + hosted verification retained.
