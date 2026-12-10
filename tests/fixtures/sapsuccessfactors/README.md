# SAP SuccessFactors fixtures

Shapes derived from the discovery captures
(`platform-api-discovery-2026-12-07/samples/sapsuccessfactors/`,
University of Guelph `uoguelph.jobs.hr.cloud.sap`, 2026-12-07) and
the live re-measurement of 2026-12-09:

- `tiles_p0.html` / `tiles_p1.html` mirror the verified
  `li.job-tile[data-url]` fragment: `a.jobTitle-link` title anchor,
  `-desktop-section-location-value` and
  `-desktop-section-customfield2-value` (requisition id) fields.
  `tiles_empty.html` is the terminal empty fragment shape;
  `tiles_bad.html` (tile without `data-url`) and
  `tiles_unparseable.html` (tile without a `/job/` link) pin the
  contract-drift failures; `tiles_dup.html` repeats one id.
- `search.html` carries the live-measured stated-total shape
  ("Showing 1 to 20 of 52 Jobs" on uoguelph, 2026-12-09) scaled to
  a 3-job board, plus `locale=xx_XX` switcher links and SF markers
  (`tile-search-results`, `j2w`). `search_no_total*.html`,
  `search_zero.html` and `search_shell.html` (no SF markers) pin
  the indeterminate / empty / invalid-tenant branches.
- `detail.html` mirrors the verified JobPosting microdata excerpt:
  `jobDisplayShell` itemscope, PostalAddress metas, `datePosted` /
  `hiringOrganization` metas, `itemprop="title"`,
  `data-careersite-propertyid="customfield2"`, `#job-location`, and
  an `itemprop="description"` block; tests also exercise the
  `.jobDisplay` fallback by removing the description itemprop.
- `csb_*.json` pin the DOCUMENTED CSB shape
  (`{totalJobs, jobSearchResult:[{id, unifiedStandardTitle,
  urlTitle/unifiedUrlTitle, jobLocationShort,
  unifiedStandardStart}]}`); no CSB body was live-fetched
  (robots-disallowed on the verified tenant), so these are
  contract fixtures, not captures.
- `robots_*.txt` mirror the verified uoguelph disallow list
  (`/services/`, `/talentcommunity/`, …) and the route-selection
  variants the connector must honor.
