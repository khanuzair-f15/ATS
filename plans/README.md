# plans — Build plan and mutation log

## 1. Purpose and responsibilities
This directory holds the JobIndex construction plan and its mutation log. It records the
authoritative sequencing of work, the invariants that must hold at every step, the
dependency graph between steps, and every approved change to the plan, inventory, or
schema. It is the single place where the project's delivery roadmap and its amendments
live.

## 2. Files contained in this directory
- `jobindex-blueprint.md` — The build plan: 16 steps, dependency graph, per-wave gates,
  risks, invariants, model tiering, and the approval gate.
- `MUTATIONS.md` — Every change to wave sequencing, step scope, dependencies, or an
  accepted decision, recorded with its reason and effect on invariants. Silent
  reordering is a process defect.

## 3. Subdirectories and their responsibilities
None. This directory contains files only.

## 4. How the directory's components work
- `jobindex-blueprint.md` is read in order: §0 preconditions, §1 invariants, §2
  dependency graph, §3 steps (S0–S15), §4 model tiering, §5 risks, §6 plan mutation
  protocol, §7 approval gate.
- `MUTATIONS.md` is append-only. Each entry is dated and numbered (M-001, M-002, …) and
  records: what changed, why, which invariant or acceptance criterion is affected, and
  whether the dependency graph changes.
- Changes to the plan, inventory, or schema require a `MUTATIONS.md` entry (see
  `docs/README.md` §Mutation Protocol).

## 5. Dependencies and interfaces
- Depends on `docs/schema.md`, `docs/adr/`, `docs/platforms.md`, and
  `docs/brief-platforms.txt` for the schema and inventory it references.
- Referenced by `docs/README.md` and `README.md` as part of the read order.
- `scripts/verify_phase0.py` validates that `docs/platforms.md` and
  `docs/brief-platforms.txt` agree row-for-row.

## 6. Relevant configuration
None. No runtime configuration lives here.

## 7. Usage, development and testing instructions
- Read `jobindex-blueprint.md` §1 (invariants) first — these are the rules that make
  the dataset trustworthy.
- Before editing either file, confirm the proposed change does not weaken an invariant
  or lower an acceptance criterion.
- Any edit to `jobindex-blueprint.md`, `MUTATIONS.md`, or the platform inventory must be
  accompanied by a dated `MUTATIONS.md` entry.
- No build step or test runs against this directory directly.

## 8. Known limitations and useful maintenance information
- The plan is documentation; it does not execute. Runtime behavior is governed by the
  backend implementation and migrations, which are out of scope for this contract
  phase.
- Platform class/wave counts are historical snapshots recorded in mutation entries; the
  authoritative inventory is `docs/brief-platforms.txt` (frozen, brief-exact).

## 9. Dated change history
- 2026-11-28: Documented as part of S4-B2 contract corrections (folder documentation
  rule, issue 12). No content change to `jobindex-blueprint.md` or `MUTATIONS.md`
  beyond existing mutation entries M-001 through M-004.
- 2026-11-29: Added `S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md` as the authoritative
  consolidated backend finalization plan. The former Phase 1/2 roadmap is preserved
  as historical evidence and explicitly superseded for future execution.
  Updated cumulative problem register P01–P29 tracking all confirmed and planned
  issues with evidence, root cause, priority, phase, validation, and status.
- 2026-11-29 (S4-D.13): Added Phase 2 deliverables to `S4-D-PERFORMANCE-REPAIR-MASTER-PLAN.md`:
  migration `0008_optimize_liveness_triggers.py`, optimized reconciliation query,
  regression tests for DELETE coverage/batch validation/concurrency safety/affected-job-only
  validation/reconciliation EXPLAIN plan, and added P40 to problem register.
