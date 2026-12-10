# Gem fixtures

Sanitized derivatives of the 2026-12-07 discovery captures in
`integration/evidence/platform-api-discovery-2026-12-07/samples/gemcom/`
(board slug `gem`, 1 live job). Structural fields (ids, extIds, titles,
URLs, location/employment enums, timestamps, counts) are retained from the
captures; employer-authored description text is replaced with synthetic
one-liners. Capture date: 2026-12-07. Dated captures document the
2026-12-07 payload shape only.

- `gem_board.json` — REST `job_posts/` array. Job 1 keeps the captured
  extId `am9icG9zdDoxt66pB6mvVDH0kCIS4bLF` and the GraphQL-captured title
  "Engineering Manager (AI Products)"; jobs 2–3 are synthetic structural
  rows covering `remote` and `in_office`. The REST capture was truncated
  at 4 KB inside job 1's `content`, so fields after `content` in the
  object (per the spec field mapping) are reconstructed, not transcribed.
- `gem_empty.json` — synthetic empty array (legit-empty oracle case).
- `gem_error_payload.json` — **constructed**: unknown-slug REST behaviour
  was not probed in discovery (named gap). This fixture pins only that a
  200 non-array body is never read as an empty board.
- `graphql_board.json`, `graphql_board_null.json`, `graphql_count_*.json`
  — spec-derived batch shapes (`jobBoardExternal`, `jobPostings` count).
  The discovery GraphQL listing capture timed out with no body, so these
  shapes come from the spec's named operations/fields, not a transcript.
- `graphql_detail.json` — `oatsExternalJobPosting` shape from the
  successful 2026-12-07 detail capture (id/title retained, description
  and compensation text synthetic one-liners preserving the captured
  $242,000–$262,000 range as text).
- `graphql_detail_null.json` — documented not-found shape (posting null).
