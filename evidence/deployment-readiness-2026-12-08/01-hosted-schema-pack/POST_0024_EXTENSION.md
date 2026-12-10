# Post-0024 extension — generalizing the hosted-schema pack to Tracks B/E/C schemas

**Status: PREPARED, NOT EXECUTED.** This document extends
`HOSTED_SCHEMA_PACK.md` (S0–S5) to hosted application of post-0024
migrations from sibling tracks. It authorizes nothing; every hosted
application still needs its own named approval bound to reviewed
evidence. Prepared under JI-PROMPT-2026-12-08-04 (Track F, Workstream
B); cross-track dependency DEP-F-03 / DEP-C-20.

Status words: pass / fail / partial / estimated / not measured /
blocked. Evidence classes: simulated / parse checked / operator
executed / hosted.

## 1. The reservation protocol (binding, from the cross-track register)

Source: `jobindex-cross-track-dependency-register-2026-12-08.md`,
migration reservation record.

- Revision numbers are allocated **in landing order, never
  pre-claimed**. Before authoring a migration, the owning track
  reserves the next number in the register with: revision, prompt ID,
  track, purpose, `down_revision`, lineage-check result (disposable-DB
  `alembic heads` = exactly the intended single head on the
  application lineage), reserved date, status.
- At creation, the migration renumbers onto the actual head if the
  reservation order changed. **After any renumbering,
  upgrade/downgrade/re-upgrade and definition parity are re-run**
  before the migration is eligible for a hosted pack delta.
- Accidental multiple heads = hard stop. (The retired experimental
  head `0018_task_e_eligibility_flag` is a known permanent second
  head; the application lineage must show exactly one intended head
  besides it. Measured in this pack's simulation:
  `alembic heads` = `0018_task_e_eligibility_flag` +
  `0024_s7_coverage`.)
- The landing-order decision (register recommendation: Track E
  tombstone schema first, then Track C skill schema renumbering onto
  it) is Uzair's, recorded at Gate 0/Gate 1. Until recorded, 0025 is
  unreserved and no post-0024 hosted delta can be finalized — status:
  blocked on that decision, preparation unaffected.

Current expected post-0024 schemas (from the register; numbers
allocated only at reservation):

| Track | Expected schema | Pack-relevant properties |
|---|---|---|
| E (-02) | Tombstone migration (Phase 2): tombstone kinds (`closed_evicted` vs `quota_deferred` distinct from day one), storage accounting tables; P2 is schema-free | New tables → privilege re-proof; tombstone retention (3-year) interacts with backup retention; admission accounting concurrency (S-1) is application logic, not schema, but the pack must verify no admission state is corrupted by restore |
| C (-05) | Skill schema: occurrence `skill_ids int[]` + `dict_version` + extraction state/attempt metadata; job derived arrays + provenance state/epoch/fingerprint; dictionary + upstream mapping tables; partial GIN; two-key approval metadata; **`intarray` extension ordering decision** (Gate 1) | New extension (`intarray`) → dump scope + restore extension step change; new tables/columns → DEP-C-20 privilege re-proof; derived arrays are recomputable — restore verification must distinguish source-of-truth columns from derived ones |
| B (-01) | Conditional: reservation table (domain-keyed rate state) and/or per-posting enrichment attempt markers; Gate-1-decided, pre-claims no number | If a shared reservation table lands, its rows are runtime state: backup/restore must state whether reservation state is restored, reset, or drained before activation (stale reservations after restore could over- or under-throttle) |

Track F itself adds no local migration; its post-0024 duty is the
hosted application pack delta per landed schema (DEP-F-03).

## 2. How S3/S4 generalize (per-migration pack delta)

For each post-0024 migration (or reserved batch landing together),
the pack delta reuses S0–S5 with these substitutions and additions:

1. **S0 baseline moves.** The preflight baseline becomes the
   post-previous-migration hosted state: new expected revision,
   counts, MD5s, sequences captured at the previous S4 and recorded
   in the run record. The contract is versioned
   (`hosted-schema-contract-v2-…`): expected values are updated in
   one place, never restated per script. MD5 formulas are extended
   only by adding fingerprints for new identity-bearing tables
   (e.g. dictionary version rows, tombstone identity), never by
   changing an existing formula silently — a formula change
   invalidates comparison and requires a recorded supersession.
2. **S1 backup scope re-derived.** The dump scope names every
   extension the schema depends on explicitly. When Track C's
   `intarray` decision lands, `--extension=intarray` joins
   `pg_trgm`/`unaccent` in the dump command and the S2 extension
   inventory step creates/verifies it in the disposable target
   (the `pgcrypto` lesson from the 0021 simulation: anything not
   named in dump scope must be created explicitly at restore and
   recorded). Extension ordering: if `intarray` must exist before
   a migration creates `int[]` indexes/operators, the migration
   itself carries `CREATE EXTENSION IF NOT EXISTS intarray` in
   lineage order (decided at Track C Gate 1, recorded in the
   reservation row); the pack verifies the extension is present
   post-migration and present in the dump listing.
3. **S2 drill unchanged in shape,** with the contract's new
   assertions. Restore target major version stays 17 (hosted
   major). Timed RTO is re-measured per delta; earlier timings are
   superseded, not averaged.
4. **S3 explicit target per delta.** `alembic upgrade <reserved
   revision>` — never `head`. Preconditions add: reservation row
   complete (lineage check recorded), renumbering re-verification
   evidence attached if the number changed (upgrade/downgrade/
   re-upgrade + definition parity on disposable PG16+17), and the
   owning track's disposable test evidence at the final number.
5. **S4 privilege re-proof per new object (DEP-C-20).** Every new
   table, column set, sequence, function and extension object gets
   the full matrix treatment before the delta can pass:
   - catalog-level ACL inspection (aclexplode) for tables, columns,
     sequences, functions and schema — effective privileges via
     `has_*_privilege` (includes PUBLIC and inherited), never a
     summary view alone;
   - Data API roles (anon/authenticated/service_role) and PUBLIC at
     zero on every new object; creation-role default-privileges
     scope re-proven (a new table created by `postgres` inherits
     the revoked defaults only if the G5b default-privilege
     revocations still hold — verify, do not assume);
   - RLS enabled on every new application table; policies only
     where the access model requires them (deny-by-default: no
     policy = no Data API access; reader policies added only with
     column grants in the same delta);
   - 42501 negatives asserted specifically for each new restricted
     object (search_reader/search_limiter/anon/authenticated),
     with positive controls for every newly granted read path;
   - skill tables (Track C): dictionary and mapping tables are
     operator-private unless the two-key approval design grants a
     named read path; derived skill arrays on job/occurrence follow
     the existing column-grant discipline (new columns are **not**
     readable by search_reader until explicitly granted in the
     delta — column grants do not auto-extend);
   - tombstone tables (Track E): no reader/limiter access;
     tombstone rows must never become publication-visible (deny-by-
     default check extended: tombstoned jobs absent from search
     eligibility counts);
   - reservation table (Track B, if landed): limiter-role access
     scoped to the reservation table only, mirroring the bucket
     pattern; reader denied (42501).
6. **S5 rollback per delta.** Restore route unchanged (pre-delta
   backup). Downgrade assessment per migration: a downgrade is
   pack-eligible only where the owning track proved
   upgrade/downgrade/re-upgrade on disposable PG16+17 **and** the
   downgrade destroys no irreplaceable rows. Data-bearing
   migrations (tombstones with retention evidence, skill
   provenance epochs, approval metadata) default to
   restore-only rollback; the delta records which migrations are
   downgrade-forbidden once rows exist, exactly as 0022 is.

## 3. Per-migration pack delta checklist (template)

Copy per reserved migration; every row needs evidence or an explicit
not measured / blocked label before the hosted approval is requested.

| # | Item | Evidence |
|---|---|---|
| 1 | Reservation row complete (number, prompt, track, purpose, down_revision, lineage check, date) | register row |
| 2 | Renumbering re-verification if number changed (upgrade/downgrade/re-upgrade + definition parity, PG16+17 disposable) | owning track test output |
| 3 | Migration reviewed: objects created/altered listed; extension ordering stated; data-loss on downgrade stated | migration file + review note |
| 4 | Contract delta: new expected revision/counts/MD5 additions/sequences; privilege assertions for every new object; 42501 negatives + positive controls added | contract v-next diff |
| 5 | Simulation delta: pack stages re-run on disposable PG16 (and PG17 where binaries exist) against the new lineage, deliberate failures F1–F3 still stop | simulation results.json |
| 6 | Dump scope updated (extensions named); S2 extension inventory updated | pack delta |
| 7 | Storage impact stated against the 400 MiB budget with Track E coordination (bytes/job basis named; no independent threshold changes) | capacity note |
| 8 | Runtime-state restore semantics stated (reservation rows, derived arrays, tombstone state: restored / reset / recomputed) | delta note |
| 9 | Rollback route per migration (restore-only vs downgrade-eligible, with row-existence condition) | delta note |
| 10 | Hosted approval wording drafted, bound to backup hash + pin + reservation row | section 8 pattern |

## 4. Sequencing constraints the pack must respect

- **Landing order is Uzair's decision** (register DEP-C-14). The
  pack does not finalize a delta for a migration whose reservation
  order is undecided; preparation (contract drafting, simulation
  scaffolding) may proceed against the owning track's disposable
  lineage and is revalidated at reservation.
- **Ingestion-surface sequencing** (DEP-C-09 / DEP-B-01/02): Track
  B's persistence change set, Track E's tombstone lookup and Track
  C's skill hook land as sequenced ingestion change sets; hosted
  application order follows the recorded landing order, and S4
  verification for a later delta assumes the earlier delta's S4
  passed hosted — deltas are never stacked unverified.
- **Revalidation against the final release candidate** (amendment
  3): when sibling integration produces the approved final release
  candidate, the whole S0–S4 sequence is revalidated against that
  exact candidate (fresh simulation run at the candidate lineage)
  before any hosted step. A pack verified against an earlier pin
  does not transfer silently.
- **Storage gate coordination** (amendment 7): no delta that
  enables extraction-relevant schema is hosted-applied as an
  activation shortcut; extraction activation remains gated on
  Track E's approved capacity policy and Track B's limiter
  disposition, owned by Workstream D's activation checklist.

## 5. What remains not measured / blocked

- Landing-order decision (DEP-C-14): blocked on Uzair's Gate 0/1
  record; 0025 unreserved at preparation time.
- Track B reservation/enrichment schema existence: not measured
  (Gate-1-decided; may not exist).
- Track C `intarray` ordering decision: not measured (Gate 1).
- PG17 disposable restore for any delta: not measured until the
  operator drill (simulation binaries are PG16).
- Every hosted application of a post-0024 migration: not measured,
  each needs its own named approval.

Skipped (ponytail): no speculative contract v2 written now — the
delta checklist generates it per landed schema, so the contract
never describes tables that do not exist. Not checked: sibling
tracks' in-flight migration drafts (owned by Tracks B/C/E; this
document consumes their reservation rows when recorded). Risk: if
a sibling track authors a migration before reserving its number,
the lineage check in checklist item 1 catches it, but the
renumbering re-verification cost lands on that track's gate —
the protocol exists to make that cost visible early, not to
absorb it silently here.
