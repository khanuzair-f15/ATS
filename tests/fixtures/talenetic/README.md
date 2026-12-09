# Talenetic fixtures

Purpose: pin the Talenetic spec route shape (`/jobs?page=N` pager,
`/job/{slug}-{id}` JobPosting JSON-LD detail, sitemap cross-check)
for `tests/connectors/test_talenetic.py`.

Provenance: derived 2026-12-09 from bounded shape-probe captures of
nurses.co.uk. That tenant measured **Jobiqo-powered** (`<meta
name="owner" content="jobiqo">`), so these fixtures carry
route-shape evidence only — they are not evidence of a live
Talenetic tenant (error register ERR-D-2026-027). The connector's
competitor-fingerprint guard rejects the unmodified listing fixture
(`listing_page1.html`); `listing_page1_no_fingerprint.html` is the
same capture with the fingerprint meta removed so the walk tests
can exercise the route shape.

Files:

- `listing_page1.html` — page-1 job anchors + Jobiqo owner meta
  (guard test).
- `listing_page1_no_fingerprint.html` — same anchors, meta removed.
- `listing_page2.html` — page-2 anchors (disjoint ids).
- `listing_empty.html` — terminating empty page (derived).
- `sitemap_index.xml` — captured sitemap index (`?page=` children).
- `sitemap_page1.xml` — urlset with pager ids + 2 sitemap-only ids.
- `sitemap_page2.xml` — empty urlset.
- `detail_jobposting.html` — canonical + JobPosting JSON-LD blocks
  from the captured detail page (Assessment Nurse 186213).

Regeneration: `make_fixtures.py` in the D-D evidence work dir
(2026-12-09). Limitations: JSON-LD keys beyond the captured sample
(identifier/url/jobLocationType) are handled defensively but not
fixture-pinned.
