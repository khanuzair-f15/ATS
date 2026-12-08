# JOIN.com fixtures

`listing.json` is the sanitized live capture of
`POST https://join.com/candidate-api/graphql` (`publicJobs`) read on
2026-12-07 for slug `saxenhammer-co1` (companyId 110109, rowCount 3);
structural fields are retained verbatim from the capture.

`listing_page1.json` … `listing_page3.json` are synthetic multi-page
derivatives in the captured shape (rowCount 5, pageCount 3, server pages
smaller than the requested pageSize, one OFFLINE/closed row on page 2)
proving the connector follows the pageCount/rowCount oracle rather than
a page-size assumption. `empty.json`, `graphql_errors.json` and
`graphql_partial.json` (data + errors) are synthetic in the same shape.

`company_page.html`, `company_page_other_tenant.html` and
`detail_page.html` are derivatives of the shapes measured live by the
D8 probe on 2026-12-08 (evidence
`integration/evidence/remaining67-wave1b-2026-12-08/probe-join/PROBE_EVIDENCE.md`):
JSON in `script#island-page-data` as
`pageData.company{id, domain, name, isPublic, url}` (no `slug` key;
tenant validation keys on `domain == slug` corroborated by the
canonical link / JSON-LD Organization URL) and
`pageData.job{id, idParam, description, salaryAmountFrom,
salaryAmountTo, salaryFrequency, …}`. The earlier synthetic
`__NEXT_DATA__` derivatives encoded the wrong shapes and were replaced.
Employer description text and the populated salary amounts are
synthetic (live amounts were null on the probed job; the populated
shape is pinned defensively).

Dated captures document the payload shape only; they do not establish
current vacancy status.
