# Zoho Recruit fixtures

`listing.json` and `detail.json` derive from the live unauthenticated
captures read on 2026-12-07
(`GET https://sociowash.zohorecruit.com/recruit/v2/public/Job_Openings?pagename=Careers`,
145,023 bytes, 52 jobs; detail for id `414709000017774002`, 15,642
bytes). The stored samples are truncated at 4 KiB, so the fixtures are
sanitized reconstructions: envelope shape (`code`, `data`, `info` with
`page_name`, `fields`, `facets`), job key set, ids, titles, `$url` /
`$appy_url` values, `Date_Opened` format and the `info` field/facet
lists are copied from the visible sample bytes and the verification
log's parsed `info`; description bodies are shortened to one-liners and
the listing is reduced to two jobs (the second job's title/id are
sample-verified; its remaining field values are synthetic but
shape-faithful, including a `Remote_Job: true` case and a listing entry
without `Job_Description` to pin the detail-required path).

`robots_disallow.txt` is the captured tenant `robots.txt` verbatim
(920 bytes): `Disallow: /` with an Allow list covering `/jobs/*` only —
the JSON route is disallowed, which is the U-D3 gate. `robots_allow.txt`
is synthetic and exists only so fixture tests can exercise the allowed
path. `empty.json` is synthetic: a well-formed empty `data` array with a
matching `page_name`.

Dated captures document the 2026-12-07 payload shape only; they do not
establish current vacancy status. Live verification is deferred under
U-D3 (2026-12-08): these fixtures pin the consumed contract for the
future bounded M10 verification to confirm or correct. SHA-256
manifest: see the Wave 1b Zoho evidence pack
(`integration/evidence/remaining67-wave1b-2026-12-08/fixtures-zoho/`).
