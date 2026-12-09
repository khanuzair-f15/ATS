# B48 — Storage-aware lone-board admission (E-R08 Option (a))

JI-PROMPT-2026-12-08-01. Disposable PG16 @55483 + PG17 @55484,
chain to 0033_storage_footprint (provisional). Hosted NOT measured.

## Problem (B43 E-R08 finding)

B37 lone-board admission lets a single board above the 30 MiB
envelope (~30,570 postings) progress on an empty system, and the
oldest-admitted growth backstop lets an admitted board grow past
the envelope. Staging admission never consulted resident corpus:
at an E-cap corpus (~362.4 MiB), a lone 60k board totals ~415.9
MiB and 100k ~445 MiB — past the 400 MiB contract.

## S-1 footprint interface (B-side read contract)

Migration 0033 adds `storage_footprint_snapshot`, a singleton
(id=1) populated by Track E's accounting; B reads only.

| column | meaning |
|---|---|
| resident_bytes | resident corpus bytes, staging relations EXCLUDED |
| outstanding_reservation_bytes | E storage-admission reservations |
| measured_at | measurement timestamp (staleness bound input) |
| updated_at | row write timestamp |

Authoritative S-1 total (no double-counting):

```
total = resident_bytes
      + outstanding_reservation_bytes
      + other generations' B37 charges (active + drains)
      + candidate projected peak (its B37 charge)
```

Staging physical space is accounted through B37 charges, hence
resident_bytes excludes staging relations. The candidate's own
existing reservation is excluded from "other" charges, so growth
revalidation counts its peak exactly once.

Projected-peak choice: the B37 charge itself, conservatively.
The charge prices 1,029 B/posting including the 1.47 drain
factor vs ~770 B/posting measured physical (ratio ~0.75, B43);
applying the 0.75 ratio on top would discount the drain
allowance twice.

## Enforcement

- Lone admission (others == 0, charge > envelope) and
  oldest-admitted growth beyond the envelope require
  `headroom = 400 MiB - (resident + outstanding + others) >=
  charge_new`, checked under the existing staging-bound advisory
  lock in the same transaction that writes the reservation —
  atomic across workers; exactly one racer reserves.
- Growth revalidation: every charge refinement that increases
  the reservation beyond the envelope re-checks headroom
  (unknown-size boards included). No growth -> no revalidation.
- Fail-closed scope decision: missing/stale (>120 s provisional)
  /unreliable snapshot defers only the lone/growth exception
  path (`storage_footprint_stale`). Ordinary in-envelope
  admission continues under B37 + E's persist seam.
- Insufficient headroom defers with `storage_headroom` (distinct
  from `concurrency-deferred` and B36 oversized blocking),
  carrying `supported_max_postings = (headroom-1)//1029`.
- Persistent non-fit: after 5 storage_headroom attempts the
  generation records `storage_headroom_persistent`, the
  supported-size boundary, coverage-limitation flag and
  alternatives in `generation_status`; retry cadence backs off
  (B36 backoff curve) instead of high-frequency retries. A
  parked generation does not FIFO-block fitting boards behind
  it; its request stamp is retained so priority reasserts when
  headroom returns. Successful admission clears the block.
- Lock order unchanged: staging-bound advisory lock ->
  generation row locks; the footprint read is a plain SELECT
  inside that lock. No new lock domains. Retry/crash/fencing/
  fairness semantics preserved (idempotent per-generation
  reservation; claim reclamation carries the reservation).

## Verification (tests/db/test_storage_aware_db.py, 20 tests)

Resident sizes seeded through the footprint interface (E's
accounting surface); board charges via total_expected
(25k=24.54 MiB, 40k=39.25, 60k=58.88, 100k=98.23 MiB).

| scenario | verdict |
|---|---|
| 25k/40k/60k/100k @ resident 50 MiB | all admitted (PG16+PG17) |
| 25k/40k/60k/100k @ resident 200 MiB | all admitted |
| @ resident 350 MiB (headroom 50 MiB) | 25k admitted (in-envelope), 40k admitted (39.25 <= 50), 60k/100k deferred `storage_headroom`, supported_max = 50,951 |
| resident 300 + E outstanding 80 MiB | 40k deferred (outstanding counted) |
| missing footprint | lone 40k deferred `storage_footprint_stale`; in-envelope 25k admitted |
| stale footprint (>120 s) | lone 60k deferred; fresh snapshot admits |
| 2 workers racing, headroom fits one 60k | exactly one reserved; total reserved <= headroom (no double-reserve) |
| unknown-size growth 10k -> 40k -> 60k @350 | 40k growth admitted; 60k growth deferred `storage_headroom`; prior reservation retained |
| corpus drains 350 -> 290 MiB | deferred 60k admitted |
| persistent non-fit (5 attempts) | boundary report: supported_max 50,951, coverage_limited, alternatives, next_retry_at; backoff echo does not consume attempts; in-envelope board behind parked generation progresses |
| retry storm (5x same board) | single reservation, idempotent |

Suites: storage-aware 20/20 PG16, 20/20 PG17; combined
staging-bound + staged + storage-aware 36/36 PG16; PG17
staging-bound + storage-aware 28/28. Migration 0033
down/up PASS both majors. Ruff: 1 pre-existing E501 (models.py
:791, untouched); mypy: 2 pre-existing Greenhouse union-attr
errors (base, untouched). B37 lone test updated to seed a fresh
footprint (B48 semantics change, deliberate).

## Boundary behaviour / limits

- Supported-size boundary is charge-priced (1,029 B/posting);
  physical peaks run ~0.75x charge, so the boundary is
  conservative by ~25% of charge.
- In-envelope boards (<=30 MiB total charges) are not
  headroom-gated; resident growth remains governed by E's
  persist seam + corpus caps. The 400 MiB contract therefore
  still depends on E's resident accounting being authoritative
  (S-1) — B enforces only the staging-side exception paths.
- Staleness bound 120 s and non-fit attempt bound 5 are
  provisional; hosted re-measurement required before activation.
- DB test collection grows by 20; S1 guard operator patch at
  integration re-measures cumulatively (unchanged rule).

## B49 alignment with E's landed S-1 contract (2026-12-09)

B48's own footprint table + 400 MiB headroom gate (checked under
the staging lock) is superseded by E's landed contract (E-R08,
file 35 §53). Alignment diffs found and fixed:

1. **Duplicated reservation logic removed.** B now consumes E's
   `reserve_lone_board` / `revalidate_lone_board` /
   `release_lone_board` / `storage_footprint_snapshot`
   (vendored verbatim into `src/jobindex/db/storage_admission.py`
   from E's retention.py; replaced by E's module at integration).
   B48's `_require_storage_headroom` and the
   `storage_footprint_snapshot` table are deleted (migration
   0034 creates E's `storage_budget_state` +
   `storage_admission_reservation`, DDL verbatim from E 0025,
   provisional numbering reconciled at central allocation).
   Candidate peak = B's B37 charge passed explicitly (B owns the
   formula; pricing cannot drift).
2. **Lone cap 400 → 340 usable headroom.** E's binding cap is
   remaining headroom to the 340 MiB usable budget (400 MiB hard
   remains the outer contract). Boundary re-measured: resident
   290 MiB admits 40k (39.25 MiB), rejects 60k/100k.
3. **Deferral names aligned.** `storage_footprint_stale` →
   `accounting_stale` (missing/stale >120 s/drift >1 MiB,
   fail-closed, lone path only); headroom insufficiency split
   into `storage_headroom` (fits once outstanding clears;
   retryable, persistent after 5 attempts) vs
   `oversized_blocked` (cannot fit even cleared; persistent
   boundary report immediately, `supported_max_postings` from
   usable headroom).
4. **Lock order 1 → 4 enforced.** B48 read the footprint under
   the staging lock (inversion vs E's merged order). B49:
   Phase A unlocked reads → Phase B E reservation (budget lock,
   own transaction, commits) → Phase C staging lock + token
   verification (plain read). Releases run post-commit only
   (finalize/supersede/dormant-expiry drain). Audit test records
   reserve-before-staging-lock ordering; concurrent lone
   admissions from 2 workers: exactly one admitted, E counter ==
   one peak (no double-reserve), no deadlock (30 s bound).
5. **Token lifecycle.** `ingest_generation.lone_reservation_id/
   epoch` persist the committed token; growth revalidates the
   same token (deferral retains the charge, never
   double-charged); claim-token rotation reserves fresh (orphan
   expires via E TTL sweep, bounded); release is fenced
   exactly-once using the reservation's stored token.

**Cadence integration requirement (recorded, bound not
widened):** E reconciles every 300 s (`RECONCILE_CADENCE_S`) but
the lone staleness bound is 120 s, so lone admission fails
closed between reconciliations unless integration aligns the
cadence (reconcile at ≤120 s or refresh `measured_at` on
reserve). Hosted re-measurement required before activation.

Verification: storage-aware 25/25 PG16 (usable-cap boundary,
headroom/oversized split, missing/stale/drift fail-closed,
lock-order audit, competing workers, growth revalidation,
release on supersede + exactly-once, drain progress, both
boundary reports, retry storm single-token); staging-bound +
staged 16/16 PG16; combined 41/41 PG16; PG17 spot
storage-aware + staging-bound 33/33; ingestion-generic +
greenhouse + enrichment 42/42 PG16. Migration 0034 down/up
PASS PG16 (0033 restored, 0034 re-applied, suite re-passed).
Ruff clean on touched files (1 pre-existing E501 models.py
untouched); mypy clean except 2 pre-existing Greenhouse
union-attr errors. Hosted NOT measured.

## B58 landing-prep de-duplication (2026-12-10)

C Gate 3a chain audit dispositions R-a/R-b applied:

- **0027_enrichment**: bare REVOKE from anon/authenticated/
  search_reader/search_limiter replaced with the 0026 guarded
  DO-block pattern (per-role `pg_roles` existence checks).
  Downgrade drops the table (ACLs vanish with it), so no
  role-dependent downgrade statement exists — symmetric under
  role presence/absence.
- **S-1 de-duplication**: 0033_storage_footprint (B48) and
  0034_e_s1_contract (B49) removed; E 0025_storage_retention is
  canonical for storage_budget_state +
  storage_admission_reservation + footprint snapshot. New
  **0033_lone_reservation_token** (down 0032_staging_bound,
  chain head) keeps only B-owned ingest_generation columns
  (storage_deferrals/storage_supported_max/
  storage_blocked_reason/lone_reservation_id/
  lone_reservation_epoch) plus a guarded FK
  fk_ingest_generation_lone_reservation → E ledger (added only
  where E's table exists; ON DELETE SET NULL). ORM
  lone_reservation_id now declares the same FK.
  storage_admission.py vendored E functions unchanged (marked
  replaced by E retention.py at integration).
- **Test setup**: conftest `e_s1_tables` fixture seeds E-shaped
  tables from E 0025 DDL verbatim (IF NOT EXISTS + singleton
  seed); storage-aware + staging-bound suites use it. B
  migrations no longer create E tables.

Verification (disposable PG16 :55492 + PG17 :55493, fresh
clusters, roles initially absent): 0027 up/down/re-up PASS
roles-absent and roles-present on both engines; with roles
present, has_table_privilege confirms search_reader and anon
hold no SELECT on job_enrichment. Full 0026→0033 cycle
up/down/re-up PASS both engines; head =
0033_lone_reservation_token; E/B48 tables absent from B chain;
5 B-owned columns present; FK absent without E tables, present
(fk=1) after E-table seeding + 0033 re-cycle. Suites against
E-shaped seed tables: storage-aware + staging-bound + staged +
enrichment **52/52 PG16, 52/52 PG17**; storage-aware post-FK
25/25 both engines. PG17 driver summary 22/22 checks.
Ruff: 1 pre-existing E501 (models.py:846, untouched). Mypy
clean on models.py. test_schema_parity 2 failures pre-existing
(S1 doc set predates staged/S-1 tables; B36 dedup columns
undocumented in S1 doc) — not B58-caused. Clusters stopped,
data dirs removed, 0 test DBs remain. Hosted NOT measured.

For C (R-a/R-b re-derivation): corrected B chain head is
**0033_lone_reservation_token** (down 0032_staging_bound);
0027 revokes are role-guarded; no B migration creates E S-1
tables; integration order E 0025 → B 0026…0033 gives the FK
target before 0033 runs.
