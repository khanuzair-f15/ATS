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
- `search_page1.xml` / `search_page2.xml` / `search_probe_empty.xml`
  split the same three jobs across two windows plus the terminating
  empty probe (synthetic paging shape per the spec's loop).
- `search_empty.xml` is synthetic: `<total>0</total>` with no jobs is
  a valid complete empty listing.
- `search_short.xml` / `search_probe_short.xml` are synthetic: total 5
  with only 2 jobs delivered, exercising the incomplete path.
- `not_ejobsite.html` is synthetic: a 200 HTML response at the search
  URL, exercising the self-hosted variance probe.

Dated captures document the 2026-12-07 payload shape only; they do not
prove current live behaviour. Live verification (including per-tenant
robots and paging-window semantics on a non-demo board) is the
coordinator's M10 step.
