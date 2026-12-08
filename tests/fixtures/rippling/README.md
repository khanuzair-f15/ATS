# Rippling fixtures

`listing_page0.json` / `listing_page1.json` are sanitized derivatives of
the live unauthenticated capture
`GET https://api.rippling.com/platform/api/ats/v2/board/rippling/jobs?groupJobsByLocation=true&page=0&pageSize=5`
read on 2026-12-07 (board `rippling`, `totalItems=421`). The first three
captured items are retained verbatim (ids, titles, URLs, departments,
locations, workplace types) and re-paged as a 2+1 split with
`totalItems=3` so the pagination oracle reconciles inside the fixture;
the live board's 421 total is recorded in the evidence pack. List items
carry no employer description text.

`detail.json` is a sanitized derivative of
`GET https://api.rippling.com/platform/api/ats/v1/board/rippling/jobs/84d388b6-7656-434c-8862-0312eb6b97ac`
read on 2026-12-07 (the stored sample is truncated at 4 KiB inside the
description blocks). The verified key set is retained; description block
text is replaced with synthetic one-liners, and `employmentType`,
`createdOn` and `payRangeDetails` values are synthetic (the keys are
VERIFIED, their captured values fell beyond the truncation point).

`empty.json` is synthetic: an empty board answers `totalItems=0` with an
empty `items` list.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status. SHA-256 manifest: see the Family A
evidence pack (`integration/evidence/remaining67-wave1a-2026-12-08/family-a/README.md`).
