# Artifact preservation package — dictionary v1 (prepared, NOT pushed)

**Why:** fresh-checkout reproduction (2026-12-08, C1) did **not**
reproduce `dictionary_v1.json` byte-exactly from re-downloaded pinned
upstreams. Recorded output SHA-256
`3b9f3598b26131d1867cc2ff2f173c69904670f088a8e206e3c7f94af9dc984e`;
regenerated output `5cd5e5198dfa367b364dcd0130a1435fb3d5e035158f6284332fcf8ae6203008`.
The dictionary therefore cannot rely on re-download reproducibility
alone; the built artefacts themselves need preservation. This package
is prepared for Uzair's separate approval — **nothing here is pushed**.

## Reproduction evidence (measured, disposable /tmp fresh checkout)

- Fresh tree = milestone-2 snapshot content (`ebeee1e` archive);
  original `dictionary_v1.json` removed before rebuild (its SHA-256
  confirmed `3b9f3598…` pre-removal).
- Re-download: O*NET 31.0 zip SHA-256 **exact match**
  (`6883548a…`). ESCO harvest: identical record counts (13,485 skills /
  673 concepts) and identical raw byte counts (15,781,597 / 6,648,219)
  but raw SHA-256 differs from provenance (`040541be…` vs `a77afe3f…`;
  `02ba51c8…` vs `6594b8ec…`) — live ESCO API content drift under the
  v1.2.1 label (API serves current dataset). Licence-snapshot fetch
  (CC legalcode) failed after retries — re-download route is fragile.
- Rebuild: gates pass, activatable=false (unchanged). **ID stability:
  all 11,952 original concept IDs unchanged (0 moved, 0 lost)**;
  +163 new ESCO concepts allocated append-only; skills 6,276 vs 6,309;
  aliases 32,229 vs 32,576. IDs are stable; dictionary content is not
  byte-reproducible from the live API.

## Proposed preservation set (approval required)

| Artefact | Bytes | SHA-256 | Route |
|---|---|---|---|
| `dictionary_v1.json.gz` (`gzip -n` of recorded build; decompresses to `3b9f3598…`) | 1,301,282 | `5045ede0d6da396c7c7f8032e0c6edea62b9e19bc267f39681ed88b7cdec509f` | single push-files file |
| `esco_skills_v1.2.1.jsonl.gz` (original harvest) | 1,588,303 | `6f9d18df77bc0c94ec6dbebf9acddb5e8e17c809d94c31df25576bc692a79418` | single file |
| `esco_concepts_v1.2.1.jsonl.gz` (original harvest) | 1,015,909 | `cae8ccb6dadde15daab105cf0a6998d76e980d16366f02ee272a71b315141ed7` | single file |
| `db_31_0_text.zip` (O*NET 31.0) | 13,183,034 | `6883548adf5fde64cf6f801b35d15519c9225f2732c3cab0e281c652d16b23a9` | exceeds single-request MCP limit observed at ~12.5 MiB total → split into ≤2.5 MB parts with part hashes + reassembly check, or omit (O*NET re-download verified byte-exact today; ESCO is the drifting source) |

Recommendation: preserve the three ESCO/dictionary artefacts (3.9 MB
total, one push); O*NET zip optional given verified re-download.
Binary files via push-files: CLI is UTF-8 snapshot based — binary
safety must be verified on a small test file first, else use base64
text wrappers with recorded hashes. Destination: isolated branch
`track-c/resume-matching-05` under `data/skill_dictionary/preserved/`
with README + hashes; blob verification after push.

## Until approved

Originals remain in the local worktree only
(`data/skill_dictionary/build/dictionary_v1.json` `3b9f3598…`,
`id_registry.json` `dabc0546…` — registry already preserved in
milestone 2). Recorded as an **unresolved preservation gap** in the
checkpoint: GitHub-only resume can rebuild IDs stably but cannot
reproduce dictionary v1 byte-exactly without these artefacts.
