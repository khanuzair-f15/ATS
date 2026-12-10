# Teamtailor fixtures

Derived from the captured live shape in
`platform-api-discovery-2026-12-07/samples/teamtailor/listing_sample.json`
(verified tenant `career.teamtailor.com`, 17 items, single page,
2026-12-07): feed keys `{version,title,home_page_url,feed_url,items}`,
item keys `{id,title,url,date_published,content_html,_jobposting}`,
`_jobposting` keys `{@context,@type,title,description,identifier,
datePosted,employmentType,directApply,hiringOrganization,jobLocation}`.

- `feed_page1.json` — item 1 is the captured live item (id
  `6c05907f-…`, url `…/jobs/8845258-…`) with `content_html` trimmed;
  item 2 is shape-derived (remote + salary variants the spec records
  as present in the corpus). `next_url` added to exercise the chain
  (multi-page behaviour is documented-shape until live-verified).
- `feed_page2.json` — terminal page; repeats item 1 verbatim
  (cross-page duplicate accounting) plus one shape-derived item
  (multi-location, country-object variant).
- `feed_empty.json` — valid empty board shape (T2).

No live content beyond the discovery capture is reproduced; invented
items use the captured field shapes only and are labelled
shape-derived, never presented as captured evidence.
