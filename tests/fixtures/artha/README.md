# Artha fixtures

Purpose: pin the Artha enumeration shape (root sitemap index,
`/jd/{n}/sitemap.xml` shards, empty-shard exhaustion,
`/job-detail/{slug}(-{id})` ids) for
`tests/connectors/test_artha.py`.

Provenance: sitemap fixtures derived 2026-12-09 from bounded
shape-probe captures of demo.arthajobboard.com. The live detail
route is bot-blocked (403 to the honest user-agent,
ERR-D-2026-028), so `detail_spec_derived.html` is built from the
discovery spec's browser-extracted field evidence and is labelled
spec-derived — it is not a live capture.

Files:

- `sitemap_index.xml` — captured root index (main/jd/company/blog
  shards).
- `jd1.xml` — urlset trimmed to 2 numeric-suffix ids (7 digits)
  + 2 slug-only ids (`-0-year`).
- `jd2_empty.xml` — captured empty urlset (exhaustion signal).
- `detail_blocked.html` — first 2 KB of the captured 403 body.
- `detail_spec_derived.html` — spec-derived detail page (h1,
  INR salary range, Work From Anywhere marker,
  article:published_time).

Numeric-id rule (measured 2026-12-09): real ids are 7–8 digits;
shorter trailing digits are slug content, so only a ≥6-digit
suffix is the external id. Regeneration: `make_fixtures.py` in the
D-D evidence work dir (2026-12-09).
