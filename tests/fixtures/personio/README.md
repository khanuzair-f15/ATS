# Personio fixtures

Live captures were taken **2026-12-07** from the public, unauthenticated XML
feeds (HTTP 200, `text/xml`):

- `GET https://pro4all.jobs.personio.com/xml` — 5 positions; default-language
  (Dutch) feed with empty `jobDescriptions`; `?language=en` returned the same
  5 position ids with 20 description sections; the `.de` host returned the
  same ids with `.de` `applyUrl` hosts.
- `GET https://ottonova.jobs.personio.com/xml` — 10 positions, full German
  descriptions, `subcompany` values carrying internal codes (`- 9698` etc.);
  `?language=en` returned the same 10 ids with only 6 description sections.
- `GET https://fact-finder.jobs.personio.com/xml` — HTTP 200, empty
  `<workzag-jobs>` (valid empty board).
- A nonexistent company (`jobindex-no-such-company-xyz`) returned HTTP 404
  with an HTML "Page Not Found" page, not an empty feed.
- `GET /job/{id}` and `GET /job/{id}/apply` on a captured board both
  answered HTTP 200.

Sanitization: the tenant is renamed to `acme`, position ids are renumbered,
and employer-authored description bodies are replaced with synthetic HTML.
Structural fields (element names, `employmentType`/`schedule` values
including the undocumented `full-or-part-time`, `additionalOffices`,
`applyUrl`, `createdAt` formats) mirror the captures. The
`salaryInformation` block did not occur on the captured boards; its shape is
doc-derived from measured public reporting of the live feed (2026-10-21).
The raw captures are not committed.

| File | Purpose |
|------|---------|
| `board.xml` | Live-capture-derived, sanitized — 3 positions (salary range, empty descriptions, min-only salary) |
| `board-en.xml` | English variant carrying position 1002's descriptions — `fetch_detail` enrichment |
| `empty.xml` | Live-captured empty board — a valid complete listing |
| `malformed.xml` | Truncated XML — must raise `ConnectorParseError` |
| `xxe.xml` | Synthetic XXE/entity-expansion attack — must be rejected |
