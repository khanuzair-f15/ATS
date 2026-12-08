# Preserved dictionary v1 artefacts (C1 artifact preservation)

**Why:** fresh-checkout reproduction (2026-12-08, C1) did not reproduce
`dictionary_v1.json` byte-exactly from re-downloaded pinned upstreams:
the live ESCO API serves drifted content under the v1.2.1 label
(identical record counts and raw byte counts, different raw SHA-256).
IDs were stable (11,952/11,952 unchanged, append-only), but dictionary
content is not byte-reproducible from the live API. These artefacts
preserve the original build inputs and output so GitHub alone can
reproduce dictionary v1 exactly. Approved by Uzair 2026-12-08
(consolidated decisions, Decision 5 / C1).

**Route:** the GitHub snapshot push route (`push-files`) accepts UTF-8
content only and rejects binary files, so each artefact is stored as a
base64 text wrapper (`.b64`, wrapped at 76 columns). Decode with
`base64 -d <file>.b64 > <file>` and verify against `SHA256SUMS.txt`
before use. Blob equality on the `.b64` text plus decode-and-hash
verification proves the preserved bytes.

## Artefacts

| Wrapper | Decoded artefact | Bytes | SHA-256 (decoded) |
|---|---|---:|---|
| `dictionary_v1.json.gz.b64` | `dictionary_v1.json.gz` (`gzip -n` of the recorded build) | 1,301,254 | `5045ede0d6da396c7c7f8032e0c6edea62b9e19bc267f39681ed88b7cdec509f` |
| `esco_skills_v1.2.1.jsonl.gz.b64` | `esco_skills_v1.2.1.jsonl.gz` (original ESCO harvest) | 1,588,303 | `6f9d18df77bc0c94ec6dbebf9acddb5e8e17c809d94c31df25576bc692a79418` |
| `esco_concepts_v1.2.1.jsonl.gz.b64` | `esco_concepts_v1.2.1.jsonl.gz` (original ESCO harvest) | 1,015,909 | `cae8ccb6dadde15daab105cf0a6998d76e980d16366f02ee272a71b315141ed7` |

`dictionary_v1.json.gz` decompresses to `dictionary_v1.json`
(21,661,302 bytes) with SHA-256
`3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`.

## O*NET omission (recorded)

The O*NET 31.0 archive `db_31_0_text.zip` (13,183,034 bytes, SHA-256
`6883548adf5fde64cf6f801b35d15519c9225f2732c3cab0e281c652d16b23a9`) is
**not** preserved here: its re-download from
`https://www.onetcenter.org/dl_files/database/db_31_0_text.zip` was
verified byte-exact on 2026-12-08 (C1 reproduction), and the build
consumes only `Software Skills.txt` extracted from it. If a future
re-download's SHA-256 differs from the hash above, stop and report —
do not rebuild against unverified inputs.

## Provenance

- ESCO v1.2.1 harvests: original 2026-12-07/08 API harvest preserved
  under `data/skill_dictionary/upstream/esco/`; provenance record in
  `data/skill_dictionary/upstream/provenance/ESCO_PROVENANCE.md`.
  ESCO content is © European Union, CC BY 4.0 (transversal CC BY-SA
  subset excluded from the dictionary build; no ISCO-08 codes/titles
  carried). See `data/skill_dictionary/credits/CREDITS.md`.
- O*NET 31.0: `data/skill_dictionary/upstream/provenance/ONET_PROVENANCE.md`
  (CC BY 4.0, modified-use attribution applies).
- Dictionary build: Gate 2 T1, `scripts/skills/build_dictionary.py`
  (deterministic, seed 20261208, stdlib only).
- ID registry: `data/skill_dictionary/build/id_registry.json`,
  SHA-256 `dabc05461676b589e5b17bcb6d7aa774d0c972a4392c6eca6b1098536e6f8d8e`
  (already preserved in milestone 2). IDs are immutable and
  append-only; a rebuild must not remap any of the 11,952 issued IDs.

## Rebuild verification (exact reproduction)

From a fresh checkout of this branch:

```sh
cd data/skill_dictionary/preserved
base64 -d esco_skills_v1.2.1.jsonl.gz.b64    > ../upstream/esco/esco_skills_v1.2.1.jsonl.gz
base64 -d esco_concepts_v1.2.1.jsonl.gz.b64  > ../upstream/esco/esco_concepts_v1.2.1.jsonl.gz
sha256sum -c SHA256SUMS.txt   # run from preserved/ before moving files, or verify hashes manually
# O*NET: download db_31_0_text.zip, verify SHA-256 6883548a… above,
# extract "Software Skills.txt" to ../upstream/onet/
python3 scripts/skills/build_dictionary.py
sha256sum data/skill_dictionary/build/dictionary_v1.json
# must equal 3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e
```

The build reads the existing `id_registry.json` append-only; after a
correct rebuild the registry must be unchanged (no new IDs, no
remapping) because the inputs are the originals. Any output-hash or
registry difference is a stop-and-report preservation failure — never
substitute a drifted rebuild for the original dictionary.

Dictionary v1 remains **DO NOT ACTIVATE** (alias review outstanding);
preservation changes nothing about activation state.
