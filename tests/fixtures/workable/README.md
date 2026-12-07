# Workable widget fixtures

`huggingface.json` and `careers.json` are sanitized derivatives of live
unauthenticated captures of
`GET https://apply.workable.com/api/v1/widget/accounts/{account}?details=true`
read on 2026-12-07 (accounts `huggingface`, 9 jobs live, and `careers`,
Workable's own board, 1 job live). Structural fields (shortcodes, titles,
dates, departments, locations, URLs, flags) are retained from the capture;
employer-authored account and job description text is replaced with synthetic
one-liners. The captured subset keeps three Hugging Face jobs covering the
location variants seen live: visible city/region/country, and a country-only
job whose single location is `hidden: true` with `region: null`. The careers
job covers `telecommuting: false` with `published_on` later than
`created_at`, and `code`/`education` as JSON null.

`empty.json` is synthetic: an account with no published jobs answers HTTP 200
with an empty `jobs` list (observed on live empty boards). `malformed.json`
is synthetic: a job entry missing its `shortcode`.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status.
