# D6 — Enterprise ATS + Restricted/Unverified Preparation (JI-PROMPT-2026-12-08-07)

Research/preparation only: no code, no live requests, no pushes, no bypass
designs. Feeds D1 (Wave 1b implementation candidates) and Wave 4 registry
work. Sources: discovery specs (`platform-api-discovery-2026-12-07/specs/`,
cited per claim), `WAVES_FEASIBILITY.md` §§2–3, review M4/M5/U-D3/U-D4,
Track B Gate 1B contract parameters, Track C contract v1 (DEP-C-16 frozen
10-field set). Skills @ponytail, @karpathy-guidelines,
@evidence_labelled_engineering_reports — all available, read first.

## Verdict summary

| Question | Verdict |
|---|---|
| Enterprise facet-partition proof designs (Workday, Oracle, Phenom) | **pass** as designs — partition keys, sum reconciliation and cap arithmetic are spec-grounded; execution proof **not measured** (no implementation yet) |
| Session/bootstrap designs (CSOD JWT, Taleo session, Phenom widgets host) within A21–A24 + Gate 1B domains | **partial** — designs fit the shared infra; host-attribution/redirect/cooldown verification is an implementation-time obligation, **not measured** |
| Wrong-identifier test obligation (SmartRecruiters trap generalised) | **pass** as test design — trap confirmed in Oracle + CSOD + Phenom specs independently |
| Zoho / UltiPro live-verified ceiling | **blocked** on Uzair robots decision U-D3 (DOCUMENTED ceiling until decided) |
| Wave 4 fail-closed registry design (12 platforms) | **pass** as design — one template, per-platform unblock path + owner; no extraction code path enabled |
| O2 alternate-egress probe (TalentReef, eJobBoard) | **blocked** — procedure defined; execution requires Uzair authorization |

Single next action: Uzair's U-D3 robots decision (Zoho JSON path, UltiPro
search path) determines whether Wave 1b promises 5 or 7 live-verified
platforms; the other five enterprise designs need no external decision.

## 1. Shared facet-partition completeness architecture

One proof pattern serves Workday, Oracle and Phenom (ponytail: build once,
parameterise). Taleo and CSOD use sibling patterns (§2.4–2.5).

**Proof skeleton (all three):**

1. **Freeze the oracle total** from the first response (`total` /
   `TotalJobsCount` / `totalHits`). Later totals are drift signals, never
   silently adopted.
2. **Choose a partition facet** whose values are (a) mutually exclusive,
   (b) jointly exhaustive, (c) each with a reported count. Candidate keys in
   preference order: category/function → country → location/state →
   job type. A facet whose value counts do not sum to the frozen total is
   rejected as a partition key (overlap or missing bucket, e.g. jobs with
   no category — the "unassigned" bucket must be explicit or the facet is
   unusable).
3. **Walk each bucket** with the facet filter applied; per-bucket walk
   terminates on its own count oracle (bucket total reached or empty page).
   If a bucket itself hits the platform cap, recurse with a second facet
   (depth ≤2 by design; deeper recursion = INCOMPLETE, recorded).
4. **Reconcile three ways:** (i) Σ bucket counts == frozen total;
   (ii) |union of unique IDs| == frozen total; (iii) a second, independent
   partition facet reproduces the same union size. Any failure → INCOMPLETE,
   no closures (M4).
5. **Overlap/dedup:** dedup by stable external ID across buckets (a job in
   two facet values — e.g. multi-location — appears once in the union but
   inflates Σ counts; reconciliation (ii) catches it: if Σ counts > frozen
   total, the facet is non-exclusive and must be replaced, not "corrected"
   by dedup alone). Duplicate ID with conflicting payload → INCOMPLETE
   (engine precedent).
6. **Drift:** total changes mid-walk → one full re-walk permitted; second
   drift → INCOMPLETE. Wrap-around duplicates (same ID reappearing after
   the cap offset) → INCOMPLETE.
7. **Cap arithmetic (acceptance numbers):** Workday cap 2,000 with page
   size 20 → ≥100 pages/bucket-walk at cap; bucket count must be <2,000
   strictly (bucket total == 2,000 is indistinguishable from truncation —
   recurse). Oracle cap 10,000, page size 100 → ≥100 pages; same strict
   inequality. Phenom: no documented cap, but `totalHits` instability is
   the failure mode — facet-sum cross-check substitutes for cap arithmetic.

**Session/bootstrap under A21–A24 + Gate 1B (all enterprise platforms):**

- Every request — bootstrap, listing, detail — reserves through the Gate
  1B multi-domain limiter (source/host/platform/shared). Bootstrap hosts
  differ from API hosts on CSOD (tenant host → regional cloud host) and
  Phenom (page host vs widgets host): **host attribution is per actual
  request host**, so bootstrap traffic charges the bootstrap host's domain,
  API traffic the API host's; the platform domain caps the sum. Redirects
  re-attribute to the redirect target host and are bounded (A23: no
  credential/header carry across origins — CSOD's Bearer JWT must never
  follow a redirect to a different origin).
- A21 response-byte/decompression caps apply to bootstrap pages too (CSOD
  home HTML, Taleo ftl pages, Phenom job pages are the large ones); A22
  parser-depth bounds apply to embedded-JSON extraction (`csod.context`,
  Taleo `initialHistory`, Phenom JSON-LD) — parse via bounded parsers,
  fail as `ConnectorParseError` on depth/shape violation.
- A24: bootstrap tokens/cookies are never logged or persisted (CSOD JWT:
  in-memory per run, re-bootstrap on 401 once; Taleo session jar:
  host-scoped, discarded at run end). DNS-rebinding guard validates actual
  connection destinations incl. redirect targets (regional cloud hosts are
  discovered at runtime — validate against the platform's host pattern,
  never trust an arbitrary bootstrap-supplied URL: CSOD `endpoints.cloud`
  must match `*.csod.com` regional pattern or the run fails closed).
- Cooldowns: a 429/challenge on any host in the chain cools the platform
  domain, not just that host (shared-cooldown rule); retries re-reserve
  against quota domains (Gate 1B retry-path verification).

**Wrong-identifier test obligation (generalised SmartRecruiters trap):**
SmartRecruiters returns `totalFound:0` for unknown identifiers
(`specs/smartrecruiters.md` §2). The same trap class is spec-confirmed on
Oracle (unknown `siteNumber` silently serves a default site's jobs),
CSOD (unvalidated zero = indeterminate), Phenom (wrong widgets host →
`totalHits=0` while page shows jobs) and Workday (wrong site 404/403 —
the benign variant). Every enterprise connector therefore carries:
(T1) tenant-validation test — a deliberately wrong tenant key must produce
INDETERMINATE/onboarding-error, never an empty board; (T2) empty-board
test only on a page-verified tenant; (T3) plausibility assertion on first
page (company/title coherence vs registry name) before any completeness
claim. These are A1/A5 acceptance tests, offline-fixture based.

## 2. Scope A — enterprise platforms (Wave 1b)

### 2.1 Workday (CXS facet-split >2,000) — `specs/workday.md`

- **Proof design:** freeze `total`; if <2,000 walk offsets step 20; else
  partition by page-1 facet (category first), recurse once if a bucket
  total == 2,000; completeness = |union| == facet-sum S, with S reproduced
  by ≥2 independent facets. Dedup by `jobReqId`/`externalPath`.
- **Session/bootstrap:** none (stateless POST/GET); Origin/Referer headers
  required by some deployments — sent always (spec-verified). Host
  attribution: single host per tenant (`{tenant}.{wdN}.myworkdayjobs.com`);
  `myworkdaysite.com` variant is a distinct host domain — registry records
  which variant a tenant uses; never mix variants in one run.
- **Wrong-identifier:** wrong site → 404/403 (fail-closed by nature);
  T1 test still required (assert non-200 ≠ empty).
- **Drift risk: high** — CXS undocumented (shape-change risk). Mandatory
  A15 schema-drift contract test pinning consumed fields (`total`,
  `jobPostings[].externalPath`, `bulletFields`, facet structure,
  `jobPostingInfo.*`); `postedOn` relative text never parsed as date.
- **Detail cost:** description/dates/type are detail-only → detail-required,
  1+N fetches; convergence ⌈N/20⌉ runs (estimated).
- **Tenant evidence basis:** discovery sample tenant facet sums measured
  2,667 (D2 §2.3) — facet-split path exercised in discovery (**pass** as
  basis; implementation proof **not measured**).
- **DEP-C-16 draft:** availability=detail-required; format=HTML
  (`jobDescription`); detail_fetch_route=CXS GET detail; budget_class=high
  (1+N, large tenants); rate_domain=host+platform; state_mapping: detail
  404→permanent, 5xx→transient; languages=per-tenant (detail text);
  stability=content hash of `jobDescription`; permission_basis=M23 class
  pending F ack; coverage_claim_basis=facet-sum proof.

### 2.2 Oracle Recruiting (facet-split >10,000) — `specs/oraclerecruiting.md`

- **Proof design:** validate `siteNumber` via `recruitingCESites` first
  (mandatory); freeze `TotalJobsCount`; ≤10,000 walk offsets; else
  partition by category facet (`facetsList=CATEGORIES`), recurse with a
  second facet if a bucket == 10,000; completeness = |union| ==
  `TotalJobsCount`, re-read total at end (drift → re-walk once or
  INCOMPLETE).
- **Session/bootstrap:** none (GET-only public CE resources). Host
  attribution: single origin host per tenant; branded domains resolved to
  the `hcmRestApi` origin at onboarding and pinned in the registry.
- **Wrong-identifier: highest risk in 1b** — unknown site returns 200 with
  a default site's jobs (spec DOCUMENTED trap). T1 test is the acceptance
  gate: wrong site must be caught by the `recruitingCESites` validation
  before any listing is trusted; plausibility assertion (LegalEmployer vs
  registry) as second line.
- **Drift risk: medium** — CE resources are a documented family, but the
  detail resource was connection-reset twice from discovery egress
  (**not measured** end-to-end); detail verification from implementation
  egress is a Wave 1b entry task. Listing-only degradation: records
  flagged `description_missing`, listing completeness unaffected.
- **DEP-C-16 draft:** availability=detail-required (list
  `ShortDescriptionStr` often empty, VERIFIED); format=HTML (three
  External*Str fields); route=`recruitingCEJobRequisitionDetails`;
  budget_class=high; rate_domain=host+platform; state_mapping: detail
  reset/5xx→transient (retry next run), detail absent fields→permanent
  for that posting; languages=per-tenant; stability=hash of concatenated
  detail fields; permission_basis=M23 pending; coverage basis=union ==
  TotalJobsCount.

### 2.3 Phenom People (facet sums + geo guard) — `specs/phenompeople.md`

- **Proof design:** freeze `totalHits`; walk `from`/`size` (size 100);
  completeness = |unique jobId| == `totalHits` **and** country facet counts
  sum == `totalHits` **and** `totalHits` stable across pages. Unstable
  total → country-split union (partition by country facet); still unstable
  → INCOMPLETE.
- **Geo guard:** always send `global:true`; the facet-sum cross-check is
  the geo-personalization detector (personalized result sets break the
  sum). A run whose facet sum ≠ totalHits is INCOMPLETE, never "close
  enough".
- **Session/bootstrap:** widgets-host discovery is the bootstrap: page host
  may differ from widgets host (spec DOCUMENTED Cisco/Splunk). Onboarding
  probes both, pins the working widgets host; runtime never guesses.
  Host attribution: widgets host and job-page host are separate domains
  when they differ.
- **Wrong-identifier:** `totalHits=0` on a host whose page shows jobs =
  wrong widgets host (T1: zero is INDETERMINATE until both host variants
  probed at onboarding).
- **Cross-ATS dedup duty:** `applyUrl` points to the downstream ATS
  (Workday/SF…); where that ATS connector also covers the employer, the
  downstream ATS is system of record, Phenom is discovery layer —
  ingestion dedup clusters occurrences; Phenom must not double-claim
  coverage. Record downstream-ATS hint in the evidence pack.
- **Drift risk: medium** — `/widgets` is a public-but-undocumented surface;
  A15 contract test on `refineSearch` shape.
- **DEP-C-16 draft:** availability=detail-required (listing has teaser
  only); format=HTML in JSON-LD; route=job-page JSON-LD (or downstream ATS
  detail); budget_class=high; rate_domain=widgets-host + page-host +
  platform; state_mapping: JSON-LD absent→transient once, then permanent;
  languages=per-tenant (`lang` field); stability=hash of JSON-LD
  description; permission_basis=M23 pending; coverage basis=totalHits +
  facet-sum.

### 2.4 CSOD (anon-JWT bootstrap) — `specs/csod.md`

- **Proof design:** no facet-split needed (no cap documented); total-oracle:
  walk pages of 25 until unique `requisitionId` count == `totalCount`,
  with `siteId` validated against a known requisition URL before any
  empty-board claim. `totalCount` drift mid-walk → INCOMPLETE.
- **Session/bootstrap:** two-step — GET careersite home → parse
  `csod.context` {JWT, regional cloud base, culture} → POST search with
  Bearer. A21–A24 specifics: cloud base validated against regional
  `*.csod.com` pattern (bootstrap-supplied URL never trusted blindly);
  JWT in-memory only, re-bootstrap once on 401, never logged (A24);
  Bearer never follows cross-origin redirects (A23). Host attribution:
  bootstrap charges tenant host, search charges cloud host, platform
  domain caps both. **Robots crawl-delay 10 s on csod.com hosts
  (VERIFIED)** — limiter floor for CSOD domains is 0.1 rps, overriding
  the 0.5 rps default; large tenants are slow by design (~7 min/1,000
  jobs minimum, estimated from spec arithmetic) — deadline/deferral
  counters (A13/A20) carry the proof, not speed.
- **Wrong-identifier:** unvalidated zero = INDETERMINATE (T1/T2 as §1).
- **Drift risk: medium** — token claims (`rtxls` scope) verified; tenant-
  host variant endpoint exists on some player versions — connector pins
  the cloud route, variant is a spec amendment if ever needed.
- **DEP-C-16 draft:** availability=listing-inline (`externalDescription`
  in search response, VERIFIED) → detail budget class **zero** (detail
  endpoint optional, only on missing/truncated description);
  format=plain text or HTML variant; route=n/a (optional jobDetails);
  rate_domain=tenant-host + cloud-host + platform (10 s floor);
  state_mapping: description missing→transient (detail fetch), still
  missing→permanent; languages=cultureName from bootstrap;
  stability=hash of externalDescription; permission_basis=M23 pending;
  coverage basis=totalCount with validated siteId.

### 2.5 Taleo (session REST + sitemap-union) — `specs/taleo.md`

- **Proof design:** sitemap-union, not facet-split. `posting_set =
  search_ids ∪ sitemap_ids`; completeness = sitemap 200/well-formed
  **and** every sitemap ID detail-resolved. `totalCount` is unreliable
  and is never an oracle (spec explicit). Search walk terminates on
  empty-streak ≥2 past expected pages; sitemap is the completeness
  backbone, search supplies fields.
- **Session/bootstrap:** GET `jobsearch.ftl` (cookies + scrape
  `portalNo`) → POST `searchjobs` with session jar + mandatory
  `tz`/`tzname` headers. A21–A24: cookie jar host-scoped, discarded per
  run; `portalNo` scrape failure = hard fail (never guess); pinned UA
  (column sets vary by UA — parse columns by section config, fail closed
  if title column unidentifiable). Host attribution: single tenant host;
  per-host sessions serialized (limiter concurrency 1 already enforces).
- **Wrong-identifier:** wrong section 404s/redirects (fail-closed);
  empty = sitemap 0 locs + search 0 on a verified section.
- **Drift risk: medium-high** — per-section column configuration is
  tenant-designed; onboarding profiles columns from one page + ftl
  headers. TBE variant (`{slug}.tbe.taleo.net`) is a separate adapter —
  **decision needed** (in 1b scope or deferred; recommend deferred,
  recorded per tenant).
- **Tenant evidence basis:** HDR tenant verified (~1,854–2,159 jobs);
  jacobs tenant blocks datacenter egress (connection resets) — per-tenant
  BLOCKED labelling precedent.
- **DEP-C-16 draft:** availability=detail-required; format=HTML
  (`initialHistory` decode); route=`jobdetail.ftl`; budget_class=high
  (every sitemap ID detail-resolved); rate_domain=host+platform;
  state_mapping: detail decode failure→transient, sitemap ID
  unresolvable→permanent + run INCOMPLETE; languages=`lang` param;
  stability=hash of decoded description; permission_basis=M23 pending;
  coverage basis=sitemap-union.

### 2.6 Zoho Recruit (robots-gated) — `specs/zohorecruit.md`

- **Proof design:** no total oracle exists (single-response list, no
  paging params — extras rejected). Completeness = well-formed JSON +
  `info.page_name` match + HTML job-count cross-check on the
  robots-allowed `/jobs/{pagename}` surface. Ceiling **PARTIAL**
  permanently (M4): absence in one run never closes jobs.
- **Robots gate (U-D3):** robots disallows the JSON path (Allow covers
  `/jobs/*` only). Live verification beyond spec samples is **blocked**
  until Uzair's policy decision. Two compliant routes if decided:
  (a) policy permits the public JSON endpoint as the site's own public
  read surface; (b) HTML-route connector on `/jobs/*` with the JSON used
  only as count cross-check where permitted. Design work proceeds;
  no live label above DOCUMENTED until decided.
- **Wrong-identifier:** `pagename` not guessable; `info.page_name`
  echo is the validation (mismatch = INDETERMINATE).
- **DEP-C-16 draft:** availability=listing-inline (`Job_Description` in
  list, VERIFIED); format=HTML; route=detail `/{id}` optional (apply URL
  `$appy_url`); budget_class=low (detail only for apply URL enrichment);
  rate_domain=tenant host; state_mapping: n/a-inline; languages=per
  tenant; stability=hash of Job_Description; permission_basis=M23
  pending + robots decision ref; coverage basis=PARTIAL (page_name +
  HTML count).

### 2.7 UltiPro / UKG (robots-gated) — `specs/ultipro.md`

- **Proof design:** total-oracle — Skip/Top walk until unique Ids ==
  `totalCount` (FULL on API completeness). Closures stay disabled until
  route approval is recorded (spec explicit).
- **Robots gate (U-D3):** robots disallows the JobBoardView search path.
  Same decision shape as Zoho; DOCUMENTED ceiling until decided. The
  search POST is the board's own read-only request (WS-F POST-path
  review applies: read-only semantics verified in spec; retries only
  with that verification recorded).
- **Variant risk:** legacy WebForms generation coexists (discriminator:
  UUID in path); legacy tenants need a separate HTML connector —
  out of 1b v1 scope, flagged per tenant at onboarding.
- **Field honesty traps:** `JobLocationType` is NOT a reliable remote
  flag (measured mismatch — derive remote from text or null);
  `CompensationAmount` period ambiguous (label inferred); detail missing
  embedded object = closed-job signal (INFERRED — treat as incomplete
  detail, never board incompleteness).
- **DEP-C-16 draft:** availability=detail-required (list has
  BriefDescription only); format=HTML; route=`OpportunityDetail`
  embedded JSON; budget_class=high; rate_domain=host+platform;
  state_mapping: missing embedded object→permanent (closed), 5xx→
  transient; languages=per tenant; stability=hash of detail
  Description; permission_basis=M23 pending + robots decision ref;
  coverage basis=totalCount (closures gated on route approval).

### 2.8 Sequencing inside Wave 1b

1. **Workday** — facet-split template first (cap arithmetic + two-facet
   cross-check proven here, reused by Oracle/Phenom).
2. **Oracle** — reuses partition walk; adds sites-validation + detail
   re-verification from implementation egress.
3. **Phenom** — reuses facet-sum reconciliation; adds geo guard +
   cross-ATS dedup duty.
4. **CSOD** — bootstrap template (JWT lifecycle, 10 s limiter floor,
   listing-inline zero detail budget).
5. **Taleo** — session + sitemap-union template (most tenant-configured;
   last).
6. **Zoho / UltiPro** — build-ready designs; live labels and closures
   gated on U-D3. If U-D3 is undecided at wave start, they ship as
   DOCUMENTED (implemented + fixture-tested) or defer to a 1b-follow-up
   — Uzair's call at the wave gate, not an implementation blocker for
   the other five.

Honest 1b promise: 5 live-verified + 2 DOCUMENTED until U-D3; 7
live-verified only after it (UltiPro FULL closures additionally need
route approval recorded; Zoho stays PARTIAL regardless).

## 3. Scope B — restricted/unverified (Wave 4)

### 3.1 Fail-closed registry entry design (one template, 12 entries)

No connector module is registered for these platforms (registry.py
explicit registration is for implemented connectors only; Comeet's
implemented-but-blocked state is a different precedent and does not
apply). Each Wave 4 platform gets a **blocked registry record** alongside
its `docs/platforms.md` seed row (coverage state stays `outstanding`;
only a coverage migration with fixture-backed tests may move it):

```text
platform_key, display_name
state: BLOCKED
blocker_class: robots | auth | restricted | no-method | unverified
blocker_evidence: [spec path, sample paths, probe dates]
unblock_path: exact condition that changes the label
unblock_owner: uzair-policy | publisher-token | vendor-agreement |
               alternate-egress | employer-credential | none-known
closure_eligible: false
extraction_enabled: false
label_change_evidence: what must be observed (and recorded) to reclassify
next_review: trigger event (policy decision, token receipt, probe result)
```

Rules: no extraction code path enabled; no live probing beyond what the
unblock path names; a label change requires new recorded evidence + a
spec amendment, never an assumption; PARTIAL detail-only access (BrassRing,
Wiley Madgex discovery) does not become a connector without an enumeration
proof.

### 3.2 Per-platform records

| Platform | Class | Unblock path (exact) | Owner | Label-change evidence |
|---|---|---|---|---|
| BrassRing | restricted | Employer-credentialed TG Jobs API (XML/RSS) per tenant, or vendor permission for a compliant enumeration route | employer-credential / vendor-agreement | Credentialed feed returning enumerable job set + completeness semantics; detail-only HTML stays PARTIAL, closures forbidden (`specs/brassring.md`) |
| Paycor | robots | Documented permission to crawl, or per-legal-entity official API activation (OAuth + subscription key) | uzair-policy (permission request) / employer-credential | Permission record or activated API credentials + tenant `clientId` from employer link (`specs/paycor.md`) |
| Rival (SilkRoad) | robots | Documented permission to crawl tenant hosts | uzair-policy | Permission record per tenant host; no API exists to fall back on (`specs/rival.md`) |
| Job Board Fire | restricted | Board-owner allowlisted egress/UA, or Enterprise API agreement (docs obtained from vendor, never guessed) | vendor-agreement | Access probe 200 on sitemap + detail JSON-LD re-verified on first accessible board (`specs/jobboardfire.md`) |
| Wiley Madgex | restricted | Allowlisted access or Madgex partner webservice agreement. Sitemap discovery (URL/ID only) is deployable now — no content, no closures | vendor-agreement | Tenant detail probe 200 → field re-verification; until then discovery-only mode with per-cycle detail probe (`specs/wileymadgex.md`) |
| Kula.ai | auth | Per-employer `job_boards`-scoped token — becomes per-tenant credentialed integration, not a public connector | publisher-token (per employer) + Uzair credential-policy decision | Live token integration test proving pagination + completeness (`specs/kulaai.md`) |
| Paradox | auth | Per-account OAuth/feed URL (per-account secrets); usually layers over an underlying ATS — prefer that ATS connector | publisher-token (per account) | Account feed access + completeness validation; or coverage via underlying ATS connector (`specs/paradox.md`) |
| JobBoard.io | auth | Enterprise API key per board; public HTML route Cloudflare-challenged (probe-gated only) | publisher-token | Keyed tenant integration verifying total field + status=all reconciliation (`specs/jobboardio.md`) |
| CareerSiteCloud | no-method | Identify a real tenant host and probe it (robots → listing route → totals) | alternate-egress / tenant discovery | Verified tenant listing surface with completeness proof (`specs/careersitecloud.md`) |
| JobBoard.com | no-method | Probe a live tenant (sitemap enumeration is the candidate proof route) | tenant discovery | Tenant sitemap set == collected set demonstration (`specs/jobboardcom.md`) |
| eJobBoard | no-method | O2 alternate-egress probe (§3.3) | alternate-egress (Uzair-authorized) | Reachable tenant host + robots + listing/detail pattern (`specs/ejobboard.md`) |
| TalentReef | unverified | O2 alternate-egress probe (§3.3) | alternate-egress (Uzair-authorized) | Successful `_search` call end-to-end: index name, query body, `hits.total` equality (`specs/talentreef.md`) |

### 3.3 O2 probe procedure — TalentReef + eJobBoard (procedure only)

Execution is gated on Uzair's authorization; this section defines the
procedure so authorization is a single decision. No CAPTCHA solving, no
UA spoofing, no anti-bot bypass at any step.

**Preconditions:** Uzair authorizes alternate-egress probing; egress
identity recorded (what network identity the probe presents — it must
remain honestly identifiable as JobIndex research; "alternate egress"
means a different network path, never a disguised identity).

**TalentReef probe (bounded):**
1. robots.txt on `apply.jobappnetwork.com` + search host; record reading.
2. One tenant page GET (`apply.jobappnetwork.com/{known-slug}` from spec
   samples) — confirm SPA shell + bundle markers (≤3 requests).
3. One `_search` POST with the bundle-derived query shape (external-only
   filter mandatory — internal postings exist in the index and must never
   be ingested), size ≤5. Success = 200 + `hits.total.value` present.
4. If success: one `search_after` page 2 to confirm cursor semantics;
   record index name, exact query body, field map deltas vs spec.
5. Stop conditions: timeout/403/challenge → record, stop (no retry
   storm; one retry max on transient 5xx). Budget: ≤10 requests total.
6. Evidence pack: request ledger, robots snapshot hash, response hashes
   (sanitized), verdict: verified-route / still-unreachable / blocked.

**eJobBoard probe (bounded):**
1. Identify one live tenant host from vendor example sites/customer
   references (public sources only).
2. robots.txt fetch; if unreachable from alternate egress too, record
   and stop — platform stays no-method.
3. Listing route discovery (≤5 requests): sitemap, `/jobs/`-style
   routes, JSON-LD presence on one detail page.
4. Budget: ≤10 requests. Same stop conditions and evidence pack shape.

**Label outcomes:** probe success reclassifies the platform to
probe-verified (spec amendment + Wave 3/4 re-planning); probe failure
leaves BLOCKED with refreshed evidence and date. Neither outcome
authorizes a connector by itself — implementation still needs its wave
prompt.

## 4. Decisions tabled for Uzair

- **U-D3 (robots):** Zoho JSON path + UltiPro search path policy —
  gates 1b's 5-vs-7 live-verified promise and UltiPro closures.
- **U-D4 (tokens):** Kula/Paradox/JobBoard.io per-tenant credential
  policy — recommend: no credentialed integrations in -03 scope;
  Paradox covered via underlying ATS where one exists.
- **TBE variant:** Taleo TBE tenants — recommend deferred (separate
  adapter decision), recorded per tenant.
- **O2 authorization:** TalentReef + eJobBoard alternate-egress probe
  (§3.3) — single bounded authorization.

## Skipped / not checked

- No live requests made; all endpoint behaviour is discovery evidence
  dated 2026-12-07 (drift **not measured** — each wave's bounded live
  check re-proves).
- Oracle detail endpoint end-to-end (blocked in discovery egress;
  re-verification is a 1b entry task, designed in §2.2).
- Per-tenant column/QID profiling (Taleo, BrassRing) — onboarding-time
  work, designed but not executed.
- Tenant counts / discovery cost per enterprise platform (unpriced).
- Facet availability per tenant (which partition facets a given tenant
  actually exposes) — implementation-time discovery within the §1
  selection criteria.

## Risks

- Workday CXS shape change (undocumented) — mitigated by A15 contract
  tests + two-facet cross-check, not eliminated.
- Facet non-exclusivity discovered late (multi-location jobs inflating
  Σ counts) — §1 reconciliation (ii) is designed to catch it; a tenant
  with no exclusive facet caps at PARTIAL.
- CSOD 10 s crawl-delay vs 15 s task budget: large tenants rely on
  deferral counters + resumable pagination (A13/A20); the benchmark
  bound must be proven on a large tenant, **not measured** yet.
- Phenom geo-personalization may vary by egress geography — facet-sum
  guard detects it; a tenant that personalizes despite `global:true`
  caps at PARTIAL.
- Oracle detail egress blocking may recur from implementation egress —
  listing-only degradation path is designed; description coverage for
  Oracle tenants is **not measured** until re-verified.
