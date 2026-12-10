# Test Collection Reconciliation — S1 DB Guard (Track D)

**Status:** measured 2026-12-09 (closure directive §8). Local candidate
`db035828` (branch `ji-2026-12-08-03-remaining67`), preserved remotely
at `34389aad`. Evidence:
`integration/evidence/comprehensive-2026-12-09/test-reconciliation/`.

## Guard semantics (S1, `.github/workflows/s1-postgresql-verification.yml`)

- Collection count: `python -m pytest tests/db --collect-only -q |
  grep -cE "tests/db/test.*::"` — every collected node counts once,
  including parametrized cases and tests that will skip at runtime.
  `addopts` is `-ra --strict-markers` (no marker deselection).
- The count must equal `EXPECTED_DB_TEST_COUNT` (currently `"247"`).
- JUnit assertions per pass: `total == expected`, **`skipped == 0`**,
  `failures == 0`, `errors == 0`. A guard value alone therefore does
  not make S1 pass: runtime skips fail S1 independently.

## Measured collection counts (guard command, `PYTHONPATH` pinned)

| Candidate | Commit | Collected |
|---|---|---:|
| S1 pin lineage (guard 247 set) | `f29ffa6` | **247** |
| Wave 1a integrated | `a1b1f6a` | **277** |
| Wave 1b checkpoint | `25aed6d` | **277** |
| Comprehensive milestone (D candidate) | `db035828` | **395** |
| D candidate + skip correction (ERR-D-2026-187) | `db035828` + worktree fix | **383** |

## Decomposition (node-ID diffs; raw lists in evidence)

### 247 → 277 (+30, 0 removed) — Wave 1a

All in `tests/db/test_connector_ingestion.py`:
`test_full_run_persists` ×15 + `test_incomplete_run_closes_nothing`
×15 (one parametrized case per Wave 1a platform).

### 277 → 277 (Wave 1b) — no DB collection change

Node lists at `a1b1f6a` and `25aed6d` are identical. Wave 1b added
no `tests/db` tests; its ingestion verification rested on connector
suites and the Wave 1a DB matrix.

### 277 → 395 (+118, 0 removed, 0 renamed) — comprehensive milestone

| Source | Cases | Composition |
|---|---:|---|
| `test_wave23_ingestion.py` (new) | 85 | persists 33 + wrong-host rejected 33 + unvalidated fails closed 15 + search-mirror 4 |
| `test_wave1b_ingestion.py` (new) | 17 | persists 7 + wrong-host rejected 7 + unvalidated fails closed 3 |
| `test_connector_ingestion.py` (DEP-D-01 fix) | 16 | `test_board_wrong_host_posting_rejected` ×15 params + `test_search_mirror_renders_approved_board_links` ×1 |

No tests were removed, renamed, consolidated, or deselected in any
step. Every delta is parametrized-case addition.

## Skipped-test ledger (12, both engines)

All 12 are one parametrized function:
`tests/db/test_connector_ingestion.py::test_board_wrong_host_posting_rejected`,
skipping at line 804 with reason `fixed-policy platform` when
`case.board_host is None`. Measured on disposable PG16 @0026
(3 passed / 12 skipped; identical skip set in the full PG16 and
PG17 suite runs).

| Node ID (suffix) | Skip reason | Intentional | Env/dependency | Acceptance impact | Equivalent coverage | Must run at S1 |
|---|---|---|---|---|---|---|
| `[bamboohr]` | fixed-policy platform | yes — test subject is tenant-host exact-host policy | none (code-path skip) | none | wrong-host rejection for fixed-policy platforms: `test_wave23_wrong_host_posting_rejected`, `test_wave1b_wrong_host_posting_rejected`, resolver unit tests; persistence: `test_full_run_persists[bamboohr]` runs | no — case is inapplicable by construction |
| `[rippling]` | fixed-policy platform | yes | none | none | as above | no |
| `[hibob]` | fixed-policy platform | yes | none | none | as above | no |
| `[gemcom]` | fixed-policy platform | yes | none | none | as above | no |
| `[eightfoldai]` | fixed-policy platform | yes | none | none | as above (Eightfold vanity stays fail-closed by policy) | no |
| `[hirehive]` | fixed-policy platform | yes | none | none | as above | no |
| `[polymer]` | fixed-policy platform | yes | none | none | as above | no |
| `[trakstar]` | fixed-policy platform | yes | none | none | as above (Trakstar suffix policy covered in resolver tests) | no |
| `[applicantpro]` | fixed-policy platform | yes | none | none | as above | no |
| `[isolvedhire]` | fixed-policy platform | yes | none | none | as above | no |
| `[joincom]` | fixed-policy platform | yes | none | none | as above | no |
| `[adp]` | fixed-policy platform | yes | none | none | as above | no |

The 3 applicable cases (`[wpjobmanager]`, `[jobkit]`,
`[ejobsitesoftwarecom]`) run and pass — they are the board engines
whose tenant-host policy the test exists to prove.

**S1 incompatibility — corrected 2026-12-09 (ERR-D-2026-187):**
these skips were unconditional code-path skips, so S1's
`skipped == 0` assertion would have failed on the integrated
candidate as-is. Fix applied (guard and assertion unchanged): the
test now parametrizes over `BOARD_CASES` (collect-time filter,
`board_host is not None`) and the runtime `pytest.skip` is removed,
so inapplicable cases never collect. Measured after the fix:
collection **383**, 0 skips on PG16 and PG17, executed coverage
identical (the same 3 board cases run and pass). Evidence:
`integration/evidence/comprehensive-2026-12-09/skip-correction/`.

Conditional skips that did **not** trigger in the measured PG16/PG17
runs (env configured; they run in S1): `test_api_routes.py:74` and
`test_search.py:65` (`JOBINDEX_SEARCH_DATABASE_URL not configured`),
`test_search.py:1492` (`JOBINDEX_DATABASE_URL not configured`),
conftest PG-unavailable skip (fails hard under CI env instead).
None affects acceptance; all are environment gates, not coverage
gaps.

## Broad-suite skip ledger (8, measured 2026-12-10, D-O7)

Broad scope = `tests --ignore=tests/db --ignore=tests/benchmarks`,
collected **3,533** at `c6a1fb6` (frozen node-ID baseline:
`node-id-baselines/broad-3533.txt`, SHA-256 `5ededb08…`). Run on a
pristine `c6a1fb6` checkout: **3,524 passed, 1 failed, 8 skipped**
(26:20, shared VM under parallel overnight load). The one failure,
`tests/test_search_routes.py::test_zero_retry_search_bounded_by_deadline`
(elapsed 1.0095 s vs `< 1.0` bound), is a wall-clock timing
assertion; the identical test passes solo on the same tree
(1 passed). Recorded as an ERR-D-2026-183-class contention
occurrence (proposed register addendum in
`integration/evidence/overnight-2026-12-10/d-o1-o7/`); the assertion
was not weakened. The earlier reported 3,525/0/8 stands for its own
run conditions; both runs are retained.

All 8 skips are in `tests/connectors/test_gate5_conformance.py`:

| Node ID | Skip condition | Required env | Integrated-only | Equivalent coverage | Acceptance impact | Execution prerequisite |
|---|---|---|---|---|---|---|
| `test_m3_admission_trace_intact` | unconditional `@pytest.mark.skip` (admission half) | merged ConnectorContext + B distributed limiter | yes | send-path half passes (`test_m3_*` ×4) | none locally; cell closes only at §7 integrated run | Step 6 integrated candidate |
| `test_m4_admission_charged_once` | unconditional skip (admission half) | merged context + limiter | yes | real-socket decode cases pass (×5) | none locally | Step 6 integrated candidate |
| `test_m7_refused_hop_not_admitted` | unconditional skip (admission half) | merged context + limiter | yes | refusal send-path passes (×3) | none locally | Step 6 integrated candidate |
| `test_m8_hop_admitted_against_destination` | unconditional skip (admission half) | merged context + limiter | yes | bodyless-conversion send-path passes (×5, ERR-194 fix) | none locally | Step 6 integrated candidate |
| `test_m14_distributed_reservation_and_shared_cooldown` | unconditional skip (distributed half) | merged context + limiter | yes | in-process fresh-token/cooldown halves pass (×3) | none locally | Step 6 integrated candidate |
| `test_m15_persisted_cooldown_blocks_claim_until_expiry` | `skipif` — no disposable loopback DSN in env | `JOBINDEX_DATABASE_URL` at disposable loopback PG (DSN must contain `disposable` + `127.0.0.1`), schema @0026 | no | in-process Retry-After halves pass (×2) | none — executed (below) | disposable PG16/PG17 — **executed 2026-12-10: pass on both engines** |
| `test_m15_distributed_cooldown_persistence` | unconditional skip (B `note_rate_limited` half) | merged context + B limiter | yes | D-side persistence half executed (row above) | none locally | Step 6 integrated candidate |
| `test_m20_admission_floor` | unconditional skip (admission floor) | merged context + limiter | yes | parse/declaration/spacing-mechanism halves pass (×4) | none locally | Step 6 integrated candidate |

Execution of the one locally-executable skip (2026-12-10, D-O7):
`test_m15_persisted_cooldown_blocks_claim_until_expiry` run against
disposable loopback clusters (initdb → alembic `0026_wave1a_coverage`
→ roles/grants → pytest → cluster dropped): **PG16 pass** (28.18 s)
and **PG17 pass** (25.53 s). Evidence:
`integration/evidence/overnight-2026-12-10/d-o1-o7/m15-pg{16,17}-pytest.txt`.
The 7 integrated-only skips cannot execute before the Step 6 merged
candidate exists; they are not classified as locally verified. The
new trace suite adds one further integrated-only skip
(`test_gate5_traces.py::test_distributed_admission_accounting`),
outside the broad 3,533 baseline scope frozen above; it joins the
baseline at the next freeze.

S1 zero-skip requirement: unaffected — these skips are in
`tests/connectors`, not `tests/db`; the DB suite remains 383
collected / 0 skipped post-correction.

## Stale remote paths — duplicate-collection effect

The preservation push is additive; the 8 renamed-away paths
(`tests/connectors/test_oracle.py`, `test_phenom.py`, 6 fixture
paths) remain on the remote tree at `34389aad` until the approved
cleanup. Measured effect:

- Old test files collect **95** tests on the current tree (measured
  in a `db035828` worktree with the stale files restored), exactly
  duplicating the renamed files' 95. Remote-tree connectors
  collection is therefore 2,891 + 95 = **2,986** until cleanup
  (derived from two measured collections on identical code).
- **DB guard effect: zero.** The stale paths are under
  `tests/connectors/` and `tests/fixtures/`; the guard counts
  `tests/db` only.
- Coverage-CLI effect: none (old file names do not match platform
  keys — the reason for the rename).
- Cleanup removes the duplication; after cleanup the remote tree
  collects identically to the local candidate.

## Guard value and finalization procedure

- **D candidate (post-correction, measured 2026-12-09):**
  collection **383**, skipped 0 (PG16 and PG17 full runs; sole
  failure on both engines was the pre-existing greenhouse
  wall-clock scale bound under shared-VM overload —
  ERR-D-2026-183, functional assertions passed). The D-candidate
  guard value is therefore **383**. Do not reuse 247, 277 or the
  pre-correction 395.
- **Integrated candidate:** B/C/E DB tests are not in this count
  (B slices previously measured 302 alone; sums are not valid).
  Finalization, in order:
  1. Land tracks in the Step 6 sequence; apply the skip correction.
  2. Re-measure on the integrated tree with the exact guard command
     (`PYTHONPATH` pinned to the integrated `src`, proxy-clean).
  3. Set `EXPECTED_DB_TEST_COUNT` to that measured value only;
     update the provenance comment with candidate SHA + date.
  4. Confirm junit semantics on the integrated tree: total ==
     guard, skipped == 0 (any new runtime skip from cross-track
     tests gets the same collect-time treatment, never a guard
     exception).
  5. Operator applies the D-5 patch (guard + integrated head +
     `tenant_status` grant) and dispatches S1 once.

## Suite overlap note

`tests/connectors` + boundary (2,891) is a subset of the broad
offline suite (3,499); `tests/db` (383 collected post-correction)
overlaps neither count cleanly (DB tests are excluded from the
broad offline scope). Never sum suite totals.

## Change history

- 2026-12-09: created (closure directive §8). Counts measured at
  `f29ffa6`, `a1b1f6a`, `25aed6d`, `db035828`; skip ledger measured
  on disposable PG16 @0026 (cluster dropped after).
- 2026-12-09: skip correction applied (ERR-D-2026-187) — collect-time
  `BOARD_CASES` filter; D-candidate collection re-measured **383**,
  0 skips on PG16+PG17 @0026; guard section updated. Evidence:
  `integration/evidence/comprehensive-2026-12-09/skip-correction/`.
- 2026-12-10 (D-O7): broad-suite skip ledger added (8 skips, all
  Gate 5 conformance; M15 PG skip executed pass PG16+PG17);
  node-ID baselines frozen at `c6a1fb6` (`node-id-baselines/`);
  broad run 3,524/1/8 with the one timing failure solo-verified
  pass (ERR-183 class). Evidence:
  `integration/evidence/overnight-2026-12-10/d-o1-o7/`.

## R-D1/R-D2/R-D3 reconciliation (JI-PROMPT-2026-12-10-02, 2026-12-10)

### R-D1 — broad 3,865 vs 3,920 (55-test difference): scope, proven

The frozen broad baseline (`broad-3865.txt`) was collected with
`pytest tests --ignore=tests/db --ignore=tests/benchmarks
--collect-only -q` (3,865 nodes). The overnight consolidated
regression ran `pytest tests --ignore=tests/db` (3,920 collected =
3,911 passed + 9 skipped). Re-collected both scopes at `93c8c2c`
(environment sanitized, `PYTHONPATH=<tree>/src`):

- baseline scope now: **3,865**, byte-identical to the frozen set
  (empty diff);
- regression scope now: **3,920**;
- set difference: **exactly 55 nodes, all in
  `tests/benchmarks/test_benchmark_offline.py`**, 0 nodes in the
  reverse direction.

Classification: **scope difference** (the baseline command excluded
`tests/benchmarks`; the regression command did not) — not added
tests, not environment, not a reporting error in either count.
Corrected authoritative baseline: `broad-3920.txt` (SHA-256
`ab6b2d81…`), collected with the regression scope
`pytest tests --ignore=tests/db --collect-only -q`, which is the
scope the broad regression actually executes. `broad-3865.txt` is
retained with a supersession note (it remains the correct frozen
set for its narrower scope). Evidence:
`integration/evidence/resume-2026-12-10/r-d123/`.

### R-D2 — 9 skips (supersedes the 8-skip ledger scope above)

The 8-skip ledger above was measured against the 3,533-node
baseline scope, which predated the traces freeze. The final
regression's 9 skips (measured, `d-o6-landing/runs/broad.txt`):

| # | Node ID | Condition | Prerequisite | Acceptance impact |
|---|---|---|---|---|
| 1 | `test_gate5_conformance.py::test_m3_admission_trace_intact` | unconditional skip (admission half) | Step 6 merged context + B limiter | none locally; §7 integrated run |
| 2 | `test_gate5_conformance.py::test_m4_admission_charged_once` | unconditional skip (admission half) | Step 6 candidate | none locally |
| 3 | `test_gate5_conformance.py::test_m7_refused_hop_not_admitted` | unconditional skip (admission half) | Step 6 candidate | none locally |
| 4 | `test_gate5_conformance.py::test_m8_hop_admitted_against_destination` | unconditional skip (admission half) | Step 6 candidate | none locally |
| 5 | `test_gate5_conformance.py::test_m14_distributed_reservation_and_shared_cooldown` | unconditional skip (distributed half) | Step 6 candidate | none locally |
| 6 | `test_gate5_conformance.py::test_m15_persisted_cooldown_blocks_claim_until_expiry` | `skipif` no disposable loopback DSN | disposable PG @0026 | **executed 2026-12-10: PG16 pass (1.45 s), PG17 pass (1.28 s)** at `93c8c2c` |
| 7 | `test_gate5_conformance.py::test_m15_distributed_cooldown_persistence` | unconditional skip (B half) | Step 6 candidate | none locally |
| 8 | `test_gate5_conformance.py::test_m20_admission_floor` | unconditional skip (admission floor) | Step 6 candidate | none locally |
| 9 | `test_gate5_traces.py::test_distributed_admission_accounting` | unconditional skip (§7.2 distributed accounting) | Step 6 candidate | none locally; ERR-192 closure path |

The 9th skip is #9 — the traces file's integrated-only test, which
the 8-skip ledger already recorded as joining at the next freeze.
No skip marker was removed. S1 zero-skip unaffected (all 9 are in
`tests/connectors`).

### R-D3 — baseline re-verification at `93c8c2c`

- connectors: collected 3,249, **byte-identical** to
  `connectors-3249.txt` (0 removed, 0 added).
- shared-security: collected 306, **byte-identical** to
  `shared-security-306.txt`. The overnight 304 → 306 growth is the
  two D-O6 prescan regression tests in `test_shared_security.py`
  (additive; prior 304 preserved as subset, verified at the D-O6
  freeze and unchanged since).
- broad (baseline scope): 3,865 byte-identical; broad (regression
  scope): 3,920 = 3,865 + 55 benchmarks (R-D1).
