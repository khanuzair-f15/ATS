# eJobSite fixtures

Sanitized derivatives of the 2026-12-07 discovery capture in
`integration/evidence/platform-api-discovery-2026-12-07/samples/ejobsitesoftwarecom/`
(the stored `listing_sample.json` is XML despite its name).

Instance represented: the vendor demo tenant
**ejobsitesoftware.com/jobboard_demo**, verified by an unauthenticated
`POST /jobboard_demo/app/search/` (`act=search`, `start_index=0`)
answering 200 `text/xml` with `<total>18</total><start>1</start><end>18</end>`
(18,788 bytes; first attempts timed out at 20 s, a 45 s retry
succeeded). Only the demo instance was sampled; a second synthetic
host (`jobs.example.com`) appears in discovery tests only.

- `search_all.xml` keeps jobs 8138/8139/8142 structural fields (ids,
  titles, companies, places, salaries, URLs, 1999 placeholder
  timestamps, duplicated `<industry>` elements) from the capture with
  totals rescaled to 3; descriptions are synthetic one-liners and the
  tokenized `apply_url` query strings are replaced with `SANITIZED`.
- `search_page1.xml` / `search_page2.xml` split the same three jobs
  across two windows. `search_probe_empty.xml` is the terminating
  empty probe in the live shape measured 2026-12-08 (D8 Packet 4,
  defect D8-E1): 173 bytes, `<status>success</status>` + `<total>`
  only, no `<start>`/`<end>` elements and no `<job>` records —
  byte-shape-identical to the captured demo response
  (`probe-ejobsite/parse-failure-demo-si18.xml`, total rescaled
  18 → 3). The earlier synthetic start/end-carrying probe is kept
  as `search_probe_empty_windowed.xml` (second case).
- `search_empty.xml` is the same live empty-window shape with
  `<total>0</total>`: a valid complete empty listing.
- `search_short.xml` / `search_probe_short.xml` are synthetic: total 5
  with only 2 jobs delivered, exercising the incomplete path.
- `not_ejobsite.html` is synthetic: a 200 HTML response at the search
  URL, exercising the self-hosted variance probe.

Dated captures document the payload shape only; they do not prove
current live behaviour. The D8 probe (2026-12-08) proved the FULL
paging arithmetic on the vendor demo at protocol level; FULL-capable
status still requires the same proof on a real board (D08-02), and
demo-only evidence caps the label at DOCUMENTED.
