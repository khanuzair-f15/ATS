# Gate 0 supersession — PASS, pin established (2026-12-08)

Supersession note for `BASELINE_AND_REGISTRY.md` and
`gate0_state.json` (WS-A measurement at 2026-12-07T19:51Z, Gate 0
**partial**, fresh S1 **not measured**, pin **blocked**). Original
artifacts are unchanged; this note records what replaced their
S1/pin verdicts.

## Replacement verdicts

- **Fresh S1 at `e17b5633…`: pass.** Run 47900828363 (#65),
  workflow_dispatch, head `e17b5633cc5d720f7e91a4737274c40c62271520`
  — PG16 job 146914029370 success (11m42s), PG17 job 146914029174
  success (11m50s); DB tests 247/247 twice per leg (988 executions,
  zero skipped/failures/errors), offline 1412 per leg, migration
  head `0024_s7_coverage`, Phase 0 clear. Evidence: run page
  https://github.com/khanuzair-f15/ATS/actions/runs/47900828363;
  Track A final acceptance approved by Uzair 2026-12-08 01:21 IST;
  cross-track register Shared Gate 0 paragraph (PASS).
- **Shared baseline pin: established** at
  `e17b5633cc5d720f7e91a4737274c40c62271520`. Gate 0 overall:
  **pass**. Track F baseline-dependent conclusions may now cite
  the pin; revalidation at the final integrated release candidate
  still applies (amendment 3).
- **Unchanged from WS-A:** preservation pass, operator pass, S1
  blob/guard pass, main untouched pass, Vercel zero-deployment
  pass, Ignored Build Step field value **not measured** (no
  connector read route; behavioral outcome held), direct
  new-vs-local full traversal **not measured**, registry -04
  uniqueness **pass**.

## Cross-track reminders recorded with this supersession

From Track E Gate 0 coordination (2026-12-08 01:37 IST), recorded
in the cross-track register DEP-F-03 + update log:

- Track F (-04) needs no local migration.
- The hosted pack extends for 0025/0026+ only under separate
  hosted-adoption decisions: fresh 0021 backup, clone rehearsal,
  hosted quota accounting incl. WAL/backups (**not measured**).
- Track F monitoring consumes Track E's 0025 size signal
  (R-4: no second ops table).
- Track E Phase 0 anatomy at 0024 is starting (Track E-owned).

Checkpoint §37 is Track A closure; Track F's checkpoint draft is
§38 (see `../05-integration/`).
