# ApplicantPro core fixtures

Sanitized derivatives of the 2026-12-07 discovery captures in
`integration/evidence/platform-api-discovery-2026-12-07/samples/applicantpro/`
(tenant `skullcandy`, domainId 7065, organizationId 5319). Structural fields
(ids, titles, locations, dates, URLs, flags, counts) are retained from the
captures; employer-authored text (`displayText`, detail `description`) is
replaced with synthetic one-liners. The captured detail sample truncates at
4 KiB inside the description string, so `detail_4242640.json` keeps the
verified head fields (`id`, `title`, `city`, `benefits`, `description`) with
synthetic description text; any detail fields beyond the truncation point
are not represented and not consumed by the connector.

- `listing.json` — capture derivative: `jobCount=2`, 2 jobs (4242640, 4242491).
- `detail_4242640.json` — detail for job 4242640 (synthetic description).
- `detail_4242500.json` — synthetic fallback detail (benefits populated).
- `board.html` — minimal board page carrying the captured
  `courierCurrentRouteData` block (`domain_id` 7065) plus a decoy
  `api_key = "fixture-not-a-secret"` proving the connector never reads it.
- `board_componentdata.html` — spec-shape variant (`componentData.domainId`).
- `feeds_index.xml` — capture derivative: 12 tenant sitemap entries.
- `sitemap.xml`, `sitemap_extra.xml`, `sitemap_short.xml`,
  `sitemap_empty.xml` — synthetic tenant sitemaps in the spec's
  `/jobs/{id}.html` shape (no per-tenant sitemap capture exists for this
  tenant; the feeds index naming `job_site_map.xml` is the verified part).
- `listing_empty.json` — synthetic `jobCount=0` board.
- `listing_short.json` — synthetic shortfall (`jobCount=3`, 2 jobs) driving
  the sitemap fallback.
- `listing_acme.json`, `board_acme.html`, `sitemap_acme.xml` — synthetic
  second tenant (`acme`, domainId 1234) with populated salary fields and
  `workplaceType: "Hybrid"`, neither observed in the sampled tenant.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status. SHA-256 hashes live in the Family E
evidence pack.
