# ESCO provenance record — v1.2.1 Skills pillar

Machine-readable source of truth: `download_provenance.json` in this
directory. This record restates it for reviewers (W5 template).

| Field | Value |
|---|---|
| Source | European Commission (ESCO) |
| Dataset | ESCO Skills & Competences pillar via the official ESCO web-service API (`search?type=skill`, `full=true`, `language=en`) plus concept/taxonomy resources |
| Version pinned | 1.2.1 (latest full version per the ESCO versions page snapshot; the API serves the current dataset) |
| Downloaded (UTC) | 2026-12-07 23:56 UTC |
| Licence | CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) under Commission Decision 2011/833/EU; transversal hierarchy CC BY-SA 4.0 excluded at ingest |
| API total skills (`viewObsolete=false`) | 13,485 (measured) |
| Stored at | `data/skill_dictionary/upstream/esco/` |
| Consumed by | `scripts/skills/build_dictionary.py` |

## Exact download URLs

- `https://ec.europa.eu/esco/api/search?type=skill&language=en&limit=100&offset=<page 0..134>&full=true`
- `https://ec.europa.eu/esco/api/resource/concept?uri=<concept-uri>&language=en`
- `https://ec.europa.eu/esco/api/resource/taxonomy?uri=<scheme-uri>&language=en`

The API `offset` parameter is a page index, not an item offset
(discovered empirically during harvest; recorded here so a re-download
does not repeat the mistake).

## Files (measured bytes and SHA-256)

| File | Bytes | SHA-256 | Records |
|---|---:|---|---:|
| `esco_skills_v1.2.1.jsonl.gz` | 1,588,303 gz (15,781,597 raw) | raw `a77afe3f56d034efb714fd6a2929b3dbecf27272dd01e8181da7a80f32ac4e08` | 13,485 |
| `esco_concepts_v1.2.1.jsonl.gz` | 1,015,909 gz (6,648,219 raw) | raw `6594b8ec31d921f00517a6bb5fc31a4859aa479fa6cdbf04aa229b8838b02470` | 673 |
| `esco_taxonomies_v1.2.1.json` | 6,208 | `4b786c515222e73c8a0b74bb5602ec6b4815981d775041f83790bc06134e6f1b` | — |

## Scope confirmation

- Skills pillar only (`search type=skill`). The occupation pillar was
  not ingested, and no ISCO codes or ISCO-derived titles are carried.
- Transversal concepts were harvested only as segregation audit
  evidence (concept walk) and are excluded from the dictionary:
  454 skills flagged `transversal_cc_by_sa` and excluded (measured).
- Stored skill records keep English (`en`/`en-us`) labels and the link
  types the build consumes (`isInScheme`, `hasReuseLevel`,
  `hasSkillType`, `broaderSkill`, `broaderHierarchyConcept`), mirroring
  the English CSV download scope; the full multilingual API payload was
  not retained. This trimming is a storage-scope decision recorded
  here, not a licence modification of retained content.

## Route note (portal blocker)

The ESCO portal CSV file download requires accepting a privacy
statement and following an e-mailed link, which this automated
workstream could not complete. The official ESCO web-service API route
was used instead. No unofficial mirror was used.

## Upstream defects encountered

Some ESCO concepts return HTTP 500 on full serialization (for example
skill `e30f51d6-c590-4e7d-9781-fff916e15ad8`, duplicate `hasSkillType`;
hierarchy concepts S1.5.3, S8.6.0, S8.5.8, S8.5.7, S8.5.6). The harvest
used recursive range-splitting with a reduced-serialization fallback;
any record that could not be fully harvested is treated fail-closed by
the build (excluded from inclusion). In the final harvest all 13,485
API-reported skills were stored (measured).

## Licence snapshots

- `licence_snapshots/esco_copyright_notice.html` — 50,866 bytes,
  SHA-256 `9e14b3a8b897d61630c994895368ff5d13923a599f6743b396c637e86b6b36df`,
  retrieved 2026-12-07 23:56 UTC from
  https://esco.ec.europa.eu/en/copyright-notice-esco-skills-competences
- `licence_snapshots/esco_versions.html` — 86,737 bytes,
  SHA-256 `41cbc920ec645d65e9bb922ac533792ab1e123ea8648806ce0b7ffebf371d8aa`,
  retrieved 2026-12-07 23:56 UTC from
  https://esco.ec.europa.eu/en/about-esco/escopedia/escopedia/esco-versions
- `licence_snapshots/cc_by_4.0_legalcode.html` — 49,500 bytes,
  SHA-256 `af85d252aa55c8ccc33d2a89f2e16b766a1868e634f1d0ba1d401ab69320eca2`,
  retrieved 2026-12-07 23:56 UTC from
  https://creativecommons.org/licenses/by/4.0/legalcode.en

Attribution text: `THIRD-PARTY-NOTICES.md` at the repository root and
`data/skill_dictionary/credits/CREDITS.md`.
