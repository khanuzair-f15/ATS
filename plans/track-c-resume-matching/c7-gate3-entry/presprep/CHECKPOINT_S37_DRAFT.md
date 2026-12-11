# Checkpoint §37 draft — Gate 6 closure (DRAFT, not folded)

**Status: DRAFT SKELETON (2026-12-11, presprep).** This file is the §37
draft deliverable under the §35–§38 numbering plan. It is **not** folded
into `PRESERVATION_CHECKPOINT_2026-12-08.md` and claims no checkpoint
authority until the coordinator (single writer) folds it after §§35–36.
Placeholders `<…>` are filled from `track-c/final-gate6` outputs at fold
time; no verdict is pre-written here.

## Numbering plan (fold order binding)

| § | Reserved title | Draft owner | Fold |
|---|---|---|---|
| §35 | Candidate prep | `final-candprep` | coordinator, 1st |
| §36 | M24 residuals closure | `final-m24res` | coordinator, 2nd |
| §37 | Gate 6 closure | `final-gate6` (this skeleton) | coordinator, 3rd |
| §38 | Gate 5 perf/storage final + next-batch preservation record | `overnight-gate5perf` + `final-presprep` | coordinator, 4th |

Single-writer rule: only the coordinator edits the checkpoint; tracks
deliver drafts as files. Numbers are reserved at §34's head and never
renumbered (renumbering would invalidate §34 cross-references). Presprep
claims no section number; its readiness record
(`PRESERVATION_READINESS.md`) folds inside §38.

## §37. Gate 6 closure (2026-12-1<…>)

### §37.0 Fold-readiness preamble (presprep, 2026-12-11)

- Next-batch preservation tooling ready and dry-run-verified:
  `presprep/push_delta.py` reproduces the pending cbf5c510 payload set
  exactly (147/147, zero divergence at snapshot `ceb71ff` and HEAD
  `b69a7c1`); scan clean (0/147). Full record:
  `presprep/PRESERVATION_READINESS.md`.
- D-PRES-01: the cbf5c510 package doc's literal `verify_tree` command
  crashes on the manifest schema (`TypeError: unhashable type: 'dict'`);
  the executable form verifies against the generated 149-entry verify
  manifest (simulated 149/149). Payload/approval binding unaffected.
- Pending package cbf5c510 (parent `257bd70b`) untouched by presprep;
  push-runbook ready in `PRESERVATION_READINESS.md` §5.

### §37.1 Gate 6 scope and verdict

- Scope executed: `<final-gate6 scope statement, prompt ID>`.
- Verdict: `<PASS / PARTIAL / BLOCKED per criterion — exact labels,
  never upgraded; each criterion with its evidence path>`.
- Activation state: matching API activation remains DISABLED unless a
  separate Uzair approval states otherwise: `<confirm>`.

### §37.2 Evidence

- `<test suites + counts PG16/PG17, labelled local-disposable;
  regression baseline delta; any contended/failed runs retained with
  root-cause disposition — failures diagnosed, never rerun away>`.
- Integrated/hosted labels: integrated (Step 6) `<state>`; hosted
  `<NOT MEASURED unless measured>`; production ready: `<no unless
  separately approved>`.

### §37.3 Register delta

- `<problem-register entries opened/closed by Gate 6, each with ID and
  prerequisite for anything carried forward>`.
- Dependency register changes vs §34.4 (DEP-C-FIN-01…10): `<delta>`.

### §37.4 Decisions

- For Uzair: `<numbered, with options + consequences>`.
- For coordinator: `<numbered>`.
- Explicitly NOT decided here: dictionary activation, hosted
  migrations, publication/extraction activation, B53 adoption,
  migration renumber execution (§34.2 procedure stands).

### §37.5 Preservation

- This section rides the next consolidated batch (manifest generated
  from the post-fold merged HEAD via `presprep/push_delta.py`; parent =
  landed cbf5c510 SHA). Next manifest SHA-256: `<filled at packaging>`.
