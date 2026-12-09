# Phenom fixtures

Sanitized, trimmed fixtures rebuilt from the verified 2026-12-07
discovery samples (`platform-api-discovery-2026-12-07/samples/phenompeople/`):
Mastercard `careers.mastercard.com`, job `R-281567`, downstream Workday
apply URL. No tokens or personal data. `detail_mastercard.html` is a
minimal page carrying the verified JobPosting JSON-LD key set
(identifier, hiringOrganization, jobLocation, employmentType,
description, title, datePosted, occupationalCategory, directApply).
The discovery fixture rebuild stringified `multi_location_array`; the
copy here restores the JSON array form (`ast.literal_eval` of the
sample string). Live verification pins the wire shape.
