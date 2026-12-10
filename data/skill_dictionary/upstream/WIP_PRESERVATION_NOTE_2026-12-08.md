# WIP Preservation Note — 2026-12-08 (JI-PROMPT-2026-12-08-05, Track C Gate 2 T1/T2)

## Status

WIP, not verified. This note accompanies the WIP preservation commit
"Track C Gate 2 T1/T2 dictionary+extraction" on branch
`track-c/resume-matching-05`. Nothing in the T1/T2 set has passed a
verification gate yet; it is preserved so work can resume after
interruption, not as an accepted baseline.

## Excluded upstream binaries

Three binary artefacts under `data/skill_dictionary/upstream/` are
**excluded from the preservation push** and remain only in the local
worktree (plus a snapshot copy taken at preservation time). Reasons:

- `db_31_0_text.zip` is 13,183,034 bytes (12.57 MiB), above the 5 MiB
  single-file threshold for this preservation.
- All three files are binary (gzip/zip). The GitHub snapshot-push path
  used for preservation carries UTF-8 files only, so binary content
  cannot be included in the pushed snapshot.

The UTF-8 text extraction `Software Skills.txt` (2,496,686 bytes) **is**
included in the push, so the O*NET table the build reads is preserved.
The ESCO harvest's decompressed content is reproducible by re-running
`scripts/skills/download_upstream.py`; its compressed form is pinned
by the hash below.

| File | Bytes | SHA-256 |
|---|---:|---|
| `esco/esco_skills_v1.2.1.jsonl.gz` | 25,948 | `71c813571aeb70bd148d2f501aaa1021c4f85df9087f84428fdafb70e0cd8927` |
| `onet/Software Skills.txt.gz` | 283,050 | `50549bc6f8ab51ea7514537056f44c1f5beba7b0c17c821bceb6c8609f93c030` |
| `onet/db_31_0_text.zip` | 13,183,034 | `6883548adf5fde64cf6f801b35d15519c9225f2732c3cab0e281c652d16b23a9` |

Included for reference — `onet/Software Skills.txt` (pushed):
2,496,686 bytes as downloaded (CRLF), SHA-256
`3fd63fb00251af89bf55eb1d24986e654ff61d0e5214fc238fbb56da7b4c4f4c`.
Git stores it LF-normalized per the repo `.gitattributes`
(`* text=auto eol=lf`); the committed/pushed blob is
`2d65ae22feefa54177d7a7655071c23700dfc0ba`.

## Provenance (pinned downloads)

- **ESCO v1.2.1** — Skills & Competences pillar harvested from the
  official ESCO web-service API
  (`https://ec.europa.eu/esco/api/search?type=skill&full=true`
  pagination plus concept/taxonomy walks) by
  `scripts/skills/download_upstream.py`. European Commission ESCO,
  CC BY 4.0 under Commission Decision 2011/833/EU. See
  `esco/README.md`.
- **O\*NET Database 31.0** — downloadable text package fetched from
  `https://www.onetcenter.org/dl_files/database/db_31_0_text.zip` by
  `scripts/skills/download_upstream.py`; `Software Skills.txt` is the
  extracted Technology/Software Skills table. USDOL/ETA O\*NET data,
  CC BY 4.0. See `onet/README.md`.

## Resume instructions

1. Re-fetch or restore the three excluded binaries and verify each
   SHA-256 against the table above before use.
2. Treat all T1/T2 code, tests and fixtures in this commit as
   unverified WIP: run the Gate 2 verification before building on
   them.
3. Machine-readable provenance records (`download_provenance.json`,
   `ESCO_PROVENANCE.md`, `ONET_PROVENANCE.md`, per
   `provenance/README.md`) were not present in the preserved set;
   regenerate them with `scripts/skills/download_upstream.py` when
   the binaries are restored.
