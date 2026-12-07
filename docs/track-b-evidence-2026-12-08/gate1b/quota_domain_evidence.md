# Gate 1B input — per-platform quota-domain evidence table (M17/M3) — REVISED (Track C2)

**Prompt:** JI-PROMPT-2026-12-08-01 (approved 2026-12-08 with M22–M29; Gate 0 passed, pin `e17b5633…`) · **Track:** C2 (quota-domain corrections) · **Date:** 2026-12-08
**Coverage:** 78/78 platforms (58 ATS + 20 job boards). Full detail: `quota_domain_evidence.csv` (same directory). Coverage accepted by Uzair as a research deliverable; this revision applies his six pre-Gate-1B corrections. **Gate 1B selection itself is not decided here** — the lead owns it, with the throughput model (separate track) still to come.

> **Binding note for Gate 1B (correction 4):** PostgreSQL coordination benchmarks (Gate 1A/2B) measure **our internal cost only** and are **never justification for raising upstream traffic quotas**. Upstream caps change only on upstream evidence: documented limits, U-03/vendor confirmation, or publication-review terms. A faster limiter makes us *able* to pace correctly at a given cap; it never makes a higher cap permissible.

## Changelog (Track C2 revision)

- **Four independent evidence fields per row** (correction 1), each labelled verified / documented / assumed-conservative / not measured / blocked: (a) hostname verification, (b) quota-domain verification, (c) numeric quota verification, (d) extraction authorization. The old single rolled-up row label is retained only as `previous_rolled_up_label` for traceability; no summary may hide a weak field behind a strong one.
- **28 rows corrected** (correction 2): all 10 formerly-"verified" rows had assumed/absent aggregate quotas behind the label; 18 formerly-"documented" rows had route splits, unpublished values or unstated scopes. Each is listed in §Corrected rows with before/after.
- **Constraint types distinguished** (correction 3): pacing, burst, concurrent ceilings, daily/hourly window quotas and polling-frequency constraints are recorded separately per row in `constraint_types`, each with value, scope and label; unknown types say so.
- **Binding benchmark note added** (correction 4, above).
- **Extraction authorization made explicit** (correction 5): 17 routes flagged NOT ACTIVATABLE (blocked / auth-gated / robots-restricted); all other routes are ELIGIBLE-PENDING-PUBLICATION-REVIEW (zero publication approvals today). Domain analysis is retained for ineligible routes.
- **0.5 rps platform-wide default reclassified** (correction 6): it is a **Gate 1B candidate default, not approved permanent policy**, pending the throughput model; per-platform alternatives where documented quotas differ are listed in §Candidate defaults.
- Sources unchanged: discovery specs (78/78), `platform_api_matrix.csv`, connector code read-only. No live upstream requests; no repo changes. Every changed cell cites its spec/verification basis in the CSV basis columns.

## Field definitions (explicit assumptions)

- **Hostname verification** — the API host(s) actually used were exercised/identified in spec verification. `verified` = host fetched in verification; `documented` = pattern/partial/docs-only; `blocked` = host unreachable/blocked; `not measured` = no tenant host identified.
- **Quota-domain verification** — which domains exist (source/host/platform/shared) and their keys, from host-sharing/tenant-addressing evidence. Regional/shared separateness unknown ⇒ `assumed-conservative` (single platform domain). Aggregate *values* belong to the numeric field, not this one.
- **Numeric quota verification** — the numeric limit value + scope governing the **extraction route**. Official-API-only quotas are recorded as route-tagged constraints and do not upgrade the extraction-route label. Our 0.5 rps candidate default is never an upstream quota.
- **Extraction authorization** — whether extraction on this route may be activated at all: publication-approval state (zero approvals today), robots posture, auth gating, technical blockedness. `NOT ACTIVATABLE` routes stay ineligible regardless of domain analysis.
- Domain keys unchanged from Track C: `source:{platform}:{tenant}`, `host:{hostname}`, `platform:{platform}`, shared keys as listed per row. Self-hosted boards (WP Job Manager, eJobSite Software): source+host only.

## Field-level counts (78 rows; bucketed by leading label — partial scopes are spelled out per row in the CSV)

| Field | verified | documented | assumed-conservative | not measured | blocked |
|---|---|---|---|---|---|
| Hostname verification | 71 | 3 | 0 | 0 | 4 |
| Quota-domain verification | 43 | 1 | 34 | 0 | 0 |
| Numeric quota verification | 6 | 9 | 2 | 61 | 0 |
| Extraction authorization (label) | 0 | 34 | 0 | 27 | 17 |

Reading: hostname structure is strong (71 verified); **numeric quota is the weak field (61/78 not measured)** — the old rolled-up counts (verified 10 / documented 18 / assumed-conservative 50) hid this. Extraction authorization status: **61 ELIGIBLE-PENDING-PUBLICATION-REVIEW, 17 NOT ACTIVATABLE**.

## Constraint-type coverage (rows with a known constraint of each type)

| Type | Rows | Platforms |
|---|---|---|
| pacing (known value) | 13 | csod, leverco, smartrecruiters, jazzhr, kulaai, freshteam, teamtailor, manatal, jboardio, jobboardcom, jobiqo, niceboard, talenetic |
| burst (known value) | 2 | kulaai, workable |
| concurrent ceiling (known value) | 1 | smartrecruiters |
| daily quota (known value) | 1 | jobvite |
| hourly window quota (known value) | 1 | kulaai |
| polling constraint (known/inferred) | 3 | hirebridge, personio, jazzhr |

All other rows: constraint types unknown/unpublished (recorded per row in `constraint_types`). Concurrency-1 and 0.5 rps figures in specs are **our operating defaults, not upstream quotas**, and are not counted above.

## Corrected rows (before → after; numeric-quota field)

| Platform | Old rolled-up label | Numeric-quota label now | What the old label hid |
|---|---|---|---|
| adp | documented | not measured (extraction route) / documented (official-API existence) | Marketplace throttling documented generally for official API; public extraction endpoint unpublished |
| bamboohr | documented | not measured (value) / documented (existence) | 429+Retry-After throttling documented for official API since 2026-09-16; numeric scope unpublished; public careers route unpublished |
| comeet | documented | not measured (value) / documented (existence + per-IP scope) | IP throttling documented with no numbers; shared per-IP domain existence documented, numeric value unpublished |
| csod | verified | verified (host spacing) / not measured (platform aggregate) | Crawl-delay 10 verified on both sampled csod.com hosts (spec robots); platform-family aggregate value unpublished — old row label "verified" hid the assumed aggregate |
| eightfoldai | documented | not measured (extraction route) / documented (customer-API existence) | Customer API per-endpoint limits documented; public extraction endpoints unpublished |
| freshteam | documented | documented (official API route) / not measured (public extraction route) | Per-plan limits govern the official API route only; the public HTML extraction route has no published limit — old "documented" hid the route split |
| hibob | documented | not measured (extraction route) / documented (official-API headers) | Official API publishes rate-limit headers; public endpoint numeric unpublished |
| hirebridge | verified | assumed-conservative (polling) / not measured (pacing) | No published limit; <=1/day poll cap is inferred from daily feed-rebuild cadence, not an upstream-stated quota — old "verified" described route verification, not quota verification |
| icims | documented | not measured (value) / documented (existence) | CDN rate-limiting per domain documented; numeric values unpublished |
| jazzhr | documented | documented (source quotas) / not measured (feed-host aggregate) | Feed cadence + keyed-API limit documented per account; shared feed-host (app.jazz.co) aggregate pacing unpublished — old "documented" hid the aggregate gap |
| jobvite | documented | documented (daily quota) / not measured (feed-host pacing) | Job Feed API 500/day/customer documented; feed-host aggressive limiting only inferred/reported |
| kulaai | documented | documented (source credential) / not measured (platform aggregate) | Per-key/per-account quotas documented; platform-wide aggregate across keys unpublished — old "documented" covered source scope only |
| leverco | verified | verified (api.lever.co spacing) / not measured (EU + platform aggregate) | Crawl-delay 1 verified in spec for api.lever.co; api.eu.lever.co spacing and regional quota separateness not measured — old "verified" covered only the US host |
| manatal | documented | documented (value) / assumed-conservative (scope) | 100/min core guidance in spec with scope unstated; career-page limit unpublished |
| paradox | documented | not measured (value) / documented (existence) | Endpoint rate limiting documented; values unpublished |
| personio | verified | assumed-conservative (polling) / not measured (pacing) | No published limit; <=1/board/15min is inferred from CDN s-maxage=3600 cache behaviour, not an upstream-stated quota — old "verified" hid the inference |
| polymer | documented | not measured (value) / documented (existence) | Rate limiting documented; numeric limit unpublished |
| smartrecruiters | documented | documented (value) / assumed-conservative (scope) | Published 10 rps / 8 concurrent with X-RateLimit-* headers (spec); scope per-IP vs per-client not stated — treated as platform/host aggregate conservatively |
| teamtailor | documented | documented (official API route) / not measured (feed route) | 50 requests/10s governs the official API route; feed extraction route unpublished |
| workable | documented | documented (third-party burst observation) / not measured (sustained pacing) | Burst behaviour third-party-observed, not upstream-published; sustained/platform aggregate unpublished |
| zohorecruit | documented | not measured (extraction route) / documented (OAuth-API credits) | Zoho API credits govern OAuth API; public endpoint unpublished |
| ejobsitesoftwarecom | verified (self-hosted per spec: no operator aggregate surface) | not measured | Self-hosted domain structure is verified, but no upstream numeric quota is published; 0.5 rps in the old row is our candidate default, not an upstream quota — old "verified" hid th |
| jboardio | documented | documented (value) / assumed-conservative (API scope) | 100/min documented with scope unstated; crawl-delay verified on tested board only |
| jobboardcom | verified | verified (vendor host only) / not measured (per-board) | Vendor robots Crawl-delay 0.2 verified on vendor host; no tenant board verified (PARTIAL) — per-board numeric quotas not measured; old "verified" overstated tenant-level verificati |
| jobiqo | verified | verified (one tested board) / assumed-conservative (platform-wide) | Crawl-delay 10 verified on nursingtimesjobs only; other boards carry their own robots values — platform-wide numeric is per-board, not a single verified value |
| niceboard | verified | verified (one tested board) / assumed-conservative (platform-wide) | Crawl-delay 1s verified on AvA board; per-board robots values vary — platform-wide numeric assumed until each board is read |
| talenetic | verified | verified (one tested board) / assumed-conservative (platform-wide) | Crawl-delay 10 verified on nurses.co.uk only; per-board robots values vary |
| wpjobmanager | verified (self-hosted per spec: no operator aggregate surface) | not measured | Self-hosted domain structure is verified, but no upstream numeric quota is published; 0.5 rps is our candidate default, not an upstream quota |

## NOT ACTIVATABLE routes (17) — ineligible for activation; domain analysis retained

| Platform | Reason class | Basis |
|---|---|---|
| brassring | blocked (listing route unverified) | Detail verified; listing route UNVERIFIED (XHR timeout, list-form 500; session-bound anti-bot posture documented). No complete extraction route proven. |
| comeet | blocked (auth-gated) | Live extraction blocked: per-company publisher token required and not held (unauthenticated probe -> 400 Token is missing, verified 2026-12-07); shapes DOCUMENTED only. Domain analysis retained for if/when a token is app |
| kulaai | auth-gated | Per-tenant API token required (AUTH-401/403-VERIFIED); no approved credentials held. Requires approved credential decision before activation. |
| paradox | auth-gated | Account credentials required (AUTH-401/403-VERIFIED); no approved credentials held. |
| paycor | robots-restricted | robots.txt disallows all crawling on the public route; official API is per-legal-entity OAuth — no compliant unauthenticated extraction path (ROBOTS-RESTRICTED). |
| rival | robots-restricted | Tenant robots.txt disallows all crawling; no documented public API/feed (ROBOTS-RESTRICTED). |
| smartrecruiters | robots-restricted (policy decision pending) | API-host robots.txt disallows *; activation requires the Phase H publication-policy decision (platforms/smartrecruiters.md §18). Extraction route disabled until that decision. |
| talentreef | blocked (unreachable) | Production search host unreachable from VM (BLOCKED-UNREACHABLE); no verified extraction route. |
| ultipro | robots-restricted (policy decision pending) | Public board JSON route is gated by the robots decision (spec: do not enable until decided); route disabled pending policy decision. |
| zohorecruit | (JSON route) — robots caveat; HTML route eligible-pending-review | Public JSON route carries a robots caveat in spec; the HTML job-count route is robots-allowed. JSON route disabled pending robots policy decision; HTML route requires U-03 review. |
| artha | blocked (detail route bot protection) | Listing/sitemaps verified but detail route returns 403 bot protection; full extraction (listing+detail) not activatable compliantly today. |
| careersitecloud | blocked (no tenant identified) | Vendor host blocks fetches (403/502); no tenant host identified or verified. |
| ejobboard | blocked (vendor unreachable) | Vendor unreachable (empty reply); no tenant host or robots verified. |
| jobboardcom | robots-restricted (AI-bot disallowance; policy decision pending) | Vendor robots disallows AI bots and /_feeds/ (verified); per-tenant robots decides — activation requires policy decision + per-tenant robots compliance. |
| jobboardfire | blocked (bot protection) | Cloudflare bot block verified (403 on 2 instances); compliant route not established — do not circumvent. |
| jobboardio | blocked (bot protection, docs-only) | Genuine subdomains CF-blocked (docs-only verification); migrated Niceboard hosts must route to Niceboard connector instead. |
| wileymadgex | blocked (WAF on HTML route) | WAF 403 on HTML verified; sitemaps verified only — sitemap-only extraction requires a separate completeness decision. |

Route-split eligibilities (eligible only on the named route; the other route is NOT ACTIVATABLE): Dover (feed only; /api/ robots-disallowed), SAP SuccessFactors (RMK route; CSB route robots-disallowed where robots says so), Zoho Recruit (HTML route; JSON route robots-caveated), CareerPlug/JBoard/JobBoardly/Niceboard (public routes; keyed APIs need approved keys), Nodex/JobKit/SmartJobBoard/JobMount (robots-disallowed paths excluded).

## Decision-critical platforms (per-source-only enforcement would violate documented terms or multiply a shared-host aggregate)

| Platform | Documented quota / constraint | Scope | Domains |
|---|---|---|---|
| ADP (`adp`) | ADP Marketplace throttling applies (documented generally); public endpoint none published | official-API scope; public route unpublished | source+host+platform |
| Ashby (`ashby`) | no published limit; 0.5 rps; multi-MB responses on large boards | no published quota found in spec/matrix (NOT FOUND is not evidence of no limit) | source+host+platform |
| BambooHR (`bamboohr`) | Throttling = HTTP 429 + Retry-After since 2026-09-16 (documented, official API); public careers none published | throttling exists; numeric scope unpublished | source+host+platform |
| Comeet (`comeet`) | IP throttling documented, no numbers | per-IP shared across all Comeet tenants | source+host+platform+shared |
| CSOD (`csod`) | Robots Crawl-delay: 10 verified on csod.com hosts (both sampled tenants) | per-host spacing >=10s; family aggregate assumed | source+host+platform |
| Eightfold AI (`eightfoldai`) | Customer API per-endpoint limits (documented); public endpoints none published | per-customer API scope | source+host+platform |
| Freshteam (`freshteam`) | Official API per-plan: Trial 10/min, Growth/Pro 50/min, Enterprise 100/min (documented); public HTML route none published | per-account plan (official API route only) | source+host+platform |
| Greenhouse (`greenhouse`) | no published limit; 0.5 rps default | no published quota found in spec/matrix (NOT FOUND is not evidence of no limit) | source+host+platform |
| HiBob (`hibob`) | Official API publishes rate-limit headers max/remaining/reset (documented); public endpoint none | per-account API scope | source+host+platform |
| HireBridge (`hirebridge`) | No published limit; multi-MB daily-rebuilt feeds — poll <=1/day | per-tenant poll-frequency cap (rebuild cadence) | source+host+platform |
| iCIMS (`icims`) | CDN rate-limiting per domain (documented) | per tenant domain | source+host+platform |
| JazzHR (`jazzhr`) | Feed generated once/day per account, heavily rate-limited (documented); keyed API 240 calls/min per account (documented) | per-account (source) + shared feed host | source+host+platform |
| Jobvite (`jobvite`) | Job Feed API 500 calls/day per customer (documented); feed host aggressive limiting reported (inferred) | per-customer (source) + shared feed host | source+host+platform |
| Kula.ai (`kulaai`) | Job Board API 200 req/min per API key sustained, burst 12,000 (documented); general API 1,000 req/hour per account (third-party summary) | per-key/account (source credential) | source+host+platform |
| Lever.co (`leverco`) | Robots Crawl-delay: 1 on api.lever.co (verified in spec) | per-host spacing >=1s | source+host+platform |
| Manatal (`manatal`) | Core guidance 100/min (spec); no published career-page limit | scope unstated — treat as host/platform aggregate candidate | source+host+platform |
| Paradox (`paradox`) | 429 when exceeding endpoint rate limit, values unpublished (documented) | per-account/endpoint | source+host+platform |
| Personio (`personio`) | No published limit; CDN s-maxage=3600; poll <=1/board/15min | per-board poll-frequency cap (cache-driven) | source+host+platform |
| Polymer (`polymer`) | Rate-limited, 429 -> back off; numeric limit unpublished (documented) | scope unpublished | source+host+platform |
| SmartRecruiters (`smartrecruiters`) | Published 10 rps / 8 concurrent with X-RateLimit-* headers; operate 0.5 rps | scope (per-IP vs per-client) not stated in spec — treat as platform/host aggregate | source+host+platform |
| Teamtailor (`teamtailor`) | Official API 50 requests/10s + X-Rate-Limit-* (documented); feed route none published | per-tenant API key (official route only) | source+host+platform |
| Workable (`workable`) | Cloudflare burst throttling observed by third parties (~8 req/40s); no published limit | shared host apply.workable.com burst control | source+host+platform |
| Zoho Recruit (`zohorecruit`) | Zoho API credits/rate limits apply to OAuth API (documented generally); public endpoint none published | official-API credit scope; public route unpublished | source+host+platform |
| JBoard (`jboardio`) | Keyed API <=100 req/min documented; robots Crawl-delay 1 on tested board | API scope unstated; crawl-delay per board host | source+host+platform |

Two classes: **(a) documented quotas** (Comeet IP throttling; SmartRecruiters 10 rps/8 concurrent, scope unstated; CSOD crawl-delay 10 verified; Lever crawl-delay 1; JazzHR daily feed + 240/min keyed; Jobvite 500/day/customer; Kula 200/min/key; Freshteam per-plan; Teamtailor 50/10s; Manatal 100/min guidance; JBoard 100/min; iCIMS CDN per-domain; BambooHR/ADP/Paradox/Eightfold/HiBob/Polymer/Zoho documented throttling on official routes; Workable Cloudflare burst observed) — Gate 1B must set domain rates at or below these where they govern the extraction route, and record where an official-API quota does **not** govern the public route used (Freshteam/Teamtailor/HiBob/Zoho/ADP/Eightfold: public-route aggregate remains assumed-conservative). **(b) single-shared-host platforms with no published limit** (Greenhouse, Ashby, and every `SH` group member): the platform/host aggregate cap is itself the decision — per-source 0.5 rps alone allows N×0.5 rps on one host.

## platform ≠ host ≠ quota — flagged cases

- **One host, all tenants (platform aggregate = host aggregate):** Greenhouse `boards-api.greenhouse.io`, Ashby, Comeet, SmartRecruiters, Workable, ADP, Dayforce, Deel, Paylocity, Rippling, BrassRing, Dover, Gem, GoHire, HireBridge, Hireology, Jobvite, JOIN, Kula, PageUp, Paycor, Polymer, Recooty, TalentReef, Trakstar (`jsapi.recruiterbox.com`), TriNet, WeRecruit, Manatal. Tenant lives in path/token; per-source-only pacing is unsafe by construction.
- **Tenant subdomains, one operator (host per tenant, platform aggregate unpublished):** Breezy HR, Personio (.com/.de), Pinpoint, Recruitee, BambooHR, Freshteam, HiBob, HiringThing, Teamtailor, Zoho Recruit, CSOD, iCIMS, Oracle Recruiting (fa.{pod}), Taleo (+TBE), Workday (wdN shards), ApplicantPro, iSolvedHire, Avature, CareerPlug, Eightfold, Firststage, HireHive, Rival/SilkRoad, JazzHR (applytojob + shared feed host app.jazz.co).
- **Multi-host / regional platforms (quota separateness unknown → one platform domain):** Lever (api/api.eu), Paycom (www + tenant/regional), UltiPro (3 hosts), BrassRing (sjobs/krb-sjobs), Paradox (api/api.eu1), Personio (.com/.de), SAP SuccessFactors (hr.cloud.sap / successfactors.eu|.com / jobs2web / custom), Workday (wdN shards + myworkdaysite), Greenhouse (EU variant unverified).
- **Branded host ≠ operator (quota at backend, unknown):** Phenom People (employer careers domains; widgets host may differ from page host), SAP SuccessFactors (custom origins), plus custom-domain options on Teamtailor/Recruitee/Avature/Eightfold. Host domain paces the branded host; platform domain is the conservative backend aggregate.
- **Two platforms, one operator core:** ApplicantPro + iSolvedHire (shared feeds.* discovery hosts, identical robots posture, employers on either domain) → `shared:isolved-applicantpro-feeds` assumed-conservative for platform-wide discovery traffic.
- **Front-end over another ATS (dedup, not quota):** Phenom People and Paradox layer over downstream ATSs; extraction target is the ATS of record where covered — quota domains follow the actual extraction route.
- **Boards:** each board is an independent site; per-board robots/crawl-delay is the only verified constraint (Jobiqo/Talenetic 10s, Niceboard 1s, JBoard 1s on tested boards). Vendor-infra aggregates (CDN/proxy: Niceboard, JobBoard.io→proxy, Madgex) are assumed-conservative platform domains. JobBoard.io hosts migrated to Niceboard must be re-fingerprinted — the quota domain follows the actual operator. WP Job Manager and eJobSite Software are self-hosted: no platform domain.
- **Platform-wide discovery fetches are platform-domain requests:** Hireology/Dover/WeRecruit sitemaps, ApplicantPro/iSolvedHire feeds indexes — fetch once per cycle and cache; never per source.
- **API host ≠ careers host (both paced, host domain per hostname):** Ashby (api/jobs.ashbyhq.com), Lever (api/jobs + EU pair), Manatal (api.manatal.com / careers-page.com), SmartRecruiters (api/careers/jobs), Rippling (api/ats), Gem (api/jobs), Trakstar (jsapi vs hire boards), JazzHR (applytojob/app.jazz.co/api.resumatorapi.com). Extraction uses the API/feed hosts listed per row; careers hosts appear only in tenant addressing.

## Candidate defaults for Gate 1B (NOT approved policy — correction 6)

The **0.5 rps platform-wide aggregate** (all sources of a platform combined, wherever no documented aggregate exists) is presented as a **candidate default pending the throughput model** (separate track: Phase H source distributions, refresh tiers, sensitivity scenarios, pagination/retries/enrichment demand, fairness). It is **not approved as permanent policy**. Its purpose: adding tenants cannot multiply the operator-visible aggregate beyond one source's current rate. Gate 1B may adopt, amend per platform, or reject it on model + upstream evidence — never on coordination-benchmark speed (binding note above).

Per-platform alternatives where documented quotas differ (these bind regardless of the candidate default):

- **Spacing floors:** CSOD ≥10s/host-family (verified); Lever ≥1s (verified, US host); Jobiqo/Niceboard/Talenetic/JBoard/JobBoard.com per-board robots crawl-delay (verified per tested board; read per board).
- **Published ceilings:** SmartRecruiters ≤10 rps + ≤8 concurrent (scope assumed aggregate; operate well below); Kula ≤200/min/key + burst 12,000 + 1,000/hr/account; JazzHR keyed ≤240/min/account; Jobvite ≤500/day/customer; Freshteam per-plan (API route); Teamtailor ≤50/10s (API route); JBoard ≤100/min; Manatal 100/min guidance (scope assumed aggregate).
- **Polling caps:** Personio ≤1/15min/board and HireBridge ≤1/day (both assumed-conservative, cadence/cache-derived); JazzHR feed ≤1 generation/day/account (documented).
- **Burst control:** Workable shared-host burst ~8/40s (third-party observed) — burst domain required even if sustained pacing is lower.
- **Regional separateness:** one platform domain across regions/hosts until upstream evidence separates quotas (Lever EU, Paradox EU, UltiPro .ca, Personio .de, SAP families, Workday shards, Oracle pods, Taleo TBE).
- **Boards:** per-board robots crawl-delay where present; vendor-aggregate candidate default applies only to hosted SaaS vendors; self-hosted boards exempt from platform domain.
- **Unknowns stay labelled:** every assumed-conservative / not-measured field names its resolving evidence (U-03 publication review, vendor confirmation). NOT FOUND is unpublished, never unlimited.

## Full table (compact; CSV carries bases, constraint detail, flags and unknowns per row)

| Platform | Host | Domain | Numeric | Authorization | Domains | Critical |
|---|---|---|---|---|---|---|
| ADP (`adp`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| ApplicantPro (`applicantpro`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform+shared | no |
| Ashby (`ashby`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| Avature (`avature`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| BambooHR (`bamboohr`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| BrassRing (`brassring`) | verified | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| Breezy HR (`breezyhr`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| CareerPlug (`careerplug`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Comeet (`comeet`) | verified | documented | not measured | NOT ACTIVATABLE | source+host+platform+shared | YES |
| CSOD (`csod`) | verified | verified | verified | eligible-pending | source+host+platform | YES |
| Dayforce (`dayforce`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Deel (`deel`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Dover (`dover`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Eightfold AI (`eightfoldai`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| FirstStage (`firststage`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Freshteam (`freshteam`) | verified | verified | documented | eligible-pending | source+host+platform | YES |
| Gem.com (`gemcom`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| GoHire (`gohire`) | documented | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Greenhouse (`greenhouse`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | YES |
| HiBob (`hibob`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| HireBridge (`hirebridge`) | verified | verified | assumed-conservative | eligible-pending | source+host+platform | YES |
| HireHive (`hirehive`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Hireology (`hireology`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| HiringThing (`hiringthing`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| iCIMS (`icims`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| iSolvedHire (`isolvedhire`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform+shared | no |
| JazzHR (`jazzhr`) | verified | verified | documented | eligible-pending | source+host+platform | YES |
| Jobvite (`jobvite`) | verified | verified | documented | eligible-pending | source+host+platform | YES |
| JOIN.com (`joincom`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Kula.ai (`kulaai`) | verified | verified | documented | NOT ACTIVATABLE | source+host+platform | YES |
| Lever.co (`leverco`) | verified | assumed-conservative | verified | eligible-pending | source+host+platform | YES |
| Manatal (`manatal`) | verified | verified | documented | eligible-pending | source+host+platform | YES |
| Oracle Recruiting (`oraclerecruiting`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| PageUp (`pageup`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Paradox (`paradox`) | verified | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | YES |
| Paycom (`paycom`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Paycor (`paycor`) | verified | verified | not measured | NOT ACTIVATABLE | source+host+platform | no |
| Paylocity (`paylocity`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Personio (`personio`) | verified | assumed-conservative | assumed-conservative | eligible-pending | source+host+platform | YES |
| Phenom People (`phenompeople`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Pinpoint (`pinpoint`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Polymer (`polymer`) | verified | verified | not measured | eligible-pending | source+host+platform | YES |
| Recooty (`recooty`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Recruitee (`recruitee`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Rippling (`rippling`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Rival (`rival`) | verified | verified | not measured | NOT ACTIVATABLE | source+host+platform | no |
| SAP SuccessFactors (`sapsuccessfactors`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| SmartRecruiters (`smartrecruiters`) | verified | verified | documented | NOT ACTIVATABLE | source+host+platform | YES |
| talentReef (`talentreef`) | blocked | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| Taleo (`taleo`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Teamtailor (`teamtailor`) | verified | verified | documented | eligible-pending | source+host+platform | YES |
| Trakstar (`trakstar`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| TriNet (`trinet`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| UltiPro (`ultipro`) | verified | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| WeRecruit (`werecruit`) | verified | verified | not measured | eligible-pending | source+host+platform | no |
| Workable (`workable`) | verified | verified | documented | eligible-pending | source+host+platform | YES |
| Workday (`workday`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Zoho Recruit (`zohorecruit`) | verified | verified | not measured | NOT ACTIVATABLE | source+host+platform | YES |
| Artha (`artha`) | verified | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| CareerSiteCloud (`careersitecloud`) | blocked | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| eJobBoard (`ejobboard`) | blocked | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| ejobsitesoftware.com (eJobSite) (`ejobsitesoftwarecom`) | verified | verified | not measured | eligible-pending | source+host | no |
| JBoard (`jboardio`) | verified | assumed-conservative | documented | eligible-pending | source+host+platform | YES |
| JobBoard.com (`jobboardcom`) | verified | assumed-conservative | verified | NOT ACTIVATABLE | source+host+platform | no |
| Job Board Fire (`jobboardfire`) | blocked | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| jobBoardHQ (`jobboardhq`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| JobBoard.io (`jobboardio`) | documented | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| Job Boardly (`jobboardly`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| jobboardsoftware.com (Exenzo) (`jobboardsoftwarecom`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Jobiqo (`jobiqo`) | verified | assumed-conservative | verified | eligible-pending | source+host+platform | no |
| JobKit (`jobkit`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| JobMount (`jobmount`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Niceboard (`niceboard`) | verified | assumed-conservative | verified | eligible-pending | source+host+platform | no |
| Nodex (`nodex`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| SmartJobBoard (`smartjobboard`) | verified | assumed-conservative | not measured | eligible-pending | source+host+platform | no |
| Talenetic (`talenetic`) | verified | assumed-conservative | verified | eligible-pending | source+host+platform | no |
| Wiley Madgex (`wileymadgex`) | documented | assumed-conservative | not measured | NOT ACTIVATABLE | source+host+platform | no |
| WP Job Manager (`wpjobmanager`) | verified | verified | not measured | eligible-pending | source+host | no |

## Skipped / not measured

- No live upstream requests (constraint); unpublished quota values remain **not measured** — only domain structure and documented values are assigned.
- No new web lookup: specs already record NOT FOUND; resolving unpublished quotas is U-03/vendor work, flagged per row.
- ToS rate terms beyond robots: largely **not measured** (U-03). Robots posture unrecorded for 27 rows (authorization label not measured) — mandatory check at publication review.
- Throughput modelling of the 0.5 rps candidate default: separate track, **not measured** here; Gate 1B approval waits for it.
- Hosted behaviour of any assignment: **not measured** (M29).
