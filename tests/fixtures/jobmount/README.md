# JobMount fixtures

Purpose: pin the JobMount route shape (sitemap career-ID set,
category/state surfaces with displayed totals and `div.s-res`
result blocks, `vac_item_*` detail fields) for
`tests/connectors/test_jobmount.py`.

Provenance: derived 2026-12-09 from bounded shape-probe captures of
minnesotajobs.com (live tenant; engine fingerprint
`dcterms.rightsHolder` = "Copyright JobMount Job Board").

Files:

- `sitemap.xml` — urlset trimmed to all surface paths + 3 career
  URLs (the 2 accounting-surface ids + Geneticist 11460804).
- `category_accounting.html` — `/accounting-auditing` surface:
  "generated 2 results" + 2 `s-res` blocks (sidebar featured links
  excluded by construction).
- `detail_geneticist.html` — Geneticist detail: og meta, rights
  holder fingerprint, `job__fields` table, `job_desc_td` cell
  (head+tail kept), `ref-date`/`post_date` block, wrapped-apply
  `rUrl` script.

Regeneration: `make_fixtures.py` in the D-D evidence work dir
(2026-12-09). Contract pins: `vac_item_*` selectors, `s-res`
blocks, generated-total text, `post_date` span (A15 drift fails
loud in tests). Limitations: single-tenant template evidence;
salary/Telework variants beyond the sample are regex-defensive,
not fixture-pinned.
