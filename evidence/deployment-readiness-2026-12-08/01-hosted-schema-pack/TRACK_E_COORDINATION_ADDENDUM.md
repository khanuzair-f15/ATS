# Track E coordination addendum — hosted pack (2026-12-08)

Addendum to `POST_0024_EXTENSION.md` and `HOSTED_SCHEMA_PACK.md`,
from Track E Gate 0 coordination (2026-12-08 01:37 IST) and the
cross-track register's S7 incorporation. Where this addendum and
the extension differ, this addendum governs; the extension's
preparation-time statements are preserved as history.

## Supersessions

- **0025 is reserved-by-decision** (Uzair, 2026-12-08 01:09 IST):
  Track E storage schema lands first, `down_revision =
  "0024_s7_coverage"`, 5 tables + 3 `fetch_run` counters. The
  extension's "0025 unreserved at preparation time" and
  "landing-order undecided (DEP-C-14)" statements are superseded:
  landing order is decided (-02 first, then Track C skill schema
  renumbering onto the actual head; Track B takes a number only
  if Gate 1B selects a schema-bearing mechanism; each Track D
  wave reserves one coverage data migration at wave start).
- **Lineage verification is explicit-revision, never bare
  `alembic upgrade head`:** the raw graph retains two terminals
  (`0024_s7_coverage` and retired `0018_task_e_eligibility_flag`,
  both from 0017; Gate 0 verification Q5 pass as accepted
  lineage). The pack asserts the applied revision set is exactly
  the intended head on disposable PG16 and PG17. The WS-B
  simulation measured the same two-head graph.

## Hosted-adoption requirements for 0025/0026+ (binding)

The extension applies to each post-0024 migration **only under
its own hosted-adoption decision**, which requires all of:

1. **Fresh pre-migration backup** of the then-current hosted
   revision (pack stage S1 pattern), retained permanently until
   its successor migration is verified.
2. **Clone rehearsal** of the exact migration set on disposable
   PostgreSQL (upgrade → contract verification → downgrade →
   re-upgrade + definition parity after any renumbering) before
   hosted application. WS-B's simulation is the rehearsal shape;
   a simulation pass is never hosted acceptance.
3. **Hosted quota accounting** — **not measured** today. The
   adoption decision needs, measured at decision time:
   database size vs the 400 MiB internal budget and vs the
   Supabase plan quota, WAL volume attributable to the migration
   + backfill, managed-backup storage consumption, and the
   migration's estimated size delta (Track E Phase 0 anatomy at
   0024 supplies the per-table basis). Measurement route:
   Supabase Reports (database size, largest tables) + operator
   SELECT pack (`pg_database_size`, `pg_total_relation_size`
   per affected table, `pg_stat_archiver`/WAL settings read) —
   operator-run, read-only, recorded in the adoption evidence.
   Until measured, no hosted size claim is made.

## Monitoring interface (R-4)

Track F monitoring **consumes Track E's 0025 size signal**; no
second ops table is created by Track F. The pack's
post-verification stage (S4) hands off: database-size reading,
per-table sizes for new tables, and the size-signal location
Track E defines in 0025 — Track F's monitoring minimum (WS-E
promotion sheet) reads that signal for the 320/380 MiB alert
thresholds, whose values remain Track E-owned.

## Track F migration posture

Track F (-04) needs **no local migration**. Its hosted work is
application packs only (0022–0024 pack + this extension),
executed solely under subsequent named approvals.
