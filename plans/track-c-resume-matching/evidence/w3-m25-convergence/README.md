# W3 — M25 Realistic Convergence Model (Track C, JI-PROMPT-2026-12-08-05)

Analytical/simulation workstream for Gate 1 inputs: a discrete-run convergence
simulator plus analytical bounds for skill-extraction coverage on detail boards
(Breezy HR / SmartRecruiters shape), under M25's requirement that convergence be
proven under stated capacity and arrival-rate assumptions — never as an
unconditional 25-run claim.

## Contents

- `RESULTS.md` — bound statements in M25 form, scenario results, analytical
  derivation and simulation comparison, stability/starvation/fairness findings,
  best-case vs production-shaped comparison, wall-clock translation in Track B
  M22 vocabulary, and the Gate 5 production-shaped test specification (C1–C20)
  with derived pass bounds and instrumentation requirements.
- `model.py` — self-authored simulator (Python stdlib only, seeded). No repo
  code executed, no live requests. Run `python3 model.py` to regenerate
  `results.json` and `tables.md` deterministically; the best-case self-check
  must print `PASS` (T100 = 25).
- `results.json` — machine-readable scenario aggregates, analytical
  cross-checks and the sensitivity grid.
- `tables.md` — generated tables (reproduced verbatim in the RESULTS appendix).
- `MANIFEST.sha256` — SHA-256 of the files above.

## Evidence labels

All outputs are **simulation / estimated** under assumptions recorded in
RESULTS.md, except inputs labelled **measured** (extraction 4.81 ms/job,
disposable evidence) or **confirmed** (prompt text: D-5 20/run maximum, 9/11
listing-description platforms, 15 s task budget). Hosted behaviour is **not
measured**. The 25-run/500 figure is a controlled best-case benchmark
(M19/M25), reproduced as a simulator self-check only.

## Key results (simulation/estimated)

- Best case reproduced exactly: 25 runs / 500 postings at 20 skill slots.
- Production shapes: 36–70 runs to initial-cohort coverage; 94–229 runs to an
  empty backlog; non-convergence at λ ≥ S_skill(1−f) with capacity named.
- Oldest-first + stored-state eligibility is load-bearing: it shields the
  initial cohort under arrival overload and makes starvation bounds finite;
  stored-state-blind listing order never converges (480/500 unattempted).
- Coordinated joint pay+skill fetching removes initial-drain competition;
  pay freshness expiry then taxes steady state at N/H slots/run.
- Round-robin quota sharing is the only tested cross-source policy with a
  per-board guarantee under arrival skew; strict priority starves.

<!-- workstream-f-readme-audit 2026-12-10 -->

## Directory record (Workstream F README audit, 2026-12-10)

### Purpose and responsibilities

Records for `plans/track-c-resume-matching/evidence/w3-m25-convergence`: W3 — M25 Realistic Convergence Model (Track C, JI-PROMPT-2026-12-08-05).

### Files contained in this directory

- `MANIFEST.sha256`
- `README.md`
- `RESULTS.md`
- `model.py`
- `results.json`
- `tables.md`

### Subdirectories and their responsibilities

- (none)

### Interfaces

Documents and evidence consumed by the Track C coordinator and Gate 6 integration; no runtime interface.

### Configuration

No configuration; contents are records. Reproduction commands, where applicable, are in the individual reports/scripts.

### Operation

Read-only records. Scripts in this tree, where present, run only against disposable local databases (loopback).

### Testing

Evidence is verified by re-running the recorded harness/script against a disposable database and comparing the recorded result files; see the folder's reports.

### Dependencies

Depends on the Track C code at the recorded commit and, for measurement folders, disposable PostgreSQL 16/17 clusters.

### Known limitations

- Contents reflect the Track C baseline at commit `69585f4`
  (2026-12-10); sibling workstream changes land through Gate 6
  integration and are not reflected here until merged.
- Hosted/production behaviour is not measured by anything in this
  directory; all database evidence is local/disposable.

### Change history

- 2026-12-10: directory record added by Track C Workstream F README
  audit (baseline `69585f4`); pre-existing content above is
  unchanged.
