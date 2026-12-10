# 52 — Integration candidate verification (2026-12-10)

Status: in progress. Every result below carries one label:
pass / fail / partial / estimated / not measured / blocked.

Candidate: branch `integration-candidate-2026-12-10`, base
`4032085d77e4a8b869b514025eaa901650c515d0`, assembly head `c742d41`,
verification-fixes commit `67cbb0f` (§2). Migration head
`0045_c_epoch_suspect_atomicity`. GATE5_CONTRACTS_V3.1 pinned
(SHA-256 `9747214c…ddc03`, file 50).

## 1. Assembly and chain (Step 1)

- Merges E→B→D→F→C complete locally: pass (commits `c7c0fc6`,
  `8c1a368`, `6e80292`, `d036785`, `00338d9`, renumber `c742d41`).
- Migration allocation §3.2 executed (21 revisions, head 0045):
  pass (file 50).
- Explicit-revision chain upgrade→downgrade 0024→re-upgrade 0045,
  PG16+PG17: pass (`cand_chain16`/`cand_chain17`).
- Collection re-measured on candidate: 5,345 total, 776
  `tests/db`: pass (measured, never summed).
- Gate C schema build rewired to candidate chain (fixture builds
  `e_gatec_pg16`/`e_gatec_pg17` at 0045, downgrade/re-upgrade
  cycle, RLS/revoke parity): pass (2026-12-10, SCHEMA BUILD OK;
  RLS true on all 7 checked tables, 0 policies on B tables,
  anon/authenticated/search_reader/search_limiter privileges
  f|f|f|f both engines).

## 2. Defects found and fixed during verification

1. `connectors/context.py`: D public-read path lost `client`/
   `timeout` locals in merge — restored. `test_ingest_greenhouse_once`
   9/9: pass.
2. `publication_recording.py`: F fold accessed `record.tenant_key`
   absent on C skill-fold records — synthetic derivation from
   source key when absent. Approval-fold suite: pass.
3. `search_routes.py`: `SOURCE_URL_POLICIES` not imported after
   F-structure merge (NameError → 503 on all search routes) —
   import restored from `url_security`. Search routes: pass.
4. Auth-before-session ordering (`monitoring.py`, `session.py`):
   unauthenticated operational requests created a DB engine first;
   SEC-03 DSN assertion escaped as unhandled 500 instead of 401.
   Monitoring/diagnostics now authenticate via route dependency
   before session creation; `/api/extract` authenticates before
   session creation (scheduler path creates its session only after
   env/credential checks); strategy maintenance creates its session
   after parameter validation (422 preserved); `get_session`
   converts engine misconfiguration to fail-closed 503.
   `test_operational_routes_without_search_config`: pass.
5. Lock-order audit test adapted to integrated structure
   (`record_deferred_posting` in `_persist_accepted`, run before
   true-up; rejoin-cluster ordering asserted in `ingest_listing`):
   pass.
6. Migration downgrade role drops (0042/0043): `DROP ROLE` failed
   on shared clusters when another database referenced the
   cluster-global role. Guarded with
   `EXCEPTION WHEN dependent_objects_still_exist` (0041 pattern);
   re-upgrade reuses the retained NOLOGIN role. Gate C schema
   cycle after fix: pass.
7. Ruff: changed files clean (monitoring import formatting,
   `Any` import, Gate C fixture/test): pass.
8. CI lint/type gates: `ruff check src tests` found 55 errors
   (mostly C test files) and `mypy src` one duplicate
   `record_seq` definition in models (merge union). All fixed
   (`134e69a`): ruff clean, mypy clean (161 files), affected
   offline tests 184/184 pass.
9. Dedup write amplification (E-R01 diagnosis): integrated
   persist updates ~4 job row versions per new job at birth
   plus block-wide dedup rewrites. Dedup write phase now skips
   members whose planned (cluster, canonical, merged_into)
   state is unchanged and exempts staying canonicals from the
   clear pass (`2f9bbbd`); dedup DB suites 43/43 PG17. Raw
   burst bloat remains dominated by inherent pipeline updates
   (dedup assign, canonical set, skill recompute, stale
   transitions); E4 measures it as transient peak vs retained
   coverage (see §3).
10. First full DB PG16 run (88 failed / 73 errors / 688
    passed): root cause cascade — an E-era lone-board test
    helper dropped the real integrated staging tables
    mid-suite. Fixed with staging-table ownership semantics
    (dummy vs real), D-E-37 budget-marker seeding in
    storage-aware/coord tests, B63 head assertion to 0045,
    shim export of `LONE_SNAPSHOT_STALE_AFTER_S`, W117
    record-backed approval seeding, and a dedup membership
    (not cluster-id) assertion (`bb3a57e`). Targeted re-runs:
    staged/staging/storage/lone/B63 80/82 then 2 fixed;
    tombstone+W117 3/3 on fresh DB. Full re-run in progress.

## 3. Step 2 verification state

- Offline suite (`-m "not db"`): full re-run 4,503 passed /
  0 failed / 10 skipped (761.8 s): pass. (First run 4,496/7;
  the 7 strategy-dispatch failures were fixed by restoring
  the `(request, session)` core signature with a session-free
  `_extract_auth_gate` route dependency.)
- Lint/type gates: `ruff check src tests` clean,
  `mypy src` clean (161 files): pass.
- G5 freeze evaluation: criteria 1-6 pass (E-R08 integrated
  closure via E3, E-R01 via E4, E-R10 via E5 all pass both
  engines); criterion 7-8 remain partial solely on the C
  Gate 5 realized-density handoff (not available) and
  S1/hosted evidence. G5 stays partial, E-R06 armed, no
  constants frozen; 189 B/job retained.
- Gate C 23-row matrix rewired to integrated candidate B code:
  PG16 23/23 pass (157.5 s), PG17 23/23 pass (87.2 s), zero
  unexplained deadlocks (deadlock counters asserted per row by
  the matrix): pass.
- DB suite PG16 (776, search_reader DSN): 775 passed /
  1 failed / 10 teardown errors. Failure =
  `test_chain_skew_distinct_titles_giant_component` dedup
  reserve timing (9.08 s vs 8.41 s bound, ratio 1.080 under
  loadavg 6-7 contention; passes quiet targeted re-run —
  contended timing, B35-class, S1 is timing authority).
  Teardown errors = walopt backend termination killing the
  isolation fixture's pooled connection; fixed with
  pool_pre_ping (`492d882`), walopt 11/11 re-run pass.
  PG17 suite: 773 passed / 3 failed / 0 errors; all 3
  failures (chain-skew timing, Gate C X3, partition timeout)
  pass quiet targeted re-run — contended timing, S1 is
  timing authority. Offline full re-run: in progress.
- E3 E-R08 integrated matrix: PG17 pass (70/70: lone-board
  25k/40k/60k/100k × resident sizes, token exactly-once,
  120 s bound, ≤1 refresh/retry, coalescing, resident parity
  incl. partially-staged board, staged-segment S-1
  reserve/true-up/finalize, SUSET non-superuser roles,
  safeguards). PG16 targeted pass after fixes (80/82 → 2
  fixed and re-verified); full-suite confirmation in
  progress.
- E4 E-R01 production-paced re-proof PG17: pass on retained +
  steady-state basis (loadavg ~6-7, contended): retained
  coverage 4.23x (≥1.0), ledger == counter (disagreement 0 at
  both reconciles), exactly-once finalization (0 active
  reservations, reserved counter == sum of estimates), 0 lock
  timeouts/retries (0.920x contention failure not reproduced).
  Wave-1 instant positive drift +19.95 MiB = transient peak
  bloat from integrated write amplification (~4 job row
  versions per new job: dedup assign, canonical set, skill
  recompute, stale transitions); wave-2 reuse interval drift
  −13.35 MiB; cumulative file-growth shortfall 6.59 MiB over
  6,000 postings fully explained by measured reusable free
  space 12.83 MiB (pgstattuple) — uncharged retained growth
  zero. Peak-bloat headroom carried into E5 as workspace term.
  Phase A: retained slope 2,069 B/job W1 (skill delta 241
  B/job vs S1 188 — bulk-shape artifact at 5k scale; E5
  10k-40k slopes govern). Phase C timeout/cap exactly-once:
  pass. Phase D churn coverage 2.78-3.37x: pass. PG16:
  pass on the same basis (retained 4.232x, wave-2 reuse
  drift −17.79 MiB, cumulative shortfall 10.83 MiB < free
  space 15.18 MiB, 0 timeouts/retries).
- E5 E-R10 PG17: pass with recorded caveats. Retained marginal
  converges 1,918.77 B/job @40k (job 1,089.95 incl. W1 skill
  GIN, occurrence 596.79 @1.0 occ/job, change_event 232.04
  @1 event/job); 10k→40k DB slope 1,897.17 B/job; admission
  estimate coverage 4.18x retained. Post-diet event size
  218.37 B/event retained @160k events (vs 275.1 @§58 scale;
  index amortization). Equation reconciliation: candidate
  terms consistent with the authoritative equation (file
  33/36/42) — central age-mix event term 8.6 ev/job × 218 =
  1,875 B/job ≈ prior m_event 1,884; occurrence scaling,
  limiter 9.28 MiB, tombstone 24 MiB, maintenance W ≈15 MiB
  unchanged; central capacity 57,649 estimated and 53,464
  conservative scenario retained (script's flat-mix capacities
  superseded by this reconciliation, not adopted).
  Combined peak @40,875 jobs: peak 128.48 MiB < 400 MiB pass;
  ingest+eviction overlap zero errors; REINDEX CONCURRENTLY
  script defect (transaction block) fixed and re-run clean
  (errors [], peak 134.03 MiB, counter disagreement 0);
  reconcile counter disagreement 0 (bulk corpus bypasses S-1
  by construction — drift recorded, not an accounting
  failure). PG16: pass (slope 1,893.67 B/job 10k-40k, peak
  132.65 MiB, errors [], counter disagreement 0).
- DEP-E-I7 real persist-path re-proof: pass PG16+PG17
  (`dep_e_i7_candidate.py`): persist-path stale write clears
  eligibility + stale-marks + epoch+1 in the same row write;
  closure after 72h time compression closes with no CHECK
  abort; direct seam close clears eligibility epoch+1; CHECK
  rejects eligible=true on a closed job; rollback leaves state
  unchanged; seam/epoch/registry triggers enabled (`O`),
  `session_replication_role=origin` (no suppression).
- C Gate 5 eight-field handoff: blocked (not available, file 50 §5).
- G5: partial; E-R06 armed; no constants frozen.
- S1 package: not prepared yet (guard count 776 measured;
  workflow still 247 — operator patch item).

## 4. Boundaries held

No remote merge, protected-branch change, hosted execution,
deployment, extraction activation, publication approval, frontend
work, or destructive event-history change. Disposable DBs only
(55436/55437). Explicit-revision Alembic only.
