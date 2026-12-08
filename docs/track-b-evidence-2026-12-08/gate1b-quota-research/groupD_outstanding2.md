# Gate 1B Vendor Quota Research — Group D: Outstanding ATS + Job Boards Part 2

- **Prompt / assignment:** JI-PROMPT-2026-12-08-01, assignment B4 (Group D)
- **Research date (all accesses):** 2026-12-08
- **Scope:** 35 platforms — 17 ATS, 18 job boards. Read-only research. No vendor was contacted; no code was changed; nothing was pushed.
- **Baseline read first:** `../gate1b/quota_domain_evidence.md` (and its companion `.csv` in the same directory). Baseline distinctions preserved throughout: constraint types (pacing / burst / concurrency / daily-quota / polling-frequency) kept distinct; quota domains (source vs host vs platform vs shared) kept distinct; current initial default **0.5 RPS platform+host, concurrency 1/source** for undocumented platforms; for boards, per-board robots crawl-delay is the verified constraint class.
- **Evidence rule applied:** quota claims rest only on official vendor sources (developer docs, API references, help centers, terms, robots policy pages). Third-party blogs, forums, aggregators and directories were treated as unverified leads only and never used as evidence; where a third-party figure exists it is named as a lead and excluded from the finding. robots.txt values were not re-fetched in this session because no search returned a direct official robots URL for the board vendors (URLs were never guessed); crawl-delay values marked "baseline-verified" come from the baseline evidence file's prior spec verification.
- **Reference arithmetic for safety flags:** 0.5 RPS = 30 requests/min = 5 requests/10 s = 43,200 requests/day if sustained for 24 h, with 2 s spacing and concurrency 1 per source. Sustained-24 h is the worst case; real per-source extraction is normally bursty and shorter, but a default is only cleared against a documented limit if it holds sustained, unless the duty cycle is itself bounded. The 0.5 RPS figure is a Gate 1B *candidate* default, not approved permanent policy; internal PostgreSQL benchmark results never justify raising an upstream quota.
- **Access failures recorded, not retried:** page opens for the TalentReef API Terms (Mitratech) and the UKG rate-limiting page failed with a browser-service rate-limit error; the SAP Help Portal rate-limits page returned no extractable text; the Phenom developer portal is script-rendered and returned near-empty text. For those platforms the finding rests on the official search-result excerpt, and is labelled as such.

## Verification classes

- **verified-official** — a numeric limit in official vendor material (or baseline-verified official robots evidence) that governs the public extraction route itself.
- **documented-official** — official vendor material states that throttling/a limit exists, but the numeric value, its scope, or its applicability to the public extraction route is only partial (e.g. the numeric value governs an authenticated API while the public route is unpublished).
- **assumed** — a value taken from convention without official evidence. **None used in this report:** no upstream quota was assumed; where no official numeric limit exists the row says so.
- **not-found** — no official quota documentation found. Recorded as "unverified — no official numeric limit found", with a drafted vendor clarification requirement (questions + channel). No vendor was contacted.

## Standard vendor clarification questions (Q1–Q6)

Where a platform section says "clarification required (Q1–Q6)", the exact questions to put to the vendor are:

- **Q1.** What is the numeric request-rate limit (value, unit, and window) governing automated read access to published job listings (a) via your public careers/feed route and (b) via your authenticated API, stated separately for each route?
- **Q2.** What is the scope of each limit — per source IP, per API key/client, per tenant/board, per host, or a platform-wide aggregate across all tenants/boards?
- **Q3.** Which constraint types apply in addition to pacing: burst allowance, concurrency ceiling, hourly/daily quota, minimum spacing between requests, polling-frequency limit, or a feed-generation cadence?
- **Q4.** What happens when a limit is breached — HTTP 429, a `Retry-After` header, rate-limit response headers (please give header names and semantics), temporary block, or account action?
- **Q5.** (Boards / multi-tenant hosts) Is there a vendor-default robots.txt Crawl-delay or crawler policy for hosted boards/tenants, and may the board/tenant operator override it?
- **Q6.** Is automated extraction of published listings at up to 0.5 requests/second aggregate (platform+host), concurrency 1 per source, permitted under your terms? If not, what rate and pattern are permitted, and is there an approved aggregator/partner route?

Platform-specific route names and the exact channel are given in each section. These are drafts only — **no vendor contact was made**.

---

## 1. Per-platform table

Access date for every row: **2026-12-08**. "Route applicability" states whether the documented limit governs the public extraction route (public careers pages / public feeds / per-board pages) or only an authenticated API.

| # | Platform | Finding | Value + unit | Scope | Constraint type | Route applicability | Verification class | Source URL | Quote (exact, short) | Safety flag vs 0.5 RPS |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | pageup | Official error-handling docs state a daily rate limit exists (429); numeric value not published | Daily limit, value unpublished | Unstated (per API client presumed, not stated) | Daily-quota | Authenticated API (OAuth); public careers route unpublished | documented-official | https://developers.pageuppeople.com/Content/error-handling | "Rate limit exceeded \| The daily rate limit has been exceeded." | ⚠ UNVERIFIED — a daily cap exists but its value is unpublished; 0.5 RPS sustained = 43,200/day cannot be cleared against it |
| 2 | paradox | Official API reference documents 429 rate limiting; values not published; auth-gated, NOT ACTIVATABLE | Unpublished | Per endpoint (wording) | Request-rate | Authenticated API only; no public route | documented-official | https://readme.paradox.ai/reference/overview | '429 "Too Many Requests," indicating that the client is exceeding the endpoint's rate limit' | ⚠ UNVERIFIED — no numeric value published (platform not activatable in any case) |
| 3 | paycom | No public official developer portal or rate documentation found; all numeric figures are third-party leads | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 4 | paycor | Official API guide: 1,000 calls/min per Application; public route robots-restricted, NOT ACTIVATABLE | 1,000 calls/min | Per Application (authenticated) | Request-rate | Authenticated API only (per-legal-entity OAuth); does not govern the public route | documented-official | https://developers.paycor.com/guides | "The API rate limit is 1000 calls per minute per Application." | ✅ No exceed vs documented API limit (30/min ≪ 1,000/min); public route not activatable regardless |
| 5 | paylocity | Official Weblink API limits published (general + endpoint-specific); recruiting public route unpublished | 25 calls/s general; 3–20 calls/s by endpoint | Per Weblink API user | Request-rate (+ burst on some endpoints) | Weblink API only — page states Weblink limits differ from other Paylocity APIs; public recruiting route unpublished | documented-official | https://developer.paylocity.com/integrations/reference/rate-limits-weblink | "We have set a general rate limit for Weblink API users, permitting up to 25 calls per second." | ✅ No exceed vs documented Weblink limits; ⚠ public-route limit unverified |
| 6 | phenompeople | Official developer portal exists; OAuth 2.0 required, access via support ticket / Marketplace; no numeric limit found | — | — | — | Authenticated APIs; public branded careers route unpublished | not-found | https://developer.phenom.com/getStarted (portal; no numeric limit in accessible official text) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 7 | recooty | Official help explicitly states no published per-minute limit currently applies; 429 still possible; API-key job-listing endpoints power careers feeds | No published per-minute limit | Per API key (endpoints are key-gated, not plan-gated) | Request-rate (unpublished threshold) | Route-relevant: the three job-listing endpoints are the careers-feed route | documented-official | https://help.recooty.com/en/articles/16497351-connect-recooty-to-your-own-systems-with-the-recooty-api | "Recooty does not currently apply a published per-minute limit to these endpoints." | ⚠ UNVERIFIED threshold — vendor states no published limit, but an unpublished 429 threshold exists; tight polling is vendor-discouraged |
| 8 | rival | No official API/rate documentation found; public route robots-restricted, NOT ACTIVATABLE | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found (platform not activatable in any case) |
| 9 | sapsuccessfactors | Official standardized API rate limits (2608 release): tenant-wide 600/min soft; endpoint caps 25/min and 75/min; hard limits phased in | 600 requests/min tenant-wide; 25/min ($metadata, $batch, upsert); 75/min SOAP | Per tenant (tenant-wide); per endpoint for caps | Request-rate | Authenticated SuccessFactors APIs; public RMK/CSB careers-route applicability partial/unpublished | documented-official | https://community.sap.com:443/t5/human-capital-management-blog-posts-by-sap/introducing-api-rate-limits-for-sap-successfactors-what-you-need-to-know/ba-p/14446838 ; KBA excerpt: https://userapps.support.sap.com/sap/support/knowledge/en/3792944 | "Why SAP SuccessFactors sets 600 API requests per minute as the soft rate limit threshold?" | ⛔ CONDITIONAL EXCEED — 0.5 RPS = 30/min exceeds the 25/min endpoint caps ($metadata/$batch/upsert) if sustained against those endpoints; tenant-wide 600/min not exceeded |
| 10 | talentreef | Official Mitratech API Terms state present limits 10/s per IP and 10/s per session/bearer token (official search excerpt; page open failed, not retried); blocked, NOT ACTIVATABLE | 10 requests/s per IP; 10 requests/s per session/token | Per IP and per session/bearer token | Request-rate | API Terms govern API use; public search-index route applicability unstated | documented-official | https://mitratech.com/legal-notice/talentreef-api-acceptable-use-policy/ | "Our present rate limits are 10 requests per second per IP address, as well as 10 requests per second per session/bearer token." | ✅ No exceed vs documented limits (0.5 ≪ 10/s); platform not activatable in any case |
| 11 | taleo | Official Oracle docs: max 20 concurrent web-service calls per JVM; max 25,000 web-service calls/day; export caps | 25,000 calls/day; 20 concurrent; 200 records/call; 250,000 export records/day | Per JVM (concurrency); per tenant (daily) | Daily-quota + concurrency | Authenticated web services; public careers route unpublished | documented-official | https://docs.oracle.com/en/cloud/saas/taleo-enterprise/24c/otwsu/c-apicallbasics.html | "Maximum of 25,000 Web service calls per day" | ⛔ CONDITIONAL EXCEED — 0.5 RPS sustained = 43,200/day exceeds the 25,000/day web-service cap if the authenticated route is used; concurrency 1 is within the 20/JVM cap; public-route limit unverified |
| 12 | teamtailor | Official API: bucket of 50 requests/10 s, then 429, with X-Rate-Limit-* headers; partner XML feed generated 3×/day; public RSS feed documented, numeric unpublished | 50 requests/10 s (API); feed generation 3/day (partner feed) | Per API key (authenticated); per feed (generation cadence) | Request-rate/burst (API); polling-frequency (feed) | API numeric verified for authenticated route; feed route governed by generation cadence; public RSS numeric unpublished | documented-official | https://docs.teamtailor.com/ ; https://partner.teamtailor.com/job_boards/direct_apply/ | "You get a bucket of 50 requests every 10 seconds." / "It's generated three times a day." | ✅ No exceed vs API bucket (5 vs 50 per 10 s); ⚠ POLLING-FREQUENCY — partner feed polls above 3/day/feed exceed the generation cadence; RSS cadence unverified |
| 13 | trinet | Official docs reserve quota rights; numeric value not published; OAuth client-credentials, credentials on request | Unpublished | Unstated | Quota (type unstated) | Authenticated API; public TriNet Hire route unpublished | documented-official | https://developers.trinet.com/authentication-and-authorization | "Quota - TriNet reserves the right to limit the number of calls you are allowed to make for a specified period of time." | ⚠ UNVERIFIED — quota right reserved, no numeric value published |
| 14 | ultipro | Official UKG docs (search excerpt; page open failed, not retried): API gateway quotas normally over 1 minute, 429 on excess, 1 s default retry delay; numeric unpublished; robots decision pending, NOT ACTIVATABLE | Unpublished (1-minute quota window) | Per API client | Request-rate (quota window 1 min) | Authenticated UKG Pro API; public recruiting route unpublished | documented-official | https://developer.ukg.com/hcm/docs/api-rate-limiting | "UKG Pro API management strategy employs an API gateway to manage quotas and rate limits for how many API calls an API client can make over a particular time period, normally 1 minute." | ⚠ UNVERIFIED — quota window documented, numeric value unpublished |
| 15 | werecruit | No official API/rate documentation found | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 16 | workday | Official Batch Protocol reference lists 429 among returnable codes; no numeric RPS published in opened official pages; tenant-throttling/RaaS figures exist only in third-party summaries (leads, excluded) | Unpublished | Per tenant (throttling is tenant-scoped in third-party summaries — unverified) | Request-rate (429 throttling) | Authenticated APIs; public myworkdayjobs route numeric unpublished | documented-official | https://developer.workday.com/documentation/GUID-dfa9b242-e0e6-4235-a0a8-f3cb64736586-enHYPHENus/ReferenceBatchProtocolRESTAPI | "429 - Too many requests." | ⚠ UNVERIFIED — throttling documented, no official numeric limit found |
| 17 | zohorecruit | Official OAuth API credit system: rolling 24 h credits by edition (Free 5,000 … Enterprise 15,000+1,000/user, max 1,000,000); concurrency per user/app 5/10/15/20; no per-minute time restriction within concurrency | 5,000 credits/24 h (Free) up to 1,000,000 (Enterprise max); concurrency 5–20 | Per organization/user/app (credit pool); per user/app (concurrency) | Daily-quota (rolling 24 h credits) + concurrency | Authenticated OAuth API; public route unpublished | documented-official | https://www.zoho.com/recruit/developer-guide/apiv2/limits.html | "The API call limit has a rolling 24 hours window, from the start of the call." | ⛔ CONDITIONAL EXCEED — 0.5 RPS sustained = 43,200 calls/day exceeds Free (5,000) and low-licence credit pools if the OAuth route is used; concurrency 1 within all edition caps; public-route limit unverified |
| 18 | artha | Official docs site exists; no rate-limit documentation found; detail route bot-protected (403), NOT ACTIVATABLE | — | — | — | — | not-found | https://docs.arthajobboard.com (docs site; no rate documentation found) | — | ⚠ UNVERIFIED — no official numeric limit found (platform not activatable in any case) |
| 19 | careersitecloud | Blocked: vendor host unreachable (403/502), no tenant identified; no official rate documentation found | — | — | — | — | not-found | — (explicit not-found; blocking reason recorded) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 20 | ejobboard | Blocked: vendor unreachable; searches returned JobBoard.io material, not eJobBoard official docs | — | — | — | — | not-found | — (explicit not-found; blocking reason recorded) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 21 | ejobsitesoftwarecom | Self-hosted software: vendor states no vendor-imposed daily import limit; extraction pacing is operator-set per installation; request-rate numeric not published | No vendor daily limit (imports); request-rate unpublished | Per installation (self-hosted; no vendor aggregate) | Daily-quota (explicitly none, vendor side) | Self-hosted boards: the operator's host governs; vendor imposes no aggregate | documented-official | https://ejobsitesoftware.com/category/api/ | "There's no limit imposed by eJobsite, but the external APIs you import from may enforce their own rate limits" | ✅ No vendor limit to exceed; ⚠ per-installation operator limits unknown — per-host robots/spacing still governs |
| 22 | jboardio | Official API docs: 100 requests/1 minute per API client, 429 on excess (scope now stated: per API client) | 100 requests/min | Per API client | Request-rate | Keyed API; public board-route applicability partial | documented-official | https://app.jboard.io/api/documentation | "Each API client is subject to a limit of 100 requests every 1 minute." | ✅ No exceed vs documented API limit (30/min < 100/min); ⚠ public board-route limit unverified |
| 23 | jobboardcom | Baseline-verified: vendor-host robots Crawl-delay 0.2; AI-bot disallowance and /_feeds/ disallow make it NOT ACTIVATABLE; per-board values not measured | Crawl-delay 0.2 s (vendor host) | Per host (vendor host); per-board unverified | Min-spacing (crawl-delay) | Vendor host robots governs crawling of the vendor host; per-board hosts unverified | verified-official (vendor host only, baseline evidence) | Baseline evidence file `../gate1b/quota_domain_evidence.md` (vendor robots verified in baseline; no official robots URL was returned by this session's searches, and none was guessed) | — (baseline-verified value) | ✅ Rate-safe on vendor host (2 s spacing > 0.2 s crawl-delay); ⛔ activatability block (AI-bot disallowance) is a policy block, not a rate exceedance |
| 24 | jobboardfire | Blocked: Cloudflare bot block on vendor host; no official rate documentation found | — | — | — | — | not-found | — (explicit not-found; blocking reason recorded) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 25 | jobboardhq | API existence attested only by third-party listings; no official numeric limit found | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 26 | jobboardio | Official API v1 overview exists (Enterprise plan, X-Api-Key); no rate limit stated; blocked/docs-only, NOT ACTIVATABLE | Unpublished | Per board account (API key) | — | Authenticated per-board API; public route unpublished | not-found (numeric) | https://support.jobboard.io/reference/api-v1 | — (no limit stated on the page) | ⚠ UNVERIFIED — no official numeric limit found |
| 27 | jobboardly | Official page: REST API on Pro/Ultra plans, board-scoped bearer keys, full reference inside dashboard; no rate limit in public official text | Unpublished | Per board (bearer key) | — | Authenticated per-board API; public route unpublished | not-found (numeric) | https://www.jobboardly.com/features/job-board-api | — (no limit stated on the page) | ⚠ UNVERIFIED — no official numeric limit found |
| 28 | jobboardsoftwarecom | No official rate documentation found (Exenzo). An unrelated "Exoserva" developer portal appeared in search and was excluded as a different vendor | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 29 | jobiqo | Baseline-verified per-board Crawl-delay 10 on one board (nursingtimesjobs); no vendor-level numeric limit found this session; per-board values vary | Crawl-delay 10 s (one verified board) | Per board (per-board robots) | Min-spacing (crawl-delay) | Per-board robots governs that board's host | verified-official (one board only, baseline evidence) | Baseline evidence file `../gate1b/quota_domain_evidence.md` (per-board robots verified in baseline; vendor-level docs not found) | — (baseline-verified value) | ⛔ EXCEEDS — boards carrying Crawl-delay 10 allow at most 0.1 RPS per board host; the 0.5 RPS default (2 s spacing) exceeds it. Per-board robots must be read and spacing floored at the board's crawl-delay before any activation |
| 30 | jobmount | No official rate documentation found | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 31 | niceboard | Baseline-verified per-board Crawl-delay 1 on one board; vendor Private API exists for top-tier subscribers (official help), numeric limit not published | Crawl-delay 1 s (one verified board) | Per board (per-board robots) | Min-spacing (crawl-delay) | Per-board robots governs that board's host; Private API is a separate authenticated route | verified-official (one board only, baseline evidence) | Baseline evidence file `../gate1b/quota_domain_evidence.md` (per-board robots verified in baseline); Private API existence: https://help.niceboard.co/article/51-private-api | — (baseline-verified value) | ✅ No exceed on the verified board (2 s spacing > 1 s crawl-delay); ⚠ per-board values vary — read each board's robots before activation |
| 32 | nodex | Enterprise API reported by third parties only ("further information is not publicly available"); no official numeric limit found | — | — | — | — | not-found | — (explicit not-found) | — | ⚠ UNVERIFIED — no official numeric limit found |
| 33 | smartjobboard | Official developer-docs collection exists; no rate limit found in it | Unpublished | — | — | — | not-found (numeric) | https://help.smartjobboard.com/en/collections/190211-developer-documentation | — (no limit found in the collection) | ⚠ UNVERIFIED — no official numeric limit found |
| 34 | talenetic | Baseline-verified per-board Crawl-delay 10 on one board (nurses.co.uk); no vendor-level numeric limit found; unrelated Talon/Talonic APIs in search results excluded | Crawl-delay 10 s (one verified board) | Per board (per-board robots) | Min-spacing (crawl-delay) | Per-board robots governs that board's host | verified-official (one board only, baseline evidence) | Baseline evidence file `../gate1b/quota_domain_evidence.md` (per-board robots verified in baseline; vendor-level docs not found) | — (baseline-verified value) | ⛔ EXCEEDS — boards carrying Crawl-delay 10 allow at most 0.1 RPS per board host; the 0.5 RPS default (2 s spacing) exceeds it. Per-board robots must be read and spacing floored at the board's crawl-delay before any activation |
| 35 | wileymadgex | Blocked: WAF 403 on the HTML route (sitemaps only); job-posting/export webservices exist per third-party summaries; no numeric limit found | — | — | — | — | not-found | — (explicit not-found; blocking reason recorded) | — | ⚠ UNVERIFIED — no official numeric limit found |

### Counts by verification class

| Verification class | Count | Platforms |
|---|---|---|
| verified-official | 4 | jobboardcom (vendor host only), jobiqo (one board), niceboard (one board), talenetic (one board) |
| documented-official | 15 | pageup, paradox, paycor, paylocity, recooty, sapsuccessfactors, talentreef, taleo, teamtailor, trinet, ultipro, workday, zohorecruit, ejobsitesoftwarecom, jboardio |
| assumed | 0 | — (no upstream value assumed anywhere in this report) |
| not-found | 16 | paycom, phenompeople, rival, werecruit, artha, careersitecloud, ejobboard, jobboardfire, jobboardhq, jobboardio, jobboardly, jobboardsoftwarecom, jobmount, nodex, smartjobboard, wileymadgex |
| **Total** | **35** | |

Note on the four verified-official rows: all four rest on robots crawl-delay evidence (the board constraint class), three of them per-board on a single verified board and one on a vendor host. No platform in Group D has a vendor-published numeric limit that governs the public extraction route end-to-end; every numeric API limit found governs an authenticated route, with the corresponding public route unpublished. That asymmetry is the central Gate 1B fact for this group.

---

## 2. Per-platform detail

### ATS

#### 1. pageup (careers.pageuppeople.com) — documented-official

- **Finding:** PageUp's official error-handling documentation lists a rate-limit error whose meaning is that a *daily* rate limit has been exceeded. The numeric value, its scope, and whether it binds the public careers route are not published. The API is OAuth client-credentials authenticated.
- **Value / scope / type:** daily-quota, value unpublished, scope unstated.
- **Route applicability:** authenticated API; public careers route unpublished.
- **Source (accessed 2026-12-08):** https://developers.pageuppeople.com/Content/error-handling — "Rate limit exceeded | The daily rate limit has been exceeded."
- **Safety:** ⚠ UNVERIFIED. A daily cap demonstrably exists; 0.5 RPS sustained (43,200/day) cannot be cleared against an unpublished cap. This is the exposure figure to put to the vendor.
- **Clarification required (Q1–Q6, emphasis Q1/Q3 daily-quota value and scope, Q6 with the 43,200/day sustained figure):** channel — PageUp Developer Portal / Marketplace partner contact (developers.pageuppeople.com). Draft only; not contacted.

#### 2. paradox (api.paradox.ai) — documented-official, NOT ACTIVATABLE

- **Finding:** The official API reference documents HTTP 429 rate limiting at endpoint level; no numeric values are published. The platform is auth-gated and NOT ACTIVATABLE for extraction; research recorded for completeness.
- **Value / scope / type:** unpublished; per-endpoint wording; request-rate.
- **Route applicability:** authenticated API only; no public extraction route.
- **Source (accessed 2026-12-08):** https://readme.paradox.ai/reference/overview — '429 "Too Many Requests," indicating that the client is exceeding the endpoint's rate limit'
- **Safety:** ⚠ UNVERIFIED (no numeric value). Moot while not activatable.
- **Clarification required (Q1–Q4, Q6):** channel — Paradox developer support via readme.paradox.ai / partner contact. Draft only; not contacted.

#### 3. paycom (www.paycomonline.net) — not-found

- **Finding:** No public official Paycom developer portal, API reference, or rate documentation was found. Numeric figures circulating in third-party integration write-ups (e.g. requests-per-second and plan-based claims) are unverified leads and were excluded as evidence.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED. 0.5 RPS cannot be cleared.
- **Clarification required (Q1–Q6):** channel — Paycom partner/developer contact via paycom.com (no public developer portal identified; route the questions through Paycom's partner program contact). Draft only; not contacted.

#### 4. paycor (recruitingbypaycor.com) — documented-official, NOT ACTIVATABLE

- **Finding:** Paycor's official API guide publishes a limit of 1,000 calls per minute per Application. The API is OAuth-authenticated per legal entity. The public recruiting route is robots-restricted; the platform is NOT ACTIVATABLE, so the API figure is recorded as the authenticated-route limit only.
- **Value / scope / type:** 1,000 calls/min; per Application; request-rate.
- **Route applicability:** authenticated API only — it does not govern, and must not be read as permission for, the public route.
- **Source (accessed 2026-12-08):** https://developers.paycor.com/guides — "The API rate limit is 1000 calls per minute per Application."
- **Safety:** ✅ 0.5 RPS (30/min) is far below the documented API limit. Public-route activatability remains blocked on robots grounds, independent of rate.
- **Clarification required (Q1(b) public-route position, Q5, Q6):** channel — Paycor developer portal (developers.paycor.com). Draft only; not contacted.

#### 5. paylocity (recruiting.paylocity.com) — documented-official

- **Finding:** Paylocity's official Weblink API rate-limit page publishes a general limit of 25 calls/second with endpoint-specific limits between 3 and 20 calls/second, and states that Weblink limits differ from Paylocity's other APIs. No official limit for the public recruiting route (recruiting.paylocity.com) was found.
- **Value / scope / type:** 25 calls/s general, 3–20 calls/s by endpoint; per Weblink API user; request-rate (some endpoints burst-shaped).
- **Route applicability:** Weblink API only. The public recruiting route is unpublished — the Weblink numbers must not be transferred to it.
- **Source (accessed 2026-12-08):** https://developer.paylocity.com/integrations/reference/rate-limits-weblink — "We have set a general rate limit for Weblink API users, permitting up to 25 calls per second."
- **Safety:** ✅ 0.5 RPS is below every documented Weblink limit. ⚠ The public-route limit remains unverified.
- **Clarification required (Q1(a) public recruiting route, Q2, Q5, Q6):** channel — Paylocity developer portal (developer.paylocity.com). Draft only; not contacted.

#### 6. phenompeople (branded careers hosts) — not-found (numeric)

- **Finding:** Phenom operates an official developer portal. Official search excerpts show OAuth 2.0 is required and API access is provisioned via a customer support ticket or Marketplace registration. No numeric rate limit was found in accessible official text (the portal is script-rendered; the opened page returned near-empty text, so only auth facts rest on the excerpts). Public branded careers hosts carry no published vendor rate.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED. Branded hosts are per-customer; both a vendor aggregate and per-host limits are unknown.
- **Clarification required (Q1–Q6, emphasis Q2 vendor-aggregate vs per-host scope):** channel — Phenom support ticket / Marketplace partner registration (developer.phenom.com). Draft only; not contacted.

#### 7. recooty (jobs.recooty.com) — documented-official

- **Finding:** Recooty's official help article on its API explicitly states that Recooty does not currently apply a published per-minute limit to the endpoints, while noting that 429 responses remain possible and tight polling should be avoided. The three API-key job-listing endpoints are not plan-gated and are the endpoints that power careers feeds, so this finding is route-relevant, not merely an authenticated-API aside.
- **Value / scope / type:** no published per-minute limit (explicit vendor statement); unpublished 429 threshold; per API key.
- **Route applicability:** governs the careers-feed endpoints themselves.
- **Source (accessed 2026-12-08):** https://help.recooty.com/en/articles/16497351-connect-recooty-to-your-own-systems-with-the-recooty-api — "Recooty does not currently apply a published per-minute limit to these endpoints."
- **Safety:** ⚠ UNVERIFIED threshold. There is no published numeric limit for 0.5 RPS to exceed, but the operative 429 threshold is unpublished and the vendor discourages tight polling; Gate 1B should not treat "no published limit" as "unlimited".
- **Clarification required (Q1, Q3, Q4, Q6 — ask for the operative 429 threshold and recommended polling cadence for the job-listing endpoints):** channel — Recooty support via help.recooty.com. Draft only; not contacted.

#### 8. rival ({tenant}-openhire.silkroad.com) — not-found, NOT ACTIVATABLE

- **Finding:** No official Rival (SilkRoad OpenHire) API or rate documentation was found. The public route is robots-restricted; the platform is NOT ACTIVATABLE.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED. Moot while not activatable.
- **Clarification required (Q1–Q6):** channel — Rival/SilkRoad partner contact via the vendor's corporate site. Draft only; not contacted.

#### 9. sapsuccessfactors (hr.cloud.sap families) — documented-official

- **Finding:** SAP has published standardized SuccessFactors API rate limits with the 2608 release (2026-08-17): a tenant-wide soft limit of 600 API requests/minute (soft for existing tenants — exceeding it does not initially block), endpoint-level caps of 25/minute for $metadata, $batch and upsert operations and 75/minute for SOAP, with hard limits applying to new public APIs from 2026-11-13 and to new tenants from 2027-01-01. Values were taken from the opened official SAP Community article by SAP and the official KBA search excerpt (the SAP Help Portal page itself returned no extractable text and was not retried; the KBA page open showed a login preview only).
- **Value / scope / type:** 600 requests/min tenant-wide (soft for existing tenants); 25/min and 75/min endpoint caps; request-rate.
- **Route applicability:** authenticated SuccessFactors APIs behind the SAP gateway. Applicability to the public RMK/CSB careers route is partial/unpublished — the caps are API caps, not a published public-page crawl rate.
- **Sources (accessed 2026-12-08):** https://community.sap.com:443/t5/human-capital-management-blog-posts-by-sap/introducing-api-rate-limits-for-sap-successfactors-what-you-need-to-know/ba-p/14446838 — "Why SAP SuccessFactors sets 600 API requests per minute as the soft rate limit threshold?" ; KBA https://userapps.support.sap.com/sap/support/knowledge/en/3792944 (official search excerpt).
- **Safety:** ⛔ CONDITIONAL EXCEED. 0.5 RPS = 30/min exceeds the 25/min endpoint caps if sustained against $metadata/$batch/upsert-class endpoints (authenticated scope). The tenant-wide 600/min is not exceeded. For the public careers route no numeric clearance exists. Gate 1B consequence: any SAP API-route budget must cap those endpoint classes at ≤25/min per tenant (≤0.417 RPS) and treat 600/min tenant-wide as a shared tenant budget, not a per-source allowance.
- **Clarification required (Q1(a) public RMK/CSB route, Q2, Q5, Q6; confirm soft→hard transition dates for the relevant tenant class):** channel — SAP support case / Customer Success Manager, referencing KBA 3792944. Draft only; not contacted.

#### 10. talentreef (apply.jobappnetwork.com) — documented-official, NOT ACTIVATABLE

- **Finding:** Mitratech's official TalentReef API Acceptable Use Policy states present rate limits of 10 requests/second per IP address and 10 requests/second per session/bearer token. Evidence is the official search excerpt; the page open failed with a browser-service rate-limit error and was not retried. The platform is blocked/unreachable in the baseline and NOT ACTIVATABLE.
- **Value / scope / type:** 10 requests/s per IP; 10 requests/s per session/bearer token; request-rate.
- **Route applicability:** API Terms govern API use; applicability to the public search-index route is unstated.
- **Source (accessed 2026-12-08):** https://mitratech.com/legal-notice/talentreef-api-acceptable-use-policy/ — "Our present rate limits are 10 requests per second per IP address, as well as 10 requests per second per session/bearer token."
- **Safety:** ✅ 0.5 RPS is far below both documented limits. Activatability remains blocked on reachability grounds.
- **Clarification required (Q1(a), Q5, Q6 — only if the platform is ever unblocked):** channel — Mitratech/TalentReef partner contact via mitratech.com. Draft only; not contacted.

#### 11. taleo ({tenant}.taleo.net) — documented-official

- **Finding:** Oracle's official Taleo web-services documentation publishes: a maximum of 20 concurrent web-service calls per JVM; a maximum of 25,000 web-service calls per day; and export limits (200 records per call, 250,000 export records/day, 2 MB payload, 90 s). Detailed metering documentation is available from Oracle on request.
- **Value / scope / type:** 25,000 calls/day (daily-quota, per tenant); 20 concurrent calls per JVM (concurrency); export caps as above.
- **Route applicability:** authenticated web services. The public careers route limit is unpublished; the daily cap must not be read as a public-route allowance, nor the public route assumed exempt from tenant-level metering.
- **Source (accessed 2026-12-08):** https://docs.oracle.com/en/cloud/saas/taleo-enterprise/24c/otwsu/c-apicallbasics.html — "Maximum of 25,000 Web service calls per day"
- **Safety:** ⛔ CONDITIONAL EXCEED. 0.5 RPS sustained = 43,200/day exceeds the 25,000/day web-service cap if extraction runs over the authenticated route; a sustained authenticated-route budget must stay under 25,000/day (≈0.29 RPS average) per tenant. Concurrency 1 is within the 20/JVM cap. Public-route exposure unverified.
- **Clarification required (Q1(a) public route, Q2, Q5, Q6; request the detailed metering document):** channel — Oracle Customer Representative / Oracle Support, per the documentation's own direction. Draft only; not contacted.

#### 12. teamtailor ({tenant}.teamtailor.com) — documented-official

- **Finding:** Teamtailor's official API documentation verifies the baseline figure: a bucket of 50 requests every 10 seconds per API key, after which requests receive 429; responses carry X-Rate-Limit-* headers. The API is key-authenticated (separate EU/NA stacks). For the feed route, Teamtailor's partner documentation states the partner "Always included XML feed" is generated three times a day — a polling-frequency constraint on that route. A public RSS feed (`/jobs.rss`) is documented in Teamtailor's support center (seen via search excerpt); its numeric limit and generation cadence are unpublished.
- **Value / scope / type:** 50 requests/10 s (request-rate/burst bucket, per API key); partner feed generation 3/day (polling-frequency, per feed).
- **Route applicability:** API numeric governs the authenticated API. The partner XML feed is governed by its generation cadence. The public RSS route's numeric limit is unpublished.
- **Sources (accessed 2026-12-08):** https://docs.teamtailor.com/ — "You get a bucket of 50 requests every 10 seconds." ; https://partner.teamtailor.com/job_boards/direct_apply/ — "It's generated three times a day."
- **Safety:** ✅ 0.5 RPS (5 per 10 s) is well within the API bucket. ⚠ POLLING-FREQUENCY flag: polling the partner XML feed more often than its 3/day generation cadence is excessive by construction — cap partner-feed polls at ≤3/day/feed (plus a small retry allowance). RSS polling cadence unverified; apply the same conservative cadence until clarified.
- **Clarification required (Q1(a) RSS route numeric/cadence, Q3, Q6):** channel — support@teamtailor.com / techpartnerships@teamtailor.com. Draft only; not contacted.

#### 13. trinet (app.trinethire.com) — documented-official

- **Finding:** TriNet's official developer documentation reserves the right to limit calls over a period ("Quota") without publishing a numeric value. Access is OAuth client-credentials with credentials provisioned on request. A 100/minute figure exists on developers.zenefits.com, but that is a different product surface (Zenefits) and was not treated as governing TriNet Hire.
- **Value / scope / type:** unpublished; quota type unstated.
- **Route applicability:** authenticated API; public TriNet Hire route unpublished.
- **Source (accessed 2026-12-08):** https://developers.trinet.com/authentication-and-authorization — "Quota - TriNet reserves the right to limit the number of calls you are allowed to make for a specified period of time."
- **Safety:** ⚠ UNVERIFIED. A quota mechanism demonstrably exists; no numeric clearance possible.
- **Clarification required (Q1–Q4, Q6):** channel — TriNet credential-request form / integration specialist via developers.trinet.com. Draft only; not contacted.

#### 14. ultipro (recruiting.ultipro.com) — documented-official, NOT ACTIVATABLE

- **Finding:** UKG's official rate-limiting documentation (official search excerpt; the page open failed with a browser-service rate-limit error and was not retried) states that the UKG Pro API gateway manages quotas over a period "normally 1 minute", returns 429 on excess, and advises a default 1-second retry delay until Retry-After support is implemented. Numeric quota values are not published. The public route's robots decision is pending; the platform is NOT ACTIVATABLE.
- **Value / scope / type:** unpublished values; 1-minute quota window; per API client; request-rate.
- **Route applicability:** authenticated UKG Pro API; public recruiting route unpublished.
- **Source (accessed 2026-12-08):** https://developer.ukg.com/hcm/docs/api-rate-limiting — "UKG Pro API management strategy employs an API gateway to manage quotas and rate limits for how many API calls an API client can make over a particular time period, normally 1 minute."
- **Safety:** ⚠ UNVERIFIED. Window and breach behavior documented; no numeric clearance.
- **Clarification required (Q1–Q4, Q6):** channel — UKG developer portal (developer.ukg.com) partner support. Draft only; not contacted.

#### 15. werecruit (careers.werecruit.io) — not-found

- **Finding:** No official WeRecruit API or rate documentation was found. Third-party descriptions of a sitemap-based route are leads only.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — WeRecruit support/contact via werecruit.io. Draft only; not contacted.

#### 16. workday ({tenant}.{wdN}.myworkdayjobs.com) — documented-official

- **Finding:** Workday's official Batch Protocol REST API reference lists 429 ("Too many requests") among returnable status codes, documenting that throttling exists. No numeric RPS limit was found in the opened official pages. Tenant-overload throttling behavior and RaaS extract caps (15,000–100,000/hour by worker count) appear only in third-party summaries of Workday material and were excluded as evidence. The public myworkdayjobs route has no published numeric limit.
- **Value / scope / type:** unpublished; 429 throttling documented; request-rate.
- **Route applicability:** authenticated APIs (batch protocol); public route unpublished.
- **Source (accessed 2026-12-08):** https://developer.workday.com/documentation/GUID-dfa9b242-e0e6-4235-a0a8-f3cb64736586-enHYPHENus/ReferenceBatchProtocolRESTAPI — "429 - Too many requests."
- **Safety:** ⚠ UNVERIFIED. Throttling demonstrably exists at tenant level; no numeric clearance for 0.5 RPS on either route. Workday tenants are large and shared — a per-source 0.5 RPS across many tenants is a platform-aggregate question (Q2) as much as a per-tenant one.
- **Clarification required (Q1–Q6, emphasis Q2 tenant vs platform aggregate and Q4 429/Retry-After semantics):** channel — Workday developer/partner program (developer.workday.com). Draft only; not contacted.

#### 17. zohorecruit ({company}.zohorecruit.com) — documented-official

- **Finding:** Zoho Recruit's official API limits page publishes a credit system on a rolling 24-hour window: Free 5,000 credits; Standard 5,000 + 250/user (max 100,000); Professional 10,000 + 500/user (max 500,000); Enterprise 15,000 + 1,000/user (max 1,000,000). Concurrency caps per user/app are 5/10/15/20 by edition (sub-concurrency 10), and Zoho explicitly states there is no time-based per-minute restriction within the concurrency cap. The public route is unpublished (baseline: the JSON route is robots-caveated, the HTML route eligible pending review).
- **Value / scope / type:** rolling-24 h credit quota (daily-quota class) + concurrency caps; per organization credit pool, per user/app concurrency.
- **Route applicability:** authenticated OAuth API only. Credits do not govern the public route, and the public route must not be assumed credit-free without vendor confirmation.
- **Source (accessed 2026-12-08):** https://www.zoho.com/recruit/developer-guide/apiv2/limits.html — "The API call limit has a rolling 24 hours window, from the start of the call."
- **Safety:** ⛔ CONDITIONAL EXCEED (authenticated route). 0.5 RPS sustained = 43,200 calls/day exceeds the Free pool (5,000) and any Standard/Professional pool below 43,200 credits; an OAuth-route budget must be sized per tenant edition, not from the 0.5 RPS default. Concurrency 1 is within every edition cap, and Zoho imposes no per-minute pacing limit within concurrency — pacing is safe, volume is the constraint. Public-route exposure unverified.
- **Clarification required (Q1(a) public route, Q2, Q5, Q6):** channel — Zoho Recruit developer support via zoho.com/recruit developer guide. Draft only; not contacted.

### Job boards

Board-wide note: for hosted board platforms the verified constraint class is the **per-board robots crawl-delay** (baseline). Vendor-level API limits, where they exist, govern keyed APIs — a different route from crawling public board pages. Every board below therefore carries two questions: the vendor API limit (if any) and the per-board robots position. Per-board robots values vary by board and must be read per board before activation; no vendor in this group publishes a platform-wide default crawl-delay that this research could verify.

#### 18. artha — not-found, NOT ACTIVATABLE

- **Finding:** Artha operates an official documentation site (docs.arthajobboard.com), but no rate-limit documentation was found on it. The baseline records the detail route as bot-protected (403); the platform is NOT ACTIVATABLE.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED. Moot while not activatable.
- **Clarification required (Q1–Q6):** channel — Artha support via docs.arthajobboard.com / arthajobboard.com contact. Draft only; not contacted.

#### 19. careersitecloud — not-found (blocked)

- **Finding:** Blocked platform: the vendor host was unreachable (403/502) in the baseline and no tenant/board has been identified. No official rate documentation found.
- **Value / scope / type:** unverified — no official numeric limit found. Blocking reason: vendor host unreachable, no tenant identified.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — vendor contact to be identified once a reachable vendor surface or tenant is established. Draft only; not contacted.

#### 20. ejobboard — not-found (blocked)

- **Finding:** Blocked platform: vendor unreachable in the baseline. Searches for eJobBoard returned JobBoard.io material (a different vendor); no eJobBoard official rate documentation was found, and JobBoard.io material was not used for this platform.
- **Value / scope / type:** unverified — no official numeric limit found. Blocking reason: vendor unreachable.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — eJobBoard vendor contact to be re-established when the vendor surface is reachable. Draft only; not contacted.

#### 21. ejobsitesoftwarecom (self-hosted) — documented-official

- **Finding:** eJobSite is self-hosted software (one-time licence; each board runs on the operator's own host). The vendor's official API page states there is no vendor-imposed limit on daily imports, while noting external source APIs may enforce their own. The vendor API (RESTful, OAuth2/API-key) is an import/management API for board operators. No vendor request-rate numeric is published — correctly so, because there is no vendor-operated aggregate: pacing for any given board is set by that board's operator and host.
- **Value / scope / type:** no vendor daily limit (explicit); request-rate unpublished; per-installation scope.
- **Route applicability:** self-hosted boards — the operator's host and its robots.txt govern extraction pacing; the vendor imposes no platform aggregate.
- **Source (accessed 2026-12-08):** https://ejobsitesoftware.com/category/api/ — "There's no limit imposed by eJobsite, but the external APIs you import from may enforce their own rate limits"
- **Safety:** ✅ There is no vendor limit for 0.5 RPS to exceed. ⚠ Per-installation operator limits are unknown by construction: each board's robots crawl-delay and host capacity govern, per host.
- **Clarification required (Q5 per-board robots position is an operator question, not a vendor one; Q1/Q6 to the vendor only for any vendor-operated demo/hosted surface):** channel — info@ejobsitesoftware.com (published on the vendor page). Draft only; not contacted.

#### 22. jboardio (app.jboard.io) — documented-official

- **Finding:** JBoard's official API documentation publishes a limit of 100 requests per 1 minute, and — resolving the baseline's "scope unstated" note — states the scope explicitly: per API client. Excess returns 429.
- **Value / scope / type:** 100 requests/min; per API client; request-rate.
- **Route applicability:** keyed API. Applicability to crawling public board pages is partial/unpublished.
- **Source (accessed 2026-12-08):** https://app.jboard.io/api/documentation — "Each API client is subject to a limit of 100 requests every 1 minute."
- **Safety:** ✅ 0.5 RPS (30/min) is within the documented per-client limit. ⚠ Public board-route pacing remains governed by per-board robots, unverified at vendor level.
- **Clarification required (Q1(a) public board route, Q5, Q6):** channel — JBoard support via app.jboard.io. Draft only; not contacted.

#### 23. jobboardcom — verified-official (vendor host only), NOT ACTIVATABLE

- **Finding:** Baseline-verified: the vendor host's robots.txt carries Crawl-delay 0.2, and the vendor disallows AI bots (with /_feeds/ disallowed), making the platform NOT ACTIVATABLE on policy grounds. Per-board hosts were not measured. This session's searches did not return a direct official robots URL, and none was guessed; the value therefore rests on the baseline's prior verification, labelled as such.
- **Value / scope / type:** Crawl-delay 0.2 s on the vendor host; min-spacing; per-host scope (vendor host only).
- **Route applicability:** vendor-host robots governs crawling of the vendor host; per-board applicability unverified.
- **Source:** baseline evidence file `../gate1b/quota_domain_evidence.md` (vendor robots verified in baseline).
- **Safety:** ✅ Rate-safe on the vendor host (2 s spacing exceeds the 0.2 s crawl-delay requirement). ⛔ The AI-bot disallowance is an activatability/policy block, not a rate exceedance; it must be resolved as a policy decision, not by pacing.
- **Clarification required (Q5, Q6 — vendor crawler policy and any approved aggregator route):** channel — JobBoard.com vendor contact. Draft only; not contacted.

#### 24. jobboardfire — not-found (blocked)

- **Finding:** Blocked platform: the vendor host sits behind a Cloudflare bot block in the baseline. No official rate documentation found.
- **Value / scope / type:** unverified — no official numeric limit found. Blocking reason: bot block on vendor host.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — JobBoardFire vendor contact. Draft only; not contacted.

#### 25. jobboardhq ({board}.jobboardhq.com) — not-found

- **Finding:** An API's existence is attested only by third-party directory listings; no official JobBoardHQ rate documentation was found. Third-party listings were not used as evidence.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED. Per-board robots (Q5) is the operative unknown for the public route.
- **Clarification required (Q1–Q6):** channel — JobBoardHQ support/contact via jobboardhq.com. Draft only; not contacted.

#### 26. jobboardio — not-found (numeric), NOT ACTIVATABLE

- **Finding:** JobBoard.io's official API v1 overview (opened in full) documents an Enterprise-plan, X-Api-Key-authenticated per-board API and lists its status codes (200/401/404/422) — no rate limit is stated anywhere on the page. The platform is blocked/docs-only and NOT ACTIVATABLE.
- **Value / scope / type:** unpublished; per-board API key scope.
- **Route applicability:** authenticated per-board API; public route unpublished.
- **Source (accessed 2026-12-08):** https://support.jobboard.io/reference/api-v1 (no limit stated on the page).
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — JobBoard.io support via support.jobboard.io / jobboard.io contact. Draft only; not contacted.

#### 27. jobboardly — not-found (numeric)

- **Finding:** Jobboardly's official feature page documents a REST API on Pro/Ultra plans with board-scoped bearer keys; the full API reference lives inside the customer dashboard (app.jobboardly.com/api-docs). No rate limit appears in the public official text.
- **Value / scope / type:** unpublished; per-board bearer-key scope.
- **Route applicability:** authenticated per-board API; public route unpublished.
- **Source (accessed 2026-12-08):** https://www.jobboardly.com/features/job-board-api (no limit stated on the page).
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — Jobboardly support via jobboardly.com. Draft only; not contacted.

#### 28. jobboardsoftwarecom (Exenzo) — not-found

- **Finding:** No official Exenzo rate documentation was found. Search results surfaced an unrelated vendor's developer portal ("Exoserva"); it is a different vendor and was excluded.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — Exenzo contact via jobboardsoftware.com. Draft only; not contacted.

#### 29. jobiqo — verified-official (one board only)

- **Finding:** Baseline-verified: one Jobiqo-powered board (nursingtimesjobs) carries robots Crawl-delay 10. This session found no vendor-level numeric rate documentation and no published vendor-default crawl-delay; per-board values vary, so the verified value binds that board's host, not the platform.
- **Value / scope / type:** Crawl-delay 10 s (one verified board); min-spacing; per-board scope.
- **Route applicability:** per-board robots governs that board's host — this is the public extraction route's constraint.
- **Source:** baseline evidence file `../gate1b/quota_domain_evidence.md` (per-board robots verified in baseline; vendor-level documentation not found this session).
- **Safety:** ⛔ EXCEEDS. Crawl-delay 10 permits at most 0.1 RPS per board host; the 0.5 RPS default (2 s spacing) is five times too fast for such boards. Gate 1B consequence: for jobiqo (and boards generally) the limiter must read each board's robots crawl-delay and floor spacing at that value before activation; a platform-level 0.5 RPS must never override a per-board crawl-delay.
- **Clarification required (Q5 vendor-default crawl-delay and operator override, Q6):** channel — Jobiqo partner/support contact via jobiqo.com. Draft only; not contacted.

#### 30. jobmount — not-found

- **Finding:** No official JobMount rate documentation was found.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — JobMount support/contact via jobmount.com. Draft only; not contacted.

#### 31. niceboard — verified-official (one board only)

- **Finding:** Baseline-verified: one Niceboard-powered board carries robots Crawl-delay 1. Niceboard's official help confirms a Private API exists for top-tier subscribers (documentation inside the dashboard); no numeric API limit is published. Per-board crawl-delay values vary.
- **Value / scope / type:** Crawl-delay 1 s (one verified board); min-spacing; per-board scope. Private API numeric unpublished.
- **Route applicability:** per-board robots governs that board's host; the Private API is a separate authenticated route.
- **Sources:** baseline evidence file `../gate1b/quota_domain_evidence.md` (per-board robots verified in baseline); Private API existence (accessed 2026-12-08): https://help.niceboard.co/article/51-private-api
- **Safety:** ✅ No exceed on the verified board (2 s spacing satisfies a 1 s crawl-delay). ⚠ Per-board variation means other boards may carry larger crawl-delays; read each board's robots before activation.
- **Clarification required (Q1(b) Private API numeric, Q5, Q6):** channel — Niceboard support via help.niceboard.co. Draft only; not contacted.

#### 32. nodex — not-found

- **Finding:** An Enterprise API is reported by third-party sources, which themselves note that further information is not publicly available. No official numeric limit was found; third-party reports were not used as evidence.
- **Value / scope / type:** unverified — no official numeric limit found.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — Nodex contact via its corporate site. Draft only; not contacted.

#### 33. smartjobboard — not-found (numeric)

- **Finding:** SmartJobBoard maintains an official developer-documentation collection in its help center; no rate limit was found in it.
- **Value / scope / type:** unpublished.
- **Route applicability:** developer/API surface exists; public board-route limit unpublished.
- **Source (accessed 2026-12-08):** https://help.smartjobboard.com/en/collections/190211-developer-documentation (no limit found in the collection).
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6):** channel — SmartJobBoard support via help.smartjobboard.com. Draft only; not contacted.

#### 34. talenetic — verified-official (one board only)

- **Finding:** Baseline-verified: one Talenetic-powered board (nurses.co.uk) carries robots Crawl-delay 10. No vendor-level numeric documentation was found this session; search results for unrelated "Talon"/"Talonic" APIs are different vendors and were excluded. Per-board values vary.
- **Value / scope / type:** Crawl-delay 10 s (one verified board); min-spacing; per-board scope.
- **Route applicability:** per-board robots governs that board's host — the public extraction route's constraint.
- **Source:** baseline evidence file `../gate1b/quota_domain_evidence.md` (per-board robots verified in baseline; vendor-level documentation not found this session).
- **Safety:** ⛔ EXCEEDS. Crawl-delay 10 permits at most 0.1 RPS per board host; the 0.5 RPS default (2 s spacing) exceeds it. Same Gate 1B consequence as jobiqo: per-board robots read + spacing floor before activation.
- **Clarification required (Q5, Q6):** channel — Talenetic vendor contact. Draft only; not contacted.

#### 35. wileymadgex — not-found (blocked)

- **Finding:** Blocked platform: a WAF returns 403 on the HTML route in the baseline (sitemaps only). Job-posting/export webservices are attested by third-party summaries of vendor pages; no numeric limit was found in official material.
- **Value / scope / type:** unverified — no official numeric limit found. Blocking reason: WAF 403 on the HTML route.
- **Safety:** ⚠ UNVERIFIED.
- **Clarification required (Q1–Q6, emphasis Q6 approved aggregator/feed route given the WAF posture):** channel — Wiley/Madgex partner contact. Draft only; not contacted.

---

## 3. Safety flags summary (vs the 0.5 RPS initial default)

Reference: 0.5 RPS = 30/min = 5 per 10 s = 43,200/day sustained; 2 s spacing; concurrency 1/source.

### ⛔ Definite exceedance of a documented official limit (public route)

- **jobiqo** — boards carrying Crawl-delay 10 (one verified: nursingtimesjobs) allow ≤0.1 RPS per board host. 0.5 RPS exceeds it.
- **talenetic** — boards carrying Crawl-delay 10 (one verified: nurses.co.uk) allow ≤0.1 RPS per board host. 0.5 RPS exceeds it.

Required Gate 1B control: per-board robots crawl-delay must be read before activation and spacing floored at the board's crawl-delay (i.e. effective RPS ≤ 1/crawl-delay for that board host). A platform-level default must never override a per-board crawl-delay. The same control protects every other board platform, whose per-board values are unverified and may exceed 2 s.

### ⛔ Conditional exceedance (authenticated-route limits; public route unpublished)

- **sapsuccessfactors** — 30/min exceeds the 25/min endpoint caps ($metadata, $batch, upsert) if sustained against those endpoints. Tenant-wide 600/min is not exceeded. Control: cap those endpoint classes at ≤25/min per tenant; treat 600/min as a shared tenant budget.
- **taleo** — 43,200/day sustained exceeds the 25,000 web-service calls/day cap on the authenticated route. Control: authenticated-route budget <25,000/day/tenant (≈0.29 RPS average); concurrency 1 is fine.
- **zohorecruit** — 43,200 calls/day exceeds the Free credit pool (5,000/24 h) and any pool below 43,200 credits on the OAuth route. Control: size OAuth-route budgets per tenant edition; pacing itself is unconstrained by Zoho within concurrency caps.

### ⚠ Polling-frequency flag

- **teamtailor** — partner XML feed is generated 3×/day; polls above 3/day/feed exceed the generation cadence. Control: cap partner-feed polling at ≤3/day/feed; apply the same conservative cadence to the public RSS route until its cadence is clarified.

### ⚠ Unverified — no official numeric limit found (0.5 RPS cannot be cleared)

- All 16 **not-found** platforms: paycom, phenompeople, rival, werecruit, artha, careersitecloud, ejobboard, jobboardfire, jobboardhq, jobboardio, jobboardly, jobboardsoftwarecom, jobmount, nodex, smartjobboard, wileymadgex.
- The **public-route side** of every documented-official platform whose numeric limit governs only an authenticated API: pageup (daily cap exists, value unpublished — highest unverified exposure in this group), paradox, paylocity, recooty (explicit "no published limit", unpublished 429 threshold), sapsuccessfactors (public RMK/CSB route), talentreef (public route applicability unstated), taleo (public route), teamtailor (RSS route), trinet, ultipro, workday, zohorecruit (public route), jboardio (public board route), paycor (public route, additionally robots-blocked).
- Per-board robots values on every board platform other than the single verified boards (jobiqo, niceboard, talenetic) and the jobboardcom vendor host.

For all of the above, Gate 1B must not treat the 0.5 RPS default as vendor-cleared. The drafted clarification questions (Q1–Q6) and channels in Section 2 are the unblock path; none was sent.

### ✅ No exceedance against documented numeric limits

- **teamtailor** API bucket: 5 vs 50 requests/10 s.
- **jboardio** API: 30/min vs 100/min per API client.
- **paycor** API: 30/min vs 1,000/min per Application (platform not activatable on robots grounds regardless).
- **paylocity** Weblink API: 0.5/s vs 25/s general (3–20/s endpoint-specific).
- **talentreef** API Terms: 0.5/s vs 10/s per IP and per token (platform not activatable on reachability grounds regardless).
- **niceboard** verified board: 2 s spacing vs Crawl-delay 1.
- **jobboardcom** vendor host: 2 s spacing vs Crawl-delay 0.2 — rate-safe; the AI-bot disallowance remains a policy/activatability block, not a rate exceedance.
- **ejobsitesoftwarecom**: no vendor limit exists to exceed (self-hosted); per-installation operator limits still govern per host.

### Cross-cutting Gate 1B implications for Group D

1. **No Group D platform publishes a numeric limit governing the public extraction route end-to-end.** Every numeric limit found governs an authenticated API; every public route is either robots-governed per board/host or unpublished. Gate 1B budgets for this group therefore rest on (a) per-board/per-host robots crawl-delay, read per source, and (b) vendor clarification for the unpublished public routes — not on API numbers transferred across routes.
2. **Constraint types must stay separate in the limiter:** SAP endpoint caps and Taleo/Zoho daily quotas bind *volume*, Teamtailor's feed binds *polling frequency*, board crawl-delays bind *spacing*, Zoho/Taleo concurrency caps bind *parallelism*. A single RPS knob cannot express these; the 0.5 RPS default is safe only where all applicable constraint types are simultaneously satisfied.
3. **Scope matters as much as value:** SAP's 600/min and Taleo's 25,000/day are per-tenant shared budgets; JBoard's 100/min is per API client; TalentReef's 10/s is per IP *and* per token. Per-source budgets must be derived from the documented scope, not assumed per-source.
4. **NOT ACTIVATABLE platforms** (paradox, paycor, rival, talentreef, ultipro, artha, jobboardcom, jobboardio, plus blocked careersitecloud, ejobboard, jobboardfire, wileymadgex) keep their research rows for the record, but no rate decision unblocks them; their blocks are auth, robots, reachability, WAF, or policy.

---

## 4. Sources consulted

All accesses 2026-12-08. Official sources opened in full (page text read):

1. PageUp error handling — https://developers.pageuppeople.com/Content/error-handling
2. Paradox API overview — https://readme.paradox.ai/reference/overview
3. Paycor API guides — https://developers.paycor.com/guides
4. Paylocity Weblink rate limits — https://developer.paylocity.com/integrations/reference/rate-limits-weblink
5. Recooty API help article — https://help.recooty.com/en/articles/16497351-connect-recooty-to-your-own-systems-with-the-recooty-api
6. SAP Community (SAP-authored) SuccessFactors rate-limits article — https://community.sap.com:443/t5/human-capital-management-blog-posts-by-sap/introducing-api-rate-limits-for-sap-successfactors-what-you-need-to-know/ba-p/14446838
7. Oracle Taleo web-service basics — https://docs.oracle.com/en/cloud/saas/taleo-enterprise/24c/otwsu/c-apicallbasics.html
8. Teamtailor API documentation — https://docs.teamtailor.com/
9. Teamtailor partner direct-apply / feed page — https://partner.teamtailor.com/job_boards/direct_apply/
10. TriNet authentication & authorization — https://developers.trinet.com/authentication-and-authorization
11. Workday Batch Protocol REST API reference — https://developer.workday.com/documentation/GUID-dfa9b242-e0e6-4235-a0a8-f3cb64736586-enHYPHENus/ReferenceBatchProtocolRESTAPI
12. Zoho Recruit API limits — https://www.zoho.com/recruit/developer-guide/apiv2/limits.html
13. eJobSite API page — https://ejobsitesoftware.com/category/api/
14. JBoard API documentation — https://app.jboard.io/api/documentation
15. JobBoard.io API v1 overview — https://support.jobboard.io/reference/api-v1

Official sources used via search-result excerpt (page open failed, empty, or login-gated; not retried per instruction):

16. Mitratech TalentReef API Acceptable Use Policy — https://mitratech.com/legal-notice/talentreef-api-acceptable-use-policy/ (open failed: browser-service rate limit)
17. UKG API rate limiting — https://developer.ukg.com/hcm/docs/api-rate-limiting (open failed: browser-service rate limit)
18. SAP KBA 3792944 — https://userapps.support.sap.com/sap/support/knowledge/en/3792944 (open showed login preview only; SAP Help Portal page returned no extractable text)
19. Phenom developer portal — https://developer.phenom.com/getStarted (opened; script-rendered, near-empty text; auth facts from official excerpts)

Official sources consulted, no rate limit stated/found on the page:

20. Jobboardly job-board API feature page — https://www.jobboardly.com/features/job-board-api
21. Niceboard Private API help article — https://help.niceboard.co/article/51-private-api
22. SmartJobBoard developer-documentation collection — https://help.smartjobboard.com/en/collections/190211-developer-documentation
23. Artha documentation site — https://docs.arthajobboard.com

Baseline evidence (prior verification, cited not re-fetched):

24. `../gate1b/quota_domain_evidence.md` and `../gate1b/quota_domain_evidence.csv` — source of the baseline-verified robots values (jobboardcom vendor-host Crawl-delay 0.2; jobiqo board Crawl-delay 10; niceboard board Crawl-delay 1; talenetic board Crawl-delay 10), the Teamtailor 50/10 s and JBoard ≤100/min baselines (both re-verified above), and the blocked/NOT ACTIVATABLE platform states.

Searches that returned no usable official documentation (recorded as not-found evidence of absence, 2026-12-08): Paycom developer/API rate documentation; Rival/SilkRoad OpenHire API documentation; WeRecruit API documentation; JobBoardHQ official API documentation (third-party listings only); Exenzo/JobBoardSoftware official rate documentation (unrelated "Exoserva" portal excluded); JobMount rate documentation; Nodex official API documentation (third-party reports only); Talenetic vendor-level documentation (unrelated Talon/Talonic APIs excluded); eJobBoard official documentation (JobBoard.io material excluded as a different vendor); Jobiqo vendor-level rate documentation; Wiley/Madgex official rate documentation.

Third-party material encountered and excluded as evidence (leads only): Paycom rate figures in integration write-ups; Workday tenant-throttling and RaaS extract-cap summaries; TriNet-adjacent Zenefits developer policy figures (different product surface); JobBoardHQ and Nodex directory listings; WeRecruit sitemap-route descriptions; Wiley/Madgex webservice summaries.

### Method limitations (stated plainly)

- No live requests were made to any upstream platform, and no robots.txt was fetched in this session: searches returned no direct official robots URLs for the board vendors, and URLs were never guessed. All crawl-delay values are baseline-verified prior evidence, per-board or per-host as labelled.
- Four official pages could not be read in full (TalentReef terms, UKG rate-limiting, SAP Help Portal/KBA, Phenom portal); those findings rest on official search excerpts and are labelled accordingly. The SAP numeric values are corroborated by the fully opened SAP-authored community article.
- "Not-found" means no official documentation was found through search on 2026-12-08; it does not prove a vendor has no limit. That is precisely why each not-found row carries a clarification requirement instead of an assumed value.
- No vendor was contacted, no code was changed, and nothing was pushed in the course of this research.
