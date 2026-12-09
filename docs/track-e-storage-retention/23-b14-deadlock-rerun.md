# 23 — Gate C Deadlock Re-verification Against B14

**Task:** JI-PROMPT-2026-12-08-02 Phase 4 follow-up. Phase 4 G2 ran
23/23 on both engines against B candidate `0ec4497ed234`; file 21
requires re-running rows X1, X2, X5, X7, C1, C2, C4, C8 if the C1
candidate changes. B14 (WAL optimizations, preserved `4bf5cd04` on
`track-b/gate2-limiter-2026-12-08`) is that change.
**Verdict: pass — all re-run rows green on PG16 and PG17, deadlock
delta 0, no divergence from the `0ec4497` run.**
**Mandatory skills read:** @ponytail, @karpathy-guidelines,
@supabase, @supabase_postgres_best_practices (lock-deadlock-prevention
/ lock-advisory applied). Disposable local Postgres only; hosted not
measured; no push.

## 1. Candidate identity proof (B14 = preserved `4bf5cd04`)

B code taken from local worktree `track-b-wal-opt` @ `c27acdc`
(B14), verified against the preserved remote commit before running:

| File | Local blob | Remote @ `4bf5cd04` | Result |
|---|---|---|---|
| `src/jobindex/cloud/ratelimit.py` | `ec2068741e54db4f8442e6e4e2ee14f30888f513` | `ec2068741e54db4f8442e6e4e2ee14f30888f513` | **exact** |
| `migrations/versions/0026_limiter.py` | `7e903ff624a7c9156108d09184a34f6810e3b865` | `7e903ff624a7c9156108d09184a34f6810e3b865` | **exact** |
| WAL trim migration | local `0028_limiter_wal_opt.py` `5cbcddb1…` | `0029_limiter_wal_opt.py` `e56c8481…` | **content-equal modulo renumber**: full diff shows only `revision` 0028→0029 and `down_revision` 0027_enrichment→0028_cluster_canonical_fix (integration-chain renumber at preservation) |

B14 changes under test (from preserved `ratelimit.py`): advisory
locks (`pg_advisory_xact_lock(hashtextextended(domain_key))`) on
domain-mutating paths, explicitly positioned at the `rate_domain`
slot of the merged lock order (module docstring + line 357 hook);
0029 index trim (drop `rate_reservation_source_idx`, partial
dispatch index). E side: worktree `repo-ji02-storage` @ `f9b5962`
(Phase 4 §44), unmodified except the fixture wiring in §2.

## 2. Setup

- Fixture `tests/db/gatec_schema_fixture.py` updated (local commit,
  no push): builds the provisional chain
  0024→0025→0026→0027→0029 with explicit revisions only; the 0029
  copy patches `revision` to `0029_limiter_wal_opt` and keeps
  `down_revision="0027_enrichment"` (remote down_revision
  `0028_cluster_canonical_fix` belongs to the full integration
  chain; renumbering recorded in the fixture header). 0026 copy
  patch unchanged (file 15 change 1).
- Schema build on both harnesses (PG16 :55436 `e_gatec_pg16`,
  PG17 :55437 `e_gatec_pg17`): up → downgrade to 0024 (rate tables
  gone) → re-upgrade to 0029, all steps exit 0; RLS/revoke parity
  clean (RLS true on all 7 checked tables, 0 policies, all four
  roles denied on B tables).
- Real-commit fixtures as in G2; `NO_PROXY` sanitized; runs serial
  per engine; `PYTHONPATH` pinned to the E worktree `src`.
- Deadlock proof per file 19: tests assert
  `pg_stat_database.deadlocks` delta 0 internally (X2 lock-wait
  sampler included); post-run cumulative counters read back 0 on
  both databases.

## 3. Per-row verdicts

Command per engine: `pytest tests/db/test_gatec_cross_system_db.py
-k "x1 or x2 or x5 or x7 or c1 or c2 or c4 or c8"` → **10 passed,
13 deselected** on PG16 (16.94 s) and PG17 (13.41 s). The 10 nodes
(collect-only verified): X1, X2, X5, X7, C1, C2a, C2b, C4, C8, and
C10 — the `-k c1` term also matches `test_c10_…`, so C10 ran as a
bonus row and passed on both engines.

| Row | Node(s) | PG16 | PG17 | Notes |
|---|---|---|---|---|
| X1 full runs, barrier-released | `test_x1_full_runs_barrier_released` | pass | pass | I1/I3 hold with B14 advisory locks in the admission path |
| X2 persist holds job locks vs revalidation | `test_x2_persist_holds_job_locks_vs_revalidation` | pass | pass | I2 lock-wait sampler clean; no wait-on-pos-1 while holding job locks |
| X5 admission storm vs reserve storm | `test_x5_admission_storm_vs_reserve_storm` | pass | pass | Sorted-key + advisory lock order holds under E load; spacing oracle clean |
| X7 rate wait connection-free | `test_x7_rate_wait_connection_free` | pass | pass | No idle-in-transaction connection for parked worker |
| C1 claim stolen dispatch→reserve | `test_c1_claim_stolen_between_dispatch_and_reserve` | pass | pass | Exactly-once preserved |
| C2 claim stolen reserve→persist | `test_c2a_…_between_reserve_and_validation`, `test_c2b_claim_steal_blocks_on_persist_share_lock` | pass | pass | Fenced true-up 0 rows; reserved_bytes restored |
| C4 worker killed after rate admit | `test_c4_worker_killed_after_rate_admit` | pass | pass | Storage untouched; slot waste conservative |
| C8 M28 window backstopped | `test_c8_m28_window_backstopped_by_persist_fencing` | pass | pass | Persist-time fencing remains the backstop under B14 |

13 deselected = X3/X4/X6/X8, C3/C5/C6/C7/C9, G3×2, static audit,
E-R05 nodes, not re-run per file 21's re-run list (C10 ran and
passed, above).

## 4. Divergence from the `0ec4497` G2 run

**None.** Every re-run row that passed against `0ec4497ed234`
passes against B14 on both engines; deadlock delta 0 in all rows;
no new lock-wait, fencing, or exactly-once finding. B14's advisory
locks sit at the contracted `rate_domain` merged-order position
and do not disturb the phase order (rate admission → fetch →
storage reserve → persist → finalize). Gate C's G2 shipping gate
therefore stands satisfied against the preserved B14 candidate;
rows not in the re-run list (X3, X4, X6, X8, C3, C5–C7, C9, C10,
G3, E-R05) remain verified against `0ec4497` only — B14 touched
neither eviction/shed paths nor S-4/fail-closed semantics, but
that is an argument from diff scope, **not measured**; a full
23-row B14 run is the cheap way to close it if the coordinator
wants the stronger claim.

## 5. G5 input recorded

`rate_domain` storage 4.57 MiB @10k tenants (B-measured, B14)
recorded for Phase 4 G5 reconciliation against the accepted
DEP-E-S5 range (5.2 MiB estimated shared-host – 9.28 MiB measured
worst case @10k; 9.28 MiB conservative provisional reservation
stands). The 4.57 MiB figure is one table's measured size, not
the limiter-state total; G5 reconciles table+index+waiter+
reservation state against the reservation without double-counting
and does not relax the provisional 9.28 MiB on a single-table
figure.

Skipped: full 23-row B14 re-run (file 21 re-run list executed;
remainder argued-not-measured above); hosted verification (not
measured by construction); B14 WAL bound re-verification (B's
Gate 2B evidence, outside this task).
Risk to know: the provisional test chain chains 0029 on
0027_enrichment, while the preserved remote chains it on
0028_cluster_canonical_fix — schema content is identical (diff-
proven), but the full integration chain must still be verified
end-to-end at integration reservation.
