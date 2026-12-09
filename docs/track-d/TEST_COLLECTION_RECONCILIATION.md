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
