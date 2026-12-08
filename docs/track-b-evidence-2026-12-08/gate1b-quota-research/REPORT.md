# B4 — Vendor quota research report (JI-PROMPT-2026-12-08-01, -07 directive)

**Date:** 2026-12-08 · **Method:** official vendor documentation only (developer
docs, API references, help centers, terms, robots.txt) via web search + page
fetch; no vendor contact, no live upstream extraction requests, no code
changes. Third-party figures recorded as unverified leads only.
**Baseline:** `gate1b/quota_domain_evidence.md` + `.csv` (78 platforms).
**Detail:** `quota_research.csv` (78 rows, source URL + verification class per
row) and group files `groupA_implemented.md`, `groupB_wave1a.md`,
`groupC_outstanding1.md`, `groupD_outstanding2.md` (full quotes, per-platform
clarification drafts, sources consulted).

**Mandatory skills:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices — all four read and available. The Supabase
skills had no substantive application to this read-only web research beyond
evidence labelling and no-live-access discipline; ponytail/karpathy discipline
(minimal scope, evidence-labelled claims) applied throughout.

## Coverage summary vs baseline

Baseline numeric-quota field: verified 6 · documented 9 · assumed 2 · not
measured 61. This research classifies by **public-extraction-route
applicability** (a stricter, route-aware class):

| Verification class (this research) | Count | Platforms |
|---|---|---|
| verified-official (numeric limit in official docs governing the public route, incl. per-board/per-host robots spacing) | 6 | leverco, csod, jobboardcom (vendor host), jobiqo (one board), niceboard (one board), talenetic (one board) |
| documented-official (official throttling/limits stated; numeric value, scope or public-route applicability partial) | 39 | see CSV |
| assumed | 1 | hirebridge (polling ≤1/day, cadence-derived) + personio polling as assumed secondary constraint |
| not-found (no official numeric limit found) | 32 | see CSV |

Central finding: **almost no platform publishes a numeric limit governing its
public job-board/feed extraction route end-to-end.** Numeric limits found
overwhelmingly govern authenticated APIs (per-token/per-credential), which do
not govern the public route. Public routes are governed by per-host/per-board
robots crawl-delay where published, or are unpublished. "Not found" means
*not published in official sources as of 2026-12-08*, never "no limit exists."

Baseline questions resolved by official sources:

- **leverco** — robots `Crawl-delay: 1` verified on **both** api.lever.co and
  api.eu.lever.co (EU gap closed); US+EU aggregate unpublished.
- **smartrecruiters** — 10 rps / 8 concurrent scope is **per-credential**
  (Gate 1B aggregate encoding is conservative, safe direction);
  unauthenticated-caller bucketing unstated; NOT ACTIVATABLE stands
  (robots `Disallow: /`).
- **manatal** — 100/min is **per-token** (authenticated); public Career Page
  API applicability unstated.
- **jboardio** — 100/min scope confirmed per API client.
- **freshteam** — per-plan figures refined: Growth/Pro = MAX(50,
  employees)/min, Enterprise = MAX(100, 2×employees)/min (floors, not caps);
  official-API route only.
- **kulaai** — official-source conflict unresolved: developer docs
  200/min/token (burst 12,000) vs support KB 1,000/hr/account; conservative
  value recorded; auth-gated/NOT ACTIVATABLE regardless.
- **joincom** — current limits 600/60s + 100/10s per token (updated
  2026-11-17) supersede older forum figures.
- **icims** — 10,000/day is a 90-day rolling-average limit with 5× daily
  tolerance (web-services route).

## Safety flags (0.5 RPS platform+host initial default; 30/min = 43,200/day sustained)

### ⛔ Definite exceedance on the public route — default must not apply as-is

| Platform | Documented limit | Required control |
|---|---|---|
| csod | robots Crawl-delay 10 → ≤0.1 RPS/host-family (verified-official) | Code encoding 0.1 rps/10s is correct and binding; keep spacing floor |
| jobiqo, talenetic (boards with Crawl-delay 10) | ≤0.1 RPS per board host | Read each board's robots crawl-delay before activation; floor spacing at that value; platform default never overrides per-board crawl-delay |

### ⛔ Conditional exceedance — documented limit below 0.5 RPS on a route that must be budgeted separately

| Platform | Documented limit | Note |
|---|---|---|
| trakstar | 100 requests/5 min **per IP** (0.333 RPS) on keyed API; jsapi applicability unverified | Per-IP scope counts exactly the platform+host aggregate from one egress IP. Cap ≤100/5 min per egress IP until vendor confirms jsapi applicability |
| freshteam | Trial 10/min, Free nil (official API route) | Route-specific budget; public route unpublished |
| icims | 10,000/day web-services route (90-day rolling avg, 5× tolerance) | Route-specific budget |
| jobvite | Job Feed API 500/day/customer | Code encoding 500/day matches official; 0.5 RPS would exhaust in ~17 min |
| kulaai | 1,000/hr/account (conservative official value) vs 1,800/hr at 0.5 RPS | Auth-gated/NOT ACTIVATABLE regardless |
| sapsuccessfactors | 25/min endpoint caps ($metadata/$batch/upsert) < 30/min | Authenticated-route caps; route-specific budget |
| taleo | 25,000 calls/day < 43,200/day sustained | Route-specific budget |
| zohorecruit | Free 5,000 credits/day (OAuth API) | Public route unpublished |
| eightfoldai | Customer-API per-endpoint 20/min (0.333 RPS) | Governs authenticated customer API, not public route; public limit unpublished |
| personio | Recruiting endpoints 20/60s per company (0.333/s) | Governs authenticated recruiting endpoints, NOT public XML feed; must not be encoded as extraction cap |
| ashby | 15/min per-org report endpoints | Only binding if report endpoints used for extraction (they are not) |

### ⚠️ Encoding / polling cautions

- **jazzhr** — 4.0 RPS encoding equals the keyed-API ceiling (240/min) with
  zero headroom and unstated scope, and must NOT govern the feed route: the
  feed is daily-generated and "heavily rate-limited". Recommend splitting
  jazzhr into API-route and feed-route domains (polling ≤1/day/account +
  shared `app.jazz.co` aggregate, unpublished).
- **leverco** — 1.0 rps/1s encoding sits exactly on the documented
  Crawl-delay floor: compliant, zero margin. 0.5 RPS default complies (2×
  headroom).
- **teamtailor** — partner XML feed generated 3×/day: cap partner-feed polls
  at ≤3/day/feed. API limit 50/10s verified (0.5 RPS satisfies).
- **smartrecruiters** — 10 rps/conc-8 encoding is conservative vs the
  per-credential official scope (safe direction); NOT ACTIVATABLE stands.
- **csod / jobvite encodings** — verified correct against official sources.
- **dayforce** — OData caps (50/hr) must not be borrowed (OData barred for
  system-to-system use; not the extraction route).
- **hibob** — WAF blocks IPs 5 min after >50 auth-failure responses/10s:
  never retry 401/403.
- **careerplug** — AUP prohibits feeding a "Competitive Platform": an
  authorization/publication-review question, not a quota number.
- **recruitee** — activatability deadline: from **2027-02-10** Careers Site
  API calls without `X-Careers-Sites-Token` return 401 (XML feed/widget
  exempt). Token acquisition or XML migration must resolve before then.
- **polymer** — throttling confirmed on the exact public extraction route,
  numeric unpublished: highest-priority clarification.
- **pageup** — a daily cap demonstrably exists but its value is unpublished.
- **comeet** — per-IP throttling official, threshold unpublished; shared
  per-IP aggregate is the correct domain; NOT ACTIVATABLE stands.

### Unverified — 0.5 RPS has no official evidence behind it

All 32 not-found platforms plus the public-route side of every
documented-official platform (incl. greenhouse, ashby, breezyhr, pinpoint,
hirehive, jobkit, applicantpro, isolvedhire, bamboohr numeric, rippling/adp
public routes, wpjobmanager per-site). Each carries a drafted vendor
clarification requirement in the group files (exact questions + channel);
none was sent. The 0.5 RPS default remains a conservative operating default
pending U-03/vendor confirmation — this research found no official evidence
that it is *permitted*, only specific places where it is *exceeded*.

## Per-platform findings (compact; full detail + quotes in CSV/group files)

| Platform | Class | Value + unit | Scope | Constraint | Safety flag (short) |
|---|---|---|---|---|---|
| adp | documented-official | Up to 10 concurrent API calls/second, burst allowance 150% within a mi… | Per consumer application on the Marketplace ESI ga… | concurrency + burst | ✅ No exceed on documented gateway numbers (concurrency 1/source, 0.5 RPS ≪ 10 concurrent/s); public-route limi… |
| applicantpro | not-found | — | — | unknown | 🟡 UNVERIFIED — no official numeric limit found |
| artha | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found (platform not activatable in any case) |
| ashby | not-found | none published (public route) | n/a (public route) | n/a | None vs 0.5 rps on extraction route. Route-split caution: report endpoints allow 15/min per organization — 0.5… |
| avature | not-found | — | — | unknown | 0.5 RPS unverified |
| bamboohr | documented-official | 429 + Retry-After; no numeric value | Unstated | request-rate (existence only) | 🟡 UNVERIFIED — limiter exists, threshold unknown; cannot confirm 0.5 RPS is under it |
| brassring | not-found | — | — | unknown | 0.5 RPS unverified; route not activatable |
| breezyhr | not-found | none published (public route) | n/a (public route) | n/a | None vs 0.5 rps. Even if the authenticated window applied, 0.5 rps = 30/60s < 100/60s |
| careerplug | documented-official | no numeric value | per-customer API use | request-rate (qualitative) | 0.5 RPS unverified numerically; AUP competitive-platform prohibition needs publication-review attention |
| careersitecloud | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| comeet | documented-official | not published (existence + per-IP scope official) | per-IP | request-rate (threshold unpublished) | **Unverifiable:** 0.5 rps cannot be checked against an unpublished per-IP threshold; the relevant domain is th… |
| csod | verified-official (host spacing) | ≥10 s spacing (0.1 RPS); Job Application API 100/min, 6,000/hr, 144,00… | per-host (robots); per-environment URI-level (API) | min-spacing; request-rate + daily quota … | ⚠️ 0.5 RPS EXCEEDS robots spacing; code encoding 0.1 RPS/10 s is correct and binding |
| dayforce | documented-official | REST: example 10 XRefCodes/s or 100/min (operation-specific, not a req… | per-client (tenant) | request-rate | 0.5 RPS unverified for public route; would exceed OData 50/hr if OData were (incorrectly) used |
| deel | documented-official | 5 requests/second | per-organization, shared across all tokens | request-rate | 0.5 RPS within API limit; public route unverified |
| dover | documented-official | — (numeric not retrieved) | unstated | request-rate (existence) | 0.5 RPS unverified |
| eightfoldai | documented-official | Overall 700 req/min (v2), 100 req/min (v1); 20 req/min per multi-recor… | Collective + per-endpoint; per-account scope not s… | request-rate (per-minute) | 🟠 CONDITIONAL — 20/min = 0.333 RPS < 0.5 RPS; 0.5 would exceed the per-endpoint threshold *if* it applied to p… |
| ejobboard | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| ejobsitesoftwarecom | documented-official | No vendor daily limit (imports); request-rate unpublished | Per installation (self-hosted; no vendor aggregate… | Daily-quota (explicitly none, vendor sid… | ✅ No vendor limit to exceed; ⚠ per-installation operator limits unknown — per-host robots/spacing still govern… |
| firststage | not-found | — | — | unknown | 0.5 RPS unverified |
| freshteam | documented-official | Trial 10/min; Growth/Pro MAX(50, subscribed employees)/min; Enterprise… | per-account, irrespective of IP | request-rate | ⚠️ 0.5 RPS (30/min) EXCEEDS Trial 10/min and Free nil on the API route; public route unverified |
| gemcom | documented-official | — (numeric not retrieved) | per-key usage plan (existence) | request-rate (existence) | 0.5 RPS unverified |
| gohire | not-found | — | — | unknown | 0.5 RPS unverified |
| greenhouse | not-found | none published | n/a | n/a | None vs 0.5 rps. Caution: Harvest docs warn unlisted vendors "may be subject to additional rate limits" (authe… |
| hibob | documented-official | Job Ads list + detail: 100/min each; WAF: >50 auth-failure responses/1… | per API user/endpoint; WAF per-IP | request-rate; burst/auth-failure blockin… | 100" |
| hirebridge | assumed | ≤1 poll/day (assumed) | per-tenant feed | polling-frequency (assumed) | 0.5 RPS pacing is the wrong control here; polling cap is assumed, not vendor-stated |
| hirehive | not-found | — | — | unknown | 🟡 UNVERIFIED — no official numeric limit found |
| hireology | not-found | — | — | unknown | 0.5 RPS unverified |
| hiringthing | not-found | — | — | unknown | 0.5 RPS unverified |
| icims | documented-official | 10,000 web-services requests/day (Allowable Daily Limit; 90-day rollin… | per integration account/subscriber | daily-quota | ⚠️ 0.5 RPS sustained = 43,200/day EXCEEDS 10,000/day on the web-services route; public route unverified |
| isolvedhire | not-found | — | — | unknown | 🟡 UNVERIFIED — no official numeric limit found |
| jazzhr | documented-official | API 240 calls/min; feed 1 generation/day/account | API scope unstated (per-key account implied by aut… | request-rate; polling-frequency | ⚠️ Code encoding 4.0 RPS equals the API ceiling exactly (no headroom, scope unstated) and must NOT govern the … |
| jboardio | documented-official | 100 requests/min | Per API client | Request-rate | ✅ No exceed vs documented API limit (30/min < 100/min); ⚠ public board-route limit unverified |
| jobboardcom | verified-official (vendor host only, bas… | Crawl-delay 0.2 s (vendor host) | Per host (vendor host); per-board unverified | Min-spacing (crawl-delay) | ✅ Rate-safe on vendor host (2 s spacing > 0.2 s crawl-delay); ⛔ activatability block (AI-bot disallowance) is … |
| jobboardfire | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| jobboardhq | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| jobboardio | not-found (numeric) | Unpublished | Per board account (API key) | — | ⚠ UNVERIFIED — no official numeric limit found |
| jobboardly | not-found (numeric) | Unpublished | Per board (bearer key) | — | ⚠ UNVERIFIED — no official numeric limit found |
| jobboardsoftwarecom | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| jobiqo | verified-official (one board only, basel… | Crawl-delay 10 s (one verified board) | Per board (per-board robots) | Min-spacing (crawl-delay) | ⛔ EXCEEDS — boards carrying Crawl-delay 10 allow at most 0.1 RPS per board host; the 0.5 RPS default (2 s spac… |
| jobkit | not-found | — | — | unknown | 🟡 UNVERIFIED — no official numeric limit found |
| jobmount | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| jobvite | documented-official | 500 calls/day | per-customer (key + secret, paid add-on) | daily-quota | ⚠️ 0.5 RPS sustained exhausts 500/day in ~17 min on the API route; code encoding 500/day matches official valu… |
| joincom | documented-official | 600 requests/60 s and 100 requests/10 s (both must fit) | per-token | request-rate + burst window | 0.5 RPS within API limits; public route unverified |
| kulaai | documented-official (conflicting) | Developer docs: 200/min/token sustained, burst 12,000 · Support KB: 1,… | per-token vs per-account (conflict) | request-rate + burst; hourly window quot… | ⚠️ Conservative binding value 1,000/hr/account (≈0.28 RPS avg): 0.5 RPS sustained (1,800/hr) EXCEEDS it; confl… |
| leverco | **verified-official** | Crawl-delay 1 s | per-host (api.lever.co; api.eu.lever.co) | min-spacing | None. 0.5 rps = 2s spacing satisfies the 1s floor. Gate 1B encoding (1.0 rps / 1s) matches the documented floo… |
| manatal | documented-official | 100 requests / 60 s | per authentication token (authenticated API); publ… | request-rate (fixed window) | None. 0.5 rps = 30/min < 100/min even if the limit applied to the public route. Baseline scope question resolv… |
| niceboard | verified-official (one board only, basel… | Crawl-delay 1 s (one verified board) | Per board (per-board robots) | Min-spacing (crawl-delay) | ✅ No exceed on the verified board (2 s spacing > 1 s crawl-delay); ⚠ per-board values vary — read each board's… |
| nodex | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| oraclerecruiting | not-found | — | — | unknown | 0.5 RPS unverified; third-party "fair-use ~60 req/s" claims are unverified leads only |
| pageup | documented-official | Daily limit, value unpublished | Unstated (per API client presumed, not stated) | Daily-quota | The daily rate limit has been exceeded." |
| paradox | documented-official | Unpublished | Per endpoint (wording) | Request-rate | ⚠ UNVERIFIED — no numeric value published (platform not activatable in any case) |
| paycom | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| paycor | documented-official | 1,000 calls/min | Per Application (authenticated) | Request-rate | ✅ No exceed vs documented API limit (30/min ≪ 1,000/min); public route not activatable regardless |
| paylocity | documented-official | 25 calls/s general; 3–20 calls/s by endpoint | Per Weblink API user | Request-rate (+ burst on some endpoints) | ✅ No exceed vs documented Weblink limits; ⚠ public-route limit unverified |
| personio | documented-official (polling-frequency s… | v1: 2000 req/min global; v2: 30 req/s default; Recruiting applications… | global ceiling (v1); per-company (recruiting endpo… | request-rate | Route-split caution: 20/60s per company (0.333/s) below 0.5 rps but governs authenticated recruiting endpoints… |
| phenompeople | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| pinpoint | not-found | none published | n/a | n/a | None vs 0.5 rps (no documented limit to exceed) |
| polymer | documented-official | 429 documented; no numeric value | Unstated | request-rate (existence only) | 🟡 UNVERIFIED (priority) — a limiter on the exact extraction route is confirmed to exist; threshold unknown, 0.… |
| recooty | documented-official | No published per-minute limit | Per API key (endpoints are key-gated, not plan-gat… | Request-rate (unpublished threshold) | ⚠ UNVERIFIED threshold — vendor states no published limit, but an unpublished 429 threshold exists; tight poll… |
| recruitee | documented-official | 1000 requests / minute (ATS API); none published (Careers Site API) | per API token (ATS); per company account (Careers … | request-rate | None vs 0.5 rps (≪1000/min). **Activatability deadline:** from 2027-02-10, Careers API calls without `X-Career… |
| rippling | documented-official | 600 req/10 s (token); 300 req/10 s (no token) | Per token + endpoint path; per endpoint path + IP … | request-rate (10 s window) | ✅ No exceed on documented numbers (0.5 RPS = 5/10 s ≪ 300/10 s); public-route limit itself unverified |
| rival | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found (platform not activatable in any case) |
| sapsuccessfactors | documented-official | 600 requests/min tenant-wide; 25/min ($metadata, $batch, upsert); 75/m… | Per tenant (tenant-wide); per endpoint for caps | Request-rate | ⛔ CONDITIONAL EXCEED — 0.5 RPS = 30/min exceeds the 25/min endpoint caps ($metadata/$batch/upsert) if sustaine… |
| smartjobboard | not-found (numeric) | Unpublished | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| smartrecruiters | documented-official (numeric + credentia… | 10 requests/second (most endpoints); 2 rps for `POST`/`DELETE /jobs/{i… | per API credential ("API user"); unauthenticated-c… | request-rate + concurrency | None vs 0.5 rps. Gate 1B's aggregate encoding (10 rps / conc 8 platform-wide) is **conservative** relative to … |
| talenetic | verified-official (one board only, basel… | Crawl-delay 10 s (one verified board) | Per board (per-board robots) | Min-spacing (crawl-delay) | ⛔ EXCEEDS — boards carrying Crawl-delay 10 allow at most 0.1 RPS per board host; the 0.5 RPS default (2 s spac… |
| talentreef | documented-official | 10 requests/s per IP; 10 requests/s per session/token | Per IP and per session/bearer token | Request-rate | ✅ No exceed vs documented limits (0.5 ≪ 10/s); platform not activatable in any case |
| taleo | documented-official | 25,000 calls/day; 20 concurrent; 200 records/call; 250,000 export reco… | Per JVM (concurrency); per tenant (daily) | Daily-quota + concurrency | ⛔ CONDITIONAL EXCEED — 0.5 RPS sustained = 43,200/day exceeds the 25,000/day web-service cap if the authentica… |
| teamtailor | documented-official | 50 requests/10 s (API); feed generation 3/day (partner feed) | Per API key (authenticated); per feed (generation … | Request-rate/burst (API); polling-freque… | ✅ No exceed vs API bucket (5 vs 50 per 10 s); ⚠ POLLING-FREQUENCY — partner feed polls above 3/day/feed exceed… |
| trakstar | documented-official | 100 requests per 5 minutes (= 20/min = 0.333 RPS) | Per IP address | request-rate (5-min window) | 🔴 EXCEEDS IF APPLICABLE — 0.5 RPS sustained = 150/5 min > 100/5 min per IP. Applicability to jsapi extraction … |
| trinet | documented-official | Unpublished | Unstated | Quota (type unstated) | ⚠ UNVERIFIED — quota right reserved, no numeric value published |
| ultipro | documented-official | Unpublished (1-minute quota window) | Per API client | Request-rate (quota window 1 min) | ⚠ UNVERIFIED — quota window documented, numeric value unpublished |
| werecruit | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| wileymadgex | not-found | — | — | — | ⚠ UNVERIFIED — no official numeric limit found |
| workable | documented-official | 10 requests / 10 s (account tokens); 50 / 10 s (OAuth/partner) | per client (account, OAuth application, or partner… | burst (fixed-window allowance) | None. Sustained 0.5 rps = 5 req/10s, inside even the 10/10s account window. Burst-window semantics noted: the … |
| workday | documented-official | Unpublished | Per tenant (throttling is tenant-scoped in third-p… | Request-rate (429 throttling) | ⚠ UNVERIFIED — throttling documented, no official numeric limit found |
| wpjobmanager | not-found | — | Per-site operator (each WordPress site) | unknown (per-site robots/WAF) | 🟡 UNVERIFIED per site — 0.5 RPS is our default, not a vendor quota; per-site robots/WAF decides |
| zohorecruit | documented-official | 5,000 credits/24 h (Free) up to 1,000,000 (Enterprise max); concurrenc… | Per organization/user/app (credit pool); per user/… | Daily-quota (rolling 24 h credits) + con… | ⛔ CONDITIONAL EXCEED — 0.5 RPS sustained = 43,200 calls/day exceeds Free (5,000) and low-licence credit pools … |

## Clarification requirements (summary)

Drafted per platform in group files for every not-found and every
documented-official platform whose public-route numeric value/scope is
unpublished (71 platforms; standard question set: numeric limit + unit,
scope, constraint types incl. burst/concurrency/daily/polling, public-route
applicability, aggregate across tenants/keys, robots/ToS position on
automated job-data collection, preferred channel). Priority order suggested:
(1) polymer, comeet, pageup, bamboohr (limiter confirmed, threshold unknown);
(2) trakstar jsapi applicability; (3) greenhouse/ashby/breezyhr/pinpoint
(implemented, unpublished); (4) shared-host platforms with no published
aggregate (rippling, adp public routes, applicantpro/isolvedhire shared
core — one combined requirement); (5) remaining not-found. No vendor was
contacted; sending requires separate approval (U-03 publication review).

## Method limitations (honest)

- Robots.txt fetched only where search returned an official URL; tenant-host
  robots for breezyhr/recruitee/manatal/pinpoint/comeet and CSOD tenant
  robots could not be re-fetched this run (values rest on baseline spec
  verification, labelled; per-tenant re-read required at onboarding).
- Four official pages not fully readable (TalentReef terms, UKG
  rate-limiting, SAP Help Portal/KBA, Phenom portal) — findings rest on
  official search excerpts, labelled; SAP numerics corroborated by a fully
  opened SAP-authored article. Dover/Gem API references returned no
  extractable text (existence documented, numerics not retrieved).
- Legal-terms pages beyond developer docs largely not checked: a quota
  stated only in ToS would be missed.
- Enforced-but-unpublished limits (Comeet threshold, Greenhouse
  "unlisted vendors" reservation) are undetectable by documentation
  research alone.
- Access date for all sources: 2026-12-08. Hosted behaviour: not measured.

## Skipped / not checked

- No vendor contact, no default changes, no extraction activation, no code
  changes (per assignment).
- Per-board robots values for boards beyond the baseline-tested boards
  (per-board read required at onboarding, not a vendor-level constant).
- Quota values for blocked/no-tenant platforms (careersitecloud, ejobboard,
  jobboardfire, artha, talentreef, wileymadgex): not-found with blocking
  reason recorded.
