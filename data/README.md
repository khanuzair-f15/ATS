# data/

Repository data artefacts (Track C, JI-PROMPT-2026-12-08-05).

## Contents

- `skill_dictionary/` — ESCO v1.2.1 + O*NET 31.0 skill dictionary:
  pinned upstream downloads with provenance and licence snapshots,
  wave-1 build artefacts (dictionary v1, ID registry, manifest,
  release notes), curation pilot records, T2 handoffs and credits.
  Dictionary v1 is gate-clean but **not activated**: pending-review
  aliases remain (see `skill_dictionary/build/RELEASE_NOTES_v1.md`).

Large binary artefacts (upstream archives, `dictionary_v1.json`) are
preserved locally and reproducible from the pinned upstream sources via
`scripts/skills/`; snapshot pushes exclude files above the snapshot
size ceiling and record the exclusions in the milestone manifest.
