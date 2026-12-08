# Polymer fixtures

Sanitized derivatives of the live unauthenticated captures of
`GET https://api.polymer.co/v1/hire/organizations/fleet-robotics/jobs` and
`GET .../jobs/36077` read on 2026-12-07 (samples under
`integration/evidence/platform-api-discovery-2026-12-07/samples/polymer/`,
detail truncated at 4 KB there). Structural fields (ids, `hash_id`,
titles, locations, `remoteness_pretty`, timestamps, `job_post_url`, the
`meta` envelope) follow the captures; the detail description text is
replaced with a synthetic one-liner plus a script tag that sanitization
must drop.

`page1.json`–`page2.json` form one synthetic multi-page board
(`meta.total` 3): a full first page (`is_last` false, `next_page` 2) and a
partial final page (`is_last` true, `next_page` null), covering
`salary_pretty` null and free-text, `remoteness_pretty` Hybrid/Remote/null,
and the composed-location fallback when `display_location` is null.
`detail.json` adds the detail-only fields (`description`, `department`,
`kind`, `questions`, `archived_at`,
`job_application_description_url`). `empty.json` is synthetic:
`total` 0, `is_last` true, organization identified. `malformed.json` is
synthetic: an item missing `job_post_url`.

Slug-discovery evidence (recorded, not automated): the verified slug
`fleet-robotics` came from the employer board URL
`jobs.polymer.co/fleet-robotics`; the Public API has no organization
enumeration endpoint (documented absence, 2026-12-07 spec). Dated captures
document the 2026-12-07 payload shape only; they do not establish current
vacancy status.
