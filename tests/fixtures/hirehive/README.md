# HireHive fixtures

Sanitized derivatives of the live unauthenticated captures of
`GET https://{tenant}.hirehive.com/api/v2/jobs` and
`GET /api/v2/jobs/{jobId}` read on 2026-12-07 (tenants
`hirehive-testing-account` and `haworth-international`; samples under
`integration/evidence/platform-api-discovery-2026-12-07/samples/hirehive/`,
truncated at 4 KB there). Structural fields (job ids, titles, locations,
dates, `hosted_url` shapes, meta/links envelope) follow the captures;
employer-authored description text is replaced with synthetic one-liners.

`page1.json`–`page3.json` form one synthetic multi-page board
(`total_items` 5, `total_pages` 3, echoed `page_size` 2): two full pages
and a partial final page, covering salary `null` with empty
`compensation_tiers`, a populated EUR tier, the `salary` string fallback,
a never-published job (`published_date` null, `created_date` anchor), and
an hourly from-only tier. `detail.json` is the `job_QxZUlo` detail object
(same shape as a listing item). `empty.json` is synthetic: `total_items` 0
with a valid envelope. `invalid_tenant.json` is the verified 404 body
`{"message": "Company not found"}` (tenant `teamwork`, 2026-12-07).
`malformed.json` is synthetic: a listing item missing its `id`.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status.
