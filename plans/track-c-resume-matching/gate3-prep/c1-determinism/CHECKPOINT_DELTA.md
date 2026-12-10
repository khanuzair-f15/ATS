# Checkpoint delta — C1 determinism fix (for parent to fold in)

Patch-ready lines for `PRESERVATION_CHECKPOINT_2026-12-08.md` (single-writer via parent; this file does not edit the checkpoint).

- C1 follow-up determinism fix COMPLETE locally (2026-12-08): build is hash-seed independent (fixed SHA-256 pseudo-hash subset order in `synthetic_frequencies`; ID-allocation total order with concept-key tiebreaker; Q6 stoplist sorted; `--dict-version` candidate builds; manifest honours `SOURCE_DATE_EPOCH`).
- Canonical v1 = preserved artefact only (`dictionary_v1.json.gz` `5045ede0…` → `dictionary_v1.json` `3b9f3598…`); v1 bytes not reproducible from code (original hash seed unrecorded); no seed hunting.
- Gates measured: (a) two consecutive builds byte-identical PASS; (b) PYTHONHASHSEED 0 vs 98765 vs unset byte-identical PASS; (c) registry 0 remapped / 0 lost / +165 appended (11,952 → 12,117) PASS; (d) Q1–Q6 PASS (Q4 454), loader verifies v2 candidate; (e) regression test `tests/skills/dictionary/test_build_determinism.py` 3 passed, dictionary suite 25 passed.
- v2 candidate: `dictionary_v2.json` SHA-256 `f491ecea44555f888b26e02eab13fbefe233f3df9283da81b30d558d2c40ba03` (6,426 skills / 33,437 aliases), reproducible from preserved inputs, not committed; inclusion-set churn vs v1 (1,902 v1-only / 2,019 v2-only) disclosed — v2 adoption needs curation review, not authorized here.
- Dictionary remains DO NOT ACTIVATE. Canonical `data/skill_dictionary/build/` v1 artefacts untouched. Evidence: `gate3-prep/c1-determinism/DETERMINISM_FIX.md`.
