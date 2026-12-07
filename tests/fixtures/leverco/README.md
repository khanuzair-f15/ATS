# Lever fixtures

`leverdemo.json` is **live-captured 2026-12-07** from the public, unauthenticated
`GET https://api.lever.co/v0/postings/leverdemo?mode=json` (HTTP 200, bare JSON
array, 10 postings at capture time), then sanitized and reduced to 3 postings
covering the workplace/salary variants: `hybrid` with `salaryRange`, `remote`
without, and `unspecified` with no commitment.

Sanitization: employer-authored text fields (`description`, `descriptionPlain`,
`descriptionBody`, `descriptionBodyPlain`, `opening`, `openingPlain`,
`additional`, `additionalPlain`, `salaryDescription*`, and `lists[].content`)
were replaced with synthetic text and `lists[].text` headings with synthetic
section labels; list counts were preserved. Structural fields (`id`, `text`,
`categories`, `createdAt`, `workplaceType`, `salaryRange`, `country`,
`hostedUrl`, `applyUrl`) are verbatim from the capture. The raw capture is not
committed.

Also verified live at capture time: an unknown site returns HTTP 404 with
`{"ok": false, "error": "Document not found"}`.

| File | Purpose |
|------|---------|
| `leverdemo.json` | Live-captured, sanitized — 3 postings |
| `empty.json` | Empty board (`[]`) — a valid complete listing |
| `malformed.json` | Derived from the capture — second posting has a string `salaryRange.min` |
