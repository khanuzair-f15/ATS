# C5 Storage Model — Track C Resume Matching (JI-PROMPT-2026-12-08-05)

**Status:** planning model only. Every number is labelled
`measured` / `estimated` / `not measured`. Final authority is the Gate 5
**measured** sustainable-capacity difference (M18, freeze §7); this model
exists to price the `SCHEMA_DESIGN.md` choices before Gate 3a authoring
and to arm stop-and-report triggers with named thresholds. Disposable/
local reasoning only; never live Supabase. Runtime invariants unchanged:
NullPool, pre-ping ON, read retries 0.

**Worktree:** `track-c/c5-schema-prep` @ `2b99601` (measured).

## 0. Headline verdicts (estimated; Gate 3a/5 measure)

| Ceiling (freeze §8, Option A) | Model central | Verdict |
|---|---|---|
| Fixed ≤ 8 MiB | **10.9 MiB** (1 dict, 5 epochs); 13.1 MiB (2-dict worst) | **FAIL (estimated)** — C-1, §4.3 |
| Marginal ≤ 200 B/job @ p=1 | **178 B/job** | PASS (estimated, central); sensitivities §3.3 |
| Displacement D1 ≤ 7,900 | 8,331 @ p=1 | **FAIL (estimated)** @ p=1; PASS @ p≤0.5 |
| Displacement @400 ≤ 8,400 | 8,876 @ p=1 | **FAIL (estimated)** @ p=1; PASS @ p≤0.5 |
| Displacement @340 ≤ 7,300 | 7,956 @ p=1 | **FAIL (estimated)** @ p=1; PASS @ p≤0.5 |
| Displacement REINDEX@340 ≤ 11,200 | 11,736 @ p=1 | **FAIL (estimated)** @ p=1; PASS @ p≤0.5 |
| REINDEX workspace vs 60 MiB headroom | ≈20–29 MiB transient (skill GIN) | PASS (estimated) |

The marginal model **reconciles** with freeze §8 `s(p)` at every coverage
point (§3.2). The fixed model **does not**: freeze's 3–6 MiB reserve was
estimated before dictionary v1 artefact widths were measured; bottom-up
sizing at measured widths puts even the floor-slim design ≈2.9 MiB over
the fixed ceiling. Coverage today is p=0 (0 permitted classes, freeze
§12), where displacement passes comfortably; the breach materializes as
coverage grows. §4.3 prices the decision options; Gate 3a measures fixed
bytes exactly at dictionary load, before job-side work depends on them.

## 1. Inputs and method

### 1.1 Measured inputs

| Input | Value | Source |
|---|---|---|
| Dictionary v1 skills / aliases / mapping rows / registry IDs | 6,309 / 32,576 / 6,828 / 11,952 | `build_manifest.json` (measured) |
| Skill label avg length | 26.1 chars (total 164,731 B) | `dictionary_v1.json` (measured) |
| Alias normalized-form avg length | 29.9 chars (total 973,337 B) | `dictionary_v1.json` (measured) |
| Mapping text widths (concept ID / label / hierarchy / note) | 59.2 / 25.7 / 78.0 / 74.5 chars avg | `dictionary_v1.json` (measured) |
| Alias match-mode / review distribution | ngram 31,674, token 673, context 227, case 2; pending 32,361 | manifest (measured) |
| E Phase 0 anatomy @0024: 125K size, slopes, fixed | 435.15 MiB; m=3,400.0 as-gen / 2,725.7 REINDEX B/job; F_job≈31.30 MB / 9.84 MB; avg 3,650.3 B/job | freeze §7 (measured, disposable PG16.15) |
| Index inventory @125K | total 232.9 MB; largest ≈29 MB | D2 package (measured) |
| GIN churn precedent | ×3.10 growth per dictionary bump, small scale | D2 package (measured precedent; scale-up estimated) |
| W1 synthetic corpus | 125K jobs, 112,618 eligible, mean 8.52 skills/job | W1 RESULTS (measured, synthetic — production k not measured) |
| W1 GIN index size | **not recorded** in W1 RESULTS | not measured — GIN B/posting stays estimated |

### 1.2 Estimated assumptions (each sensitivity-tested in §3.3)

| Assumption | Central | Range | Basis |
|---|---|---|---|
| Occurrences per job row `r_occ` | 1.1 | 1.0–1.3 | estimated; no occurrence-ratio figure in freeze/E excerpts — Gate 5 measures |
| Skills per occurrence `k_occ` | 6 | 5–7.5 | estimated; W1 job-mean 8.52 is synthetic upper sensitivity |
| Skills per canonical union `k_job` | 7 | 6–8.52 | estimated; union ≥ occurrence mean under cluster overlap |
| Eligible-canonical fraction of job rows `c_e` | 0.6 | 0.6–0.75 | estimated steady state @ p=1; W1 synthetic 0.90 is an upper bound, not production |
| GIN bytes per posting | 9.5 B | 8–12 B | estimated (6 B posting item + entry/page overhead); W1 size not measured |
| Trigram GIN (labels) | 1.2 MiB | 0.9–1.8 MiB | estimated from ≈151K postings (6,309 × ~24 trigrams) |

### 1.3 Byte-model method (estimated throughout)

Heap row ≈ 23 B tuple header + null bitmap + Σ column widths (short
varlena header 1 B for text/bytea <127 B; `int[]` = 16 B array header +
4 B/element; NULL = 0 B data) + 4 B item pointer. Btree entry ≈ key
bytes + 12 B overhead. GIN ≈ postings × B/posting + distinct-key
overhead. Page-level fill and alignment padding are inside the ranges,
not modelled per-page. `int[]` evidence (≤ ~60 B) never reaches the
≈2 KB TOAST threshold, so no TOAST pointers are priced; job/occurrence
tuples grow inline and the Gate 5 slope method captures page-density
effects the bottom-up model cannot. Added columns use non-volatile
defaults (NULL / constants), so R-b `ADD COLUMN` does not rewrite hot
tables (PG11+ fast default); bytes materialize on subsequent UPDATEs
(recompute/extraction writes) — steady-state figures assume rewritten
tuples.

## 2. Fixed storage (dictionary-side; independent of job count)

V1 sizes, `SCHEMA_DESIGN.md` slim schema. All figures **estimated**
unless marked measured (row counts and text widths are measured inputs).

| Component | Heap | Indexes | Total |
|---|---:|---:|---:|
| `skill_dictionary` (6,309 rows; row ≈114 B) | 0.69 MiB | PK 0.11 + label prefix 0.25 + label trigram 1.20 (0.9–1.8) | **2.25 MiB** (1.95–2.85) |
| `skill_alias` (32,576 rows; row ≈78 B: form 31 + ids/codes 18 + header 29) | 2.43 MiB | PK 0.50 + active-unique 1.46 | **4.39 MiB** |
| `skill_upstream_mapping` (6,828 rows; row ≈188 B) | 1.22 MiB | PK 0.13 + concept unique 0.56 + segregated 0.01 | **1.92 MiB** |
| `skill_weights` per epoch (6,309 rows; row ≈48 B) | 0.29 MiB | PK 0.14 | **0.43 MiB/epoch** |
| Weights retention: 1 dict × (current+4) = 5 epochs | — | — | **2.15 MiB** |
| Weights retention worst: 2 dicts × 5 = 10 epochs | — | — | **4.30 MiB** |
| `skill_label_history` (0 renames at v1) | ~0 | PK ~0 | 0.02 MiB budget |
| `skill_dictionary_version` + `skill_weights_epoch` audit rows (≈250 B/epoch-ever; 1,000 epochs ≈0.24 MiB) | — | — | 0.05 MiB budget |
| Approval records (both tables; ≈500 B/decision, hundreds of decisions) | — | latest indexes incl. | 0.13 MiB budget |
| **Fixed total (1 dict, 5 epochs)** | | | **10.91 MiB** (range 10.6–11.5) |
| **Fixed total (2-dict worst)** | | | **13.06 MiB** (range 12.8–13.7) |
| Fixed at epoch-0 only (zero approvals, 0 weight rows) | | | 8.76 MiB — still over ceiling |

**Slimming already applied** (vs W5-draft full width at measured v1
sizes, estimated): W5-full fixed ≈23.4 MiB (alias heap 5.06 + alias
indexes incl. trigram ≈9.5 + mapping 3.08 + dictionary 2.38 + weights
2.15). Design cuts, each priced: alias coded vocabularies + dropped
`surface_form`/`alias_type`/`alias_source` (−2.6 MiB heap), dropped
alias trigram GIN (−≈6.5 MiB), dropped alias normalized btree as
redundant with active-unique (−1.34 MiB), dropped alias/mapping skill-FK
indexes (−0.66 MiB), mapping artefact-canonical text drops (−1.16 MiB),
dropped dictionary visibility index (−0.13 MiB). Remaining floor is
dominated by irreducible content: 32,576 normalized forms (≈1.0 MiB of
form bytes alone, measured) + their uniqueness index, 6,309 labels +
picker indexes, 6,828 provenance rows, and 5 retained weight snapshots.

**Growth drivers (estimated):** wave-2 dictionary growth scales alias +
dictionary + weights-per-epoch roughly linearly in skills/aliases
(ST-8 re-models before any wave-2 activation); epoch audit rows grow
≈250 B per epoch forever (bounded, counted above); label history grows
per rename. None scales with job count.

## 3. Marginal storage (per retained job row)

Denominator discipline: E slopes are per **job row** (125K job rows).
Occurrence-side bytes multiply by `r_occ`; job-evidence and GIN bytes
apply only to the eligible-canonical fraction `c_e`. Coverage `p` =
permitted-source share of the retained corpus (freeze §8).

### 3.1 Components (estimated)

**Schema-only (present at p=0, steady state after initial drain):**

| Component | B/job row |
|---|---:|
| Occurrence columns: state text 8 + attempts 2 + purge 1 + bitmap 1 = 12 × `r_occ` 1.1 | 13.2 |
| Job columns: state 6 + provenance epoch 4 + eligible 1 + generated count 4 + bitmap 1 | 16.0 |
| `job_skill_stale` partial index (steady backlog ≈2% of canonical) + purge index (≈0) | ≈0.5 |
| **s(0) total** | **≈30** |

NULL-array discipline is load-bearing: `skill_ids` NULL (not `'{}'`)
before first evidence/recompute costs 0 B; `'{}'` would add 16 B ×
(1.1 + 1) ≈34 B/job and break the freeze schema-only band alone.

**Evidence increment (per unit p, central assumptions):**

| Component | Derivation | B/job row |
|---|---|---:|
| Occurrence evidence | array (16+4·6=40) + dict_version 4 + truncated hash 17 = 61 × 1.1 | 67.1 |
| Job derived evidence | array (16+4·7=44) + dict_version 4 + fingerprint 17 + state Δ2 = 67 × `c_e` 0.6 | 40.2 |
| Partial GIN | (7 × 9.5 + 1.5 key overhead) × 0.6 | 40.9 |
| **Increment** | | **148.2** |

Truncated 16 B hashes are load-bearing (C-7): full 32 B occurrence hash
+ fingerprint adds ≈27 B/job and breaches the ceiling (§3.3).

### 3.2 s(p) vs freeze §8 (reconciled)

| p | This model s(p)=30+148p | Freeze §8 paired s(p) | Inside band? |
|---:|---:|---:|:---:|
| 0 | 30 | 24–40 | ✓ |
| 0.25 | 67 | 61.5–75.5 | ✓ |
| 0.5 | 104 | 99–111 | ✓ |
| 1.0 | **178** | 174–182 | ✓ |

The freeze increment 142–150 B/job is consistent with
(k_occ≈6, k_job≈7, c_e≈0.6, r_occ≈1.1, truncated hashes) — assumptions
the freeze left implicit are now explicit and sensitivity-tested below.
Initial-load transient (every canonical job stale, stale-index ≈22 B/job)
is not steady state and is excluded from s(0); Gate 5 measures sustainable
capacity after drain, matching the freeze definition.

### 3.3 Sensitivities (estimated; ceiling 200 B/job)

| Sensitivity | s(1) | Verdict |
|---|---:|:---:|
| Central | 178 | PASS (headroom 22) |
| W1 synthetic k (k_occ 7.5, k_job 8.52) | 197 | PASS (headroom 3) |
| `c_e` 0.75 | 199 | PASS (headroom 1) |
| `r_occ` 1.3 | 190 | PASS |
| GIN 12 B/posting | 189 | PASS |
| k_occ 5, k_job 6 | 166 | PASS |
| Full 32 B hashes (no truncation) | 205 | **FAIL** |
| W1 k **and** `c_e` 0.75 combined | ≈214 | **FAIL** |
| + occurrence claim index upgrade (OD-7) | s(0)+57, s(1)+≈6 | PASS @ p=1; s(0) re-priced |

Marginal PASS is real but thin under adverse-but-plausible production
shapes. Gate 4 corpus statistics (measured k, c_e, r_occ on the
integrated corpus) are the early-warning point (ST-4) — production
values are **not measured** today (W1 k is synthetic).

## 4. Ceiling verdicts and displacement

Corpus-shrink model (freeze §8 / D2 §3, restated): marginal regimes
`N0=(B−F_job)/m`, `N=(B−F_job−F_skill)/(m+s)`; D1 regime
`N0=B/avg`, `N=(B−F_skill)/(avg+s)`; displacement `= N0−N`.
B = 400 MiB / 340 MiB usable; E measured inputs §1.1. All displacement
figures **estimated** from measured inputs.

### 4.1 Displacement at model outputs (S1 design: F_skill = 10.91 MiB)

| Regime | Ceiling | p=0 (s=30) | p=0.25 (s=67) | p=0.5 (s=104) | p=1 (s=178) |
|---|---:|---:|---:|---:|---:|
| D1 avg/gross-400 | 7,900 | 4,045 ✓ | 5,148 ✓ | 6,230 ✓ | **8,331 ✗** |
| Marginal @400 | 8,400 | 4,334 ✓ | 5,506 ✓ | 6,653 ✓ | **8,876 ✗** |
| Marginal @340-usable | 7,300 | 4,172 ✓ | 5,148 ✓ | 6,104 ✓ | **7,956 ✗** |
| REINDEX @340 | 11,200 | 5,536 ✓ | 7,148 ✓ | 8,717 ✓ | **11,736 ✗** |

Fixed 10.91 MiB > 8 MiB ceiling: **FAIL (estimated)** at every p
(fixed does not scale with coverage). Marginal 178 ≤ 200: **PASS
(estimated, central)**. Displacement binds only as p→1; at today's
p=0 the design displaces ≈4.0–5.5K jobs (estimated), inside every
ceiling — the schema can land and measure before coverage forces the
decision.

### 4.2 Why the freeze reserve missed fixed (delta explained)

Freeze reserve F_skill 3–6 MiB traces to W5 §9's envelope
("dictionary heap + btree 2–4 MiB; trigram 1–3 MiB; weights 0.3/epoch;
total 3–8 MiB"), estimated at alias envelope 10–30K rows **without
measured text widths**. At measured v1 widths the alias heap alone
(W5-full columns) is 5.06 MiB and alias trigram ≈6.5 MiB — the envelope
was internally inconsistent with the W5 DDL at realized sizes. This
model replaces the envelope with measured-width bottom-up sizing; the
delta is evidence supersession, disclosed per freeze discipline
(SCHEMA_DESIGN C-1).

### 4.3 Decision options (priced; OD-2 — Uzair decision, not taken here)

| Option | Change | F_skill | Displacement @ p=1, s=178 | Fixed verdict |
|---|---|---:|---|---|
| **S1 (default build)** | Floor-slim design as specified; measure at Gate 3a; stop-and-report | 10.91 MiB | 8,331 / 8,876 / 7,956 / 11,736 — all breach Option A | FAIL |
| S2 | S1 + mapping table artefact-only (freeze amendment; Q-gates move fully to build artefacts, DB loses segregation CHECK enforcement) | 8.99 MiB | 7,805 ✓ / 8,314 ✓ / 7,393 ✗ (+93) / 11,043 ✓ | FAIL (8.99 > 8) |
| S3 | S2 + drop label trigram GIN (picker prefix-only; O2 amendment) | 7.79 MiB | 7,476 ✓ / 7,962 ✓ / 7,042 ✓ / 10,610 ✓ | PASS |
| S4 | Ceiling amendment: fixed ≤12 MiB (1-dict) + Option B displacement ceilings 9,000/9,600/8,500/12,800 (D2 §7, previously not accepted) | 10.91 MiB | S1 figures pass Option B ceilings | PASS under amended ceilings |
| S5 (modifier) | Weights retention current+2 instead of current+4 (freeze §3 amendment; shorter cursor servability) | −0.86 MiB/dict | S2+S5: F=8.13 — still fixed FAIL by 0.13 | — |

S3 is the only option passing every accepted ceiling without a ceiling
amendment, at the cost of two freeze amendments (mapping residency +
picker fuzzy). S4 keeps the full design and re-prices tolerance. S1
defers the choice to measured Gate 3a/Gate 5 evidence with stop-and-report
armed — recommended sequencing, since Gate 3a fixed measurement is exact
and cheap, and p=0 displacement passes under every option.

## 5. Churn and maintenance workspace (estimated; M18 measures)

- **Job GIN steady size:** 125K × c_e 0.6 × k_job 7 ≈525K postings ×
  9.5 B ≈**4.76 MiB** (upper sensitivity k 8.52, c_e 0.75: 7.24 MiB).
  Counted in marginal (§3), not fixed.
- **Dictionary-bump churn:** activation stale-marks + recomputes rewrite
  every eligible union → GIN dead postings accumulate until vacuum/
  REINDEX. Precedent ×3.10 growth per bump at small scale (measured
  precedent): transient GIN footprint ≈14.7 MiB central (22.4 MiB upper
  sensitivity) before maintenance.
- **REINDEX workspace:** `REINDEX CONCURRENTLY` builds the new index
  alongside the old: transient total ≈ old (churned ≤22 MiB) + new
  (≈5–7 MiB) ≈ **20–29 MiB**, inside the 60 MiB headroom reserved by
  the 340 MiB usable basis (freeze §8) — **PASS (estimated)**, and
  smaller than the existing largest index (≈29 MB, measured), so skill
  indexes never set the sequential-REINDEX peak. Full-set concurrent
  rebuild remains prohibited scheduling (freeze §8: 232.9 MB total
  indexes exceed headroom; sequential per-index only).
- **Weights churn:** each epoch publish inserts 6,309 rows and retires
  ≤1 epoch's rows; dead space ≈0.43 MiB per cycle, vacuum-reclaimed;
  PK REINDEX workspace <1 MiB (estimated).
- **Heap churn:** recompute/extraction UPDATEs on GIN-indexed columns
  are non-HOT (new tuple + GIN entries). The as-generated/REINDEX bloat
  ratio 1.30 (measured inputs) is already priced into the as-generated
  slopes; the production update-load churn multiplier is **not
  measured** — Gate 5 measures it under the churned-maintenance regime
  (freeze §7 accounting line).

## 6. M18 eight-field handoff draft (for Track E)

Current values are **estimated** (this model); Gate 5 replaces them with
measured capacity differences. E interim reserve (174–182 B/job +
3–6 MiB) stands until handoff — note the fixed reserve is superseded by
§2 evidence (C-1); E should plan trigger finalization against S1–S4
outcomes, not the 3–6 MiB figure.

| # | Field | Draft value |
|---|---|---|
| 1 | Dataset / revision basis | E 0024 anatomy (measured, disposable PG16.15, SHA `6fb94a93…`); C schema at Gate 3 reservation head (number TBD at reservation; R-a/R-b per MIGRATION_DEPENDENCY); dictionary v1 artefact hashes: dictionary `3b9f3598…`, registry `dabc0546…` (measured) |
| 2 | Marginal B/job | s(p) = 30 + 148p B/job row (estimated): p0 30, p.25 67, p.5 104, p1 178; sensitivities §3.3 |
| 3 | Fixed bytes by component | Dictionary 2.25 + alias 4.39 + mapping 1.92 + weights 2.15 (5 ep) + misc 0.20 = **10.91 MiB** estimated (13.06 two-dict worst) |
| 4 | Index bytes | Fixed indexes: dictionary 1.56 + alias 1.96 + mapping 0.70 + weights PK 0.70 (5 ep) ≈4.92 MiB (estimated, inside field 3 totals). Marginal index: job GIN ≈4.76 MiB @125K central (estimated, inside field 2) |
| 5 | Churn / workspace | GIN bump transient ≈14.7 MiB central (×3.10 precedent); REINDEX CONCURRENTLY transient ≈20–29 MiB < 60 MiB headroom (estimated); weights cycle ≈0.43 MiB |
| 6 | Coverage scenario | p = permitted share; today p=0 (0 classes acknowledged, measured freeze §12); displacement table §4.1 per p |
| 7 | Measurement method | Now: bottom-up from measured artefact widths (estimated). Gate 3a: disposable PG16+PG17 load of v1 artefact, `pg_total_relation_size` per table/index vs §2 lines. Gate 5: measured sustainable-capacity difference with vs without matching (identical datasets/revisions/maintenance), two-size slope for marginal, per-p scenarios, churned regime |
| 8 | Ceiling verdicts | Fixed **FAIL est.** (10.91 > 8); marginal PASS est. central (178 ≤ 200); displacement FAIL est. @ p=1, PASS @ p≤0.5; REINDEX workspace PASS est. Options S1–S5 §4.3 |

Admission-mechanism storage (freeze §7 accounting line): 0 B under the
advisory-lock design (SCHEMA_DESIGN §0.2); if Track B's limiter becomes
the admission mechanism, its state (B Gate 2B bound ≤1 MiB + displaced
jobs) is B-owned and added at handoff.

## 7. Stop-and-report triggers (mapped to model lines)

Breach of any accepted ceiling ⇒ stop-and-report (freeze §7/§8). Triggers
arm at the earliest measurement point that can evaluate them:

| ID | Trigger | Model line | Evaluated at |
|---|---|---|---|
| ST-1 | Fixed measured > 8 MiB | §2 total | Gate 3a dictionary load (exact) → OD-2 decision before R-b depends on it |
| ST-2 | Marginal s(1) measured > 200 B/job | §3.2 | Gate 5 capacity difference |
| ST-3 | Displacement measured > any Option A ceiling (7,900/8,400/7,300/11,200) | §4.1 | Gate 5, per coverage scenario |
| ST-4 | Integrated-corpus k_job > 8.5 **or** c_e > 0.75 **or** r_occ > 1.3 (early warning: projected s(1) > 197) | §3.3 | Gate 4 corpus statistics — before Gate 5 |
| ST-5 | GIN churn transient + REINDEX workspace > 60 MiB headroom share | §5 | Gate 5 churned regime; maintenance scheduling stop |
| ST-6 | Retained epochs/dicts exceed caps (current+4/dict, dict current+1) at any audit | §2 weights | Gate 3b retention tests + operational audit |
| ST-7 | Claim-latency evidence demands occurrence claim index | §3.3 (+57 B/job @ p=0) | Gate 5 claim measurement; adoption re-prices s(0) + §4.1 p=0 row before landing |
| ST-8 | Wave-2 dictionary exceeds ≈9,000 skills or ≈45,000 aliases | §2 growth | Pre-activation re-model (fixed scales ≈linearly) |

## 8. What gets measured, where (closing the estimates)

- **Gate 3a:** load dictionary v1 artefact into disposable PG16+PG17;
  record `pg_total_relation_size` + per-index sizes for every §2 line;
  replace estimated fixed with measured; ST-1 verdict. Also measures
  tuple-width assumptions (row ≈78 B alias etc.) directly.
- **Gate 3b:** retention/suspect mechanics (ST-6); GIN predicate
  definition parity (S2).
- **Gate 4:** integrated-corpus k_occ/k_job/c_e/r_occ (ST-4); picker
  EXPLAIN evidence (OD-3/OD-9 re-pricing if indexes change); W1-shape
  re-measurement with epoch validation in path.
- **Gate 5:** M18 realized measurement — capacity difference with vs
  without matching at two corpus sizes, per coverage scenario p,
  churned-maintenance regime, GIN B/posting from `pg_relation_size`
  (closing the W1 not-measured gap); ST-2/ST-3/ST-5 verdicts; eight-field
  handoff (§6) finalized with measured values.
- **Hosted:** not measured by any of the above; hosted displacement
  remains a Track F U-06 measurement (freeze §10).

**Skipped / not checked (ponytail):** no disposable-PG load was run for
this model (Gate 3a owns it — the model is built to be replaced line by
line by that measurement); per-page fill simulation and btree dedup
effects are inside stated ranges, not modelled exactly. Risk carried:
fixed-ceiling breach is predicted from measured widths, so S1 sequencing
(measure at Gate 3a, decide before coverage grows) is the control — if
Gate 3a measures materially above 11.5 MiB (range top), S3/S4 become
prerequisites for R-b, not Gate 5 afterthoughts.
