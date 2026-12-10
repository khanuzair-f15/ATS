# Phase 3 calibration evidence — Track E (JI-PROMPT-2026-12-08-02 §6 Phase 3)

Status words: pass / fail / partial / estimated / not measured / blocked.
Disposable loopback PostgreSQL only; no hosted access.

## Environment

- Cluster: PG16 harness, port 55436 (Phase 3 calibration ran on the
  original `pg16-fresh` cluster, PostgreSQL 16.16; after a VM
  replacement the resume runs used fresh cluster
  `harness/pg16-phase3-resume`, also 16.16).
- Calibration DB: `jobindex_retention_phase3_cal_20261208`, migrated
  by explicit revision to `0025_storage_retention`; truncated/reset
  once mid-calibration (identity verified before destructive steps).
- Scripts: `calibrate_phase3.py` (A–F), `calibrate_drift.py`
  (clean drift + index-forced count cost).
- Outputs: `calibration.json` (2026-12-08T09:43:19Z),
  `calibration_drift.json` (2026-12-08T09:46:03Z).

## Measured results

| # | Quantity | Result | Label |
|---|---|---|---|
| A | Realized slope, 2k→4k batch (job 3,964.928 + occurrence 602.112 + change_event 290.816) | 4,857.856 B/posting; batch-1 slope 4,927.488 | measured |
| A | Error vs pre-calibration estimate 3,625 B/posting | +34.0% | measured |
| B | Churn: 4,000 updates → job relation growth 7,397,376 B | 1,849.344 B/update pre-VACUUM; 4,000 dead tuples | measured |
| C | Deferred tombstone slope, 2k→4k | 409.6 B/row vs 600 estimate (estimate kept: Phase 2 W1 measured 599.7 B/row at 10k rows; small-batch slope understates index growth) | measured |
| D | Persist duration (reserve→true-up) at 10 / 100 / 1,000 / 5,000 postings | 405.8 ms / 1,278.2 ms / 8,095.1 ms / 104,614.6 ms | measured |
| E | Drift, clean run: injected 3,547,136 B | drift 3,547,136 B, 0.0% error, level review | measured |
| F | Per-source count cost, 13,110 jobs | natural plan 13.832 ms (seq scans at ~53% selectivity); index-forced 6.607 ms, Index Only Scans (`job_origin_identity`, `occurrence_next_check`) | measured |

## Superseded run

The first drift run in `calibration.json` (`E_drift`: injected
7,168,000 B, drift −14,976,168 B) is **superseded**: the budget was
manually synced while the ledger was unabsorbed, so the figure does
not measure drift detection. The clean follow-up in
`calibration_drift.json` (epoch sync via reconcile, then inject)
is the operative evidence.

## Constants re-derived from this evidence

- `SAFETY_FACTOR` 1.25 → 1.55; `CHURN_ALLOWANCE_BYTES` 128 → 256;
  marginal estimate `(2026+771)*1.55 ceil + 256 = 4,592 B/posting`
  (covers the Phase 0 at-scale marginal 3,400 B/job with headroom;
  ~5.5% under the small-scale measured slope). Deferred-only charge
  `ceil(600*1.55)+256 = 1,186 B`.
- `RESERVATION_TTL_S` 180 → 300 (~3× the largest local persist
  segment, 10× the hosted 30 s ceiling).
- Drift thresholds kept: silent ≤2 MiB, warning 2–8 MiB, review
  >8 MiB or >2%; counter tolerance 1 MiB kept.

## Not measured

- Hosted inflow λ / closure rate, hosted persist durations,
  production row widths (synthetic widths; safety factor covers
  until drift recalibration), 125K/500K count-cost extrapolation
  (estimated only).
- λ≈115/day hard-cap breach is a scenario on measured costs, not
  measured hosted traffic (U-6 Option A labelling requirement).
