# BambooHR fixtures

`listing.json` is a sanitized derivative of the live unauthenticated
capture `GET https://flyio.bamboohr.com/careers/list` read on 2026-12-07
(9 jobs, `meta.totalCount=9`). The listing carries no employer description
text, so structural fields (ids, titles, departments, labels, location
nulls, flags) are retained verbatim from the capture.

`detail.json` is a sanitized derivative of
`GET https://flyio.bamboohr.com/careers/35/detail` read on 2026-12-07
(the stored sample is truncated at 4 KiB inside the description HTML).
Structural fields visible in the capture (`jobOpeningShareUrl`,
`jobOpeningName`, `jobOpeningStatus`, department, labels, null locations)
are retained; the employer description text is replaced with a synthetic
one-liner and `formFields` is emptied. `detail_dated.json` is synthetic:
it adds the spec's INFERRED `datePosted`, `isRemote=true` and a populated
`atsLocation` to pin the connector's consumption of those fields.

`empty.json` is synthetic: an empty board answers `totalCount=0` with an
empty `result` list. `malformed.json` is synthetic: `totalCount` raised
to 10 against 9 rows, pinning the oracle-mismatch rejection.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status. SHA-256 manifest: see the Family A
evidence pack (`integration/evidence/remaining67-wave1a-2026-12-08/family-a/README.md`).
