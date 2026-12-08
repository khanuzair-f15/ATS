# HiBob fixtures

`listing.json` derives from the live unauthenticated capture
`GET https://iren.careers.hibob.com/api/job-ad` read on 2026-12-07
(2,870,486 bytes; top-level keys `filterGroups`, `jobAdDetails`,
`jobOpeningMetadata` VERIFIED). The stored sample is truncated at 4 KiB
inside `filterGroups`, before any `jobAdDetails` entry, so the inner ad
field names were NOT captured. `filterGroups` facet values below are
copied from the visible sample (departments, sites, jobTypes,
workspaceTypes serverIds `hybrid`/`remote`/`on_site`); the two
`jobAdDetails` entries are synthetic, built on the spec's INFERRED field
names (`id`, `title`, `description`, `responsibilities`, `requirements`,
`benefits`, `site`, `workspaceType`, `employmentType`, `applyUrl`) with
synthetic one-liner description text. The connector's schema-drift tests
pin exactly this consumed contract; the coordinator's bounded live
verification (M10) must confirm or correct the inner names before any
extraction is authorized.

`career_site.json` is a sanitized derivative of
`GET https://iren.careers.hibob.com/api/career-site` read on 2026-12-07,
with image-URL `token=` query values stripped. It is reference material
(company branding source); the connector does not fetch it.

`empty.json` is synthetic: a well-formed empty `jobAdDetails` array.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status. SHA-256 manifest: see the Family A
evidence pack (`integration/evidence/remaining67-wave1a-2026-12-08/family-a/README.md`).
