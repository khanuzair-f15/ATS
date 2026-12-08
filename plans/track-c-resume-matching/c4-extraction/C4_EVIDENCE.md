# C4 evidence — extraction accuracy & state handling

Assignment C4 (JI-PROMPT-2026-12-08-07 under -05). Synthetic only
(M23: 0 permitted real classes); every accuracy figure below is
**simulated**, never production V1 evidence. Launch V1 remains
**not measured**. Dictionary v1 artefacts unchanged; v1 engine
behaviour is regression-pinned by tests.

## What changed

### Dictionary v2 emission (`dictionary.py`)

- `AliasIndex` carries `dictionary_version`; `from_mappings(...,
  dictionary_version=2)` emits `token`-mode slash compounds
  (`C/C++`, `DATACOM/DB`, `GN&C`) as `ngram` instead of rejecting
  them (Gate 2 integration finding 1). V1 stays strict.
- Context mappings flagged `tech_neighbour` gain
  `any_tech_skill=True` under v2 (integration finding 2).
- The engine fails closed (`ValueError`) when an explicit engine
  dictionary version disagrees with the index version.

### Engine v2 behaviours (`engine.py`, active iff dictionary_version ≥ 2)

| Behaviour | v1 | v2 |
|---|---|---|
| Tech co-occurrence context support | any accepted TOKEN/NGRAM candidate in segment, incl. later-suppressed ones | surviving (non-suppressed) mentions only; never self-support; satisfies `any_tech_skill` rules only |
| Negation list scope | comma clause boundary stops scope | negated list items chain across list separators (`and`/`or`/commas); `but`/sentence breaks stop the chain |
| `not only X but also Y` | bare `not` suppresses X | not a negation |
| `X not required but nice to have` | suppressed | preferred evidence |
| Required/preferred cues | any preferred cue in sentence wins | nearer cue wins; a following cue breaks ties |
| `python` shared form (2 skills) | neighbour token required | v2 handoff adds tech co-occurrence; both skills emit |

First fresh-partition run caught a real v2 defect: co-occurrence
initially satisfied *every* neighbour rule, collapsing ambiguity
precision (go 0.65, r 0.50, overall P 0.9644 vs v1 1.0). Narrowed
to `any_tech_skill` rules only; re-run is clean (below). The
narrowing is recorded in code comments and pinned by tests.

### State machine (`state.py`)

- `CONTENT_CHANGED` with an identical hash is idempotent (returns
  the record unchanged): repeated refresh cannot reset attempts or
  discard a success (M19/M25 convergence).
- `may_extract(...)`: fail-closed caller gate — purge-pending,
  permission-blocked, and terminal records never extract; a success
  under an older dictionary version extracts only after
  `DICTIONARY_BUMPED` moves it to `outdated`.
- `success_event(recognized=...)`: present-but-empty text maps to
  `EXTRACTION_SUCCEEDED_NONE`; `FAILED_PERMANENT` stays reserved
  for caller-side malformed content, missing text stays an
  `unavailable_*` route state.

### Harness (`harness.py`)

- Ambiguity reporting is per token over the union of gold tags and
  ambiguous index keys (context_required / exact_case_sensitive /
  context-carrying records), posting-level over each token's skill
  set (multi-skill tokens such as v2 `python` report once).
  Denominators, support (≥30/token), kappa, Wilson CIs, and
  zero-denominator rules are the accepted enforcement, unchanged.
- Informational (ungated) requirement-level accuracy with confusion
  counts and Wilson CI; never affects verdicts or exit codes.
- Reports record `dictionary_version`; `evaluate` accepts an
  `EngineConfig`.

## Verification (measured)

- Baseline before C4: 57 passed (`tests/skills/extraction` +
  integration). After C4: **96 passed** (51 T2 + 6 integration +
  39 C4), Ruff clean, Mypy strict clean (8 files).
- Original `synthetic_v1` fixtures reproduce under the v1 engine:
  every shared metric identical in value and verdict; the only
  additions are the new watchlist-token metrics (`not_measured`,
  value 1.0), which move the recomputed exit code 0 → 2. That is
  the enforcement working as accepted — under-supported tokens are
  reported, not silently passed. Stored fixture files unchanged.
- Fresh partition (seed 20261209; leakage 0; calibration 763 /
  held-out 532), held-out results, both engines:
  overall P 1.0 / R 1.0, negation suppression 0.9895,
  boilerplate metrics pass, ambiguity go/c/r/java pass,
  requirement-level accuracy 0.9969 (2277/2284; 7
  preferred→required, 0 required→preferred). Watchlist tokens
  (excel/ruby/rust/spring/swift) `not_measured`: 24 gold tags per
  token in the synthetic set, ~10 per split, below the ≥30 floor.
  Exit code 2 (not measured present), no fails, no fragile passes.
- Convergence simulation (M25-shaped): 500 postings, 20/run budget,
  deterministic transient failures, dictionary bump at run 30,
  permission withdrawal/re-grant — converges with all records
  successful under v2, attempts per scope ≤ 5, zero attempts on
  terminal/blocked records, idempotent post-convergence refresh.
- Revocation: v1 index emits a skill that the v2 index (alias
  removed) cannot emit; state flow success → bump → outdated →
  re-extract → `success_none_recognized` verified end to end.

## Known limits (honest)

- Synthetic generator does not produce list-negation, `not only`,
  or `not required but preferred` phrasings; v2 gains there are
  unit-tested, not partition-measured.
- Watchlist per-token verdicts need a generator version with ≥30
  tags/token/split plus a fresh partition; do not tune on this
  held-out set.
- Real-corpus accuracy, kappa, and multilingual parity remain
  **not measured** (M23: 0 permitted classes).
- Dictionary activation remains blocked (alias review); nothing
  here changes that.

## Reproduction

```bash
PYTHONPATH=src python -m pytest tests/skills/extraction \
  tests/skills/test_dictionary_extraction_integration.py -m "not db" -q
PYTHONPATH=src python plans/track-c-resume-matching/c4-extraction/generate_fresh_partition.py
ruff check src/jobindex/skills/extraction tests/skills/extraction
PYTHONPATH=src mypy --strict src/jobindex/skills/extraction
```
