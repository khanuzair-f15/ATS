# PageUp fixtures

Sanitized live-shape derivatives of the 2026-12-07 discovery
captures (instance 1220 listing + detail HTML). Structure follows
the verified shapes: `PU.Jobs.source` instId script, job links
`/{instance}/cw/{lang}/job/{jobno}/{slug}`, `?page=N&page-items=20`
pagination, detail H1 + Job no + Work type + Advertised date.

- `listing_page1.html` — two jobs + next-page link.
- `listing_page2.html` — final job, no further pagination.
- `listing_empty.html` — validated instance, zero jobs.
- `listing_wrong_instance.html` — instId mismatch (T1 trap).
- `detail_494134.html` — detail page body.
