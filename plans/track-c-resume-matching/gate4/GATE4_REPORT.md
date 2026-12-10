# Gate 4 report — matching API (Workstream C)

**Branch:** `track-c/overnight-gate4` (base `69585f4`). **Scope:**
`POST /api/match` + skill-picker backend only; no frontend, no
resume parsing, no hosted access, no push (local commits only).
**Activation state: DISABLED** (`JOBINDEX_MATCH_ENABLED` unset;
quota class separately disabled) — see §6.

**Environment (measured):** disposable PostgreSQL 16.16
(`127.0.0.1:55541`, db `gate4_pg16`) and 17.12 (`127.0.0.1:55542`,
db `gate4_pg17`), `shared_buffers=128MB`, `work_mem=16MB`. Corpus:
frozen 125,000-job synthetic (seed 20261208, 112,448 eligible,
3% NULL `sort_at`), accepted `idf1000_ln_v1` weights. Host: 1.5
shared CPUs (cell). **Contention: host load 14–22 throughout
(sibling tracks active) — all latencies below are contended-cell
numbers, labelled as such; hosted behaviour NOT measured (V6).**

**Thresholds (untouched):** R@20≥0.95, R@100≥0.90, R@500≥0.85,
capped-sequence overlap≥0.75; median ≤500 ms / p95 ≤1,000 ms;
2 s statement timeout; ≤2 concurrent match executions, ≤1
quota-class (200-skill); 5,000 cap, `bounded:true` iff E>5,000.

## 1. What was built

- `matching/service.py` — single-transaction (REPEATABLE READ)
  match execution: precheck validation (no connection held),
  snapshot dict/epoch reads, W4 cursor validation, class-aware
  admission (`quota.try_acquire_class_pg`), `SET LOCAL
  statement_timeout=2000`, exact integer scoring, 5,000 cap with
  `bounded`, NULL-aware keyset paging, QF-13a page-1 503,
  allowlisted logging. Score: single final floor
  `floor(10000·matched_w·min(count,5)/(user_w·5))` — the
  `min(count,5)/5` factor is the frozen small-count confidence
  adjustment (Gate 1 §5). Order `final_score DESC, sort_at DESC
  NULLS LAST, id ASC` (production `id` is UUID; cursor `job_id`
  extended to UUID text, bound-field set unchanged, RM-C-G4-01).
- Scoring forms (C3 routing via `quota.select_shape`): **A_ARR**
  exact weight-array single-pass (GIN bitmap → unnest intersection
  → `sum(W[s])` → score → capped top-N → keyset); **A-pruned**
  exact branch-and-bound (overlap-top-20,000 pool; proof
  `⌊10000·O_excl·w_max/user_w⌋ < S5` computed in SQL; proof
  failure falls back to A_ARR and is relabelled in page metadata,
  never silently approximate); **B2g** guarded wide pre-rank
  (20,000 ∪ rare-holders top-5,000), verification form — production
  routing does not select B2g until Gate 5 re-proof.
- `api/match_routes.py` — `POST /api/match` (POST-body skill IDs
  only, deny-by-default schema, `X-Match-Session` token → server-
  derived per-session salt, `match:{client}` rate quota below
  search quota, C6 error taxonomy) and `GET /api/skills/search`.
- `matching/picker.py` — artefact-resident picker over the pinned
  dictionary artefact (visible skills only): sorted normalized
  label/alias index, bisect prefix range + bounded substring
  fallback, deterministic ranking (exact > prefix > substring,
  then label, skill_id). No trigram index (§5).
- Imported verbatim from sibling branches (coordinator
  reconciliation points): C3 `quota.py` + B2g shapes block + tests
  (`track-c/c3-matching-perf`); C6 `boundary.py`, cursor hardening
  + tests (`track-c/c6-security`). Cursor base was `69585f4` per
  tasking; Gate 3b's in-flight cursor changes were not depended on.
- Settings: `MatchSettings` (all activation flags default off;
  missing dictionary/weights/key config fails closed 503).

Privacy/security contract implemented: skill arrays request-scoped
only (no table/cache/log persistence); unknown/retired/restricted
skill IDs indistinguishable (single `MATCH_SKILL_SET_INVALID`
body, no per-ID detail); cursors bind skill fingerprint (per-session
salt + domain-separated fingerprint key), dict_version,
weights_epoch, formula_version, filter hash (all filters + sort
mode) and keyset position; historical cursors fail closed with W4
restart codes (`{"error":{"code":…,"restart":true}}`, byte-identical
per code); page-1 during suspect/unsafe epoch → 503
`MATCH_EPOCH_RECOMPUTING` with no partial results (QF-13a);
epoch-0 sentinel (dictionary not activated) → 200 empty (C6);
admission rejection → 503 `MATCH_ADMISSION_FULL` + Retry-After
(retryable `budget_deferred`, no partial results, no connection
held while waiting); statement timeout → 503 `MATCH_TIMEOUT`,
transaction rolled back, connection reusable, `SET LOCAL` cannot
leak (transaction-scoped). Logging allowlist only (codes, class,
form, counts, dv/we, latency — never skill IDs, cursors,
fingerprints, salts, or `reason` strings), verified by test.

## 2. Exactness and recall (measured, disposable PG)

Exactness walks page through the full capped sequence (page size
100) and compare against the uncapped Python reference under the
production UUID tie-break. Because the cell ran at load 14–22,
walks use a test-only 30 s statement timeout (correctness is
timeout-independent; the frozen 2 s bound is verified separately
in §4/§6). Retryable deferrals are retried with the cursor
unchanged, per contract.

| check | PG16 | PG17 |
|---|---|---|
| Shape A exact prefix, W1 five classes (common/mixed10/rare/single/max200) | PASS (5/5) | PASS (5/5) |
| Shape A exact, mixed20 + common_rare_pair | PASS | PASS |
| A-pruned (max200): exact prefix, proof or labelled A_ARR fallback | PASS | PASS |
| B2g vs frozen floors (R@20/R@100/R@500/overlap), W1 five | PASS (all floors) | PASS |
| Bounded flag correctness (E>5,000) | PASS | PASS |
| Keyset walk: no duplicates/gaps; NULL `sort_at` region served | PASS | PASS |

Frozen Shape B failures stay recorded (not re-litigated): mixed10
(overlap 0.605, R@500 0.818), max200 (0.609), mixed20 (0.472),
common_rare_pair (R@500 0.848) — thresholds untouched; B2g/A-pruned
are the measured replacements (C3), re-proven here through the API
path. Harness deviation (labelled): harness `job.sort_at` is
nullable to exercise the NULLS LAST branch; production generates
it NOT NULL, and the NULL branch is additionally proven by the
keyset equivalence suite.

## 3. Cursor, epoch, admission, timeout (measured)

- Tampered MAC → `MATCH_CURSOR_INVALID`; changed skill set →
  `MATCH_CURSOR_SKILL_SET_CHANGED`; epoch turned unsafe
  mid-pagination → `MATCH_CURSOR_EPOCH_UNSAFE`; dictionary retired
  → `MATCH_CURSOR_DICT_RETIRED`; all with `restart:true`, no
  candidate query on failure paths. PASS both engines.
- Page-1 during unsafe epoch → 503 `MATCH_EPOCH_RECOMPUTING`
  (QF-13a). PASS.
- Generic rejection: unknown (999999), retired (13999), empty and
  malformed sets produce identical (status, code). PASS.
- Admission saturation: both global slots held → third request
  503 `MATCH_ADMISSION_FULL`; quota slot held → quota request
  defers while a standard request is admitted (≤2 total, ≤1 quota
  accounting). PASS. 4-way concurrent burst: at most 2 admitted.
- Timeout/cancellation: forced 1 ms statement timeout → 503
  `MATCH_TIMEOUT`, no partial result, same connection reusable,
  `SHOW statement_timeout` back to default after rollback (no
  `SET LOCAL` leak). PASS.
- Logging allowlist: captured logs contain no cursor string, no
  skill IDs, no fingerprint. PASS.

## 4. Resource criteria (measured; rows/buffers hardware-independent)

A_ARR common-class plan (PG16, EXPLAIN ANALYZE): GIN bitmap scan
on `job_skill_ids_gin` → unnest intersection → GroupAggregate →
top-N sort; **2,312 buffers** (criterion ≤4,000 PASS), 32,167
candidate rows, 65,661 intersection rows processed (criterion
≤500K PASS). Single-pass form only; no per-candidate correlated
subqueries. Per-page cost is O(E) by design (W1-measured; keyset
buys correctness, not cheap pages).

## 5. Picker (measured)

Real `dictionary_v1` artefact (6,309 visible skills; only
approved aliases indexed — v1 alias review still pending),
artefact-resident sorted index, no trigram. Measured (50 queries,
contended cell): **median 2.11 ms, p95 7.41 ms, max 55.93 ms**
(PG16 bench run); median 5.56 ms, p95 60.75 ms (PG17 run). S11
reference points: linear scan p95 123–178 ms; trigram prototype
82–84 ms at +98 MB resident. The bisect prefix range beats both
S11 figures on this artefact without the +98 MB. Gate 4 decision:
**no trigram** — typo tolerance remains out of Phase 0 scope and
trigram adoption needs a separate measured decision (recorded,
not silently assumed). Caveat: at full wave-1 dictionary scale
with approved aliases the entry count grows; re-measure at
dictionary activation.

## 6. Quota-class numerics and activation (measured, contended)

Page-1 latency, 11 runs/class, contended cell (host load 12–15
during bench blocks; full samples in `bench_pg16.json` /
`bench_pg17.json`):

| class | PG16 median/p95 ms | PG17 median/p95 ms | timeouts/11 (16/17) | form |
|---|---|---|---|---|
| common | 2,596 / 4,413 | 2,692 / 3,508 | 10 / 7 | A_ARR (pruned proof failed → labelled fallback) |
| mixed10 | 517 / 790 | 924 / 1,264 | 0 / 0 | A_ARR |
| rare | 84 / 192 | 224 / 449 | 0 / 0 | A_ARR |
| single | 857 / 1,491 | 1,390 / 2,069 | 0 / 0 | A_ARR |
| max200 (quota) | 2,186 / 3,840 | 2,167 / 2,249 | 11 / 11 | — (no completion) |

Targets median ≤500 / p95 ≤1,000 ms: **met only by rare (both
engines) and mixed10 p95 on PG16; NOT met by common, single or
max200 on this contended cell.** The quota class (max200) timed
out on 11/11 attempts on both engines at this load — every
timeout returned the retryable 503 contract error with no partial
results. Quota numerics remain `not_frozen` (never a pass). C3's
low-load block (common A_ARR median 137 ms; max200 best
≈1,078 ms) shows standard classes meet targets uncontended while
the 200-skill class does not on this hardware; hosted compute
differs and V6 remains the production gate. **Consequence (per
tasking): activation stays disabled** — `JOBINDEX_MATCH_ENABLED`
off, quota class off — criteria were not relaxed. Exact
limitation: 1.5-shared-CPU cell at load 12–22 cannot prove or
disprove hosted acceptance.

## 7. Test counts (exact)

- Offline API contract + picker (`test_match_api_offline.py`): **7 passed**.
- DB suite (`test_match_api_db.py`, 15 tests): **PG16 15 passed**
  (full suite pre-optimization; A-pruned/B2g/exactness subset
  re-verified 7 passed after the proof-query optimization,
  `recheck_pg16.log`); **PG17 15 passed** (optimized code).
- Imported + existing offline suites: cursor, cursor-hardening,
  boundary, quota, idf, keyset, admission, offline API — **135
  passed**; shapes + B2g (`test_shapes.py`, `test_shapes_b2g.py`)
  — **19 passed**. Total matching offline: 154 passed.
- Ruff: clean on all Gate 4 files. Mypy `--strict`: clean
  (service, picker, match_routes, cursor, quota, boundary, shapes).

Run records: `bench_pg16.json`, `bench_pg17.json`,
`recheck_pg16.log`; summary in checkpoint §28 (authoring draft CHECKPOINT_S27_DRAFT.md).

## 8. Problem register (RM-C-G4)

- **RM-C-G4-01** — Cursor `job_id` type: Gate 2 prototypes used
  bigint ids; Gate 3 `job.id` is UUID. Cursor payload now carries
  int (prototypes) or UUID text (production); bound-field set
  unchanged. Coordinator to reconcile with Gate 3b in-flight
  cursor work. Status: implemented, tests pass.
  **Superseded at overnight merge reconciliation:** the F-3B-7 pin
  (`job_id == UUID.int`, Gate 3c) governs; the UUID-text payload
  encoding above was replaced (service mints via
  `CursorPosition.from_job_uuid`, keyset SQL binds the decoded
  uuid; UUID-text payloads are now rejected). See merged
  checkpoint §28.
- **RM-C-G4-02** — Weights-array subscript off-by-one (asyncpg
  arrays are 1-indexed; initial build indexed by raw skill id).
  Caught by API-path exactness (score 3329 vs 3333), fixed,
  re-verified exact. Status: closed.
- **RM-C-G4-03** — Latency targets unmet on contended cell
  (load 14–22): broad classes breach 2 s timeout share; median/
  p95 targets not met here. Activation remains disabled; V6
  hosted benchmark is the gate. Status: open (by design).
- **RM-C-G4-04** — Superseded-dictionary pinned sessions: service
  fails closed (503) when the pinned retained dictionary artefact
  is not loaded in the runtime (only the active artefact is
  loaded). Multi-artefact runtime loading is Gate 5 work.
  Status: open, fail-closed.
- **RM-C-G4-05** — `match:{client}` rate quota reuses the search
  limiter dependency (key-prefixed); hosted shared-backend
  enforcement for match keys rides the existing Postgres limiter
  table. Per-client match quota below search quota (30/min
  default in `MatchSettings`) needs hosted wiring review at
  Gate 5. Status: open.
- **RM-C-G4-06** — Publication-policy condition 1 (C6 §1) is
  F-owned wiring consumed via `skill_match_eligible` derivation;
  Gate 5 must re-prove the predicate end-to-end (QF-14(a) extends
  to skill/epoch tables). Status: open, F-coordinated.
- **RM-C-G4-07** — A-pruned proof is structurally impossible for
  small-`user_w` queries (bound `10000·O_excl·w_max/user_w` ≥ S5
  by construction, e.g. common 3-skill): the pruned attempt runs,
  proof fails, A_ARR fallback re-runs — doubling page cost
  (measured: common routes to labelled A_ARR fallback). Gate 5
  routing refinement candidate: cheap proof-likelihood precheck
  before selecting A-pruned. Correctness unaffected (fallback is
  exact). Status: open.

## 9. What was skipped / not checked

- Hosted (Vercel/Supabase) behaviour: not measured (V6).
- Search-interference budgets (≤+5/+40 ms) at ≤2 match clients:
  not re-measured here; admission bound enforced and tested,
  interference re-proof is Gate 5/V6.
- Multi-artefact (superseded dictionary) runtime loading:
  fail-closed stub (RM-C-G4-04).
- Trigram picker: not adopted (§5).
