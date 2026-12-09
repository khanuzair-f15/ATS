# Dover fixtures

Captured live 2026-12-09 through the production `ConnectorContext`
(bounded M10 verification, evidence
`integration/evidence/wave2-2026-12-09/slice1-dover/`):

- `feed.json` — verbatim `GET /feed/v1/boards/dover/jobs` response
  (22,397 B, 5 jobs, slug `dover`).
- `robots.txt` — verbatim `jobs.dover.com/robots.txt` (240 B).
- `careers_sitemap.xml` — trimmed excerpt of the live
  `/feed/careers_sitemap` (248,646 B live): the `dover`, `xperteez`
  and `smart-gen-staffing` entries plus two others, byte-identical
  `<url>` elements.
- `jobs_sitemap.xml` — trimmed excerpt of the live
  `/feed/jobs_sitemap` (1,210,204 B live): all 5 `dover` entries
  (id set equal to `feed.json`) plus five other-tenant entries,
  byte-identical `<url>` elements.

Mismatch fixtures in tests are derived in-code from these live
shapes (ids added/removed), never hand-invented payloads.
