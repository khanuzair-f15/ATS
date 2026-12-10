# D2 — Remaining Documented Public APIs: Implementation-Ready Preparation

**Assignment:** Track D D2 (JI-PROMPT-2026-12-08-07), research/preparation only.
**Sources:** `integration/evidence/platform-api-discovery-2026-12-07/`
(`platform_api_matrix.csv`, `specs/<key>.md`, `samples/<key>/`),
`remaining67-2026-12-08/waves-feasibility/WAVES_FEASIBILITY.md`,
-03 review §§2/8. Spec paths below are relative to the discovery root.
**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports — all available, read first.
No live requests were made; endpoint liveness today is **not measured** (discovery evidence is 2026-12-07).

## 0. Scope reconciliation — the honest headline

52 platforms are outstanding (78 fixed − 26 implemented). Wave 1b's 7 enterprise
APIs (CSOD, Oracle, Phenom, Taleo, Workday, Zoho, UltiPro) are D6/D1 scope and
excluded here. Of the 22 platforms the matrix classifies "Public API verified",
Wave 1a consumed 15 and Wave 1b takes 7 — **zero pure documented-API platforms
remain** (**pass**, re-counted from the matrix classification column against
WAVES_FEASIBILITY §2.1). D2's real scope is therefore the **API-adjacent JSON
surface** inside the remaining 45: spec-verified JSON feeds, embedded SSR JSON,
documented-but-gated JSON endpoints, and JSON-LD detail surfaces. This document
covers 26 platforms (24 Wave 3 + 2 JSON-feed boundary cases) and classifies
each honestly:

| Tier | Meaning | Platforms |
|---|---|---|
| **T1** Spec-verified public JSON route (feed or endpoint, no key) | JSON over HTTP, enumerable | Dover (feed, undocumented), Teamtailor (JSON Feed), GoHire `getJobId` (detail supplement) |
| **T2** Embedded SSR JSON | JSON payload inside HTML page | Paylocity (`window.pageData`), Deel (RSC flight), Dayforce (`__NEXT_DATA__`, gated), Exenzo (`__NUXT__` state) |
| **T3** JSON-LD detail + HTML/sitemap enumeration | Structured data per job page | Freshteam, Paycom, iCIMS, CareerPlug, FirstStage, Hireology, JBoard, Job Boardly, Jobiqo, JobBoardHQ, Nodex, Talenetic, Artha (LD unconfirmed) |
| **T4** Pure HTML (no JSON surface) | Label/value or prose parsing | Avature, PageUp, TriNet, JobMount |
| **Gated JSON** (documented, unusable without key/permission/robots) | Not a public route | SAP CSB JSON (robots per tenant), Recooty API (tenant key), JBoard/JobBoardly keyed APIs (owner key), PageUp Clinch feed (customer id), Paycom board XHR (session-tied) |

Boundary note: Teamtailor and Dover sit in Wave 2 (feeds) by method wave; they
are included here because their routes are JSON APIs in substance. If a feeds
assignment owns Wave 2 implementation, D2's entries for these two transfer
verbatim — no duplicate work. Wave 4's 12 blocked platforms are out of D2 scope
(no API surface to prepare; fail-closed registry entries only).

## 1. Shared preparation rules (apply to every platform below)

- **Acceptance:** -03 A1–A24 (D4 checklist + F SEC items). Per-connector
  obligations concentrate on enumeration proof, parse honesty, URL policy,
  fixtures, live evidence; engine invariants are already proven generically.
- **File ownership (all platforms):** workstream owns
  `src/jobindex/connectors/<key>.py`, `tests/connectors/test_<key>.py`,
  `tests/fixtures/<key>/`, and its evidence pack. Coordinator owns
  `registry.py`, `db/url_policies.py`, parametrized DB tests,
  `docs/platforms.md`, coverage migration, checkpoint/register. Zero edits to
  `db/ingestion.py`.
- **Live verification:** M10 bounds (≤3 tenants, ≤150 requests, 0.5 rps,
  robots snapshot first, stop on 429/challenge/auth, no tokens created).
- **DEP-C-16:** 10-field v1 declaration mandatory per spec (drafts in §3).
  `permission_basis` cites M23 class + F acknowledgement state; with M23
  currently permitting 0 classes, every draft below states
  `restricted_no_retain` pending F acknowledgement unless the spec evidence
  shows a public-route basis — derivation flips only on F re-acknowledgement.
- **Drift:** undocumented JSON surfaces (Dover feed, GoHire getJobId, RSC/
  `__NEXT_DATA__`/`pageData` shapes) require A15 schema-drift contract tests.
- **Wrong-key ≠ empty board** must be proven per tenant-keyed platform
  (SmartRecruiters trap family).

## 2. Per-platform spec refresh

Format: route (verbatim from spec) · oracle · caps · auth · robots · drift ·
tenant basis · readiness. "Amendment" = deviation from the 2026-12-07 spec
that implementation must re-prove with probe evidence before code lands.

### T1 — Spec-verified public JSON routes

**Dover** (`specs/dover.md`) — **partial** (large-board behaviour not measured)
- Route: `GET https://jobs.dover.com/feed/v1/boards/{slug}/jobs`, no auth,
  whole board in one JSON response (VERIFIED slug `dover`, 5 jobs, full
  `content` inline). Documented API is Bearer+Premium — not used. SPA `/api/`
  calls robots-disallowed — excluded.
- Oracle: FULL iff feed id set == `jobs_sitemap` id set for slug; two-run
  agreement on mismatch (sitemap lag). Caps: feed pagination unobserved —
  amendment: prove large-board behaviour or keep sitemap cross-check mandatory.
- Drift: feed undocumented → A15 contract test mandatory. Salary NOT FOUND in
  feed (content only) — salary stays null.
- Tenant basis: slug `dover` verified; discovery via platform sitemaps
  (`/feed/careers_sitemap`, `/feed/jobs_sitemap`) VERIFIED.
- Readiness: high. Wave 2 (feeds) with T1 priority.

**Teamtailor** (`specs/teamtailor.md`) — **pass** (basis)
- Route: `GET https://{host}/jobs.json` JSON Feed 1.1, follow `next_url` to
  exhaustion (VERIFIED `career.teamtailor.com`, 17 items, full `content_html`
  + `_jobposting`). Official JSON:API token-gated — not used.
- Oracle: FULL when `next_url` chain completes; PARTIAL on HTML fallback.
  Feed can be disabled per tenant → per-tenant feed-enabled flag + HTML
  fallback required (amendment: fallback enumeration proof undefined in spec —
  define at implementation, PARTIAL ceiling).
- Drift: documented feed format, low drift; `_jobposting` shape contract test.
- Tenant basis: `career.teamtailor.com` verified. Readiness: high. Wave 2.

**GoHire** (`specs/gohire.md`) — **partial** (tenant pattern inferred)
- Route: sitemap.txt enumeration + JSON-LD detail (primary); supplement
  `POST https://api.gohire.io/getJobId` form `jobId` → JSON (VERIFIED 200,
  structured salary/type/dates). No listing JSON API (POST-form paging exists;
  sitemap preferred).
- Oracle: FULL iff sitemap set fully accounted (fetched or hash-confirmed);
  fallback walk → two-identical-enumerations rule.
- Drift: getJobId undocumented widget endpoint → A15 contract test; JSON-LD is
  the stable primary. Tenant host pattern INFERRED (only GoHire's own board
  probed) — amendment: verify a second tenant host before LV claim.
- Readiness: medium-high. Wave 3, early (T1 supplement + T3 engine).

### T2 — Embedded SSR JSON

**Paylocity** (`specs/paylocity.md`) — **pass** (basis; PARTIAL ceiling)
- Route: `GET https://recruiting.paylocity.com/recruiting/jobs/All/{guid}`;
  parse `window.pageData` via `raw_decode` at assignment offset (VERIFIED,
  Jobs[120] sample, structured location/PublishedDate/JobId). Detail JSON-LD
  carries description + baseSalary (1+N).
- Oracle: PARTIAL permanently (no total oracle in pageData). Amendment:
  check pageData for a count field on ≥2 tenants before accepting PARTIAL.
- Tenant basis: GUID `270fd127-…` verified; GUID discovery is the cost (no
  directory; resolve via Details back-link, INFERRED).
- Drift: pageData key contract test; `IndeedRemoteType` mapping unpinned —
  pin with fixtures, never infer remote from negative flags.
- Readiness: high within PARTIAL ceiling. Wave 3, first T2.

**Deel** (`specs/deel.md`) — **partial** (parser brittleness)
- Route: `GET https://jobs.deel.com/{slug}` RSC flight payload
  (`self.__next_f`), sitemap count oracle (VERIFIED klarna board, 713 KB,
  `currentCompensation` present, descriptions inline — no detail pass).
  Robots disallows `/api/` — excluded route.
- Oracle: FULL iff parsed unique UUIDs == sitemap job-details count.
- Drift: RSC parsing brittle (byte-length rows, mid-escape splits) → A15
  contract test + parser robustness fixtures mandatory. Salary period absent
  — period stays null. Unknown tenant returns 200 shell — validate by parsed
  count + sitemap, never status.
- Readiness: medium-high. Wave 3 T2, after Paylocity.

**Dayforce** (`specs/dayforce.md`) — **blocked** (implementation gate)
- Route: SSR `GET https://jobs.dayforcehcm.com/{namespace}/{board}` with
  `__NEXT_DATA__` (VERIFIED 200, 529 KB, diversified/CANDIDATEPORTAL).
  Internal search API is Cloudflare+CSRF session-gated — excluded, no
  circumvention.
- Oracle: NOT until gate passes: parse `__NEXT_DATA__` on a fresh fixture;
  total present → equality; absent → sitemap/search-index enumeration at
  PARTIAL. No closures until an oracle passes on ≥2 tenants.
- Amendment: board-code ambiguity (empty legacy CANDIDATEPORTAL beside real
  board) — tenant validation must prove the board is the live one.
- Readiness: gated. Wave 3, probe-first slice; DOCUMENTED ceiling until gate.

**Exenzo / jobboardsoftware.com** (`specs/jobboardsoftwarecom.md`) — **partial**
- Route: Nuxt SSR listing `GET https://{board}/{locale}/…-jobs` + JSON-LD
  detail (VERIFIED greenjobs.nl). Cards link via `<nuxt-link to>` (no href) —
  extract `to` attributes or `__NUXT__` state slugs.
- Oracle: PARTIAL (pagination exhaustion + page-1 drift check; no sitemap —
  `/sitemap.xml` 404 VERIFIED; no total). FULL only with 2-empty-page
  termination + clean drift check + ≥99% detail success.
- Drift: Nuxt state shape contract test. Indeed feed documented but path
  unverified — amendment: verify per board before any feed claim.
- Readiness: medium. Wave 3 T3/T2 boundary (JSON-LD engine + Nuxt extraction).

### Gated JSON — documented but not a public route

**SAP SuccessFactors** (`specs/sapsuccessfactors.md`) — **partial** (per-tenant route)
- Routes: (A) CSB JSON `POST {origin}/services/recruiting/v1/jobs`
  `{locale,pageNumber,…}` → `{totalJobs,…}` 10/page — DOCUMENTED, robots-
  disallowed on tested tenant (3/3 sampled Swiss tenants disallow
  `/services/`); (B) RMK tile HTML `tile-search-results/?startrow=N` +
  microdata detail (VERIFIED uoguelph).
- Oracle: FULL iff CSB all-locales complete (collected ≥ totalJobs per locale,
  deduped) or RMK collected == stated total; no stated total → INDETERMINATE,
  no closure. Per-tenant robots route selection mandatory and recorded at
  onboarding; neither route allowed → tenant BLOCKED.
- Drift: CSB is a POST read — WS-F POST-path review applies (read-only
  semantics verification before retries). Locale set discovery from `/search/`
  switcher; missing locales silently miss jobs — locale completeness is part
  of the proof.
- Readiness: medium (route variance). Wave 3; CSB tenants are T1-grade where
  robots permits, RMK tenants T3.

**Recooty** (`specs/recooty.md`) — **partial** (host fragility)
- Route: sitemap + tenant HTML (VERIFIED listing + platform sitemap). JSON API
  `GET {base}/api/v1/jobs/<API_KEY>` is DOCUMENTED but needs the tenant's key
  — a tenant credential JobIndex does not hold; not used.
- Oracle: FULL only on two-pass sitemap+listing agreement + all details OK.
  Detail fetches timed out in verification (host fragility) — deadline/
  deferral behaviour is the acceptance risk.
- Readiness: medium-low. Wave 3 T3.

**Paycom** (`specs/paycom.md`) — **blocked** (probe gate)
- Route: career HTML shell verified; board search JSON session-tied (plain
  HTTP rejected) — excluded. Detail JSON-LD marker VERIFIED, field-level
  fixture not captured. Robots disallows board path; sitemap/API paths
  robots-allowed.
- Gate: bounded probe of `/v4/ats/sitemap.php?clientkey=…` and/or
  `/api/ats/job-postings/` (robots-allowed only, U-D3 probe scope) proving
  enumerated == parsed before any closure eligibility. Tenant key =
  32-char hex clientkey from employer's link.
- Readiness: gated. Wave 3 probe-first; DOCUMENTED ceiling until probe.

### T3 — JSON-LD detail + HTML/sitemap enumeration (shared engine)

Shared engine: enumerate job URLs (sitemap and/or listing walk), fetch every
detail, parse JobPosting JSON-LD, FULL only on 100% detail success + set
equality. Build once; per-platform variance is enumeration + URL policy.

**iCIMS** (`specs/icims.md`) — **pass** (basis)
- Route: `GET careers-{slug}.icims.com/jobs/search?ss=1&pr={page}&in_iframe=1`
  (`in_iframe=1` mandatory) + detail JSON-LD + `/sitemap.xml` cross-check.
  Oracle: FULL iff pages fetched == totalPages AND sitemap_ids ⊆ collected
  (missing fetched directly; unexplained missing → INCOMPLETE).
- Risks: slug not derivable (manual discovery), markup drift (contract test),
  detail CDN gating on some tenants, requisition id only on cards (merge
  card+detail). Salary period: infer hourly only if unitText present.
- Readiness: high (strongest T3 proof). Wave 3 first T3.

**Freshteam** (`specs/freshteam.md`) — **pass** (basis; PARTIAL ceiling)
- Route: `GET {company}.freshteam.com/jobs` link enumeration (46 links
  VERIFIED, no pagination observed) + per-job JSON-LD. Oracle: PARTIAL (no
  total); closures need a second confirming fetch.
- Risks: JSON-LD city/state swap (INFERRED) — defensive normalization tests;
  entity-encoded descriptions (unescape); salary NOT FOUND (stays null).
- Readiness: high within PARTIAL. Wave 3.

**CareerPlug** (`specs/careerplug.md`) — **pass** (basis; PARTIAL ceiling)
- Route: `GET {tenant}-careers.careerplug.com/jobs?page=N` (~30/page) +
  detail JSON-LD via `/jobs/{id}` 302. `/jobs.js` feed robots-disallowed —
  excluded. Oracle: procedural (empty-page termination + page-1 confirmation;
  two-run rule for large boards). Detail: fetch `/jobs/{id}` only, never
  `/apps/` paths, never submit forms.
- Readiness: high within PARTIAL. Wave 3.

**FirstStage** (`specs/firststage.md`) — **pass** (basis)
- Route: `GET {tenant}.firststage.co/jobs` single-page + JSON-LD detail.
  Oracle: FULL iff unique links == "N jobs open" count (VERIFIED both probed
  tenants; N=0 valid empty). Large-board pagination unobserved — count check
  is the guard; mismatch → INCOMPLETE + pagination probe (amendment).
- Risks: employment/remote only from visible chips (INFERRED provenance;
  null if chips vanish). No robots.txt (404) — honest UA + low rate still.
- Readiness: high. Wave 3.

**Hireology** (`specs/hireology.md`) — **pass** (basis)
- Route: `GET careers.hireology.com/{board}?page=N` walk + JSON-LD detail +
  platform sitemap index cross-check. Oracle: FULL iff walk set == sitemap
  detail-URL set (two-run rule on mismatch; parent boards compare union of
  child orgs). Dedupe parent/child by URL jobId (JSON-LD UUID is secondary).
- Readiness: high. Wave 3.

**JBoard** (`specs/jboardio.md`) — **pass** (basis)
- Route: sitemap index → `sitemap-jobs-{n}.xml` until 404/empty + JSON-LD
  detail. RSS only where robots allows (employny disallows `/rss/`). Keyed
  API (Bearer+X-Team-ID, 100 req/min) is board-owner only — not used.
  Oracle: FULL iff all jobs sitemaps consumed + 100% detail success.
  Apply-URL: external CTA href, never LD.url. Crawl-delay per board (1s).
- Readiness: high. Wave 3 board engine.

**Job Boardly** (`specs/jobboardly.md`) — **pass** (basis)
- Route: sitemap → `/jobs/{slug}-{8hex}` + JSON-LD detail. Keyed API
  (`api.{host}/v1/jobs`, meta totals) owner-only — public route default.
  Oracle: FULL iff sitemap (all children) + 100% detail success; LD missing →
  HTML fallback per job, both fail → partial. Never LD.url as apply_url.
- Readiness: high. Wave 3 board engine.

**Jobiqo** (`specs/jobiqo.md`) — **pass** (basis)
- Route: sitemap + `/jobs` pager walk + JSON-LD detail. Partner XML export is
  board-agreement-gated — not used. Oracle: FULL iff pager terminated cleanly
  AND sitemap OK AND 100% detail success; set disagreement → partial.
  `employmentType` OTHER → null + raw kept. Crawl-delay hard floor per board
  (nursingtimesjobs 10s).
- Readiness: high. Wave 3 board engine.

**Nodex** (`specs/nodex.md`) — **pass** (basis)
- Route: sitemap enumeration + clean `/search` total cross-check + JSON-LD
  detail (query pagination robots-disallowed — clean paths only). Per-tenant
  `/api/v1` is customer-side, auth unverified — not used. Oracle: FULL iff
  sitemap set == collected AND search total matches. External_id = URL id
  (identifier.value differs — secondary ref).
- Readiness: high. Wave 3 board engine.

**Talenetic** (`specs/talenetic.md`) — **partial** (attribution inferred)
- Route: `GET {board}/jobs?page=N` + sitemap set equality + JSON-LD detail
  (VERIFIED nurses.co.uk). Oracle: FULL iff pagination exhausted AND sitemap
  set == collected. Risks: sample-board platform attribution INFERRED
  (6sense) — amendment: confirm on a second tenant; Crawl-delay 10 wins over
  0.5 rps; external-partner apply redirects captured when present.
- Readiness: medium-high. Wave 3 board engine.

**Artha** (`specs/artha.md`) — **blocked** (detail 403)
- Route: sitemap shards `/jd/{n}/sitemap.xml` enumeration (VERIFIED 312 locs)
  + detail `/job-detail/{slug}-{id}`. Detail route returns 403 to honest UA
  (bot protection); browser fetch rendered content but JobPosting JSON-LD not
  confirmed. Oracle: FULL only if shards exhausted AND detail success ≥99%;
  persistent 403 → PARTIAL, closures not eligible.
- Unblock: compliant fetch arrangement for detail pages (no UA spoofing).
  Until then: enumeration-only, no content claim. Wave 3, gated.

**JobBoardHQ** (`specs/jobboardhq.md`) — **partial** (closures forbidden)
- Route: `/search` HTML (500 cap VERIFIED) + JSON-LD detail. Oracle: NOT
  provable via search; employer-enumeration proof unverified → PARTIAL
  permanently on current evidence, closures disabled. Ship extraction-only
  with honest labelling, or defer until an employer-directory proof exists.
- Readiness: low (extraction only). Wave 3 last / Wave 4-adjacent.

### T4 — Pure HTML (no JSON surface; included for honest classification)

**Avature** (`specs/avature.md`) — **partial**. Offset walk
`SearchJobs?jobOffset={n}` + label/value detail (JSON-LD only on some
tenants). Oracle: FULL on clean terminal walk with displayed total matched,
else two identical enumerations. Theme variance (labels/page size/totals)
is the risk; deep-offset 406 → INCOMPLETE. posted_at/salary usually NOT
FOUND (first-seen labelling). Wave 3 late.

**PageUp** (`specs/pageup.md`) — **partial**. Instance HTML
`/{instance}/cw/{lang}/listing/` + detail HTML (no JSON-LD on verified
detail). Clinch feed needs customer-generated company_id — not public.
Oracle: PARTIAL-provisional (two consistent passes; Clinch FULL when a
tenant provides it). Wave 3 late.

**TriNet** (`specs/trinet.md`) — **partial**. `app.trinethire.com/companies/{id}-{slug}/jobs`
HTML; no JSON-LD, no structured fields (prose only). Oracle: provisional
FULL only after per-tenant-size pagination validation + two-pass stability.
Description-only fields must stay null-structured (no prose mining into
salary/remote). Wave 3 late.

**JobMount** (`specs/jobmount.md`) — **partial**. SSR listing/category HTML
+ HTML detail (JSON-LD count 0 VERIFIED); displayed totals ("Jobs: 1-10 of
N") + sitemap set equality. Oracle: FULL iff sitemap career set == collected
AND listing totals reached. Template-sensitive; salary free-text only
(parse explicit ranges with currency+period, else null). Wave 3 board
engine variant (HTML detail parser instead of LD).

## 3. DEP-C-16 v1 declaration drafts (10 fields)

Field values are drafts from spec evidence (**partial** — final values are
pinned at implementation against fixtures; `permission_basis` flips only on
F re-acknowledgement). Common values unless stated: `rate_domain` =
source+host+platform domains at 0.5 rps initial default (B Gate 1B);
`description_stability` = content-hash of normalized description, re-fetch on
hash change or listing-hash change; `extraction_state_mapping` = detail
success → enriched; detail 404 on listed id → transient (keep open, retry);
detail absent by platform design → permanent (reason: no_public_description);
listing-only snippet → needs_detail.

| Platform | description_availability | description_format | detail_fetch_route | detail_budget_class | description_languages | coverage_claim_basis |
|---|---|---|---|---|---|---|
| Dover | listing-inline (full `content`) | HTML | none (feed inline) | zero | en (observed) | feed==sitemap set equality |
| Teamtailor | listing-inline (`content_html`) | HTML | none (feed inline) | zero | per-tenant (en observed) | next_url exhaustion |
| GoHire | detail-required (JSON-LD; getJobId supplement) | HTML | GET detail / POST getJobId | standard 20/run | en (observed) | sitemap set accounting |
| Paylocity | detail-required (snippet in list) | HTML (JSON-LD) | GET Details/{id} | standard | en (observed) | PARTIAL — no oracle; two-run confirmation |
| Deel | listing-inline (RSC payload) | HTML | none | zero | per-tenant | sitemap count equality |
| Dayforce | detail-required (SSR detail) | HTML | GET /jobs/{id} | standard | per-tenant | gated — oracle unproven |
| Exenzo | detail-required (JSON-LD) | HTML | GET /{locale}/job/{slug} | standard | per-locale (en/nl observed) | exhaustion + drift check |
| SAP SF | detail-required (microdata) | HTML | GET /job/… | standard | per-locale (tenant locale set) | CSB totals or RMK stated total |
| Recooty | detail-required | HTML | GET job page | standard | en (observed) | two-pass sitemap+listing |
| Paycom | detail-required (JSON-LD, inferred fields) | HTML | GET /portal/{key}/jobs/{id} | standard | en (observed) | gated — enumeration unproven |
| iCIMS | detail-required (JSON-LD) | HTML | GET /jobs/{id}/…/job?in_iframe=1 | standard | per-tenant | page-walk + sitemap subset |
| Freshteam | detail-required (JSON-LD) | HTML (entity-encoded) | GET /jobs/{id}/{slug} | standard | en (observed) | PARTIAL — link enumeration + confirm |
| CareerPlug | detail-required (JSON-LD) | HTML | GET /jobs/{id} (302) | standard | en (observed) | procedural walk + confirm |
| FirstStage | detail-required (JSON-LD) | HTML | GET /jobs/{id}/view | standard | en (observed) | link count == stated count |
| Hireology | detail-required (JSON-LD) | HTML | GET /{org}/{id}/description | standard | en (observed) | walk set == sitemap set |
| JBoard | detail-required (JSON-LD) | HTML | GET /jobs/{id}-{slug} | standard | per-board | sitemap exhaustion + 100% detail |
| Job Boardly | detail-required (JSON-LD) | HTML | GET sitemap job URL | standard | per-board | sitemap + 100% detail |
| Jobiqo | detail-required (JSON-LD) | HTML | GET /job/{slug} | standard | per-board | pager + sitemap + 100% detail |
| Nodex | detail-required (JSON-LD) | HTML | GET /job/{slug}/{id} | standard | en-GB (observed) | sitemap set + search total |
| Talenetic | detail-required (JSON-LD) | HTML | GET /job/{slug}-{id} | standard (10s crawl-delay) | en-GB (observed) | pagination + sitemap equality |
| Artha | detail-required (HTML; LD unconfirmed) | HTML/text | GET /job-detail/… (403-blocked) | standard | en + INR salary text | shard exhaustion; detail ≥99% for FULL |
| JobBoardHQ | detail-required (JSON-LD) | HTML | GET /job/{code}/… | standard | en (observed) | NOT provable — PARTIAL only |
| Avature | detail-required (label/value; LD tenant-dependent) | HTML | GET JobDetail | standard | per-tenant | terminal walk + total/two-pass |
| PageUp | detail-required (HTML body) | HTML | GET /{instance}/cw/{lang}/job/… | standard | per-locale | two-pass provisional |
| TriNet | detail-required (HTML body) | HTML | GET job page | standard | en (observed) | provisional per-tenant-size |
| JobMount | detail-required (HTML body) | HTML | GET /career/{id}/{slug} | standard | en (observed) | sitemap set + listing totals |

`permission_basis` (all rows): M23 class pending F acknowledgement —
public-route extraction prepared, derivation/retention flips only on F
re-acknowledgement; robots-disallowed routes named per platform in §2 are
excluded regardless. `description_stability` basis per row: content hash
(above); sitemap `lastmod` where present (iCIMS, Hireology, JBoard,
Job Boardly, Jobiqo, Nodex) is a change signal, never the hash substitute.

Detail-budget consequence (**estimated**): 24 of 26 platforms are
detail-required, so skill-extraction convergence is ⌈N/20⌉ runs minimum per
tenant under the shared 20/run budget; only Dover, Teamtailor and Deel are
listing-inline (zero detail spend). Wave planning must not promise
same-run enrichment for detail-required platforms.

## 4. Readiness ranking and wave placement

Ranking criteria (in order): verified route > proof strength > complexity >
shared-infra reuse > description compatibility.

| Rank | Platform | Tier | Oracle | Placement |
|---|---|---|---|---|
| 1 | Dover | T1 | FULL (set equality) | Wave 2, first |
| 2 | Teamtailor | T1 | FULL (chain) | Wave 2 |
| 3 | iCIMS | T3 | FULL-conditional (strongest T3 proof) | Wave 3, first T3 |
| 4 | Paylocity | T2 | PARTIAL (permanent) | Wave 3, first T2 |
| 5 | Deel | T2 | FULL-conditional | Wave 3 T2 |
| 6 | GoHire | T1/T3 | FULL-conditional | Wave 3 (after 2nd-tenant verify) |
| 7 | FirstStage | T3 | FULL (count) | Wave 3 |
| 8 | Hireology | T3 | FULL-conditional | Wave 3 |
| 9 | JBoard / Job Boardly / Jobiqo / Nodex | T3 boards | FULL-conditional | Wave 3 board engine (one build) |
| 10 | SAP SuccessFactors | gated/T3 | FULL-conditional per route | Wave 3 (per-tenant route) |
| 11 | Freshteam / CareerPlug | T3 | PARTIAL | Wave 3 |
| 12 | Talenetic / Exenzo | T3/T2 | FULL-conditional / PARTIAL | Wave 3 boards |
| 13 | JobMount | T4 | FULL-conditional | Wave 3 board variant |
| 14 | Avature / PageUp / TriNet | T4 | PARTIAL-provisional | Wave 3 late |
| 15 | Recooty | T3 | FULL-conditional (fragile host) | Wave 3 late |
| 16 | Dayforce / Paycom | T2/T3 gated | NOT until probe | Wave 3 probe-first slice |
| 17 | Artha | T3 blocked | FULL-conditional, detail 403 | Wave 3 gated (arrangement) |
| 18 | JobBoardHQ | T3 | NOT (closures forbidden) | Wave 3 last, extraction-only |

Recommendation (**partial** — placement is a proposal for the wave prompt,
not an approval): keep method waves. Wave 2 takes Dover + Teamtailor with
the feed template. Wave 3 sequences: (a) probe-first slice (Dayforce
`__NEXT_DATA__` parse, Paycom robots-allowed probe) so gated platforms
resolve early; (b) T2 embedded-JSON (Paylocity → Deel); (c) T3 engine build
(iCIMS first as proof, then Freshteam/CareerPlug/FirstStage/Hireology/
GoHire/SAP); (d) board engine (JBoard/JobBoardly/Jobiqo/Nodex/Talenetic/
Exenzo/JobMount); (e) T4 pure HTML (Avature/PageUp/TriNet/Recooty);
(f) Artha + JobBoardHQ last with honest ceilings. One coverage migration
per wave, centrally allocated (M9); S4 not dispatched without approval.

## 5. Spec amendments requiring probe evidence (consolidated)

1. Dover: large-board feed behaviour (pagination/truncation signals).
2. Teamtailor: HTML-fallback enumeration proof for feed-disabled tenants.
3. GoHire: second-tenant host pattern.
4. Paylocity: pageData count-field check on ≥2 tenants; IndeedRemoteType pinning.
5. Dayforce: `__NEXT_DATA__` inner shape/count on ≥2 tenants; live-board validation.
6. Paycom: sitemap/API enumeration probe (robots-allowed paths only) + JSON-LD fixture.
7. SAP: per-tenant route (CSB robots state, locale set) recorded at onboarding.
8. FirstStage: large-board pagination behaviour.
9. Talenetic: platform attribution on a second tenant.
10. Exenzo: Indeed feed path per board (only if a feed claim is made).
11. Artha: compliant detail-fetch arrangement; JSON-LD presence confirmation.

## 6. Skipped / not checked, and risks

Skipped: no live requests (endpoint liveness **not measured** since
2026-12-07); Wave 2 pure feeds other than Dover/Teamtailor (HiringThing,
HireBridge, JazzHR, Jobvite, WeRecruit, Niceboard, SmartJobBoard — feeds
assignment territory; their FULL proofs partly reuse the T3 engine, noted in
WAVES_FEASIBILITY §2.2); Wave 4 blocked set (no API surface); field-level
mapping audit beyond spec field tables; tenant-count pricing (discovery cost
for GUID/slug/pagename-style keys is **not measured**).

Risks:
- Embedded-JSON shapes (RSC, `__NEXT_DATA__`, `pageData`, Nuxt state) are
  undocumented and drift-prone; A15 contract tests are load-bearing, and a
  shape change mid-wave re-opens that platform's gate.
- PARTIAL-oracle platforms (Paylocity, Freshteam, CareerPlug, Avature,
  PageUp, TriNet, Exenzo, JobBoardHQ-NOT) must never be reported as FULL;
  coverage counts carry the oracle split (M4).
- Robots variance is per-tenant (SAP routes, JBoard RSS, Jobiqo/Talenetic
  crawl-delays, Nodex query paths): route selection is an onboarding record,
  not a platform constant.
- Detail-required dominance (24/26) makes the 20/run budget the convergence
  bottleneck (**estimated** ⌈N/20⌉ runs); large tenants will enrich over
  multiple runs by design.
- Artha's detail 403 and Dayforce/Paycom gates mean Wave 3's honest ceiling
  is 21 LV + 2 DOCUMENTED + 1 pending arrangement, not 24 LV.
