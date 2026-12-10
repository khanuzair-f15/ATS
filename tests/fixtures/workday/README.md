# Workday fixtures

Sanitized from the verified 2026-12-07 discovery samples
(`platform-api-discovery-2026-12-07/samples/workday/`, tenant
`nvidia.wd5.myworkdayjobs.com` / `NVIDIAExternalCareerSite`):

- `listing_capped_p1.json` — unfiltered page 1 at the 2,000 cap with the
  real facet values (jobFamilyGroup / workerSubType / timeType each sum
  to 2,667; locationHierarchy2 sums to 3,066 and is non-exclusive).
- `listing_facet_engineering.json` — Engineering bucket page 1
  (`total: 1622`, 20 rows).
- `detail.json` — verified detail payload for JR2029134.

No credentials or personal data; job descriptions are public postings.
