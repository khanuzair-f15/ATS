# 28 — Track E Decisions 2–5 Execution (2026-12-09 18:07 IST)

**Authority:** Uzair, "Track E — Preservation, S11 Storage Decision and G5
Completion" (2026-12-09 18:07 IST), Decisions 1–5. This file executes
Decision 5's E-side work and records Decisions 2–4. Decision 1 (push #6
re-issue on frozen `875b482`) executes in parallel under separate
ownership; nothing here touches that package.
**Skills read:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices, @evidence_labelled_engineering_reports,
@integrated_state_verification.
**Base:** worktree `repo-ji02-storage` @ `3f26c19` → §48 commit `ffd88d7`.
Local commits only; no push in this execution.

## 1. E-R07 PG17 verification — pass (measured)

Frozen scope (recorded before the run):

- Commit: `3f26c19` (E-R07 fix `85f588f` + §46/§47).
- Environment: PG17 harness `harness/pg17-fresh`, 127.0.0.1:55437,
  server **17.12**; identity read back in-session
  (`current_database`, `data_directory`, `port`, `version`) before any
  destructive statement. Note: the VM had been replaced since S9 —
  `/usr/lib/postgresql/17` no longer exists; the harness was started
  with the persisted `~/workspace/pg17root` binaries (server only;
  admin SQL via asyncpg because the extracted `psql` lacks a matching
  libpq). Data directory unchanged.
- Fresh disposable DB `jobindex_e_er07_pg17`; explicit-revision chain
  `0024_s7_coverage → 0025_storage_retention →
  0026_fetch_run_deferred_overflow`, each step read back from
  `alembic_version` (**pass** ×3). `search_reader` provisioned +
  granted on the fresh DB.
- Sanitization: `NO_PROXY`/`no_proxy` = loopback only; `PYTHONPATH`
  pinned to this worktree (`src`, plus repo root for full-tree
  collection — see §4 scope note). Load at collection: 3.53/5.66/3.65
  (moderate sibling load; no timing-gated assertion in scope).
- Command: `pytest tests/db/test_retention_retry_bound.py
  tests/db/test_retention_eviction.py tests/db/test_retention_p2.py
  tests/db/test_g4_invariants_lifecycle.py
  tests/db/test_d4_er01_g7_er02_db.py
  tests/db/test_deferred_boundedness_db.py
  tests/db/test_tombstone_rejoin.py -q` — **57 collected, 57 passed
  in 230.40 s, zero failures/skips**.
- Offline controller units `tests/test_retention_controller.py`:
  **15/15 pass**.
- Cleanup: disposable DB dropped; PG17 harness left running for
  sibling use (stopping it would disrupt parallel tracks; it holds no
  E state).

Verdict: **E-R07 pass on PG17**; with §46's PG16 proof the defect is
closed on both engines. Register entry updated
(`plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`); checkpoint §48.
Hosted behaviour: **not measured**.

## 2. Decisions 2–4 recorded

Checkpoint §48 + register D-E-23/24/25 (file 06); file 25 §0/§2/§6
refreshed. D-E-22's "decision pending" wording superseded visibly.

- **D-E-23 (Decision 2):** S11 artefact residency + two-epoch weights
  retention **approved**; p=1 full coverage remains the target, no
  automatic 50% cap. Limits unchanged (400 MiB; fixed ≤8 MiB;
  marginal ≤200 B/job; D-2 7,900/8,400/7,300/11,200; 320/360 MiB;
  tombstone 24/40 MiB). S11+2-epoch ≈1.25 MiB fixed is **estimated**,
  not acceptance. Artefact requirements binding on C: approved
  infrastructure only, immutable versioning, manifest hashes,
  integrity verification, reproducible builds, bounded runtime
  memory, fail-closed load. **C owes** the 2-epoch compatibility
  verification (cursor validity, historical-epoch guarantees,
  rollback, reproducibility, security) with stop-and-report on
  incompatibility. E planning stays at the §47 measured re-base;
  E-R06 guard armed.
- **D-E-24 (Decision 3):** staging envelope ≤3 concurrent boards,
  **global** across dispatches/workers, subject to measured
  verification. B implements/verifies: byte-aware admission, >10k
  boards included, overlapping staging+drain peaks, dormant/abandoned
  bounds, reservation boundedness under retries/crashes/reclamation,
  fairness/eventual progress, no deletion outside B's lifecycle
  contract. 20.77 MiB (B30) is not a universal bound. E ops items
  (index high-water +0.851 MiB/cycle, generation retention) stand;
  bounded maintenance prepared; **no hosted REINDEX/VACUUM FULL
  authorized**.
- **D-E-25 (Decision 4):** G5 **partial** until C's S11
  implementation + Gate 5 realized set verify all eight criteria
  (fixed normal+coexistence; marginal at realized density; four D-2
  ceilings; independent 200 B/job; correctness/coverage/latency;
  artefact loading/integrity/runtime costs; integrated
  limiter+staging+retention storage; global concurrency +
  dormant-generation bounds). **W1 ≈251 B/job projection exceeds the
  independent 200 ceiling even where displacement passes — binding
  warning.** Any binding failure → stop-and-report. E re-proves
  E-R01 coverage on the final schema + realized inputs before the
  §6.2 freeze.

## 3. Phase 5 preparation continuation (Decision 5)

- **Migration allocation (file 25 §2 refreshed):** E
  `0026_fetch_run_deferred_overflow` recommended immediately after
  0025 (unchanged); B block → final 0027–0031; D → 0032/0033; F →
  0034/0035(+0036); **C S11 schema sequencing added**: C's DB-resident
  schema shrinks under artefact residency (dictionary/alias/mapping/
  weights to artefacts; per-job evidence + indexes + epoch/provenance
  state remain — exact table set is C's Gate 3b output, **not
  measured**); C migration count finalizes at landing after S11
  implementation + 2-epoch compatibility verification + Gate 5 set;
  C must not author migrations against the as-built 16.727 MiB schema.
  Final numbers remain coordinator-allocated at assembly (**not
  measured** until allocation executes).
- **Gate C rewiring status:** unchanged — rewiring executes at B
  landing per file 25 §3.2 (fixture chain becomes final 0027 on 0026;
  complete 23-row matrix enters final S1 after rewiring, §3.3).
  Current evidence stands: 23/23 both engines vs preserved B14
  (Decision-4). Integrated-chain matrix: **not measured** (Phase 5
  execution item).
- **Final integrated migration-chain verification** (file 25 §2.3,
  explicit revisions, PG16+PG17, RLS/revoke parity §2.4): procedure
  ready; execution waits for the assembled candidate — **not
  measured**.

## 4. Push #7 candidate (prepared, not pushed)

Consolidated batch over push #6's frozen package:

- Local range: `875b482..ffd88d7` — **6 files** (E-R07 fix +
  regression test, §46/§47/§48 checkpoint + register, M18 re-base
  code touches, B30 reconciliation docs):

  | Blob | Bytes | Path |
  |---|---|---|
  | `0da47e90314cc2cc9d060347d1e0793740d1de87` | 132,323 | `IMPLEMENTATION_CHECKPOINT.md` |
  | `c0306b22c7c60c50f2a6e2bfcb46b67bad98046b` | 105,349 | `plans/S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` |
  | `1fafb463cb5ed50dae38096dec87e52c9fdeba46` | 228,013 | `src/jobindex/db/retention.py` |
  | `24cf5c9878b3de8cd05b6aca41fd34fe4d944731` | 9,607 | `tests/db/test_retention_retry_bound.py` |
  | `277ca9645a765ad4fb69852250726ba9a314d920` | 30,787 | `tests/db/test_storage_admission_db.py` |
  | `b8f090509721b87b2ae8b45a2bcc8d9578879122` | 20,172 | `tests/test_admission_units.py` |

- Manifest: `/tmp/e-push7-manifest.json` (ephemeral; rebuild from
  `git diff --name-only 875b482..ffd88d7` + `git rev-parse
  ffd88d7:<path>`), SHA-256
  `822705493001e1f176565f70509032da99bb2c71a55ad53c00f10d106ff28376`.
- Secret scan over the diff: **clean** (zero credential-pattern hits).
- Collection re-measure at `ffd88d7`: **393** `tests/db` tests
  (collect-only; scope: `PYTHONPATH=$PWD:$PWD/src` — with `src`-only
  PYTHONPATH 7 modules fail to import `tests`/`scripts` packages and
  collection reads 349+7 errors; the 393 figure requires the repo
  root on the path, matching prior milestone measurements. Recorded
  so the Phase 5 re-measure freezes the same scope). 393 is the
  E-only milestone reference, **not** the final integration count.
- **Base dependency:** push #7's remote base is push #6's landed SHA
  on `ji-2026-12-08-02-storage-retention-e1` (expected parent
  `0d278116…`). Push #6's first card expired unanswered (register:
  EXPIRED, nothing landed); re-issue approved (Decision 1) and
  executing in parallel. **Do not issue push #7 until push #6's
  landed SHA is read back**; then one push-files call + 100%
  `verify_tree.py` verification per JI-PROMPT-2026-12-09-01.
- Consolidation-side records riding no push (goal files, preserved
  with the workspace): files 25 (refreshed), 27, 28, register 06.

## 5. Verdicts and open items

| Item | Verdict |
|---|---|
| E-R07 PG17 | **pass** (57/57 + units 15/15; both engines now) |
| Decisions 2–4 recording | **pass** (§48, D-E-23/24/25, file 25 refresh) |
| Push #7 candidate | **prepared** (manifest + scan + collection; base pending push #6 landing) |
| G5 | **partial** (D-E-25 eight criteria; C Gate 5 set + B envelope pending) |
| S11 2-epoch compatibility | **not measured** (C-owned, D-E-23) |
| B ≤3-board byte-aware envelope | **not measured** (B-owned, D-E-24) |
| Final chain + integrated Gate C + S1 | **not measured** (Phase 5 execution) |
| Hosted quota / W1–W17 latency | **not measured** |

No closure, integration-readiness or production-readiness claim.
Hosted untouched; no hosted REINDEX/VACUUM FULL; extraction off.

Skipped: no new measurement harness (existing PG17 harness reused); no
C/B implementation work (owned by those tracks); push #7 not issued
(base dependency + separate approval). Risk to know: the 393
collection figure is PYTHONPATH-scope-sensitive (documented above) —
Phase 5 must freeze the same scope before comparing counts.
