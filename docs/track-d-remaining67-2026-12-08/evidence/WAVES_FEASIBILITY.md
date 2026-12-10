# Waves, Feasibility, Access Restrictions and Blockers — JI-PROMPT-2026-12-08-03 (Workstream D2)

**Baseline:** pin `e17b5633cc5d720f7e91a4737274c40c62271520` (Gate 0 PASS, S1 run 47900828363).
**Sources:** review `jobindex-remaining67-review-2026-12-08.md` (§§1–6); discovery evidence
`integration/evidence/platform-api-discovery-2026-12-07/` (`platform_api_matrix.csv` 78 rows,
`specs/<key>.md`, `platforms/<key>.md`, `samples/<key>/`, `batches/batches.json`,
`batches/RESEARCH_BRIEF.md`, `PLATFORM_API_DISCOVERY.md`). Spec paths below are relative to
that evidence root. Analysis only — no live requests, no code, no DB changes.
**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports — all
available, read before analysis. No skill unavailable.

## Verdict summary

| Question | Verdict |
|---|---|
| Discovery-wave counts S8=6, S10=8, S11=7, S12=20, S13=26 (=67) | **pass** — re-counted from matrix `wave` column, exact match, no platform in two waves |
| Discovery-wave design reconstructible from batches/matrix | **pass** — batch structure + registry classes C2/C3/C4 recover intent (see §1) |
| Method-wave mapping covers all 67 exactly once (15+7+9+24+12) | **pass** — per-platform table §2, derived from matrix classification + review §2/§6 lists |
| R1 method waves vs discovery order vs O1 S8 pilot | **partial** — R1 recommended with one correction (see §2.3: Wave 1a contains 3 robots/drift-sensitive platforms whose live verification is gated, so "1a first" is not uniformly low-risk) |
| Per-platform feasibility/access table complete for 67 | **pass** — §3, every row grounded in matrix + spec closure lines |
| Honest live-verified ceiling | **estimated** — 50 of 67 can honestly reach live-verified; 5 cap at DOCUMENTED pending a probe/policy decision; 1 pending a fetch arrangement; 11 stay BLOCKED (see §4) |

Single next action: Uzair decides the robots/ToS policy for Zoho + UltiPro (+ Paycom probe
scope) before Wave 1b live verification is promised; everything else in Wave 1a/2/3 can
proceed on spec evidence alone once the final prompt is approved.

## 1. Discovery waves S8, S10, S11, S12, S13 — reconstruction

The discovery workstream (2026-12-07) researched all 78 platforms in 7 batches
(`batches/batches.json`), each platform classified by registry class and wave. The wave
numbering continues the implementation-wave sequence (S3 Greenhouse, S7 implemented set);
there is no S9 discovery wave. Registry classes: C1 = implemented set (S3/S7), C2 =
mid/enterprise ATS with a known public surface, C3 = ATS with no documented structured
source (probe-first), C4 = job-board engines.

| Wave | Count (verified) | Batch | Class | Design intent (what the wave was built to prove) | Route mix (matrix classification) |
|---|---|---|---|---|---|
| S8 | 6 — BambooHR, Deel, HiBob, Rippling, Teamtailor, Zoho Recruit | batch2 (shared with S11) | C2 | Prove the keyless careers-JSON pattern on mainstream mid-market ATS: concrete registry endpoints existed for all 6; the wave tests whether "public careers endpoint, no auth" holds live | API verified 4 (BambooHR, HiBob, Rippling, Zoho), feed 1 (Teamtailor), HTML 1 (Deel) |
| S10 | 8 — BrassRing, CSOD, iCIMS, Oracle Recruiting, Phenom People, SAP SuccessFactors, Taleo, Workday | batch3 | C2 (enterprise) | Prove enterprise-suite extraction: internal/undocumented JSON services, session bootstrap, facet-partition completeness past hard caps (Workday 2,000; Oracle 10,000); registry risk H on 5 of 8 | API verified 5 (CSOD, Oracle, Phenom, Taleo, Workday), HTML 2 (iCIMS, SAP SF), restricted 1 (BrassRing) |
| S11 | 7 — ADP, Dayforce, Freshteam, HiringThing, Paycom, Paylocity, UltiPro | batch2 (shared with S8) | C2 | The heavier half of C2: payroll-suite ATS where the public surface is embedded JSON/SSR and the documented API is token-gated; proves whether embedded-JSON extraction + sitemap oracles can substitute for the gated APIs | API verified 2 (ADP, UltiPro), HTML 4 (Dayforce, Freshteam, Paycom, Paylocity), feed 1 (HiringThing) |
| S12 | 20 — all 20 job boards | batch6 + batch7 | C4 | Prove board-engine extraction: registry discovery was "TBD — probe the engine" for 17 of 20; the wave tests sitemap enumeration + JobPosting JSON-LD as the generic board method and finds which engines expose real APIs (WP Job Manager, JobKit, eJobSite) | API verified 3, feed 2 (Niceboard, SmartJobBoard), HTML 9, restricted 2, auth 1 (JobBoard.io), none 3 |
| S13 | 26 — long-tail ATS | batch4 (13) + batch5 (13) | C3 | Probe-first falsification wave: registry assumed "no documented structured source" (risk H on 24 of 26); the wave's job was to probe tenant career sites and promote whatever actually answered. It promoted 8 of 13 batch-4 platforms to verified APIs/feeds (Eightfold, Gem, HireHive, ApplicantPro/iSolvedHire, JazzHR, Dover, HireBridge) — the registry class was pessimistic (**pass**, per `PLATFORM_API_DISCOVERY.md`) | API verified 8, feed 5, HTML 8, restricted 2 (Paycor, Rival), auth 2 (Kula, Paradox), unverified 1 (TalentReef) |

Route-mix totals across the 67: API verified 22, feed 9, HTML 24, restricted 5,
auth-required 3, no verified method 3, API unverified 1 — matches review §2 exactly
(**pass**). The S8/S11 split inside batch2 is a difficulty split, not a method split:
S8 platforms had concrete keyless endpoints in the registry; S11 platforms needed
embedded-JSON/SSR work or carried robots/session complications. That distinction matters
for O1 (§2.3): S8 is *not* a representative cross-method pilot — it is 4 APIs + 1 feed +
1 HTML, all from the easiest C2 tier.

## 2. Discovery waves → method waves mapping

Method waves (review R1): **1a** simple verified APIs (15), **1b** enterprise APIs (7),
**2** feeds (9), **3** HTML/JSON-LD (24), **4** blocked/probe-first (12).

### 2.1 Per-platform mapping (S-wave → method wave)

| Platform | S-wave | Method wave | Shared-engine family / template |
|---|---|---|---|
| BambooHR | S8 | 1a | JSON-API total-oracle (`meta.totalCount`) |
| HiBob | S8 | 1a | JSON-API, Referer-header tenant rule |
| Rippling | S8 | 1a | JSON-API total-oracle (`totalItems`) |
| Teamtailor | S8 | 2 | JSON Feed `next_url` chain |
| Deel | S8 | 3 | Sitemap-oracle + SSR/RSC payload parse |
| Zoho Recruit | S8 | 1b | JSON-API, robots-gated JSON path |
| ADP | S11 | 1a | JSON-API total-oracle (`meta.totalNumber`, `$top≥20` pin) |
| UltiPro | S11 | 1b | JSON-API total-oracle (`totalCount`), robots-gated search path |
| HiringThing | S11 | 2 | RSS feed |
| Dayforce | S11 | 3 | SSR `__NEXT_DATA__` (implementation-gated) |
| Freshteam | S11 | 3 | Sitemap/anchor enumeration + JSON-LD detail |
| Paycom | S11 | 3 | Sitemap-probe-gated HTML/JSON-LD |
| Paylocity | S11 | 3 | Embedded `window.pageData` JSON + JSON-LD |
| CSOD | S10 | 1b | Enterprise: anon-JWT bootstrap + total-oracle |
| Oracle Recruiting | S10 | 1b | Enterprise: facet-split past 10,000 cap |
| Phenom People | S10 | 1b | Enterprise: facet sums + geo guard |
| Taleo | S10 | 1b | Enterprise: session REST + sitemap-union |
| Workday | S10 | 1b | Enterprise: CXS facet-split past 2,000 cap |
| iCIMS | S10 | 3 | HTML cards + sitemap cross-check |
| SAP SuccessFactors | S10 | 3 | RMK tiles / CSB JSON, robots route selection |
| BrassRing | S10 | 4 | Restricted — fail-closed registry entry |
| ApplicantPro | S13 | 1a | **Shared core** `/core/jobs/{domainId}` (with iSolvedHire) |
| iSolvedHire | S13 | 1a | **Shared core** `/core/jobs/{domainId}` (with ApplicantPro) |
| Eightfold AI | S13 | 1a | Dual-engine detect (v2 vs PCSX), count-backed |
| Gem.com | S13 | 1a | REST + GraphQL count cross-check |
| HireHive | S13 | 1a | JSON-API total-oracle (`meta.total_items`) |
| JOIN.com | S13 | 1a | Candidate GraphQL `rowCount` oracle (undocumented) |
| Polymer | S13 | 1a | JSON-API total-oracle (`meta.total` + `is_last`) |
| Trakstar | S13 | 1a | JSON-API total-oracle (`meta.total`) |
| Dover | S13 | 2 | JSON feed == jobs-sitemap set |
| HireBridge | S13 | 2 | XML feed (daily rebuild lag) |
| JazzHR | S13 | 2 | XML feed (per-account enablement) |
| Jobvite | S13 | 2 | Single-response XML feed |
| WeRecruit | S13 | 2 | Sitemap-accounted feed |
| Avature | S13 | 3 | HTML offset walk + label/value detail |
| CareerPlug | S13 | 3 | HTML `?page=N` walk + JSON-LD |
| FirstStage | S13 | 3 | HTML link-count oracle |
| GoHire | S13 | 3 | Sitemap-accounted HTML |
| Hireology | S13 | 3 | Walk set == sitemap set |
| PageUp | S13 | 3 | HTML provisional (two-pass) |
| Recooty | S13 | 3 | Two-pass sitemap+listing agreement |
| TriNet | S13 | 3 | HTML provisional (two-pass) |
| Kula.ai | S13 | 4 | Auth — tenant token required |
| Paradox | S13 | 4 | Auth — per-account OAuth/secret |
| Paycor | S13 | 4 | Restricted — robots disallow-all |
| Rival (SilkRoad) | S13 | 4 | Restricted — robots disallow-all |
| TalentReef | S13 | 4 | Unverified — probe-first (O2) |
| WP Job Manager | S12 | 1a | **Multi-instance** WP REST, `X-WP-Total` oracle |
| JobKit | S12 | 1a | **Multi-instance** `/jobs.json` == sitemap |
| eJobSite Software | S12 | 1a | **Multi-instance** search API total oracle |
| Niceboard | S12 | 2 | Sitemap + detail (RSS board-dependent) |
| SmartJobBoard | S12 | 2 | Sitemap + detail (RSS capped ~50, never FULL alone) |
| Artha | S12 | 3 | Sitemap+JSON-LD engine (detail 403 caveat) |
| JBoard.io | S12 | 3 | Sitemap+JSON-LD engine |
| Job Boardly | S12 | 3 | Sitemap+JSON-LD engine |
| Jobiqo | S12 | 3 | Sitemap+JSON-LD engine |
| JobMount | S12 | 3 | Sitemap+HTML engine (no JSON-LD) |
| JobBoardHQ | S12 | 3 | HTML, 500-cap — NOT closure-eligible |
| jobboardsoftware.com (Exenzo) | S12 | 3 | HTML pagination-exhaustion (weak oracle) |
| Nodex | S12 | 3 | Sitemap enumeration (search pagination robots-disallowed) |
| Talenetic | S12 | 3 | Sitemap+JSON-LD engine |
| CareerSiteCloud | S12 | 4 | None — no identifiable public tenant |
| eJobBoard | S12 | 4 | None — vendor unreachable (O2 probe) |
| Job Board Fire | S12 | 4 | Restricted — Cloudflare 403 incl. sitemap |
| JobBoard.com | S12 | 4 | None — no live tenant verified |
| JobBoard.io | S12 | 4 | Auth — Enterprise X-Api-Key + CF 403 |
| Wiley Madgex | S12 | 4 | Restricted — detail HTML 403, sitemap-only |

Counts check: 1a=15, 1b=7, 2=9, 3=24, 4=12; total 67, each platform exactly once (**pass**).
Discovery-wave composition of each method wave: 1a = S8×3 + S11×1 + S13×8 + S12×3;
1b = S10×5 + S11×1 + S8×1; 2 = S8×1 + S11×1 + S13×5 + S12×2; 3 = S8×1 + S11×4 + S10×2 +
S13×8 + S12×9; 4 = S10×1 + S13×5 + S12×6. Method waves deliberately re-sort discovery
waves — no method wave equals a discovery wave, which is the point of R1 and also its cost
(discovery-wave evidence folders do not map 1:1 onto implementation waves).

### 2.2 Shared-engine families and template-reuse order

Build order inside the method waves (each template proven once, then parameterised):

1. **JSON-API total-oracle template** (Wave 1a core): paginate until unique ids == stated
   total; any mismatch/missing page → incomplete, closes nothing. Members: BambooHR,
   Rippling, ADP, HireHive, Polymer, Trakstar, JOIN (`rowCount`), Eightfold (count-backed,
   small-shift tolerance after re-walk). HiBob and Gem are no-total variants (record count +
   cross-check; PARTIAL until a stable cross-check is recorded — `specs/hibob.md`,
   `specs/gemcom.md`).
2. **ApplicantPro + iSolvedHire shared core** (Wave 1a): one `/core/jobs/{domainId}`
   implementation, two registry entries; `domainId` scraped from listing-page
   `componentData`; employer may live on either domain (`specs/applicantpro.md`,
   `specs/isolvedhire.md`). Build ApplicantPro first, iSolvedHire is a parameterisation.
3. **WP-family multi-instance engines** (Wave 1a): WP Job Manager (WP REST
   `/wp-json/wp/v2/job_listing`, `X-WP-Total` oracle), JobKit (`/jobs.json` count ==
   sitemap job URLs), eJobSite (search API, collected == total + terminating empty probe).
   One connector each covers many board instances; per-instance variance is the risk
   (route absent on many WP sites; eJobSite self-hosted variance — probe per tenant).
4. **Enterprise facet-split template** (Wave 1b): partition by facet until each partition
   is under the hard cap, require partition sums == stated total and union == sum.
   Order: Workday (2,000 cap, facet sums measured 2,667 on sample tenant) → Oracle
   (10,000 cap, `TotalJobsCount`) → Phenom (`totalHits` + facet sums + geo guard) → CSOD
   (anon-JWT bootstrap, validated-siteId total) → Taleo (sitemap-union; `totalCount`
   unreliable). UltiPro and Zoho reuse template 1 but are robots-gated (§3).
5. **Feed template** (Wave 2): fetch feed to exhaustion/closing root, account for every
   item, cross-check against sitemap where one exists (Dover feed-set == sitemap-set is
   the strongest form; SmartJobBoard RSS-only runs are incremental, never FULL). Members:
   Teamtailor, HiringThing, Dover, HireBridge, JazzHR, Jobvite, WeRecruit, Niceboard,
   SmartJobBoard. Feed-lag honesty: HireBridge/JazzHR feeds rebuild ~daily — closure
   decisions inherit that lag and must say so.
6. **Sitemap-enumeration + JobPosting JSON-LD engine** (Wave 3): enumerate job URLs from
   sitemap(s), fetch every detail, FULL only on 100% detail success + set equality.
   Board members: Niceboard/JobBoardly/Jobiqo/JBoard/Talenetic/SmartJobBoard pattern
   (Niceboard + SmartJobBoard sit in Wave 2 by feed, but their FULL proof is this engine);
   ATS members: Freshteam, Hireology, GoHire, Recooty, Deel (sitemap count oracle),
   iCIMS (page-walk + sitemap subset). HTML-walk variants without JSON-LD: Avature,
   CareerPlug, FirstStage, PageUp, TriNet, JobMount, Paylocity (embedded JSON instead),
   SAP SuccessFactors (RMK tiles), Dayforce/Paycom (gated, §3).
7. **Fail-closed registry template** (Wave 4): BLOCKED entry with documented unblock
   path, no extraction code path enabled. One template, 12 entries; probes (TalentReef,
   eJobBoard) are bounded re-verification tasks, not connectors.

### 2.3 R1 vs discovery-wave order vs O1 — evaluation

**R1 (method waves) — accept, with one correction.** Benefit: templates 1–6 above each
repeat inside one wave, so the completeness proof, fixture shape and drift tests are
written once per method; enterprise facet-split complexity (the only genuinely new
algorithm) is isolated in 1b instead of blocking simple APIs. Cost: discovery evidence
must be re-sorted (done in §2.1), and Wave 1a is *not* uniformly low-risk — it contains
three undocumented-endpoint platforms (Eightfold, JOIN, ApplicantPro/iSolvedHire core)
whose drift risk is S13-grade, plus ADP's inferred `$top<20` empty-response behaviour.
Correction: inside 1a, sequence total-oracle documented APIs first (BambooHR, Rippling,
HireHive, Polymer, Trakstar, WP Job Manager, JobKit, eJobSite, ADP, HiBob, Gem), then the
undocumented trio (ApplicantPro core, Eightfold, JOIN) with M6 contract tests as their
acceptance gate. Reject R1 (discovery order S8→S10→S11→S12→S13): S10 enterprise
facet-splits land second, before the simple total-oracle template is proven; S13 mixes
8 APIs + 5 feeds + 8 HTML + 5 blocked in one wave, so no template repeats cleanly and one
wave's CI failure strands four methods at once.

**O1 (S8 pilot first) — reject as a separate pilot; accept its intent inside 1a.** S8 is
4 APIs + 1 feed + 1 HTML from the easiest C2 tier; it does not exercise the enterprise
facet-split, the sitemap+JSON-LD engine at board scale, or any blocked-platform handling,
so a green S8 pilot would overstate template readiness for Waves 1b/3/4. Its real benefit
— proving the connector template end-to-end (registry entry, coverage migration, S1 guard
re-measure, preservation push) on a small set — is obtained cheaper by making the first
1a push a 3-platform template slice (BambooHR + WP Job Manager + ApplicantPro core: one
documented API, one multi-instance engine, one shared core) inside the Wave 1a prompt,
without a separate prompt/CI cycle. Accept O1 as written: one extra push + S1 cycle
(~1 day estimated) for evidence that does not transfer to the hard waves. Reject O1:
template defects surface across 15 connectors — mitigated by the 3-platform first slice.

**Discovery-wave order — reject** for the R1 reasons above; additionally S12 (all boards)
before S13 would force the sitemap+JSON-LD engine to be proven on boards before the ATS
HTML variants that share it, inverting the template-reuse order in §2.2.

## 3. Per-platform feasibility and access (all 67)

Oracle classes per review M4: **FULL** = count/set oracle can prove completeness (closure-eligible
when the proof passes); **PARTIAL** = enumeration works but no oracle (closures forbidden or
confirmation-gated); **NOT** = not closure-eligible on current evidence. "Ceiling" = the strongest
honest label the platform can reach in -03 without a new external decision: **LV** live-verified,
**DOC** DOCUMENTED (implemented + offline-verified, live claim gated), **BLK** BLOCKED fail-closed.

### 3.1 Wave 1a — simple verified APIs (15)

| Platform | Oracle | Auth | Robots/ToS | Caps / drift | Ceiling | Key blocker / unblock path |
|---|---|---|---|---|---|---|
| BambooHR | FULL (`meta.totalCount`) | none (official API token not used) | none recorded | 1+N detail calls for location/date/salary | LV | None blocking; `employmentStatusLabel` is not a clean type enum (`specs/bamboohr.md`) |
| HiBob | PARTIAL (no count oracle recorded) | none; Referer header load-bearing (401 without) | none recorded | Referer rule must be asserted by connector test | LV (PARTIAL closures) | Upgrade to FULL only after implementation records a stable total cross-check (`specs/hibob.md`) |
| Rippling | FULL (`totalItems`) | none | none recorded | IDs repeat per location without `groupJobsByLocation=true` (dedup required); 1+N detail | LV | None blocking (`specs/rippling.md`) |
| ADP | FULL (`meta.totalNumber`) | none (official API gated, not used) | none recorded | `$top<~20` returns empty (INFERRED) — pin `$top≥20`; lang-sensitive results | LV | Apply-URL jobId ambiguity to resolve in spec tests (`specs/adp.md`) |
| Gem.com | PARTIAL (no total field; GraphQL count cross-check) | none | none recorded | Salary only as `compensationHtml` text; unknown-slug REST behaviour unverified | LV (PARTIAL closures) | Zero/round-count anomaly path needs the GraphQL cross-check wired (`specs/gemcom.md`) |
| HireHive | FULL (`meta.total_items`) | none (Bearer API not used) | none recorded | `published_date` is last-published semantics; salary often null | LV | None blocking (`specs/hirehive.md`) |
| Polymer | FULL (`meta.total` + `is_last`) | none (Bearer Custom API not used) | none recorded | No tenant enumeration — slug discovery is the work; salary free-text | LV | Tenant discovery, not extraction, is the cost (`specs/polymer.md`) |
| Trakstar | FULL (`meta.total`) | none | none recorded | No `posted_at` (first-seen labelling mandatory); `client_name` discovery per tenant | LV | None blocking (`specs/trakstar.md`) |
| ApplicantPro | FULL (`len(jobs)==jobCount` + sitemap cross-check) | none | none recorded | **Undocumented endpoints — drift risk**; `domainId` scrape per tenant; large-board behaviour unmeasured | LV | M6 schema-drift/contract test mandatory (`specs/applicantpro.md`) |
| iSolvedHire | FULL (`len(jobs)==jobCount`; sitemap fallback) | none | none recorded | Same core/drift risk as ApplicantPro; employer on either domain | LV | Shared-core parameterisation (`specs/isolvedhire.md`) |
| Eightfold AI | FULL (count-backed, re-walk tolerance) | none (customer API v2 OAuth not used) | none recorded | **Undocumented; two variants** (v2 vs PCSX, detect via 403); 10/page makes large tenants costly vs 15s budget | LV | Dual-engine detection + deadline-deferral counters are the acceptance risk (`specs/eightfoldai.md`) |
| JOIN.com | FULL (`rowCount` equality + slug validation) | none (official API not used) | none recorded | **Candidate GraphQL undocumented — drift risk**; description needs per-job page fetch | LV | M6 contract test mandatory (`specs/joincom.md`) |
| WP Job Manager | FULL (`X-WP-Total`) | none for public GET | per-instance robots check required | Route absent on many WP sites (plugin/REST config); salary not in core | LV (per instance) | Per-instance capability probe; absent route = not a tenant (`specs/wpjobmanager.md`) |
| JobKit | FULL (JSON length == sitemap job URLs) | none for GET | search `?q=` robots-disallowed (use `/jobs.json`) | Large-board pagination unknown (**not measured**) | LV | Pagination past sample size must be proven at implementation (`specs/jobkit.md`) |
| eJobSite Software | FULL (collected == total + empty probe) | none for search (`access_key` only for apply/post) | per-instance check | Self-hosted variance — probe per tenant; salary lacks currency/period | LV (per instance) | Per-instance probe (`specs/ejobsitesoftwarecom.md`) |

### 3.2 Wave 1b — enterprise APIs (7)

| Platform | Oracle | Auth | Robots/ToS | Caps / drift | Ceiling | Key blocker / unblock path |
|---|---|---|---|---|---|---|
| Workday | FULL (facet partition sums; union == sum) | none (CXS); official REST/SOAP OAuth not used | none recorded | **2,000 cap — facet-split mandatory**; undocumented CXS drift risk; 3-part tenant discovery; relative `postedOn` | LV | Facet-split proof past 2,000 is the acceptance gate (`specs/workday.md`) |
| Oracle Recruiting | FULL (union == `TotalJobsCount`, facet sums) | none for CE resources | none recorded | **10,000 cap — facet-split mandatory**; wrong-site silent default trap; detail blocked in discovery egress | LV | Wrong-site guard + detail verification from implementation egress (`specs/oraclerecruiting.md`) |
| Phenom People | FULL (`unique==totalHits` + facet sums + stable total) | none (official Jobs API OAuth not used) | none recorded | Widgets host varies; geo-personalization; front-end over downstream ATS → cross-ATS dedup duty | LV | Geo guard + dedup vs underlying ATS connector (`specs/phenompeople.md`) |
| CSOD | FULL (unique requisitionIds == `totalCount`, validated siteId) | anonymous JWT from public home; official API OAuth not used | 10s crawl-delay recorded | Empty-vs-wrong-site ambiguity; sparse fields on sample tenant | LV | SiteId validation against a known requisition URL before any empty-board claim (`specs/csod.md`) |
| Taleo | FULL (sitemap complete + every sitemap id resolved) | none (session cookie + portalNo) | none recorded | `totalCount` unreliable (never use as oracle); per-section columns; tenant egress blocks; TBE is a separate variant | LV | Sitemap-union proof; TBE tenants need separate variant decision (`specs/taleo.md`) |
| UltiPro (UKG) | FULL on API completeness (`totalCount`) | none (UKG official APIs gated, not used) | **Robots disallows JobBoardView search path — policy decision required** | Legacy WebForms tenant variant needs separate HTML connector | DOC until policy decision | Unblock: Uzair robots/ToS decision for the search path, or restrict to robots-allowed surfaces; closures stay disabled until route approval is recorded (`specs/ultipro.md`) |
| Zoho Recruit | PARTIAL (no total oracle; HTML count cross-check) | none (official OAuth not used) | **Robots disallows JSON path (Allow covers `/jobs/*` only) — policy decision required** | `pagename` discovery per tenant (cannot guess); field set varies by tenant layout | DOC until policy decision | Unblock: Uzair policy decision on the JSON path, or HTML-count-oracle route; PARTIAL closures regardless (`specs/zohorecruit.md`) |

### 3.3 Wave 2 — public feeds (9)

| Platform | Oracle | Auth | Robots/ToS | Caps / drift | Ceiling | Key blocker / unblock path |
|---|---|---|---|---|---|---|
| Teamtailor | FULL when `next_url` chain completes; PARTIAL on HTML fallback | none (official JSON:API token-gated, not used) | none recorded | Feed can be disabled per tenant → HTML fallback + per-tenant feed-enabled flag | LV | Tenant feed-enablement variance (`specs/teamtailor.md`) |
| HiringThing | PARTIAL (no count oracle; sitemap cross-check upgrades) | none (official OAuth/API-key not used) | none recorded | No posting date in feed (first-seen labelling); no structured type/remote/salary | LV (PARTIAL closures) | Sitemap cross-check wiring (`specs/hiringthing.md`) |
| Dover | FULL (feed id set == jobs-sitemap id set) | none (documented API Premium+key, not used) | none recorded | **Feed undocumented — drift risk**; large-board pagination unverified (**not measured**) | LV | M6 contract test + large-board pagination proof (`specs/dover.md`) |
| HireBridge | PARTIAL (feed well-formed; closures lag daily rebuild) | none | none recorded | Daily rebuild closure lag; descriptions may embed HTML | LV (PARTIAL closures) | Closure-lag honesty in run labelling (`specs/hirebridge.md`) |
| JazzHR | FULL-enumeration (200 + well-formed XML to closing root) | none (REST apikey not used) | none recorded | Feed is a per-account setting (404/403 → fallback needed); ~daily regeneration lag; no dates/salary/remote | LV | Feed-disabled tenant fallback (`specs/jazzhr.md`) |
| Jobvite | FULL-enumeration (single-response feed, well-formed) | none (Job Feed API not used) | none recorded | `companyEId` not derivable from slug (board scrape or stored mapping); feed enablement per tenant | LV | Tenant-ID mapping acquisition (`specs/jobvite.md`) |
| WeRecruit | FULL-conditional (full sitemap parse + per-board URL accounting) | none | none recorded | No JSON API/JobPosting schema; fields hidden in `<title>` (fragile parsing) | LV | Title-field parser fragility — contract test (`specs/werecruit.md`) |
| Niceboard | FULL-conditional (sitemap enumeration + 100% detail success) | none (private API secret key not used) | none recorded | RSS board-dependent (404 on AvA sample); `/api/jobs` params undocumented; CF challenge on some board landings | LV | Per-board RSS variance; sitemap route is the FULL path (`specs/niceboard.md`) |
| SmartJobBoard | FULL-conditional (sitemap + 100% detail; RSS-only never FULL) | none (Enterprise API key not used) | none recorded | RSS capped ~50 items; `directApply=false` common (apply-URL honesty) | LV | RSS must never be the completeness basis (`specs/smartjobboard.md`) |

### 3.4 Wave 3 — public HTML / JSON-LD (24)

| Platform | Oracle | Auth | Robots/ToS | Caps / drift | Ceiling | Key blocker / unblock path |
|---|---|---|---|---|---|---|
| Dayforce | NOT until implementation gate | none (official APIs per-employer, not used) | none recorded | Internal search API behind Cloudflare+CSRF (bare clients 403); `__NEXT_DATA__` inner shape/count not captured in truncated samples | DOC | Unblock: fresh fixture parse proving a count/total in `__NEXT_DATA__`, else sitemap/search-index enumeration with PARTIAL labelling (`specs/dayforce.md`) |
| Deel | FULL iff sitemap count == parsed count, else PARTIAL | none (official ATS API Bearer, not used) | none recorded | RSC flight parsing brittle (byte-length rows, mid-escape splits); location strings polluted | LV | RSC parser robustness is the acceptance risk (`specs/deel.md`) |
| Freshteam | PARTIAL (no total oracle) | none (official per-account Bearer, not used) | none recorded | City/state swap in JSON-LD (INFERRED) — normalize defensively; entity-encoded descriptions | LV (PARTIAL closures) | Defensive normalization tests (`specs/freshteam.md`) |
| Paycom | NOT until implementation probe | none (client API per-customer, not used) | **Robots disallows board path; sitemap/API paths robots-allowed** | Board search JSON session-tied (plain HTTP rejected); enumeration via sitemap/API unverified; JSON-LD fixture not yet captured | DOC | Unblock: bounded probe of `/v4/ats/sitemap.php` and/or `/api/ats/job-postings/` (robots-allowed only) proving enumerated count == parsed count; Uzair policy decision covers probe scope (`specs/paycom.md`) |
| Paylocity | PARTIAL (no total oracle) | none (Partner Program API not used) | none recorded | GUID discovery per tenant (no directory); `IndeedRemoteType` mapping unpinned | LV (PARTIAL closures) | GUID acquisition + remote-code pinning (`specs/paylocity.md`) |
| iCIMS | FULL-conditional (page-walk + sitemap cross-check) | none (Talent Cloud API partner-only) | none recorded | No public API; slug discovery manual; markup drift; detail gating on some tenants | LV | Markup-drift contract test (`specs/icims.md`) |
| SAP SuccessFactors | FULL-conditional (collected == stated total, or CSB per-locale `totalJobs`) | none (SF OData tenant auth not used) | **Robots route selection mandatory**; locale gating; CF blocks on some routes | RMK tiles dateless | LV (per-tenant route) | Per-tenant robots-compliant route selection (RMK vs CSB) recorded at onboarding (`specs/sapsuccessfactors.md`) |
| Avature | PARTIAL (displayed-total match when parseable; else two identical enumerations) | none (customer REST per-customer, not used) | none recorded | Per-tenant theme variance; posted_at/salary/employment/remote usually unavailable | LV (PARTIAL closures) | Theme-variance fixture breadth (`specs/avature.md`) |
| CareerPlug | PARTIAL (procedural: clean terminating walk + page-1 confirmation) | none (OAuth API per-employer, not used) | `/jobs.js` robots-disallowed (excluded route) | No total count in HTML; two-run rule for large boards | LV (PARTIAL closures) | Large-board two-run confirmation (`specs/careerplug.md`) |
| FirstStage | FULL-conditional (link count == parsed open-count) | none | none recorded | No API/feed/sitemap; employment/remote INFERRED from page text (must stay null unless structured); large-board pagination unobserved | LV | Large-board pagination proof (`specs/firststage.md`) |
| GoHire | FULL-conditional (every sitemap URL accounted) | none | none recorded | Only GoHire's own board probed — tenant host pattern INFERRED; no listing JSON API | LV | Tenant host-pattern verification on a real tenant board (`specs/gohire.md`) |
| Hireology | FULL-conditional (walk set == sitemap detail-URL set) | none (partner API per-customer, not used) | none recorded | Parent/child duplication; procedural completeness; JSON-LD variance | LV | Dedup parent/child rule (`specs/hireology.md`) |
| PageUp | PARTIAL-provisional (FULL only with two consistent passes; Clinch feed FULL when available) | none (REST OAuth2+keys not used) | none recorded | No authoritative total; per-tenant template variance | LV (PARTIAL closures) | Two-pass stability proof (`specs/pageup.md`) |
| Recooty | PARTIAL (two-pass sitemap+listing agreement) | none (JSON endpoints need tenant key) | none recorded | Detail-page fetches timed out in verification (host fragility) | LV (PARTIAL closures) | Host-fragility retry/deadline behaviour (`specs/recooty.md`) |
| TriNet | PARTIAL-provisional (FULL only after per-tenant-size pagination validation) | none (HR APIs OAuth, not used) | none recorded | No structured fields (prose only); large-tenant pagination unverified | LV (PARTIAL closures) | Pagination validation per tenant size (`specs/trinet.md`) |
| Artha | FULL-conditional (all jd shards fetched; detail success tracked) | none | none recorded | **Detail 403 for honest UA** — needs a compliant fetch arrangement; stale backfill | DOC/BLK pending arrangement | Unblock: compliant fetch arrangement for detail pages (no UA spoofing/bypass); until then sitemap/shard enumeration only, no content claim (`specs/artha.md`) |
| JBoard.io | FULL-conditional (jobs sitemaps exhausted + 100% detail) | none (API Bearer+X-Team-ID plan-gated, not used) | RSS `/rss/jobs` robots-disallowed on tested board (excluded) | API JSON shape undocumented (not used) | LV | Sitemap route only (`specs/jboardio.md`) |
| Job Boardly | FULL-conditional (sitemap + 100% detail) | none (API Bearer Pro/Ultra, not used) | none recorded | API subdomain not provisioned on tested board; RSS path not found | LV | Sitemap route only (`specs/jobboardly.md`) |
| Jobiqo | FULL-conditional (pager termination + sitemap + 100% detail) | none (Posting API per-source keys, not used) | none recorded | XML export module/partner-gated, URL not discoverable; `employmentType` may be OTHER | LV | OTHER→null+raw honesty (`specs/jobiqo.md`) |
| JobMount | FULL-conditional (displayed totals reached + sitemap set == collected) | none | none recorded | No JSON-LD; template-sensitive HTML; RSS body unverified | LV | Template-sensitivity fixtures (`specs/jobmount.md`) |
| JobBoardHQ | **NOT** (not provable via search; employer enumeration unproven) | none (customer API per directories) | none recorded | **500 cap**; postback pagination; atom/sitemap return HTML shells | LV-extraction only, closures forbidden | Unblock for closures: none on current evidence — employer-enumeration proof would need a new route discovery; ship extraction-only PARTIAL with closures disabled (`specs/jobboardhq.md`) |
| jobboardsoftware.com (Exenzo) | PARTIAL (pagination exhaustion + drift check; no sitemap/total) | none (customer REST/webhooks documented, not used) | none recorded | Indeed feed path unverified; nuxt-link detail links (no href) | LV (PARTIAL closures) | Weak-oracle labelling is permanent unless a total appears (`specs/jobboardsoftwarecom.md`) |
| Nodex | FULL-conditional (sitemap job set == collected AND search total matches) | none (per-tenant `/api/v1` customer, auth unverified) | Query pagination robots-disallowed — sitemap enumeration route | — | LV | Sitemap route only (`specs/nodex.md`) |
| Talenetic | FULL-conditional (pagination exhaustion AND sitemap set == collected) | none | none recorded | Platform attribution of sample board INFERRED (6sense); staging board preview-gated | LV | Attribution confirmation on a second tenant (`specs/talenetic.md`) |

### 3.5 Wave 4 — blocked / probe-first (12)

| Platform | Oracle | Auth | Robots/ToS | Ceiling | Exact unblock path |
|---|---|---|---|---|---|
| BrassRing | NOT (completeness NEVER provable; PARTIAL always, closures forbidden) | Public pages none; TG Jobs API credential/vendor-gated | Session-bound listing + anti-bot posture on XHR family; per-tenant QID fields | BLK | Employer-credentialed TG Jobs API access per tenant, or vendor permission for a compliant enumeration route; detail-HTML-only partial extraction does not become a connector without enumeration proof (`specs/brassring.md`) |
| Kula.ai | NOT PROVABLE from public evidence | **Required:** tenant-issued Bearer token (`job_boards` scope) | — | BLK | Per-employer token integration (each employer issues its own token; JobIndex cannot extract cross-employer data with one token) — becomes a per-tenant credentialed integration, not a public connector; needs Uzair credential-policy decision (`specs/kulaai.md`) |
| Paradox | NOT PROVABLE from public evidence | **Required:** OAuth2 token / API secret per account (403 verified) | — | BLK | Per-account credentials + feed URL (per-account secrets); Paradox usually layers over an underlying ATS — prefer extracting via that ATS connector where one exists (`specs/paradox.md`) |
| Paycor | NOT closure-eligible under robots restriction | CareerHome pages none technically; official API per-legal-entity OAuth | **robots.txt disallows all crawling** | BLK | Documented permission from Paycor/employer to crawl, or per-legal-entity official API activation; `clientId` also undiscoverable without the employer's link (`specs/paycor.md`) |
| Rival (SilkRoad OpenHire) | NOT closure-eligible under robots restriction | none technically; no documented API | **Tenant robots disallow-all** (verified tenant) | BLK | Documented permission per tenant, or a documented public API/feed appearing; ColdFusion params (`company_id`) must be harvested per tenant (`specs/rival.md`) |
| TalentReef | UNPROVEN (design assumes `hits.total` equality) | None for search (anonymous, per bundle + third parties) | — | DOC ceiling | **Probe-first (O2):** production search host `prod-kong.internal.talentreef.com` timed out from research egress; re-probe from alternate egress, validate index name + exact query body + `clientId` resolution live; only a successful search call promotes it to Wave 1a-class (`specs/talentreef.md`) |
| Job Board Fire | Not provable (sitemap 403) | API Enterprise plan; auth scheme not found | Cloudflare 403 incl. sitemap | BLK | Enterprise API access or vendor permission lifting the CF block for an identified JobIndex UA/IP; no anti-bot circumvention (`specs/jobboardfire.md`) |
| JobBoard.io | Not provable from docs (no total documented) | **Enterprise plan + X-Api-Key** | Cloudflare 403 on tested `*.jobboard.io` | BLK | Enterprise API key + documented totals/termination; note legacy boards migrated to Niceboard (covered by Wave 2 Niceboard connector) (`specs/jobboardio.md`) |
| Wiley Madgex | NO (URL set only; content not provable) | Webservices partner/contract-gated; sitemaps none | Detail/category HTML 403; robots unfetchable; sitemap freshness lag | BLK (sitemap-discovery only) | Partner/contract webservices access for content; sitemap-based URL/ID discovery is deployable now but is not a connector (no content, no closures) (`specs/wileymadgex.md`) |
| CareerSiteCloud | none | Customer posting API documented (inbound); public auth unknown | Vendor host blocks fetches | BLK | Identify one public tenant board and re-probe; until a tenant exists there is nothing to extract (`specs/careersitecloud.md`) |
| JobBoard.com | none yet (sitemap route candidate) | none expected; no public API | Feeds robots-disallowed | BLK | Identify + verify one live tenant, then sitemap-route probe (`specs/jobboardcom.md`) |
| eJobBoard | none | unknown; no API docs | — | BLK | **Probe-first (O2):** vendor unreachable from research egress; re-probe from alternate egress and identify a tenant (`specs/ejobboard.md`) |

### 3.6 Implemented-connector interactions (out of -03 scope, coordination only)

- **Comeet — OUT.** Implemented in S7, live **blocked** (no employer publisher token;
  unauthenticated probe → 400 "Token is missing"; FULL only for token runs, DOCUMENTED
  shape). -03 must not count, re-implement, or claim Comeet. Unblock is the standing
  token decision (Phase H U-12), not a -03 wave item (`specs/comeet.md`).
- **Recruitee 2027 token change — OUT, adjacent.** Implemented and live-verified;
  `/api/offers/` becomes token-gated **2027-02-10**; continuity route
  `/api/feeds/offers.xml` must be verified before the deadline (`specs/recruitee.md`).
  That verification is maintenance on an implemented connector. It may *reuse* the Wave 2
  feed template, but it is not -03 scope and needs its own approval; -03 Wave 2 must not
  silently absorb it.
- **SmartRecruiters wrong-identifier risk — OUT, template lesson IN.** Implemented;
  unknown company returns 200 with `totalFound=0` (silent empty-board trap) and the API
  host's robots.txt is `Disallow: /` for `*` (publication-policy decision pending)
  (`specs/smartrecruiters.md`). The connector fix (onboarding page-verification) is
  implemented-connector maintenance. The *pattern* is in -03 scope as a test obligation:
  CSOD (empty-vs-wrong-site), Oracle (wrong-site silent default), Phenom (wrong widgets
  host), Taleo (wrong section) and Workday (wrong site 404/403) all carry the same trap
  family — every -03 connector with a tenant-key must prove "wrong key ≠ empty board"
  before any empty-board FULL claim.

## 4. Wave-level risk summary — honest ceilings

Ceiling counts are **estimated** from spec evidence (verified route + oracle + restrictions);
they are planning bounds, not measured outcomes. "LV" requires the M6 integrated acceptance
(bounded live verification on ≥1 real tenant) to actually pass at implementation time.

| Wave | Platforms | Live-verified ceiling | DOCUMENTED cap | BLOCKED | Dominant risk |
|---|---|---|---|---|---|
| 1a simple APIs | 15 | 15 | 0 | 0 | Undocumented-endpoint drift (Eightfold, JOIN, ApplicantPro core) — contract tests are the gate; Eightfold 10/page cost vs 15s budget |
| 1b enterprise APIs | 7 | 5 (Workday, Oracle, Phenom, CSOD, Taleo) | 2 (UltiPro, Zoho — robots policy decision) | 0 | Facet-split proof past caps; wrong-site/wrong-host traps; two policy-gated live verifications |
| 2 feeds | 9 | 9 | 0 | 0 | Per-tenant feed enablement (Teamtailor, JazzHR, Jobvite); feed rebuild lag inherited by closures (HireBridge, JazzHR) |
| 3 HTML/JSON-LD | 24 | 21 | 2 (Dayforce, Paycom — implementation probes) | 1 pending arrangement (Artha detail 403) | Markup/theme drift; weak oracles cap closures at PARTIAL for ~9 platforms; JobBoardHQ closures permanently forbidden on current evidence |
| 4 blocked/probe-first | 12 | 0 | 1 (TalentReef, probe-pending) | 11 | No compliant public route; unblocks are external (permission, credentials, tenant identification) |
| **Total** | **67** | **50** | **5** | **11 + 1 pending arrangement** | — |

Closure-eligibility honesty (M4) inside the LV ceiling: of the 50 LV-ceiling platforms,
~14 cap at PARTIAL closures permanently on current oracles (HiBob, Gem, Zoho-class
no-total APIs; HiringThing, HireBridge feed-lag; Freshteam, Paylocity, Avature, CareerPlug,
PageUp, Recooty, TriNet, Exenzo weak-oracle HTML) and 1 (JobBoardHQ) forbids closures
outright. "Live-verified" must therefore always be reported with its oracle class; a
platform count of "implemented" without the FULL/PARTIAL/NOT split would overclaim.

Discovery-wave view of the same ceilings (**estimated**, reconciles exactly): S8 = 5 LV +
1 DOC (Zoho); S10 = 7 LV + 1 BLK (BrassRing); S11 = 4 LV + 3 DOC (Dayforce, Paycom,
UltiPro); S12 = 13 LV + 1 pending arrangement (Artha) + 6 BLK (CareerSiteCloud,
eJobBoard, JobBoard.com, Job Board Fire, JobBoard.io, Wiley Madgex); S13 = 21 LV + 1 DOC
(TalentReef) + 4 BLK (Kula, Paradox, Paycor, Rival). Sum: 50 LV + 5 DOC + 1 pending + 11
BLK = 67. Note S13's probe-first design produced the largest LV count (21) — the C3
registry pessimism, not platform difficulty, was the binding constraint.

## 5. Skipped / not checked, and risks

Skipped or not checked:
- No live platform requests were made (per task bounds); every platform fact is grounded
  in the 2026-12-07 discovery evidence. Endpoint liveness today is **not measured** —
  undocumented endpoints (Eightfold, Dover, ApplicantPro, JOIN, GoHire tenant pattern,
  Workday CXS) may have drifted since 2026-12-07.
- Spec files were read for closure-eligibility, oracle and blocker lines; full 18-item
  dossiers (`platforms/<key>.md`) were sampled via the matrix, not re-read end-to-end for
  all 67. Field-level mapping quality is workstream D1/D3 territory, not verified here.
- Tenant counts per platform (how many real tenants exist to verify against) are **not
  measured**; LV ceilings assume ≥1 reachable real tenant per platform, which discovery
  samples support for verified routes but tenant *discovery* cost (Polymer, Paylocity
  GUID, Zoho pagename, Jobvite companyEId) is unpriced.
- Rate-limit behaviour under the -01 limiter (Track B) is not assessed here; per-platform
  published limits are in the matrix `rate_limits` column and specs.

Risks the coordinator must carry into the final prompt:
- The robots/ToS policy decision (Zoho, UltiPro, Paycom probe scope; SmartRecruiters
  API host already pending) gates 2 of 7 Wave 1b live verifications — Wave 1b's honest
  promise before that decision is 5 LV + 2 DOCUMENTED, not 7 LV.
- Eightfold's 10/page pagination on large tenants may exceed the 15s task budget even
  with deadline deferral; its LV claim needs a large-tenant measurement, not the sample
  tenant alone.
- Feed-lag closures (HireBridge, JazzHR) and PARTIAL-oracle platforms must never be
  reported as FULL; the coverage registry needs the oracle class per connector from day
  one (M4/M6).
- Wave 4's 12 BLOCKED entries are registry/documentation deliverables only; counting them
  as "implemented" in any coverage headline would repeat the registry-vs-connector
  confusion corrected on 2026-12-06.
