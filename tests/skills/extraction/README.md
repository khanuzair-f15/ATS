# tests/skills/extraction

## Purpose and responsibilities

Offline tests for the Gate 2 T2 extraction package
(`src/jobindex/skills/extraction/`): normalization/tokenization,
engine behaviour (context rules, negation scope, boilerplate
suppression), every extraction-state transition and re-eligibility
rule, and harness enforcement (denominators, zero-denominator,
Wilson intervals, verdicts, split leakage, determinism).

## Files contained in this directory

- `test_extraction_normalize.py` — symbol tokens (`c++`/`c#`/`.net`), case
  handling, separators, NFKC, version tokens/variants.
- `test_engine.py` — matching, ambiguity dispositions (go/c/r/java +
  watchlist), negation pre/post cues and clause boundaries,
  boilerplate suppression, preferred flag, evidence spans,
  multilingual headings/negation.
- `test_state.py` — all state transitions, backoff/bounds,
  dictionary-bump, permission grant/withdrawal/purge, content
  change, terminal-state no-retry assertions, skip rule.
- `test_harness.py` — Wilson values, zero-denominator/support/kappa
  gates, pass_fragile/fail verdicts, synthetic-set shape,
  generation determinism, split leakage, fixture report labels,
  byte-identical outputs.
- `README.md` — this file.

## Subdirectories and their responsibilities

None. Synthetic fixture data lives in `../fixtures/synthetic_v1/`.

## How the components work

Tests import the pure package directly; no database, network, or
hosted access. Fixture tests read the committed synthetic artefacts
(split manifest, V1 reports) and assert their recorded leakage and
verdict labels.

## Dependencies and interfaces

`jobindex.skills.extraction` package; pytest. No `db`-marked tests.

## Configuration

None.

## Usage, development and testing instructions

Run `python -m pytest tests/skills/extraction -m "not db"`.

## Known limitations and maintenance information

- The full 1,295-posting split takes ~30 s to recompute; the leakage
  test therefore recomputes a 400-posting subset and separately
  asserts the committed full manifest's recorded leakage result.
- All fixture evidence is synthetic (simulated), never production
  V1 evidence.

## Change history

- 2026-12-08 — Created with Gate 2 T2 (engine, state machine,
  synthetic set, harness).
