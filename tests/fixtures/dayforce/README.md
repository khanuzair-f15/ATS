# Dayforce fixtures

Sanitized derivatives of live captures from 2026-12-09 (tenant
`diversified/CANDIDATEPORTAL`, honest UA, M10 bounds):

- `board.html` — minimal Next.js shell carrying the real dehydrated
  `site-info` query (trimmed to identity fields).
- `search_page.json` — real search response trimmed to 3 postings
  (`maxCount` adjusted to 3 for the single-page proof; descriptions
  truncated). Posting shapes verbatim.
- `search_p1.json` / `search_p2.json` — two-page walk derived from the
  same capture (fourth id synthesized by offset; labelled derived).
- `detail.html` — real SSR detail dehydrated `jobs` query (job 21456),
  content fields truncated.
- `csrf.json` — CSRF token shape (value replaced).

No credentials, cookies, or personal data. Live verification ledger:
`integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/`.
