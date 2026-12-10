# gate6-prep — Track C Gate 6 handoff + regression baseline

## Purpose and responsibilities

Workstream F (2026-12-10) deliverables for the Gate 6 integration
landing: the 69585f4 regression baseline, the landing/renumber/CI
handoff packet, the consolidated problem register, the checkpoint
§31 (draft §30), and the re-runnable verification harnesses (migration
lifecycle, schema parity) the coordinator executes on the merged
tree.

## Files contained in this directory

- `FINAL_REGRESSION_BASELINE.md` — exact counts and triage for the
  offline suite, DB suites, ruff/mypy, schema parity, migration
  lifecycle, secret scan, README audit, fresh-checkout reproduction.
- `GATE6_HANDOFF_PREP.md` — landing sequence, R-a/R-b renumber
  procedure, S1 dispatch instructions (Uzair manual), operator
  patch notes, open items.
- `PROBLEM_REGISTER_CONSOLIDATED.md` — RM-01…19 + F-series findings
  with dispositions and sources.
- `CHECKPOINT_S30_DRAFT.md` — authoring draft for checkpoint §31 (folded at the overnight merge) for coordinator
  insertion.
- `run_lifecycle.py` — assembled-tree migration lifecycle harness
  (explicit-revision upgrade, downgrade R-b/R-a, re-upgrade,
  data-preservation probe; 0018 never applied).
- `run_schema_parity.py` — ORM-vs-catalog definition-level parity
  for the 0033/0034 surface.
- `lifecycle_results_pg16.json`, `lifecycle_results_pg17.json`,
  `schema_parity_results.json` — recorded results at 69585f4.

## Subdirectories and their responsibilities

- (none)

## Interfaces

Documents for the master coordinator and Uzair; scripts run
against disposable local PostgreSQL clusters only (loopback,
explicit ports/DBs). No runtime interface.

## Configuration

Scripts take `--engine` / `--port` / `--db` arguments; sibling
migration sources are read (copies only) from `repo-ji02-storage`,
`worktrees/track-b-gate5`, and `wt-f06-wse` under
`~/workspace/jobindex-q22`. Test commands require the proxy
neutralization recorded in FINAL_REGRESSION_BASELINE.md.

## Operation

Read-only records plus disposable-DB harnesses. Nothing here runs
against hosted infrastructure; S1 dispatch remains Uzair's manual
step.

## Testing

The harnesses are the tests: `run_lifecycle.py --engine both`
(15 checks/engine), `run_schema_parity.py` (0-diff verdict), and
the pytest commands recorded in the baseline.

## Dependencies

Track C code at 69585f4; sibling E/B/F migration trees at the
HEADs recorded in the baseline; disposable PG16.16/PG17.12.

## Known limitations

- Baseline is at 69585f4 before sibling workstream landings; the
  coordinator re-runs everything on the merged tree.
- Hosted behaviour not measured; timing tests are load-sensitive
  on this host.

## Change history

- 2026-12-10: created by Track C Workstream F (baseline 69585f4).
