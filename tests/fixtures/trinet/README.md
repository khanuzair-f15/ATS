# TriNet fixtures

Sanitized live-shape derivatives of the 2026-12-07 discovery
captures (company 17298 listing + detail HTML). Structure follows
the verified shapes: "Careers at {name}" title branding, job links
`/companies/{id}-{slug}/jobs/{jobId}-{slug}`, detail H1 + body
description with prose-only location/salary/type.

- `listing_page1.html` — two jobs + pagination link.
- `listing_page2.html` — final job.
- `listing_empty.html` — branded company, zero jobs.
- `listing_wrong_company.html` — no company branding (T1 trap).
- `detail_94923.html` — detail body (prose salary stays unpromoted).
