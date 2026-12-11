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
  patch notes, open items. Superseded where INTEGRATION_HANDOFF.md
  differs (three C slots 0042–0044, B head `0035_reconcile_sweep`,
  V3.2 pin).
- `ACCEPTANCE_MATRIX.md` — every Track C acceptance criterion
  (Gates 0–6, D-1…D-8, M13–M26, V1/V6/V8 slots, D-2 ceilings,
  M24 41 IDs) × status × evidence pointer; Gate 5 storage rows are
  PENDING-PERF slots for the coordinator to fill from gate5perf.
- `DEPENDENCY_REGISTER.md` — DEP-C-FIN-01…10 final form (§34.4 +
  gate5-int delta) + activation-phase BLOCKED_APPROVAL items +
  cross-track carry-overs.
- `RECOVERY_INSTRUCTIONS.md` — GitHub-only recovery (branches/SHAs/
  manifests, rebuild-from-preserved-inputs, fresh-checkout steps),
  verified against remote `257bd70b` 2026-12-11; works before and
  after package `cbf5c510` lands.
- `INTEGRATION_HANDOFF.md` — landing sequence (B 0027–0035 → E 0036
  → D 0037 → F 0038–0041 → C 0042/0043/0044), renumber pointer +
  checklist, S1 dispatch (Uzair's step), operator patch contents.
- `FINAL_REPORT_STRUCTURE.md` — final-report skeleton with
  classification rules, ready for the coordinator to fill.
- `PROBLEM_REGISTER_CONSOLIDATED.md` — RM-01…19 + F-series +
  RM-C-3C/G4/G5I/SEC/MERGE/F findings with dispositions and
  sources (folded 2026-12-11).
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
- 2026-12-11: Gate 6 closure package completed (JI-PROMPT-2026-12-10
  parallel completion directive): ACCEPTANCE_MATRIX,
  DEPENDENCY_REGISTER, RECOVERY_INSTRUCTIONS, INTEGRATION_HANDOFF,
  FINAL_REPORT_STRUCTURE added; PROBLEM_REGISTER_CONSOLIDATED folded
  RM-C-3C/G4/G5I/SEC/MERGE + M24/RM-05/F-3B-4 supersessions.
  Package is prep-complete; Gate 6 acceptance pending Gate 5 final
  + integrated candidate.
