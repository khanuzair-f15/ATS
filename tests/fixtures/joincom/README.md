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
`detail_page.html` are synthetic derivatives: the 2026-12-07 HTML
samples were truncated at ~4 KB (document head only), so the embedded
JSON bodies were not captured. Their shape (`__NEXT_DATA__` JSON with a
company `{id, slug, name}` object / job `{id, idParam, descriptionHtml}`
object) follows the spec's verified description of the pages
(companyId read from embedded JSON; description in embedded JSON,
INFERRED field names). Employer description text is synthetic.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status.
