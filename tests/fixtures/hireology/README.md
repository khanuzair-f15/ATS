# Hireology fixtures

Sanitized live-shape derivatives of the 2026-12-07 discovery captures
(careers.hireology.com board HTML + sitemap index + JobPosting
JSON-LD detail). Identifiers are synthetic; structure follows the
verified shapes: canonical board link, `/{org}/{jobId}/description`
card anchors, sitemapindex → urlset detail URLs, JSON-LD with
UUID identifier secondary to the numeric URL jobId.

- `listing_page1.html` — board page with two cards (one child org).
- `listing_empty.html` — validated board, zero cards.
- `listing_wrong_board.html` — canonical names a different board (T1).
- `sitemap_index.xml` / `sitemap_1.xml` — agreeing sitemap set.
- `sitemap_1_mismatch.xml` — sitemap lists one extra job (incomplete).
- `detail_1001.html` — JobPosting JSON-LD detail.
