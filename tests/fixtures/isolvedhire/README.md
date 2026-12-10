# iSolvedHire core fixtures

Sanitized derivatives of the 2026-12-07 discovery captures in
`integration/evidence/platform-api-discovery-2026-12-07/samples/isolvedhire/`
(tenant `isolved`, domainId 424, organizationId 342). Structural fields are
retained from the captures; employer-authored text (detail `description`,
listing `displayText`) is replaced with synthetic one-liners.

The captured listing sample truncates at 4 KiB (of 22,699 bytes) inside the
sixth job, so `listing.json` is a reconstruction: jobs 1902333, 1906755,
1907546, 1902512, 1851834 are verbatim from the capture head; job 1902769
keeps its captured fields with the truncated tail (`chatToApplyEnabled`,
`jobUrl`) reconstructed in the observed shape; `jobCount` is set to 6 for
fixture self-consistency (the live count is not in the truncated sample and
is recorded as not measured). The envelope tail (`jobInfoOrder`,
`searchResultText`, `showPostingDate`, `showWorkplaceType`) mirrors the
ApplicantPro-observed shape. The captured detail sample likewise truncates
inside `description`; `detail_1902333.json` keeps the verified head fields
with synthetic description text.

- `listing.json` — reconstructed capture derivative: 6 jobs, `jobCount=6`.
- `detail_1902333.json` — detail for job 1902333 (synthetic description).
- `detail_1790061.json` — synthetic fallback detail (id from sitemap sample).
- `board.html` — minimal board page with the captured
  `courierCurrentRouteData` block (`domain_id` 424).
- `sitemap.xml`, `sitemap_extra.xml`, `sitemap_empty.xml` — tenant sitemap
  derivatives in the captured `/jobs/{id}.html` shape (the capture shows 22
  job URLs before truncating; the full tenant sitemap is 1,824,132 bytes).
- `feeds_index.xml` — capture derivative: 29 complete tenant entries (the
  capture truncates inside the 30th).
- `listing_empty.json` — synthetic `jobCount=0` board.
- `listing_short.json` — synthetic shortfall (`jobCount=7`, 6 jobs) driving
  the sitemap fallback.
- `listing_globex.json`, `board_globex.html` — synthetic second tenant
  (`globex`, domainId 777) with populated INR monthly salary fields.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status. SHA-256 hashes live in the Family E
evidence pack.
