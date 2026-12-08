# c1-determinism

## Purpose and responsibilities

Evidence for the C1 dictionary-build determinism fix (2026-12-08): the v1 build was hash-seed dependent; the build is now hash-seed independent and produces a v2 candidate from the preserved inputs. Canonical v1 remains the preserved artefact (see `data/skill_dictionary/preserved/`).

## Files contained in this directory

- `DETERMINISM_FIX.md` — root cause, fix, gate results (a)–(e), v2-candidate hashes.
- `CHECKPOINT_DELTA.md` — patch-ready delta for the parent coordinator to fold into `PRESERVATION_CHECKPOINT_2026-12-08.md` (single-writer).

## Subdirectories and their responsibilities

None.

## How the components work

The fix lives in `scripts/skills/build_dictionary.py`; the regression test is `tests/skills/dictionary/test_build_determinism.py`. Gate builds ran in isolated copies of the tree starting from the v1 ID registry; no canonical artefact in `data/skill_dictionary/build/` was overwritten.

## Dependencies and interfaces

Preserved inputs: `data/skill_dictionary/preserved/` (ESCO harvests, dictionary v1), O*NET `db_31_0_text.zip`. Dictionary remains DO NOT ACTIVATE.

## Configuration

`PYTHONHASHSEED` pinning is belt-and-braces only. `SOURCE_DATE_EPOCH` makes the manifest byte-identical.

## Usage, development and testing instructions

Rebuild the v2 candidate with `SOURCE_DATE_EPOCH=1765152000 python scripts/skills/build_dictionary.py --dict-version 2`; regression test: `python -m pytest tests/skills/dictionary/test_build_determinism.py`.

## Known limitations and maintenance information

The v2-candidate wave-1 inclusion set differs from v1's (synthetic-frequency threshold on a fixed pseudo-hash order vs the original unrecorded hash seed): 1,902 v1 skills absent, 2,019 v2-only skills. IDs are stable (0 remapped/lost, +165 appended). Cross-domain inclusion remains a synthetic-corpus basis (M23) and needs curation review before any v2 adoption.

## Change history

- 2026-12-08 — Created for the C1 determinism fix (JI-PROMPT-2026-12-08-05/-07).
