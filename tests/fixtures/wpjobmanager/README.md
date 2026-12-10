# WP Job Manager fixtures

Sanitized derivatives of the 2026-12-07 discovery captures in
`integration/evidence/platform-api-discovery-2026-12-07/samples/wpjobmanager/`
(bounded read-only GETs, no auth; stored samples truncated to ~4 KiB).

Instances represented:

- **land8.com** — the one verified API tenant: `GET
  /wp-json/wp/v2/job-listings?per_page=2` answered 200 with
  `X-WP-Total`/`X-WP-TotalPages`; detail `GET .../job-listings/3566885`
  answered 200. `land8_listing.json` keeps job 3566885's structural
  fields (id, slug, link, title, dates) from the capture head; employer
  description text is replaced with a synthetic one-liner. The capture
  truncated before `meta`/`job-types`, so `meta` (`_company_name`,
  `_job_location`, `_application`, `_filled`) and the `job-types` term
  list (`land8_terms.json`) follow the spec-documented WP Job Manager
  REST shape. The second listing job is synthetic and covers the
  email-application rule and a `remote`-slug term. `land8_detail.json`
  is the first listing job in single-object form.
- **jobs.wordpress.net** — not WP Job Manager: the route answered
  `404 rest_no_route`. `rest_no_route.json` is the verbatim error body
  shape from the capture.
- **ppdg.com** — WordPress REST index without job routes (534,643-byte
  index, no `job` routes). `probe_index_no_job_route.json` is a minimal
  derivative; `probe_index.json` is the land8-style index carrying
  `/wp/v2/job-listings`.

`empty_listing.json` is synthetic: a board with no published jobs
answers 200 `[]` with `X-WP-Total: 0` (headers supplied by the test
handler, not stored in fixtures).

Verified route name: **`job-listings`** (the item `type` field is the
post-type name `job_listing`; the REST route is `job-listings`).

Dated captures document the 2026-12-07 payload shape only; they do not
prove current live behaviour. Live verification is the coordinator's
M10 step. Per-instance robots.txt varies (land8, ppdg, holidayjob,
wordpressnet captures differ) and is checked per instance at M10.
