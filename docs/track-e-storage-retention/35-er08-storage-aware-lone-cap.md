# E-R08 Option (a) — Storage-Aware Lone-Board Admission (E Side)

Date: 2026-12-09. Authority: Uzair approval 2026-12-09 22:07 IST
(Option (a)); B48 contract alignment (B reads, E provides).
Checkpoint §53; register D-E-30. Local commit on
`ji-2026-12-08-02-storage-retention` (no push in this step).

## 1. Defect (B43 verdict, consumed)

B37's staging envelope (≤3 boards AND ≤30 MiB effective
charges) is exceeded by design above 30,570 postings (100k
charge 98.234 MiB, physical 73.328 MiB). Staging admission
never consulted the resident corpus: safe at the measured
~112 MiB corpus (100k lone peaks DB 183.452 MiB), bypassable
at E-cap corpus (362.4 MiB resident → 60k ≈415.9 MiB,
100k ≈445 MiB). Storage boundary N_max ≈392,544 @112.6 MiB
corpus; ≈99,818 @320; ≈39,972 @362.4 (B43, measured
disposable). Processing boundary pool ≤18,298 unchanged.

## 2. Contract implemented (B48-aligned)

- **Provider**: `storage_footprint_snapshot(session, ...)` in
  `src/jobindex/db/retention.py` exposes exactly the B48
  interface: `resident_bytes` (measured DB size at epoch
  start, `storage_budget_state.measured_db_bytes`) +
  `outstanding_reservation_bytes` (ledger charges not yet
  absorbed into the measured size; reconciliation absorbs
  committed bytes into resident, so the two never
  double-count) + `measured_at`, plus `epoch`,
  `counter_drift_bytes`, `reliable`. Missing singleton →
  `None` → fail closed.
- **Headroom formulas (both exposed, cannot drift)**:
  B48 hard headroom = 400 MiB − (resident + outstanding);
  E binding usable headroom = 340 MiB − (resident +
  outstanding). Candidate projected peak uses B's measured
  charge (`staging_projected_peak_bytes`:
  max(postings×700 B, logical×1.40)×1.47; B owns the
  formula, E mirrors it for pricing).
- **Caps**: normal path cap = min(30 MiB envelope charge,
  usable headroom); lone-exception cap (candidate above the
  envelope) = usable headroom — always inside the 400 MiB
  hard budget, so the exception can never bypass the
  overall storage contract. 400 MiB ceiling, 30 MiB normal
  envelope and 3-board limit preserved.
- **Atomicity**: `reserve_lone_board` runs one short
  transaction — budget lock (merged-order position 1) →
  expiry sweep → footprint snapshot from the locked row →
  evaluation → reservation insert (position 8) + reserved-
  counter increment. Competing workers serialize on the
  budget lock and every active reservation counts in
  outstanding, so the same headroom cannot be reserved
  twice. `revalidate_lone_board` re-charges unknown-size
  growth under budget→reservation locks (own charge +
  remaining headroom; existing charge retained untouched
  on deferral). `release_lone_board` is fenced
  exactly-once; expired reservations are swept and their
  headroom reclaimable (crash boundedness).
- **Fail-closed**: missing snapshot, counter drift >1 MiB,
  or snapshot age >120 s (`LONE_SNAPSHOT_STALE_AFTER_S`,
  provisional B48 bound) defer as `accounting_stale`.
  General S-1 admission keeps its 900 s / drift >1 MiB
  bounds; both are stated explicitly in code so B's read
  contract and E's provider agree.
- **Deferral semantics (distinct)**: `storage_headroom`
  (fits once outstanding reservations clear; retryable),
  `oversized_blocked` (cannot fit even cleared at the
  current resident size; decision carries
  `supported_max_postings` as the supported-size boundary
  and coverage limitation), `accounting_stale`;
  `concurrency_deferred` remains B's staging-lock domain.
  Eventual progress is not claimed from FIFO alone: a
  persistently non-fitting board reports its boundary
  (e.g. resident 250 MiB → supported max 91,712 postings
  at the B37 charge rate; resident 320 MiB → 20,386).
- **Lock order for B**: `storage_budget_state` (position
  1) before B's staging-bound lock (rate_reservation
  family, position 4) and before any staging-relation
  lock. B must never hold its staging-bound lock while
  requesting the budget lock. The committed E reservation
  row is the atomic token B checks under its lock before
  admitting staging rows.

## 3. Verification (disposable; hosted not measured)

Fresh DBs `er08_lone16`/`er08_lone17` @ explicit revision
0026, NO_PROXY sanitized, PYTHONPATH=$PWD:$PWD/src.

- Units: `tests/test_admission_units.py` **21/21 pass**
  (5 new: charge formula vs B37 basis, resident-size
  matrix, storage_headroom vs oversized distinction,
  119 s/121 s lone staleness + drift + missing fail-closed,
  normal cap = min(envelope, headroom)).
- DB: `tests/db/test_lone_board_admission_db.py` **4/4
  PG16 + 4/4 PG17 pass**:
  - Matrix 25k/40k/60k/100k × resident 100/250/320/362.4
    MiB: all admit @100 (40k+ lone exceptions); 100k
    oversized_blocked @250 (boundary 91,712); nothing
    admits @320/362.4, including where 400-hard headroom
    alone would fit the board (usable cap binds).
  - Concurrency: two workers racing 60k boards for 90 MiB
    headroom — exactly one reserves, the other defers
    storage_headroom; after release the deferred board
    admits (eventual progress on retry, measured).
  - Fail-closed: snapshot interface read back
    (resident/outstanding/measured_at); 121 s stale and
    2 MiB drift both defer accounting_stale, counter
    untouched.
  - Growth: 25k→60k re-charge pass; →100k
    oversized_blocked with charge retained; release
    exactly-once; crash-expired reservation swept and
    headroom reclaimed by the next reserve.
- Affected suites: admission DB + units **31/31 PG16
  pass**; Ruff clean; Mypy clean; collection **397**
  (393+4 milestone reference).

## 4. Status and remaining work

- E-R08 E side: **pass** (disposable scope). E-R08 remains
  **open** pending: B staging-side integration (call
  reserve/revalidate/release around staging admission,
  staging-bound lock interaction per §2 lock order), and
  E-R10 integrated re-measurement (lone peak at final
  head incl. index split, PG17/hosted sizes — hosted not
  measured).
- Supported-size boundary: reported per decision via
  `supported_max_postings`; boards above the boundary at
  the current resident size are a coverage limitation
  until corpus pressure falls or partitioned staging
  (future candidate, not authorized) lands. No ceiling
  changed; no silent increase.
- G5 remains partial; E-R06 armed. Freeze sequence
  unchanged: E-R01 re-proof → E-R08 B integration + E-R10
  → freeze only if every binding criterion passes.

Skipped: B staging-side call-site integration (B-owned;
contract + README section provided), Gate C matrix re-run
(no new lock positions introduced — budget 1 → reservation
8 only; integrated re-run rides E-R10/Phase 5), hosted
measurement (not authorized). Risk: the 120 s lone
staleness bound is provisional (B48) — reconciliation
cadence is 300 s, so lone admission will fail closed
between reconciliations unless B/E align cadence at
integration; recorded for the integrated run.
