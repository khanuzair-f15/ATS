# ADDENDUM — Track E storage coordination completion (B55)

Scope: Uzair Decision 4 (2026-12-09), JI-PROMPT-2026-12-08-01.
Branch `ji-2026-12-08-01-storage-coord` from `cae4071` (B52).
Disposable PG16.15 (:55489) + PG17.12 (:55490) only; hosted NOT
measured. Budgets unchanged: 340 MiB usable / 400 MiB absolute.

## 1. Admission/growth path audit

Every path that allocates or grows staging capacity was audited
against E's authoritative reservation contract
(`reserve_lone_board` / `revalidate_lone_board` /
`release_lone_board`, budget lock position 1 committed before
staging lock position 4):

| Path | Contract consumption | Verdict |
|---|---|---|
| Initial in-envelope admission (`_admit_staging`, total ≤ 30 MiB) | B37 envelope + E persist seam; no lone token needed (charge ≤ envelope by construction) | OK (unchanged) |
| Lone initial admission (empty system, charge > envelope) | E token reserved Phase B, verified active Phase C | OK |
| Oldest-admitted growth backstop | E token revalidated Phase B; growth beyond token defers | OK, one fix below |
| Unknown-size charge growth (Phase C recompute > Phase B token) | Defers (`concurrency_deferred`, 1 s retry); retry revalidates at grown peak. In-call re-reserve is impossible without holding the staging lock while requesting the budget lock (binding order), and fenced single-worker staging makes Phase A/C charge divergence near-impossible; deferral is the correct backstop | OK |
| FIFO / board-cap deferrals after Phase B token committed | **Bypass found**: deferral did not carry the committed token id, so `record_storage_deferral` could not persist it — reservation orphaned until E TTL (bounded double-charge) | **FIXED**: all `_admit_staging` deferrals now carry `lone_token[0]` |
| Token-insufficient deferrals (growth/lone branches) | **Bypass found**: carried `gen.lone_reservation_id` (None on initial admission) instead of the committed token | **FIXED**: carry `lone_token[0]` |
| Supersession (`create_generation`) | Queues lone release; drained post-commit by `staged_ingest`/`persist_next_segment` | OK |
| Dormant expiry (`_sweep_staging`) | Queues lone release; `expire_dormant_generations` drains post-commit | OK |
| Finalization | Queues lone release post-commit (B49) | OK |
| Claim-token rotation | Fresh reserve; orphan expires via E TTL (bounded, documented) | OK |

Regression tests: `test_boards_full_deferral_persists_token`,
`test_charge_growth_beyond_token_defers_then_revalidates`
(`tests/db/test_storage_coord_db.py`).

## 2. Cadence resolution: 120 s freshness vs 300 s reconcile

Mechanism (freshness bound NOT relaxed): on an
`accounting_stale` outcome, `_reserve_lone_token` triggers E's
on-demand measurement refresh `refresh_lone_footprint`
(storage_admission.py, E-owned vendored core of E's reconcile)
and retries the reserve exactly once. The refresh, under the
budget lock: no-ops when the snapshot is already fresh+reliable
(at most one refresh per staleness window across workers);
otherwise re-measures `pg_database_size`, absorbs committed
reservations into the measured size, carries active
reservations to the new epoch, recomputes the reserved counter
from the ledger, and stamps `measured_at`. The 120 s bound is
met by a genuinely fresh measurement. Missing budget row and
timeouts still fail closed. The `relation_bytes` decomposition
remains E's full-reconcile duty (documented in the function);
E implements/owns this entry point at integration (B's vendored
copy is replaced with E's module, as with B49).

Verified: admission at snapshot age 200 s succeeds with epoch
rolled once; refresh no-op when fresh; active reservation
carried across the epoch roll and revalidated at a grown peak;
counter drift > 1 MiB healed by ledger recomputation (B49
drift test updated to B55 semantics).

## 3. Blocked-generation reclamation

Policy (implemented in `_sweep_staging`): a generation with
`storage_blocked_reason` set is superseded on the B30 path
(staged payloads deleted, reservation converts to drain charge,
lone token released post-commit, generation row retained as
audit with its boundary report) once either bound hits:

- `STORAGE_BLOCKED_MAX_DEFERRALS = 20` non-progress admission
  attempts, or
- `STORAGE_BLOCKED_RETENTION_S = 3600 s` since
  `last_progress_at`.

Deferrals never stamp `last_progress_at`, so a generation
making progress is never reclaimed; `storage_deferrals` resets
on successful admission. `generation_status` reports
`storage_reclaimed` for superseded storage-blocked generations
(boundary report + coverage limitation remain visible). No
closures are evaluated for a superseded generation (fencing);
the source's next poll creates a fresh generation. Capacity
returns after the 300 s drain window (deleted rows hold
physical space until vacuum — B37 semantics).

Verified: reclamation at both bounds; progressing blocked
generation exempt; staged rows deleted; lone token released;
no job rows touched; fresh generation stages after drain.

## 4. Prefix-index cost coordination (for Track E)

Measured (`prefix_bench_b55.py`, results
`prefix_bench_b55.json`, disposable PG16, synthetic titles with
1–2-token prefixes):

| N | prefix compute | backfill UPDATE | index build | steady cost/job | displaced (steady) |
|---|---|---|---|---|---|
| 25,000 | 1.35 s | 17.8 s | 0.09 s | — | — |
| 100,000 | 5.69 s | 80.3 s | 0.95 s | **39.3 B/job** (29.0 column + 6.3 GIN + 4 count) | ≈1,600 jobs per 100k indexed |

Backfill transient: the UPDATE rewrites every row version
(relation delta ≈435 B/job at 100k before vacuum); plain
VACUUM does not shrink it — VACUUM FULL (or E's maintenance
window) reclaims. Migration/backfill peak for E's budget:
steady ≈39 B/job measured on short synthetic titles; B36's
~100 B/job retained as the planning bound for longer titles
(prefix length grows with title token count). Backfill should
run in bounded batches inside E's maintenance accounting, not
as one 100k-row transaction (80 s contended).

Selective prefix indexing (research only, NOT implemented):
index prefixes only for employers whose same-company pool
exceeds the liveness bound (~18,298), since partitioned dedup
is only needed there; NULL-prefix rows are already fetched
unconditionally by the partitioned path (exactness preserved —
B36 NULL-prefix fetch), so selectivity costs fetch volume only
for oversized pools, where the prefix exists. Benefit: steady
cost scales with oversized-employer jobs instead of the whole
corpus (at beta scale likely <5% of jobs). Cost: a pool-size
trigger + backfill-on-crossing job, and prefix staleness when
an employer crosses the threshold mid-generation (mitigated by
NULL-fetch exactness). Recommendation: adopt selective
indexing if/when partitioned dedup is activated; full-corpus
indexing is unnecessary spend under the 400 MiB budget.

## Verification summary

- PG16: storage-coord + storage-aware + staging-bound + staged
  suites **49 passed**.
- PG17 spot: storage-coord + storage-aware **33 passed**.
- Migration chain to 0034 applied clean on both majors.
- Hosted: NOT measured (cadence refresh cost, vacuum behaviour
  and prefix costs require hosted re-measurement).
