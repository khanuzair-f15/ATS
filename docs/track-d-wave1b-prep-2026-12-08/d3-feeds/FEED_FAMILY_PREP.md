# Wave 2 Feed Family Preparation — JI-PROMPT-2026-12-08-03 (D3)

**Status:** research/preparation only. No code, no live requests, no pushes.
Wave 2 implementation requires its own dated prompt + Uzair approval (U-D2).
**Baseline:** pin `e17b5633…`; Wave 1a A21–A24 shared infrastructure verified
against the 11 existing connectors (**pass**, Wave 1a shared-security record)
and preserved on branch `ji-2026-12-08-03-remaining67` @ `516512f1…`.
**Skills:** @ponytail, @karpathy-guidelines,
@evidence_labelled_engineering_reports — all available, read before work.
**Sources:** discovery matrix + specs + samples
(`platform-api-discovery-2026-12-07/`), `WAVES_FEASIBILITY.md` §§2.2/3.3,
review §§2/8–10/17/19–20/22–23, Wave 1a `context.py`/`parsing.py` as preserved.
Every endpoint below is copied from a spec; none invented.

## Verdict summary

| Question | Verdict |
|---|---|
| Shared feed template designable build-once for all 9 | **pass** (design) — three proof shapes cover the family (§1) |
| All 9 can reach live-verified | **estimated** — discovery evidence **pass** for all 9 (specs + samples + verification logs, 2026-12-07); live outcomes **not measured** until Wave 2 bounded verification |
| FULL completeness honestly claimable | **partial** — 4 FULL-capable by proof shape, 2 FULL-conditional on sitemap engine, 3 capped at PARTIAL/WINDOWED closures (§2) |
| New external decisions needed before Wave 2 | **pass** (none) — no robots/token gates in this family; per-tenant enablement is a tenant-eligibility rule, not a policy decision |

Single next action: approve the Wave 2 prompt with the §3 sequencing
(template slice first); nothing in this family waits on Tracks B/C/E/F gates
beyond the standing integration re-verifications.

## 1. Shared feed template (build once)

Ponytail scope: one shared helper module plus nine thin platform modules.
The template owns everything that repeats; a platform module owns only its
route, item mapping, oracle arithmetic and eligibility rule.

### 1.1 Fetch layer (inherited, not rebuilt)

All feed/sitemap/detail fetches go through `ConnectorContext` (A12/A13):
A21 caps (64 MiB decompressed / 32 MiB wire — feed bodies observed ≤3.7 MB,
**pass** headroom), A23 redirect policy (≤5 hops, host-validated, no
cross-origin credential carry), A24 redaction + DNS-rebinding guard on
actual destinations, 0.5 rps default per host, Retry-After honoured, stop
on 429/challenge/auth. Feed-specific additions in the template:

- **Generation-stamp capture:** every feed fetch records its generation
  evidence (`lastBuildDate` where present, response `Last-Modified`/ETag,
  item-set hash) so rebuild-lag platforms can gate closures on generation
  change (§1.4).
- **Poll-cadence class:** `daily` for HireBridge/JazzHR (documented ~daily
  regeneration — polling faster buys nothing and violates documented rate
  guidance), `standard` otherwise. Cadence is a template parameter, not
  per-connector code.
- **Conditional requests** where the host supports them (SmartJobBoard RSS
  explicitly; template-wide `If-None-Match`/`If-Modified-Since` with
  304 = unchanged generation, never = empty board).

### 1.2 Parse layer (bounded, one new helper)

- JSON feeds: existing `parse_json_bounded` (depth pre-scan 100, nodes
  500k) — Teamtailor, Dover, HireBridge `.json` variant.
- XML/RSS feeds: **one new bounded XML helper** in `parsing.py`
  (`parse_xml_bounded`): streaming `iterparse` with element-count and
  depth caps enforced during parse, DTD/entity declarations rejected
  (XXE/billion-laughs class), namespace-tolerant item extraction. This is
  deliberately stronger than the A22 HTML precedent (post-parse tree
  bounds, **partial**): XML feeds are the family's main input, so bounds
  bind before materialization where the parser allows. Track F reviews
  the helper under A22 at Wave 2 acceptance.
- Item accounting: every `<item>`/`<job>` element is either mapped to a
  posting or counted as rejected-with-reason (A4/A6 pattern); a truncated
  body (missing closing root/channel) raises `ConnectorParseError` →
  incomplete run, closes nothing. Well-formedness to the closing root is
  the family's baseline completeness signal.
- HTML detail pages (WeRecruit, Niceboard, SmartJobBoard, JazzHR
  enrichment): existing `check_tree_bounds` + JSON-LD extraction pattern
  from Wave 3 engine design; description HTML→text via the shared
  sanitizer path, never raw-stored.

### 1.3 Completeness engine (WINDOWED default, FULL by proof)

Default label for every feed run is **WINDOWED** (not closure-eligible).
Promotion to FULL requires the platform's proof shape to pass in code:

| Proof shape | Platforms | FULL condition (all must hold) |
|---|---|---|
| Chain exhaustion | Teamtailor | `next_url` followed to absence; dedup by item id; every page 200 + well-formed |
| Set equality | Dover, HiringThing (upgrade path) | feed id set == sitemap id set for the tenant (Dover: jobs_sitemap; HiringThing: tenant sitemap job-URL count match); mismatch → upserts only, closures need two consecutive agreeing runs |
| Single-response well-formedness | Jobvite, JazzHR (feed path), HireBridge | 200 + well-formed to closing root + generation stamp present; **plus** platform closure gate (§1.4) |
| Sitemap enumeration | WeRecruit, Niceboard, SmartJobBoard | full sitemap parse (index children + range variants) + per-board URL accounting + 100% detail success for enumerated URLs; RSS is incremental signal only, never the completeness basis |

Oracle arithmetic is recorded per run in the evidence pack (feed count,
sitemap count, unique-id count, rejected count, reconciliation result) —
A3. A run that cannot produce the arithmetic stays WINDOWED.

### 1.4 Rebuild-lag closure gate (HireBridge, JazzHR)

Feeds that regenerate ~daily make "absent from feed" ambiguous for up to a
day. Template rule: closures are eligible only when (a) the run's
generation stamp advanced past the generation in which the job was last
seen, or (b) a second source confirms absence (HireBridge HTML list;
JazzHR two consecutive identical enumerations). Same-generation re-polls
upsert only. Run labelling must state the lag ("closures lag feed
regeneration ≤24 h, **estimated** from documented cadence").

### 1.5 Tenant eligibility (enablement is data, not failure)

Teamtailor, JazzHR and Jobvite feeds are per-tenant settings. Template
carries a per-tenant `feed_enabled` state machine:
`unknown → enabled | disabled | invalid_tenant`, learned only from
bounded probes with recorded evidence:

- Feed 200 + well-formed → `enabled`.
- Feed 404/403 with board HTML alive → `disabled` → HTML fallback path
  (PARTIAL closures, two-enumeration rule) or DOCUMENTED label if no
  fallback is built; never read as empty board.
- Invalid tenant (HiringThing 403 pattern, Jobvite NoJobs redirect with
  dead board, Dover slug absent from careers_sitemap) → onboarding
  rejection, recorded distinctly from empty.

Jobvite additionally needs `companyEId` resolution (board scrape at
onboarding, stored mapping) — an onboarding step in the template, not a
runtime guess. HireBridge `cid` resolution is the same pattern.

### 1.6 Detail enrichment hook

Listing-inline platforms (Teamtailor, Dover, HireBridge, JazzHR
description, Jobvite, HiringThing) spend 0 of the shared 20/run detail
budget for descriptions. Enrichment fetches are optional and budget-classed:
JazzHR detail JSON-LD for `datePosted`/intermittent `baseSalary` (new/
changed jobs only, hash-gated). Sitemap-engine platforms (WeRecruit,
Niceboard, SmartJobBoard) are detail-required by construction — every
enumerated URL needs its detail fetch, charged against the 20/run budget
with ⌈N/20⌉-run convergence (**estimated**, Track C planning basis);
their FULL proof requires 100% detail success across the convergence
window, so a large board's first FULL run may span multiple runs
(labelled partial until the window completes).

### 1.7 Drift/contract test harness

One parametrized contract-test module for the family: pins the exact
fields each parser consumes (missing/renamed → `ConnectorParseError`,
never silent nulls), truncation → incomplete, duplicate ids → dedup or
raise per platform rule, generation-stamp regression → no closures,
RSS-cap guard (SmartJobBoard: RSS-only run can never label FULL — asserted
in code, not convention). Undocumented surface (Dover feed) gets the
strict variant (A15). Fixtures from discovery samples (sanitized,
manifest hashes) seed every platform's suite.

### 1.8 What the template does not build (ponytail exclusions)

No per-platform HTTP code (context only), no feed-specific scheduler
(cadence class parameter only), no HTML fallback engine beyond the
two-enumeration PARTIAL pattern (Wave 3 owns the full HTML engine;
Niceboard/SmartJobBoard/WeRecruit reuse its sitemap+JSON-LD components
rather than duplicating them), no Recruitee work (maintenance, §5).

## 2. Per-platform preparation

DEP-C-16 declarations below use frozen v1 field names (review §§19–20).
`permission_basis` for all nine: no M23 restricted class recorded in
discovery (public feeds, robots-checked in samples) — stated as
"public feed, robots snapshot on file; F acknowledgement state per
register at build time" (**partial** until F's per-platform checklist
reference is cited at implementation).

### 2.1 Teamtailor — JSON Feed chain (FULL-capable)

- **Route (pass, spec-verified):** `GET https://{host}/jobs.json`, follow
  top-level `next_url` to absence. Verified tenant `career.teamtailor.com`:
  17 items, single page, 240,880 B (`specs/teamtailor.md`).
- **Completeness:** chain exhaustion → FULL. Arithmetic: Σ items across
  pages == unique ids after dedup; page count and terminal `next_url`
  absence recorded. Optional sitemap count cross-check as drift alarm
  (not required for FULL).
- **Caveats:** feed disableable per tenant → eligibility state machine
  (§1.5); HTML fallback = PARTIAL. Official JSON:API token-gated, not used.
- **Detail:** none — `content_html` + `_jobposting` inline (listing-inline).
  Richest field set in family (employmentType, jobLocationType, occasional
  baseSalary — corpus rates **estimated** in spec, re-measure per tenant).
- **DEP-C-16 draft:** availability=listing-inline; format=HTML
  (`content_html`) + schema.org JSON-LD object; detail_fetch_route=none;
  budget_class=zero; rate_domain=host (feed) — official-API domain unused;
  extraction_state_mapping=all items enriched at listing; languages=
  per-tenant (detect at build); stability=content hash of `content_html`
  (no modified stamp — hash is the change basis); coverage_claim_basis=
  chain-exhaustion arithmetic.
- **Contract tests:** `next_url` cycle → incomplete (visited-set guard);
  missing `items` key → parse error; duplicate id across pages → dedup.
- **Tenant evidence (pass):** listing sample + robots + verification log
  on file. **Ownership:** template slice (§3).

### 2.2 Jobvite — single-response XML (FULL-enumeration)

- **Route (pass):** `GET https://app.jobvite.com/CompanyJobs/Xml.aspx?c={companyEId}`
  → 276 jobs, 2.18 MB, Tyler Technologies (`specs/jobvite.md`).
- **Completeness:** 200 + well-formed to `</result>` + stable count across
  parse → FULL-enumeration. Empty board: NoJobs redirect valid only if
  board HTML also shows zero jobs (redirect handling is **partial** —
  third-party report, re-prove at build).
- **Caveats:** `companyEId` not derivable from slug — onboarding scrape of
  board inline JS/feed link, stored mapping (§1.5). Feed host aggressively
  rate-limited per third-party reports (**partial** evidence) — template
  0.5 rps + stop-on-429; poll cadence standard but backoff strict.
  Per-tenant feed enablement → eligibility machine.
- **Detail:** none — description inline. No salary/remote/updated fields
  (null honesty, A7/A8).
- **DEP-C-16 draft:** availability=listing-inline; format=HTML (escaped);
  detail_fetch_route=none; budget_class=zero; rate_domain=app.jobvite.com
  feed host (shared across tenants — platform domain, quota attribution
  per Gate 1B host rules); extraction_state_mapping=enriched at listing;
  languages=detect at build; stability=hash(id,title,description,date);
  coverage_claim_basis=well-formedness + count stability.
- **Contract tests:** truncated `</result>` → incomplete; NoJobs redirect
  with live board → incomplete (not empty); apply-url verbatim + canonical
  `/apply` preference recorded as constructed where used.
- **Tenant evidence (pass):** listing + detail samples, robots, log.
  **Ownership:** template slice.

### 2.3 Dover — JSON feed == sitemap set (FULL by equality)

- **Route (pass):** `GET https://jobs.dover.com/feed/v1/boards/{slug}/jobs`
  (5 jobs, slug `dover`); discovery via `/sitemap.xml` → `careers_sitemap`
  (slugs) + `jobs_sitemap` (job URLs). `/api/` robots-disallowed — never used.
- **Completeness:** FULL iff feed id set == jobs_sitemap id set for slug.
  Mismatch → upserts only; closures after two consecutive agreeing runs
  (sitemap lag tolerance). Large-board feed pagination **not measured** —
  the equality proof is exactly what catches silent truncation; a
  large-board tenant is a Wave 2 acceptance requirement.
- **Caveats:** feed undocumented → strict contract tests (A15). Remote
  enum partially observed (`only`→remote; other values logged + mapped
  explicitly before use). `?rs=` tracking param stripped from apply URL.
- **Detail:** none — content inline.
- **DEP-C-16 draft:** availability=listing-inline; format=HTML;
  detail_fetch_route=none; budget_class=zero; rate_domain=jobs.dover.com
  (platform host shared by all tenants; sitemaps fetched once per cycle,
  platform-level); extraction_state_mapping=enriched at listing;
  languages=detect at build; stability=`updated_at` + content hash;
  coverage_claim_basis=set-equality arithmetic (feed vs sitemap counts).
- **Contract tests:** feed/sitemap mismatch → no closures; count/next
  field appearing → re-verify gate; unknown remote value → explicit-map
  failure, never silent onsite.
- **Tenant evidence (pass):** feed + both sitemap samples + robots ×2 +
  log — strongest sample set in family. **Ownership:** template slice.

### 2.4 HireBridge — JSON feed, daily rebuild (PARTIAL closures)

- **Route (pass):** `GET https://rss.hirebridge.com/{cid}.json` (Sovos
  112 jobs, 3.69 MB; `.xml`/`.rss` equivalents verified — JSON variant
  chosen, one parser path). HTML cross-check `list.aspx?cid=`.
- **Completeness:** 200 + well-formed + `lastBuildDate` present = complete
  snapshot; HTML id set ⊆ feed set sanity (feed is superset: 112≥76,
  146≥116 — **pass** on both probed tenants). Closures only across a
  rebuild boundary or with HTML absence confirmation (§1.4) → PARTIAL
  closure label permanently (lag is structural, not a defect).
- **Caveats:** multi-MB bodies (A21 headroom **pass**); poll ≤1/day;
  skip reprocessing when `lastBuildDate` unchanged; descriptions may embed
  full HTML documents (strip wrappers — parser test); dates day-granular
  GMT (never fabricate times); `cid` resolved per employer (no directory).
- **Detail:** none needed — feed strictly richer than HTML detail.
- **DEP-C-16 draft:** availability=listing-inline; format=HTML (possibly
  document-wrapped); detail_fetch_route=none (HTML detail is poorer);
  budget_class=zero; rate_domain=rss.hirebridge.com (platform host);
  extraction_state_mapping=enriched at listing; languages=detect at build;
  stability=`modifydate` + content hash, generation=`lastBuildDate`;
  coverage_claim_basis=well-formedness + superset sanity arithmetic.
- **Contract tests:** HTML⊄feed → incomplete + investigate; single-object
  `job` normalization; wrapper-strip fixture (Sovos sample).
- **Tenant evidence (pass):** feed + 2 listing samples + detail + robots
  ×2 + log. **Ownership:** rebuild-lag pair with JazzHR.

### 2.5 JazzHR — XML feed, per-account enablement (FULL-enumeration, gated)

- **Route (pass):** `GET https://app.jazz.co/feeds/export/jobs/{company}`
  (24 jobs, tenant `ilsos`, 411 KB; officially documented feed).
- **Completeness:** 200 + well-formed to closing root + every `<job>`
  accounted (status filter after parse) → FULL-enumeration; closures
  inherit ≤24 h regeneration lag (§1.4 labelling). Zero-job feed valid
  only if board HTML also empty.
- **Caveats:** feed is a per-account setting — 404/403 = disabled →
  HTML fallback (PARTIAL, two-enumeration rule), never "zero jobs".
  Documented heavy rate limiting + once-daily generation → poll ≤1/day.
- **Detail:** description inline; detail JSON-LD enrichment for
  `datePosted` + intermittent `baseSalary` — budget-classed detail
  fetches for new/changed jobs only (hash-gated). Without enrichment,
  `posted_at` is first-seen (labelled estimated, never fabricated).
- **DEP-C-16 draft:** availability=listing-inline (description);
  format=HTML; detail_fetch_route=detail page JSON-LD (enrichment only);
  budget_class=enrichment (dates/salary, hash-gated, within 20/run);
  rate_domain=app.jazz.co feed host + tenant board host for details;
  extraction_state_mapping=description enriched at listing; date/salary
  needs_detail until enriched; languages=detect at build;
  stability=hash(id,title,description,type), generation=feed
  `lastBuildDate`; coverage_claim_basis=well-formedness + status
  accounting.
- **Contract tests:** 404/403 → disabled state (not empty); non-Open
  statuses excluded but counted; JSON-LD absent → salary/date null, job
  retained.
- **Tenant evidence (pass):** feed sample + board + detail + robots ×2 +
  log. **Ownership:** rebuild-lag pair.

### 2.6 HiringThing — RSS, no oracle (PARTIAL)

- **Route (pass):** `GET https://{tenant}.hiringthing.com/api/rss.xml`
  (8 items, tenant `epd`); `media:description` carries full body — the
  plain `<description>` is truncated ~200 chars and must never be used.
- **Completeness:** well-formed + closing channel + item count recorded →
  PARTIAL (no count oracle). Upgrade path: tenant sitemap job-URL count
  match → set-equality FULL (template §1.3 shape 2). Until wired and
  proven per tenant, closures are confirmation-gated.
- **Caveats:** no dates anywhere → `posted_at` = first-seen, labelled
  estimated; no structured type/remote/salary (body text only — salary
  stays null per A7); tenant-local numeric ids (dedup key includes
  tenant); invalid tenant → 403 (**partial** evidence, INFERRED
  third-party — re-prove at build).
- **Detail:** none.
- **DEP-C-16 draft:** availability=listing-inline; format=HTML
  (`media:description`); detail_fetch_route=none; budget_class=zero;
  rate_domain=tenant host; extraction_state_mapping=enriched at listing;
  languages=detect at build; stability=content hash (no dates);
  coverage_claim_basis=well-formedness + item accounting (PARTIAL basis
  stated).
- **Contract tests:** truncated-description trap (parser must select
  media:description — fixture asserts body length/content); 403 →
  invalid-tenant, not empty.
- **Tenant evidence (pass):** listing sample + robots + log (thinnest set
  in family — second tenant capture recommended at build).
  **Ownership:** after template slice.

### 2.7 WeRecruit — platform sitemap + HTML detail (FULL-conditional)

- **Route (pass):** `GET https://careers.werecruit.io/sitemap.xml`
  (3.46 MB; ~25k URLs platform-wide, third-party count **partial**) +
  per-offer `/{lang}/{board}/offres/{slug}-{id}` HTML. Sitemap is both
  tenant discovery and listing source — one platform fetch per run,
  per-board listing = URL subset.
- **Completeness:** FULL iff sitemap fully parsed (sitemap-index handled)
  + per-board URL accounting + every board URL fetched or confirmed 404
  on confirmation pass. Detail budget: ~2,460 boards share one sitemap —
  per-board convergence under 20/run budget is the scaling question
  (**not measured**; Wave 2 acceptance must measure detail-fetch cost per
  board and the convergence window).
- **Caveats:** fields hidden in `<title>` ("Title - Contract à City |
  Employer") — fragile parsing, marketing segments; French contract
  taxonomy mapping (CDI→full_time etc.) needs an explicit, tested table;
  `lastmod` ≠ posted date (freshness only). No JSON-LD — description from
  `div.description.rich-text`.
- **Detail:** required for every offer (detail-required).
- **DEP-C-16 draft:** availability=detail-required; format=HTML rich-text;
  detail_fetch_route=offer page HTML; budget_class=detail-required
  (20/run shared, convergence window); rate_domain=careers.werecruit.io
  (single platform host — quota attribution critical); 
  extraction_state_mapping=needs_detail until fetched; languages=fr
  primarily (per-board detect; V1 per-language thresholds apply);
  stability=sitemap `lastmod` + content hash; coverage_claim_basis=
  sitemap accounting + detail-success rate.
- **Contract tests:** title-segment parser fixtures incl. marketing-
  segment variants; contract-taxonomy mapping table test; sitemap-index
  variant fixture.
- **Tenant evidence (pass):** sitemap + detail samples + robots + log.
  **Ownership:** sitemap-engine group (§3).

### 2.8 Niceboard — sitemap engine + optional RSS (FULL-conditional)

- **Route (pass):** `GET /sitemap.xml` index → job sitemaps (variant A
  range-style `job_sitemap_details.xml?start_id=&finish_id=`; variant B
  `/sitemap-jobs.xml` + `-N` siblings — discover from index, never
  hardcode); detail `/job/{id}-{slug}` JSON-LD. `/jobs.rss` optional
  incremental (404 on AvA sample — tolerate). Never `/api/v1/*`,
  `/api/jobs`, or robots-disallowed `/clk/*` etc.
- **Completeness:** FULL iff all job sitemaps 200 + 100% detail success.
  RSS is an early signal only. Valid empty: RSS 0 items + index without
  job sitemap (siliconflorist case) with index fetched OK.
- **Caveats:** per-board robots crawl-delay (AvA 1 s — template honours
  per-host crawl-delay over the 0.5 rps default); CF challenge on some
  board landings (stop-instance rule); board detection per host
  (migrated boards exist — re-detect, JobBoard.io legacy boards land here).
- **Detail:** required (JSON-LD); apply CTA/`getApplyUrl` parsing; never
  store `/clk/` URLs.
- **DEP-C-16 draft:** availability=detail-required; format=JSON-LD
  description HTML; detail_fetch_route=job page JSON-LD;
  budget_class=detail-required; rate_domain=board host (per-instance);
  extraction_state_mapping=needs_detail until fetched; languages=per-board
  detect; stability=sitemap `lastmod` + RSS `pubDate` + hash;
  coverage_claim_basis=sitemap enumeration + detail-success arithmetic.
- **Contract tests:** both sitemap variants; range termination on empty
  page; RSS 404 tolerated; `/clk/` URL never emitted as apply_url.
- **Tenant evidence (pass):** 2 instances (AvA + siliconflorist) incl.
  RSS-404 and empty-board cases — best edge-case set in family.
  **Ownership:** sitemap-engine group; shares engine with Wave 3 boards.

### 2.9 SmartJobBoard — sitemap + capped RSS (FULL-conditional)

- **Route (pass):** `GET /sitemap.xml` → `/job/{id}/{slug}/` URLs
  (completeness source); `GET /rss/` (canonical `/feeds/rss.xml`) →
  latest-N incremental; detail JSON-LD. Never `/application-redirect/`.
- **Completeness:** FULL iff sitemap OK + 100% detail success + RSS-only
  IDs resolved (RSS link ⊄ sitemap → fetch + flag sitemap lag). **RSS
  capped ~50 items (observed) — RSS-only runs are incremental, never
  FULL; asserted in code (§1.7).** Conditional GET for the large RSS
  payload.
- **Caveats:** `directApply=false` common → apply_url = job URL (honesty,
  A10); RSS description fallback needs leading location/company lines
  stripped (only when LD description absent).
- **Detail:** required (JSON-LD: salary min/max + currency + period,
  employmentType, directApply).
- **DEP-C-16 draft:** availability=detail-required; format=JSON-LD;
  detail_fetch_route=job page JSON-LD; budget_class=detail-required;
  rate_domain=board host; extraction_state_mapping=needs_detail until
  fetched; languages=per-board detect; stability=sitemap `lastmod` + RSS
  `pubDate` + hash; coverage_claim_basis=sitemap enumeration +
  detail-success + RSS-subset reconciliation.
- **Contract tests:** RSS-cap guard (50-item RSS + larger sitemap → RSS
  run labelled incremental); RSS-only ID resolution; redirect URL never
  emitted.
- **Tenant evidence (pass):** sitemap + RSS + detail + home samples +
  robots + log (1 instance — second instance at build).
  **Ownership:** sitemap-engine group.

## 3. Readiness ranking and Wave 2 sequencing proposal

Ranking basis: proof-shape strength × evidence completeness × template
reuse value. All nine are LV-ceiling (**estimated**); ranking orders
build risk, not eligibility.

| Rank | Platform | Why here |
|---|---|---|
| 1 | Teamtailor | Cleanest FULL proof (chain exhaustion), richest fields, JSON path reuses `parse_json_bounded` |
| 2 | Jobvite | Proves bounded-XML helper + single-response shape; large-board sample (276) already on file |
| 3 | Dover | Proves set-equality shape + sitemap cross-check module reused by HiringThing upgrade and Wave 3 |
| 4 | HireBridge | Rebuild-lag gate + superset sanity; JSON variant reuses JSON path |
| 5 | JazzHR | Rebuild-lag pair; adds eligibility machine + enrichment hook |
| 6 | HiringThing | Smallest surface; PARTIAL label honest; sitemap upgrade reuses Dover module |
| 7 | Niceboard | Sitemap engine v1 (two variants + empty-board case on file) |
| 8 | SmartJobBoard | Engine reuse + RSS-cap guard; one instance on file |
| 9 | WeRecruit | Engine reuse but title-parser fragility + platform-scale convergence unmeasured — last, with the engine already proven |

**Sequencing proposal (one Wave 2 prompt, three internal slices):**

1. **Template slice (ranks 1–3):** shared template (§1) + Teamtailor,
   Jobvite, Dover. Proves all three feed proof shapes and the bounded-XML
   helper. Gate: A1–A24 per connector + template contract suite green.
2. **Lag/eligibility slice (ranks 4–6):** HireBridge, JazzHR, HiringThing.
   Adds generation-stamp closure gate, eligibility state machine,
   enrichment hook.
3. **Sitemap-engine slice (ranks 7–9):** Niceboard, SmartJobBoard,
   WeRecruit. Builds the sitemap+detail engine Wave 3 reuses; WeRecruit
   convergence measurement is this slice's acceptance risk.

One preservation push + S1 cycle at wave end (M3), or per-slice pushes
if the coordinator prefers smaller milestones — either fits the
incremental preservation directive; per-slice is recommended.

## 4. File ownership

| Owner | Files |
|---|---|
| Coordinator | `connectors/feeds.py` (template: fetch wrappers, completeness engine, eligibility machine, sitemap cross-check), `parsing.py` XML helper addition, registry lines, URL policies, parametrized DB tests, `docs/platforms.md`, coverage migration, checkpoint/register |
| Slice 1 workstream | `teamtailor.py`, `jobvite.py`, `dover.py` + offline tests + fixtures + evidence packs |
| Slice 2 workstream | `hirebridge.py`, `jazzhr.py`, `hiringthing.py` + tests/fixtures/packs |
| Slice 3 workstream | `niceboard.py`, `smartjobboard.py`, `werecruit.py` + tests/fixtures/packs; sitemap-engine components proposed to coordinator for Wave 3 reuse |
| Track F | A22 review of `parse_xml_bounded`; A21–A24 verification scope extends to the 9 new connectors at wave acceptance |
| Track B | Limiter-surface review of feed hosts (platform-shared hosts: Dover, HireBridge, JazzHR feed, Jobvite feed, WeRecruit — quota attribution per Gate 1B domains) |
| Track C | DEP-C-16 v1 declarations consumed; detail-budget convergence for slice 3 |

Shared files frozen during the wave except coordinator edits (Wave 1a
pattern). Zero -03 edits to `db/ingestion.py` (M11).

## 5. Cross-cutting obligations

- **A1–A24:** feed-specific readings — A3 oracle arithmetic per §1.3;
  A4 truncation→incomplete via closing-root requirement; A13 cadence
  classes (§1.1) + Gate 1B host-attribution verification (platform-shared
  feed hosts make host-vs-source domain attribution a real test, not a
  formality); A15 strict for Dover; A21 multi-MB feeds within caps
  (**pass** headroom); A22 XML helper reviewed by F; A23 redirects
  (Dover app→jobs 302, Jobvite NoJobs) host-validated.
- **Live verification (M10):** ≤3 tenants/platform, ≤150 requests,
  robots-first. Slice 3 detail fetches count against the request budget —
  WeRecruit verification tenant must be a single board subset, never a
  platform-wide detail sweep.
- **Recruitee reuse (out of scope):** the `/api/feeds/offers.xml`
  continuity verification (deadline 2027-02-10, `specs/recruitee.md`) is
  implemented-connector maintenance needing its own approval; it may
  reuse this template's XML path + contract harness when approved.
  Wave 2 must not absorb it.
- **Coverage migration:** one for Wave 2, centrally allocated after
  Track E 0025 + B limiter migration landing order (M9).

## 6. Skipped items and risks

Skipped (not checked): live endpoint liveness today (**not measured** —
discovery evidence is 2026-12-07; each platform's bounded live check
re-proves); second-tenant captures for HiringThing/SmartJobBoard;
WeRecruit full-sitemap parse cost; Jobvite NoJobs redirect behaviour
(**partial** evidence); Teamtailor `next_url` multi-page behaviour (no
multi-page tenant observed — chain loop is documented-shape only until a
large tenant is verified).

Risks:

1. **Dover large-board truncation** — single-response completeness is
   unproven at scale; set-equality proof catches it, but a truncated feed
   would cap Dover at PARTIAL until pagination is discovered. Acceptance
   requires a large-board tenant.
2. **WeRecruit convergence cost** — 20/run detail budget vs ~22.6k offers
   platform-wide: per-board FULL may take many runs; if detail cost per
   board is high, WeRecruit's honest label could cap at DOCUMENTED for
   large boards. Measure in slice 3 before claiming LV.
3. **Feed-disablement prevalence unknown** — Teamtailor/JazzHR/Jobvite
   eligibility rates across real tenants are **not measured**; if most
   tenants disable feeds, HTML fallbacks (Wave 3 engine) become the
   primary path and Wave 2 scope grows. Onboarding probes measure this.
4. **XML helper A22 strength** — streaming bounds are designed stronger
   than the HTML post-parse precedent, but F's review may require
   pre-parse DTD scanning; budgeted as a coordinator-owned fix, not a
   per-connector change.
5. **Rebuild-lag closure honesty** — HireBridge/JazzHR closures lag ≤24 h
   by design; product surfaces must not present feed-lag closures as
   real-time (few-second objective applies to refresh/visibility, not
   upstream detection latency).

## Artifacts

- This file: `FEED_FAMILY_PREP.md` (D3 deliverable).
- Evidence basis: discovery specs/samples per platform (paths cited
  inline), `WAVES_FEASIBILITY.md` §3.3, review §§17/19–20/22–23.
- No code, fixtures or live requests were produced by this preparation.
