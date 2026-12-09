# Track D — 78-Platform Coverage Matrix (authoritative)

Prepared 2026-12-09 under JI-PROMPT-2026-12-09-03 and the closure
directive §6–7. Sources: `src/jobindex/connectors/registry.py`
(66 registered keys), `docs/coverage.md`, `docs/platforms.md`,
`docs/track-d/error_register.json` (187 entries, ERR-D-2026-001…187
after final reconciliation; ERR-176…187 allocated during final
registration/regression/closure are cross-referenced here where they
attach to a platform), and the team evidence packs under
`integration/evidence/` (remaining67-wave1b-2026-12-08/,
wave2-2026-12-09/, comprehensive-2026-12-09/).

## How to read this matrix

Every cell is evidence-labelled: **pass** (measured under the named
conditions), **partial** (measured, bounded short of the full claim),
**blocked** (measured restriction), **not measured**. Listing and
detail live verification are separate verdicts; no partial route is
counted twice. "Completeness" is the connector's declared class
(`Completeness.FULL` / `WINDOWED` in code); "effective verdict" is
what live evidence has actually proven. Closure eligibility is
proof-gated per run for FULL-class connectors (`closure_eligible`
requires FULL **and** a satisfied proof); WINDOWED connectors never
authorize closures. Persistence = local DB-proven (disposable
PG16/PG17, explicit revision 0026; Wave 2/3 registration proof used
one-complete-page stubbed listings — parse/completeness proof rests
on the connector suites). Limiter = DEP-C-16 v1 domains/caps declared
against Track B's contract; integrated limiter verification is a
Step 6 gate, not yet run. Runtime fit = D08-08 production-fit
verdict, separate from probe duration.

Uniform states for **all 78 platforms**: integrated = **no** (Step 6
landing pending), production-activated = **no**, publication
permission = **none**, skill-derivation permission = **none
granted**. All 66 implemented connectors are registered
disabled-by-default; deny-by-default publication is intact.

## Aggregate reconciliation (evidence-derived)

| Count | Value | Basis |
|---|---:|---|
| Total inventory | 78 | 58 ATS + 20 boards (frozen) |
| Addressed | 78 | 66 implemented + 12 BLOCKED dispositions |
| Implemented (registered) | 66 | registry.py keys |
| Fixture-verified | 66 | fixture-backed tests per connector |
| Live listing-verified (pass) | 60 | per-row below |
| Live detail-verified (pass) | 57 | per-row below; +2 partial (Oracle, TriNet) |
| Declared FULL class | 54 | code `Completeness.FULL` |
| Declared WINDOWED class | 12 | code `Completeness.WINDOWED` |
| Effective FULL proof achieved live (≥1 tenant) | 46 | per-row below |
| Effective WINDOWED / PARTIAL | 14 | 10 WINDOWED-class + Dover + HireBridge + Oracle + SAP SF |
| DOCUMENTED (implemented, live ceiling documented) | 5 | eJobSite, Zoho, UltiPro, Paycom, Talenetic |
| Implemented but live-BLOCKED | 1 | Comeet (publisher token) |
| Externally BLOCKED (no connector) | 12 | Wave 4 blocker packs |
| Persistable (local DB-proven) | 66 | registration 85/85 + Wave 1b 17/17 + DEP-D-01 suites |
| Integrated | 0 | Step 6 pending |
| Production-activated | 0 | — |

Partition check: 46 + 14 + 5 + 1 = 66 implemented; 66 + 12 = 78.

## Original 11 (pre-remaining-67 baseline)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Greenhouse (`greenhouse`) | pass | pass | pass (hosted) | pass | FULL / FULL-proven | eligible (proof-gated) | pass | pass (hosted 152 jobs) | declared | pass (production) | 019 | PERF-04 dedup gap (B-owned fix in Phase D; G8 closes on integrated run) |
| Ashby (`ashby`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured (hosted) | — | S7 live-verified 2026-12-07 |
| Breezy HR (`breezyhr`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | S7 live-verified |
| Comeet (`comeet`) | pass | pass | blocked | blocked | FULL class / not measured | not eligible (unproven) | pass (offline) | pass (local, fixture-driven) | declared | not measured | 020 | Unblock: publisher token (operator domain provisioned; token pending, separate authorization) |
| Lever (`leverco`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | S7 live-verified |
| Manatal (`manatal`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | S7 live-verified |
| Personio (`personio`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | S7 live-verified |
| Pinpoint (`pinpoint`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | S7 live-verified |
| Recruitee (`recruitee`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | 021 | 2027 token change outstanding (deferred) |
| SmartRecruiters (`smartrecruiters`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | 022 | Wrong-identifier trap guarded; robots/limiter decisions at Step 6 |
| Workable (`workable`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | S7 live-verified |

## Wave 1a — verified APIs (15)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ADP (`adp`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | JOIN/ADP POST-path sign-off recorded (WS-F) |
| ApplicantPro (`applicantpro`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (shared core, per-fetch accounting) | not measured | — | Shared `/core/jobs/{domainId}` core with iSolvedHire |
| BambooHR (`bamboohr`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | Live-verified locally |
| Eightfold (`eightfoldai`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | 170 | Vanity hosts fail-closed until evidence-supported exact-host policy (Uzair decision retained) |
| eJobSite (`ejobsitesoftwarecom`) | pass | pass | not measured | not measured | FULL class / DOCUMENTED | not eligible | pass (offline) | pass (local, fixture-driven) | declared (self-hosted domains) | not measured | 001, 005, 006, 023 | No real board located within the authorized research scope (not proof none exists). Unblock: real-board sourcing at onboarding |
| Gem (`gemcom`) | pass | pass | pass | pass | WINDOWED / WINDOWED | never | pass | pass (local) | declared | pass (2.693 s measured) | 008 | D8 re-probe live-verified WINDOWED; robots 403 = no robots document published (partial stands) |
| HiBob (`hibob`) | pass | pass | pass | pass (listing-inline measured) | WINDOWED / WINDOWED | never | pass | pass (local) | declared | not measured | 007 | D8 re-probe 312/312 |
| HireHive (`hirehive`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | Live-verified locally |
| iSolvedHire (`isolvedhire`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (shared core) | not measured | — | Shared core with ApplicantPro |
| JobKit (`jobkit`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (self-hosted domains) | not measured | 001, 037 | DEP-D-01 fix verified (board persistence) |
| JOIN (`joincom`) | pass | pass | pass | pass | FULL / FULL-proven (3==3==3) | eligible | pass | pass (local) | declared | not measured | 009 | D8 re-probe FULL; WS-F flip recorded |
| Polymer (`polymer`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | Live-verified locally |
| Rippling (`rippling`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured | — | Live-verified locally |
| Trakstar (`trakstar`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (≤100/5 min per-IP cap) | not measured | 002 | `.recruiterbox.com` suffix defect fixed at Step 6 |
| WP Job Manager (`wpjobmanager`) | pass | pass | pass | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (self-hosted domains) | not measured | 001 | DEP-D-01 fix verified |

## Wave 1b — enterprise APIs (7)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CSOD (`csod`) | pass | pass | pass | pass (listing-inline; detail budget zero) | FULL / FULL-proven | eligible | pass | pass (local) | declared (robots Crawl-delay 10 binding) | partial (tenants ≳50 postings exceed 15 s budget, estimated; deadline-safe) | 012, 035 | Production-fit risk retained; resumable shape at integration |
| Oracle Recruiting (`oraclerecruiting`) | pass | pass | pass | partial (pass CX_1 / fail CX resets) | FULL class / PARTIAL | eligible only on proven routes | pass (sites-validation gate) | pass (local) | declared | partial | 010, 011 | Facet FULL at >10k scale fixture-verified + live partial (Uzair D-3; no further live requests). Separate listing/detail/completeness verdicts maintained |
| Phenom People (`phenompeople`) | pass | pass | pass | pass | FULL / FULL-proven (480/480, 1,724/1,724) | eligible | pass | pass (local) | declared | partial (CVS-scale walk exceeds request budget by design) | 034, 172 | SoR identity matching verified live; host alone never links |
| Taleo (`taleo`) | pass | pass | pass | pass | FULL / FULL-proven (union 2,180) | eligible | pass | pass (local) | declared (25k/day cap) | not measured (hosted) | 013 | Description-stability hash churn — C/D hash-input ruling at Step 6; TBE deferred (Uzair) |
| UltiPro (`ultipro`) | pass | pass | not measured | not measured | WINDOWED / DOCUMENTED | never | pass (offline) | pass (local, fixture-driven) | declared | not measured | — | Unblock: U-D3 route approval → M10 verification → coordinator flip |
| Workday (`workday`) | pass | pass | pass | pass | FULL / FULL-proven (2,655/2,655) | eligible | pass | pass (local) | declared | partial (large tenants: resumable page-per-call streaming is the production shape; detail convergence ⌈N/20⌉ runs, estimated) | — | A24 IP pinning not measured (sandbox synthetic DNS) |
| Zoho Recruit (`zohorecruit`) | pass | pass | not measured | not measured | WINDOWED / DOCUMENTED | never | pass (offline) | pass (local, fixture-driven) | declared | not measured | — | Unblock: U-D3 route approval → M10 verification → coordinator flip |

## Wave 2 — feeds (9)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Dover (`dover`) | pass | pass | pass | pass | FULL class / WINDOWED (Uzair decision) | never on subset evidence | pass (T1 measured) | pass (local) | declared | partial (10–17 s sandbox at 0.5 rps, estimated) | 041–045 | Sitemap is a structural subset of feed at scale (566⊂572); exact equality FULL at small scale only; subset+stability = WINDOWED, never closures |
| HireBridge (`hirebridge`) | pass | pass | pass (116/116, 125/125) | pass (listing-inline) | FULL class / PARTIAL closures | partial (lag-gated) | pass | pass (local) | declared | estimated within 30 s | 046, 049, 051, 055 | Rebuild lag ≤24 h (estimated); lagging enumerations never close |
| HiringThing (`hiringthing`) | pass | pass | pass | pass | WINDOWED / WINDOWED | never | pass (302→403 re-proved) | pass (local) | declared | estimated within 30 s | 047, 050, 053 | Sitemap upgrade route 404 (not measured elsewhere) |
| JazzHR (`jazzhr`) | pass | pass | pass (24/24) | pass (enrichment live) | FULL / FULL-proven | eligible | pass | pass (local) | declared (route-aware domain split) | estimated within 30 s | 048, 052, 056 | Feed-disabled real tenant not measured (fixture-verified) |
| Jobvite (`jobvite`) | pass | pass | pass (270/270) | pass (listing-inline) | FULL / FULL-proven | eligible | pass (wrong-EId T1 measured) | pass (local) | declared | partial (15.4–16.9 s sandbox egress; parse 2.88 s measured; hosted not measured) | 035, 036, 038–040 | Child postings keyed to parent id per feed evidence |
| Niceboard (`niceboard`) | pass | pass | pass (204/204; valid-empty 0/0) | pass (3/3) | FULL / FULL-proven | eligible | pass | pass (local) | declared | pass (bounded) | 059, 062, 065–067 | Variant A range walk fixture-verified only |
| SmartJobBoard (`smartjobboard`) | pass | pass | pass (498/498) | blocked (board challenge ×3) | FULL / FULL-proven (listing) | eligible (listing proof) | pass | pass (local) | declared | pass (bounded) | 057, 061, 062, 065 | Detail DOCUMENTED live; unblock: sample another board at integration or accept fixture-verified detail |
| Teamtailor (`teamtailor`) | pass | pass | pass (19/19, 26/26) | pass (listing-inline) | FULL / FULL-proven | eligible | pass | pass (local) | declared (≤3 polls/day cap) | pass (1.39–2.02 s first page) | 027–033 | Live disabled-feed tenant not measured |
| WeRecruit (`werecruit`) | pass | pass | pass (9/9) | pass (3/3) | FULL / FULL-proven (conditional) | eligible only on complete windows | pass | pass (local) | declared | partial (single-page-board first page 16.37 s > 15 s budget, measured) | 058, 060, 062 | Runtime ceiling retained (Uzair): conditional requests / bounded convergence / resumable enumeration to be investigated; no budget increase. Incomplete windows never close (U-D12, test-proven) |

## Wave 3 — enterprise HTML (D-B, 6)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Avature (`avature`) | pass | pass | pass (299/299) | pass (3/3; JSON-LD leg partial) | FULL / FULL-proven | eligible | pass | pass (local) | declared | not measured (large boards) | 088–092, 100–105 | Second tenant not measured (none in samples) |
| Dayforce (`dayforce`) | pass | pass | pass (102/102) | pass | FULL / FULL-proven (1 tenant) | eligible | pass (wrong-board T1) | pass (local) | declared | pass (bounded) | 037, 065, 068, 070–072, 074–076, 078 | Discovery 403 premise superseded live; ≥2-tenant oracle gate at onboarding; WS-F flip candidate (B review) |
| iCIMS (`icims`) | pass | pass | pass (2,043 reconciled) | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (10,000/day cap) | partial (large-portal walks need resumable streaming; single 15 s run fails, estimated; deadline-safe) | 037, 080, 081, 083, 084, 086, 087 | Churn-overlap dedup fixed + live-verified |
| Paycom (`paycom`) | pass | pass | blocked (enumeration unproven) | pass | FULL class / DOCUMENTED | not eligible | pass (offline) | pass (local, fixture-driven) | declared | not measured | 037, 065, 069, 072–074, 077 | Unblock: tenant with a verifying sitemap at onboarding |
| Paylocity (`paylocity`) | pass | pass | pass (119 reconciled) | pass | FULL / FULL-proven | eligible | pass (wrong-GUID T1) | pass (local) | declared | not measured | 037, 079, 080, 082, 085, 087 | Facet counts may be absent on some tenants (proof then identity-only, fail-closed) |
| SAP SuccessFactors (`sapsuccessfactors`) | pass | pass | pass (RMK 52/52) | pass | FULL class / PARTIAL | eligible on RMK proof only | pass | pass (local) | declared (25/min cap) | not measured | 037, 093–099, 106–108 | CSB route fixture-only (robots-disallowed tenant class fails closed); jobs.sap.com CF 403 blocked, not circumvented |

## Wave 3 — ATS HTML/JSON-LD (D-C, 9)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CareerPlug (`careerplug`) | pass | pass | pass (596, 255) | pass (6/6) | WINDOWED / WINDOWED | never | pass (302-mimic defect fixed) | pass (local) | declared | partial (large-board hosted fit not measured) | 035, 118, 119, 123–125, 129 | Unknown-tenant 302 mimicked empty board — fixed + regression-tested |
| Deel (`deel`) | pass | pass | pass (85/85) | pass (2/2) | FULL / FULL-proven (proof-gated per run) | eligible | pass | pass (local) | declared | pass (bounded) | 072, 110, 111, 113–115 | Second tenant-class FULL proof not measured (unproven tenants fail closed) |
| FirstStage (`firststage`) | pass | pass | pass (4==4, 1==1) | pass (4/4) | FULL / FULL-proven | eligible | pass | pass (local) | declared | pass (bounded) | 120, 121, 123, 124, 126 | — |
| Freshteam (`freshteam`) | pass | pass | pass (46; confirming enumeration identical) | pass (3/3) | WINDOWED / WINDOWED | never | pass | pass (local) | declared (trial 10/min conditional cap) | pass (bounded) | 072, 109, 112, 116, 117 | JSON-LD city/state swap mitigated (listing location wins) |
| GoHire (`gohire`) | pass | pass | pass (2==2) | pass (2/2) | FULL / FULL-proven (partial: 2nd-tenant host inferred) | eligible | pass | pass (local) | declared | pass (bounded) | 122–124, 127, 128 | Second-tenant host pattern not measured |
| Hireology (`hireology`) | pass | pass | pass (500) | pass (3/3) | FULL / FULL-proven (500==500) | eligible | pass | pass (local) | declared | partial (500-posting parent board needs multi-run enrichment convergence) | 072, 123, 130, 137, 140 | Incomplete windows never close |
| PageUp (`pageup`) | pass | pass | pass (19) | pass (3/3) | WINDOWED / WINDOWED | never | pass (instId T1) | pass (local) | declared (quota unpublished; 0.5 rps conservative) | pass (bounded) | 072, 123, 131, 137, 141 | — |
| Recooty (`recooty`) | pass | pass | pass (10) | pass (3/3) | FULL / FULL-proven (10==10) | eligible | pass | pass (local) | declared | pass (bounded) | 072, 123, 132–134, 137, 139 | Rebrand to careerspage.io absorbed |
| TriNet (`trinet`) | pass | pass | pass (validated empty board) | partial (detail-shape probe, labelled) | WINDOWED / WINDOWED | never | pass | pass (local) | declared | not measured (non-empty board) | 072, 123, 135–138 | Sampled board emptied since discovery; second-tenant listing check at integration if sourced; employer attribution preserved verbatim |

## Wave 3 — job boards (D-D, 9)

| Platform (key) | Impl | Fixture | Live listing | Live detail | Completeness / effective | Closures | Tenant validation | Persistence | Limiter | Runtime fit | ERR-D | Limitations / unblock |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Artha (`artha`) | pass | pass | pass (307/307, 206/206 enumeration) | blocked (403 / transport-block) | WINDOWED / WINDOWED, detail DOCUMENTED | never | pass | pass (local) | declared (self-hosted domains) | pass (3 requests/board enumeration) | 037, 148, 151, 152 | Detail 403 never circumvented. Unblock: authorized fetch arrangement for detail route |
| Exenzo (`jobboardsoftwarecom`) | pass | pass | pass (224/224) | pass (3/3) | WINDOWED / WINDOWED (PARTIAL oracle) | never | pass | pass (local) | declared (self-hosted domains) | partial (23 s probe walk; single 15 s run estimated fail at this size, spacing-bound) | 156, 157 | Locales beyond `en` not measured |
| JBoard (`jboardio`) | pass | pass | pass (153 reconciled) | pass (140/140) | FULL / FULL-proven (FULL-at-scale not measured) | eligible | pass | pass (local) | declared (self-hosted domains) | not measured (at scale) | 035, 065, 143, 145, 146 | M10 ceiling bounded the scale proof |
| Job Boardly (`jobboardly`) | pass | pass | pass (22/22) | pass | FULL / FULL-proven | eligible | pass | pass (local) | declared (self-hosted domains) | pass (bounded) | 065, 142, 145, 146 | public_read Accept defect (ERR-035) fixed at context level |
| JobBoardHQ (`jobboardhq`) | pass | pass | pass (extraction-only; top-500 cap confirmed) | pass (3/3) | WINDOWED / NOT closure-eligible (permanent) | never (test-pinned) | pass | pass (local) | declared (self-hosted domains) | pass (bounded) | 154, 155, 157 | Closures permanently disabled; employer-enumeration probe not authorized/run; postback POST gated on WS-F review |
| Jobiqo (`jobiqo`) | pass | pass | pass (dual-oracle 164) | pass (39/40; 1 expired 404 encoded incomplete) | FULL / FULL-proven (oracle-agreement magnitude not measured) | eligible | pass | pass (local) | declared (crawl-delay-10 floor; self-hosted domains) | partial (enumeration re-walk per cursor page; cache proposed) | 035, 065, 142, 144–147 | Expired jobs remain in sitemaps (detail 404 → incomplete, closes nothing) |
| JobMount (`jobmount`) | pass | pass | pass (251==251) | pass (3/3) | FULL / FULL-proven | eligible | pass | pass (local) | declared (self-hosted domains) | partial (FULL walk 162 s at 0.5 rps, estimated; cursor-resumable, closes nothing until complete) | 037, 074, 149, 150, 152 | Template variance partial (single tenant) |
| Nodex (`nodex`) | pass | pass | pass (35==35==35) | pass (3/3) | FULL / FULL-proven | eligible | pass | pass (local) | declared (self-hosted domains) | pass (bounded) | 153, 157 | Query pagination never crawled (robots-honored) |
| Talenetic (`talenetic`) | pass | pass | not measured | not measured | FULL class / DOCUMENTED | not eligible | pass (competitor-fingerprint guard live-rejected misattributed tenant) | pass (local, fixture-driven) | declared (self-hosted domains) | not measured | 037, 074, 147, 150, 152 | Discovery tenant measured Jobiqo-powered (misattribution). Unblock: vendor-confirmed live Talenetic tenant |

## Wave 4 — externally BLOCKED (12, no connector registered)

Blocker packs: `integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/` and `d-e-restricted-b/`. Implementation, fixture, live listing/detail, persistence, integration, activation: **blocked / not measured** for all 12; closure eligibility: never. Separate authorization remains required for credentials, paid services, O2 probes, vendor agreements and new access arrangements.

| Platform | Blocker class | Measured limitation | Exact unblock procedure | ERR-D |
|---|---|---|---|---|
| BrassRing | restricted | Listing enumeration unverified (session XHR timeout; API credential-gated); detail 200 on known jobids only | Employer TG Jobs API credentials or vendor permission → enumerable feed + completeness proof → M10 verification | 158 |
| CareerSiteCloud | no-method | No tenant ever identified | Tenant discovery → bounded probe → proof design | 167 |
| eJobBoard | no-method | Host unreachable; O2 probe gated, not executed | Uzair O2 authorization → D6 §3.3 bounded probe (≤10 requests) | 169 |
| Job Board Fire | restricted | Cloudflare 403 from JobIndex egress (2026-12-07); sitemap reachable only via crawler egress (partial, not JobIndex access) | Allowlisted egress or Enterprise API agreement → M10 access probe | 164 |
| JobBoard.com | no-method | Vendor host empty; no live tenant verified | Tenant discovery → sitemap proof | 168 |
| JobBoard.io | auth | Enterprise keyed API only; public route CF-challenged; sampled tenant decommissioned | Per-board key under U-D4 credential policy → keyed integration test | 165 |
| Kula | auth | All jobs endpoints token-required (401 ERR_TOKEN_MISSING measured) | U-D4 decision + per-employer job_boards token → live token integration test | 159 |
| Paradox | auth | No public jobs endpoint (403); feed is per-account secret | Per-account feed/OAuth, or recorded coverage via underlying ATS connector | 160 |
| Paycor | robots | robots `Disallow: /` | Documented crawl permission or per-legal-entity API activation | 161 |
| Rival | robots | robots `Disallow: /`; no API exists | Documented permission per tenant host (only unblock) | 162 |
| TalentReef | unverified | Search host unreachable (root cause unknown); O2 gated | Uzair O2 authorization → D6 §3.3 bounded probe | 163 |
| Wiley Madgex | restricted | Sitemaps public (URL/ID discovery only); details WAF 403 | Allowlist or partner webservice → detail probe 200 → proof design | 166 |

## Cross-cutting notes

- **Persistence scope honesty:** local DB proofs used stubbed
  one-complete-page listings for the 33 Wave 2/3 platforms
  (registration 85/85: 33 persist, 33 wrong-host rejected, 15
  unvalidated fail-closed) and full connector-driven proofs for
  Wave 1b (17/17). Hosted persistence is not measured; Step 6
  integrated runs + S1 remain the acceptance path.
- **Runtime-fit partials are not hidden:** WeRecruit, Jobvite,
  Dover, CSOD, iCIMS, Hireology, JobMount, Exenzo and large Workday
  tenants carry measured or estimated budget risks above; none is
  claimed production-runtime compatible on probe duration alone
  (D08-08).
- **A24 pinning:** socket-level destination pinning not measured in
  the sandbox (synthetic DNS / DoH validation only) for live probes;
  tracked in the register (ERR-D-2026-024) and the Step 6 §2.6
  matrix.
- **Register linkage:** ERR-D numbers above are suffixes of
  `ERR-D-2026-NNN` in `docs/track-d/error_register.json`. Shared
  entries (001 DEP-D-01, 003 A22, 016 NO_PROXY, 024 A24, 035
  Accept, 037 parsing.py mypy WIP since verified, 065 truncated
  samples, 072 lxml text_content) attach to many platforms; only
  platform-attributed entries are listed per row.
