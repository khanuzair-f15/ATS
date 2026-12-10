# D4 — Wave 3 HTML/JSON-LD ATS Preparation (JI-PROMPT-2026-12-08-07)

Research/preparation only: no code, no live requests, no pushes. Scope: 15
HTML/JSON-LD ATS platforms (board-engine platforms owned by D5 excluded):
Dayforce, Deel, Freshteam, Paycom, Paylocity, iCIMS, SAP SuccessFactors,
Avature, CareerPlug, FirstStage, GoHire, Hireology, PageUp, Recooty, TriNet.

Sources: `platform-api-discovery-2026-12-07/` (matrix + `specs/<key>.md` +
`samples/<key>/`), `remaining67-2026-12-08/waves-feasibility/WAVES_FEASIBILITY.md`
§§2.2/3.4/4, review M4/M5 (binding), connector contract
`src/jobindex/connectors/base.py`, shared parsing bounds
`src/jobindex/connectors/parsing.py` + `context.py` (A21/A22, preserved
unverified at remote `516512f1…`). Skills @ponytail, @karpathy-guidelines,
@evidence_labelled_engineering_reports — all available and read.

## Verdict summary

| Question | Verdict |
|---|---|
| One shared engine can serve all 15 | **partial** — one enumeration+proof core with 4 enumeration adapters (sitemap, page/offset walk, embedded-payload, single-page link set) and 3 detail parsers (JSON-LD, microdata/label-value HTML, embedded-JSON); per-platform code shrinks to route config + field mapping |
| FULL closure-eligible on current evidence | **partial** — 6 platforms FULL-conditional (Deel, iCIMS, SAP SF, FirstStage, GoHire, Hireology); 7 PARTIAL-capped (Freshteam, Paylocity, Avature, CareerPlug, PageUp, Recooty, TriNet); 2 NOT until probes (Dayforce, Paycom) |
| Robots-clean routes exist | **pass** for 13/15 as designed (excluded routes named per platform); **blocked** for Paycom board path (sitemap probe is the unblock) and SAP CSB JSON where disallowed (RMK route instead) |
| Live-verified ceiling | **estimated** 13/15 (all except Dayforce + Paycom DOCUMENTED until their probes pass) |
| Engine-first slice | **pass** as a proposal: GoHire + Hireology + Freshteam prove sitemap/walk/JSON-LD proofs before the 12 remaining platforms parameterise them |

Single next action: approve the Wave 3 prompt with the §6 sequencing
(engine slice first, Paycom probe + Dayforce fixture gate last); no platform
here needs an external decision except Paycom's probe scope (U-D3).

## 1. Shared engine design

### 1.1 Shape (ponytail: build once, parameterise; no per-platform forks)

One module, `connectors/html_engine.py` (new; coordinator-owned), exposing
four enumeration adapters and three detail parsers behind the existing
`Connector` protocol (`list_page` / `fetch_detail`, `base.py`). Each platform
connector becomes a thin module (~80–150 lines estimated): tenant-key rule,
adapter choice, URL patterns, field mapping, completeness declaration,
DEP-C-16 declaration. Engine invariants (incomplete closes nothing, dedup,
fencing, deadlines) are already proven generically by the ingestion engine —
Wave 3 does not re-prove them per platform (D4 acceptance design, A4/A6
parametrised DB cases only).

**Enumeration adapters** (each returns an ordered unique ID set + proof inputs):

1. `SitemapEnumerator` — fetch sitemap(s) via `parse_xml_bounded` (DTD
   rejected, entity resolution off), filter job-URL patterns, follow sitemap
   indexes. Proof input: URL set. Used by GoHire (sitemap.txt), Hireology
   (platform sitemap index), Recooty (platform sitemap), iCIMS (cross-check),
   Deel (count oracle), Paycom (probe-gated).
2. `PageWalkEnumerator` — `?page=N` / `pr=N` / `jobOffset=N` / `startrow=N`
   walks with three termination proofs: stated page count reached (iCIMS
   "Page X of N"), zero-new-IDs page (CareerPlug, Hireology, Avature,
   PageUp), stated-total match (Avature displayed total, SAP RMK total,
   FirstStage open-count). Any mid-walk failure → incomplete.
3. `EmbeddedPayloadEnumerator` — extract a JSON payload embedded in SSR
   HTML and enumerate from it: `window.pageData` (Paylocity), `__NEXT_DATA__`
   (Dayforce, gated), RSC flight chunks `self.__next_f` (Deel). Payload
   parsed only via `parse_json_bounded` after extraction; extraction itself
   is string surgery on already-fetched bytes (no eval, no JS execution).
4. `LinkSetEnumerator` — single-page anchor enumeration (Freshteam,
   FirstStage, TriNet small tenants): all job anchors on one listing page,
   dedup by ID. Proof input: link set (+ stated count where present).

**Detail parsers:**

1. `JsonLdDetailParser` — extract `application/ld+json` blocks, select
   `@type=JobPosting`, map fields defensively (entity-decode, city/state
   swap guard for Freshteam, `OTHER` employmentType → null+raw). Platforms:
   Freshteam, iCIMS, CareerPlug, FirstStage, GoHire, Hireology, Paylocity
   (detail), Paycom (fixture pending).
2. `HtmlDetailParser` — label/value + microdata extraction via lxml with
   `check_tree_bounds` applied before any walk: Avature (label/value),
   SAP SuccessFactors (JobPosting microdata), PageUp (HTML fields), TriNet
   (prose — fields stay null unless structured), Recooty (unverified).
3. `EmbeddedDetailParser` — detail fields from the same embedded payload
   family as enumeration (Deel RSC detail, Dayforce `__NEXT_DATA__` detail,
   Paylocity pageData summary fields). GoHire's verified POST
   `api.gohire.io/getJobId` is an optional supplement under the WS-F
   POST-path rules (read-only semantics verified in spec; still routed
   through A23 redirect/attribution checks).

### 1.2 Completeness mapping (M4 binding)

Engine outputs map onto `base.py` exactly: `FULL` only when the adapter's
proof passes (sitemap-set equality, stated-total equality, or
page-count exhaustion + cross-check); `WINDOWED` for PARTIAL platforms
(enumeration works, no oracle — closures forbidden); `UNKNOWN` for
Dayforce/Paycom until their gates pass. `ListingPage.total_expected` is set
from the oracle value (sitemap count, stated total, open-count) so generic
ingestion reconciles discovered == expected before any `listing_complete`.
Two-pass rules (CareerPlug large boards, PageUp, Recooty, TriNet) are
engine-level: a second enumeration must reproduce the ID set before the run
may claim its label; disagreement → incomplete, closes nothing.

### 1.3 Per-tenant-class proof obligations (S12 lesson)

A proof earned on one tenant class does not transfer. Tenant classes in this
family (route variants that change the proof):

- **SAP SuccessFactors:** RMK-tile tenants vs CSB-JSON tenants vs
  robots-none tenants — route selected per tenant at onboarding from its
  robots.txt; proof (stated-total match vs per-locale `totalJobs`) re-earned
  per class; locale set recorded (unknown locale set → incomplete).
- **iCIMS:** iframe-portal tenants vs detail-gated tenants — sitemap-subset
  proof re-earned per class; gated-detail tenants cap at PARTIAL.
- **Avature:** per-tenant theme classes — displayed-total parseability is
  theme-dependent; two-identical-enumerations proof where total unparseable.
- **PageUp / TriNet:** template/size classes — pagination behaviour
  validated per size class (small single-page vs paginated); TriNet FULL
  only after per-size-class validation.
- **Deel / Paylocity / Freshteam / FirstStage / CareerPlug / Hireology /
  GoHire / Recooty:** single-route classes on current evidence; proof still
  re-earned on ≥2 tenants at acceptance (one tenant's sitemap equality does
  not prove the platform's sitemap is always complete).

Rule: coverage claims (`implemented`, live-verified) name the tenant classes
proven; a new tenant in an unproven class runs WINDOWED until its class
proof passes. This is the direct S12 correction (board proofs re-proven per
tenant class or completeness over-claimed).

### 1.4 A21/A22 interaction (shared parser limits)

- All fetches go through `ConnectorContext` (A21: 64 MiB decompressed /
  32 MiB wire caps, ≤5 redirects, A23 authenticated-redirect policy). SSR
  pages here are large (Deel 713 KB, Dayforce 529 KB listing samples —
  **pass**, well under caps); sitemap indexes are the only unbounded-shape
  inputs and are byte-capped by A21 before parsing.
- JSON-LD and embedded payloads parse only via `parse_json_bounded`
  (depth pre-scan 100, node cap 500k) — **pass** as design (helpers
  preserved, verification pending Wave 1a Step 6).
- HTML trees: `check_tree_bounds` (500k nodes / depth 200) is applied
  **post-parse** — A22 remains **partial** (lxml materializes the tree
  before bounds run; Track F review item). Wave 3 obligation: engine
  applies byte cap (A21) before lxml, tree bounds immediately after parse
  and before any selector walk, and records the F-review outcome; no
  platform may parse HTML outside the engine's bounded path.
- Sitemaps parse via `parse_xml_bounded` (DTD rejected) — **pass** as design.

### 1.5 Robots gate (M5 binding)

Engine fetches and caches per-host robots.txt before any enumeration
(iCIMS/SAP specs already require this), evaluates every candidate URL
against it, and treats a disallowed route as absent — never fetched, never
worked around. Excluded routes are named per platform in §2 (CareerPlug
`/jobs.js`, SAP CSB where disallowed, Paycom board path, Deel `/api/`).
Challenge/403/429 → tenant BLOCKED for the run, recorded; no UA spoofing,
no CAPTCHA solving (Artha precedent from D5 scope).

## 2. Per-platform preparation

Evidence basis for every row: `specs/<key>.md` + `samples/<key>/`
(listing/detail samples + robots.txt + verification_log, all present —
**pass** except Recooty detail, see row). "Label" = M4 oracle class.

| Platform | Enumeration route | Oracle / label | Detail parse plan | Robots state | Tenant evidence basis | Readiness |
|---|---|---|---|---|---|---|
| GoHire | Sitemap (`/sitemap.txt`) | FULL-conditional: every sitemap URL accounted | JSON-LD; optional verified `getJobId` POST supplement | Allow / + sitemap declared (**pass**) | Own board only (2 jobs); tenant host pattern INFERRED | Engine slice; host-pattern proof on a real tenant is the gate |
| Hireology | Page walk `?page=N` + platform sitemap index | FULL-conditional: walk set == sitemap detail set | JSON-LD | Allow / + sitemap (**pass**) | Board + page-2 + sitemap samples | Engine slice; parent/child dedup rule (org+jobId) |
| Freshteam | Link set (single page, 46 links verified) | PARTIAL (no total oracle; second confirming fetch required) | JSON-LD (defensive city/state + entity decode) | robots.txt captured; no disallow on careers paths recorded | cashkaro tenant, JSON-LD sample present | Engine slice; normalization tests |
| Deel | Embedded RSC payload (whole board, 1 request) + sitemap count | FULL iff sitemap count == parsed UUID count, else PARTIAL | Embedded RSC detail (descriptions inline) | Disallow `/api/` (excluded; board route allowed) | klarna board (713 KB, 170 job-details markers) | Slice 2; RSC parser robustness is the acceptance risk |
| Paylocity | Embedded `window.pageData` (120 jobs verified) | PARTIAL (no total; facet cross-check upgrade path) | JSON-LD detail (salary/type); filter `IsInternal` | robots.txt captured; no board disallow recorded | GUID tenant, pageData sample present | Slice 2; GUID acquisition + `IndeedRemoteType` pinning |
| iCIMS | Page walk `pr=N` (Page X of N) + sitemap subset | FULL-conditional (all pages + sitemap ids ⊆ collected) | JSON-LD | Per-host robots fetch required by spec; CDN rate-limiting | BrightSpring: 50 cards p1/42, sitemap 2,057 locs, JSON-LD incl. salary | Slice 2; markup-drift contract test; slug discovery manual |
| SAP SuccessFactors | RMK tile walk `startrow=N`; CSB JSON only where robots permits | FULL-conditional (collected == stated total, or CSB per-locale `totalJobs`) | Microdata detail (RMK tiles dateless → detail per job) | **Route selection mandatory**; many tenants Disallow `/services/`; CF 403 on jobs.sap.com (blocked, not circumvented) | uoguelph tiles+detail verified; CSB documented, disallowed there | Slice 3; per-tenant route+locale record at onboarding |
| CareerPlug | Page walk `?page=N` (~30/page, to p20 linked) | PARTIAL (clean terminating walk + page-1 confirmation; two-run for large boards) | JSON-LD (via 302 to application page; fetch only) | `/jobs.js` disallowed — excluded; board/detail allowed | 3 tenants verified (fastsigns, surface-experts, prosource) | Slice 3; large-board two-run proof |
| Avature | Offset walk `jobOffset` (12/page; displayed total 300 sample) | PARTIAL (total match when parseable; else two identical enumerations; deep-offset 406 = incomplete) | Label/value HTML; JSON-LD first when tenant emits it | Allow /careers; Disallow `*qtvc=*` (never append tracking params) | bloomberg tenant; sitemaps do not enumerate jobs (verified) | Slice 3; theme-variance fixture breadth |
| FirstStage | Link set vs "N jobs open" count | FULL-conditional (links == open-count; mismatch → pagination probe → incomplete) | JSON-LD; employment/remote stay null unless structured (chips are INFERRED) | robots.txt 404 — no restrictions published | 2 tenants (1 + 4 jobs); large-board pagination unobserved | Slice 3; large-board pagination proof |
| PageUp | Page walk `?page=N&page-items=20` | PARTIAL-provisional (FULL only with two consistent passes; Clinch feed FULL when customer-configured) | HTML detail (no JSON-LD on verified tenant) | robots.txt captured; no disallow recorded for careers paths | instance 1220 (20 links p1); template variance | Slice 4; two-pass stability proof |
| TriNet | Link set + pagination links if present | PARTIAL-provisional (FULL only after per-size pagination validation; two-pass stable set) | HTML prose (no JSON-LD; fields null unless structured; no dates) | robots.txt captured; no disallow recorded | 1 small tenant; large-tenant pagination NOT VERIFIED | Slice 4; pagination validation per size class |
| Recooty | Platform sitemap + tenant listing two-pass | PARTIAL (two-pass agreement; detail timeouts → incomplete) | HTML detail (**not measured** — bounded detail fetches timed out) | robots.txt captured; sitemap changefreq hourly | Listing + sitemap verified; **no detail sample** (host fragility) | Slice 4; host-fragility retry/deadline behaviour; detail fixture capture first |
| Dayforce | Embedded `__NEXT_DATA__` SSR board | **NOT** closure-eligible until gate: count/total in payload proven, else PARTIAL via sitemap/search-index | SSR detail `__NEXT_DATA__` + JobPosting present | robots.txt captured; internal search API Cloudflare+CSRF-gated (excluded route) | diversified tenant listing+detail fetched; payload inner shape/count not captured (truncated samples) | **blocked** (DOCUMENTED ceiling): fresh fixture parse on ≥2 tenants is the unblock |
| Paycom | Sitemap probe `/v4/ats/sitemap.php` and/or `/api/ats/job-postings/` (robots-allowed only) | **NOT** until probe: enumerated count == parsed count | JSON-LD detail (marker verified; field fixture not captured) | **Board path disallowed**; sitemap/API paths robots-allowed (verified robots) | 1 tenant listing+detail fetched; enumeration unverified | **blocked** (DOCUMENTED ceiling): bounded robots-allowed probe; probe scope is Uzair's U-D3 decision |

## 3. DEP-C-16 v1 declaration drafts (10 fields, frozen names)

Common to all 15 unless noted: `permission_basis` = "M23 class unassigned;
Track F acknowledgement: none (0 classes permitted at review time);
per-platform publication checklist pending — derivation fail-closed";
`description_languages` = "en observed in samples; detection basis: sample
text; per-language thresholds not yet calibrated" (SAP: per-locale, record
locale set); `description_stability` = "content hash over normalized
description text; re-fetch on hash change or listing-hash change";
`extraction_state_mapping` = "detail success → enriched; detail 5xx/timeout
→ transient (retry-eligible); detail 404/gone → permanent/closed per
ingestion rules; no description route → permanent-unavailable";
`rate_domain` = platform host below at 0.5 rps initial default (Gate 1B).

| Platform | description_availability | description_format | detail_fetch_route | detail_budget_class | rate_domain (host) | coverage_claim_basis |
|---|---|---|---|---|---|---|
| GoHire | detail-required | JSON-LD JobPosting (HTML fallback) | `/{slug}-{id}/` (+ optional `getJobId` POST) | 1/job, new/changed only | careers.gohire.io (+ api.gohire.io) | sitemap set accounted 100% |
| Hireology | detail-required | JSON-LD | `/{org}/{jobId}/description` | 1/job, card-hash gated | careers.hireology.com | walk set == sitemap set |
| Freshteam | detail-required | JSON-LD (entity-encoded) | `/jobs/{id}/{slug}` | 1/job | {tenant}.freshteam.com | link set + confirming fetch (PARTIAL) |
| Deel | listing-inline (descriptions in board payload) | RSC-embedded HTML text | none needed (detail = same payload) | 0 | jobs.deel.com | sitemap count == parsed count |
| Paylocity | detail-required (salary/type); summary in pageData | JSON-LD detail | `/Recruiting/Jobs/Details/{id}` | 1/new-or-changed job | recruiting.paylocity.com | pageData Jobs count recorded (PARTIAL) |
| iCIMS | detail-required | JSON-LD | `/jobs/{id}/{slug}/job?in_iframe=1` | 1/job | careers-{slug}.icims.com | pages exhausted + sitemap subset |
| SAP SuccessFactors | detail-required | microdata (RMK) / CSB JSON fields | `/job/{slug}/{id}/` | 1/job (tiles dateless) | per-tenant origin | stated-total match or per-locale totalJobs |
| CareerPlug | detail-required | JSON-LD | `/jobs/{id}` (302 application page, fetch only) | 1/new-or-changed (listing date+hash gate) | {tenant}-careers.careerplug.com | terminating walk + page-1 confirm (PARTIAL) |
| Avature | detail-required | label/value HTML (JSON-LD when emitted) | `/{basePath}/JobDetail/{slug}/{id}` | 1/job | {tenant}.avature.net | total match or two identical enumerations (PARTIAL) |
| FirstStage | detail-required | JSON-LD | `/jobs/{shortId}/view` | 1/job | {tenant}.firststage.co | links == open-count |
| PageUp | detail-required | HTML fields (no JSON-LD verified) | `/{instance}/cw/{lang}/job/{jobno}/{slug}` | 1/job | careers.pageuppeople.com | two consistent passes (PARTIAL-provisional) |
| TriNet | detail-required | HTML prose (unstructured) | `/companies/{id}-{slug}/jobs/{jobId}-{slug}` | 1/job | app.trinethire.com | two-pass stable set (PARTIAL-provisional) |
| Recooty | detail-required (**not measured**) | HTML (unverified) | `/{tenant}/{job-slug}-{code}` | 1/job, timeout-bounded | jobs.recooty.com | two-pass sitemap+listing (PARTIAL) |
| Dayforce | detail-required (SSR detail payload) | embedded JSON (`__NEXT_DATA__`) | `/{namespace}/{board}/jobs/{id}` | 1/job | jobs.dayforcehcm.com | **none yet** — gate: payload count proof (NOT) |
| Paycom | detail-required | JSON-LD (fixture pending) | `/v4/ats/web.php/portal/{clientkey}/jobs/{id}` | 1/job | www.paycomonline.net | **none yet** — gate: sitemap probe equality (NOT) |

## 4. File ownership (Wave 3 prompt)

- Coordinator owns: `connectors/html_engine.py` (all adapters/parsers +
  proof helpers), registry lines, URL policies, parametrized DB tests,
  coverage migration, `docs/platforms.md`, checkpoint/register.
- Per-platform workstream owns only: `connectors/<key>.py` (thin config +
  mapping), `tests/connectors/test_<key>.py`, fixtures
  `tests/fixtures/<key>/`, evidence pack
  `evidence/remaining67-wave3-2026-12-08/<key>/` (README per folder).
- Shared engine frozen after the engine slice lands; later slices change it
  only via coordinator-reviewed engine patches with full engine test re-run.
- Zero Wave 3 edits to `db/ingestion.py`; A21/A22/A23 changes (if F review
  requires) land in `context.py`/`parsing.py` as coordinator change sets,
  verified against all connectors.

## 5. Acceptance obligations specific to this family

- A3 oracle arithmetic shown per tenant class (§1.3); FULL claims name the
  class proven. A4 incomplete-closes-nothing tested with truncated sitemap,
  mid-walk page failure, and detail-failure injection per adapter.
- A15 drift contract tests mandatory for embedded-payload platforms (Deel
  RSC, Paylocity pageData, Dayforce `__NEXT_DATA__`) and markup-walk
  platforms (iCIMS, Avature, PageUp): pin consumed selectors/fields;
  shape change → `ConnectorParseError`, never silent nulls.
- Wrong-tenant ≠ empty-board proof per platform (SmartRecruiters trap
  family): Deel unknown tenant returns 200 shell — must classify invalid,
  never empty-FULL; SAP no-tiles+no-total = INDETERMINATE; FirstStage
  requires the open-count element (incl. N=0 form).
- A20 benchmark: 1+N detail fetches dominate cost — detail budget 20/run
  shared counter (D-5) with convergence ⌈N/20⌉ runs (**estimated**);
  listing-hash gating (CareerPlug, Hireology, Paylocity) keeps steady-state
  detail spend near zero for unchanged boards.
- Live verification (M10 bounds): ≤3 tenants/platform, ≤150 requests,
  robots snapshot first; Dayforce/Paycom probes are bounded implementation
  gates, not live-verification runs, and stay DOCUMENTED until passed.

## 6. Readiness ranking + Wave 3 sequencing

Ranking basis: oracle strength × evidence completeness × parser risk
(**estimated** ordering from §2 evidence):

1. **GoHire** — strongest proof shape (sitemap accounting + JSON-LD + API supplement); one gate (host pattern).
2. **Hireology** — walk==sitemap equality; sitemap samples in hand.
3. **Freshteam** — JSON-LD sample captured; PARTIAL label honest from day one.
4. **Deel** — FULL-conditional; RSC parser is the work.
5. **iCIMS** — richest samples (sitemap + page 2 + JSON-LD); drift test needed.
6. **Paylocity** — pageData sample captured; GUID acquisition is operational, not technical.
7. **FirstStage** — clean count oracle; small-board bias to retire.
8. **CareerPlug** — 3 tenants verified; procedural proof only.
9. **SAP SuccessFactors** — strong oracle, but route/locale classes multiply proof work.
10. **Avature** — theme variance; PARTIAL.
11. **PageUp** — no JSON-LD, template variance; PARTIAL-provisional.
12. **TriNet** — prose-only fields; pagination unproven at size.
13. **Recooty** — detail route not measured; host fragility.
14. **Dayforce** — **blocked** on fixture gate.
15. **Paycom** — **blocked** on policy-gated probe.

**Proposed sequencing (shared-engine-first):**

- **Slice 3.0 (engine slice):** GoHire + Hireology + Freshteam — proves
  SitemapEnumerator, PageWalkEnumerator, LinkSetEnumerator, JsonLdDetailParser
  and the FULL/PARTIAL proof paths end-to-end (registry, coverage migration,
  guard re-measure) on 3 platforms.
- **Slice 3.1 (embedded payloads):** Deel + Paylocity + iCIMS — adds
  EmbeddedPayloadEnumerator + drift contract tests; iCIMS proves the
  sitemap-subset cross-check.
- **Slice 3.2 (walks + route classes):** FirstStage + CareerPlug + SAP
  SuccessFactors + Avature — adds HtmlDetailParser (microdata/label-value)
  and per-tenant-class proofs.
- **Slice 3.3 (provisional + fragile):** PageUp + TriNet + Recooty —
  two-pass proofs, prose-field honesty, host-fragility behaviour.
- **Slice 3.4 (gated):** Dayforce fixture gate, then Paycom robots-allowed
  probe (U-D3 scope). Either may land DOCUMENTED if its gate fails; neither
  blocks slices 3.0–3.3.

One preservation push + S1 cycle per slice (M3), coverage migration per
slice via central allocation, guard re-measured per slice.

## 7. Skipped / not checked, and risks

Skipped: no live requests (endpoint/markup liveness today **not measured** —
discovery evidence is 2026-12-07; HTML markup drifts faster than APIs);
Recooty detail shape (no sample exists); Dayforce payload inner shape
(truncated samples); Paycom sitemap/API paths (robots-documented, never
fetched); tenant counts/discovery cost per platform (**not measured**);
D5 board-engine overlap (Niceboard/SmartJobBoard FULL proof reuses this
engine — coordination point, not designed here).

Risks: RSC/pageData payload formats are undocumented and drift silently —
A15 contract tests are the only guard; sitemap completeness is itself an
assumption (a stale sitemap makes FULL proofs false-positive — mitigated by
walk cross-checks where available, residual risk recorded); 1+N detail
fetching at 0.5 rps makes large-board first-sync slow (bounded by the
20/run detail budget + deadline deferral, convergence **estimated**);
A22 post-parse bounds leave a pre-bounds memory window on pathological
HTML (F review item, A21 byte cap is the interim bound); SAP locale gating
can silently miss locales — locale set must be enumerated, not assumed.
