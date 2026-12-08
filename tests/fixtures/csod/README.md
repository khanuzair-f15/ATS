# CSOD fixtures

Sanitized derivatives of the 2026-12-07 discovery captures
(`platform-api-discovery-2026-12-07/samples/csod/`): the careersite home
shape (`csod.context` with corp, anonymous JWT, `endpoints.cloud`,
culture) and the cloud search shape (`{status, data: {totalCount,
requisitions[]}}`, requisition keys `requisitionId`,
`postingEffectiveDate`, `postingExpirationDate`, `displayJobTitle`,
`locations[{city, country}]`, `externalDescription`) are retained;
employer description text is replaced with synthetic one-liners and the
JWT is a fixture string, never a real token.

- `home.html` — valid bootstrap (corp `acme`, cloud
  `https://us-galaxy.api.csod.com/`, culture 1/en-US).
- `home_no_token.html` — synthetic: empty token (hard-failure trap).
- `home_evil_cloud.html` — synthetic: cloud base off the `*.api.csod.com`
  pattern (bootstrap-URL trust trap).
- `home_corp_mismatch.html` — synthetic: bootstrap corp ≠ URL corp
  (wrong-tenant trap).
- `search_page1.json` — synthetic 3-requisition board, `totalCount=3`.
- `search_multipage1.json` / `search_multipage2.json` — synthetic
  30-requisition board across two 25-sized pages (ids 1000–1029).
- `search_empty.json` — synthetic validated empty board (`totalCount=0`).
- `detail.json` — synthetic documented-`jobDetails` shape used only for
  the missing-description fallback path; the endpoint itself is
  DOCUMENTED, not separately verified in discovery.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status.
