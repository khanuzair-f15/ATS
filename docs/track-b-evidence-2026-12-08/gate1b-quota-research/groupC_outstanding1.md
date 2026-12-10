# Gate 1B quota research — Group C: outstanding ATS platforms part 1 (assignment B4)

**Prompt:** JI-PROMPT-2026-12-08-01 · **Assignment:** B4 (vendor quota research, Group C) · **Date accessed:** 2026-12-08 · **Mode:** read-only research; no vendor contact, no code changes, no pushes.
**Baseline:** `../gate1b/quota_domain_evidence.md` + `.csv` (constraint types and domains kept distinct; candidate initial default 0.5 RPS platform+host, concurrency 1/source for undocumented platforms).
**Mandatory skills:** @ponytail, @karpathy-guidelines, @supabase, @supabase_postgres_best_practices — all four SKILL.md files read at task start and available. (Supabase skills govern database work; this is a read-only web-research task, so they impose no additional steps here beyond evidence labelling.)
**Method:** `browser.search` then `browser.open` on official vendor sources only for quota claims (developer docs, API references, help centres, terms, robots). Third-party pages were treated as unverified leads only and are labelled as such where mentioned. Quotes are short exact excerpts (≤50 words per source in total).

**Verification classes:** `verified-official` = numeric limit in official docs governing the public extraction route · `documented-official` = official docs state throttling/a limit but the numeric value or route applicability is partial · `assumed` = inferred, not vendor-stated · `not-found` = no official numeric limit found ("unverified — no official numeric limit found"; NOT FOUND is never evidence of no limit).

**Counts (21 platforms):** verified-official **1** · documented-official **12** · assumed **1** · not-found **7**.

---

## 1. Per-platform table

| Platform | Finding | Value + unit | Scope | Constraint type | Route applicability | Class | Source URL | Quote | Safety flag |
|---|---|---|---|---|---|---|---|---|---|
| avature (`{tenant}.avature.net`) | No official numeric limit found | — | — | unknown | Public careers route; official API docs not publicly reachable in search | not-found | — (searches returned no official quota page) | — | 0.5 RPS unverified |
| brassring (`sjobs.brassring.com`) | No official numeric limit found; NOT ACTIVATABLE (research only) | — | — | unknown | Public Talent Gateway route unverified (baseline); official docs cover XML integrations, no rate terms found | not-found | https://documentation.brassring.com/docs/integrations-and-apis-integrations.md | — | 0.5 RPS unverified; route not activatable |
| careerplug (`{tenant}-careers.careerplug.com`) | Qualitative volume limit in ToS; no numeric limit; API/XML AUP restricts competitive-platform routing | no numeric value | per-customer API use | request-rate (qualitative) | Authenticated API + XML feed (customer agreement); public board HTML route not addressed | documented-official | https://www.careerplug.com/terms-of-service/ · https://www.careerplug.com/acceptable-use-policy | "exceeds reasonable request volume" | 0.5 RPS unverified numerically; AUP competitive-platform prohibition needs publication-review attention |
| csod (`{tenant}.csod.com`) | Robots `Crawl-delay: 10` verified on both sampled tenant hosts (baseline spec); authenticated API throttling numeric per endpoint | ≥10 s spacing (0.1 RPS); Job Application API 100/min, 6,000/hr, 144,000/day | per-host (robots); per-environment URI-level (API) | min-spacing; request-rate + daily quota (API) | Robots spacing governs public extraction route; API limits govern authenticated calls only; platform-family aggregate unpublished | verified-official (host spacing) | baseline `quota_domain_evidence.md` (robots verified in spec); https://csod.dev/guides/getting-started/throttling.html · https://csod.dev/guides/recruiting/job-application/ | "Throttle limits apply to all authenticated APIs calls" | ⚠️ 0.5 RPS EXCEEDS robots spacing; code encoding 0.1 RPS/10 s is correct and binding |
| dayforce (`jobs.dayforcehcm.com`) | RESTful web-services rate limiter per client, operation-dependent; OData numeric limits published but OData barred for system-to-system use | REST: example 10 XRefCodes/s or 100/min (operation-specific, not a request rate); OData: 10/s, 20/min, 50/hr | per-client (tenant) | request-rate | Authenticated REST/OData only; public jobs route numeric limit not found | documented-official | https://help.dayforce.com/r/documents/Dayforce-Web-Services-Introduction-Guide/RESTful-Rate-Limiter · https://help.dayforce.com/r/documents/Dayforce-OData-Configuration-Guide/OData-Feature-Considerations | "The rate limiter applies at the client level" | 0.5 RPS unverified for public route; would exceed OData 50/hr if OData were (incorrectly) used |
| deel (`jobs.deel.com`) | Authenticated API limit published; public board limit not published | 5 requests/second | per-organization, shared across all tokens | request-rate | Authenticated REST API only; public `jobs.deel.com` route not addressed | documented-official | https://developer.deel.com/api/best-practices | "5 requests per second per organization" | 0.5 RPS within API limit; public route unverified |
| dover (`jobs.dover.com`) | Official docs state rate limits exist in the API documentation; numeric value not retrievable (API reference page yielded no extractable text) | — (numeric not retrieved) | unstated | request-rate (existence) | Authenticated External API (Premium plan, Bearer key); public feed route (baseline: `/feed/` robots-allowed, `/api/` disallowed) numeric limit not found | documented-official | https://docs.dover.com/api/dover-api/ | "Please refer to the API documentation for current rate limits" | 0.5 RPS unverified |
| firststage (`{tenant}.firststage.co`) | No official numeric limit found for public boards; vendor docs (First, first.cx) cover authenticated API/MCP, no public-board rate terms | — | — | unknown | Public board route; authenticated API/MCP exists (OAuth/Bearer) | not-found | https://first.cx/docs/connect-your-agent (no quota terms) | — | 0.5 RPS unverified |
| freshteam (`{company}.freshteam.com`) | Official per-plan API limits verified; public HTML route limit not published | Trial 10/min; Growth/Pro MAX(50, subscribed employees)/min; Enterprise MAX(100, 2× employees)/min; Free nil | per-account, irrespective of IP | request-rate | Authenticated API route only; public extraction route not addressed | documented-official | https://developers.freshteam.com/api/ | "The rate limit is applicable to an account, irrespective of the IP address" | ⚠️ 0.5 RPS (30/min) EXCEEDS Trial 10/min and Free nil on the API route; public route unverified |
| gemcom (`api.gem.com` / `jobs.gem.com`) | Rate limiting exists (API Gateway usage plans per official help); numeric values sit in the API reference, which yielded no extractable text | — (numeric not retrieved) | per-key usage plan (existence) | request-rate (existence) | Authenticated APIs (paid plan, API key); public `jobs.gem.com` route numeric limit not found | documented-official | https://help.gem.com/internal/gem-api-overview · https://help.gem.com/databases/gem-help-center/gems-api | "Each key is assigned to a usage plan" | 0.5 RPS unverified |
| gohire (`careers.gohire.io`) | No official numeric limit found; no public developer API documentation found | — | — | unknown | Public board/widget route | not-found | — (official-site searches returned no API quota page) | — | 0.5 RPS unverified |
| hibob (`{tenant}.careers.hibob.com`) | Per-endpoint API limits published; Job Ads endpoints 100/min; WAF blocks IPs after repeated 401/403 | Job Ads list + detail: 100/min each; WAF: >50 auth-failure responses/10 s → IP blocked 5 min | per API user/endpoint; WAF per-IP | request-rate; burst/auth-failure blocking | Authenticated Hiring API (service user) for job ads; public careers endpoint numeric limit not published | documented-official | https://apidocs.hibob.com/reference/job-ads · https://apidocs.hibob.com/reference/rate-limiting | "Get all active job ads from your Career page \| 100" | 0.5 RPS within Job Ads API limit; public route unverified; never retry 401/403 (WAF) |
| hirebridge (`rss.hirebridge.com`) | Official help confirms RSS/XML/JSON feeds; no rate or polling terms published; ≤1/day poll cap is our inference from daily rebuild cadence (baseline) | ≤1 poll/day (assumed) | per-tenant feed | polling-frequency (assumed) | Public feed route | assumed | https://hirebridge.zendesk.com/hc/en-us/articles/115008680487-Company-Career-Center-Integration | "Data is available in the following formats … RSS, XML, JSON" | 0.5 RPS pacing is the wrong control here; polling cap is assumed, not vendor-stated |
| hireology (`careers.hireology.com`) | No official numeric limit found; no public developer API portal found | — | — | unknown | Public careers route | not-found | — (official support searches returned integration setup articles only) | — | 0.5 RPS unverified |
| hiringthing (`{tenant}.hiringthing.com`) | Developer platform + OAuth2 API exist; no numeric rate limit found in official pages | — | — | unknown | Public board route; authenticated API separate | not-found | https://www.hiringthing.com/developers/ (no quota terms) | — | 0.5 RPS unverified |
| icims (`careers-{tenant}.icims.com`) | Authenticated web-services daily limit published; public-route CDN rate-limiting documented in baseline, numeric values unpublished | 10,000 web-services requests/day (Allowable Daily Limit; 90-day rolling average; up to 5×/day tolerated before notice) | per integration account/subscriber | daily-quota | Authenticated web services only; public careers route numeric limit not published | documented-official | https://community.icims.com/iCARE2/s/article/API-License-Terms-for-Integrating-with-iCIMS | "Up to 10,000 web services requests per day" | ⚠️ 0.5 RPS sustained = 43,200/day EXCEEDS 10,000/day on the web-services route; public route unverified |
| jazzhr (`{company}.applytojob.com`, feed `app.jazz.co`) | Keyed API limit published (scope unstated); XML feed generated once/day, cached 24 h, "heavily rate-limited" (numeric unpublished) | API 240 calls/min; feed 1 generation/day/account | API scope unstated (per-key account implied by auth, not stated); feed per-account + shared host `app.jazz.co` | request-rate; polling-frequency | API limit governs keyed API only; feed terms govern the public extraction route | documented-official | https://help.jazzhr.com/s/article/API-Overview · https://help.jazzhr.com/s/article/Integrate-JazzHR-with-Your-Career-Page-Website-Advanced-Methods | "240 calls/minute" · "generated once per day and is subject to rate limiting" | ⚠️ Code encoding 4.0 RPS equals the API ceiling exactly (no headroom, scope unstated) and must NOT govern the feed route; feed needs ≤1 poll/day/account + shared-host aggregate (unpublished) |
| jobvite (`jobs.jobvite.com`) | Job Feed API daily limit verified in official guidelines; public careers route numeric limit not published | 500 calls/day | per-customer (key + secret, paid add-on) | daily-quota | Authenticated Job Feed API only; public route not addressed | documented-official | https://careers.jobvite.com/careersite/job_feed_api.html | "We have a rate limit of 500 calls per day" | ⚠️ 0.5 RPS sustained exhausts 500/day in ~17 min on the API route; code encoding 500/day matches official value |
| joincom (`join.com`) | Current API limits published (updated 2026-11-17); older forum figures superseded | 600 requests/60 s and 100 requests/10 s (both must fit) | per-token | request-rate + burst window | Authenticated API only; public candidate route numeric limit not published | documented-official | https://docs.join.com/reference/rate-limits | "Requests are limited per token by two windows" | 0.5 RPS within API limits; public route unverified |
| kulaai (`api.kula.ai`) | Two official sources conflict; auth-gated, NOT ACTIVATABLE | Developer docs: 200/min/token sustained, burst 12,000 · Support KB: 1,000/hour/account | per-token vs per-account (conflict) | request-rate + burst; hourly window quota | Authenticated APIs only (bearer token; no approved credentials held) | documented-official (conflicting) | https://developers.kula.ai/docs/api-guides/rate-limiting · https://support.kula.ai/articles/7908994694-getting-started-with-the-kula-api | "Every API token gets 200 requests per minute" · "The rate limit is 1,000 requests per hour, per account" | ⚠️ Conservative binding value 1,000/hr/account (≈0.28 RPS avg): 0.5 RPS sustained (1,800/hr) EXCEEDS it; conflict must be resolved before any activation |
| oraclerecruiting (`{label}.fa.{pod}.oraclecloud.com`) | No official numeric limit found in Oracle REST docs for the recruiting/CE resources | — | — | unknown | Public Candidate Experience route and authenticated REST both lack a published numeric rate in sources read | not-found | https://docs.oracle.com/en/cloud/saas/human-resources/farws/op-recruitingjobrequisitions-get.html (no rate terms) | — | 0.5 RPS unverified; third-party "fair-use ~60 req/s" claims are unverified leads only |

---

## 2. Per-platform detail

### avature — not-found
- **Finding:** unverified — no official numeric limit found. Searches for Avature API/rate-limit documentation returned marketing pages and tenant job postings only; no public developer quota page was reachable.
- **Route/auth:** public tenant careers sites; Avature advertises an open API framework to customers, but no public quota terms were found.
- **Clarification requirement (draft, not sent):** Channel: Avature vendor contact/support via avature.net. Questions: (1) What request-rate, burst, concurrency and daily limits apply to unauthenticated reads of `{tenant}.avature.net` career sites, and are they scoped per-IP, per-tenant host, or platform-wide? (2) What limits apply to the authenticated API, per key/account? (3) Is there a published aggregate cap across tenants, and a preferred polling interval for job-listing freshness?

### brassring — not-found (NOT ACTIVATABLE, research only)
- **Finding:** unverified — no official numeric limit found. The official BrassRing documentation index page read (integrations/APIs, updated 2026-10-05) contains no rate-limit terms (in-page find for "rate limit": no matches). Baseline status stands: listing route unverified, route not activatable.
- **Route/auth:** Talent Gateway jobs API requires client enablement (IBM docs); no public quota terms found.
- **Clarification requirement:** Channel: BrassRing/Signal Labs product support case via documentation.brassring.com. Questions: (1) What rate, burst, concurrency and daily limits apply to Talent Gateway job listing/detail reads on `sjobs.brassring.com` / `krb-sjobs.brassring.com`, scoped per-IP, per-client (partnerid/siteid), or platform-wide? (2) Is there an approved feed/API route for third-party job aggregation, and under what polling terms?

### careerplug — documented-official
- **Finding:** Terms of Service §2(h) (effective 2026-10-01) bars API use that "exceeds reasonable request volume" and allows suspension; no numeric limit is published. The API & Data Feed Acceptable Use Policy (updated 2026-09-23) permits distribution to general-purpose job boards/aggregators and internal systems, and prohibits feeding a "Competitive Platform" (ATS/hiring-software competitor), competitor enrichment/training, and resale of access.
- **Route/auth:** OAuth-gated API per employer (baseline); XML feed plan-gated. Public board HTML route carries no published numeric limit.
- **Safety:** 0.5 RPS is numerically unverified. The AUP competitive-platform prohibition is an authorization question for publication review (whether JobIndex counts as a Competitive Platform / downstream routing), separate from quota.
- **Clarification requirement:** Channel: operations@careerplug.com (AUP §9, for pre-approval). Questions: (1) What numeric request-rate/burst/daily limits apply to the API and to XML feed retrieval, per account and per IP? (2) Does the AUP treat a neutral job-search aggregator that does not sell ATS software as a Competitive Platform, and what pre-approval process applies? (3) What polling interval does CareerPlug expect for feed consumers?

### csod — verified-official (host spacing)
- **Finding:** Baseline spec verification recorded `Crawl-delay: 10` in robots.txt on both sampled `{tenant}.csod.com` hosts; that vendor-served spacing (≥10 s between requests to a host, 0.1 RPS) governs the public extraction route. This run's web search returned no tenant robots.txt URL to re-fetch (search returned only third-party robots reports for csod.com, not used as evidence), so the spacing rests on the baseline's spec verification; re-reading each tenant's robots.txt at onboarding remains mandatory. Authenticated API throttling is separately numeric: limits vary per API, apply to all authenticated calls, are per-environment and URI-level with minute sub-limits (hourly/60); Job Application API 100/min, 6,000/hr, 144,000/day; GET Application Workflow 300/min; Foundational APIs 417/min, 25,000/hr, 600,000/day. No platform-family aggregate for public crawling is published.
- **Safety:** ⚠️ The 0.5 RPS candidate default (2 s spacing) would violate the verified 10 s spacing. Gate 1B code encoding 0.1 RPS / 10 s min-spacing is correct and binding; it is not stricter than the documented limit — it equals it. Whether spacing must also hold across the whole csod.com family (all tenants combined) is unpublished; the baseline's platform domain remains the conservative aggregate.
- **Clarification requirement (aggregate only):** Channel: Cornerstone Global Product Support / Developer Portal (csod.dev). Questions: (1) Does the robots Crawl-delay apply per tenant host only, or is there also a family-wide crawl budget across csod.com hosts per IP? (2) Is there a published concurrency ceiling for career-site reads?

### dayforce — documented-official
- **Finding:** Dayforce's RESTful web services include a client-level rate limiter whose thresholds depend on the operation (example given in records, not requests: 10 XRefCodes/second or 100/minute for one employee-details operation; heavier operations lower). No general numeric request-rate for recruiting reads was found. The OData feature publishes 10/s, 20/min, 50/hr per client, but Dayforce states OData "isn't available as a replacement for Dayforce web services" and system-to-system use violates its acceptable-use terms — so OData numbers must not be borrowed for the extraction route.
- **Route/auth:** public `jobs.dayforcehcm.com` SSR route (baseline) has no published numeric limit; REST/OData are authenticated.
- **Safety:** 0.5 RPS unverified for the public route. Flagged only as a route-misuse guard: 0.5 RPS sustained would exceed the OData 50/hr cap if OData were ever used.
- **Clarification requirement:** Channel: Dayforce support / Developer Network (developers.dayforce.com). Questions: (1) What numeric rate/burst/concurrency limits apply to unauthenticated job-board reads on jobs.dayforcehcm.com, per IP and platform-wide? (2) What are the per-operation REST thresholds for recruiting/job endpoints, and do 429/Retry-After signals exist?

### deel — documented-official
- **Finding:** Authenticated API: 5 requests/second per organization, shared across all tokens, rolling 1-second window, 429 on excess, no rate-limit headers. The public jobs board route has no published numeric limit in sources read.
- **Safety:** 0.5 RPS is within the authenticated API ceiling; public route unverified (single shared host — platform aggregate is the decision, per baseline).
- **Clarification requirement:** Channel: Deel developer support via developer.deel.com. Questions: (1) What limits apply to unauthenticated reads of jobs.deel.com boards (per-IP / platform-wide)? (2) Is there a preferred polling interval or cache guidance for board consumers?

### dover — documented-official
- **Finding:** Dover's docs page states rate limits exist and points to the API documentation at app.dover.com/docs/api; that reference page returned no extractable text in this run (fetch failure, not evidence of absence), so no numeric value could be verified. Access is plan-gated: Bearer key, Premium plan required for API access. Baseline route split stands: public feed route robots-allowed, `/api/` robots-disallowed.
- **Safety:** 0.5 RPS unverified on both routes.
- **Clarification requirement:** Channel: Dover in-app support (Get Help → Contact Support) / Dover representative. Questions: (1) What are the numeric rate/burst/daily limits for the External API per key/account? (2) What limits and polling interval apply to the public jobs feed, per IP and platform-wide?

### firststage — not-found
- **Finding:** unverified — no official numeric limit found. The vendor (now branding as First, first.cx) publishes API/MCP documentation for authenticated use; its "Connect your custom ATS" guide specifies rate-limit behaviour expected of *providers'* APIs (honour 429/Retry-After), not limits on First's own public boards. No quota terms for `{tenant}.firststage.co` board reads were found.
- **Clarification requirement:** Channel: First support via first.cx docs/contact. Questions: (1) What rate/burst/concurrency limits apply to unauthenticated reads of firststage.co job boards, per-IP, per-tenant, and platform-wide? (2) Is there a sanctioned feed/API for job aggregation and a preferred polling interval?

### freshteam — documented-official
- **Finding:** Official API docs verify the baseline figures with one refinement: Growth/Pro is MAX(50, subscribed employees)/min and Enterprise MAX(100, 2× subscribed employees)/min — i.e. 50 and 100 are floors, not caps. Trial 10/min; Free nil (no API access). Scope: per account irrespective of IP; headers `x-ratelimit-total/remaining/used-currentrequest`. The public HTML extraction route has no published limit — the route split in the baseline stands.
- **Safety:** ⚠️ On the API route, 0.5 RPS = 30/min exceeds Trial (10/min) and Free (nil); it is within Growth/Pro and Enterprise floors. Any future API-route use must pace per-account by plan, reading `x-ratelimit-total`. Public route: 0.5 RPS unverified.
- **Clarification requirement:** Channel: Freshworks/Freshteam support (developers.freshteam.com). Questions: (1) What limits apply to unauthenticated career-page reads on `{company}.freshteam.com`, per-IP and platform-wide? (2) Is there a sanctioned public job feed with stated polling terms?

### gemcom — documented-official
- **Finding:** Gem's official help states the API sits behind AWS API Gateway with per-key usage plans for rate limiting, with details in the API reference; the reference page yielded no extractable text in this run, so no numeric value is verified here. A third-party review's earlier numeric reading was struck by its own author as unreadable — treated as an unverified lead only, not evidence. API access requires a paid plan with the API enabled; keys via Team Settings (`X-API-Key` header).
- **Safety:** 0.5 RPS unverified on API and public routes.
- **Clarification requirement:** Channel: support@gem.com / Gem account team. Questions: (1) What are the per-key sustained rate, burst and daily limits for the Job Board API and ATS API? (2) What limits apply to unauthenticated reads on jobs.gem.com, per-IP and platform-wide, and what polling interval is expected?

### gohire — not-found
- **Finding:** unverified — no official numeric limit found. Official-site searches returned marketing/blog content and job postings only; no public developer API documentation or quota terms were found (third-party directories disagree on whether an API exists — not used as evidence).
- **Clarification requirement:** Channel: GoHire support/contact via gohire.io. Questions: (1) What rate/burst/concurrency limits apply to board/widget reads (careers.gohire.io, api.gohire.io), per-IP, per-board, and platform-wide? (2) Is there a sanctioned feed/API for aggregators and a preferred polling interval?

### hibob — documented-official
- **Finding:** HiBob publishes per-endpoint limits with `X-RateLimit-Limit/Remaining/Reset` headers. The extraction-relevant Job Ads endpoints (list active job ads; single job-ad detail) allow 100/min each, via authenticated service user (no special permissions required for Job Ads data). Separately, WAF rules block an IP for 5 minutes after >50 HTTP 401 (same IP or same Authorization header) or >50 HTTP 403 (same Authorization header) within 10 seconds. The unauthenticated public careers endpoint's numeric limit is not published.
- **Safety:** 0.5 RPS (30/min) is within the Job Ads API ceiling. Public route unverified. Operational rule from official docs: never retry failed 401/403 requests.
- **Clarification requirement:** Channel: HiBob developer support via apidocs.hibob.com / help.hibob.com. Questions: (1) What limits apply to unauthenticated reads of `{tenant}.careers.hibob.com` job pages, per-IP and platform-wide? (2) Is the Job Ads 100/min scoped per service user, per company, or per IP?

### hirebridge — assumed
- **Finding:** Official Zendesk help confirms RSS/XML/JSON job feeds via the API/XML integration level; no rate, burst or polling terms are published. The ≤1/day poll cap remains our inference from the baseline's daily-rebuild observation — labelled assumed, not vendor-stated.
- **Safety:** Pacing (RPS) is the wrong control for a multi-MB daily feed; the binding control is polling frequency, which is unverified. 0.5 RPS says nothing about feed politeness here.
- **Clarification requirement:** Channel: Hirebridge support (hirebridge.zendesk.com). Questions: (1) How often are RSS/XML/JSON feeds regenerated, and what polling interval does Hirebridge expect from feed consumers? (2) Are there per-IP or platform-wide request limits on rss.hirebridge.com, and is conditional-GET (ETag/Last-Modified) supported?

### hireology — not-found
- **Finding:** unverified — no official numeric limit found. Official support searches returned named-integration setup articles only; no public developer portal or quota terms were found.
- **Clarification requirement:** Channel: Hireology support (support.hireology.com). Questions: (1) What rate/burst/concurrency limits apply to careers.hireology.com board and public careers-API reads, per-IP and platform-wide? (2) Is there a sanctioned aggregation feed/API and preferred polling interval?

### hiringthing — not-found
- **Finding:** unverified — no official numeric limit found. HiringThing's developer page confirms a REST Open API with OAuth2 and a documentation hub, but the official pages read publish no numeric rate terms; the public board route is likewise unpublished.
- **Clarification requirement:** Channel: HiringThing developer program via hiringthing.com/developers. Questions: (1) What are the API rate/burst/daily limits per OAuth client/account? (2) What limits apply to unauthenticated `{tenant}.hiringthing.com` board reads, per-IP and platform-wide?

### icims — documented-official
- **Finding:** Official API Terms publish an Allowable Daily Limit of 10,000 web-services requests/day per integration account (all purchase cohorts; Streaming API does not raise it; increases sold in 10,000 blocks). Enforcement is on a 90-day rolling average: daily use may reach 5× the limit without denial, but a 90-day average above the limit triggers notice to purchase an increase or default to a hard cap. Authentication: BASIC or HMAC integration account. The public careers route's CDN rate-limiting (baseline-documented, per domain) has no published numeric values.
- **Safety:** ⚠️ 0.5 RPS sustained = 43,200/day exceeds the 10,000/day web-services limit (≈0.12 RPS average). The daily-quota domain, not pacing, is the binding control on that route. Public route: 0.5 RPS unverified.
- **Clarification requirement:** Channel: iCIMS Developer Community (developer-community.icims.com). Questions: (1) What numeric CDN rate limits (rate/burst/concurrency) apply to unauthenticated careers-{tenant}.icims.com reads, per domain and per IP? (2) Is there a sanctioned public job feed with stated polling terms?

### jazzhr — documented-official
- **Finding:** Keyed API: official help states "240 calls/minute" with 60-second timeout and 100 results/page; the scope (per key/account vs per IP) is not stated on the page — authentication is by per-account API key, but the limit's scope is unpublished. XML feed: generated once per day, cached 24 hours, "subject to rate limiting"; the FAQ states RSS/XML feeds are "heavily rate-limited and should not be pulled live" and advises caching results for 24 hours. No numeric feed limit is published; the feed host `app.jazz.co` is shared across accounts.
- **Safety:** ⚠️ Gate 1B code encoding 4.0 RPS equals 240/min exactly — zero headroom against the API ceiling, and unsafe if the unstated scope is per-IP/shared rather than per-account. It must not govern the feed route at all: the feed's binding controls are polling-frequency (≤1/day/account, cache 24 h) plus a shared-host aggregate that JazzHR does not publish. 0.5 RPS on the feed host across many accounts is unverified against "heavily rate-limited".
- **Clarification requirement:** Channel: JazzHR support (help.jazzhr.com). Questions: (1) Is the 240/min API limit scoped per API key/account or per IP? (2) What numeric limits apply to app.jazz.co feed retrieval (per account, per IP, platform-wide), and what 429 thresholds should consumers expect? (3) What polling interval does JazzHR expect for feed consumers beyond the 24 h cache guidance?

### jobvite — documented-official
- **Finding:** Official Job Feed API guidelines verify 500 calls/day: "After 500, you will not be able to retrieve new data." Access is a paid add-on with key + secret; Jobvite recommends extracting, caching and serving from the consumer's own backend, with API calls made server-side. The public `jobs.jobvite.com` route has no published numeric limit. A third-party integration guide's additional per-minute/hourly figures (15/min, 850/hr) are an unverified lead only — no official source was found for them.
- **Safety:** ⚠️ On the API route the daily quota binds: 0.5 RPS sustained exhausts 500 calls in ~17 minutes. Gate 1B code encoding 500/day matches the official value; pacing must be derived from the daily budget, not from 0.5 RPS. Public route unverified.
- **Clarification requirement:** Channel: Jobvite support / Renewal Manager (per official guidelines). Questions: (1) Are there per-minute/hourly limits in addition to 500/day, and when does the daily counter reset? (2) What limits apply to unauthenticated jobs.jobvite.com reads, per-IP and platform-wide? (3) Is the 500/day scoped per customer account across all keys?

### joincom — documented-official
- **Finding:** Current official docs (updated 2026-11-17) publish dual windows per token: 600 requests/60 s and 100 requests/10 s, both must fit; headers `X-RateLimit-*` plus burst variants; 429 with `Retry-After`. Older discussion-thread figures (40/20 s; 10/20 s) are superseded by the current reference page. The public candidate-facing route on join.com has no published numeric limit.
- **Safety:** 0.5 RPS is within both API windows. Public route unverified.
- **Clarification requirement:** Channel: JOIN developer support via docs.join.com. Questions: (1) What limits apply to unauthenticated job-board reads on join.com, per-IP and platform-wide? (2) Is there a sanctioned public feed for aggregators, and what polling interval is expected?

### kulaai — documented-official (conflicting; NOT ACTIVATABLE)
- **Finding:** Two official sources conflict. Developer docs (Rate Limiting guide + Job Board API page): 200 requests/minute per API token sustained (leaky bucket), burst up to 12,000 after idle, `X-RateLimit-*` headers, 429 + `Retry-After`; personal access tokens of one user share a budget. Support knowledge base ("Getting started with the Kula API"): 1,000 requests/hour per account, explicitly per account not per key. Both cannot be the binding constraint simultaneously (200/min/token = 12,000/hr/token vs 1,000/hr/account). Auth: bearer API token created by Super Admin/Admin; baseline status NOT ACTIVATABLE (no approved credentials).
- **Safety:** ⚠️ Until resolved, the conservative binding value is 1,000/hr/account (≈0.28 RPS average): 0.5 RPS sustained (1,800/hr) exceeds it. The developer-docs burst (12,000) must not be used as a pacing target. No activation implication today (auth-gated).
- **Clarification requirement:** Channel: api-support@kula.ai (developer docs) / support@kula.ai (KB). Questions: (1) Which limit governs the Job Boards API today — 200/min per token or 1,000/hr per account — and do both apply (token bucket inside an account cap)? (2) What is the platform-wide aggregate across accounts per IP, if any? (3) What polling interval is expected for job-board consumers?

### oraclerecruiting — not-found
- **Finding:** unverified — no official numeric limit found. Oracle's REST API reference pages for recruiting/CE resources document pagination (`limit`/`offset`, server-chosen page size) but no request-rate, burst, concurrency or daily limits in the pages read. Third-party claims of fair-use throttling (~60 req/s, 429s) are unverified leads only.
- **Route/auth:** public Candidate Experience resources on `{label}.fa.{pod}.oraclecloud.com` plus authenticated HCM REST; pod/tenant separateness of any quota is unpublished (baseline: one platform domain assumed).
- **Clarification requirement:** Channel: Oracle Support / Oracle Cloud documentation feedback (docs.oracle.com). Questions: (1) What rate/burst/concurrency limits apply to recruitingCE* Candidate Experience reads, per-IP, per-tenant (fa label), per-pod, and platform-wide? (2) What throttling signals (429/503, Retry-After) should consumers implement? (3) Is there a sanctioned aggregation route or preferred polling interval?

---

## 3. Safety flags summary

**Where the 0.5 RPS candidate default would exceed a documented official limit (route-specific):**
1. **csod (public route):** 0.5 RPS = 2 s spacing violates verified robots `Crawl-delay: 10` (0.1 RPS). Binding encoding: ≥10 s min-spacing per host; family aggregate unpublished.
2. **freshteam (API route, Trial/Free accounts):** 30/min > Trial 10/min; Free has no API access. Within Growth/Pro (≥50/min) and Enterprise (≥100/min) floors.
3. **icims (web-services route):** 43,200/day > 10,000/day Allowable Daily Limit. Daily-quota domain binds.
4. **jobvite (Job Feed API route):** 500/day exhausted in ~17 min at 0.5 RPS. Daily-quota domain binds.
5. **kulaai (if activated; currently auth-gated):** 1,800/hr > conservative official value 1,000/hr/account. Official sources conflict — resolution required first.
6. **jazzhr (feed route):** no numeric limit published, but the feed is daily-generated and "heavily rate-limited"; 0.5 RPS polling of `app.jazz.co` is unverified and the wrong control — polling-frequency (≤1/day/account) binds.

**Documented limits vs Gate 1B code encodings:**
- **csod 0.1 RPS / 10 s:** correct — equals the verified robots spacing; not stricter than documented. Aggregate across the csod.com family remains unpublished (platform domain stays conservative).
- **jazzhr 4.0 RPS:** equals the keyed-API ceiling (240/min) with zero headroom and unstated scope; **unsafe as a feed-route encoding**. Feed route needs a polling-frequency domain (≤1/day/account) + shared-host (`app.jazz.co`) aggregate (unpublished). Recommend Gate 1B split jazzhr into API-route pacing (≤240/min per account, with headroom) and feed-route polling domains.
- **jobvite 500/day:** correct — matches the official Job Feed API limit. Pacing must be budgeted from the daily quota.

**Route-misuse guards:** dayforce OData caps (50/hr) would be exceeded by 0.5 RPS, but OData is explicitly barred for system-to-system use and is not the extraction route; do not borrow its numbers. CareerPlug's AUP competitive-platform prohibition is an authorization (publication-review) question, not a quota number.

**Unverified ≠ safe:** for all 7 not-found platforms and every public route marked unverified above, 0.5 RPS has no official evidence behind it. Per the baseline binding note, internal limiter speed never justifies raising upstream traffic; these remain candidate defaults pending vendor clarification (U-03) and the throughput model.

---

## 4. Sources consulted

Official sources opened/read (accessed 2026-12-08):
- Freshteam API docs — https://developers.freshteam.com/api/
- JazzHR API Overview — https://help.jazzhr.com/s/article/API-Overview
- JazzHR career-page integration (XML feed) — https://help.jazzhr.com/s/article/Integrate-JazzHR-with-Your-Career-Page-Website-Advanced-Methods
- Jobvite Job Feed API guidelines — https://careers.jobvite.com/careersite/job_feed_api.html
- Kula rate limiting — https://developers.kula.ai/docs/api-guides/rate-limiting
- Kula support KB, getting started — https://support.kula.ai/articles/7908994694-getting-started-with-the-kula-api
- Cornerstone throttling — https://csod.dev/guides/getting-started/throttling.html
- Cornerstone Job Application API — https://csod.dev/guides/recruiting/job-application/
- Cornerstone Candidate API (application workflow) — https://csod.dev/guides/recruiting/application-workflow/
- HiBob rate limiting — https://apidocs.hibob.com/reference/rate-limiting
- HiBob Job Ads — https://apidocs.hibob.com/reference/job-ads
- iCIMS API Terms — https://community.icims.com/iCARE2/s/article/API-License-Terms-for-Integrating-with-iCIMS
- Dayforce RESTful Rate Limiter — https://help.dayforce.com/r/documents/Dayforce-Web-Services-Introduction-Guide/RESTful-Rate-Limiter
- Dayforce OData considerations — https://help.dayforce.com/r/documents/Dayforce-OData-Configuration-Guide/OData-Feature-Considerations
- Deel best practices (rate limiting) — https://developer.deel.com/api/best-practices
- JOIN rate limits — https://docs.join.com/reference/rate-limits
- CareerPlug Terms of Service — https://www.careerplug.com/terms-of-service/
- CareerPlug API & Data Feed AUP — https://www.careerplug.com/acceptable-use-policy
- Dover API docs — https://docs.dover.com/api/dover-api/ (linked API reference at app.dover.com/docs/api returned no extractable text)
- Gem API help — https://help.gem.com/databases/gem-help-center/gems-api · https://help.gem.com/internal/gem-api-overview · https://api.gem.com/ (reference page returned no extractable text)
- Hirebridge career-center integration — https://hirebridge.zendesk.com/hc/en-us/articles/115008680487-Company-Career-Center-Integration
- BrassRing integrations/APIs — https://documentation.brassring.com/docs/integrations-and-apis-integrations.md
- HiringThing developers — https://www.hiringthing.com/developers/
- First (FirstStage) docs — https://first.cx/docs/connect-your-agent · https://first.cx/docs/custom-ats-guide
- Oracle REST API reference (recruiting) — https://docs.oracle.com/en/cloud/saas/human-resources/farws/op-recruitingjobrequisitions-get.html
- Baseline evidence — `../gate1b/quota_domain_evidence.md` + `.csv` (CSOD robots verification, route splits, NOT ACTIVATABLE flags)

Searches that returned no official quota page (recorded as not-found evidence of absence in public docs, not proof of no limit): Avature API/terms rate searches; GoHire API/developer searches; Hireology API rate searches; HiringThing rate-limit searches; CareerPlug `site:api.careerplug.com` (no results); Gem `site:api.gem.com` rate search (no results); Jobvite `site:developers.jobvite.com` (no results); CSOD robots search (no tenant robots URL returned).

Third-party leads seen but **not** used as evidence: Jobvite per-minute/hourly figures via a third-party integration guide; Oracle Fusion fair-use throttling figures; Gem numeric rate reading (struck by its own author); assorted ATS directory pages (API Evangelist, Fibric, JobsPipe, HyperJobs, review sites).

*Skipped / not checked (ponytail note): no live upstream requests were made (read-only research constraint), so robots.txt files were not re-fetched this run and no 429 behaviour was probed; tenant-level robots values (CSOD) rest on baseline spec verification and must be re-read per tenant at onboarding. Risk: published limits may change; every value above is as read on 2026-12-08.*
