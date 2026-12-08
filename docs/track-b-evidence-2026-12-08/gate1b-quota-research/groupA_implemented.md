# Gate 1B Quota Research — Group A: Implemented Platforms

- **Assignment:** JI-PROMPT-2026-12-08-01 assignment B4 (vendor quota research, Group A)
- **Date of research:** 2026-12-08 (all sources accessed 2026-12-08; page crawls 10:29–10:33 UTC)
- **Baseline:** `gate1b/quota_domain_evidence.md` + `quota_domain_evidence.csv` (78 platforms)
- **Scope:** 11 implemented platforms — greenhouse, ashby, breezyhr, leverco, manatal, personio, pinpoint, recruitee, smartrecruiters, workable, comeet
- **Method:** `browser.search` then `browser.open` on official vendor sources only (developer docs, API references, help centers, official GitHub docs, robots.txt). Third-party material was used only as unverified leads and is never cited as evidence below. No vendor was contacted; no code was changed; nothing was pushed.
- **Reference default under test:** Gate 1B candidate initial default of **0.5 requests/second (platform+host), concurrency 1 per source** for undocumented platforms. 0.5 rps is a candidate default, not approved policy.

## Verification classes used

- **verified-official** — numeric limit in official vendor documentation that governs the public extraction route.
- **documented-official** — official docs state a throttling/limit, but the numeric value or its applicability to the public extraction route is partial.
- **assumed** — value derived from observation/cache behaviour, not vendor-stated.
- **not-found** — no official numeric limit found for the public extraction route. "Not found" is not evidence that no limit exists.

Classes below classify the **public extraction route** (the unauthenticated job-board/feed route JobIndex reads). Authenticated-API limits are recorded separately and never treated as governing the public route.

## Summary counts (public extraction route, 11 platforms)

| Class | Count | Platforms |
|---|---|---|
| verified-official | 1 | leverco |
| documented-official | 6 | manatal, personio, recruitee, smartrecruiters, workable, comeet |
| assumed | 0 (primary) | personio polling-frequency remains an assumed *secondary* constraint (see §2.6) |
| not-found | 4 | greenhouse, ashby, breezyhr, pinpoint |

**Headline safety result:** No platform was found where the 0.5 rps initial default exceeds a documented official limit governing the public extraction route. Three route-split cautions and two activatability constraints are flagged in §3. SmartRecruiters and Comeet remain **NOT ACTIVATABLE** (robots restriction and auth-gating respectively); this research changes neither status.

## 1. Per-platform table

| Platform | Finding (public extraction route) | Value + unit | Scope | Constraint type | Route applicability | Verification class | Source URL | Quote (≤50 words/source) | Safety flag |
|---|---|---|---|---|---|---|---|---|---|
| greenhouse | No published numeric limit for the Job Board API GET route; robots allows the board API path (only `/embed/` disallowed) | none published | n/a | n/a | Public GET route `boards-api.greenhouse.io/v1/boards/{token}/jobs` is unauthenticated; Harvest limits govern a different, authenticated API | not-found | https://docs.greenhouse.io/job-board.html ; https://boards-api.greenhouse.io/robots.txt | "Only the application submission endpoint … requires Basic Auth" (Job Board docs). robots.txt: `User-agent: *` / `Disallow: /embed/` | None vs 0.5 rps. Caution: Harvest docs warn unlisted vendors "may be subject to additional rate limits" (authenticated API only) |
| ashby | Public Job Postings API is officially documented; no rate limit stated on its page; API host serves no robots.txt (HTTP 401) | none published (public route) | n/a (public route) | n/a | Authenticated API limit (1000/min per API key) does not govern the public `posting-api/job-board/{name}` route | not-found | https://developers.ashbyhq.com/docs/public-job-posting-api ; https://docs.ashbyhq.com/how-do-i-generate-an-api-key | "This API allows you to get data for all currently published Job Postings for your organization." / "The API rate limit is 1000 requests per minute per API key." | None vs 0.5 rps on extraction route. Route-split caution: report endpoints allow 15/min per organization — 0.5 rps (30/min) would exceed that *if* reports were ever used for extraction (they are not) |
| breezyhr | Public `{company}.breezy.hr/json` feed has no official documentation or published limit | none published (public route) | n/a (public route) | n/a | Authenticated limit (100 req/60s per token) governs `api.breezy.hr/v3` only | not-found | https://developer.breezy.hr/reference/rate-limiting | "Rate limiting of the API is based on user authentication token and apply to any authenticated calls… Within each 60 second interval, we allow 100 requests" | None vs 0.5 rps. Even if the authenticated window applied, 0.5 rps = 30/60s < 100/60s |
| leverco | robots.txt on **both** API hosts publishes `Crawl-delay: 1` with `Allow: /` — minimum 1s spacing governs the public GET postings route | Crawl-delay 1 s | per-host (api.lever.co; api.eu.lever.co) | min-spacing | Governs the public GET route directly (robots.txt of the API host) | **verified-official** | https://api.lever.co/robots.txt ; https://api.eu.lever.co/robots.txt | `User-agent: *` / `Allow: /` / `Crawl-delay: 1` (identical on both hosts) | None. 0.5 rps = 2s spacing satisfies the 1s floor. Gate 1B encoding (1.0 rps / 1s) matches the documented floor exactly — not stricter, no headroom at 1.0 rps. Combined US+EU platform aggregate is unpublished (see §2.4) |
| manatal | Official numeric limit exists (100/min) but its own wording covers authenticated calls; applicability to the public Career Page API route is unstated | 100 requests / 60 s | per authentication token (authenticated API); public-route scope unstated | request-rate (fixed window) | Partial: Career Page API is listed in Manatal's official docs index, but the rate-limiting page scopes itself to authenticated calls | documented-official | https://developers.manatal.com/reference/rate-limiting ; https://developers.manatal.com/llms.txt | "Rate limiting of the API is based on each authentication token and applies to every authenticated calls… 100 requests… during each 60 seconds intervals" | None. 0.5 rps = 30/min < 100/min even if the limit applied to the public route. Baseline scope question resolved for the authenticated API: per-token |
| personio | Official numeric limits exist for the authenticated API; the public XML feed route has no vendor-stated numeric limit or polling frequency | v1: 2000 req/min global; v2: 30 req/s default; Recruiting applications/documents: 20 req/60s per company | global ceiling (v1); per-company (recruiting endpoints) | request-rate | Authenticated API (`api.personio.de`) only. Public route `{slug}.jobs.personio.com\|.de/xml` documented with no GET limit and no polling interval | documented-official (polling-frequency secondary constraint: assumed) | https://support.personio.de/hc/en-us/articles/34999436382877-Frequently-asked-questions-about-integrations-and-APIs ; https://support.personio.de/hc/en-us/articles/207576365-Integrate-jobs-from-Personio-into-your-website-via-XML | "global infrastructure limit of 2000 requests per minute… a ceiling across all requests"; "Recruiting (applications and documents): 20 requests per 60 seconds per company" | **Route-split caution:** 20/60s per company (0.333/s) is numerically below 0.5 rps but governs authenticated recruiting application/document endpoints, NOT the public XML GET feed. Do not encode as an extraction cap without vendor confirmation. Polling ≤1/board/15min remains assumed (cache-derived) |
| pinpoint | Public `postings.json` endpoint is officially documented; no rate limit stated for it or for the authenticated API | none published | n/a | n/a | Public route `{sub}.pinpointhq.com/postings.json` is officially documented as client-side fetchable; authenticated API (`X-API-KEY`) has no published limit either | not-found | https://developers.pinpointhq.com/docs/jobs-json-endpoint ; https://developers.pinpointhq.com/docs/authentication | "You can access the JSON endpoint at `https://{company-subdomain].pinpointhq.com/postings.json`… This resource can be fetched client side with no CORS issues." | None vs 0.5 rps (no documented limit to exceed) |
| recruitee | Official numeric limit exists for the authenticated ATS API (1000/min per token); the public Careers Site API has no stated numeric limit, and a dated auth change will gate it | 1000 requests / minute (ATS API); none published (Careers Site API) | per API token (ATS); per company account (Careers token, from 2027-02-10) | request-rate | Partial: ATS numeric does not govern the public careers route (`/offers` etc.) | documented-official | https://docs.recruitee.com/reference/getting-started ; https://docs.recruitee.com/reference/authentication-1 | "Rate limit is set to 1000 requests per minute per API token." / "Deadline for introducing the token to calls is 10 February 2027" | None vs 0.5 rps (≪1000/min). **Activatability deadline:** from 2027-02-10, Careers API calls without `X-Careers-Sites-Token` return 401; the XML offer feed and jobs widget are expressly not covered by the token |
| smartrecruiters | Official numeric limits verified for the Customer API (10 rps; 8 concurrent) with **per-credential** scope; scope identity for unauthenticated Posting API callers is unstated; robots.txt disallows crawling | 10 requests/second (most endpoints); 2 rps for `POST`/`DELETE /jobs/{id}/publication`; 8 concurrent requests | per API credential ("API user"); unauthenticated-caller identity unstated | request-rate + concurrency | Posting API is a Customer API component and the overview states the Customer API is guarded by throttling policies; the per-credential scope definition does not cover anonymous callers | documented-official (numeric + credentialled scope verified-official; public-route scope identity partial) | https://developers.smartrecruiters.com/docs/rate-limiting ; https://developers.smartrecruiters.com/docs/customer-overview ; https://api.smartrecruiters.com/robots.txt | "For most endpoints, SmartAPIs allow up to 10 requests per second"; "An API user is defined by the credential it uses."; robots: `User-agent: *` / `Disallow: /` | None vs 0.5 rps. Gate 1B's aggregate encoding (10 rps / conc 8 platform-wide) is **conservative** relative to the verified per-credential scope — not unsafe. **NOT ACTIVATABLE stands** (robots-restricted) |
| workable | Official numeric limits exist for the authenticated SPI v3 API; the public widget route has no published limit; robots on the board host allows crawling (no Crawl-delay) | 10 requests / 10 s (account tokens); 50 / 10 s (OAuth/partner) | per client (account, OAuth application, or partner) | burst (fixed-window allowance) | Authenticated API (`{subdomain}.workable.com/spi/v3`) only; public route `apply.workable.com/api/v1/widget/accounts/{slug}` is undocumented | documented-official | https://workable.readme.io/reference/rate-limits ; https://apply.workable.com/robots.txt | "Rate limiting of the API is based on client basis (account, oauth application or partner)" / robots: `User-agent: *` / `Content-Signal: search=yes, ai-input=yes, ai-train=no` / `Disallow:` (empty) | None. Sustained 0.5 rps = 5 req/10s, inside even the 10/10s account window. Burst-window semantics noted: the documented constraint is a window allowance, not a spacing floor |
| comeet | Official docs confirm per-IP throttling exists on the Careers API but publish no numbers; every request requires a per-company UID + Token | not published (existence + per-IP scope official) | per-IP | request-rate (threshold unpublished) | Governs the Careers API route itself — the only extraction route — but the numeric threshold is unpublished | documented-official | https://developers.comeet.com/reference/careers-api-overview | "Note that the Careers API applies IP throttling when a large number of requests is made in a short period of time." | **Unverifiable:** 0.5 rps cannot be checked against an unpublished per-IP threshold; the relevant domain is the shared per-IP aggregate across all tenants from one egress IP. **NOT ACTIVATABLE stands** (auth-gated, no token held) |


## 2. Per-platform detail

### 2.1 greenhouse (boards-api.greenhouse.io) — not-found

- **Public extraction route:** Job Board API GET endpoints on `boards-api.greenhouse.io` (e.g. `/v1/boards/{token}/jobs`). Official docs state only the application-submission endpoint requires Basic Auth; GET reads are unauthenticated.
- **Official sources checked (2026-12-08):**
  - `https://docs.greenhouse.io/job-board.html` — full Job Board API reference; an in-page search for "rate" returned only unrelated matches. No rate limit, quota, or polling guidance is stated for the GET route.
  - `https://boards-api.greenhouse.io/robots.txt` — opened directly: `User-agent: *` / `Disallow: /embed/` only. No `Crawl-delay`. The board API paths JobIndex reads are not disallowed.
  - `https://docs.greenhouse.io/harvest.html` — Harvest API (authenticated, Basic Auth API token). Rate-limiting section: requests "are limited to the amount specified in the returned `X-RateLimit-Limit` header, per 10 seconds" (example header value 50); "Unlisted vendors may be subject to additional rate limits." This governs the Harvest API only and does **not** govern the public Job Board route.
- **Finding:** unverified — no official numeric limit found for the public Job Board route. The Harvest limit is header-specified per integration (scope: per API key/integration) and is recorded here only to prevent it being mistaken for a public-route limit.
- **Safety:** 0.5 rps exceeds no documented public-route limit (none published). The "unlisted vendors" caveat means Greenhouse reserves unpublished limits for integrations it has not approved; whether any such limit touches the unauthenticated Job Board GET route is unstated.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Greenhouse developer documentation feedback / Dev Center support (docs.greenhouse.io).
  - Questions: (1) Is there a published or enforced request-rate, burst, concurrency, or polling-frequency limit for unauthenticated GET requests to the Job Board API on boards-api.greenhouse.io? (2) If enforced, what is the scope — per source IP, per board token, or platform-wide — and the numeric value and window? (3) Does the Harvest "unlisted vendors" additional-limit provision apply to Job Board API traffic? (4) Is there a recommended minimum polling interval per board?

### 2.2 ashby (api.ashbyhq.com) — not-found

- **Public extraction route:** `GET https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}` — officially documented as the Ashby Job Postings API for populating a self-hosted careers page; no key required.
- **Official sources checked (2026-12-08):**
  - `https://developers.ashbyhq.com/docs/public-job-posting-api` — full page read; no rate limit, quota, or polling guidance stated (in-page search for "limit": no matches).
  - `https://docs.ashbyhq.com/how-do-i-generate-an-api-key` — authenticated API: "The API rate limit is 1000 requests per minute per API key." Keys are issued by Organization Admins; this governs the authenticated API, not the public posting route.
  - `https://www.ashbyhq.com/product-updates/report-results-api` — report endpoints (`report.generate`, `report.synchronous`) share a limit of 15 requests/minute per Organization and max 3 concurrent report operations (the current reference pages state 4 concurrent; the product-update page says 3 — either way, report endpoints only, authenticated, and not an extraction route). Polling with a requestId bypasses limits.
  - `https://api.ashbyhq.com/robots.txt` — fetch rejected with HTTP 401: the API host serves no robots.txt. No crawl-delay is readable; absence of a robots file is recorded as "no rules served," not as permission.
- **Finding:** unverified — no official numeric limit found for the public posting route. Authenticated limits (1000/min per key; 15/min per org for reports) are documented-official for their own routes only.
- **Safety:** 0.5 rps exceeds no documented public-route limit. Route-split caution only: 0.5 rps = 30/min would exceed the 15/min report-endpoint limit if report endpoints were ever used for extraction; JobIndex's route is the posting API, so this does not bind.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Ashby developer docs feedback (developers.ashbyhq.com) / Ashby support.
  - Questions: (1) Is there an enforced rate, burst, concurrency, or polling-frequency limit on the unauthenticated Job Postings API (`posting-api/job-board/{name}`)? (2) If so, what are the numeric value, window, and scope (per IP, per board name, platform-wide)? (3) Does the 1000/min per-API-key limit have any unauthenticated analogue keyed by IP? (4) Is a robots.txt intentionally not served on api.ashbyhq.com, and is there a published crawl policy for the posting API?

### 2.3 breezyhr ({company}.breezy.hr) — not-found

- **Public extraction route:** `{company}.breezy.hr/json` feed plus job detail pages.
- **Official sources checked (2026-12-08):**
  - `https://developer.breezy.hr/reference/rate-limiting` — "Rate limiting of the API is based on user authentication token and apply to any authenticated calls… Within each 60 second interval, we allow 100 requests" (HTTP 429 + `X-RateLimit` headers on excess). By its own wording this covers authenticated calls to the Breezy API (`api.breezy.hr/v3`).
  - `https://developer.breezy.hr/llms.txt` (official docs index) — the documented API surface is the authenticated Breezy HR Public API (signin/access_token based). No official documentation of the public `{company}.breezy.hr/json` feed or any limit for it was found.
- **Finding:** unverified — no official numeric limit found for the public feed route. Authenticated limit: 100 requests/60s per user authentication token (request-rate, fixed window), documented-official for the authenticated API only.
- **Safety:** 0.5 rps exceeds no documented public-route limit; it is also inside the authenticated window (30/60s < 100/60s) if that window were ever held to apply.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Breezy developer portal (developer.breezy.hr) docs feedback / Breezy support.
  - Questions: (1) Is the `{company}.breezy.hr/json` feed an officially supported public interface, and is there a published rate, burst, or polling-frequency limit for it? (2) If a limit is enforced, what are the value, window, and scope (per IP, per company host, platform-wide)? (3) Does the 100/60s per-token API limit have any application to unauthenticated feed requests? (4) Is there a recommended minimum polling interval per company board?

### 2.4 leverco (api.lever.co / api.eu.lever.co) — verified-official

- **Public extraction route:** `GET https://api.lever.co/v0/postings/{site}` and the EU equivalent on `api.eu.lever.co`.
- **Official sources checked (2026-12-08):**
  - `https://api.lever.co/robots.txt` — opened directly: `User-agent: *` / `Allow: /` / `Crawl-delay: 1`.
  - `https://api.eu.lever.co/robots.txt` — opened directly: identical, `Crawl-delay: 1`. **This closes the baseline gap** (EU host previously unverified).
  - `https://github.com/lever/postings-api/blob/HEAD/README.md` (Lever's official Postings API repo) — the only numeric limit stated is for application submission: more than 2 application POST requests per second returns 429, API key required. POST-only; it does not govern GET extraction. No numeric GET limit is stated.
- **Finding:** verified-official min-spacing constraint: **≥1 second between requests, per host**, published in robots.txt on both API hosts and governing the public GET route. Constraint type: min-spacing. Scope: per-host. A combined platform-wide cap across the US and EU hosts is not published.
- **Safety:** 0.5 rps (2s spacing) satisfies the 1s floor on each host. The existing Gate 1B encoding (1.0 rps / 1s spacing) matches the documented floor exactly — it is not stricter than the vendor limit and leaves no headroom; any spacing jitter below 1.0s at 1.0 rps would breach the published floor, whereas the 0.5 rps candidate default carries 2× headroom. If both hosts are paced at 0.5 rps concurrently, aggregate platform traffic is 1.0 rps split across two hosts, each individually compliant; no published aggregate cap exists to check against.
- **Vendor clarification requirement (optional, low priority; drafted, not sent):**
  - Channel: Lever developer support / Postings API GitHub repo issues.
  - Questions: (1) Does Lever enforce any aggregate request cap across api.lever.co and api.eu.lever.co combined, beyond the per-host 1s crawl-delay? (2) Is the 1s crawl-delay intended as a hard minimum spacing for API clients, or a crawler guideline only?

### 2.5 manatal (api.manatal.com) — documented-official

- **Public extraction route:** Career Page API (`/career-page/{client_slug}/jobs/`, `open/v1/career-pages/{client_slug}/job-posts`).
- **Official sources checked (2026-12-08):**
  - `https://developers.manatal.com/reference/rate-limiting` — "Rate limiting of the API is based on each authentication token and applies to every authenticated calls… 100 requests… during each 60 seconds intervals" (429 on excess). **Baseline scope question resolved for the authenticated API: per-token.**
  - `https://support.manatal.com/docs/pricing.md` — Open API is an Enterprise Plus feature with "Fair usage limit 100 requests/minute."
  - `https://support.manatal.com/docs/mcp-server.md` — repeats "Standard API rate limits… 100 requests per minute."
  - `https://developers.manatal.com/llms.txt` (official docs index) — lists the Career Page API endpoints, confirming the public route is an official surface; the rate-limiting page, however, scopes itself to authenticated calls, so applicability of the 100/min limit to unauthenticated career-page requests is unstated.
- **Finding:** documented-official. Numeric limit (100 req/60s, request-rate, per-token) is official for the authenticated API; route applicability to the public Career Page API is partial.
- **Safety:** 0.5 rps = 30/min is below 100/min even under the strictest reading (limit applied to the public route, aggregated per token-equivalent). No exceedance.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Manatal developer portal (developers.manatal.com) support.
  - Questions: (1) Does the 100 requests/60s limit apply to unauthenticated Career Page API requests? (2) If a separate limit governs the Career Page API, what are its value, window, and scope (per IP, per client_slug, platform-wide)? (3) Is there a recommended minimum polling interval per career page?

### 2.6 personio ({slug}.jobs.personio.com|.de) — documented-official; polling assumed

- **Public extraction route:** XML feed `{slug}.jobs.personio.com|.de/xml` (one request returns the whole board).
- **Official sources checked (2026-12-08):**
  - `https://support.personio.de/hc/en-us/articles/34999436382877-Frequently-asked-questions-about-integrations-and-APIs` — authenticated API limits: v1 global 2000 requests/minute ("a ceiling across all requests"); v2 default 30 requests/second; endpoint-specific "Recruiting (applications and documents): 20 requests per 60 seconds per company." These govern the credentialled API on api.personio.de.
  - `https://support.personio.de/hc/en-us/articles/207576365-Integrate-jobs-from-Personio-into-your-website-via-XML` — official XML-feed setup article: feed at `youraccount.jobs.personio.com/xml`, no credentials mentioned, **no polling interval or request limit stated**.
  - `https://raw.githubusercontent.com/personio/api-docs/master/personio-recruiting-api.yaml` (Personio's official Recruiting API spec) — documents the `/xml` feed with no GET rate limit; its 429 responses and the deprecated "100 applications in 60 seconds per IP address" apply to application-submission POSTs only.
  - Baseline-recorded (not re-opened this pass): tenant-host robots.txt reads `Allow: /` (ottonova board).
- **Finding:** documented-official for the platform (official numerics exist); for the public XML route specifically, no vendor-stated numeric limit or polling frequency was found. The baseline polling constraint (≤1 poll/board/15min) remains **assumed**, derived from CDN cache headers (`s-maxage=3600`), not from any Personio statement. Constraint types kept distinct: the official numerics are request-rate limits on the authenticated API; the polling-frequency constraint on the XML route is assumed.
- **Safety:** **Route-split caution.** The recruiting limit of 20 req/60s per company (0.333/s) is numerically stricter than the 0.5 rps candidate default, but it governs authenticated recruiting application/document endpoints, not public XML GETs. Encoding it as an extraction cap would be an error; conversely, if any future Personio integration used the authenticated recruiting endpoints, a 0.5 rps per-company pace would exceed the documented 20/60s limit and must be capped at ≤0.333/s per company for those endpoints. The v1 global ceiling (2000/min) and v2 default (30/s) are far above 0.5 rps. On the XML route itself, 0.5 rps platform+host with the assumed 15-minute per-board polling floor is the binding practical constraint, and it is assumed, not verified.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Personio Developer Hub (developer.personio.de) / Personio support.
  - Questions: (1) Is there a published or enforced request-rate or polling-frequency limit for the public XML feed (`{account}.jobs.personio.com/xml`)? (2) What minimum polling interval per board does Personio recommend or enforce? (3) Do any of the authenticated-API limits (v1 2000/min global, v2 30/s, recruiting 20/60s per company) apply to XML-feed GET requests? (4) Is the feed's cache lifetime (observed `s-maxage=3600`) a stable, documented contract integrators may rely on?


### 2.7 pinpoint ({sub}.pinpointhq.com) — not-found

- **Public extraction route:** `GET https://{sub}.pinpointhq.com/postings.json` (officially documented Job Postings JSON Endpoint; supersedes the deprecated `jobs.json`).
- **Official sources checked (2026-12-08):**
  - `https://developers.pinpointhq.com/docs/jobs-json-endpoint` — full page read: documents the endpoint, filters, locales, and job-board source attribution (`utm_medium`/`utm_source`, e.g. `utm_medium=job_board`). No rate limit, quota, or polling guidance is stated (in-page search for "rate": only unrelated matches).
  - `https://developers.pinpointhq.com/docs/authentication` — the Pinpoint API requires an `X-API-KEY` header (401 without); example `https://your-subdomain.pinpointhq.com/api/v1/jobs`. No rate limit is stated for the authenticated API either; the only "rate limiting" mention in the developers overview is a recommendation that Integration Plugin authors rate-limit their own endpoints, not a Pinpoint API limit.
- **Finding:** unverified — no official numeric limit found for the public `postings.json` route (or for the authenticated API). The public route itself is officially documented and expressly contemplates job-board display, including source attribution parameters.
- **Safety:** 0.5 rps exceeds no documented limit (none published).
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Pinpoint developer docs "Contact us" page (developers.pinpointhq.com) / Pinpoint support.
  - Questions: (1) Is there an enforced rate, burst, concurrency, or polling-frequency limit on the public `postings.json` endpoint? (2) If so, what are the value, window, and scope (per IP, per subdomain, platform-wide)? (3) Is there a rate limit on the authenticated API (`X-API-KEY`), and if so what is its scope? (4) Is there a recommended minimum polling interval per careers site?

### 2.8 recruitee ({company}.recruitee.com) — documented-official

- **Public extraction route:** Careers Site API (`/offers`, `/offers/:id`, `/offers/:offer_slug/candidates` on `{company}.recruitee.com`), plus the XML offer feed and jobs widget.
- **Official sources checked (2026-12-08):**
  - `https://docs.recruitee.com/reference/getting-started` — ATS API (Bearer token, api.recruitee.com): "Rate limit is set to 1000 requests per minute per API token."
  - `https://docs.recruitee.com/reference/authentication-1` — Careers Site API authentication: "Deadline for introducing the token to calls is 10 February 2027"; after that date, calls without an `X-Careers-Sites-Token` return 401. The token is per single company account and covers `/offers`, `/offers/:id`, `/offers/:offer_slug/candidates`. "The XML offer feed and jobs widget are not covered by the Careers API token." No numeric rate limit is stated for the Careers Site API.
- **Finding:** documented-official. Numeric limit (1000/min, request-rate, per-token) is official for the authenticated ATS API only; the public careers route has no published numeric limit. Separately, a dated auth change (2027-02-10) will end unauthenticated access to the Careers Site API endpoints (XML feed and widget excepted).
- **Safety:** 0.5 rps is far below 1000/min; no rate exceedance under any reading. **Activatability flag (not a rate flag):** any Gate 1B-era assumption that the Recruitee careers route stays unauthenticated expires on 2027-02-10. Before that date, extraction planning must either obtain per-company Careers Site tokens, move to the XML offer feed (expressly outside the token requirement), or accept route closure. Tenant-host robots.txt was not checked first-hand this pass (third-party leads indicate `{company}.recruitee.com/robots.txt` redirects to the company's career domain; unverified).
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Recruitee developer docs (docs.recruitee.com) feedback / Recruitee support.
  - Questions: (1) Is there a numeric rate, burst, or polling-frequency limit for the Careers Site API (`/offers` family), before or after the 2027-02-10 token deadline? (2) What is the scope of any such limit (per IP, per company account, per token, platform-wide)? (3) Will the XML offer feed remain token-free and rate-unlimited after 2027-02-10, and is it a supported route for third-party job-board aggregation? (4) How are Careers Site tokens issued to third-party aggregators who are not the account holder?

### 2.9 smartrecruiters (api.smartrecruiters.com) — documented-official; NOT ACTIVATABLE

- **Public extraction route:** Posting API `GET https://api.smartrecruiters.com/v1/companies/{companyIdentifier}/postings` (and `/{postingId}`), accessible without authentication for public postings.
- **Official sources checked (2026-12-08):**
  - `https://developers.smartrecruiters.com/docs/rate-limiting` — "For most endpoints, SmartAPIs allow up to 10 requests per second"; 2 rps for `POST`/`DELETE /jobs/{id}/publication` and GET offers documents; "up to 8 concurrent requests"; 1 concurrent for GET /candidates; `X-RateLimit` headers on every response. Scope: "An API user is defined by the credential it uses. As a result, each distinct API credential is considered an API user."
  - `https://developers.smartrecruiters.com/docs/throttling-policies` — corroborates: "All throttling policies are applied to an individual Customer API user"; 10 rps / 8 concurrent.
  - `https://developers.smartrecruiters.com/docs/customer-overview` — the Posting API is a component of the Customer API; "The Customer API is guarded by several throttling policies"; Posting API and Common Elements are the endpoints available "Without Authentication." The 10 rps / 8-concurrent policies are stated for the Customer API generally, with the 2 rps carve-outs listed (the Posting API GET is not among them).
  - `https://api.smartrecruiters.com/robots.txt` — opened directly: `User-agent: LinkedInBot` / `Allow: /v1/companies/`; `User-agent: *` / `Disallow: /`.
- **Finding:** documented-official for the public route. The numeric limits (10 rps request-rate; 8 concurrent concurrency) and the per-credential scope are verified-official for credentialled Customer API use, and the Posting API's inclusion in the throttled Customer API is stated. What remains partial is the scope identity applied to **unauthenticated** Posting API callers: the per-credential definition does not cover anonymous traffic, and no doc states whether anonymous calls are bucketed per-IP, per companyIdentifier, or in a shared anonymous pool. **Baseline scope question resolved for credentialled use: per-credential, not per-IP and not platform-aggregate.**
- **Safety:** 0.5 rps is far below 10 rps and concurrency 1 is below 8 under every plausible scope reading (including a hypothetical shared anonymous bucket, where 0.5 rps platform+host remains the aggregate). The existing Gate 1B encoding (10 rps / conc 8 as a platform aggregate) is **conservative** relative to the verified per-credential scope — it can only under-use the allowance, never exceed it — so it is not unsafe; it is, however, stricter than the vendor limit for any single-credential scenario and could be revisited if the platform ever becomes activatable. **NOT ACTIVATABLE stands:** robots.txt disallows all crawling for `User-agent: *`; the rate-limit findings do not change the activation status, and no extraction may proceed on this platform under current policy.
- **Vendor clarification requirement (drafted, not sent; relevant only if activation policy is ever revisited):**
  - Channel: SmartRecruiters developer portal (developers.smartrecruiters.com) support.
  - Questions: (1) For unauthenticated Posting API GET requests, what identity do the throttling policies bucket by (source IP, companyIdentifier, shared anonymous pool)? (2) Do the 10 rps / 8-concurrent limits apply unchanged to unauthenticated Posting API traffic? (3) Does SmartRecruiters offer a partner/aggregator programme under which the robots.txt restriction on api.smartrecruiters.com is lifted for approved consumers?

### 2.10 workable (apply.workable.com) — documented-official

- **Public extraction route:** widget API `GET https://apply.workable.com/api/v1/widget/accounts/{slug}` (one request per board; `?details=true` adds descriptions).
- **Official sources checked (2026-12-08):**
  - `https://workable.readme.io/reference/rate-limits` — "Rate limiting of the API is based on client basis (account, oauth application or partner)"; account tokens **10 requests / 10 seconds**, OAuth/partner **50 / 10 seconds**; 429 + `X-Rate-Limit` headers. Governs the authenticated SPI v3 API (`{subdomain}.workable.com/spi/v3`).
  - `https://apply.workable.com/robots.txt` — opened directly: `User-agent: *` / `Content-Signal: search=yes, ai-input=yes, ai-train=no` / `Disallow:` (empty). Crawling is not disallowed; no `Crawl-delay` is published. (The `ai-train=no` content signal restricts AI training use, not reading; it is recorded here as a use-policy signal, not a quota.)
  - No official Workable documentation of the public widget route or any limit for it was found. The baseline's burst observation (~8 req/40s) remains third-party only and is **not** used as evidence.
- **Finding:** documented-official. Numeric limits (10/10s account; 50/10s OAuth/partner; burst-type fixed-window allowances, per-client scope) are official for the authenticated API only; the public widget route's limit is not-found.
- **Safety:** Sustained 0.5 rps = 5 requests/10s, inside even the strictest documented window (10/10s) if it were held to apply; concurrency 1 is compatible. Note the constraint-type distinction: the documented Workable limits are burst-window allowances, not spacing floors — a paced 0.5 rps stream satisfies them, whereas an unpaced burst of 11 requests inside one 10s window would not, even at the same average rate. The Gate 1B candidate default (paced 0.5 rps, concurrency 1) is on the safe side of both semantics.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Workable developer docs (workable.readme.io) feedback / Workable support (help.workable.com).
  - Questions: (1) Is the `apply.workable.com/api/v1/widget/accounts/{slug}` endpoint an officially supported public interface, and is there a published rate, burst, or polling-frequency limit for it? (2) If a limit is enforced, what are the value, window, and scope (per IP, per account slug, platform-wide)? (3) Do the SPI v3 limits (10/10s account, 50/10s OAuth/partner) have any application to widget-route traffic? (4) Is there a recommended minimum polling interval per account board?

### 2.11 comeet (www.comeet.co) — documented-official; NOT ACTIVATABLE

- **Public extraction route:** Careers API on www.comeet.co — but every request requires a per-company UID + Token, so there is no unauthenticated extraction route.
- **Official sources checked (2026-12-08):**
  - `https://developers.comeet.com/reference/careers-api-overview` — "Note that the Careers API applies IP throttling when a large number of requests is made in a short period of time." No numeric threshold, window, or concurrency value is published. Per-company UID + Token required in every request.
- **Finding:** documented-official. The existence of throttling and its per-IP scope are official; the numeric value is not-found. Constraint type: request-rate with an unpublished threshold. Scope: per-IP — i.e. the shared aggregate of all tenants' traffic from one egress IP, not per-tenant.
- **Safety:** **Unverifiable.** 0.5 rps cannot be checked against an unpublished per-IP threshold; if the threshold were, hypothetically, below 0.5 rps aggregate per IP, the candidate default would exceed it — but no evidence supports any specific value, and none is assumed here. This is moot for activation: **NOT ACTIVATABLE stands** (auth-gated; no UID/Token held; token issuance is per-company). The per-IP scope is nevertheless recorded because it is the correct quota domain (shared) should Comeet ever become activatable: pacing would need to budget the aggregate across all Comeet tenants from one egress IP, not per-source allowances.
- **Vendor clarification requirement (drafted, not sent):**
  - Channel: Comeet developer portal (developers.comeet.com) support.
  - Questions: (1) What is the numeric IP-throttling threshold for the Careers API (requests per window, burst allowance, concurrency cap)? (2) Is throttling keyed purely per-IP, or per-IP-plus-company-UID? (3) Is there a partner/aggregator programme issuing Careers API tokens to third-party job boards, and what rate terms apply under it? (4) Is there a recommended minimum polling interval per company?

## 3. Safety flags summary

**Exceedance flags (0.5 rps candidate default vs documented official limit governing the public extraction route): none.** No platform in Group A has a documented official public-route limit below 0.5 rps (or a spacing floor above 2s, or a concurrency cap below 1).

**Flags requiring Gate 1B attention:**

1. **leverco — verified floor, encoding has zero headroom (informational).** robots.txt `Crawl-delay: 1` on both api.lever.co and api.eu.lever.co (EU now verified, closing the baseline gap). The 0.5 rps candidate default (2s spacing) complies with 2× headroom. The existing Gate 1B encoding of 1.0 rps / 1s spacing sits exactly on the documented floor — compliant but with no margin for spacing jitter. No documented limit is stricter than the encoding; the encoding equals the limit.
2. **personio — route-split caution (stricter documented limit on a different route).** The authenticated recruiting limit of 20 req/60s per company (0.333/s) is numerically stricter than 0.5 rps. It does **not** govern the public XML extraction route and must not be encoded as an extraction cap. It becomes binding only if authenticated recruiting endpoints are ever used, in which case per-company pacing must be ≤0.333/s for those endpoints. The XML-route polling floor (≤1/board/15min) remains assumed, not verified.
3. **smartrecruiters — scope correction (encoding conservative, not unsafe).** The 10 rps / 8-concurrent limits are verified per-credential, not platform-aggregate. Gate 1B's aggregate encoding under-uses the allowance and cannot exceed it. Unauthenticated-caller bucketing remains unstated. **NOT ACTIVATABLE stands** (robots `Disallow: /` for `User-agent: *`); no rate finding changes this.
4. **comeet — unverifiable threshold (shared per-IP domain).** Per-IP throttling is official but its numeric threshold is unpublished, so 0.5 rps can be neither cleared nor flagged against evidence. **NOT ACTIVATABLE stands** (per-company UID+Token required, none held). Recorded for domain correctness: if ever activatable, the binding domain is the shared per-IP aggregate.
5. **recruitee — dated activatability deadline (not a rate flag).** From **2027-02-10**, Careers Site API calls without `X-Careers-Sites-Token` return 401 (XML offer feed and jobs widget expressly exempt). Rate-wise 0.5 rps is far inside the documented 1000/min ATS limit. Planning must resolve token acquisition or XML-feed migration before the deadline.
6. **ashby — route-split caution (report endpoints only).** The 15 req/min per-organization report-endpoint limit would be exceeded by a 0.5 rps (30/min) pace *if* report endpoints were used for extraction. They are not; the public posting route has no published limit. Recorded to prevent future route confusion.
7. **workable — burst-window semantics.** Documented limits are fixed-window allowances (10/10s account; 50/10s OAuth/partner, authenticated API). A paced 0.5 rps stream (5/10s) satisfies them; an unpaced burst at the same average rate might not. The candidate default's pacing + concurrency 1 is the safe side. Public widget route: no published limit; robots allows crawling with an `ai-train=no` content signal (use-policy signal, not a quota).
8. **greenhouse — reserved unpublished limits (authenticated API).** Harvest docs state unlisted vendors "may be subject to additional rate limits." No public-route limit is published; the reservation is recorded so "not-found" is not misread as "no limit exists."

**Stricter-than-encoding check (Gate 1B encodings named in the assignment):** leverco 1.0 rps/1s — documented floor equals the encoding (not stricter). smartrecruiters 10 rps/conc 8 — documented limits equal the encoding numerically but with per-credential scope, making the aggregate encoding stricter than required (safe direction). csod 0.1, jazzhr 4.0, jobvite 500/day belong to other groups and were not encountered in Group A sources.

**Baseline updates established by this research:**

- leverco EU host robots: **verified** (`Crawl-delay: 1`, identical to US) — baseline gap closed.
- manatal 100/min scope: **per authentication token** (authenticated API) — baseline scope question resolved; public-route applicability still partial.
- smartrecruiters 10 rps / 8 concurrent scope: **per API credential** — baseline scope question resolved for credentialled use; unauthenticated bucketing unstated.
- personio polling ≤1/15min: remains **assumed**; official XML documentation states no polling interval.
- workable burst observation: remains **third-party only**; official documented limits are the authenticated SPI v3 windows.
- comeet per-IP throttling: existence and scope official; numeric threshold still **not published**.

## 4. Sources consulted

All sources accessed 2026-12-08. Only official vendor sources are listed as evidence; third-party material consulted as leads is listed separately and supports no claim above.

### Official vendor sources (evidence)

**greenhouse**
- https://docs.greenhouse.io/job-board.html
- https://docs.greenhouse.io/harvest.html
- https://boards-api.greenhouse.io/robots.txt

**ashby**
- https://developers.ashbyhq.com/docs/public-job-posting-api
- https://docs.ashbyhq.com/how-do-i-generate-an-api-key
- https://www.ashbyhq.com/product-updates/report-results-api
- https://developers.ashbyhq.com/reference/reportgenerate (page body renders as a loading shell in text fetch; limits corroborated via the product-updates page above)
- https://api.ashbyhq.com/robots.txt (fetch rejected: HTTP 401 — no robots file served)

**breezyhr**
- https://developer.breezy.hr/reference/rate-limiting
- https://developer.breezy.hr/llms.txt

**leverco**
- https://api.lever.co/robots.txt
- https://api.eu.lever.co/robots.txt
- https://github.com/lever/postings-api/blob/HEAD/README.md

**manatal**
- https://developers.manatal.com/reference/rate-limiting
- https://developers.manatal.com/llms.txt
- https://support.manatal.com/docs/pricing.md
- https://support.manatal.com/docs/mcp-server.md

**personio**
- https://support.personio.de/hc/en-us/articles/34999436382877-Frequently-asked-questions-about-integrations-and-APIs
- https://support.personio.de/hc/en-us/articles/207576365-Integrate-jobs-from-Personio-into-your-website-via-XML
- https://raw.githubusercontent.com/personio/api-docs/master/personio-recruiting-api.yaml

**pinpoint**
- https://developers.pinpointhq.com/docs/jobs-json-endpoint
- https://developers.pinpointhq.com/docs/authentication
- https://developers.pinpointhq.com/llms.txt

**recruitee**
- https://docs.recruitee.com/reference/getting-started
- https://docs.recruitee.com/reference/authentication-1

**smartrecruiters**
- https://developers.smartrecruiters.com/docs/rate-limiting
- https://developers.smartrecruiters.com/docs/throttling-policies
- https://developers.smartrecruiters.com/docs/customer-overview
- https://developers.smartrecruiters.com/docs/endpoints
- https://api.smartrecruiters.com/robots.txt

**workable**
- https://workable.readme.io/reference/rate-limits
- https://apply.workable.com/robots.txt

**comeet**
- https://developers.comeet.com/reference/careers-api-overview

### Baseline (internal)
- `gate1b/quota_domain_evidence.md` and `quota_domain_evidence.csv` (read first; personio tenant robots `Allow: /` is baseline-recorded and was not re-opened this pass)

### Third-party leads consulted (not evidence; no claim above rests on these)
- Search-indexed third-party write-ups of ATS public feeds (dev.to, GitHub source notes, vendor-review sites) used only to locate official pages and to sanity-check "no published limit" impressions for greenhouse, ashby, breezyhr, workable, and recruitee tenant robots behaviour.

## 5. What was not checked (residual risk)

- Tenant-host robots.txt files were not opened first-hand for breezyhr, recruitee, manatal, pinpoint, or comeet (per-tenant hosts have no single canonical robots URL; recruitee tenant robots reportedly redirect to company career domains — third-party lead only). Personio tenant robots is baseline-recorded, not re-verified this pass.
- Terms-of-service / API-terms pages beyond the developer docs above were not exhaustively reviewed for quota clauses; a limit stated only in legal terms (not in developer docs) would be missed.
- No live probing was performed: enforced-but-unpublished limits (e.g. Comeet's per-IP threshold, Greenhouse's "unlisted vendor" limits) cannot be detected by documentation research. "Not-found" therefore means "no official numeric limit published in the sources above as of 2026-12-08," never "no limit exists."
- Vendor clarification requirements in §2 are drafts only; no vendor was contacted, per assignment constraints.
