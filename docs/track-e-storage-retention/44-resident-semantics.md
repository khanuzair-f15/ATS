# 44 — Resident semantics: staging bytes counted exactly once (B64 defect -09)

**Section 59. Date: 2026-12-10 IST. Register: D-E-37.**
Status words: pass / fail / partial / estimated / not measured / blocked.
Environment for every measurement below: disposable PG16.16 (55436) /
PG17.12 (55437) harness clusters, fresh databases
`jobindex_e59_pg16` / `jobindex_e59_pg17` at explicit revision
`0027_change_event_index_diet` (read back from `alembic_version`),
`NO_PROXY` sanitized, collection scope `PYTHONPATH=$PWD:$PWD/src`.
Hosted: not measured.

## 1. Defect (B64 -09, confirmed in canonical E code)

B64 found B's vendored `_footprint_from_budget` set
`resident = measured_db_bytes` (whole `pg_database_size`), so a
partially staged lone board was double-counted: its staged rows
sat inside the measured size **and** its full peak was charged
through the lone reservation. B64's case: 100k board wedged at
98,000 staged postings with the database at 188 MiB — growth
revalidation saw resident + outstanding + growth > usable and
deferred forever. B fixed its vendored copy by excluding staging
relations per E's S-1 definition.

Canonical E code had the identical defect (**confirmed**):
`storage_footprint_snapshot` returned
`resident_bytes=int(budget.measured_db_bytes)`, and
`measured_db_bytes` is raw `pg_database_size` at reconcile/refresh
— staging relations (`ingest_staged_posting`, `ingest_generation`)
included whenever a board was mid-staging at measurement time.
Every `accounted = measured + reserved` site inherited the
double count (advisory band, op reservations, admission reserve,
scheduler Gate A inputs).

## 2. Fix (smallest complete change, at the measurement source)

`measured_db_bytes` stays the physical total (drift history and
column semantics unchanged). Every measurement now records the
staging bytes measured **at the same instant**:

- `STAGING_RELATION_NAMES = (ingest_staged_posting,
  ingest_generation)`, added to the reconcile decomposition
  (`_RELATION_SIZES_SQL` guards absent relations; zero-filled).
- Reconcile and refresh write
  `relation_bytes._staging_bytes_at_measurement` (refresh writes
  measurement metadata only — per-relation decomposition values
  and the `_full_reconcile` marker are untouched, §57 clock
  separation preserved).
- `resident_bytes(budget) = measured − staging_at_measurement`;
  snapshot, advisory band, op reservations, admission reserve
  and scheduler Gate A inputs all compute
  `accounted = resident + reserved`. Staging physical bytes are
  counted exactly once, via their charge (lone: E ledger;
  normal: B envelope charge).
- Drift is resident-basis on both sides in reconcile and
  refresh: staged growth explained by charges never reads as
  drift; unexplained resident growth still does.
- Snapshot exposes `staging_bytes_excluded` and
  `resident_basis_exact` (additive fields; B48 contract fields
  unchanged). Gate C lock order unchanged (budget lock position
  1; staging size reads are catalog reads inside the existing
  measurement transactions — no new lock positions).

**Stale/missing decomposition behaviour (documented, fail-closed):**
a budget row without the marker predates §59 (or was seeded
without a real measurement). Its resident basis is inexact:
`accounted` falls back to the physical total (conservative —
headroom understated, never overstated, so the 400 MiB contract
cannot be breached by the fallback), and the lone path fails
closed with `accounting_stale`. The B55 flow restores liveness:
`refresh_lone_footprint` no longer coalesces on an inexact-basis
snapshot; it re-measures, stamps the marker, and the retry
admits. First post-fix reconcile likewise stamps it. One-time
transition drift: a pre-fix row's first resident-basis drift
absorbs any staged bytes present at its last measurement as
negative (conservative) drift — recorded, bounded by staging
bytes, no threshold edited.

**Absorb-on-reconcile:** committed lone reservations absorb into
resident exactly once — at drain, staged rows leave the staging
relations (staging term falls) while the committed charge is
still outstanding; reconcile moves committed → reconciled and
the drained bytes reappear inside resident via the job
relations. `accounted_after = resident_after + reserved_after`
holds at every reset (test §3).

## 3. Verification (pass, disposable both engines)

New regression tests (all real-commit, serial singleton):

- `test_resident_excludes_staging_no_wedge` — physical 250 MiB
  with 60 MiB staged: snapshot resident 190 MiB,
  `staging_bytes_excluded` 60 MiB; 60k reserve admits and growth
  revalidation to 100k (peak 102,900,000 B) admits. On the
  pre-fix total basis headroom was 90 MiB < peak — the B64 wedge
  reproduced arithmetically and now closed.
- `test_refresh_and_reconcile_exclude_staging_bytes` — real
  staging tables + 6,000 staged rows (~6.7 MiB): legacy
  no-marker row → lone `accounting_stale`; refresh stamps
  marker (`staging_bytes_excluded` > 4 MiB, resident =
  physical − excluded, read back); 25k admits; drain (TRUNCATE)
  + commit + reconcile → staging term falls, committed absorbed
  (`reconciled_reservations ≥ 1`), accounted identity exact.
  Note recorded: plain DELETE leaves dead tuples counted in
  `pg_total_relation_size` until vacuum — physical truth, not a
  defect; the test uses TRUNCATE (drain-complete shape).
- Units: `resident_bytes` marker/legacy/malformed arithmetic;
  lone evaluation fail-closed on inexact basis.

Results: units 27/27; PG16 lone 10/10 (8 prior + 2 new);
PG17 lone+safeguards+admission+reconciliation 29/29; PG16
affected suites (admission, reconciliation, crash, scheduler
gated, quota, D4, deferred boundedness, G4 lifecycle, tombstone
pressure) 64/64. Collection 409 (407 + 2 new DB tests). Ruff +
Mypy clean. One pre-existing test assertion updated
(`test_refresh_lone_footprint_stale_then_admit`: relation_bytes
is no longer `{}` after refresh — it carries exactly
`_op_reservations` + the §59 staging marker, still no faked
decomposition). Test seed helpers in lone/safeguards files now
stamp `_staging_bytes_at_measurement: 0` (seeded cache state
represents a post-§59 measurement).

Skipped: Gate C matrix re-run (no new lock positions; rides
E-R10/Phase 5); B-side vendored copy replacement (B owns; E
canonical now matches B64's fixed semantics — B should re-vendor
or diff at integration); hosted staging sizes not measured.

## 4. B64 measurements recorded as E-R10 inputs (B-measured, disposable)

Consumed into file 25 §6.5 E-R10 spec (named inputs, not new
standalone audits):

- Staging index high-water **bounded**: 1.23 → 2.42 MiB and
  stable (supersedes the unbounded-growth reading of B30's
  +0.851 MiB/10k-cycle observation for freeze math; B30's
  numbers stay on record — B64's bounded result is the later
  measurement under the B37/B55 lifecycle).
- Lone-100k peak physical **111.0 MiB** vs charges 162.42 MiB
  (ratio **1.46**): charges are conservative against physical
  peak on B64's corpus — supports keeping the B37 charge
  formula; E-R10 combined-peak run re-measures on the
  integrated candidate (single peak ≠ universal bound).
- Prefix backfill transient **+445.6 B/job** (B64) vs E's
  435 B/job planning charge (B55): +2.4% — inside the
  maintenance-accounting batching already required; E-R10
  re-measures on real titles and recalibrates the charge if
  the integrated figure differs (no silent change now).

Capacity posture unchanged by this section (54,741 central /
54,547 charge-basis planning estimates, §58 E2 updates to
57,649 / 53,464 sensitivities stand as recorded there).
E-R08 remains open pending integrated E-R10 closure; this
section removes the resident-semantics blocker B64 identified
for that closure. G5 partial; E-R06 armed.

## 5. B integration note

B's vendored `storage_admission.py` should be replaced by
canonical `retention.py` at integration (B64's local fix and
this fix agree on semantics: resident excludes
`ingest_staged_posting` + `ingest_generation`). Snapshot gains
two additive fields (`staging_bytes_excluded`,
`resident_basis_exact`); `evaluate_lone_board` fails closed on
`resident_basis_exact=False` — B's retry-after-refresh flow
already handles `accounting_stale` by calling
`refresh_lone_footprint`, which now also re-measures on
inexact basis. No B48 field changed meaning.
