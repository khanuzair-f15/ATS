# Breezy HR fixtures

Fixture shapes were verified on 2026-12-07 against a live public board
(`GET https://reiss.breezy.hr/json`, unauthenticated) and Breezy's developer
documentation. All values are synthetic (fictional tenants `atlas`/`beacon`);
no employer-authored copy, IDs, or URLs from the live capture are retained.
The live listing confirmed: a JSON array of published positions with `id`
(12-char hex string), `friendly_id` (`{id}-{slug}`), `name`, `url`
(`https://{tenant}.breezy.hr/p/{friendly_id}`), `published_date` (ISO 8601),
`type` (`{id, name}`), `location` (`{id, country: {name, id}, state?: {id,
name}, city, primary, is_remote, name}`), `department` (string, may be `""`),
`salary` (free text, may be `""`), `company` (`{name, logo_url, friendly_id,
isMultipleLocationsEnabled}`), and `locations`. The listing carries no
`description`; a live position page confirmed the full description is present
there, and public documentation places it in the schema.org `JobPosting`
JSON-LD `description` with a `div.description` block as the page-rendered form.

| File | Purpose |
|------|---------|
| `atlas.json` | Synthetic listing in the live-observed shape: named location, remote position, composed location |
| `beacon.json` | Variant shapes: `friendly_id`-only identity, `title` fallback, listing `description`, string `location`/`type`/`company`, structured `salary` object, `updated_date` |
| `detail.html` | Position page with `JobPosting` JSON-LD plus a `div.description` fallback that must not win |
| `detail_div.html` | Position page with only the `div.description` block |
| `atlas_list/` | Capture/replay case (manifest/request/response) over `atlas.json`; hashes verified by `tools.replay` |

Sanitization: the live board was read only to confirm field names, types, and
the absence of `description` in the listing. Every committed value was
invented for these fixtures. Source links and dates document the 2026-12-07
shape verification — they do not establish current vacancy status.
