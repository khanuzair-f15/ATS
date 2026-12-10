# Eightfold fixtures

Sanitized derivatives of the 2026-12-07 discovery captures in
`integration/evidence/platform-api-discovery-2026-12-07/samples/eightfoldai/`
(tenants `netapp.eightfold.ai`, v2, count 336; `qualcomm.eightfold.ai`,
PCSX, count 2023). Structural fields (ids, titles, locations, timestamps,
enums, URLs, counts) are retained where the capture shows them;
employer-authored description text is replaced with synthetic one-liners.
Capture date: 2026-12-07. Dated captures document the 2026-12-07 payload
shape only.

- `pcsx_p1.json` — PCSX search page 1: the 6 fully visible captured
  qualcomm rows (ids/titles/locations/timestamps retained) plus synthetic
  rows covering `hybrid`, `remote`, `remote_local`; `count` set to 23 so
  `pcsx_p2.json`/`pcsx_p3.json` (synthetic) complete a 3-page walk. The
  captured count was 2023.
- `pcsx_403.json` — the captured v2-on-PCSX detection body, verbatim.
- `robots_qualcomm.txt` — captured robots.txt (Allow `/api/apply`,
  `/api/pcsx`, `/careers`; sitemap carries `domain=qualcomm.com`).
- `v2_p1.json` — v2 list page 1 for netapp. The capture was truncated at
  4 KB inside the branding block, before `positions`; rows are therefore
  built from the v2 detail capture's field set plus the spec field
  mapping, with `count=336` and `branding.companyName="NetApp"` from the
  capture/verification log. Row 1 reuses the captured detail identity.
- `detail_v2.json` — v2 detail for id 446715649182: captured structural
  fields retained, `job_description` replaced with a synthetic one-liner.
