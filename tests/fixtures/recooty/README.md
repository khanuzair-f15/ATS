# Recooty fixtures

Sanitized live-shape derivatives of the 2026-12-07 discovery
captures (tenant listing HTML + platform sitemap). Structure
follows the verified shapes: canonical tenant link, job links
`/{tenant}/{job-slug}-{code}`, platform-wide sitemap urlset.
Detail structure was INFERRED in discovery (detail fetches timed
out); `detail_le116.html` follows the indexed-page shape and is
labelled inferred until live verification pins it.

- `listing.html` — two jobs.
- `listing_empty.html` — validated tenant, zero jobs.
- `sitemap.xml` — agreeing sitemap set (+ one other tenant).
- `sitemap_mismatch.xml` — sitemap lists one extra job.
- `detail_le116.html` — inferred detail shape.
