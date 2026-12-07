# Manatal fixtures

Sanitized, trimmed derivatives of a live unauthenticated read of
Manatal's own public career page API on 2026-12-07
(`GET https://api.manatal.com/open/v3/career-page/manatal/jobs/`,
count 32, DRF pagination via `core.api.manatal.com` `next` URLs).

`page1.json` / `page2.json` keep the live envelope shape, field names,
ids, hashes, titles and location values for three real postings, with
descriptions replaced by short sanitized text and the page size reduced
so two pages reconcile against `count: 3`. `detail.json` is the
`GET .../jobs/4147272/` object shape with sanitized text. `empty.json`
and `malformed.json` are synthetic edge cases. No credentials or
personal data are present; the endpoint is public.
