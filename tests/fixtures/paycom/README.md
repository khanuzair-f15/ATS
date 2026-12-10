# Paycom fixtures

Sanitized derivatives of live captures from 2026-12-09 (clientkey
`A788E9149584A29CC3C9063638C19D47`, honest UA, M10 bounds):

- `detail.html` — real JobPosting JSON-LD from portal job 628056
  (description truncated; responsibilities/qualifications dropped).
- `detail2.html` — derived second job (id 628057) from the same JSON-LD
  shape; labelled derived, not a capture.
- `sitemap.xml` — SPEC-SHAPED, NOT a capture: the live sitemap route
  answered 404-empty on the sample tenant (2026-12-09 probe), so the
  urlset shape follows the sitemap protocol + verified portal URL
  pattern. Enumeration stays DOCUMENTED until a tenant sitemap verifies.
- `board_not_exist.html` — verbatim wrong-clientkey body (measured).
- `detail_no_ld.html` — portal shell without JobPosting JSON-LD
  (nonexistent-job shape, measured: 200 + no JSON-LD).

No credentials or personal data. Live verification ledger:
`integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/`.
