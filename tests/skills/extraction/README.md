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
- `test_c4_engine_v2.py` — C4 dictionary-v2 behaviours with v1
  regression pins (negation lists, `not only`, not-required-but-
  preferred, nearest-cue levels, surviving-mention tech support,
  empty/missing descriptions, version-mismatch fail-closed).
- `test_c4_dictionary_versions.py` — v1 strict vs v2 slash-compound
  emission, tech-neighbour mapping, alias revocation across
  dictionary versions with state re-extraction.
- `test_c4_state_reeligibility.py` — exhausted transient scopes,
  idempotent refresh, `may_extract` matrix, permission cycles, and
  an M25-shaped convergence simulation.
- `test_c4_harness.py` — index-derived per-token ambiguity
  reporting (incl. multi-skill tokens), informational
  requirement-level accuracy, fresh-partition fixture labels.
- `README.md` — this file.

## Subdirectories and their responsibilities

None. Synthetic fixture data lives in `../fixtures/synthetic_v1/`
(Gate 2) and `../fixtures/synthetic_v2/` (C4 fresh partition).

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
- 2026-12-08 — C4: `test_c4_*.py` suites (39 tests) + synthetic_v2
  fresh-partition fixtures.
