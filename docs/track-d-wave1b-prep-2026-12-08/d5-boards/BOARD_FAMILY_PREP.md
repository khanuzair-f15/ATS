# D5 — Multi-Instance Job-Board Systems Preparation (JI-PROMPT-2026-12-08-07)

**Assignment:** Track D D5, research/preparation only — no code, no live
requests, no pushes. **Baseline:** 26 implemented / 52 outstanding of fixed
78 (Wave 1a preserved at remote `ji-2026-12-08-03-remaining67` @
`200bd4c6…`, per prep README). **Scope:** 9 outstanding S12 board-engine
platforms — Artha, JBoard.io, Job Boardly, Jobiqo, JobMount, JobBoardHQ,
jobboardsoftware.com (Exenzo), Nodex, Talenetic. Niceboard + SmartJobBoard
are D3 feed scope (seam in §2). WP Job Manager / JobKit / eJobSite are
implemented (Wave 1a) and used as patterns only.

**Skills:** @ponytail, @karpathy-guidelines,
@evidence_labelled_engineering_reports — all available, read before work.
No skill unavailable.

**Sources:** discovery evidence
`integration/evidence/platform-api-discovery-2026-12-07/` (specs cited per
platform below; `platform_api_matrix.csv` rows read 2026-12-08);
`remaining67-2026-12-08/waves-feasibility/WAVES_FEASIBILITY.md` §§2–4;
review `jobindex-remaining67-review-2026-12-08.md` §§2/8–10; Wave 1a
Family D evidence pack (`remaining67-wave1a-2026-12-08/family-d/README.md`)
and bounded live-verification ledger
(`remaining67-wave1a-2026-12-08/live-verification/README.md`); connector
code read in `repo-ji03-connectors` (`base.py`, `parsing.py`, `jobkit.py`,
`wpjobmanager.py`, `db/url_policies.py`). All platform facts below are
2026-12-07 discovery evidence unless labelled otherwise; endpoint liveness
today is **not measured** (no live requests in this assignment).

## Verdict summary

| Platform | Oracle (label) | Engine fit | Readiness | Single next action |
|---|---|---|---|---|
| JBoard.io | FULL-conditional (jobs sitemaps exhausted + 100% detail) — **pass** (basis) | Shared sitemap+JSON-LD, direct | 1 — build first | Wave 3 prompt approval |
| Job Boardly | FULL-conditional (sitemap + 100% detail) — **pass** (basis) | Shared sitemap+JSON-LD, direct | 1 — build first | Wave 3 prompt approval |
| Jobiqo | FULL-conditional (pager termination + sitemap + 100% detail) — **pass** (basis) | Shared engine + pager walker | 2 | Wave 3 prompt approval |
| Nodex | FULL-conditional (sitemap set == collected AND search total) — **pass** (basis) | Shared engine + total cross-check | 2 | Wave 3 prompt approval |
| Talenetic | FULL-conditional (pager exhaustion AND sitemap set) — **partial** (attribution INFERRED) | Shared engine + pager walker | 3 | Confirm attribution on a 2nd tenant at M10 |
| Exenzo | PARTIAL (pagination exhaustion + drift check; no sitemap/total) — **pass** as PARTIAL | Pager walker + JSON-LD; nuxt-link extraction | 3 | Wave 3 prompt approval (PARTIAL closures permanent unless a total appears) |
| JobMount | FULL-conditional (displayed totals + sitemap set) — **pass** (basis) | Sitemap walker + HTML detail parser (no JSON-LD) | 4 | Template-sensitivity fixtures from sample |
| Artha | FULL-conditional enumeration; detail **blocked** (403 honest UA) | Sitemap-shard walker; detail parser unbuilt | 5 — enumeration prep only | Uzair/policy decision: compliant detail fetch arrangement |
| JobBoardHQ | **NOT closure-eligible** (500 cap; employer enumeration unproven) — **fail** for FULL | Extraction-only PARTIAL; postback paging | 6 — last | Employer-enumeration route research (own authorization) |

Honest ceilings (from D2, **estimated**): 7 of these 9 can reach
live-verified with FULL-conditional closures; Exenzo caps at PARTIAL
closures; JobBoardHQ extraction-only with closures forbidden; Artha caps
at DOCUMENTED/enumeration-only until its fetch arrangement exists.

## 1. Shared board engine — what Wave 1a proved, what D5 reuses

Wave 1a's three board engines (Family D pack + live ledger) established
the patterns D5 builds on. Reuse verdicts:

1. **Sitemap walker — reuse, generalize once (pass).** JobKit's
   `_sitemap_jobs` (`jobkit.py:176-221`) already implements the hard
   parts: sitemap-index following with an on-host constraint (index child
   or job URL leaving the tenant host → `ConnectorParseError`, never
   complete), bounded XML parsing via `parse_xml_bounded`
   (`parsing.py:115`), duplicate-ID rejection, `(url, lastmod)` capture,
   and a sitemap-count cap (`_MAX_SITEMAPS`). Live-verified on
   rails.jobkit.io: sitemap ID set == `/jobs.json` ID set (11 == 11).
   D5 generalization needed (small, coordinator-owned): shard/range
   variants — JBoard `sitemap-jobs-{n}.xml` until 404/empty, Artha
   `/jd/{n}/sitemap.xml` shards, Niceboard range-style
   `job_sitemap_details.xml?start_id&finish_id` (D3 seam, §2) — and a
   URL-pattern → external_id extractor per engine. The walker returns
   `id → (canonical_url, lastmod)` exactly as JobKit's does.
2. **Set-equality oracle harness — reuse (pass).** JobKit's FULL proof
   (sitemap count = `total_expected`; missing IDs resolved via detail
   with a bounded cap; surplus IDs make ingestion record incomplete) is
   the template for every D5 FULL-conditional claim below. WP Job
   Manager's header-oracle discipline transfers as a rule: oracle
   evidence absent or inconsistent across pages = parse failure, never
   complete; legit-empty requires positive empty evidence (empty sitemap
   set / zero-job sitemap fetched OK), never a bare 404.
3. **Engine detection distinct from empty — reuse (pass).** WP's
   `NotApiTenantError` (route absent ≠ empty board ≠ fetch failure) is
   the model: each D5 connector gets a capability probe (sitemap shape +
   URL pattern + fingerprint) whose failure raises a not-this-engine
   error, so a wrong-engine tenant can never masquerade as an empty
   board. This matters most for custom-domain engines (JobMount, Nodex,
   Talenetic, Exenzo) where the host alone proves nothing.
4. **Per-instance robots — binding (pass).** Family D recorded robots as
   per-instance for all three Wave 1a engines; WP live check confirmed
   `Crawl-delay: 2` on land8.com. D5 boards carry stricter delays
   (Jobiqo/Talenetic `Crawl-delay: 10` on sampled boards — §4 arithmetic
   makes multi-run detail convergence mandatory there).
5. **Tenant-host URL validation in-connector; ingestion policy pending
   (partial — dependency).** `db/url_policies.py:68-74`: the three
   Wave 1a board engines intentionally have NO platform URL policy;
   tenant-host policy resolution is an ingestion-template change owned by
   the B/E-sequenced template track (DEP-D-2026-12-08-01); ingestion
   fail-closes (`no_url_policy`, `db/ingestion.py:98`) until it lands,
   and connectors validate tenant-host URLs in-connector meanwhile. All 9
   D5 platforms are per-tenant-origin boards and inherit this dependency
   exactly: connectors can be built, fixture-tested and live-verified,
   but ingestion persistence of their postings stays fail-closed until
   the template track lands tenant-host policy resolution. D5 does not
   edit `db/ingestion.py` or `url_policies.py` (coordinator/template
   track owns both; M11).
6. **Detail-budget reality (estimated).** Unlike Wave 1a's three boards
   (all listing-inline descriptions), every D5 platform is
   detail-required for description (JobMount/Exenzo listings carry
   partial fields only). Under the shared 20/run detail budget, a board
   with N live postings converges in ⌈N/20⌉ runs minimum; at
   `Crawl-delay: 10` a 100-posting board needs ≥1,000 s of detail
   fetching spread across runs. FULL closure claims therefore require
   the sitemap set to be stable across the convergence window — the
   set-equality harness must treat mid-convergence sitemap churn as
   incomplete (closes nothing), which JobKit's surplus/missing-ID rules
   already do.

**Engine split (ponytail: build once, parameterise):** one shared
sitemap walker + one JobPosting JSON-LD detail parser serve JBoard,
Job Boardly, Jobiqo, Nodex, Talenetic, Artha (detail pending) and the
D3 pair's FULL path. Engine-specific pieces stay small: pager walkers
(Jobiqo, Talenetic, Exenzo — one parameterized walker, three link
extractors), JobMount HTML detail parser (no JSON-LD), Exenzo nuxt-link
extraction, JobBoardHQ postback paging (extraction-only), Artha shard
discovery. No new fixture format, no discovery automation, no per-board
forks of the walker.

## 2. D3/D5 seam — Niceboard and SmartJobBoard

D3 (feeds, Wave 2) owns Niceboard and SmartJobBoard **feed routes**:
Niceboard `/jobs.rss` (board-dependent, 404 on the AvA sample) and
SmartJobBoard `/rss/` (capped ~50, never FULL alone) as incremental
signals, plus their feed-template acceptance. D5 owns **board-engine
enumeration/detail**: both platforms' FULL proof is the shared
sitemap+JSON-LD engine (D2 §2.2 template 6: "Niceboard + SmartJobBoard
sit in Wave 2 by feed, but their FULL proof is this engine").

Seam rules:

- The shared sitemap walker + JSON-LD parser is built once (D5 Wave 3
  work, or earlier if the coordinator sequences it into Wave 2); D3
  connectors consume it for FULL runs and never re-implement sitemap
  enumeration. RSS-only runs are incremental, never FULL
  (`specs/smartjobboard.md`).
- Niceboard's range-style job sitemap
  (`/sitemaps/jobs/job_sitemap_details.xml?start_id&finish_id`, variant A)
  and `sitemap-jobs.xml` variant B are walker variants D5 specifies;
  D3 owns the RSS cross-check wiring (RSS links ⊆ sitemap set; RSS-only
  links → fetch + flag sitemap lag).
- Detail parsing, apply-URL rules (Niceboard: never store `/clk/` URLs;
  SmartJobBoard: never resolve `/application-redirect/`) and DEP-C-16
  declarations for these two platforms are prepared once — D3 drafts,
  D5 reviews the enumeration/detail halves for engine consistency.
- Neither assignment duplicates the other's acceptance evidence: D3
  proves feed exhaustion/lag honesty; D5 proves sitemap set equality +
  100% detail success.

## 3. Per-platform preparation

Common to all 9 (stated once): tenant key = board host; `external_id`
namespaced by host (`{host}:{id}` pattern from Wave 1a); rate domain =
per instance host, 0.5 rps / concurrency 1 default, per-instance robots
Crawl-delay wins when stricter, stop instance on 403/429, backoff on
429/5xx; honest UA, never spoofed; detail 404 = expired-job
closed-candidate only inside FULL runs; any enumeration/detail failure →
PARTIAL, closes nothing. `permission_basis` for every declaration below:
M23 — 0 classes acknowledged today, derivation not permitted (Track F
acknowledgement reference per Family D precedent); four permissions kept
distinct (bounded live-verification M10 / production extraction NOT
authorized, disabled-by-default / publication approval none /
skill-derivation none). `description_languages`: not measured
(single-language per posting assumed) unless noted.

### 3.1 JBoard.io (`jboardio`) — readiness 1

- **Engine identification (pass, basis):** `sitemap-jobs-{n}.xml` pattern
  in the sitemap index + jboard-tenant assets; detail URLs
  `/jobs/{numeric_id}-{slug}` (`specs/jboardio.md`). Probe: index locs
  contain a jobs sitemap; absence → not-this-engine error.
- **Enumeration:** sitemap index → `sitemap-jobs-{n}.xml` n=1,2,… until
  404/empty. RSS `/rss/jobs` only where the board's robots allows
  (employny disallows `/rss/` — excluded route there).
- **Oracle + label:** FULL-conditional — all jobs sitemaps consumed +
  100% detail success. Index without a jobs sitemap / empty jobs-1 =
  valid empty (FULL if index fetched OK). **Pass** (basis: employny.com
  verified 2026-12-07, samples/jboardio/).
- **Tenant discovery:** board host from employer/board links or samples;
  keyed API (`app.jboard.io/api/jobs`, Bearer + X-Team-ID, 100 req/min)
  is board-owner-only — not used, no keys created.
- **Reuse vs specific:** shared walker (numbered-sitemap variant) +
  shared JSON-LD parser; specific: numeric-ID extraction, RSS
  robots-gate check.
- **DEP-C-16 draft:** description_availability: detail-required
  (JSON-LD on detail page); description_format: HTML (LD.description);
  detail_fetch_route: GET https://{host}/jobs/{id}-{slug};
  detail_budget_class: detail-required, counts against shared 20/run;
  rate_domain: per board host (employny crawl-delay 1s);
  extraction_state_mapping: LD fields → posting (title, company,
  location, employmentType, TELECOMMUTE→remote else onsite, baseSalary
  if present, datePosted; updated_at = sitemap lastmod; external apply
  CTA → apply_url, internal apply → job URL, never LD.url);
  description_stability: LD.description content hash; re-fetch on new
  ID or sitemap lastmod advance; coverage_claim_basis: FULL-conditional
  per spec, 1 tenant verified 2026-12-07 (employny.com), live
  verification pending M10.
- **Tenant evidence basis:** samples/jboardio/ (home, detail, sitemap,
  sitemap_jobs, robots, verification log) — **pass**.

### 3.2 Job Boardly (`jobboardly`) — readiness 1

- **Engine identification (pass, basis):** sitemap job URL pattern
  `/jobs/{slug}-{8hex}` + JobPosting LD + Jobboardly CDN
  (`specs/jobboardly.md`). external_id = 8-hex suffix (LD.identifier is
  an employer ref — stored separately, never as external_id).
- **Enumeration:** `/sitemap.xml`, following index children if present.
  Keyed API (`api.{host}/v1/jobs`, Bearer, Pro/Ultra) not used; the API
  subdomain was not provisioned on the tested board.
- **Oracle + label:** FULL-conditional — sitemap 200 (all children) +
  100% detail success; zero job URLs in a fetched sitemap = valid empty.
  Detail LD missing → HTML field-scrape fallback for that job; both
  fail → PARTIAL. **Pass** (basis: jobsindevon.uk verified 2026-12-07).
- **Reuse vs specific:** shared walker + JSON-LD parser; specific:
  8-hex ID extraction, LD-missing HTML fallback (bounded, per-job).
- **DEP-C-16 draft:** description_availability: detail-required;
  description_format: HTML (LD.description, in body); detail_fetch_route:
  GET https://{host}/jobs/{slug}-{8hex}; detail_budget_class:
  detail-required (20/run); rate_domain: per board host;
  extraction_state_mapping: LD.title/company/jobLocation.address/
  employmentType (TELECOMMUTE→remote else onsite)/baseSalary/datePosted;
  updated_at = sitemap lastmod; external apply CTA → apply_url else job
  URL, never LD.url; description_stability: LD.description hash,
  re-fetch on new ID or lastmod advance; coverage_claim_basis:
  FULL-conditional, 1 tenant verified 2026-12-07, M10 pending.
- **Tenant evidence basis:** samples/jobboardly/ (incl. truncated-dup
  sitemap sample — useful duplicate-ID fixture) — **pass**.

### 3.3 Jobiqo (`jobiqo`) — readiness 2

- **Engine identification (pass, basis):** "Powered by JOBIQO" marker,
  Drupal `/sites/all/` assets, `/job/{slug}` pattern
  (`specs/jobiqo.md`). external_id = slug (partner XML Job ID preferred
  when a board agreement exists — not assumed).
- **Enumeration:** dual route — sitemap job URLs ∪ `/jobs` pager
  next-links to termination (max 200 pages, stop on repeated URL set).
- **Oracle + label:** FULL-conditional — pager terminated cleanly AND
  sitemap OK AND 100% detail success; sitemap/pager set disagreement →
  PARTIAL (investigate, never close). **Pass** (basis:
  nursingtimesjobs.com verified 2026-12-07).
- **Tenant discovery:** board host; partner XML export is
  module/partner-gated with undiscoverable URL — not a route.
- **Reuse vs specific:** shared walker + pager walker + JSON-LD parser;
  specific: dual-set union/disagreement rule, `employmentType` OTHER →
  null + raw kept, validThrough expiry hint (close-after-date only on
  FULL runs).
- **Rate constraint (binding):** robots Crawl-delay 10 on the sampled
  board — hard floor per board; detail convergence is multi-run (§1.6).
- **DEP-C-16 draft:** description_availability: detail-required;
  description_format: HTML; detail_fetch_route: GET
  https://{host}/job/{slug}; detail_budget_class: detail-required
  (20/run; at 10 s crawl-delay the run budget binds first);
  rate_domain: per board host, crawl-delay 10 where declared;
  extraction_state_mapping: LD fields (OTHER→null+raw), updated_at =
  sitemap lastmod, external apply CTA → apply_url else job URL;
  description_stability: LD.description hash; re-fetch on new slug or
  lastmod advance; coverage_claim_basis: FULL-conditional dual-oracle,
  1 tenant verified 2026-12-07, M10 pending (second tenant needed to
  confirm crawl-delay variance — **partial**).
- **Tenant evidence basis:** samples/jobiqo/ (home, listing, detail,
  sitemap, robots) — **pass** for one tenant.

### 3.4 Nodex (`nodex`) — readiness 2

- **Engine identification (pass, basis):** custom domain per client
  site; vendor-confirmed live client pattern (Horizon theme,
  `/job/{slug}/{numeric_id}` detail with JobPosting JSON-LD,
  `/api/v1/documentation` present on client sites) (`specs/nodex.md`).
  Probe: sitemap contains `/job/{slug}/{id}` URLs + detail JSON-LD
  shape; the per-tenant `/api/v1` is customer-side (auth unverified) —
  not used.
- **Enumeration:** sitemap job-URL set as candidate set; ONE clean
  `/search` fetch (no query string) for the "N jobs" total cross-check.
  Query pagination is robots-disallowed (`/search?*`, `/jobs/*?*`) —
  never fetched. If a tenant's sitemap lacks job URLs → PARTIAL +
  operator-permission path for paginated search (spec rule).
- **Oracle + label:** FULL-conditional — sitemap job set == collected
  set AND search total matches. **Pass** (basis: emotivtech verified
  2026-12-07 incl. api-docs sample).
- **Reuse vs specific:** shared walker + JSON-LD parser; specific:
  clean-search total extraction (single fetch, no query), ID rule —
  URL numeric id is external_id, `identifier.value` stored as secondary
  ref (they differ in the sample: 846 vs 1393); textual baseSalary
  ("Competitive salary") → salary nulls.
- **DEP-C-16 draft:** description_availability: detail-required;
  description_format: HTML (LD.description); detail_fetch_route: GET
  https://{site}/job/{slug}/{id} (clean path only);
  detail_budget_class: detail-required (20/run); rate_domain: per site
  host, robots disallow set honored (`/search?*` never fetched);
  extraction_state_mapping: LD title/identifier.value (secondary ref)/
  jobLocation/employmentType/datePosted/validThrough; company = agency
  brand (hiringOrganization beyond sample truncation — **partial**,
  confirm at M10); apply_url = LD.url canonical; remote only if
  jobLocationType present; description_stability: LD.description hash;
  re-fetch on new ID or validThrough/datePosted change;
  coverage_claim_basis: FULL-conditional dual-signal, 1 tenant verified
  2026-12-07, M10 pending.
- **Tenant evidence basis:** samples/nodex/ (listing, detail + JSON-LD
  sample, sitemap, robots, api_documentation_sample) — **pass**.

### 3.5 Talenetic (`talenetic`) — readiness 3

- **Engine identification (partial):** custom domain per board;
  `/jobs` SSR listing + `/job/{slug}-{numeric_id}` detail with JobPosting
  JSON-LD; vendor staging at `{board}.talenetic.com` may be
  preview-gated (`specs/talenetic.md`). **Attribution caveat:** the
  sampled board (nurses.co.uk) is attributed to Talenetic by 6sense
  inference, not vendor confirmation — engine detection must therefore
  key on route/JSON-LD shape, and attribution confirmation on a second
  tenant is an M10 obligation (D2). Expired IDs return 404 (verified) —
  a clean closed-candidate signal inside FULL runs.
- **Enumeration:** `/jobs?page=N` until an empty page (new-ID
  termination), then sitemap cross-check.
- **Oracle + label:** FULL-conditional — pagination terminated on empty
  page AND sitemap job-ID set == collected set; disagreement (sitemap
  lag possible) → PARTIAL. **Partial** overall (route proof pass on one
  tenant; attribution not measured).
- **Reuse vs specific:** shared pager walker + walker + JSON-LD parser;
  specific: facet paths `/jobs/{facet}/{value}` exist — enumeration
  uses the unfiltered `/jobs` pager only (facet walks would double-count;
  dedupe by numeric ID regardless).
- **Rate constraint:** robots Crawl-delay 10 (nurses.co.uk), Disallow
  `/api/gmapi` — multi-run convergence as §1.6.
- **DEP-C-16 draft:** description_availability: detail-required;
  description_format: HTML (LD.description); detail_fetch_route: GET
  https://{board}/job/{slug}-{id}; detail_budget_class: detail-required
  (20/run); rate_domain: per board host, crawl-delay 10 where declared;
  extraction_state_mapping: LD title/description/datePosted/
  validThrough/employmentType/hiringOrganization/directApply verified
  keys; jobLocation/baseSalary beyond sample truncation —
  expected-but-unverified (**partial**, M10 full capture); apply_url =
  canonical detail URL, external partner apply href preferred when
  exposed; remote only if jobLocationType present;
  description_stability: LD.description hash; re-fetch on new ID or
  validThrough/datePosted change; coverage_claim_basis:
  FULL-conditional, 1 tenant verified 2026-12-07 with INFERRED
  attribution, M10 must confirm a second tenant.
- **Tenant evidence basis:** samples/talenetic/ (listing, detail +
  JSON-LD sample, sitemap, two robots captures) — **partial**
  (single-tenant, attribution inferred).

### 3.6 jobboardsoftware.com / Exenzo (`jobboardsoftwarecom`) — readiness 3

- **Engine identification (pass, basis):** custom domain per board;
  `exenzo-jobboard` storage/CDN host in asset URLs is the platform
  fingerprint; Nuxt SSR with `/{locale}/job/{slug}` details
  (`specs/jobboardsoftwarecom.md`). Locale-prefixed routes are part of
  the tenant shape — the locale segment is discovered per board, never
  assumed (`en` on greenjobs.nl).
- **Enumeration:** listing `?page=N` until **two consecutive empty
  pages**, extracting detail targets from `<nuxt-link to=...>`
  attributes / `__NUXT__` state slugs (cards have no `href`). No sitemap
  (`/sitemap.xml` 404 verified), no robots file on the sampled board
  (404 — check per board). Documented Indeed XML feed path unverified —
  not a route until verified for a board.
- **Oracle + label:** **PARTIAL** (permanent unless a total appears):
  pagination exhaustion + page-1 drift re-fetch (new IDs on re-fetch →
  PARTIAL run). FULL claim requires 2-empty-page termination AND clean
  drift check AND ≥99% detail JSON-LD success — and even then the
  oracle is procedural, weaker than set-equality; D2 labels closures
  PARTIAL permanently. D5 preparation adopts: declare WINDOWED-class
  behaviour in practice — runs may close only under the spec's FULL
  conditions, labelled PARTIAL-oracle in evidence.
- **Reuse vs specific:** shared pager walker + JSON-LD parser; specific:
  nuxt-link/state slug extraction, locale discovery, drift check.
  Salary/type appear on listing cards (EUR on Greenjobs — board-specific
  currency; never assume) and possibly in LD beyond truncation.
- **DEP-C-16 draft:** description_availability: detail-required
  (cards carry salary/type snippets only); description_format: HTML
  (LD.description); detail_fetch_route: GET
  https://{board}/{locale}/job/{slug}; detail_budget_class:
  detail-required (20/run); rate_domain: per board host (no robots file
  on sampled board — default 0.5 rps; check per board);
  extraction_state_mapping: LD title/hiringOrganization/
  jobLocation(+geo)/datePosted/validThrough/identifier (UUID =
  external_id)/url; salary from card/detail HTML explicit ranges only
  (currency board-specific, stated in payload); remote from
  facet/jobLocationType when present ('Hybride' facet verified);
  apply_url = LD.url, external apply target preferred when exposed;
  description_languages: **multi-locale platform** — record observed
  locale(s) per board at M10 (not measured); description_stability:
  LD.description hash; re-fetch on new identifier or datePosted change;
  coverage_claim_basis: PARTIAL oracle (exhaustion + drift), 1 tenant
  verified 2026-12-07, M10 pending.
- **Tenant evidence basis:** samples/jobboardsoftwarecom/ (listing,
  detail + JSON-LD sample, sitemap 404 capture, robots 404) — **pass**
  for the PARTIAL claim.

### 3.7 JobMount (`jobmount`) — readiness 4

- **Engine identification (pass, basis):** custom domain per board (no
  shared subdomain pattern); `/career/{numeric_id}/{Slug}` detail URLs,
  category pages, `/cm/candidate/search_jobs` (`specs/jobmount.md`).
  Tenant sourcing is unusually good: boards are listed on the vendor
  clients page — a legitimate discovery source that is not slug
  guessing.
- **Enumeration:** sitemap `/career/` URL set ∪ paged listings
  (10/page with displayed "Jobs: 1–10 of N" totals) until collected ≥
  displayed total or empty page.
- **Oracle + label:** FULL-conditional — sitemap career-ID set ==
  collected set AND every paged surface reached its displayed total.
  **Pass** (basis: minnesotajobs.com verified 2026-12-07; sitemap 1,665
  locs). No JSON-LD anywhere (verified count 0) — detail parsing is
  template-sensitive HTML; fixtures must pin the consumed selectors
  (contract-test obligation, A15-style).
- **Reuse vs specific:** shared walker (career-URL pattern) + pager
  walker with displayed-total reconciliation (WP-style arithmetic:
  totals must agree across pages); specific: HTML detail parser
  (title/employer/location/type/ref-id/description), salary free-text
  opportunistic parse (USD `$` labelled INFERRED), "Telework Eligible:
  Yes" → remote-eligible only when explicit, apply endpoints
  (`/candidate/job_apply`) robots-disallowed — never fetched;
  apply_url = detail URL.
- **DEP-C-16 draft:** description_availability: detail-required
  (listing carries snippets/ref ids only); description_format: HTML
  body text (no JSON-LD); detail_fetch_route: GET
  https://{board}/career/{id}/{slug}; detail_budget_class:
  detail-required (20/run); rate_domain: per board host (robots
  disallows admin/apply/private paths — honored);
  extraction_state_mapping: HTML fields as above; posted_at = detail
  "Date Posted" when present else estimated from relative age
  (flagged estimated); updated_at null; description_stability: detail
  HTML content hash (template-sensitive — hash the extracted
  description text, not raw HTML, so template chrome changes do not
  churn); re-fetch on new ID or listing-age change signal;
  coverage_claim_basis: FULL-conditional dual-oracle, 1 tenant verified
  2026-12-07, M10 pending (second tenant needed for template variance —
  **partial**).
- **Tenant evidence basis:** samples/jobmount/ (listing, detail,
  sitemap, robots, rss_sample — RSS body unverified, not a route) —
  **pass** for one tenant.

### 3.8 Artha (`artha`) — readiness 5 (enumeration prep only)

- **Engine identification (pass, basis):** subdomain per board
  `{board}.arthajobboard.com` (demo + medskil verified/linked) or custom
  domain; Next.js SSR home + `/jd/{n}/sitemap.xml` shards +
  `/job-detail/{slug}-{numeric_id}` details (`specs/artha.md`).
- **Enumeration:** root sitemap → `/jd/{n}/sitemap.xml` shards (probe
  n+1 until 404/empty); union of `/job-detail/` locs = candidate set
  (/jd/1 verified: 312 locs).
- **Oracle + label:** enumeration FULL-conditional (all shards fetched,
  every loc collected) — **pass** for enumeration. Detail content:
  **blocked** — detail route returns 403 to the honest research UA
  (bot protection) while listing/sitemap return 200; a browser fetcher
  rendered full detail text in discovery, but no compliant production
  fetch arrangement exists. Closure eligibility per spec: FULL only if
  shard exhaustion AND detail success ≥99%; with persistent 403s the
  platform is PARTIAL and content claims are forbidden. D5 preparation
  therefore covers enumeration + shard walker + ID extraction only; the
  detail parser is specified from the browser-fetched sample but must
  not be exercised until Uzair approves a compliant fetch arrangement
  (no UA spoofing, no bypass — M5). JobPosting JSON-LD was NOT confirmed
  (homepage LD blocks present, JobPosting occurrences 0) — detail parse
  is HTML-based until an M10 capture proves otherwise.
- **Field notes (from browser-fetched sample):** title/company/location/
  employment type verified; salary text in some postings (INR ranges —
  parse only explicit currency+period); remote markers explicit-only
  ("Work From Anywhere"/"Remote"/"On-site"); posted_at from metadata
  Published when present else age-estimated (stale backfill majority on
  demo board — first-seen labelling matters); some sitemap slugs lack a
  numeric suffix → external_id falls back to full slug.
- **DEP-C-16 draft:** description_availability: detail-required,
  currently **unavailable** via compliant fetch (403) — declaration
  records detail-unavailable until the arrangement exists;
  description_format: HTML (detail page; JSON-LD unconfirmed);
  detail_fetch_route: GET https://{board}/job-detail/{slug}-{id}
  (blocked — see above); detail_budget_class: n/a until unblocked;
  rate_domain: per board host (robots Allow: / on demo; stop on 403);
  extraction_state_mapping: enumeration-only today (external_id, detail
  URL, shard provenance); content mapping per spec field table once
  unblocked; description_stability: sitemap set diff (lastmod if
  present per loc — check per board); coverage_claim_basis:
  enumeration verified 2026-12-07 (demo.arthajobboard.com), content
  BLOCKED pending fetch arrangement.
- **Tenant evidence basis:** samples/artha/ (listing, jd sitemap,
  sitemap, detail_sample.html via browser fetcher, robots) — **partial**
  (enumeration pass, detail blocked).

### 3.9 JobBoardHQ (`jobboardhq`) — readiness 6 (extraction-only)

- **Engine identification (pass, basis):** subdomain
  `{board}.jobboardhq.com` (vandenberg verified) or client custom
  domain; `/search` cards link `/job/{code}/{slug}/{city}/{state}`
  (`specs/jobboardhq.md`). external_id = `{code}` path segment.
- **Enumeration:** `/search` shows only the top 500 matches (verified
  warning text) with ASP.NET postback paging; `/employerjoblist/
  {employer_code}/{id}` pages per employer (rows=100 via postback).
  Atom/sitemap routes return HTML shells (not usable).
- **Oracle + label:** **NOT closure-eligible — fail for FULL.** Search
  cannot prove completeness (500 cap); employer enumeration completeness
  is unproven (directory total unverified). Ship extraction-only
  PARTIAL: postings extracted and presented, closures disabled,
  `Completeness.WINDOWED` (a capped slice), never `listing_complete`.
  Unblock for closures would need a new route discovery proving
  employer-directory exhaustion on a real board — a research task
  needing its own authorization, not a connector tweak.
- **Reuse vs specific:** shared JSON-LD detail parser (detail JSON-LD
  verified incl. baseSalary USD annual); specific: postback paging
  emulation (request-count heavy — budget accordingly; POST-path
  posture: postbacks are read-only queries but must pass the WS-F
  POST review pattern before use), employer-list walking for coverage
  breadth (still PARTIAL), apply target capture from detail HTML
  (wrapped federal postings apply externally, e.g. USAJobs; default
  apply_url = detail URL).
- **DEP-C-16 draft:** description_availability: detail-required;
  description_format: HTML (LD.description); detail_fetch_route: GET
  https://{board}.jobboardhq.com/job/{code}/{slug}/{city}/{state};
  detail_budget_class: detail-required (20/run; postback listing pages
  are listing work, counted separately); rate_domain: per board host
  (robots empty on sampled board; postback request volume budgeted);
  extraction_state_mapping: LD baseSalary/datePosted/description
  verified keys; employmentType/hiringOrganization/jobLocation beyond
  sample truncation — expected-but-unverified (**partial**); listing
  supplies title/employer/location/date; remote unavailable in sample
  (text-only mentions never mapped); description_stability:
  LD.description hash; re-fetch on new code or datePosted change;
  coverage_claim_basis: extraction-only PARTIAL, closures forbidden,
  1 tenant verified 2026-12-07 (vandenberg), M10 pending.
- **Tenant evidence basis:** samples/jobboardhq/ (listing, detail +
  JSON-LD sample, sitemap shell capture, robots) — **pass** for the
  extraction-only claim.

## 4. Cross-cutting constraints

- **Tenant discovery (binding):** tenants are sourced only from
  discovery samples, vendor client evidence (JobMount clients page;
  Nodex vendor-confirmed clients; Artha subdomain links from the demo
  home), or employer/board careers links. Slug/host dictionary attacks
  are forbidden. Canonical-host registration follows the JobKit lesson:
  register the host the sitemap's locs use (robots Sitemap line), or
  on-host enforcement fails the run closed (incomplete, no closures) —
  alias tenants (e.g. `rails.jobkit.io` vs canonical) must be
  canonicalized at onboarding, recorded in the tenant evidence pack.
- **Per-instance robots + rate (binding):** robots snapshot per instance
  host before any fetch (M10); Crawl-delay wins over the 0.5 rps
  default (Jobiqo/Talenetic 10 s on sampled boards; JBoard 1 s;
  Niceboard AvA 1 s via D3). At 10 s delay, detail convergence for a
  100-posting board spans ≥1,000 s of fetching across runs — the
  set-equality oracle must span runs via sitemap-lastmod diffing
  (fetch new/changed only) while closures wait for a stable-set FULL
  run. Rate domain = instance host (Gate 1B multi-domain admission:
  source/host/platform domains; board engines add the platform domain
  so 50 tenants of one engine cannot collectively exceed a platform
  aggregate — coordinator/B surface, recorded per connector).
- **Detail budget (estimated):** all 9 are detail-required; convergence
  ⌈N/20⌉ runs minimum per board. Boards in samples range from tens to
  ~1,665 sitemap locs (JobMount sample incl. categories) — large-board
  detail cost is the Wave 3 budget driver and must be measured at M10
  per tenant class before any FULL claim at scale (**not measured**).
- **URL policy dependency (blocked for persistence, not for build):**
  DEP-D-2026-12-08-01 tenant-host policy resolution (template track)
  gates ingestion persistence for all 9, exactly as for Wave 1a's three
  boards. Connectors validate tenant-host URLs in-connector (on-host
  sitemap/detail enforcement, HTTPS, path-pattern allowlist per engine).
  Suffix policies exist for two D5 engines' platform domains
  (`.arthajobboard.com`, `.jobboardhq.com`) as a possible interim —
  coordinator decision; custom-domain tenants still need tenant-host
  resolution.
- **Field honesty carries over (pass as rules):** salary null unless
  structured/explicit (Nodex "Competitive" → nulls; JobMount `$`
  currency INFERRED labelled; Artha INR explicit ranges only); remote
  only from explicit markers (TELECOMMUTE/jobLocationType/facets —
  never from absence; spec mappings that say "else onsite" are
  tightened to null unless the payload states onsite, per A8);
  posted_at estimated-flagged when derived from relative age
  (JobMount, Artha); apply_url verbatim external CTA else detail URL,
  never LD.url where LD.url is the job page (JBoard/JobBoardly),
  never robots-disallowed apply/redirect endpoints (JobMount apply,
  SmartJobBoard redirect via D3).

## 5. File ownership (Wave 3 board work)

Coordinator-owned (shared): `connectors/registry.py` entries,
`db/url_policies.py` (with template track), shared sitemap walker +
JSON-LD parser modules, parametrized DB tests, `docs/platforms.md`,
coverage migration, checkpoint/register, operator guard patch prep.
Zero D5 edits to `db/ingestion.py` (M11).

Per-platform workstream owns: `src/jobindex/connectors/<key>.py`
(jboardio, jobboardly, jobiqo, nodex, talenetic,
jobboardsoftwarecom, jobmount, artha, jobboardhq),
`tests/connectors/test_<key>.py`, `tests/fixtures/<key>/` (sanitized,
manifest hashes), tenant evidence pack under the wave evidence folder,
and its DEP-C-16 declaration. Engine-specific helpers (pager walker
variants, JobMount HTML parser, Exenzo nuxt extractor, JobBoardHQ
postback) start inside the owning connector module; promotion to a
shared module happens only when a second consumer exists (ponytail:
Jobiqo+Talenetic+Exenzo pager walkers justify one shared pager module
at the second implementation, not before).

Suggested family split (coordinator confirms at prompt time):
**B1** JBoard + Job Boardly (pure sitemap+LD, template-first);
**B2** Jobiqo + Nodex + Talenetic (dual-oracle variants);
**B3** Exenzo + JobMount (pager/HTML variants);
**B4** Artha enumeration + JobBoardHQ extraction-only (blocked/PARTIAL
honesty cases). D3 consumes the B1-proven walker for
Niceboard/SmartJobBoard FULL runs.

## 6. Readiness ranking and sequencing

1. **JBoard.io, Job Boardly** — direct shared-engine fit, single-tenant
   proof complete, no blockers. Build first; they prove the generalized
   walker (numbered sitemaps + index children) and the LD-missing
   fallback rule.
2. **Jobiqo, Nodex** — dual-oracle variants; prove pager+set union and
   sitemap+total cross-check; Jobiqo's 10 s crawl-delay exercises
   multi-run convergence early.
3. **Talenetic, Exenzo** — Talenetic needs second-tenant attribution
   confirmation at M10; Exenzo proves nuxt-link extraction and
   PARTIAL-oracle labelling discipline.
4. **JobMount** — HTML detail parser + displayed-total arithmetic;
   second tenant needed for template variance.
5. **Artha** — enumeration/shard walker can be built and fixture-tested
   now; detail path stays BLOCKED until the fetch-arrangement decision.
   Ship enumeration-only DOCUMENTED if the wave cannot wait.
6. **JobBoardHQ** — extraction-only PARTIAL last; employer-enumeration
   research is a separate authorized probe, not Wave 3 scope creep.

Sequencing inside Wave 3 follows the Wave 1a lesson: template-first
slice (B1) → dual-oracle (B2) → variants (B3) → honesty cases (B4),
one preservation push + S1 cycle per wave (M3), collection re-measured
(guard delta **estimated** +2 DB cases/platform ≈ +18 for 9, re-measure
at wave gate).

## 7. Decisions needed

- **Artha detail fetch arrangement (Uzair/policy):** compliant route to
  detail content despite 403 to the honest UA (e.g. operator-run
  browser-route capture under M10 bounds, or board-operator permission).
  Until decided: enumeration-only, no content claim, no closures.
- **JobBoardHQ employer-enumeration probe (separate authorization):**
  bounded research to prove/disprove employer-directory exhaustion on
  one real board. Without it, closures stay forbidden permanently.
- **Tenant-host URL policy timing (template track/B/E):** when
  DEP-D-2026-12-08-01 lands determines when D5 postings persist;
  connector build/live-verification does not wait on it.
- **Wave 3 prompt approval (Uzair):** this preparation authorizes no
  implementation.

## Skipped / not checked

- Skipped: live re-verification of every endpoint (discovery evidence
  is 2026-12-07; drift **not measured** — each wave's M10 run
  re-proves); Niceboard/SmartJobBoard feed-route design (D3 owns it;
  §2 states the seam only); keyed/partner API routes for all 9
  (board-owner credentials — out of scope by M5/M7); JobBoard.io,
  Job Board Fire, Wiley Madgex, CareerSiteCloud, JobBoard.com,
  eJobBoard (Wave 4 fail-closed scope, not D5).
- Not checked: second tenants for any D5 platform (all single-tenant
  evidence except Niceboard's two via D3); large-board detail-fetch
  cost at 10 s crawl-delay (estimated in §4, not measured); JobMount
  template variance across boards; Exenzo locale variance beyond `en`;
  Artha JSON-LD presence on detail pages (unconfirmed in samples).

## Risks

- **Sitemap completeness is board-asserted, not platform-proven:** a
  board whose sitemap omits live jobs (lag, misconfiguration) would
  produce false closures on a "FULL" run. Mitigation is the dual-oracle
  pattern where available (Jobiqo pager union, Nodex search total,
  JobMount displayed totals, Talenetic pager exhaustion) and the
  100%-detail-success rule; single-oracle boards (JBoard, Job Boardly)
  inherit sitemap trust — recorded per tenant in the evidence pack.
- **Detail-cost blowup at board scale:** detail-required boards with
  10 s crawl-delays and hundreds of postings converge over many runs;
  mid-convergence churn must keep runs incomplete (set-equality harness
  does this), but time-to-first-FULL may be long — label honestly, do
  not relax the oracle to close sooner.
- **Template drift (HTML engines):** JobMount/Exenzo/Artha parse SSR
  HTML; theme updates break selectors silently. Contract tests pinning
  consumed fields (A15) are mandatory, and parse failure must yield
  PARTIAL, never a truncated "complete" listing.
- **Attribution risk (Talenetic):** if nurses.co.uk is not Talenetic,
  the spec's route shapes may belong to another engine; second-tenant
  confirmation at M10 is a hard gate before coverage claims stand.
- **Persistence gap:** until tenant-host URL policy resolution lands,
  D5 connectors live-verify but their postings fail ingestion closed
  (`no_url_policy`) — wave handoffs must state this so "implemented"
  is never read as "persisting".
