# Robots-policy and Comeet-token decision briefs

**Track F, Workstream D · JI-PROMPT-2026-12-08-04 · 2026-12-08 IST**
Decision briefs only — no policy is adopted and no token is
requested by this document. All robots facts were verified
2026-12-07 by bounded read-only fetches with an honest UA
(`platform-api-discovery-2026-12-07/platforms/*.md`, samples under
`samples/<platform>/robots.txt`); they are dated facts — re-verify
at decision time. Hosted extraction remains disabled; nothing
here authorizes crawling any of these hosts.

Status words: pass / fail / partial / estimated / not measured /
blocked.

## 1. Zoho Recruit (`zohorecruit`)

**What robots.txt says [verified 2026-12-07]:** `Disallow: /` with
an Allow list including `/jobs`, `/jobs/*`,
`/recruit/downloadrssfeed`, `/recruit/sitemapfeed`. The public
JSON endpoint `/recruit/v2/public/Job_Openings` is **not** in the
Allow list — robots-disallowed for crawlers as written. The
endpoint itself is public and keyless [verified]; it is an
undocumented careers-portal XHR, not Zoho's documented OAuth API
(which serves an organization's own records only).

**Compliant-access options:**

| Option | Route | Completeness | Cost/risk |
|---|---|---|---|
| A. Robots-allowed HTML | `GET /jobs/{pagename}` (Allow-listed; postings embedded as escaped JSON in a hidden field [inferred third-party, not fetch-verified]) | Unproven — needs an implementation probe to establish enumeration + closure semantics | New HTML connector; field set varies by tenant layout |
| B. Robots-allowed feeds | `/recruit/downloadrssfeed`, `/recruit/sitemapfeed` [robots-verified; contents not fetch-verified] | Unproven — legacy routes, field richness unknown | Probe required; may lack detail fields |
| C. Documented approval | Ask Zoho / per-employer permission for the JSON path | Richest data if granted | Slow, per-vendor negotiation; unlikely to scale per tenant |
| D. JSON path as-is | `/recruit/v2/public/…` despite robots | Proven shape (discovery-verified) | Directly contradicts the host's robots signal; reputational/ToS exposure; **not recommended** |

**Recommendation:** Option A (probe the Allow-listed `/jobs/`
route) with B as a parallel probe; D only with documented
approval (C). Connector work belongs to Track D (remaining 67);
this brief records the policy choice Uzair must make before that
work starts. Per-source acceptance must not bypass the robots
signal (amendment 8): a tenant's silence is not permission.

## 2. UltiPro / UKG Pro Recruiting (`ultipro`)

**What robots.txt says [verified 2026-12-07]:** `Disallow: /`;
`Allow: */JobBoard/`; `Disallow: */JobBoardView` (plus Styles and
AnonymousSessionCheck). The board search endpoint
`POST /{companyCode}/JobBoard/{boardId}/JobBoardView/LoadSearchResults`
lives under `JobBoardView` — robots-disallowed as written, while
`JobBoard/OpportunityDetail` pages are Allowed. The POST is the
board's own public, keyless XHR [verified]; UKG's official APIs
are customer/partner-credentialed.

**Compliant-access options:**

| Option | Route | Completeness | Cost/risk |
|---|---|---|---|
| A. Allowed detail pages | Enumerate `JobBoard/OpportunityDetail` pages (Allowed) via sitemap/search-index discovery | Enumeration completeness unproven — no listing proof, closure semantics weak until a sitemap/enumeration probe passes | Discovery problem per tenant; legacy WebForms variant needs a separate HTML connector |
| B. Documented approval | UKG/employer permission for the search POST | Full search semantics if granted | Negotiation cost; per-tenant practicality low |
| C. Search POST as-is | `LoadSearchResults` despite robots | Proven shape (discovery-verified) | Contradicts robots; **not recommended** without B |

**Recommendation:** Option A probe first (enumeration proof is
the gating question — without it the connector can never be
closure-eligible); C only under B. Field caveats from discovery
(unreliable JobLocationType, ambiguous compensation period, no
company name in payload) ride into Track D's spec either way.

## 3. Paycom (`paycom`)

**What robots.txt says [verified 2026-12-07]:** `Disallow: /` with
Allow list including `/v4/ats/sitemap.php`,
`/v4/ats/web.php/portal/`, `/api/ats/job-postings/`,
`/api/ats/company-name`, `/api/ats/portal-settings`,
`/career-portal/sprawl.json`. The board path
`/v4/ats/web.php/jobs` is **not** Allow-listed. Board search JSON
is session-tied (plain HTTP rejected [inferred third-party]); the
Allow-listed sitemap/API paths were not fetch-verified in the
discovery budget.

**Compliant-access options:**

| Option | Route | Completeness | Cost/risk |
|---|---|---|---|
| A. Sitemap enumeration | `/v4/ats/sitemap.php` (Allow-listed) → portal detail pages | Unproven — sitemap contents not fetch-verified | Probe required; detail field capture (JSON-LD) not yet fixtured |
| B. Allow-listed API | `/api/ats/job-postings/` (Allow-listed by robots text) | Unproven — not fetched | Probe required; may need portal-settings context |
| C. Board XHR as-is | Session-tied search JSON | Session handling fragile | Robots-disallowed path + session coupling; **not recommended** |

**Recommendation:** probe A and B (both robots-allowed) before
any connector commitment; Paycom is the one platform of the four
where the compliant routes are also the technically plausible
ones. Enumeration proof gates closure eligibility as with
UltiPro.

## 4. SmartRecruiters API host (`smartrecruiters`)

**What robots.txt says [verified 2026-12-07]:** on
`api.smartrecruiters.com`: `User-agent: LinkedInBot / Allow:
/v1/companies/`; `User-agent: * / Disallow: /`. Simultaneously,
SmartRecruiters' own developer documentation publishes the
Posting API (`GET /v1/companies/{id}/postings`, no auth for
public postings [verified]) as the public way to list a company's
published postings for career-site building. The Phase H
connector is implemented against that documented API
(`totalFound` reconciliation, live-verified 2026-12-07) and
hosted use is gated on this decision.

This is the genuinely hard case: a crawler directive on an API
host vs a documented public API intended for third-party
integration. JobIndex's use would be API integration at polite
rates with an honest UA — not HTML crawling — but the robots
signal is a real policy input and must be accepted knowingly,
not by default.

**Policy options:**

| Option | Posture | Consequence |
|---|---|---|
| A. Documented-API acceptance | Record an explicit policy: documented public Posting API use at polite rates (0.5 rps default, honest UA, 429/backoff honored) is accepted despite the API-host robots disallow, on the basis that the vendor publishes the API for this purpose; revisit if SmartRecruiters' terms change | Connector activates with the other S7 platforms; decision is auditable and reversible (kill-switch measured, KILL_SWITCH_VERIFICATION.md) |
| B. Robots-strict | Treat `Disallow: /` as binding for all automated access; SmartRecruiters stays disabled | Loses a live-verified platform; no compliant alternative route exists (Customer API is employer-scoped) |
| C. Ask first | Seek SmartRecruiters' written clarification/permission before activation | Cleanest paper trail; timeline unknown [not measured]; platform idle meanwhile |

**Recommendation:** A with C in parallel — adopt the
documented-API acceptance as a recorded policy decision (it is
the vendor's published integration surface, and our access
pattern matches its documented purpose), and send the
clarification request so the record can be upgraded to explicit
permission. If Uzair prefers robots-strict uniformity across all
four platforms, B is coherent but should be chosen knowing it
idles a verified connector. Per-source acceptance under A must
still verify the company identifier at onboarding (wrong
identifier returns 200-empty — closure-guard mitigated, Phase H
report) and must not exceed authorized rates (amendment 8).

## 5. Cross-platform policy shape (decision for Uzair)

The four cases split into two classes:

- **Robots-allowed compliant route exists** (Zoho, UltiPro,
  Paycom): policy = use the allowed route, probe enumeration
  proof, never the disallowed path without documented approval.
  No per-source exception process.
- **Documented public API vs API-host robots** (SmartRecruiters):
  policy = explicit recorded acceptance (option A) or strict
  exclusion (B). This is the only class where a judgment call
  exists; record it as a named decision with date and basis.

Either way: honest identifiable UA (real contact — G-16 still
outstanding, settings default is `example.invalid`), per-source
rate budgets honored across all workers (Track B limiter gate),
and `source.robots_note`/`tos_note` populated per source at
onboarding so the decision travels with the data.

## 6. Comeet publisher-token brief

**What is needed [documented + verified 2026-12-07]:** Comeet's
Careers API requires a **per-company publisher token** on every
request (`GET https://www.comeet.co/careers-api/2.0/company/{company_uid}/positions?token=…&details=true`).
Unauthenticated probe returned HTTP 400 `"Token is missing"`
[verified]. There is no unauthenticated extraction route; the
connector is implemented against doc-derived fixtures and is
live-BLOCKED without a token.

**From whom:** each employer separately. The token + company UID
(`XX.XXX`) are copied by the company's Owner/Admin/IT-Admin from
its Careers Website settings. The UID is discoverable from public
job links; the token is not public and cannot be derived. There
is no vendor-wide token JobIndex can apply for — acquisition is
per-employer outreach (the employer pastes its token into
JobIndex's secret path, ADR 0005 pattern: resolved by source id,
never in tenant config, never logged; the API's own
`position_url` embeds the token and must be redacted before
persistence).

**Cost/terms unknowns [not measured]:** whether employers will
share tokens with a third-party aggregator at scale; any Comeet
terms restricting token sharing or aggregation; rate limits
(IP throttling documented, no numbers published). Comeet
publishes a sandbox company (UID `E5.007`) with a public mock
token for developer implementation — usable for fixture-shape
verification only; it proves nothing about real-company access
and was not called in discovery.

**Fail-closed behavior until then [measured design]:** Comeet
sources remain inactive — not "empty". Without a token there is
no extraction and no closure tracking; the connector must never
treat token absence as a legitimately empty board. Hosted-page
HTML scraping is recorded as a known-but-rejected alternative
(bypasses the vendor's token gate in spirit; completeness
unprovable, never closure-eligible) — revisit only under an
explicit policy decision.

**Decision needed:** (1) authorize per-employer token outreach
as part of tenant acquisition (token request becomes part of
source onboarding for Comeet tenants), or (2) deprioritize
Comeet until an employer volunteers a token. Either way, token
creation/handling follows the standing credential rules
(operator-entered, secret path only, rotation on exposure).

Skipped/not checked: live robots re-fetch (facts dated
2026-12-07, re-verify at decision); Zoho/UltiPro/Paycom
compliant-route probes (Track D implementation work); Comeet
sandbox call (proves shape only). Risk: treating the
SmartRecruiters documented-API basis as settled law — it is a
recorded policy judgment, reversible via the measured
kill-switch if the vendor's posture changes.
