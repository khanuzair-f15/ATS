# HiBob fixtures

`listing.json` derives from the live unauthenticated capture
`GET https://iren.careers.hibob.com/api/job-ad` (top-level keys
`filterGroups`, `jobAdDetails`, `jobOpeningMetadata` VERIFIED;
`filterGroups` facet values copied from the visible 2026-12-07 sample).

Inner ad field names were pinned live by the D8 probe on 2026-12-08
(tenant `iren`, 312 ads; evidence
`integration/evidence/remaining67-wave1b-2026-12-08/probe-hibob/PROBE_EVIDENCE.md`,
sanitized derivative `sanitized_first_ad.json` there). Measured shape:
the workspace enum lives in `workspaceTypeId`
(`hybrid`/`remote`/`on_site`); `workspaceType` carries display strings
(`Hybrid`/`Remote`/`On site`); `publishedAt` is present 312/312;
`applyUrl` is absent (0/312). `jobAdDetails[0]` below is that sanitized
live ad verbatim (long text fields truncated at 120 chars with original
lengths noted in the text; raw payload not retained).
`jobAdDetails[1]` is synthetic, built on the measured shape. The
connector's schema-drift tests pin exactly this consumed contract.

`career_site.json` is a sanitized derivative of
`GET https://iren.careers.hibob.com/api/career-site` read on 2026-12-07,
with image-URL `token=<redacted>` query values stripped. It is reference material
(company branding source); the connector does not fetch it.

`empty.json` is synthetic: a well-formed empty `jobAdDetails` array.

Dated captures document the payload shape only; they do not establish
current vacancy status.
