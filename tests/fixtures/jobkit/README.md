# JobKit fixtures

Sanitized derivatives of the 2026-12-07 discovery captures in
`integration/evidence/platform-api-discovery-2026-12-07/samples/jobkit/`
(bounded read-only GETs, no auth; stored samples truncated to ~4 KiB).

Instance represented: the Rails board, canonical host
**jobs.rubyonrails.org** (`rails.jobkit.io` serves the same board).
`GET /jobs.json` answered 200 with a 67,548-byte JSON array;
`GET /jobs/44868.json` answered 200 with full fields including
`application_url`; `/sitemap.xml` and `/jobs.rss` answered 200.

- `jobs.json` keeps structural fields (ids 44868/44835, titles,
  companies, slugs, sitemap lastmods 2026-12-02/2026-11-23) from the
  captures; employer description text is replaced with synthetic
  one-liners. The stored samples truncated inside the first job's
  `description`, so keys beyond `id`/`title`/`description`
  (`company`, `location`, `arrangement`, `term`, `salary`,
  `salary_currency`, `salary_period`, `application_type`,
  `application_url`, `created_at`, `slug`, `plan`) follow the
  spec-documented JobKit shape; the salary string
  `165,000 - $227,000` matches the compensation range in the captured
  description text. Job 44835 covers the email-application rule.
- `sitemap.xml` mirrors the captured sitemap shape (board home plus
  `/jobs/{id}-{slug}` entries with `lastmod`).
- `sitemap_extra.xml` + `detail_44802.json` are synthetic: a sitemap
  job missing from the array, exercising the sitemap-diff
  detail-resolution path (large-board cap behaviour was not measured
  in discovery).
- `detail_44868.json` is job 44868 in single-object form.
- `empty_jobs.json` / `empty_sitemap.xml` are synthetic: `[]` plus a
  sitemap with no job URLs is a valid complete empty listing.

Dated captures document the 2026-12-07 payload shape only; they do not
prove current live behaviour. Live verification (including canonical
host confirmation via robots Sitemap line) is the coordinator's M10
step.
