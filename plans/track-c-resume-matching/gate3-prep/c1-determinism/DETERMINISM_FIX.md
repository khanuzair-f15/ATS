# C1 dictionary build determinism fix — evidence (2026-12-08)

JI-PROMPT-2026-12-08-05/-07, C1 follow-up. Branch `track-c/depc33-recheck`, local only, no push. Dictionary remains **DO NOT ACTIVATE**. Mandatory skills @ponytail, @karpathy-guidelines invoked (read); @supabase/@supabase_postgres_best_practices not applicable (no DB work).

## Canonical v1 statement

Canonical v1 is the preserved artefact, not a rebuild: `data/skill_dictionary/preserved/dictionary_v1.json.gz.b64` → `dictionary_v1.json.gz` SHA-256 `5045ede0d6da396c7c7f8032e0c6edea62b9e19bc267f39681ed88b7cdec509f` → `dictionary_v1.json` SHA-256 `3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`. No seed hunting was attempted. Fixed-code builds produce a **v2 candidate**, labelled as such (`dict_version: 2`, `dictionary_v2.json`).

## Root cause

`synthetic_frequencies` selected posting skills via `list(set(draws))[:size]` — CPython set iteration order, which varies with `PYTHONHASHSEED`. The synthetic df fed the cross-domain wave-1 inclusion threshold (df ≥ 5), so the inclusion set (and therefore the artefact bytes) varied run to run. Secondary robustness gaps: ID-allocation sort had no final tiebreaker (relied on dict insertion stability), and Q6 stoplist appends followed dict order.

Measured distribution note: the original hash-order subset systematically favoured the same keys across postings (fixed bucket order), concentrating df. A per-posting shuffle measurably changed the inclusion set (4,659 skills vs v1 6,309); draw-order dedupe gave 4,863. The fix therefore uses a **fixed pseudo-hash order** (SHA-256 of `SEED:key`) — the deterministic analogue of the original selection, preserving the df distribution (6,426 skills).

## Fix (scripts/skills/build_dictionary.py)

1. `synthetic_frequencies`: subset selection sorted by fixed SHA-256 pseudo-hash order; keys already sorted before sampling.
2. `order_concept_keys` / `allocate_ids` extracted: total order (source group, normalized label, concept key tiebreaker); append-only allocation unchanged in semantics.
3. Q6 loop iterates forms in sorted order; stoplist sorted by form.
4. `--dict-version` argument (default 1) so candidate builds write `dictionary_v2.json` without touching canonical v1 files; new registry allocations record `allocated_in: 2`.
5. Manifest: `built_utc` honours `SOURCE_DATE_EPOCH`; elapsed seconds moved to stdout only (was the only other nondeterministic output field).

Audit of remaining set/dict-order dependence: all other set uses are membership/length only or sorted before output (`alt_labels`, `schemes`, merges, `deferred_onet`, `ict_branch_concept_uris`); JSON dumps use `sort_keys=True`; skills/aliases/registry entries sorted by unique keys; mappings appended in sorted loops.

## Gate results (measured)

Gate builds ran in four isolated tree copies, each starting from the v1 registry (`dabc0546…`), ESCO inputs decoded from the preserved `.b64` wrappers (skills `6f9d18df…`, concepts `cae8ccb6…`), O*NET zip `6883548a…` with `Software Skills.txt` verified byte-equal to the zip member, `SOURCE_DATE_EPOCH=1765152000`, `--dict-version 2`.

- **(a) Two consecutive builds byte-identical: PASS** — dictionary, registry, manifest, all four handoffs and deferred list identical (a1 == a2).
- **(b) Two different PYTHONHASHSEED values byte-identical: PASS** — PYTHONHASHSEED=0 == 98765 == unset (a1 == b1 == b2).
- **(c) ID registry stability: PASS** — vs v1 registry `dabc05461676b589e5b17bcb6d7aa774d0c972a4392c6eca6b1098536e6f8d8e`: **0 remapped, 0 lost, +165 appended** (11,952 → 12,117 entries). New registry SHA-256 `a0006450abdad327032cc8e70bc3cc1274f9baef7aa079205066ce71c235e36f` (candidate only; canonical registry file untouched).
- **(d) Q1–Q6 build gates: PASS** — Q1 0, Q2 0, Q3 0, Q4 454, Q5 0, Q6 0; build exit 0; loader verifies and loads the v2 candidate (6,426 skills, 33,437 aliases). Activation verdict remains DO NOT ACTIVATE (33,222 pending-review aliases).
- **(e) Determinism regression test: PASS** — `tests/skills/dictionary/test_build_determinism.py` (3 tests: subprocess PYTHONHASHSEED 0/42/12345 byte-equality on a reduced fixture, insertion-order independence, repeatability). Full dictionary suite: 25 passed. Ruff clean on changed files. (Mypy strict scope is `src/` per project config; the build script's pre-existing style errors are out of scope.)

## v2 candidate (new canonical candidate hash)

- `dictionary_v2.json` SHA-256 **`f491ecea44555f888b26e02eab13fbefe233f3df9283da81b30d558d2c40ba03`** (6,426 skills, 33,437 aliases; v1: 6,309 / 32,576).
- `build_manifest.json` SHA-256 `27c869c2e2fbe2884c77a5b0cc21647613b819a99b491fef51535e1c024e0009` (at SOURCE_DATE_EPOCH=1765152000).
- Skill-set churn vs v1: 1,902 v1-only skills, 2,019 v2-only skills — the deterministic pseudo-hash order favours a different subset than the original unrecorded hash seed. IDs for absent v1 skills remain reserved in the registry. Cross-domain inclusion is still a synthetic-corpus basis (M23: no permitted real captures); v2 adoption needs curation review of the inclusion set and is not authorized by this fix.
- The v2-candidate artefact itself is reproducible from the preserved inputs with the fixed code and is not committed (21 MB class artefact, same treatment as v1 in milestone 2); hashes above pin it.

## Not checked / skipped

- No PG16/PG17 work (no DB surface touched). Hosted behaviour not measured (by design).
- The synthetic-frequency inclusion criterion itself (df ≥ 5) was not redesigned — out of scope; flagged above for curation review before v2 adoption.
