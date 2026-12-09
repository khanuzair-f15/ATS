# Avature fixtures

Shapes derived from the discovery samples
(`platform-api-discovery-2026-12-07/samples/avature/`) and the
2026-12-09 live re-verification of `bloomberg.avature.net/careers`
(total text "1-12 of 299 results", two anchors per job — title link
then "Apply" — pagination offsets stepping by distinct-job count,
detail label/value divs `article__content__view__field__label` /
`__value`, `h2` "Description & Requirements", `og:title` carrying
the job title while `h1` is the portal brand, no JSON-LD on that
tenant). Bodies here are synthetic miniatures of those shapes, not
captured payloads.

- `listing_page.html` — SearchJobs page 1: portal/wizard meta,
  "1-3 of 7 results", three jobs with title + Apply anchors.
- `listing_terminal.html` — terminal SearchJobs page (markers, no
  job links) for the empty-board / terminal-page contract.
- `detail_labelvalue.html` — JobDetail with label/value fields and
  a headed description block (verified-tenant shape).
- `detail_jsonld.html` — JobDetail with a complete JobPosting
  JSON-LD block (documented on other tenants).
- `robots_allow.txt` — verified-tenant robots shape (Allow portal,
  Disallow `*qtvc=*` tracking URLs).
- `robots_disallow.txt` — portal-disallowing robots variant.
