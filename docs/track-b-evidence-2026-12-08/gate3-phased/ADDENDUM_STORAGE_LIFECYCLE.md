# B64 — Storage lifecycle verification vs E canonical S-1 (Workstream C, overnight directive §7)

Candidate: gate5 worktree @ `54cc93f` (B64 commits `eb0493e`, `fa7e57c`, `54cc93f` on
`ji-2026-12-08-01-gate5`, atop B65 `bc0c7bd`). Chain: E-seed (0025-shaped tables via
`e_s1_tables` fixture) + B migrations 0026→0033 (`0033_lone_reservation_token` head).
Environments: disposable PG16.15 (port 55511) full; PG17.12 (55512) spot. Hosted NOT measured.
Skills: @ponytail, @karpathy-guidelines, @supabase_postgres_best_practices (followed).

## Defects found, reproduced, fixed (permanent IDs)

### PERF-2026-12-10-06 — storage-coord suite false pass (test harness)
`tests/db/test_storage_coord_db.py` lacked the `e_s1_tables` fixture; it passed only
when a sibling suite seeded E's tables first (suite-order-dependent). Standalone PG17:
8 failed / 8 errors (`relation "storage_budget_state" does not exist`). Fix:
`pytestmark = [pytest.mark.db, pytest.mark.usefixtures("e_s1_tables")]`. Re-verified:
coord 8/8 standalone PG17.

### PERF-2026-12-10-07 — multi-board growth deadlock (product liveness)
Phase B reserved an E lone token only when a single charge exceeded the 30 MiB
envelope, but `_admit_staging`'s oldest-growth backstop requires a token whenever
growth pushes the aggregate past the envelope. Three admitted mid-size boards
(charge ~10.29 MB at count floor, growing via the logical term) deadlocked: all
persisted staged segments, none could stage more. Reproduced by bench stall and
regression test (FAIL pre-fix 80.91 s / PASS post-fix). Fix: Phase B also reserves
when the generation is admitted, growing, and Phase-A aggregate + charge_new exceeds
the envelope; Phase C re-verifies oldest status under the staging lock (token for a
non-oldest board is carried by its deferral, B55 semantics).

### PERF-2026-12-10-08 — expired lone reservation wedges board (product liveness)
E reservation TTL is 300 s. A lone reservation expiring mid-staging revalidated in E
as `accounting_stale` forever ("lost/expired reservation defers as accounting_stale");
`_reserve_lone_token._attempt` fell back to a fresh reserve only on claim-token
mismatch / vanished row. Observed live: reservation 153 expired 00:43:19 UTC
2026-12-10, lone generation stuck at seen 96,000 with repeated `accounting_stale`.
Fix: revalidate only a live (active, unexpired, claim-matching) row; otherwise
reserve fresh (orphan expires via E TTL sweep, bounded double-charge window).
Regression test FAIL pre-fix / PASS post-fix.

### PERF-2026-12-10-09 — snapshot resident double-counts staged bytes (product, vendored E snapshot)
`_footprint_from_budget` set `resident_bytes = measured_db_bytes` (whole database,
staging relations included). E's S-1 definition: resident excludes staging
relations. On growth revalidation of a partially staged lone board, its staged
bytes were counted in resident AND in the candidate peak, falsely deferring
`oversized_blocked` while the real database total was far below the 340 MiB
usable cap (bench: DB 188 MiB, lone 100k wedged at seen 98,000; diagnostic
`DEFERRED oversized_blocked supported_max=154781 headroom=159269865`).
Fix: resident = measured_db_bytes − pg_total_relation_size(ingest_staged_posting)
− pg_total_relation_size(ingest_generation), measured live under the budget lock.
Regression test FAIL pre-fix / PASS post-fix. **E coordination required:** the
vendored snapshot is replaced by E's `retention.py` at integration; E must confirm
its resident computation excludes staging relations identically, or the defect
returns on the integrated tree.

## Per-item verdicts (§7 list)

| Item | Verdict | Evidence |
|---|---|---|
| Atomic reserve/revalidate/release | PASS (local) | storage_aware+coord suites PG16 52/52 combined run; PG17 spot 11/11 (lifecycle+coord) |
| Initial + growth admission | PASS after -07/-09 fixes | regression tests `test_multi_board_growth_past_envelope_no_deadlock`, `test_snapshot_resident_excludes_staging` |
| Lone oversized | PASS (local) | B48/B49 verdicts re-verified in suites; bench lone 100k (below) |
| Global concurrency ≤3 boards | PASS | staging_bound suite; bench concurrent peak boards ≤3 |
| Byte-aware accounting | PASS | charge = max(count×700, logical×1.40)×1.47 verified in suites + bench charges |
| Drain-inclusive charging | PASS | B37/B43 verdicts re-verified; bench lone deferred while drains active |
| Stale fail-closed | PASS | coord suite (missing/stale >120 s lone path defers, envelope path unaffected) |
| On-demand refresh | PASS | B55 mechanism re-verified; epoch rolls observed live during bench (epoch 20→33) |
| 120 s bound | PASS (local) | refresh triggers on stale, ≤1 refresh per staleness window; bound met by fresh measurement |
| 300 s cadence alignment | PASS (local) | B55 resolution stands; no freshness relaxation |
| Dormant cleanup | PASS | lifecycle SIGKILL test: dormant expiry reclaims staged rows, drain charge applied |
| 20/3600 reclamation | PASS | B55 sweep re-verified in coord suite |
| Crash recovery (SIGKILL mid-staging) | PASS | `test_sigkill_mid_staging_atomic_then_reclaimed`: staged rows == seen_count, whole 1k chunks only, reclaim → fresh generation stages |
| Retry storms | PASS | B49/B55 verdicts (single reservation under 5-way storm) re-verified |
| Competing-worker double-reservation | PASS | storage_aware competing-workers test (exactly one reserved) PG16+PG17 |
| Token carry/release exactly-once | PASS after -08 fix | B55 carry fixes + -08 fresh-reserve on expiry; release fenced via stored token |
| Index high-water growth | MEASURED | bench cycles (below) |
| Physical vs logical reclamation | MEASURED | bench cycles (below); logical deletion ≠ physical until VACUUM (B30 stands) |
| Migration/backfill transient peaks | MEASURED | bench prefix section (below) |
| Concurrent-board transient peaks (3×10k + 100k lone) | MEASURED | bench concurrent section (below) |

## Bench measurements (PG16, `storage_lifecycle_b64_pg55511.json`)

Load conditions: shared 1.5-CPU host with sibling agents throughout; wall times
are contended upper bounds, sizes are exact.

**Cycles (3× stage 10k → supersede → VACUUM):** peak staged physical
11.02 → 12.21 → 12.26 MiB; heap 9.76 MiB every cycle (space reuse after VACUUM);
indexes 1.23 → 2.42 → 2.42 MiB (high-water growth on cycle 1, stable after);
logical payload 7.70 MiB (physical/logical ≈1.43–1.59×). After supersede,
physical size unchanged (logical deletion only, B30 stands); after VACUUM heap
truncates to 0 and indexes retain the high-water mark (2.42 MiB retained;
DB 9.64 → 12.22 MiB across 3 cycles). Periodic REINDEX/VACUUM FULL remains an
E maintenance item; no unbounded growth observed across cycles (cycle 2 = cycle 1).

**Concurrent (3×10k interleaved stage+persist, then lone 100k):** 3×10k wall
887 s (contended); all three finalized (30,000 jobs). Lone 100k staged fully in
214.6 s post--09-fix (pre-fix wedged at 98,000); persist then blocked
`oversized_pool_memory` as designed (pool >31,208 memory bound; payloads
retained and charged). Peak staged physical 111.0 MiB (heap 97.66 + indexes
13.23 MiB); peak charges 162.42 MiB — charge/physical 1.46, matching the 1.47
drain factor (charge model validated at 100k scale). Final DB 197.8 MiB with
the blocked lone generation retained. Jobs displaced at lone peak ≈47,500
(111.0 MiB ÷ 2,451 B/job, B30 rate). `lone_during_3boards` is null by bench
design: the bench's stage retry loop absorbs deferrals internally, so the
deferral reason during the 3-board window was not captured; drain-inclusive
deferral itself is covered by the staging_bound/coord suites. The 3-board
envelope peak (28.297 MiB) stands from B37's bench.

**Prefix/GIN (100k jobs):** seed insert 87.2 s; backfill UPDATE 75.2 s;
transient +445.6 B/job (row versions until VACUUM FULL; refreshes B55's ~435);
GIN 2.07 MiB pre-vacuum → 0.60 MiB (6.3 B/job) post-vacuum; 10k inserts with
prefix populated 7.58 s. The bench's `steady_b_per_job` (−205) is **not** a
valid steady-state measure: `job_before` includes insert-era index bloat and
VACUUM FULL rebuilds every index compactly, so the delta mixes bloat removal
with prefix cost. B55's steady 39.3 B/job (isolated measurement) stands;
planning bound remains ~100 B/job.

## Suites

- PG16 (55511) final: storage_aware + storage_coord + staging_bound + staged +
  storage_lifecycle = **53/53 PASS** (365 s). PG17 (55512) spot: lifecycle +
  coord + aware = **37/37 PASS** (146 s). Earlier runs: PG16 52/52 pre--09-fix;
  PG17 lifecycle+bound+staged 18/18.
- The -09 fix initially failed 6 storage_aware tests whose budget seeding
  assumed resident == measured_db_bytes; seeding now adds current staging-
  relation sizes (effective resident unchanged) and supported-max assertions
  derive from the live snapshot — contract quantities identical, no bound
  weakened.
- Pre-fix reproductions: -07 FAIL 80.91 s, -08 FAIL 17.89 s, -09 FAIL 11.27 s
  (each with fix stashed), all PASS post-fix.

## Remaining / integrated requirements

- E confirmation of resident-exclusion semantics in canonical `retention.py` (-09).
- Gate 5 successor contract must record: Phase B token widening (-07), expired-
  reservation fresh reserve (-08), resident definition (-09).
- Hosted: reservation TTL (300 s) vs real invocation/staging durations, drain
  window, index high-water maintenance cadence — NOT measured.
- PG17 bench spot: suites only (bench PG16); PG17 numbers NOT measured.
