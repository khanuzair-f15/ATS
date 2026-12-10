# M24 Gate 3b full matrix — completion on the migrated schema (pre-3c)

**Date:** 2026-12-10. **Branch:** `track-c/c7-gate3-entry`.
**Verification:** disposable PG16.16 + PG17.12, migrated schema
(0033+0034 on the assembled integrated chain); hosted not
measured; dictionary DO NOT ACTIVATE; no ingestion integration
(Gate 3c). Harness: `run_full.py` — **121/121 PASS on both
engines, identical verdict sets** (`results_pg16.json`,
`results_pg17.json`). Spec-API serving surface = frozen
cursor/keyset/IDF code over `match_eligible_job` + the migrated
epoch registry; weights artefacts are harness df snapshots per
published epoch (S11 residency mirror).

**Mapping movement: PASS 24 · PARTIAL 9 · NOT-RUN 8 →
PASS 39 · PARTIAL 2 · NOT-RUN 0 (= 41). Overall M24 is not
declared PASS** — X3/X4 remain PARTIAL (Gate 5 production-shaped /
integrated conformance, per the test plan's own execution order),
and the full matrix repeats integrated at Gate 5 with F re-proof
at activation (QF-11(b)).

## What moved and why

### PARTIAL → PASS (9)

- **P4 (dictionary bump during batch):** batch-scale row
  versioning implemented and verified — segmented reprocessor
  (40 jobs, per-segment pin recheck): rows carry the dict_version
  they were extracted under; flip between segments stale-marks all
  v11 materializations (currency predicate serves none); stale-pin
  recompute fenced by the definer write; `success`→`outdated`
  re-eligibility exact (21/21 v11 rows); batch resumes under v12
  with no mixed-version materialization; mid-segment flip
  serializes on the in-flight segment's job lock, in-flight v12
  recompute then fences, evidence stamp unrewritten. Integrated
  worker re-proof remains Gate 3c (matrix repeat).
- **P9 (E retention eviction):** tombstone semantics run on the
  migrated E schema — `closed_evicted` and `quota_deferred`
  writes per S-5 kinds, both kind-conflation CHECK rejections,
  shed-stage consistency, eviction sequence (close → tombstone →
  occurrence delete → job delete), recompute-after-eviction 0
  rows/no resurrection, re-admission with no inherited skill
  evidence, tombstone carries no skill columns, reader denied.
  E's eviction worker producing these writes on the real persist
  path re-proves at Gate 3c/5.
- **P11 (concurrent duplicate extraction):** F-3B-6 generation
  fencing implemented and verified as `skill_worker`: claim =
  `skill_attempts` CAS increment (generation token, exactly one
  winner per generation), write-back fenced on (generation,
  attemptable state, description-hash pin, active-dict pin);
  stale generation cannot overwrite; exactly one durable write;
  attempts bounded (claim refused at 5, CHECK backstop). B-side
  fencing integration remains Gate 5.
- **E3 (differential oracle, current epoch):** spec-API oracle —
  57 query executions phase 1, 128 at epochs 4+3 (≥50 frozen
  queries + full walks + error paths): B vs B+R responses
  **byte-identical** (bodies incl. cursors; deterministic job ids)
  and weights tables identical (df excludes restricted corpus by
  construction, asserted directly). Restricted-only skill 9:
  zero results, no restricted ref in any body.
- **E4 (oracle vs every servable historical epoch):** oracle run
  at epoch2 + epoch3 (superseded_safe) and epoch3 + epoch4 —
  byte-identical per epoch; epoch2 retirement under 2-epoch
  retention verified mid-oracle.
- **E7 (ordering-only leakage):** ordering is inside the
  byte-identical bodies and walk ref sequences (asserted
  separately via walkrefs snapshots).
- **E8 (error-path leakage):** invalid-cursor and retired-epoch
  error bodies byte-identical with/without restricted probes;
  bodies carry no counts/epoch numbers.
- **C5 (cursor stability mid-walk):** page-1 cursor, then
  eviction of an upcoming and an already-returned job, insertion
  of a new top-rank job, and an epoch publish (weights shift):
  walk completes on the pinned epoch snapshot (order = pinned-
  epoch order), evicted upcoming absent, returned eviction
  harmless, new job before cursor not revisited, no duplicates;
  after the pinned epoch retires, the same cursor restarts
  cleanly (`MATCH_CURSOR_EPOCH_RETIRED`), never mixes epochs.
- **X1 (retryable/terminal transitions):** transition table exact
  over all 140 (state, event) pairs against `state.py` (legal
  edges produce the table target; illegal raise); terminal states
  have no retry edge and are never eligible; attempts bounded per
  (hash, dict_version) scope (5 transient failures exhaust;
  dict bump / content change start a fresh scope); re-eligibility
  rules exact (dict bump success→outdated, permission grant
  blocked→pending, withdrawal→purge); legal edges persist on the
  migrated schema, unknown-state and success-shape violations
  rejected by CHECKs.

### NOT-RUN → PASS (6)

- **C1 (cursor tampering):** F test vectors re-run exactly
  (cursor_key, fingerprint_key, fingerprint, filter hash, dated
  cursor byte-identical); every bound-field tamper (v, kid, fp,
  dv, we, fv, fh, score, sort_at, job_id) rejected as
  `MATCH_CURSOR_INVALID` against the migrated epoch registry;
  filter/skill/formula changes → `SKILL_SET_CHANGED`;
  parameter-enumeration asserted (all `MatchQuery` fields bound);
  MAC-valid unretained-dict cursor → `DICT_RETIRED`.
- **C2 (cross-session fingerprint):** same skill set, different
  salts → different fingerprints; cross-session cursor rejected;
  short-salt construction raises (unsalted fingerprint absent);
  domain separation asserted (fingerprint cannot replay as MAC).
- **C3 (kid rotation):** previous kid validates inside the 24 h
  window, rejected after; compromise revocation immediate;
  salt rotation invalidates prior cursors. **Defect found and
  fixed (F-3B-8):** `KeyRing` accepted a previous bundle with no
  deadline (unbounded dual-verify window), contradicting the F
  interface §3.2; `cursor.py` now refuses construction without
  `previous_valid_until` (and previous == current kid), with a
  regression test (`test_cursor.py`, 45 passed).
- **C4 (keyset NULL sort_at):** full walk = reference order over
  a 5,000-candidate corpus (page 250, 20 pages, no dups/skips at
  the NULL boundary); NULL block follows dated rows in every
  score group; Python reference = SQL order. Schema fact
  recorded: real `job.sort_at` is GENERATED
  (`coalesce(posted_at, first_seen_at)`) NOT NULL, so the NULL
  region is unreachable through the column today; the frozen
  NULLS LAST predicate is proven over a synthetic NULL projection
  (exactly 500 NULLs) and remains correct if the schema relaxes.
- **C7 (deep-page cost parity):** page after rank 4,000 costs no
  more than the first page — EXPLAIN (ANALYZE, BUFFERS): PG16
  deep 5,884 vs first 16,135 buffers; PG17 deep 10,519 vs first
  29,858 (deep ≤ 1.5× first, M21). Honest caveat: pages measured
  sequentially (first page cold), so the margin partly reflects
  cache warmth; the structural basis is keyset discipline (both
  pages scan the same candidate set, no OFFSET blow-up; deep page
  = reference ranks 4000–4019 exactly). Gate 5 repeats at 125K
  scale with controlled cache state.
- **C8 (admission interplay):** PG advisory admission
  (`admission.py`, 2 global slots) full → 503
  `MATCH_ADMISSION_FULL`; epoch state untouched; the same cursor
  succeeds on retry after a slot releases. Suspect-epoch page-1
  503 `MATCH_EPOCH_RECOMPUTING` is distinguishable, cursor pinned
  to a suspect epoch → `EPOCH_UNSAFE`, and the same cursor serves
  again after resolution. B integrated admission pinning remains
  Gate 5 (matrix repeat).

### NOT-RUN → PARTIAL (2, sharpened)

- **X3 (budget-deferred convergence):** bounded convergence run
  on the migrated schema: 250 postings, 20/run budget, arrivals
  5/run for 10 runs — all extracted within ≤20 runs, extraction
  order exactly oldest-first, deferral consumes no attempts,
  deferred rows remain eligible next run. **Remainder:** the
  production-shaped M25 case (shared enrichment budget, deadline
  budgets, source restrictions, transient failures, fairness) is
  Gate 5 by the test plan's own execution order. Unblock: Gate 5
  integrated run.
- **X4 (limiter rejection ⇒ budget_deferred):** state mapping
  exact at contract level — from every attemptable state, limiter
  rejection lands in `budget_deferred` with attempts preserved
  and eligibility intact; terminal states are never resurrected;
  `budget_deferred` is not skip-current. Matches B Gate 5
  contract deferral semantics (V2 §2 fail-closed `None`-means-
  defer; §8 deferral bookkeeping). **Remainder:** integrated
  admission conformance against B's live limiter (ADMISSION_DESIGN
  conformance plan) is Gate 5. Unblock: B Gate 5 integrated
  conformance run.

## Coordinator fold no-conflation check (FOLD, 9/9 both engines)

Divergent-stamp case: approve decided later but recorded first,
revoke decided earlier but recorded second — publication fold
(decided_at-primary) approves, skill fold (recorded_seq total
order) revokes; two-key AND blocks eligibility. Same-stamp
conflict: publication fold fails closed (ambiguity), skill fold
decides by recorded_seq. Static assertions: skill ordering is
`recorded_seq` comparison in `approval_fold.py`; publication
ordering is `(decided_at, recorded_at, record_seq)` in
`publication_recording.py`; eligibility composes the two distinct
folds — no shared ordering code path. Fold ordering stands per
coordinator disposition; **F countersignature pending at 3b
review** (recorded in checkpoint §25 + register delta).

## Kill-switch interaction at schema level (KS, 7/7 both engines)

Global publication revoke + suspect-mark in the revocation
transaction: revoked-source jobs excluded at commit; page-1
during suspect recomputation → 503 `MATCH_EPOCH_RECOMPUTING`;
in-flight cursor → `EPOCH_UNSAFE`; epoch marked unsafe and a
fresh epoch published → old cursor restarts, never served stale;
fresh epoch serves without revoked-source jobs; epoch-0 sentinel
(zero-approval state) serves 200-empty. F re-proves the
kill-switch integrated at activation (QF-11(b)) — that duty is
unchanged.

## Findings

- **F-3B-6 CLOSED:** generation fencing protocol (claim CAS +
  fenced write-back) verified as `skill_worker`; Gate 3c worker
  adopts it (worker contract §8 item 3 updated). No generation
  column required.
- **F-3B-7 (new, Gate 3c duty):** cursor payload `job_id` is an
  integer in the frozen cursor code while real `job.id` is uuid;
  the harness carries `uuid.int` (128-bit) in the payload.
  Production serving must pin the uuid↔cursor-id encoding at
  Gate 3c (payload range validation + keyset predicate typing).
- **F-3B-8 CLOSED (defect fixed):** unbounded previous-kid window
  was constructible in `KeyRing`; now refused at construction
  with regression test. C3's criterion (window behaviour exact)
  holds after the fix.
- F-3B-3/F-3B-4 remainders unchanged: owner-forced flags remain
  a measured trust boundary; integrated worker re-proof at 3c.

## 41-ID mapping (final, this milestone)

| ID | Status | Evidence (this milestone unless noted) |
|---|---|---|
| S1 | PASS | Gate 3a chain cycle (prior) |
| S2 | PASS | Gate 3a parity (prior) |
| S3 | PASS | Gate 3a (prior) |
| S4 | PASS | prior |
| S5 | PASS | prior |
| S6 | PASS | Gate 3a chain (prior) |
| P1 | PASS | prior (re-proved 3a) |
| P2 | PASS | prior (R1 schema-enforced) |
| P3 | PASS | prior |
| P4 | PASS | batch versioning run (14 checks) |
| P5 | PASS | prior |
| P6 | PASS | prior |
| P7 | PASS | prior |
| P8 | PASS | prior |
| P9 | PASS | tombstone semantics run (12 checks) |
| P10 | PASS | prior |
| P11 | PASS | generation fencing run (10 checks) |
| P12 | PASS | prior |
| E1 | PASS | prior |
| E2 | PASS | prior + retired-cursor oracle path |
| E3 | PASS | spec-API oracle ≥50 queries + walks + errors |
| E4 | PASS | oracle at every servable epoch (2,3,4) |
| E5 | PASS | prior |
| E6 | PASS | prior + suspect 503 in C8/KS runs |
| E7 | PASS | ordering inside byte-identical oracle |
| E8 | PASS | error bodies byte-identical |
| C1 | PASS | tamper matrix + F vectors (22 checks C1–C3) |
| C2 | PASS | cross-session run |
| C3 | PASS | rotation run + F-3B-8 fix |
| C4 | PASS | NULL walk + generated-column fact |
| C5 | PASS | mid-walk eviction/publish run |
| C6 | PASS | prior |
| C7 | PASS | deep-page buffers parity (5K scale) |
| C8 | PASS | PG admission + cursor retry run |
| X1 | PASS | 140-pair transition table + DB persistence |
| X2 | PASS | prior |
| X3 | PARTIAL | bounded convergence run; M25 production-shaped = Gate 5 |
| X4 | PARTIAL | mapping exact vs contract; integrated conformance = Gate 5 |
| R1 | PASS | prior |
| R2 | PASS | prior |
| R3 | PASS | prior |

**Counts: PASS 39 · PARTIAL 2 · NOT-RUN 0 · total 41. Overall
M24 is not declared PASS.**

## Remaining blocked on 3c / integration / hosted / C2

- **Gate 3c:** ingestion integration on the real persist path —
  seam X1–X14 re-proof there, worker-contract execution
  (generation fencing, batch versioning, adaptive sizing under
  B V2 §2), C-specific recompute cost measurement, F-3B-7 cursor
  id encoding pin.
- **Gate 5:** X3 production-shaped convergence, X4 integrated
  admission conformance, full matrix repeat integrated, C7 at
  125K scale, realized-density storage authority (D-2).
- **F activation re-proof:** M22 behaviours + kill-switch
  integrated (QF-11(b)); fold countersignature at 3b review.
- **Hosted:** V1/V6 launch gates; nothing hosted measured.
- **C2:** dictionary activation still prohibited (human review
  outstanding; DO-NOT-ACTIVATE guard enforces).

## Reproduction

```
~/workspace/jobindex-q22/venv/bin/python run_full.py            # both engines
~/workspace/jobindex-q22/venv/bin/python run_full.py --engine 16
```

Scratch: `gate3a-reproof-scratch` (shared with run_reproof;
clusters stopped after). Labels: disposable-measured
(PG16.16/PG17.12); hosted not measured; spec-API serving surface
labelled (frozen code over migrated schema; integrated serving
stack re-proof at Gate 3c/5 + F activation).
