# O*NET provenance record — Database 31.0 (Technology Skills)

Machine-readable source of truth: `download_provenance.json` in this
directory. This record restates it for reviewers (W5 template).

| Field | Value |
|---|---|
| Source | U.S. Department of Labor, Employment and Training Administration (USDOL/ETA) via the O*NET Resource Center |
| Dataset | O*NET Database downloadable text files; Technology Skills data (in 31.0 the file is named **Software Skills**) |
| Version pinned | 31.0 |
| Downloaded (UTC) | 2026-12-07 23:56 UTC |
| Licence | CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) |
| Trademark | O*NET® is a trademark of USDOL/ETA |
| Distinct technologies counted at download | 8,753 (measured) |
| Developer registration | Skipped — optional (decision D-3(e)) |
| Stored at | `data/skill_dictionary/upstream/onet/` |
| Consumed by | `scripts/skills/build_dictionary.py` |

## Exact download URL

- `https://www.onetcenter.org/dl_files/database/db_31_0_text.zip`

## Files (measured bytes and SHA-256)

| File | Bytes | SHA-256 | Notes |
|---|---:|---|---|
| `db_31_0_text.zip` | 13,183,034 | `6883548adf5fde64cf6f801b35d15519c9225f2732c3cab0e281c652d16b23a9` | 47 zip members (measured) |
| `Software Skills.txt` | 2,496,686 | `3fd63fb00251af89bf55eb1d24986e654ff61d0e5214fc238fbb56da7b4c4f4c` | zip member `db_31_0_text/Software Skills.txt`; 31,822 lines incl. header (measured) |

`Software Skills.txt` columns: O*NET-SOC Code, Workplace Example,
Element ID, Element Name, Hot Technology, In Demand. Only the Workplace
Example technology names and their occupation-linkage/hot/in-demand
signals are consumed by the build; occupation titles are not carried
into the dictionary.

## Scope confirmation

- Downloadable database files only. No O*NET OnLine scraping and no
  Career Exploration Tools content.
- Wave-1 scope re-confirmation (CURATION_PLAN §2.1): the realized
  distinct-technology count (8,753, measured) exceeds the 1,500–4,000
  planning envelope, so wave 1 includes technologies with ≥2 occupation
  linkages OR Hot Technology OR In Demand flags: 2,652 included and
  6,101 deferred to wave 2 (measured; deferred list in
  `data/skill_dictionary/curation/deferred_onet_wave2.json`). A further
  403 generic category phrases were excluded after pilot adjudication
  (measured; see `curation/PILOT_REPORT.md`).

## Licence snapshot

- `licence_snapshots/onet_license_db.html` — 40,673 bytes,
  SHA-256 `c5713b54238da9640d7cad86b08ce00aa6e32b78596a40543af35878a10810b3`,
  retrieved 2026-12-07 23:56 UTC from
  https://www.onetcenter.org/license_db.html
- `licence_snapshots/cc_by_4.0_legalcode.html` — 49,500 bytes,
  SHA-256 `af85d252aa55c8ccc33d2a89f2e16b766a1868e634f1d0ba1d401ab69320eca2`,
  retrieved 2026-12-07 23:56 UTC from
  https://creativecommons.org/licenses/by/4.0/legalcode.en

Modified-use attribution (including the trademark line above) is in
`THIRD-PARTY-NOTICES.md` at the repository root and
`data/skill_dictionary/credits/CREDITS.md`. JobIndex has modified the
O*NET information as described in the dictionary release notes;
USDOL/ETA has not approved, endorsed, or tested these modifications.
