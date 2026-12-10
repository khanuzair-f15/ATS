# Track C Gate 5 integration verification — X3 + X4 + end-to-end pipeline

Overnight directive §9 (JI-PROMPT-2026-12-10-01). Worktree
`track-c-gate5int`, branch `track-c/overnight-gate5int`, base
`55c6503` (merged overnight tree: 3b + 3c + Gate 4 + sec 0035 +
DB fixes). Local commits only; **no push**. Hosted production
untouched throughout (revision 0021, extraction off).

**Environment (all results labelled by it):** disposable
PostgreSQL 16 on :55591 / PostgreSQL 17 on :55592 (own clusters,
synthetic data only — M23: 0 classes permitted for real
capture/derivation/retention; none used). Assembled integrated
chain: E 0025 → B 0026…0035 → F mf2 (relinked) → C 0033/0034 →
C provisional `0035_c_epoch_suspect_atomicity` (0035 lifecycle
asserted: suspect triggers 5→0→5 on downgrade/re-upgrade).
Dictionary v1 seeded **disposable-synthetic only** (production
DO NOT ACTIVATE unchanged); match runtime enabled in-process
only (production Gate 4 activation remains disabled). The cell
ran contended (load ≈3.5–4.8 on 1.5 CPUs, sibling tracks'
clusters active); contended timing results are labelled as such
and never upgraded.

**Mandatory skills read before work:** ponytail,
karpathy_guidelines, supabase, supabase_postgres_best_practices
(binding points applied: smallest complete change, surgical
edits, disposable-cluster verification, NullPool/pre-ping
defaults unchanged, keyset pagination, short transactions).

## Verdicts

| Item | Verdict | Evidence |
|---|---|---|
| B pin V3→V3.1 | **DONE, remotely verified** | PIN-01 + read-path verification @ `2fbe7437` (§1) |
| X3 (M24 PARTIAL → Gate 5) | **PASS** (local, integrated-disposable) | X3-01…13, PG16 13/13, PG17 13/13 (§2) |
| X4 (M24 PARTIAL → Gate 5) | **PASS** (local, integrated-disposable) | X4-00…08, PG16 9/9, PG17 9/9 (§3) |
| End-to-end pipeline | **PASS** (synthetic corpus) | E2E-01…14 + E2E-10b, both engines (§4) |
| V1 available verification | **SIMULATED metrics only; production V1 NOT MEASURED** | V1-01…04 (§5) |
| Gate 5 harness total | **41/41 PASS PG16, 41/41 PASS PG17** | `results_pg16.json`, `results_pg17.json` |
| M24 mapping | **41/41 PASS → M24 PASS at local integrated-disposable scope** | §7 (activation-phase items remain `BLOCKED_APPROVAL`) |

One product defect was found and fixed by this verification
(RM-C-G5I-02, §4.3/§8); one integration-chain gap was found and
closed in the assembled chain (RM-C-G5I-01, §1.3). No assertion
was weakened anywhere; harness defects were fixed in the
harness.

## 1. B pin update V3 → V3.1

### 1.1 §2 sizing text unchanged (PIN-01)

B amended `GATE5_CONTRACTS_V3.md` to V3.1 (B74 `42da6a6`,
candidate B73 `3492041`). Harness PIN-01 (both engines, same
result):

- V3.1 SHA-256
  `9747214c309f498817e72c2d64baba13b0dff94f61f91b53cef85b711a6ddc03`;
  V3 `9688ee29…`.
- **§2 byte-identical V3→V3.1: 15,011 bytes** (headings
  included); §2A 8,365 bytes incl. heading (8,234 body — same
  body measure as the V2→V3 check). Diff `dd1ce47..42da6a6`
  confined to amendment note, base-state candidate line, §8, §9.
  The §22 clause alignment (AL-1…AL-9) therefore carries over
  without amendment; `src/jobindex/skills/sizing.py` pin comment
  updated to `9747214c…` (comment only, no logic change).
- V3.1 deltas recorded in the contract pin (PERF-2026-12-10-10…13):
  harness teardown; staged claim revalidation in
  `_lock_generation` (lock order generation → task-queue → dedup
  advisory → job; C workers hold no task-queue claims, job →
  job_occurrence order unchanged); zero-page crash-outcome
  parity; SUSET `deadlock_timeout` removal + 40P01
  classification (C paths set no SUSET GUCs — grep-verified;
  only `SET LOCAL statement_timeout`, USERSET). B full
  regression on B73: 1,854 collected, offline 1,434/1,434, DB
  418/420 PG16 + 418/420 PG17 (4 timing failures solo-passed).

### 1.2 Remote verification (pin now remotely verified)

B's B60–B74 preservation landed after the task was assigned
(B75 `a5c406e`). C independently verified via the GitHub read
path (`call-read-tool`, no approval card), 2026-12-10:

- Remote HEAD `2fbe74374f4b26faf20f02a79f96c0ebac798dea`
  exists ("remove superseded S-1 duplicate migration
  0034_e_s1_contract"); `c981a814` beneath it (0033 deletion).
- `get_file_contents` of
  `docs/track-b-evidence-2026-12-08/GATE5_CONTRACTS_V3.md` at
  `2fbe7437` returns blob
  `7b2a55df1299e73f469aef87e78bbcd7724ff9b8`; its bytes hash to
  SHA-256 `9747214c…` — **byte-identical to the pinned text**.
- B matrix at B75: **46 rows — 31 PASS local / 11 PARTIAL /
  1 BLOCKED / 3 NOT MEASURED** ("Remote chain integrity"
  BLOCKED → PASS on the landed deletions; sole remaining
  BLOCKED = B35 timing, controlled-load run). C-owned rows:
  DEP-C-32 PARTIAL (segment re-proof = this run, §2.4),
  DEP-C-33 PARTIAL (post-beta f re-measurement retained),
  Gate 3 reserve PASS local, Gate 4 PASS local (integrated
  conformance = X3/X4 here), PERF-2026-12-07-07 PARTIAL
  (oversized relief gated on B53), PERF-2026-12-07-08 PARTIAL
  (Step 6 conformance; X3 evidence feeds it), B53 `R_part`
  PARTIAL (**adoption PENDING Uzair — C does not adopt**),
  B35 BLOCKED (C corpora available as conflict-freedom
  inputs), Migration chain PASS local (C provisional 0035
  renumbers after B `0035_reconcile_sweep` at central
  allocation).

`GATE3C_WORKER_CONTRACT.md` §2.0, C-3 and §8 item 1 updated
accordingly (pin = remotely verified SHA `2fbe7437`).
Remotely preserved ≠ integrated ≠ hosted.

### 1.3 RM-C-G5I-01 — C assembled chain lagged B head (found, closed)

C's assembled-chain tooling (`run_chain`) stopped B migrations
at `0032_staging_bound`. B's V3.1 candidate head is
`0035_reconcile_sweep`; B60 `0034_poll_anchor` adds
`rate_domain.last_poll_at`, which B's limiter code at candidate
`3492041` requires — X4 could not run against B's live limiter
on the old assembly (observed failure:
`column "last_poll_at" does not exist`). The Gate 5 assembled
chain now extends to B head in the V3 §8 order (E 0025 → B
0026…0035 → F mf2 relinked 0032→0035 in the assembled copy →
C 0033/0034 → C provisional 0035). All Gate 5 evidence below
runs on this integrated chain. Landing duty (coordinator):
the same extension is the Step 6 assembly input; C provisional
0035 renumbers after B 0035 with lineage re-verification.

## 2. X3 — production-shaped convergence (M24 remainder)

Remainder (M24 matrix): "the production-shaped M25 case (shared
enrichment budget, deadline budgets, source restrictions,
transient failures, fairness) is Gate 5". Harness shape:
boards A=300 (T7), B=120 (T4), C=30 (T1), D=150 (T5),
R=restricted 40; all detail-needing; contract-v1 follow-up
shape (listing ingest `detail_budget=0`, then one shared
20/run detail pass); arrivals A +5 runs 1–10, B +2 runs 1–5;
run 7 deadline-exhausted (budget 0); R permission grant at
run 12; transient detail failures on B b0000–b0009 (fail
twice) + `b-poison` (always fails); FULL-listing refreshes at
runs 10/20; fairness scheduler = aging (oldest pending first)
+ round-robin budget dealing at C's hook level. All detail
applied through the real persist path (WINDOWED segment
listings). **13/13 PASS on PG16 and PG17.**

| Check | PG16 | PG17 |
|---|---|---|
| X3-01 shared budget cap | max/run=20, runs=38 | same |
| X3-02 convergence | backlog→1 (poison only); drains A35 B26 C6 D27 | B27, rest same |
| X3-03 fairness | starved=[]; max_wait=35 runs | same |
| X3-04 restricted fail-closed → grant | R: 0 fetches/0 extractions pre-grant; drain run 19; enc=40; eligible=40 | same |
| X3-05 transient re-eligibility | b0000/1/2 extracted after failures (attempts=1, runs 12/22/26); poison stays `unavailable_retryable`, attempts=0 | runs 16/9/21 |
| X3-06 deadline exhaustion defers | run 7 fetches=0; backlog 567→572; no attempts consumed | same |
| X3-07 repeated refresh skips | refresh detail_calls=0; skipped_current=43 | same |
| X3-08 VA extraction content | a0000/5/10/15 → [1326, 1967, 5534] (kubernetes, python, +context) | same |
| X3-09 segment sizing V3.1 | backlog 200; starved segment `budget_deferred`; drain segment S=500 = `choose_segment_size` recomputed; elapsed 5.14 s ≤ reserve 5.82 s ≤ 12 s | elapsed 2.52 s |
| X3-10 oversized pool blocking | pool 19,000 → `oversized_pool_reserve`, `next_retry_at` set, job ineligible; classify(20000)=reserve, (40000)=memory, choose(20000)=None | same |
| X3-11 tier initial cohorts | drains inside frozen W (below) | same |
| X3-12 steady-state freshness | max staleness 1 run all boards; demand 12/run ≤ claims 13.3 | same |
| X3-13 overload labelled | demand 28 > boundary 19 → 8 unserved/run, backlog grows, no partial writes | same |

Final states (both engines): A success 350, B success 130 +
1 `unavailable_retryable` (poison), C 30, D 150, R 40 — every
converged posting extracted exactly through the shared budget;
deferral consumed no attempts; the poison posting remains
retryable-eligible, never terminally misclassified.

### 2.1 Freshness-tier verdict (frozen T1–T7, S_skill=20)

Initial-cohort drains vs frozen W: C (T1, W=6) drained run 6
— exactly at bound; B (T4, W=108) run 26/27; D (T5, W=188)
run 27; A (T7) run 35 with the unbounded-lag label (T7 has no
finite W; drain occurred because arrivals stopped — X3-13
shows unbounded growth under sustained overload, confirming
the label rather than violating it). Measured effective
service under shared-20 wiring: A 10.0, B 6.27/6.04, C 5.0,
D 5.56 extractions/run (the 20/run cap is shared across
boards; per-board service is scheduler-split). Claims-basis
recomputation at measured service (`0.665·S_eff`) is recorded
in `x3_tiers` measurements (C: W_recomputed=17 vs frozen 6 —
the frozen tier is the tighter bound and held; B/D
denominators go non-positive at split service, i.e. the
claims model at S_skill=20 dedicated does not directly
transfer per-board under sharing — the aggregate claims
budget is what binds, and X3-12 verifies it: sustained demand
12/run ≤ 13.3 claims budget → staleness 1 run on every board
for 15 runs). **Verdict: frozen tiers hold as freshness
bounds under shared-20 wiring at T1/T4/T5 sizes tested;
S_skill=20 sustained as the shared cap (X3-01); T7
unbounded-lag label confirmed.** H (tier table) unchanged:
the integrated S_skill is still 20; per-board split is
scheduler policy — the production scheduler must preserve the
aggregate claims budget and aging fairness (harness policy
proven here; B35 controlled-load timing remains the
coordinator's integrated run).

### 2.2 DEP-C-32 / DEP-C-33 disposition

- **DEP-C-32 segment re-proof: PASS (local).** X3-09: the
  deadline-starved segment deferred fail-closed
  (`budget_deferred`); the drain segment's S=500 equals
  `choose_segment_size` recomputed at V3.1 §2A, elapsed
  5.14 s (PG16, contended) / 2.52 s (PG17) ≤ reserve
  5.82 s ≤ 12 s ceiling. X3-10: oversized pool (19,000)
  blocked with backoff, liveness limitation explicit.
  Pairs coefficient 0.001 (approved) unchanged. Hosted
  coefficient re-measurement remains an activation duty.
- **DEP-C-33: planning value retained.** Sustainable churn
  measured c≈1.7%/cycle (demand 12/run served in full, X3-12);
  c=5% is the overload-labelled regime (X3-13). Post-beta
  re-measurement of f/c on real boards remains open (no real
  boards in scope; synthetic only).

**X3 → PASS.** The M25 production-shaped remainder (shared
budget, deadline budgets, source restrictions, transient
failures, fairness, large board, repeated refresh,
deadline exhaustion) is covered with evidence on both
engines. Dictionary-bump convergence is covered end-to-end
in §4 (E2E-11).

## 3. X4 — integrated admission conformance (M24 remainder)

Remainder: "integrated admission conformance against B's live
limiter". One integrated disposable stack: B limiter tables
from the assembled chain, B `PgRateLimiter` loaded from B's
candidate tree (`3492041` lineage), C match admission
(advisory-lock slots) + C extraction admission on the same
database. **9/9 PASS on PG16 and PG17.**

| Check | Result (both engines) |
|---|---|
| X4-00 limiter tables from chain | `job_enrichment, rate_domain, rate_reservation, rate_waiter, search_rate_limit_bucket` present |
| X4-01 rejection consumes nothing | rejected=True; reservations 1→1 |
| X4-02 cooldown blocks then admits | inside-cooldown rejected; admitted after |
| X4-03 limiter concurrency cap across instances | second instance rejected; inflight 1→0 |
| X4-04 extraction admission deferral | 3 deferred `unavailable_retryable` attempts=0 under cooldown → all success after clear |
| X4-05 no double-admission | 6 standard racers → exactly 2 admitted, slots {0,1}; 4 quota racers → exactly 1, QUOTA_FULL reason |
| X4-06 quota within total saturation | quota+standard held → both classes reject; release → admit |
| X4-07 C admission = 0 B/job | 100 match admissions: limiter row counts delta=0, relation sizes 172032→172032; WAL/admission 82 B (PG16) / 0 B (PG17) vs limiter admissions writing reservations |
| X4-08 HTTP saturation deferral | saturated POST → 503 `MATCH_ADMISSION_FULL` + Retry-After=1; epoch row unchanged; free after release → 200 |

X4-07 WAL figures are environment-sensitive (background WAL
in the measurement window inflates the limiter side on PG16);
the hard claim is the zero row/size delta on every B limiter
table across 100 C admissions — **C admission claims 0 B/job,
verified**. Deferral correctness: limiter rejection and
admission saturation both defer without consuming attempts
and without partial writes (X4-01/04/08); no double-admission
across instances on either admission system (X4-03/05).

**X4 → PASS.**

## 4. End-to-end pipeline

Synthetic boards E1=120, E2=90, E3=110 (+25 duplicate pairs
E1/E3, +80 mid-walk) on top of the X3 corpus (epoch-1
eligible=817). Path: permitted(synthetic) ingestion →
normalization → extraction hook → VA occurrence → canonical
recompute → epoch publish → POST /api/match (real FastAPI app
via ASGI transport; API rate quota overridden with a
high-limit in-memory limiter — harness-only, labelled; match
admission under test is the PG advisory admission) → keyset
pagination walk. **15/15 PASS both engines** (E2E-01…14 +
E2E-10b; X4-08 counted in §3).

### 4.1 Serving exactness vs frozen floors

- E2E-01: VA occurrences exact; canonical union over cluster
  members = [633, 1286, 1326, 1967, 2006, 5534, 11118].
- E2E-02 keyset walk exact vs uncapped reference (ids +
  scores + bounded flag): py_k8s 274/274, mixed 817/817,
  single_sql 467/467, docker_pg 239/239.
- E2E-03 frozen B2g floors: **R@20=R@100=R@500=1.000,
  overlap=1.000** on all four queries (floors 0.95/0.90/0.85/
  0.75) — exactness makes floors trivially met on this
  synthetic corpus; labelled synthetic, not a hosted recall
  claim.
- E2E-04: A-pruned form exact-or-labelled (`a_pruned`,
  exact=True, walk=817). E2E-05: 1 ms statement-timeout
  injection → 503 `MATCH_TIMEOUT`, next request 200.
- E2E-06 mid-walk epoch publish: page-1 (epoch 1) +
  continuation 877 = expected 877, all pages epoch 1
  (pinned), while epoch 2 (eligible 897) is current for new
  walks.

### 4.2 Revocation mid-pipeline (0035 same-tx close)

- E2E-07: revocation tx → in-tx epoch `suspect`, E2 eligible
  90→0, stale-marked 90/90 (presence + weights close in the
  same tx per 0035); rollback restores epoch `current`,
  eligible 90.
- E2E-08: committed revocation → page-1 503
  `MATCH_EPOCH_RECOMPUTING`, in-flight cursor 400
  `MATCH_CURSOR_EPOCH_UNSAFE` (restart semantics).
- E2E-09: recompute → E2 eligible 0, current=90; publish
  epoch 3: df_docker 239→149 (exactly E2's 90 contribution
  removed); walk=149 with 0 E2 jobs.

### 4.3 Dictionary bump mid-pipeline (+ RM-C-G5I-02)

Synthetic v2 artefact (SQL 11118 retired_in=2, aliases
dropped, manifest rehashed) built in scratch; registry
retired_in=2; flip tx supersedes v1 / activates v2.

- E2E-10: flip → eligible 0; page-1 sentinel 200 empty
  (`weights_epoch=0`); old cursor 200 empty.
- E2E-10b (new): with v2 active in DB but the v2 artefact
  not deployed at the default dictionary dir, a persist pass
  defers **fail-closed** (extracted=0, 0 dv2 occurrences, dv1
  evidence untouched) — the artefact/DB divergence failure
  shape is safe. Production activation deploys the artefact
  with the flip.
- **RM-C-G5I-02 (product defect, FIXED):** with the artefact
  deployed, re-extraction crashed: `_with_record` mutated the
  session-attached occurrence's `skill_dict_version` to 2
  ahead of the extraction write-back; autoflush persisted
  `skill_dict_version=2` against stale dv1 evidence and the
  registry fence rejected retired skill 11118
  (`skill_id 11118 not valid for dict_version 2`), failing
  the whole persist tx. A production dict bump retiring any
  skill present in evidence would have broken ingestion.
  Fix (`src/jobindex/skills/worker.py`): the in-hook snapshot
  now mirrors exactly what the staged fenced write persisted
  — dict/hash pins move only on success records (as in
  `_staged`), attempts capped identically, purge shape
  mirrored. Regression: unit test
  `test_with_record_mirrors_staged_write_pins` (13/13 in
  `test_gate3c_units.py`) + E2E-11 below. mypy --strict
  clean; ruff clean.
- E2E-11: re-extract via real persist path → v2_success=
  1164, extracted=1164, v1 eligible remaining=0, SQL in v2
  jobs=0. E2E-12: retired-id write-back fenced by registry
  trigger. E2E-13: publish (2,1) → v2 walk 403/403 exact;
  SQL query → 400 `MATCH_SKILL_SET_INVALID`; old dv1 cursor
  → 503 recomputing under v2 runtime, then 400
  `MATCH_CURSOR_DICT_RETIRED` after v1 retirement (epoch
  superseded first per the 0033 retirement guard).
  E2E-14: picker smoke dv2 → 200, 2 hits.

## 5. V1 available verification (synthetic only)

C4 harness fresh-partition protocol, fresh split seed
**20261210** (never used before), synthetic corpus 1,295
postings. **All metrics simulated; production V1 NOT
MEASURED** (no permitted real labelled data; M23 0 classes —
never substituted).

- V1-01: leakage check passed (1,192 groups; straddling=0,
  cross-split violations=0, cluster overlap=0, description
  hash overlap=0; max cross-split similarity 0.5062).
- V1-02: held-out (532 postings) simulated P=1.0 R=1.0,
  harness exit 0 against frozen floors `v1-accepted-2026-12-08`.
- V1-03: watchlist ambiguity tokens remain **not_measured**
  (held-out token support: rust 10, excel 11, spring 9,
  swift 10, ruby 10 — all < MIN_TOKEN_POSTINGS=30).
- V1-04: production V1 status asserted not measured from the
  harness report (`launch_v1_status`).

## 6. Regression repeat on the integrated chain

Same suites as the merged-tree verification (§32), re-run on
the Gate 5 integrated chain (B head 0035 + C provisional
0035) with the RM-C-G5I-02 fix and the V3.1 pin (comment
only). Baselines from MERGE_REPORT (merged tree @ `55c6503`).

| Suite | Merged baseline (§32) | Gate 5 integrated chain |
|---|---|---|
| Offline canonical | 1,894 / 0 / 1 skipped / 303 deselected | **1,895 / 0 / 1 / 303** (delta = +1 RM-C-G5I-02 regression test; proxy-env sanitization incl. `no_proxy` unset — cell `NO_PROXY` bracketed-IPv6 entries break httpx URLPattern parsing; environmental, §8) |
| DB segment A (canonical) PG16 | 265/265 | **264/265** — 1 failure = greenhouse-scale wall-clock ceiling (RM-C-G5I-03) |
| DB segment A PG17 | 265/265 | **264/265** — same single ceiling failure |
| DB segment B (Gate 4) PG16/PG17 | 17/17 | **17/17 both** |
| DB segment C (sec battery) PG16/PG17 | 21/21 | **21/21 both** |
| Gate 3c harness PG16/PG17 | 40/40 | **40/40 both** (SCALE-pool-1000: S=500, elapsed 4.97/5.58 s ≤ reserve 11.41 s) |
| Gate 3b M24 matrix PG16/PG17 | 121/121 | **121/121 both** |
| Ruff (src/tests) | clean | clean (harness files carry pre-existing harness-class lint noise, same as gate3c harness) |
| Mypy strict | clean (41 files) | clean on changed product file (`worker.py`) |

Segment A failure detail (both engines, identical):
`test_1500_posting_parse_and_ingest_bounds` — functional
assertions all pass (1,500 new / 0 rejected / repeat 0/0/1,500
unchanged); only the wall-clock ceiling missed: ingest_new
63.7 s (PG16) vs 60 s bound (bound = ~7× the 2026-12-07
measurement of 8.60 s). Disposition in RM-C-G5I-03 (§8):
contention, bound unchanged. Segment A is therefore reported
as 264/265 with the 1 labelled contended-timing, never
upgraded to a pass.

## 7. M24 mapping update

| ID | §32 status | Gate 5 status | Evidence |
|---|---|---|---|
| X3 | PARTIAL | **PASS** | §2 (X3-01…13 both engines) |
| X4 | PARTIAL | **PASS** | §3 (X4-00…08 both engines) |
| all other 39 | PASS | PASS (re-proven) | matrix repeat 121/121 both engines on integrated chain (§6) |

**Counts: PASS 41 · PARTIAL 0 · NOT-RUN 0 · total 41.
Overall M24: PASS at local integrated-disposable scope**
(synthetic corpora, disposable PG16/PG17, integrated chain).
This is not a hosted, integrated-candidate, or
activation-ready claim.

Activation-phase items remain **`BLOCKED_APPROVAL`** with
reasons (unchanged from §30/§32; none is an M24 ID):

- F kill-switch live re-proof (QF-11(b)) — needs F activation
  prompt + production-secret environment.
- Production-secret vector re-runs; salt rotation drill —
  production secrets do not exist in this scope.
- Epoch-manager resolution automation proof — harness
  resolutions here are manual M22 §4.2 clearing (suspect →
  superseded before publish), not the automation proof.
- Gate 4 worker proof under production wiring (Gate 4
  activation disabled; runtime enabled in-process only here).
- Integrated definer re-verification after 0035 lands under
  its central number (renumber re-run at Step 6 assembly).
- Dictionary activation (human review outstanding;
  DO-NOT-ACTIVATE guard enforces) and hosted V1/V6 launch
  gates (hosted not measured).
- B53 `R_part` adoption (Uzair decision; C does not adopt);
  B35 controlled-load timing (coordinator's integrated run);
  C7 at 125K scale + realized-density storage authority
  (D-2) — Step 6 items, not M24 IDs.

## 8. Problem register (RM-C-G5I)

- **RM-C-G5I-01 — C assembled chain lagged B head.**
  Severity: integration-blocking for X4. Found: B limiter at
  V3.1 candidate requires `rate_domain.last_poll_at` (B60
  0034); C assembly stopped at B 0032. Disposition: FIXED in
  Gate 5 assembly (chain extended to B `0035_reconcile_sweep`,
  F mf2 relinked in copy); Step 6 assembly inherits the
  extension; C 0035 renumber duty stands. Status: CLOSED
  (local), landing duty with coordinator.
- **RM-C-G5I-02 — dict-bump re-extraction breaks on retired
  skills in existing evidence.** Severity: high (production
  dict bump would fail ingestion txs). Root cause:
  `_with_record` snapshot diverged from the staged fenced
  write; autoflush persisted `skill_dict_version` ahead of
  write-back against stale evidence; registry fence rejected.
  Fix: snapshot mirrors staged write exactly
  (`src/jobindex/skills/worker.py`). Regression: unit test +
  E2E-11/12/13. Status: FIXED + VERIFIED (both engines).
- **RM-C-G5I-03 — greenhouse-scale ingest ceiling under cell
  contention.** Severity: low (timing ceiling only; all
  functional assertions pass). Evidence: segment A both
  engines 264/265, sole failure ingest_new 63.7 s vs 60 s
  ceiling (7× the 2026-12-07 baseline 8.60 s); solo re-runs
  62.8 s (integrated chain) and **63.7 s on the pre-Gate-5
  chain** (B to 0032, merged-tree shape) — chain extension
  and Gate 5 code changes exonerated (`_with_record` is
  unreachable on this path: no active dictionary in the test
  DB → hook defers without snapshot transitions). Cell load
  ≈3.9–4.8 on 1.5 CPUs throughout, with Track B's Gate 5
  harness and its PG cluster active (top CPU consumers);
  parse (CPU-only) degraded 2.0× while ingest (DB-bound)
  degraded 7.3× — shared-DB contention signature. Precedent:
  §32 recorded the identical failure mode on the merged tree
  ("passed isolated and in final runs, bound unchanged");
  Track D ERR-183 root-caused the same class (ingest
  64.6–77.4 s vs 60 s under load), OPEN pending CI.
  Disposition: **environmental contention; bound unchanged;
  controlled-load re-verification joins B35/ERR-183 at the
  integration gate (coordinator).** Does not block X3/X4/M24
  (no M24 ID covers this ceiling; matrix 121/121). Status:
  OPEN (integration-gate re-verification), not a Gate 5
  code defect.

Harness defects found and fixed during the run (not product
defects, recorded for audit): FULL-completeness partial
listings flipping `is_live` (fixed: WINDOWED segment
listings); detail bypassing description-hash update (fixed:
real persist path); B ratelimit import `sys.modules`
registration; asyncpg `pg_lsn` cast; TestClient cross-loop
pool use (fixed: ASGI transport in-loop); X3 cohort definition
excluding the poison probe; dict-retirement guard sequencing
(supersede epochs, `retired_at` stamp).

## 9. Boundaries / non-claims

- Hosted: **not measured** (no hosted contact). Local
  disposable ≠ integrated candidate ≠ hosted ≠
  activation-ready.
- Dictionary v1 **DO NOT ACTIVATE** in production (disposable
  synthetic activation only here). Gate 4 activation disabled
  in production. Quota numerics `not_frozen` (admission caps
  ≤2/≤1 verified as mechanism, not as production quota
  policy). V6 hosted benchmark remains the production gate.
- Fairness scheduler proven here is the harness aging+RR
  policy at C's hook level; the production scheduler must
  preserve aggregate claims budget + aging (B35 controlled-
  load run is the coordinator's integrated proof).
- Epoch publish/resolution in the harness mirrors M22 §4.2
  manually; epoch-manager automation is not proven.
- Integration accepted: no. Production ready: no. Step 6
  assembly, renumbering, S1 dispatch, and all activation
  decisions remain coordinator/Uzair-gated.

## Reproduction

```
cd plans/track-c-resume-matching/c7-gate3-entry/gate5-int
~/workspace/jobindex-q22/venv/bin/python run_gate5int.py --engine both
~/workspace/jobindex-q22/venv/bin/python run_regression.py db --engine both
~/workspace/jobindex-q22/venv/bin/python run_regression.py harnesses --engine both
```

Evidence: `results_pg16.json`, `results_pg17.json`,
`v1_fresh_partition.json`, `merged_db_results_pg{16,17}.json`,
harness result copies in this directory.
