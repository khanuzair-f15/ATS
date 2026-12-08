# skills/extraction

## Purpose and responsibilities

Pure skill-extraction engine, extraction-state machine, synthetic V1
labelled set, grouped split, and V1 metric harness for Track C resume
matching (JI-PROMPT-2026-12-08-05, Gate 2 workstream T2). Schema-free
only: no database references, no ingestion wiring, no hosted access,
no frontend, no resume parsing.

## Files contained in this directory

- `__init__.py` — package exports.
- `normalize.py` — normalization spec v1 (NFKC, case-fold keys,
  hyphen/underscore to space, punctuation table preserving `c++`,
  `c#`, `.net`) and the original-case-preserving tokenizer.
- `dictionary.py` — `AliasRecord`/`AliasIndex` in-memory seam between
  dictionary data and the engine; T1's loader integrates here.
- `engine.py` — pure extraction: section segmentation, alias matching
  (token/ngram/context_required/exact_case_sensitive), context rules,
  negation-scope suppression, boilerplate suppression, evidence spans
  with binary required/preferred flag.
- `state.py` — M19 extraction-state machine (retryable vs terminal,
  bounded transient attempts with backoff, dictionary-bump /
  permission / content-change re-eligibility rules).
- `synthetic.py` — synthetic dictionary (W5 ambiguity dispositions)
  and deterministic synthetic posting generator with gold labels.
- `split.py` — W2 grouped 60/40 calibration/held-out split
  (cluster ∪ near-duplicate groups, iterative stratification,
  leakage check, split manifest).
- `harness.py` — V1 metric harness with the accepted enforcement
  definitions (denominators, support/kappa gates, Wilson intervals,
  pass/pass_fragile/fail/not_measured verdicts, exit codes 0/1/2).
- `README.md` — this file.

## Subdirectories and their responsibilities

None.

## How the components work

`extract(text, index)` tokenizes the posting, segments headed
sections (requirements/preferred/responsibilities vs boilerplate),
matches alias records over the index, resolves overlaps (longest
wins; strictly contained different-skill matches survive, e.g.
`C/C++`), suppresses boilerplate-section and stoplist mentions,
suppresses negated mentions (pre/post cues with clause-bounded
scope), applies context rules to ambiguous forms, and emits evidence
with char spans. The state machine is a pure transition function over
an immutable record; the caller persists it at Gate 3+. The harness
runs extraction over a labelled split and computes per-class metrics
against the binding V1 thresholds accepted 2026-12-08.

## Dependencies and interfaces

- Dictionary input: an iterable of `AliasRecord` (skill_id,
  alias_text, match_type, context rule) via `AliasIndex.from_records`,
  or loader mappings via `AliasIndex.from_mappings` (the T1 seam).
- Rule data (negation cues, boilerplate stoplist) defaults live in
  `engine.py` and are replaceable through `EngineConfig` when T1
  handoffs land.
- No third-party dependencies beyond the standard library.

## Configuration

`EngineConfig` (cue/stoplist data, negation windows), harness floors
in `harness.FLOORS` (binding accepted thresholds; never lowered to
fit results), split constants in `split.py` (W2 thresholds 0.80 /
0.90 / 0.70, seed 20261208).

## Usage, development and testing instructions

Run `python -m pytest tests/skills/extraction -m "not db"`, plus
Ruff and Mypy on this package. Synthetic fixtures and V1 reports live
under `tests/skills/fixtures/synthetic_v1/`.

## Known limitations and maintenance information

- All Gate 2 evidence is synthetic (simulated): synthetic held-out
  results are not production V1 evidence. Launch V1 remains
  **not measured** until M23-permitted real captures exist (0 classes
  permitted at Gate 2).
- Synthetic gold kappa is 1.0 by construction; real-corpus kappa is
  not measured.
- Heading/cue vocabularies cover EN/DE/NL for the synthetic set;
  real-corpus coverage is a Gate 2 capture/calibration question.
- The dictionary seam is in-memory only; persistence, provenance
  storage, and ingestion hooks arrive at Gate 3+.

## Change history

- 2026-12-08 — Package created (Gate 2 T2): engine, state machine,
  synthetic set + split, V1 harness; calibration and synthetic
  held-out reports generated under the accepted thresholds.
- 2026-12-08 — C4 (JI-PROMPT-2026-12-08-07): dictionary-v2 emission
  (slash-compound ngrams, tech-neighbour co-occurrence) and engine
  behaviours behind the version flag (surviving-mention tech
  support, negation list continuation, `not only` guard,
  not-required-but-preferred, nearest-cue levels); version mismatch
  fails closed; state hardening (`may_extract`, idempotent refresh,
  `success_event`); harness per-token ambiguity reporting derived
  from the index plus informational requirement-level accuracy.
  Evidence: `plans/track-c-resume-matching/c4-extraction/`.
  V1 behaviour and artefacts unchanged.
