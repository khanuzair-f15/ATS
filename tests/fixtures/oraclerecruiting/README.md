# Oracle Recruiting test fixtures

Sanitized, trimmed captures from the bounded 2026-12-08 probe of the
public Marriott Candidate Experience site (`ejwl.fa.us2.oraclecloud.com`,
site `CX`) plus synthetic payloads built in `test_oraclerecruiting.py`. Public
listing data only; no credentials, cookies, or personal data.

- `sites.json` — `recruitingCESites` shape (site-validation gate, T1).
- `listing_facets_shape.json` — `recruitingCEJobRequisitions` envelope
  with `categoriesFacet` / `organizationsFacet` / `workplaceTypesFacet`
  / `locationsFacet` value lists and one requisition row (A15 shape pin).
