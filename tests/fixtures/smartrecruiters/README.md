# SmartRecruiters fixtures

Provenance: live-captured 2026-12-07 from the unauthenticated public Posting
API (`GET https://api.smartrecruiters.com/v1/companies/smartrecruiters/postings`,
company identifier `smartrecruiters`, HTTP 200, `totalFound: 2`), then
sanitized: `customField` (internal cost-center values) and `creator` removed,
detail job-ad text replaced with synthetic text. A third synthetic posting
(`744000100000001`) was added and the listing split into `page1.json`
(offset 0, echoed limit 2) + `page2.json` (offset 2) with `totalFound: 3`
to exercise offset pagination proof. `empty.json` mirrors the live
unknown-company response shape (`totalFound: 0`, HTTP 200).
`malformed.json` is schema-invalid on purpose (string `totalFound`,
object `content`).
