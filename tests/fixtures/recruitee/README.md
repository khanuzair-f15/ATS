# Recruitee offers fixtures

Sanitized live captures of the public Recruitee Careers Site API, taken
2026-12-07 (IST) with a plain unauthenticated GET:

| Tenant | URL | HTTP | Offers at capture | Fixture |
|--------|-----|------|-------------------|---------|
| vandebron | `https://vandebron.recruitee.com/api/offers/` | 200 | 13 | `vandebron.json` (offers 2848612, 2828867) |
| helloprint | `https://helloprint.recruitee.com/api/offers/` | 200 | 9 | `helloprint.json` (offers 2824761, 2844477) |

`empty.json` is the documented empty-board shape `{"offers": []}` (a tenant
with nothing published returns this, not an error; a non-customer subdomain
returns 404 — `recruitee.recruitee.com` returned 404 at capture time).

## Sanitization

Capture-derived, not byte-verbatim:

- Only connector-relevant keys kept (identity, title, classification,
  location, work-mode booleans, salary, URLs, timestamps, description,
  requirements). Application-form plumbing (`open_questions`,
  `dynamic_fields`, `options_*`, `translations`, `sharing_*`, …) dropped.
- `mailbox_email` dropped; email addresses inside descriptions replaced.
- `locations[]` trimmed to name/city/state/country fields (street address
  and postal code dropped).
- `description` / `requirements` truncated to ~420 characters.

## Protocol evidence (verified live 2026-12-07)

- `GET https://{company}.recruitee.com/api/offers/` — no auth, JSON
  `{"offers": [...]}`, single response with all published offers, no
  pagination parameters; full description HTML rides along in the list.
- Offer fields observed (56 keys live): `id` (int), `guid`, `slug`,
  `title`, `company_name`, `department`, `category_code`,
  `employment_type_code` (e.g. `fulltime_permanent`, `fulltime_fixed_term`,
  `freelance`), `tags`, `status`, `city`, `state_name`, `state_code`,
  `country`, `country_code`, `location` (formatted string), `locations[]`,
  `remote` / `hybrid` / `on_site` booleans, `salary`
  `{min, max, period, currency}` with string amounts when populated
  (e.g. `{"min": "2750", "max": "2950", "period": "month", "currency": "EUR"}`)
  and nulls otherwise, `careers_url`, `careers_apply_url` (may point at a
  custom careers domain while the API stays on `*.recruitee.com`),
  `description` / `requirements` HTML (requirements often null),
  `created_at`, `published_at`, `updated_at`, `close_at` formatted
  `YYYY-MM-DD HH:MM:SS UTC`.
- Auth/rate limits: the careers-site surface is documented as not requiring
  authorization; no rate-limit headers observed. Recruitee documentation
  notes an `X-Careers-Sites-Token` requirement for this API from
  2027-02-10 — re-verify before relying on unauthenticated access after
  that date. The separate token-gated ATS API (`api.recruitee.com`) is not
  used by this connector.
