# Exenzo fixtures

Sanitized live-shape derivatives of the 2026-12-07 discovery captures
(`samples/jobboardsoftwarecom/`, greenjobs.nl): Nuxt SSR listing pages
with `<nuxt-link to="/en/job/{slug}">` cards, `?page=N` pagination,
and a detail page whose JobPosting JSON-LD reproduces the verified
sample keys (UUID identifier, hiringOrganization, jobLocation,
datePosted, validThrough). Bodies are trimmed derivatives, not raw
captures; the discovery samples were ~4 KB truncations.
