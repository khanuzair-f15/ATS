# Job Boardly fixtures

Sanitized live-shape fixtures derived from discovery samples
(`platform-api-discovery-2026-12-07/samples/jobboardly/`, tenant
jobsindevon.uk, verified 2026-12-07). Discovery samples were
truncated at ~4 KB before the JSON-LD body, so detail fixtures
reconstruct the measured shape (JobPosting JSON-LD in body,
`/jobs/{slug}-{8hex}` URLs, sitemap lastmod) with synthetic values;
live verification re-pins the shape. No credentials or personal
data. `sitemap.xml` mirrors the sampled urlset shape;
`detail_no_ld.html` exercises the bounded HTML fallback.
