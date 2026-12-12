# Track D — Permanent Error and Defect Register

Binding register per JI-PROMPT-2026-12-09-03 §7. Machine-readable twin: `error_register.json` (same directory). The two files are generated from one data source and must never diverge — see the sync-check procedure in `README.md`. Resolved errors are never removed; reopened errors keep their permanent ID and resolution history.

## Lifecycle and labels

Lifecycle: `DISCOVERED → TRIAGED → INVESTIGATING → FIXED → VERIFIED → CLOSED`. Alternate states: `BLOCKED`, `DEFERRED`, `EXTERNAL_RESTRICTION`, `NOT_REPRODUCIBLE`, `NOT_MEASURED`. An error is `CLOSED` only after evidence-supported verification. Evidence labels: confirmed / suspected / external restriction / environmental / injected-test / unmeasured risk. Verification words follow the evidence-labelled reporting skill: pass / fail / partial / estimated / not measured / blocked.

## Statistics (2026-12-11 INT-05 (JI-PROMPT-2026-12-11-02))

- Total unique errors: **208**
- Critical/high severity: **47** (high 47, critical 0)
- Open (DISCOVERED/TRIAGED/INVESTIGATING/FIXED): **38**
- Fixed but unverified: **20**
- Verified or closed: **87**
- Reopened: **0**
- Deferred: **7**
- External blockers (EXTERNAL_RESTRICTION + BLOCKED): **27**
- Not measured: **45**
- By status: BLOCKED 11, CLOSED 6, DEFERRED 7, EXTERNAL_RESTRICTION 16, FIXED 20, INVESTIGATING 1, NOT_MEASURED 45, NOT_REPRODUCIBLE 4, TRIAGED 17, VERIFIED 81
- By severity: high 48, low 69, medium 91

## Index

| ID | Title | Platform | Severity | Status | Label |
|---|---|---|---|---|---|
| ERR-D-2026-001 | DEP-D-2026-12-08-01: tenant-host URL policy missing — board platforms fail closed at ingestion | wpjobmanager, jobkit, ejobsitesoftwarecom + all tenant-host platforms | high | VERIFIED | confirmed |
| ERR-D-2026-002 | Trakstar URL-policy suffix defect (.recruiterbox.com) | trakstar | medium | VERIFIED | confirmed |
| ERR-D-2026-003 | A22 parser-depth bounds partial — node/XML/HTML limits enforced post-parse only | all connectors (shared parsing.py) | high | VERIFIED | confirmed |
| ERR-D-2026-004 | D8-E2: _send_bounded gzip double-decode — DecodingError on any gzip upstream | all connectors via ConnectorContext | high | VERIFIED | confirmed |
| ERR-D-2026-005 | D8-E1: eJobSite terminating window without <start>/<end> rejected as parse error | ejobsitesoftwarecom | medium | CLOSED | confirmed |
| ERR-D-2026-006 | D8-E3: eJobSite empty-window fixtures synthetic (carried start/end the live shape omits) | ejobsitesoftwarecom | low | CLOSED | confirmed |
| ERR-D-2026-007 | HiBob workspaceType drift — display strings where connector expected enum (312/312 parse failure) | hibob | high | CLOSED | confirmed |
| ERR-D-2026-008 | Gem GraphQL drift — pinned $boardId: ID! documents rejected live (HTTP 400) | gemcom | high | CLOSED | confirmed |
| ERR-D-2026-009 | JOIN GraphQL + slug-validation drift — PublicJobsInput renamed; slug key absent from live pages | joincom | high | CLOSED | confirmed |
| ERR-D-2026-010 | Oracle facet FULL proof at >10,000 scale not measured live (drift consumed request ceiling) | oraclerecruiting | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-011 | Oracle detail endpoint connection resets on CX site (pass on CX_1) | oraclerecruiting | medium | EXTERNAL_RESTRICTION | suspected |
| ERR-D-2026-012 | CSOD crawl-delay 10 vs 15 s production worker budget — large-tenant fit risk | csod | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-013 | Taleo description-stability hash churn — decoded HTML varies across sessions at equal length | taleo | medium | VERIFIED | confirmed |
| ERR-D-2026-014 | Coverage-document tests fail at HEAD — platforms.md rows implemented without coverage.md regeneration (G14b) | all (docs) | medium | VERIFIED | confirmed |
| ERR-D-2026-015 | Wave 1a offline count underreported: 2,240 vs reproducible 2,269+1 (reporting defect) | n/a (test reporting) | low | VERIFIED | confirmed |
| ERR-D-2026-016 | NO_PROXY bracketed-IPv6 entries break httpx trust_env in local runs (environment fragility) | n/a (environment) | low | TRIAGED | environmental |
| ERR-D-2026-017 | PERF-2026-12-08-02: canonical trigger aborts ingest commit (B-owned; D reproduction duty) | ingestion (all sources) | high | FIXED | confirmed |
| ERR-D-2026-018 | PERF-2026-12-08-03: cross-cluster steal in dedup/persistence (B-owned; D reproduction duty) | dedup/persistence (all sources) | high | FIXED | confirmed |
| ERR-D-2026-019 | PERF-2026-12-08-04: Greenhouse-path dedup invocation gap (B15 flag; D reproduction duty) | greenhouse + generic ingestion paths | high | FIXED | confirmed |
| ERR-D-2026-020 | Comeet connector live-blocked: publisher token required | comeet | medium | EXTERNAL_RESTRICTION | external restriction |
| ERR-D-2026-021 | Recruitee API sunset 2027-02-10 — token/route change outstanding | recruitee | medium | DEFERRED | external restriction |
| ERR-D-2026-022 | SmartRecruiters wrong-identifier trap — T1–T3 test obligation | smartrecruiters | medium | VERIFIED | confirmed |
| ERR-D-2026-023 | eJobSite: no real board located within the authorized research scope (D08-02 label constraint) | ejobsitesoftwarecom | medium | EXTERNAL_RESTRICTION | external restriction |
| ERR-D-2026-024 | A24 DNS-rebinding IP pinning not measured in sandbox (all live verifications) | all connectors (shared context) | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-025 | D coverage-migration PG17 cycle not measured | n/a (migrations) | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-026 | SEC-08 hosted-activation blocker (Track F-owned dependency) | hosted platform | high | BLOCKED | external restriction |
| ERR-D-2026-027 | Live disabled-feed tenant not measured | Teamtailor | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-028 | Upstream gzip presence not measured live | Teamtailor | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-029 | Custom-domain tenant live check not measured | Teamtailor | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-030 | Natural multi-page board at default page size not measured | Teamtailor | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-031 | Salary/remote corpus rates not re-measured at corpus scale | Teamtailor | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-032 | Future cross-host next_url chain would fail closed | Teamtailor | low | VERIFIED | suspected |
| ERR-D-2026-033 | Cursor id+hash bound 20,000 items fails closed incomplete beyond bound | Teamtailor | low | VERIFIED | confirmed |
| ERR-D-2026-034 | Transient suite failures from parallel sibling WIP in shared worktree (incl. Phenom 6 failures during A22 migration) | shared worktree (all connectors); Phenom (phenompeople) | low | NOT_REPRODUCIBLE | environmental |
| ERR-D-2026-035 | P-1: shared public_read Accept: application/json defect — text/detail routes return 406/404 (Jobvite robots 406, CareerPlug 406, Job Boardly 22/22 details 404) | Jobvite (app.jobvite.com); pattern also CSOD; CareerPlug (all three D-C connectors adopted fix); Job Boardly (also JBoard, Jobiqo exposure) | high | VERIFIED | confirmed |
| ERR-D-2026-036 | Discovery sample understated feed: child postings and extra fields (live drift corrected) | Jobvite | medium | VERIFIED | confirmed |
| ERR-D-2026-037 | parsing.py mypy --strict 8 union-attr errors during concurrent Step 6 A22 edit (shared-worktree WIP) | shared (parsing.py); Dayforce+Paycom; Paylocity+iCIMS; SAP SuccessFactors; shared parsing.py (all connectors); shared parsing.py (all connectors; also affects jobkit per source); shared (all connectors using parsing.py); Talenetic; JobMount; Artha; shared parsing.py; shared parsing.py | medium | VERIFIED | confirmed |
| ERR-D-2026-038 | Production fit partial: list_page 16.9 s / 15.4 s sandbox; ~8 MB boards at risk; hosted not measured | Jobvite | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-039 | Empty-board live case and second tenant not measured; NoJobs shape third-party partial | Jobvite | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-040 | feeds.py template did not exist; Jobvite self-contained, template extraction pending | Jobvite / feed family | low | TRIAGED | confirmed |
| ERR-D-2026-041 | Jobs sitemap is structural subset of feed: FULL equality fails at scale (572 vs 566; 47 vs 30) | Dover | high | TRIAGED | external restriction |
| ERR-D-2026-042 | Display slug ≠ feed slug drift in absolute_url | Dover | medium | VERIFIED | confirmed |
| ERR-D-2026-043 | Remote enum semantics estimated (only/yes/no) | Dover | low | VERIFIED | suspected |
| ERR-D-2026-044 | Production fit partial: list_page up to 17.2 s vs 15 s budget; platform sitemaps ~1.46 MB dominate | Dover | medium | FIXED | confirmed |
| ERR-D-2026-045 | A22 partial, A24 socket pinning not exercised, offices[] populated shape not measured, feed-disablement prevalence unknown | Dover | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-046 | HireBridge occurrence identity: jid repeats per location (locvalue); initial conflicting-duplicate failure live | HireBridge | high | VERIFIED | confirmed |
| ERR-D-2026-047 | HiringThing invalid tenant answers 302→403, not direct 403; eligibility missed redirects | HiringThing | medium | VERIFIED | confirmed |
| ERR-D-2026-048 | JazzHR bogus-company board 302s off-host; eligibility indeterminate | JazzHR | medium | VERIFIED | confirmed |
| ERR-D-2026-049 | HireBridge wrong-cid feed returns HTTP 500; invalid-tenant classification indeterminate (fail-closed) | HireBridge | medium | TRIAGED | confirmed |
| ERR-D-2026-050 | HiringThing /sitemap.xml 404 on measured tenant; sitemap upgrade route unavailable at that path | HiringThing | medium | DEFERRED | confirmed |
| ERR-D-2026-051 | HireBridge populated-salary shape not measured (0 populated both tenants); fixture constructed | HireBridge | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-052 | JazzHR feed-disabled real tenant not measured; disabled path fixture-verified only | JazzHR | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-053 | HiringThing second live tenant not measured | HiringThing | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-054 | context.get raises HTTPStatusError on 403/404/3xx instead of returning response (template seam) | shared feeds template consumers | low | TRIAGED | confirmed |
| ERR-D-2026-055 | HireBridge closure lag ≤24 h estimated from documented daily rebuild; PARTIAL closures labelling | HireBridge | low | TRIAGED | suspected |
| ERR-D-2026-056 | JazzHR feed host app.jazz.co heavily rate-limited per vendor docs; poll ≤1/day constraint | JazzHR | medium | TRIAGED | suspected |
| ERR-D-2026-057 | SmartJobBoard sampled board serves access challenges on detail pages (AccessRestricted ×3); live detail BLOCKED | SmartJobBoard | high | BLOCKED | external restriction |
| ERR-D-2026-058 | WeRecruit single-page-board first-page latency 16.37 s > 15 s listing budget | WeRecruit | medium | INVESTIGATING | confirmed |
| ERR-D-2026-059 | Niceboard variant A (range walk) fixture-verified only; no variant-A board in live budget | Niceboard | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-060 | WeRecruit multi-board convergence across runs not live-run over multiple days (single board live) | WeRecruit | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-061 | SmartJobBoard RSS cap 50 bounds lag detection; RSS failure downgrades to WINDOWED | SmartJobBoard | low | VERIFIED | confirmed |
| ERR-D-2026-062 | Sitemap rebuild lag risk: FULL proven over stale set possible (Wave 3 inheritance) | WeRecruit / Niceboard / SmartJobBoard + Wave 3 boards | medium | TRIAGED | suspected |
| ERR-D-2026-063 | Phantom sitemap entries (dead jobs) bounded not eliminated | sitemap family | low | VERIFIED | suspected |
| ERR-D-2026-064 | Sitemap engine bounds MAX_SITEMAPS=64 / MAX_ENTRIES=100,000 fail closed beyond bounds | sitemap family | low | VERIFIED | confirmed |
| ERR-D-2026-065 | Discovery detail samples truncated before JSON-LD bodies (4096 B captures) — shapes unpinnable from samples | Niceboard / SmartJobBoard; Dayforce+Paycom; Job Boardly; JBoard; Jobiqo | low | VERIFIED | confirmed |
| ERR-D-2026-066 | Niceboard crawl-delay 1 s observed; admission-side handling pending B Gate 1B | Niceboard | low | FIXED | confirmed |
| ERR-D-2026-067 | Niceboard /jobs.rss 404 live on ava — RSS-absent path exercised (cross-check unavailable on that board) | Niceboard | low | VERIFIED | confirmed |
| ERR-D-2026-068 | Dayforce discovery premise Cloudflare-403 for bare clients not reproduced | Dayforce | high | VERIFIED | confirmed |
| ERR-D-2026-069 | Paycom enumeration routes all fail on sample tenant; platform DOCUMENTED | Paycom | high | BLOCKED | external restriction |
| ERR-D-2026-070 | Dayforce coordinates string in search vs dict in detail | Dayforce | low | VERIFIED | confirmed |
| ERR-D-2026-071 | Dayforce POST initially forwarded client Authorization header | Dayforce | medium | VERIFIED | confirmed |
| ERR-D-2026-072 | lxml pull-parser elements lack text_content() — bounded-parse trees are etree._Element, not HtmlElement | Dayforce+Paycom; html_engine (shared); Deel, Freshteam consumers; Hireology, PageUp, Recooty, TriNet (shared parsing pattern) | medium | VERIFIED | confirmed |
| ERR-D-2026-073 | Paycom nonexistent job returns HTTP 200 soft-404 with no JobPosting | Paycom | low | VERIFIED | external restriction |
| ERR-D-2026-074 | Transient transport timeouts/resets recorded during probes (Dayforce/Paycom warm-up; JobMount/Flashlights RemoteProtocolError) | Dayforce; Paycom; JobMount; Talenetic tenant hunt | low | NOT_REPRODUCIBLE | confirmed |
| ERR-D-2026-075 | Dayforce live evidence single tenant; >=2-tenant oracle gate remains | Dayforce | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-076 | Dayforce search POST single-attempt until WS-F flip review | Dayforce | low | DEFERRED | confirmed |
| ERR-D-2026-077 | Paycom detail-required production convergence gap 500-job tenant needs 3 runs | Paycom | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-078 | Dayforce salary employment company not published in measured payloads mapped None | Dayforce | low | NOT_MEASURED | confirmed |
| ERR-D-2026-079 | Paylocity task brief POST GetJobListings route not evidenced; GET pageData implemented | Paylocity | low | VERIFIED | unmeasured risk |
| ERR-D-2026-080 | Discovery samples are JS shells (Paylocity detail_sample.html without ld+json; iCIMS listing shell) | Paylocity; iCIMS | medium | VERIFIED | confirmed |
| ERR-D-2026-081 | iCIMS page walk duplicate ids across pages due live churn 41-page portal | iCIMS | medium | VERIFIED | confirmed |
| ERR-D-2026-082 | Paylocity facet counts may be absent on some tenants weakening cross-check | Paylocity | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-083 | iCIMS large-portal walk exceeds 15s worker budget; resumable streaming pending | iCIMS | high | FIXED | unmeasured risk |
| ERR-D-2026-084 | iCIMS detail CDN gating possible on some tenants yielding partial records | iCIMS | medium | NOT_MEASURED | confirmed |
| ERR-D-2026-085 | Paylocity second live tenant and live empty-board not measured | Paylocity | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-086 | iCIMS second tenant live empty vanity/JibeApply surfaces not measured/rejected | iCIMS | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-087 | PG16 ingestion replay not measured for Paylocity+iCIMS Step 6 owns | Paylocity+iCIMS | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-088 | Avature raw-anchor offset stepping skips half board 24 anchors/12 ids | Avature | medium | VERIFIED | confirmed |
| ERR-D-2026-089 | Avature detail h1 is portal brand Bloomberg mis-titles postings | Avature | medium | VERIFIED | confirmed |
| ERR-D-2026-090 | Avature label-class wrapper produces concatenated pseudo-label | Avature | low | VERIFIED | confirmed |
| ERR-D-2026-091 | Avature live harness transport wrapper bypassed proxy mounts and pin path | Avature | low | VERIFIED | confirmed |
| ERR-D-2026-092 | Sandbox direct (proxy-less) egress fails TLS (WRONG_VERSION_NUMBER / SSL) — live verification requires proxy egress | Avature; sandbox live-verification environment | low | NOT_MEASURED | environmental |
| ERR-D-2026-093 | SAP RMK beyond-end wrap returns first-10 tiles forcing wasteful re-walk | SAP SuccessFactors | medium | VERIFIED | confirmed |
| ERR-D-2026-094 | SAP CSB-shell doctype-only 16-byte tile body masked CSB fallback as malformed HTML | SAP SuccessFactors | medium | VERIFIED | confirmed |
| ERR-D-2026-095 | SAP transient tiles transport failures RemoteProtocolError and ReadTimeout | SAP SuccessFactors | low | VERIFIED | external restriction |
| ERR-D-2026-096 | SAP discovery accepted uppercase host urlsplit lowercases hostname | SAP SuccessFactors | low | VERIFIED | confirmed |
| ERR-D-2026-097 | jobs.sap.com Cloudflare 403 challenge on /search/ blocked not circumvented | SAP SuccessFactors | high | BLOCKED | external restriction |
| ERR-D-2026-098 | talenteam CSB-shell + CSB robots-disallowed indeterminate tenant class blocked | SAP SuccessFactors | high | BLOCKED | confirmed |
| ERR-D-2026-099 | SAP CSB JSON live shape not measured DOCUMENTED fixture-only | SAP SuccessFactors | high | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-100 | Avature JSON-LD detail leg fixture-only live tenant emits no JSON-LD | Avature | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-101 | Avature confirm-phase two-enumeration leg b not measured live | Avature | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-102 | Avature 406 deep-offset path not measured live risk >2000 offsets | Avature | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-103 | Avature second tenant vanity multi-locale theme variance not live-measured | Avature | medium | NOT_MEASURED | confirmed |
| ERR-D-2026-104 | Avature employment salary posted remote usually unprinted not measured live | Avature | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-105 | Avature large-board behaviour and hosted production fit not measured | Avature | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-106 | SAP large-board behaviour >10k postings MAX_PAGES MAX_JOBS not measured | SAP SuccessFactors | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-107 | SAP RMK stated-total pattern variance yields indeterminate fail-closed | SAP SuccessFactors | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-108 | SAP 429 behaviour not measured beyond fixture propagation | SAP SuccessFactors | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-109 | Freshteam listing container marker misread: data-portal-id vs id | Freshteam | medium | VERIFIED | confirmed |
| ERR-D-2026-110 | RSC rsc_json_array fed trailing row content to bounded JSON parser (Extra data) | html_engine RSC adapter; Deel consumer | medium | VERIFIED | confirmed |
| ERR-D-2026-111 | Deel compensation period key present (periodSlug) contrary to discovery sample | Deel | low | VERIFIED | confirmed |
| ERR-D-2026-112 | Freshteam JSON-LD PostalAddress swaps city/state (external data defect) | Freshteam | medium | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-113 | Deel FULL proof verified on one tenant class only (klarna); second tenant class not measured | Deel | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-114 | Deel workArrangementEnum REMOTE value not observed; unmapped values fail closed | Deel | low | NOT_MEASURED | confirmed |
| ERR-D-2026-115 | Deel detail JSON-LD datePosted differs from payload createdAt (authoritative date unresolved) | Deel | low | VERIFIED | confirmed |
| ERR-D-2026-116 | Freshteam has no completeness oracle: WINDOWED/PARTIAL by design, absence never closes jobs | Freshteam | low | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-117 | Freshteam listing-time title sourced from slug attribute until detail enrichment | Freshteam | low | VERIFIED | confirmed |
| ERR-D-2026-118 | CareerPlug unknown-tenant 302 mimicked empty board (T1 false-empty trap) | CareerPlug | high | VERIFIED | confirmed |
| ERR-D-2026-119 | CareerPlug detail pages frequently lack JobPosting JSON-LD (2/3 fastsigns sample) | CareerPlug | medium | VERIFIED | confirmed |
| ERR-D-2026-120 | FirstStage chip scan exact-text match missed live markup (employment/remote chips not found) | FirstStage | medium | VERIFIED | confirmed |
| ERR-D-2026-121 | FirstStage itertext chip scan crashed on HtmlComment nodes | FirstStage | medium | VERIFIED | confirmed |
| ERR-D-2026-122 | GoHire second-tenant host pattern unverified (INFERRED); FULL claim partial | GoHire | low | NOT_MEASURED | confirmed |
| ERR-D-2026-123 | html_engine absent at implementation time: JSON-LD/salary/location helpers duplicated per module | CareerPlug, FirstStage, GoHire; Hireology, PageUp, Recooty, TriNet | low | TRIAGED | confirmed |
| ERR-D-2026-124 | Step 6 integration and PG16/PG17 linkage runs not checked for the three connectors | CareerPlug, FirstStage, GoHire | medium | NOT_MEASURED | confirmed |
| ERR-D-2026-125 | CareerPlug large-board hosted fit not measured under 30 s ceiling | CareerPlug | medium | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-126 | FirstStage large-board behaviour not measured (observed boards <=4 postings) | FirstStage | low | NOT_MEASURED | unmeasured risk |
| ERR-D-2026-127 | GoHire POST-form fallback walk not implemented (by design) | GoHire | low | DEFERRED | confirmed |
| ERR-D-2026-128 | GoHire POST api.gohire.io/getJobId supplement fixture-verified only (live took JSON-LD path) | GoHire | low | NOT_MEASURED | confirmed |
| ERR-D-2026-129 | CareerPlug WINDOWED by design: no count oracle, never closure-eligible | CareerPlug | low | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-130 | Hireology out-of-range page returns 404 not empty 200: walk termination defect | Hireology | medium | VERIFIED | confirmed |
| ERR-D-2026-131 | PageUp detail markup drift: title in h2/title, description in #job-content (H1 assumption wrong) | PageUp | medium | VERIFIED | confirmed |
| ERR-D-2026-132 | Recooty platform rebrand: jobs.recooty.com redirects to careerspage.io; sitemap moved with ?src= suffixes | Recooty | medium | VERIFIED | confirmed |
| ERR-D-2026-133 | Recooty duplicate generic Job Details button anchors per job (title integrity risk) | Recooty | medium | VERIFIED | confirmed |
| ERR-D-2026-134 | Recooty detail title in h3 and body in .job-details-content (H1 assumption wrong) | Recooty | medium | VERIFIED | confirmed |
| ERR-D-2026-135 | TriNet initial selectors missed live detail/listing shape (.job-name/.job-descr required) | TriNet | medium | VERIFIED | confirmed |
| ERR-D-2026-136 | TriNet sampled board emptied between discovery and verification (external board-state change) | TriNet | low | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-137 | One live tenant per platform: multi-tenant shape variance fixture-verified only | Hireology, PageUp, Recooty, TriNet | low | NOT_MEASURED | confirmed |
| ERR-D-2026-138 | TriNet listing-to-detail flow on non-empty board fixture-verified only (live detail is delisted-posting shape probe) | TriNet | medium | NOT_MEASURED | confirmed |
| ERR-D-2026-139 | Recooty discovery detail fetches timed out, forcing INFERRED detail fixture at first write | Recooty | low | VERIFIED | confirmed |
| ERR-D-2026-140 | Hireology 500-posting parent board needs ~102 s listing alone, exceeding 30 s hosted run | Hireology | medium | TRIAGED | confirmed |
| ERR-D-2026-141 | PageUp quota unpublished: conservative 0.5 rps declaration (external gap) | PageUp | low | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-142 | expired jobs remain in board sitemaps (external drift) | Job Boardly; Jobiqo | medium | VERIFIED | confirmed |
| ERR-D-2026-143 | JBoard empty listed shard vs valid-empty | JBoard (jboardio) | medium | VERIFIED | confirmed |
| ERR-D-2026-144 | Jobiqo per-page re-enumeration cost | Jobiqo | medium | FIXED | unmeasured risk |
| ERR-D-2026-145 | Test-only defects found and fixed during development | Job Boardly; JBoard; Jobiqo (test code) | low | VERIFIED | confirmed |
| ERR-D-2026-146 | JBoard/Jobiqo FULL-at-scale, Jobiqo oracle-agreement magnitude, A24 pinning, production fit not measured | JBoard; Jobiqo; (Boardly production fit estimated) | medium | TRIAGED | unmeasured risk |
| ERR-D-2026-147 | Talenetic discovery tenant nurses.co.uk is Jobiqo-powered (discovery-spec incorrect assumption) | Talenetic (nurses.co.uk actually Jobiqo) | high | VERIFIED | confirmed |
| ERR-D-2026-148 | Artha detail route 403 to honest UA (demo) + transport-level block (medskil) | Artha | high | BLOCKED | confirmed |
| ERR-D-2026-149 | JobMount discovery spec total text drift (spec drift, corrected) | JobMount | medium | VERIFIED | confirmed |
| ERR-D-2026-150 | JobMount first finalize treated sitemap lag as mismatch (connector defect, fixed) | JobMount (same fix applied to Talenetic) | high | VERIFIED | confirmed |
| ERR-D-2026-151 | Artha numeric slug suffix is shared template id, not per-job id (data-shape finding) | Artha | high | VERIFIED | confirmed |
| ERR-D-2026-152 | JobMount single-tenant variance partial; cursor id sets bounded 5,000; production-fit estimated (JobMount walk 162s at 0.5rps exceeds 15s worker budget, cursor-resumable; Talenetic Crawl-delay 10 ~953 jobs ~96 pages ~16min spacing multi-run; Artha enumeration 3 req/board fits); A24 socket pinning not exercised (DoH adaptation, synthetic 198.18/15) partial | JobMount; Talenetic; Artha | medium | TRIAGED | unmeasured risk |
| ERR-D-2026-153 | Live-harness robots parser missed Nodex pre-group Disallows | Nodex (harness; coordinator gate owns robots in production) | medium | VERIFIED | confirmed |
| ERR-D-2026-154 | JobBoardHQ employer-list walking inert live (0 employer links) | JobBoardHQ | medium | DEFERRED | confirmed |
| ERR-D-2026-155 | JobBoardHQ detail fetch ReadTimeout 20s (ad-hoc re-fetch) | JobBoardHQ | low | NOT_REPRODUCIBLE | confirmed |
| ERR-D-2026-156 | Exenzo D5 oracle wording tension (spec ambiguity) | Exenzo (jobboardsoftwarecom) | medium | TRIAGED | confirmed |
| ERR-D-2026-157 | Exenzo production 15s fit partial estimated fail single-run (9 listing sends ~18s spacing at 0.5rps; walk 22.99s probe; detail convergence ceil(224/20)=12 runs; resumable page-per-call required); JobBoardHQ external apply anchor not observed on 3 live details (fixture-verified only), jobLocation/employmentType JSON-LD keys not observed live (location null); Nodex large-board sitemap scale not measured (35-job board); second live board per platform not measured (template variance); locale variance beyond en + Indeed feed unverified (Exenzo); A24 pinning not measured (DoH adaptation) partial; A22 partial; PG16/PG17 ingestion linkage not measured (DEP-D-01 blocked) | Exenzo; JobBoardHQ; Nodex | medium | FIXED | unmeasured risk |
| ERR-D-2026-158 | BrassRing listing enumeration unverified (session XHR timeout; official API credential-gated) | BrassRing (brassring, row 6) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-159 | Kula.ai all jobs endpoints require per-employer token (401 ERR_TOKEN_MISSING) | Kula.ai (kulaai, row 30) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-160 | Paradox no public jobs endpoint; API 403 unauthenticated; feed per-account secret | Paradox (paradox, row 35) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-161 | Paycor robots.txt Disallow: / on recruitingbypaycor.com | Paycor (paycor, row 37) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-162 | Rival robots.txt Disallow: / on tenant host; no API exists | Rival / SilkRoad OpenHire (rival, row 46) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-163 | TalentReef production search host unreachable from research egress (timeout, 0 bytes) | TalentReef (talentreef, row 49) | high | BLOCKED | unmeasured risk |
| ERR-D-2026-164 | Job Board Fire Cloudflare 403 from JobIndex egress | Job Board Fire (jobboardfire) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-165 | JobBoard.io auth-only API + CF-challenged public route (incl Niceboard-migration misattribution trap) | JobBoard.io (jobboardio) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-166 | Wiley Madgex detail WAF 403; sitemap-only access (discovery-only ceiling) | Wiley Madgex (wileymadgex) | high | EXTERNAL_RESTRICTION | confirmed |
| ERR-D-2026-167 | CareerSiteCloud no tenant surface identified (no-method) | CareerSiteCloud (careersitecloud) | high | BLOCKED | unmeasured risk |
| ERR-D-2026-168 | JobBoard.com no live tenant verified (no-method) | JobBoard.com (jobboardcom) | high | BLOCKED | unmeasured risk |
| ERR-D-2026-169 | eJobBoard host unreachable; O2 probe gated (no-method) | eJobBoard (ejobboard) | high | BLOCKED | confirmed |
| ERR-D-2026-170 | Eightfold vanity domains left fail-closed (.eightfold.ai suffix only) | Eightfold (eightfoldai) | medium | DEFERRED | confirmed |
| ERR-D-2026-171 | search_reader lacks SELECT (tenant_status) grant required by build_source_url_policies | search routes (all board sources) | high | BLOCKED | confirmed |
| ERR-D-2026-172 | Phenom JSON-LD extraction broke under pull-parsed plain _Element trees | Phenom (phenompeople) | medium | VERIFIED | confirmed |
| ERR-D-2026-173 | test_deployment_entrypoint_rejects_local_opt_in fails in VM (pre-existing since Wave1a) | deployment entrypoint test | medium | VERIFIED | confirmed |
| ERR-D-2026-174 | test_company_fallback_shares_deadline wall-clock flake 0.858s vs 0.85s bound under load (E5-recorded class) | search/company fallback | low | TRIAGED | confirmed |
| ERR-D-2026-175 | Operator guard stale: workflow guard 247 vs DB collection 277; S1 workflow hardcodes 0024_s7_coverage x4 | S1 CI workflow / operator patch | medium | FIXED | confirmed |
| ERR-D-2026-176 | Coverage-expectation staleness: seed test + verify_phase0 omitted Wave 1b tranche | all (coverage docs) | medium | VERIFIED | confirmed |
| ERR-D-2026-177 | JBoard/Exenzo test+fixture naming mismatch vs platform keys suppresses IMPLEMENTED detection | jboardio, jobboardsoftwarecom | medium | VERIFIED | confirmed |
| ERR-D-2026-178 | Wave 1b platforms registered without any URL-policy route (fail closed no_url_policy) | csod, taleo, zohorecruit, ultipro, workday, oraclerecruiting, phenompeople | high | VERIFIED | confirmed |
| ERR-D-2026-179 | 5 search-route test failures: DEP-D-01 search-mirror vs stale route-test mocks (+1 environmental) | search API routes | medium | VERIFIED | confirmed |
| ERR-D-2026-180 | search_reader lacks SELECT on source.tenant_status — search routes fail closed 503 | search API (hosted + CI) | high | VERIFIED | confirmed |
| ERR-D-2026-181 | Coverage-evidence invariant hardcoded S7+Wave 1a set — stale by 40 platforms vs seed | all (coverage evidence) | medium | VERIFIED | confirmed |
| ERR-D-2026-182 | html_engine direct JSON parse sites bypass A22 bounded parsing (F residual-4) | deel, freshteam (html_engine consumers) | high | VERIFIED | confirmed |
| ERR-D-2026-183 | Wall-clock ceiling flakes under shared-VM contention (greenhouse scale 60 s; bamboohr ordering) | n/a (test environment) | low | NOT_REPRODUCIBLE | environmental |
| ERR-D-2026-184 | Preservation push orphaned by runtime restart — approved card executed nothing | n/a (GitHub preservation) | medium | CLOSED | confirmed |
| ERR-D-2026-185 | Conftest settings mock eager-raise diverges from production lazy settings resolution | search API tests | low | VERIFIED | confirmed |
| ERR-D-2026-186 | Stale renamed-away remote paths linger after push-files (8 paths) | oraclerecruiting, phenompeople (tests/fixtures) | low | VERIFIED | confirmed |
| ERR-D-2026-187 | S1 skipped==0 incompatibility: 12 unconditional runtime skips in test_board_wrong_host_posting_rejected | wpjobmanager, jobkit, ejobsitesoftwarecom (board cases); 12 fixed-policy cases skipped | high | VERIFIED | confirmed |
| ERR-D-2026-188 | Gate 5 R1: Trakstar cap declaration gap — B encodes 100/300s per-IP, D connector declares no cap | trakstar | medium | FIXED | confirmed |
| ERR-D-2026-189 | Gate 5 R2: JazzHR route-split loosening risk — keyed-API 4.0 encoding must never loosen feed/applytojob routes | jazzhr | high | FIXED | confirmed |
| ERR-D-2026-190 | Gate 5 R3: Jobvite quota scope mismatch — B 500/day is the paid authenticated Feed API, D uses the public route | jobvite | medium | FIXED | confirmed |
| ERR-D-2026-191 | Gate 5 R4: self-hosted set divergence — B provisions 3, D declares 9 source+host-only board engines | wpjobmanager, ejobsitesoftwarecom, jobkit, exenzo, jobboardhq, nodex, artha, jobmount, talenetic | medium | FIXED | confirmed |
| ERR-D-2026-192 | Gate 5 R5: §7.2 trace inventory stale — '26 connectors' (Wave 1a era) superseded by 66 implemented | all 66 implemented platforms | low | TRIAGED | confirmed |
| ERR-D-2026-193 | Gate 5 pending cap encodings: iCIMS 10k/day, Taleo 25k/day, SAP 25/min, Teamtailor ≤3/day, Freshteam Trial 10/min | icims, taleo, sapsuccessfactors, teamtailor, freshteam | medium | FIXED | confirmed |
| ERR-D-2026-194 | A23 301/302/303 conversion leaves stale Content-Length/Content-Type on bodyless GET hop (Title-Case pop on lowercase header dict) | shared transport (all connectors using POST with redirect following) | high | VERIFIED | confirmed |
| ERR-D-2026-195 | A22 bypass: json raw_decode materializes embedded JSON before depth/node caps bind (UltiPro detail, Paylocity pageData) | ultipro, paylocity (embedded-JSON extraction paths) | high | VERIFIED | confirmed |
| ERR-D-2026-196 | Secret-redaction leaks: exc_info tracebacks rendered after RedactingFilter; tenacity retry logger bypasses filter via propagation | shared logging (all connectors; jobindex.connectors.retry) | high | VERIFIED | confirmed |
| ERR-D-2026-197 | Taleo description hash churn: jsessionid fragments and '+' form-encoding decode destabilize normalized-text hash across sessions | taleo | medium | VERIFIED | confirmed |
| ERR-D-2026-198 | Process: sibling commit swept staged files from the shared worktree index (parallel-agent commit attribution mixing) | process (overnight parallel execution, shared worktree) | low | TRIAGED | confirmed |
| ERR-D-2026-199 | iCIMS/Hireology/Exenzo deadline-restart defect: single-call listing walks reject cursors, so a worker-deadline stop discards all progress | icims, hireology, exenzo | high | FIXED | confirmed |
| ERR-D-2026-200 | WeRecruit runtime limitation: unconditional proof re-fetch/re-parse of a multi-MB platform sitemap per run and non-resumable enumeration (mitigated) | werecruit | medium | FIXED | confirmed |
| ERR-D-2026-201 | fetch_sitemap_document return-type widening broke mypy --strict at legacy unpack sites (niceboard, smartjobboard) | niceboard, smartjobboard (via sitemap_engine) | low | VERIFIED | confirmed |
| ERR-D-2026-202 | A22 JSON prescan per-character loop consumed 91% of bounded-parse CPU on multi-MB payloads | n/a (shared parsing seam) | medium | VERIFIED | confirmed |
| ERR-D-2026-203 | ORM flush emits 3,003 per-row INSERTs per 1,500-posting ingest (bulk-insert candidate) | n/a (ingestion persistence) | low | DEFERRED | confirmed (statement shape); benefit not measured |
| ERR-D-2026-204 | Scale-test MockTransport returns full 14.8MB listing body for detail fetches, amplifying enrich cost | n/a (test harness) | low | TRIAGED | confirmed |
| ERR-D-2026-205 | D-5 operator-patch draft stale/incomplete (guard basis 277, 0024 literals undercounted, S4 bare upgrade head, perf_repro hardcodes) | n/a (D-5 operator patch / workflow finalization) | medium | FIXED | confirmed |
| ERR-D-2026-206 | Step 6 runbook sequencing drops search-role table grants before the DB suite (migrate cycle between pg_up grants and suite) | n/a (verification harness) | low | FIXED | confirmed |
| ERR-D-2026-207 | iCIMS cursor-carried ids absent from sitemap were not re-validated, weakening connector completeness proof | iCIMS | medium | FIXED | confirmed |
| ERR-D-2026-208 | Distributed-limiter send path bypassed A21 bounded decode and A24 validation/pinning | merged ConnectorContext | high | FIXED | confirmed |

## Entries

### ERR-D-2026-001 — DEP-D-2026-12-08-01: tenant-host URL policy missing — board platforms fail closed at ingestion

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D coordinator (D7) / 1a/1b (Step 6) / wpjobmanager, jobkit, ejobsitesoftwarecom + all tenant-host platforms
- **Component:** db ingestion template: validate_posting URL policy resolution
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 200bd4c6 (Wave 1a preserved)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate
- **Classification:** defect (missing policy resolution)
- **Evidence label:** confirmed
- **Occurrences:** 16
- **Aliases (proposed IDs / cross-references):** DEP-D-2026-12-08-01; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:DEP-D-2026-12-08-01 (referenced blocker, Step6-owned); comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:DEP-D-2026-12-08-01 (referenced) + parsing.py mypy note; comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:DEP-D-2026-12-08-01 (referenced)
- **Status:** VERIFIED
- **Expected behaviour:** Validated tenant-host postings persist under an exact-host URL policy derived from the source entry_url.
- **Actual behaviour:** validate_posting has no board/tenant-host policy; ingestion rejects with no_url_policy (fail-closed, 0 persisted).
- **Sanitized message:** no_url_policy (ingestion rejection reason)
- **Reproduction:** Ingest any WP Job Manager / JobKit / eJobSite posting through the production ingestion path; observe rejection no_url_policy. Reproduced in eJobSite re-probe PG16 replay (18/18 rejected in default state).
- **Evidence location:** integration/evidence/remaining67-wave1b-prep-2026-12-08/ (D7 root cause + fix design); reprobe-ejobsite/PROBE_EVIDENCE.md (PG16 reproduction); integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Verdicts table Persistable row; §Coverage; integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Live verification PG16 bullet; §Coverage; integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Coverage; §Skipped; integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §Six-state coverage; §Separate verdicts Persistence; integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Verdicts; §Not checked Persistence/integration; integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Verdicts; Shared needs; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Verdicts; Coordinator needs; paylocity/PACK.md Verdicts; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Verdicts; Coordinator needs; icims/PACK.md Verdicts; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature verdicts Coordinator needs; avature/EVIDENCE.md §8 §12; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP verdicts Coordinator needs; sapsuccessfactors/EVIDENCE.md Verdicts/Security; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Verdicts tables; Open items for coordinator; integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Verdicts + Six-state coverage; careerplug.md/firststage.md/gohire.md verdicts; integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Files delivered (coordinator action needed) + Verdicts + Limitations; integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md Verdicts + Shared needs 5; integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md Results + Shared needs 2,5; integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md Coverage + Shared needs; integration/evidence/step6-2026-12-09/dep-d-01/EVIDENCE.md (design traceability D7 §5.2 table all pass except Eightfold partial-by-design)
- **Root cause:** Confirmed: URL policy resolution is platform-keyed only; multi-instance board engines have no platform policy and no tenant-host derivation from validated entry_url.
- **Affected platforms/components:** All tenant-host/board platforms: persistable state blocked for 33 implemented connectors on tenant hosts; Wave 2 self-hosted feeds inherit the block.
- **Proposed resolution:** Resolve exact-host policy once per ingest from validated entry_url outside any transaction; thread into both call sites; mirror in search wiring; alias-by-canonicalization (D7 design).
- **Implemented resolution:** Implemented + verified locally 2026-12-09 (Step 6 D-4 item, uncommitted; coordinator commits, landing at Step 6 sequence step 6): exact-host policy resolved once per ingest from validated entry_url outside any transaction (registered policies win byte-identical), sentinel threading to both validate_posting sites (ingestion.py:435, :521), search mirror via build_source_url_policies; files url_policies.py/ingestion.py/search.py/search_routes.py (+273/−38). PG16.16 persistable flips pass: wpjobmanager, jobkit, ejobsitesoftwarecom blocked→pass; trakstar legacy validates (ERR-D-2026-002); 23 fixed-policy platforms unchanged; eightfoldai vanity fail-closed by design (separate deferred entry).
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** tests/db/test_connector_ingestion.py tenant-policy persistence proofs (30/30 at Wave 1a); new board-persistence tests in flight
- **Verification results:** Verified locally (pass): PG16 ingestion 34/34, resolver 48/48, search 37/37 + routes 11/11 (dep-d-01 evidence); registration DB matrix 85/85 (33 persist / 33 wrong-host rejected / 15 unvalidated fail-closed); Wave 1b policy DB 17/17; full tests/db PG16+PG17 383 passed/0 failed/12 skipped @0026 (coordinator-db-fix). Integrated-candidate, CI and hosted verification outstanding — Step 6 §2.6 matrix + S1 close the gate.
- **Remaining limitations:** Eightfold vanity hosts remain fail-closed pending coordinator/F exact-host decision. Hosted search_reader tenant_status GRANT rides the D-5 operator patch (hosted application not measured).
- **Cross-track dependencies:** Step 6 gate (packet §2); B limiter domains for tenant hosts; E admission gates downstream.
- **Closure justification:** Not closed: VERIFIED locally on PG16+PG17; CLOSED only after Step 6 integrated verification (§2.6 matrix, S1) and hosted grant application.

### ERR-D-2026-002 — Trakstar URL-policy suffix defect (.recruiterbox.com)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D coordinator (D7) / 1a (Step 6) / trakstar
- **Component:** URL policy suffix matching for Trakstar tenant hosts
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 200bd4c6
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 — rides ERR-D-2026-001 fix
- **Classification:** defect (policy suffix)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/dep-d-01:DEP-D-2026-12-08-01 adjacent (D7 §5.3)
- **Status:** VERIFIED
- **Expected behaviour:** Trakstar tenant URLs on *.recruiterbox.com validate under the platform policy.
- **Actual behaviour:** Policy suffix defect rejects/misvalidates recruiterbox-hosted Trakstar URLs (adjacent to ERR-D-2026-001).
- **Sanitized message:** URL policy rejection on recruiterbox-hosted Trakstar posting URLs (sanitized)
- **Reproduction:** Validate a Trakstar posting URL on a .recruiterbox.com host against the platform URL policy.
- **Evidence location:** integration/evidence/remaining67-wave1b-prep-2026-12-08/ (D7 adjacent defect note); integration/evidence/step6-2026-12-09/dep-d-01/EVIDENCE.md design table + Persistable-state table
- **Root cause:** Confirmed by D7 code inspection: policy suffix does not cover the recruiterbox host form; one-line coordinator correction designed.
- **Affected platforms/components:** trakstar persistence on recruiterbox hosts.
- **Proposed resolution:** One-line policy-suffix correction, landed with ERR-D-2026-001.
- **Implemented resolution:** Fixed with ERR-D-2026-001 (2026-12-09): .recruiterbox.com suffix corrected; legacy-domain Trakstar tenants validate (unit-measured; DB fixtures use hire.trakstar.com).
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** URL-policy unit tests (in flight)
- **Verification results:** Verified locally (pass): suffix policy + legacy .recruiterbox.com persistence covered in DEP-D-01 resolver suite (48/48) and registration DB matrix; full tests/db PG16+PG17 383/0/12. Integrated/CI/hosted verification outstanding.
- **Remaining limitations:** None beyond the fix itself.
- **Cross-track dependencies:** None beyond Step 6 sequencing.
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 integrated verification.

### ERR-D-2026-003 — A22 parser-depth bounds partial — node/XML/HTML limits enforced post-parse only

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D-F (shared infrastructure/security) / all / all connectors (shared parsing.py)
- **Component:** src/jobindex/connectors/parsing.py (XML/HTML tree caps post-parse; JSON depth pre-scan pass)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 8039f3d (current)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate G11
- **Classification:** security defect (resource exhaustion window)
- **Evidence label:** confirmed
- **Occurrences:** 15
- **Aliases (proposed IDs / cross-references):** A22; D08-04; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:none (gap: A22 partial D08-04); comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:none (gaps: production fit, unobserved fields, single-tenant, A24/A22); step6-2026-12-09/a22-streaming:A22 (D08-04 partial -> D-2) / cf. ERR parsing.py reports
- **Status:** VERIFIED
- **Expected behaviour:** Parser resource consumption bounded during parsing for JSON, XML and HTML (pre-parse or streaming controls).
- **Actual behaviour:** JSON depth pre-scan passes; XML/HTML node and tree caps apply after full parse — transient memory/CPU amplification bounded only by the 64 MiB body cap.
- **Sanitized message:** No runtime error; measured design gap (D7 localization, F accepted as review baseline)
- **Reproduction:** Feed a deeply nested / element-flood XML or HTML document within the 64 MiB cap; observe full-tree materialization before caps reject.
- **Evidence location:** integration/evidence/remaining67-wave1b-prep-2026-12-08/ (D7 A22 localization); STEP6_PACKET.md §3; integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Verdicts A22 row; §Coordinator needs item 6; integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Design; §Live verification environment; §Coverage; integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Design A22 line; §Skipped / not measured; integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §Template integration notes; integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Live verification; §Not checked A24/A22 bullets; integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Dayforce Security; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Verdicts; Coordinator needs; paylocity/PACK.md Verdicts; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Verdicts; Coordinator needs; icims/PACK.md Verdicts; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature verdicts Coordinator needs; avature/EVIDENCE.md §8 §12; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP verdicts Coordinator needs; sapsuccessfactors/EVIDENCE.md Verdicts/Security; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md html_engine verdict + Open items; ENGINE_DESIGN.md Contract rules + Reuse checklist; integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Design summary (A22 partial labelled); integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Files delivered note + Verdicts (A22 partial); platform packs Production fit/limits; integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md Verdicts; *_pack.md Detail duties; integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md Verdicts + Skipped/not measured; exenzo.md; jobboardhq.md; nodex.md; integration/evidence/step6-2026-12-09/a22-streaming/EVIDENCE.md Verdicts + Adversarial measurements + Bypass audit
- **Root cause:** Confirmed: caps implemented as post-parse tree checks rather than streaming/incremental enforcement.
- **Affected platforms/components:** All connectors parsing XML/HTML (Wave 2 feeds and Wave 3 HTML most exposed).
- **Proposed resolution:** Bounded pre-parse/streaming controls: XML streaming iterparse caps, HTML tokenizer-level caps, JSON incremental accounting (D3 parse_xml_bounded proposal).
- **Implemented resolution:** Bounded pre-parse/streaming controls implemented 2026-12-09 (Step 6 D-2 item, uncommitted): JSON depth pre-scan ≤100 + node tokenizer pre-scan aborts >500k before json.loads; XML XMLPullParser 1 KiB chunks + <!ENTITY pre-scan; HTML HTMLPullParser 64 KiB + HtmlElementClassLookup; fragment wrapper; MAX_TREE_TEXT_BYTES=32 MiB; 11 connectors migrated; bypass audit zero direct parser constructions outside parsing.py.
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** Adversarial parser tests (in flight): nesting/element floods must abort within caps
- **Verification results:** Verified locally (pass) + Track F final acceptance: F disposition ACCEPTED as A22 final acceptance (SEC-16 pass, locally verified; disposition SHA-256 85347efc07cdead6cf6f538930a1268ebe6d302ea257a02305b8c4fc485fdd61). Caps confirmed 500k nodes / depth 200 / text 32 MiB / JSON 500k, depth 100. F residual-4 (direct json.loads in html_engine.py) fixed and verified — see ERR-D-2026-182. Hosted behaviour not measured; integrated candidate must preserve the controls (Step 6 G11).
- **Remaining limitations:** F-accepted residuals: libxml2 depth-ordering for ≤5-byte tags (both abort in-parse, fail-closed); HTML adversarial CPU ~6–11 s at cap (re-measure at integrated Step 6 + hosted; parser CPU to be charged in SEC-18 reserve); fragment stray-table-row equivalence not measured (future table-fragment connectors need an equivalence fixture).
- **Cross-track dependencies:** Track F disposition received (SEC-16 pass locally verified); Step 6 G11 integrated preservation + hosted re-measure outstanding.
- **Closure justification:** Not closed: VERIFIED locally with F final acceptance; CLOSED after integrated-candidate verification preserves the controls and hosted behaviour is measured.

### ERR-D-2026-004 — D8-E2: _send_bounded gzip double-decode — DecodingError on any gzip upstream

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D coordinator (D8 probes) / 1a/1b shared seam / all connectors via ConnectorContext
- **Component:** src/jobindex/connectors/context.py _send_bounded (httpx.Response reconstruction)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ pre-8039f3d
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 (fixed)
- **Classification:** defect (response reconstruction)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D8-E2
- **Status:** VERIFIED
- **Expected behaviour:** Gzip-encoded upstream responses round-trip: decompressed body readable, headers consistent.
- **Actual behaviour:** Rebuilt response retained Content-Encoding: gzip over already-decompressed chunks → httpx DecodingError double-decode. MockTransport suites never set the header, so offline tests missed it; measured live by HiBob, Gem and eJobSite probes.
- **Sanitized message:** httpx.DecodingError (double-decode of gzip body)
- **Reproduction:** Fetch any gzip-encoding upstream through ConnectorContext pre-fix; or run the regression test against pre-fix code.
- **Evidence location:** probe-hibob/, probe-gem/, probe-ejobsite/ PROBE_EVIDENCE.md; d8-corrections/EVIDENCE.md; gzip-fix-verification/EVIDENCE.md
- **Root cause:** Confirmed: _send_bounded rebuilt httpx.Response from decompressed chunks without stripping Content-Encoding/Content-Length.
- **Affected platforms/components:** Every connector (single shared seam — verified: exactly one Response reconstruction site in src/).
- **Proposed resolution:** Strip Content-Encoding + Content-Length on reconstruction.
- **Implemented resolution:** Fix landed 8039f3d; regression test test_gzip_response_round_trips_without_double_decode (body restored, encoding header absent, length recomputed); A21 bomb cap still raises.
- **Fixing commit:** 8039f3d
- **Regression test:** tests/connectors/test_shared_security.py::test_gzip_response_round_trips_without_double_decode
- **Verification results:** pass — targeted suites 66 passed; live re-probes measured wire-gzip round-trips (HiBob 2.8 MB payload, eJobSite 4/4 gzip POSTs); all-connector seam audit pass (2026-12-09)
- **Remaining limitations:** Closure after B merged-context matrix live-gzip case (Step 6 G4); optional deflate-parametrized twin specified, not implemented (low risk).
- **Cross-track dependencies:** Track B merged-context conformance matrix includes live-gzip case (G4).
- **Closure justification:** Verified fixed; CLOSED pending G4 matrix confirmation per Step 6 packet §3.

### ERR-D-2026-005 — D8-E1: eJobSite terminating window without <start>/<end> rejected as parse error

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D8 probe Packet 4) / 1a connector, D8 probe / ejobsitesoftwarecom
- **Component:** src/jobindex/connectors/ejobsite.py _search_page
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ pre-8039f3d
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 (fixed)
- **Classification:** defect (live-shape mismatch)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D8-E1
- **Status:** CLOSED
- **Expected behaviour:** Live empty terminating window (status=success, valid total, no <job>, absent start/end) accepted as terminating-probe-satisfied when total == collected.
- **Actual behaviour:** ConnectorParseError: Invalid eJobSite start — FULL loop could never complete live.
- **Sanitized message:** ConnectorParseError: Invalid eJobSite start
- **Reproduction:** POST start_index=18 on vendor demo board (total 18); live 173-byte success/total-only window omits start/end.
- **Evidence location:** probe-ejobsite/PROBE_EVIDENCE.md; captured shape parse-failure-demo-si18.xml SHA c9931f5a…
- **Root cause:** Confirmed: parser required start/end digits; live empty window omits both elements.
- **Affected platforms/components:** ejobsitesoftwarecom FULL completeness path.
- **Proposed resolution:** Accept absent start/end as empty window when status=success + valid total + no job children; break terminating-satisfied when total == len(collected); keep premature-empty error otherwise.
- **Implemented resolution:** Fix landed 8039f3d; 5 new tests (windowed variant, live-shape premature, 3 shape violations).
- **Fixing commit:** 8039f3d
- **Regression test:** tests/connectors/test_ejobsitesoftwarecom.py (43 passed at re-probe)
- **Verification results:** pass — re-probe: demo FULL loop completes, identity reconciliation 18==18, PG16 linkage pass (demo data)
- **Remaining limitations:** Label stays DOCUMENTED per D08-02 until a real board is verified (see ERR-D-2026-023).
- **Cross-track dependencies:** None.
- **Closure justification:** CLOSED 2026-12-10 (D-O2 audit): fix live-verified, preserved (@200bd4c6/98ea7fba lineage, blob-verified), regression-pinned in the current suite (2,917 collection); no outstanding downstream condition in the entry. Residual limitations recorded in remaining_limitations stand as documented risks, not open defects. DOCUMENTED label constraint remains satisfied by the coverage matrix wording (no real board located within authorized scope).

### ERR-D-2026-006 — D8-E3: eJobSite empty-window fixtures synthetic (carried start/end the live shape omits)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D8 probe Packet 4) / 1a / ejobsitesoftwarecom
- **Component:** tests/fixtures/ejobsitesoftwarecom/search_probe_empty.xml, search_empty.xml
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ pre-8039f3d
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** low / P3 (fixed)
- **Classification:** defect (fixture fidelity)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D8-E3
- **Status:** CLOSED
- **Expected behaviour:** Fixtures carry captured live shapes so contract tests pin real wire behaviour.
- **Actual behaviour:** Synthetic fixtures included start/end digits, masking ERR-D-2026-005 offline.
- **Sanitized message:** No runtime error; fixture/live divergence measured by probe
- **Reproduction:** Compare fixture bytes with captured live terminating window (173 B, SHA c9931f5a…).
- **Evidence location:** probe-ejobsite/PROBE_EVIDENCE.md; d8-corrections/EVIDENCE.md
- **Root cause:** Confirmed: fixtures authored from spec assumptions, not captured live responses.
- **Affected platforms/components:** ejobsitesoftwarecom test fidelity; general lesson encoded as W2-M1 (live-shape fixtures).
- **Proposed resolution:** Replace with captured 173-byte live shape; keep windowed variant as second case.
- **Implemented resolution:** Landed 8039f3d (search_probe_empty_windowed.xml added as second case).
- **Fixing commit:** 8039f3d
- **Regression test:** tests/connectors/test_ejobsitesoftwarecom.py fixture-shape assertions
- **Verification results:** pass — re-probe grep: 0 start/end elements in live-shape fixtures; suite green
- **Remaining limitations:** None.
- **Cross-track dependencies:** W2-M1 generalizes the lesson to Wave 2+.
- **Closure justification:** CLOSED 2026-12-10 (D-O2 audit): fix live-verified, preserved (@200bd4c6/98ea7fba lineage, blob-verified), regression-pinned in the current suite (2,917 collection); no outstanding downstream condition in the entry. Residual limitations recorded in remaining_limitations stand as documented risks, not open defects.

### ERR-D-2026-007 — HiBob workspaceType drift — display strings where connector expected enum (312/312 parse failure)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D8 probe Packet 1) / 1a connector, D8 probe / hibob
- **Component:** src/jobindex/connectors/hibob.py remote/workspace mapping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ pre-8039f3d
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 (fixed)
- **Classification:** schema drift (discovery spec wrong)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** CLOSED
- **Expected behaviour:** workspaceType carries the remote-work enum.
- **Actual behaviour:** workspaceType carries display strings; enum lives in workspaceTypeId. Connector as shipped failed 312/312 postings (fail-closed: 0 closed).
- **Sanitized message:** Parse/mapping failure on 312/312 ads (sanitized; enum value absent in workspaceType)
- **Reproduction:** Fetch tenant iren listing (Referer required) and parse with pre-fix connector.
- **Evidence location:** probe-hibob/PROBE_EVIDENCE.md + sanitized_first_ad.json; reprobe-hibob/PROBE_EVIDENCE.md
- **Root cause:** Confirmed: field pinning measured — enum in workspaceTypeId (onsite 156 / hybrid 96 / remote 60); publishedAt also newly evidenced; applyUrl absent (constructed URL applies).
- **Affected platforms/components:** hibob (all postings).
- **Proposed resolution:** Read workspaceTypeId; adopt publishedAt; rebuild fixture from sanitized live ad; declaration → listing-inline (measured 312/312 bodies inline).
- **Implemented resolution:** Landed 8039f3d with drift tests (absent id → None; display value in id field → parse error).
- **Fixing commit:** 8039f3d
- **Regression test:** tests/connectors/test_hibob.py drift tests
- **Verification results:** pass — re-probe: 312/312 parse, PG16 ingest success listing_complete=False (WINDOWED), incomplete run closes 0; label live-verified WINDOWED
- **Remaining limitations:** Single-tenant live evidence; endpoint drift risk stands (contract tests pin shape).
- **Cross-track dependencies:** DEP-C-16 declaration: listing-inline supersedes interim detail-required treatment (C notified).
- **Closure justification:** CLOSED 2026-12-10 (D-O2 audit): fix live-verified, preserved (@200bd4c6/98ea7fba lineage, blob-verified), regression-pinned in the current suite (2,917 collection); no outstanding downstream condition in the entry. Residual limitations recorded in remaining_limitations stand as documented risks, not open defects.

### ERR-D-2026-008 — Gem GraphQL drift — pinned $boardId: ID! documents rejected live (HTTP 400)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D8 probe Packet 2) / 1a connector, D8 probe / gemcom
- **Component:** src/jobindex/connectors/gem.py _LIST_QUERY/_DETAIL_QUERY, _graphql_count/fetch_detail
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ pre-8039f3d
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 (fixed)
- **Classification:** schema drift (undocumented API behaviour)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** CLOSED
- **Expected behaviour:** Pinned GraphQL documents with $boardId: ID! + board id value return count/detail data.
- **Actual behaviour:** HTTP 400 masked errors for ID!; String! + board id → empty miss; measured correction: $boardId: String! with vanity slug as value returns correct data.
- **Sanitized message:** HTTP 400 (masked GraphQL errors) on pinned documents
- **Reproduction:** POST pinned JobBoardList document with ID! variable; observe 400. Repeat with String! + slug; observe data.
- **Evidence location:** probe-gem/PROBE_EVIDENCE.md; reprobe-gem/PROBE_EVIDENCE.md (id-set SHA 3a165ecc…)
- **Root cause:** Confirmed by measurement: server expects String! slug in the boardId variable (undocumented); board lookup remains valid for company + null-board T1 gate.
- **Affected platforms/components:** gemcom count oracle + detail path.
- **Proposed resolution:** Correct documents to String! + slug in count/detail; contract tests pin corrected documents + wire variables carry slug never board id.
- **Implemented resolution:** Landed 8039f3d; WS-F flip recorded 2026-12-08 after B review (post_read_only=True, commit 46908a4).
- **Fixing commit:** 8039f3d (documents); 46908a4 (flip)
- **Regression test:** tests/connectors/test_gemcom.py contract tests
- **Verification results:** pass — re-probe 8 sends: REST 1 == GraphQL 1, idempotence pair identical, detail 5 fields, PG16 pass; label live-verified WINDOWED; production fit 2.693 s pass
- **Remaining limitations:** Slug-keyed boardId is undocumented behaviour (contract tests pin it); compensationHtml populated shape not measured; api.gem.com robots 403 recorded as no-robots-document (partial).
- **Cross-track dependencies:** B WS-F limiter review complete; two-host domains api.gem.com/jobs.gem.com.
- **Closure justification:** CLOSED 2026-12-10 (D-O2 audit): fix live-verified, preserved (@200bd4c6/98ea7fba lineage, blob-verified), regression-pinned in the current suite (2,917 collection); no outstanding downstream condition in the entry. Residual limitations recorded in remaining_limitations stand as documented risks, not open defects.

### ERR-D-2026-009 — JOIN GraphQL + slug-validation drift — PublicJobsInput renamed; slug key absent from live pages

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D8 probe Packet 3) / 1a connector, D8 probe / joincom
- **Component:** src/jobindex/connectors/join.py QUERY type, _company() slug validation, fixtures
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ pre-8039f3d
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 (fixed)
- **Classification:** schema drift (API + page structure)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** CLOSED
- **Expected behaviour:** Pinned PublicJobsInput type accepted; company page carries slug key for tenant validation.
- **Actual behaviour:** 400 Unknown type PublicJobsInput (current: PublicJobsQueryInput!); live page has zero slug keys — structure is island-page-data pageData.company{domain}.
- **Sanitized message:** HTTP 400 Unknown type "PublicJobsInput"; slug validation failure on live page
- **Reproduction:** POST pinned document → 400. Fetch saxenhammer-co1 company page → no slug key; island-page-data carries domain==slug.
- **Evidence location:** probe-join/PROBE_EVIDENCE.md; reprobe-join/PROBE_EVIDENCE.md
- **Root cause:** Confirmed: upstream renamed input type and moved company identity to island-page-data domain field.
- **Affected platforms/components:** joincom listing + tenant validation + detail salary mapping.
- **Proposed resolution:** Type → PublicJobsQueryInput! + contract assertion; _company() domain rule + canonical/JSON-LD corroboration; island-page-data fixtures; salary from salaryAmountFrom/To + salaryFrequency.
- **Implemented resolution:** Landed 8039f3d; WS-F flip recorded 2026-12-08 (46908a4). Probe recommendations 5–6 (redirect tolerance, challenge-heuristic refinement) recorded, not applied.
- **Fixing commit:** 8039f3d; 46908a4 (flip)
- **Regression test:** tests/connectors/test_joincom.py contract + corroboration-rejection tests
- **Verification results:** pass — re-probe: FULL reconciliation 3==3==3 exact identity set, byte-identical repeat, PG16 listing_complete; label live-verified FULL
- **Remaining limitations:** Populated salary shape not measured; >100-row pageSize cap behaviour not measured; undocumented GraphQL drift risk (type renamed once).
- **Cross-track dependencies:** B WS-F review complete (shared host domain).
- **Closure justification:** CLOSED 2026-12-10 (D-O2 audit): fix live-verified, preserved (@200bd4c6/98ea7fba lineage, blob-verified), regression-pinned in the current suite (2,917 collection); no outstanding downstream condition in the entry. Residual limitations recorded in remaining_limitations stand as documented risks, not open defects.

### ERR-D-2026-010 — Oracle facet FULL proof at >10,000 scale not measured live (drift consumed request ceiling)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D Slice 2 / 1b / oraclerecruiting
- **Component:** src/jobindex/connectors/oracle.py facet-partition walk (facets.py)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 1dac27e
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 — accepted partial (D-3)
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** NOT_MEASURED
- **Expected behaviour:** Facet-partition FULL proof demonstrated live on a >10k board (D08-07 arithmetic at scale).
- **Actual behaviour:** Marriott CX walk drifted on the live board, failed closed into its one re-walk, cumulative 150-request ceiling stopped it mid-re-walk. Flat FULL pass (CX_1 5/5) and facet-route pass (filters reproduce facet counts; categories correctly rejected as non-partition 12,391≠12,392) measured; FULL at scale partial/not measured.
- **Sanitized message:** No defect error; walk terminated INCOMPLETE by design under drift + ceiling
- **Reproduction:** Facet walk on Marriott CX (>10k) within 150-request ceiling; observe drift → re-walk → ceiling stop.
- **Evidence location:** slice2-oracle/EVIDENCE.md (exercise-1 ledger not persisted — recorded defect in evidence handling)
- **Root cause:** Unknown whether drift rate or walk cost dominates; inference labelled estimated in evidence. Fail-closed behaviour confirmed correct.
- **Affected platforms/components:** oraclerecruiting completeness verdict at >10k scale only.
- **Proposed resolution:** One fresh bounded exercise at PAGE_SIZE 200 (~70 requests, new ceiling) OR accept fixture-verified until Step 6.
- **Implemented resolution:** Uzair D-3 (2026-12-09): accept fixture-verified facet proof, retain partial live-at-scale verdict, defer additional live requests.
- **Fixing commit:** —
- **Regression test:** tests/connectors/test_oracle.py facet proof suite (37/37 pass: cap recursion, overlap/drift/end-re-read rejection)
- **Verification results:** partial — fixture-verified FULL; live facet route pass; live FULL at scale not measured
- **Remaining limitations:** FULL closures on >10k Oracle boards rest on fixture proof + fail-closed drift handling until a future authorized exercise measures scale.
- **Cross-track dependencies:** Step 6 packet D-3 disposition recorded.
- **Closure justification:** Not closed: measurement deferred by decision, verdict stays partial.

### ERR-D-2026-011 — Oracle detail endpoint connection resets on CX site (pass on CX_1)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D Slice 2 / 1b / oraclerecruiting
- **Component:** src/jobindex/connectors/oracle.py fetch_detail
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 1dac27e
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2
- **Classification:** external behaviour (site/egress-dependent)
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Detail endpoint returns 200 with description for valid requisition Id on both sampled sites.
- **Actual behaviour:** CX_1: pass (200, 5,474-char description, Id identity check). CX: connection reset ×3 across discovery + probe runs. Separate listing/detail verdicts maintained per Uzair decision.
- **Sanitized message:** Connection reset (transport-level, sanitized)
- **Reproduction:** GET detail for a valid CX requisition from implementation egress; observe reset. Same on CX_1 returns 200.
- **Evidence location:** slice2-oracle/EVIDENCE.md (both runs kept labelled)
- **Root cause:** Unknown — site/egress-dependent; not reproduced as a connector defect (identical code path passes on CX_1).
- **Affected platforms/components:** oraclerecruiting detail verdict on CX-class sites; enrichment convergence for affected tenants.
- **Proposed resolution:** Detail reset treated as transient (retry under limiter admission); re-verify from production-shaped egress at Step 6/hosted activation.
- **Implemented resolution:** Transient classification + Id identity check in connector; verdicts kept separate.
- **Fixing commit:** 1dac27e
- **Regression test:** tests/connectors/test_oracle.py detail-reset transient case
- **Verification results:** partial — CX_1 pass measured; CX fail measured; production egress not measured
- **Remaining limitations:** Resets may recur from production egress; detail-required tenants on affected sites converge slower (fail-closed, closes nothing).
- **Cross-track dependencies:** B enrichment retry semantics (max-4 retries, per-fetch accounting).
- **Closure justification:** Not closed: external site/egress-dependent behaviour; unblock = re-verification from production-shaped egress at Step 6/hosted activation. Transient classification keeps runs fail-closed meanwhile.

### ERR-D-2026-012 — CSOD crawl-delay 10 vs 15 s production worker budget — large-tenant fit risk

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D Slice 1 / 1b / csod
- **Component:** src/jobindex/connectors/csod.py listing walk pacing
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ e079309
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 — Step 6/hosted measurement
- **Classification:** production-fit risk
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** NOT_MEASURED
- **Expected behaviour:** Listing walk completes within the 15 s production worker budget (D08-08: probe duration ≠ production acceptance).
- **Actual behaviour:** Robots Crawl-delay: 10 confirmed live on both hosts. Estimated: tenants ≳50 postings fail a single 15 s run under either B domain model; deadline-safe (incomplete closes nothing). Small-tenant fit depends on B domain-model choice.
- **Sanitized message:** No error; pacing arithmetic vs budget (estimated from measured crawl-delay)
- **Reproduction:** Walk a >50-posting CSOD tenant at crawl-delay pacing under a hard 15 s deadline; observe incomplete (estimated — not yet measured at that scale).
- **Evidence location:** slice1-csod/EVIDENCE.md (nintendoeurope 12/12 inline; cornerstone empty-validated)
- **Root cause:** Confirmed constraint: vendor crawl-delay 10 s spacing × page count exceeds budget at scale; resumable page-per-call streaming is the production shape.
- **Affected platforms/components:** csod tenants ≳50 postings (estimated threshold).
- **Proposed resolution:** Cursor-resumable streaming walks (already the connector shape); B domain-model choice decides small-tenant fit; measure at Step 6/hosted.
- **Implemented resolution:** Connector is deadline-safe by construction (incomplete closes nothing); no pacing override (robots-bound, never overridden).
- **Fixing commit:** —
- **Regression test:** tests/connectors/test_csod.py deadline/incomplete cases
- **Verification results:** partial — live verification pass at sampled scale; production fit at scale estimated, not measured
- **Remaining limitations:** Large-tenant convergence rate unmeasured until Step 6/hosted runs.
- **Cross-track dependencies:** B Gate 1B domain model + crawl_delay_s admission enforcement (B8: csod 10 encoded).
- **Closure justification:** Not closed: fit at scale unmeasured.

### ERR-D-2026-013 — Taleo description-stability hash churn — decoded HTML varies across sessions at equal length

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D Slice 3 / 1b / taleo
- **Component:** src/jobindex/connectors/taleo.py description handling; DEP-C-16 description_stability
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 1dac27e
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 — C/D ruling at Step 6 (G12)
- **Classification:** contract ambiguity (hash inputs)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Same posting yields a stable description hash across runs (change detection depends on it).
- **Actual behaviour:** Same posting, equal decoded length across runs 1–2, different sha256 — initialHistory carries session-varying content.
- **Sanitized message:** Hash mismatch at equal length (measured, sanitized)
- **Reproduction:** Fetch the same Taleo detail in two sessions; compare decoded HTML hashes.
- **Evidence location:** slice3-taleo/EVIDENCE.md (Description stability hash: partial)
- **Root cause:** Suspected: session-varying tokens embedded in initialHistory payload; exact varying spans not yet isolated.
- **Affected platforms/components:** taleo change detection; DEP-C-16 description_stability semantics (Families C/F hash inputs).
- **Proposed resolution:** Normalization ruling (C/D): strip session-varying spans before hashing, or hash normalized text; pin with regression fixtures.
- **Implemented resolution:** Session-token canonicalization was already implemented in _canonicalize_description (jsessionid path params + jsessionid/sessionid query params stripped before hashing/storage; DEP_C_16 description_stability declares it). D-O2 audit found it unpinned by tests; regression test added.
- **Fixing commit:** af4694b
- **Regression test:** Pending ruling (hash-stability fixture pair)
- **Verification results:** pass (local, 2026-12-10): test_taleo.py 38 passed incl. test_description_session_tokens_canonicalized (two session variants hash identically, tokens absent).
- **Remaining limitations:** Other session-varying fragments beyond jsessionid/sessionid forms would still churn; none measured in captures.
- **Cross-track dependencies:** Track C contract-v1 description_stability refresh (G12).
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 G12 C/D confirmation that canonicalization scope suffices for downstream normalized-text hashing.

### ERR-D-2026-014 — Coverage-document tests fail at HEAD — platforms.md rows implemented without coverage.md regeneration (G14b)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-G (reconciliation) / 1b close-out / all (docs)
- **Component:** docs/coverage.md vs docs/platforms.md; tests: test_coverage.py, test_platform_inventory.py
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ b63b922
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P1 — Step 6 gate G14b
- **Classification:** defect (documentation consistency)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** G14b; step6-2026-12-09/coverage-perf-operator:G14b (coverage regeneration defect, twofold)
- **Status:** VERIFIED
- **Expected behaviour:** Coverage column generated from evidence agrees row-for-row with platforms.md; broad suite green.
- **Actual behaviour:** test_coverage.py::test_writes_markdown_and_json and test_platform_inventory.py::test_coverage_matches_recorded_evidence fail: Wave 1b rows set implemented without coverage.md regeneration. Invisible to D8 connectors-only scope.
- **Sanitized message:** Assertion failures in the two named coverage tests (sanitized)
- **Reproduction:** Run broad offline suite at b63b922 (proxy-clean); observe the two failures.
- **Evidence location:** test-count-reconciliation/EVIDENCE.md (defect 2); integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §1 G14b
- **Root cause:** Superseded (2026-12-09): twofold — (1) stale Wave 1a expectations (26/52) in coverage tests, and (2) Oracle/Phenom short-name evidence gap (test files test_oracle.py/test_phenom.py vs platform keys oraclerecruiting/phenompeople) computing outstanding; the seed attribution (platforms.md rows without regeneration) was incomplete.
- **Affected platforms/components:** Broad-suite acceptance claim; Step 6 gate G14b.
- **Proposed resolution:** Regenerate coverage.md (+JSON) via python -m jobindex.cli coverage from recorded evidence; re-run full broad suite.
- **Implemented resolution:** Fixed 2026-12-09 (G14b): test/fixture renames to test_oraclerecruiting.py/test_phenompeople.py (renamed suites 95 passed), expectations corrected to 33 implemented/45 outstanding, docs/coverage.md regenerated (Implemented 33/78, Outstanding 45/78, Tested 0, Verified 0 — no inflation).
- **Fixing commit:** — (uncommitted; coordinator commits)
- **Regression test:** The two failing tests themselves
- **Verification results:** pass — both coverage tests green; candidate clean-worktree broad run 2,572 passed/1 failed (sole failure pre-existing env test_deployment_entrypoint_rejects_local_opt_in, separate entry; S1 at pin green)
- **Remaining limitations:** None for G14b; broad-suite acceptance at integration re-runs on the integrated candidate.
- **Cross-track dependencies:** Step 6 G14b; S1 collection guard depends on final counts.
- **Closure justification:** Verified: G14b pass measured; CLOSED at Step 6 consolidation when preserved.

### ERR-D-2026-015 — Wave 1a offline count underreported: 2,240 vs reproducible 2,269+1 (reporting defect)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-G (reconciliation) / 1a reporting / n/a (test reporting)
- **Component:** Wave 1a verification reporting (IMPLEMENTATION_CHECKPOINT.md Milestones 2–3)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 200bd4c6 era
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** low / P3 — record correction at Step 6 (G14c)
- **Classification:** reporting defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Reported offline pass count reproducible from the recorded command/environment.
- **Actual behaviour:** Reported 2,240; reproducible figure is 2,269 passed + 1 pre-existing env failure under both environments tested (NO_PROXY-broken env gives 2,232+38 — matches neither). Original run's filter/env unrecorded.
- **Sanitized message:** Count mismatch 29 (sanitized; collection proves no tests missing)
- **Reproduction:** Collect + run broad scope at Wave 1a tree 5d1ddae, PYTHONPATH pinned, proxy-clean: 2,269+1.
- **Evidence location:** test-count-reconciliation/EVIDENCE.md (defect 1; decomposition 2240+29−457+303−7=2108)
- **Root cause:** Unknown — original filter/environment unrecorded; collection diff proves the test population was complete (0 genuine removals across waves).
- **Affected platforms/components:** Historical record only; no coverage impact (verified).
- **Proposed resolution:** Correct the record to 2,269+1 at Step 6 consolidation (G14c).
- **Implemented resolution:** Reconciliation complete 2026-12-09; record correction rides Step 6.
- **Fixing commit:** —
- **Regression test:** Reconciliation node-ID diffs (work/ artifacts)
- **Verification results:** pass — delta fully decomposed; coverage intact (shared security 33→34 gzip test only; boundary 8=8)
- **Remaining limitations:** Original run conditions unrecoverable; labelled partial in evidence.
- **Cross-track dependencies:** Step 6 G14c.
- **Closure justification:** Verified explained; closes when record correction lands at Step 6.

### ERR-D-2026-016 — NO_PROXY bracketed-IPv6 entries break httpx trust_env in local runs (environment fragility)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D/E (E5 baseline investigation) / all (local env) / n/a (environment)
- **Component:** VM environment NO_PROXY=[::1] entries vs httpx client init (context.py)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ n/a
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** low / P3
- **Classification:** environmental failure
- **Evidence label:** environmental
- **Occurrences:** 10
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:ERR-D-2026-030; d-b-sap-avature:ERR-D-2026-031; d-b-sap-avature:ERR-D-2026-040; d-c-engine-deel-freshteam:ERR-D-2026-033; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:none (environment defect, no P-ID in this team; cf. Talenetic team ERR-D-2026-031); comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:ERR-D-2026-031
- **Status:** TRIAGED
- **Expected behaviour:** Local offline suites run clean under ambient environment.
- **Actual behaviour:** With proxy vars unset but NO_PROXY [::1] retained: 14 test_context failures (InvalidURL Invalid port ':1]'); broad scope 38 failures. Sanitizing NO_PROXY → clean. CI lacks the artifact (S1 green).
- **Sanitized message:** httpx.InvalidURL: Invalid port: ':1]' (sanitized)
- **Reproduction:** Run tests/connectors/test_context.py with ambient NO_PROXY containing [::1] and proxy vars unset.
- **Evidence location:** test-count-reconciliation/EVIDENCE.md (defect 3); E5 baseline investigation record (memory 2026-12-08); integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Tests Environment line; integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Errors ERR-D-2026-030; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature 031; avature/EVIDENCE.md §11; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 040; sapsuccessfactors/EVIDENCE.md Errors original 034; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #7; integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md header Environment note; integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md header Environment note; integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md Offline verification; comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-031; integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-031 + Offline env; comprehensive-2026-12-09/coordinator-registration/EVIDENCE.md (lowercase no_proxy recurrence: initial 37-failure run traced to ambient lowercase no_proxy IPv6 entries)
- **Root cause:** Confirmed: bracketed IPv6 NO_PROXY entries break httpx URL parsing at client init in this VM image.
- **Affected platforms/components:** Local verification runs only; hosted/CI unaffected (measured).
- **Proposed resolution:** Sanitize NO_PROXY in all local run commands (standing practice); optional conftest hardening at integration (outside D scope).
- **Implemented resolution:** Standing run discipline adopted (proxy-clean env incl. NO_PROXY) across Wave 1b/2 verification.
- **Fixing commit:** —
- **Regression test:** n/a (environment)
- **Verification results:** pass (mitigation) — clean runs reproduced under sanitized env by every reporting team; failure reproduced under ambient env (InvalidURL Invalid port ':1]'); status remains TRIAGED: environment artifact persists, discipline-dependent
- **Remaining limitations:** VM image unchanged; discipline-dependent.
- **Cross-track dependencies:** E5 closure rider; Step 6 S1 environments must sanitize or test_context fails at init.
- **Closure justification:** Not closed: environment artifact persists; mitigated by run discipline.

### ERR-D-2026-017 — PERF-2026-12-08-02: canonical trigger aborts ingest commit (B-owned; D reproduction duty)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** B (owner) / D-G (reproduction) / Step 6 / ingestion (all sources)
- **Component:** Canonical-job trigger on ingest commit path (B §39.15)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ B-side
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate; affected production paths not accepted until resolved (Uzair 2026-12-09)
- **Classification:** ingestion-integrity defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** PERF-2026-12-08-02; step6-2026-12-09/coverage-perf-operator:PERF-2026-12-08-02 (G6)
- **Status:** FIXED
- **Expected behaviour:** Ingest commit completes; canonical trigger does not abort the transaction.
- **Actual behaviour:** Canonical trigger aborts ingest commit (B-measured).
- **Sanitized message:** Ingest commit abort via canonical trigger (sanitized; B evidence)
- **Reproduction:** B reproduction in §39.15 record; D Step 6 reproduction harness in flight (2026-12-09).
- **Evidence location:** ASSIGNMENT_REGISTRY.md (OP-A entry); STEP6_PACKET.md §2; integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §2 PERF-02; perf_results.json PERF-2026-12-08-02 (committed:false)
- **Root cause:** B-side (see B §39.15); D records reproduction verdicts only.
- **Affected platforms/components:** All ingestion paths touching the canonical trigger.
- **Proposed resolution:** B OP-A repair executes first (approved); D verifies via Step 6 reproduction.
- **Implemented resolution:** B-side fix exists on B branch (not integrated); D reproduction complete. Status INVESTIGATING until integrated candidate passes the same harness.
- **Fixing commit:** Track B candidate (B24 6fb4696 for PERF-02; Phase D candidate for PERF-04) — not yet in D tree
- **Regression test:** Step 6 PERF reproduction (in flight)
- **Verification results:** Fixed and verified on Track B candidate (pass, PG16+PG17): B24 union pulls the full duplicate component (transitive closure + cluster co-membership, Gate C lock order preserved); harness PERF-02 PASS on PG16+PG17 ({A,B,C} one cluster, one canonical). D reproduction harness (perf_repro.py) is the Step 6 G6/G7/G8 acceptance test on the integrated candidate — integrated run outstanding, so not VERIFIED for D closure.
- **Remaining limitations:** Production-path acceptance blocked until resolved + verified.
- **Cross-track dependencies:** Track B owner; Step 6 gate.
- **Closure justification:** Not closed: FIXED on B candidate with harness pass there; VERIFIED/CLOSED only after the harness passes on the actual integrated candidate (Step 6 G6–G8).

### ERR-D-2026-018 — PERF-2026-12-08-03: cross-cluster steal in dedup/persistence (B-owned; D reproduction duty)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** B (owner) / D-G (reproduction) / Step 6 / dedup/persistence (all sources)
- **Component:** Cross-cluster claim/dedup path (B §39.15)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ B-side
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate
- **Classification:** ingestion-integrity defect
- **Evidence label:** confirmed
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** PERF-2026-12-08-03; PERF-2026-12-08-03b; step6-2026-12-09/coverage-perf-operator:PERF-2026-12-08-03 (G7) organic; step6-2026-12-09/coverage-perf-operator:PERF-2026-12-08-03b (G7) two pre-existing clusters
- **Status:** FIXED
- **Expected behaviour:** Cluster ownership cannot be stolen across clusters during concurrent ingestion.
- **Actual behaviour:** Cross-cluster steal reproduced B-side (OP-A scope).
- **Sanitized message:** Cross-cluster steal (sanitized; B evidence)
- **Reproduction:** B reproduction; D Step 6 reproduction harness in flight.
- **Evidence location:** ASSIGNMENT_REGISTRY.md (OP-A entry); STEP6_PACKET.md §2; integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §2 PERF-03; perf_results.json PERF-2026-12-08-03; integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §2 PERF-03b; perf_results.json PERF-2026-12-08-03b
- **Root cause:** B-side; D records reproduction verdicts only.
- **Affected platforms/components:** Dedup correctness under concurrency (all sources).
- **Proposed resolution:** B OP-A repair first; D verifies at Step 6.
- **Implemented resolution:** B-side repair exists on B branch (not integrated); D reproductions complete (PERF-03 + 03b scenarios under this ID). Status INVESTIGATING until integrated pass.
- **Fixing commit:** Track B candidate (B24 6fb4696 for PERF-02; Phase D candidate for PERF-04) — not yet in D tree
- **Regression test:** Step 6 PERF reproduction (in flight)
- **Verification results:** Fixed and verified on Track B candidate (pass, PG16+PG17): PERF-03b PASS on B candidate. Organic case: pairs at 0.75/0.80 are below the contract 0.85 duplicate threshold (C-3) and correctly stay unclustered — threshold-scope, not a defect; D harness expectation corrected to contract-threshold pairs, threshold unchanged (matching-semantics change would need Uzair approval). B-side adversarial bridge/hard-negative dedup cases at 0.85 outstanding. D reproduction harness (perf_repro.py) is the Step 6 G6/G7/G8 acceptance test on the integrated candidate — integrated run outstanding, so not VERIFIED for D closure.
- **Remaining limitations:** Production-path acceptance blocked until resolved + verified.
- **Cross-track dependencies:** Track B owner; Step 6 gate.
- **Closure justification:** Not closed: FIXED on B candidate with harness pass there; VERIFIED/CLOSED only after the harness passes on the actual integrated candidate (Step 6 G6–G8).

### ERR-D-2026-019 — PERF-2026-12-08-04: Greenhouse-path dedup invocation gap (B15 flag; D reproduction duty)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** B (owner) / D-G (reproduction) / Step 6 / greenhouse + generic ingestion paths
- **Component:** greenhouse_ingestion dedup invocation vs generic path
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ B-side
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate
- **Classification:** ingestion-integrity defect (suspected equivalence gap)
- **Evidence label:** confirmed
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** PERF-2026-12-08-04; step6-2026-12-09/coverage-perf-operator:PERF-2026-12-08-04 (G8); PERF-2026-12-10-04
- **Status:** FIXED
- **Expected behaviour:** Greenhouse ingestion invokes dedup equivalently to the generic path; cross-source duplicates cluster identically.
- **Actual behaviour:** B15 flagged greenhouse_ingestion may not invoke dedup equivalently; equivalence unverified — connector ingestion paths must not be declared equivalent until verified.
- **Sanitized message:** Dedup invocation divergence suspected (sanitized; B15 flag)
- **Reproduction:** Cross-source duplicate via Greenhouse + generic source; compare clustering outcome (D harness in flight).
- **Evidence location:** ASSIGNMENT_REGISTRY.md PERF-04 entry (2026-12-09); Track B Phase D notice; integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §2 PERF-04; perf_results.json PERF-2026-12-08-04; Track B sweep B65 (bc0c7bd) PERF-2026-12-10-04 closure-equivalence fix record (2026-12-10)
- **Root cause:** Confirmed by reproduction + code inspection: greenhouse_ingestion.py does not invoke dedup (_assign_dedup absent) for its own jobs.
- **Affected platforms/components:** Greenhouse-sourced jobs' dedup/occurrence behaviour; S3 verified path claims.
- **Proposed resolution:** Reproduce equivalence; B fixes invocation gap if confirmed; D re-verifies.
- **Implemented resolution:** Reproduction complete 2026-12-09; B fix pending integration. Status INVESTIGATING. B65 (bc0c7bd, 2026-12-10): Greenhouse closure path gained the C-4 mass-closure guard it lacked (it closed 25/30 where the generic path defers all); guard semantics now identical to the generic path. Second manifestation of the equivalence gap (dedup invocation, then closure guard), recorded as occurrence 2 under this ID.
- **Fixing commit:** Track B candidate (B24 6fb4696 for PERF-02; Phase D candidate for PERF-04) — not yet in D tree; B65 bc0c7bd (closure-equivalence remainder) — B candidate, not yet in D tree
- **Regression test:** Step 6 Greenhouse dedup-equivalence reproduction (in flight)
- **Verification results:** Fixed and verified on Track B candidate (pass, PG16+PG17): PERF-04 PASS on B Phase D candidate (Greenhouse path invokes dedup equivalently); Greenhouse closure equivalence remains part of Step 6. D reproduction harness (perf_repro.py) is the Step 6 G6/G7/G8 acceptance test on the integrated candidate — integrated run outstanding, so not VERIFIED for D closure. B65 (2026-12-10): closure-equivalence tests pass both directions; sweep 8/8 on PG16+PG17 (B-side, pass). The closure-equivalence remainder of PERF-04 closes locally B-side; D's G8 integrated re-run on the integrated candidate remains the closure authority — integrated run outstanding, so lifecycle stays FIXED (B candidate), not VERIFIED for D closure.
- **Remaining limitations:** Dedup-invocation and closure-guard equivalence fixed B-side (B24/B65); equivalence unclaimed for D closure until the G8 harness passes on the integrated candidate.
- **Cross-track dependencies:** Track B owner; Step 6 gate.
- **Closure justification:** Not closed: FIXED on B candidate (dedup invocation B24/Phase D; closure-equivalence remainder B65 bc0c7bd, sweep 8/8 PG16+PG17 B-side). VERIFIED/CLOSED only after D's G8 harness passes on the actual integrated candidate (Step 6 G6–G8) — authority unchanged by B65.

### ERR-D-2026-020 — Comeet connector live-blocked: publisher token required

- **Discovered:** 2026-12-07
- **Team / wave / platform:** D (S7/Wave 1a scoping) / pre-1a (out of -03 scope) / comeet
- **Component:** Comeet public API access
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ n/a
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P3 — credential policy (U-D4)
- **Classification:** external restriction (authentication)
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Public read route for job listings.
- **Actual behaviour:** Connector implemented but live-BLOCKED without a publisher token; operator domain provisioned (B8), token pending. No circumvention attempted.
- **Sanitized message:** Authentication required (sanitized)
- **Reproduction:** Attempt public listing fetch without token; observe auth barrier.
- **Evidence location:** Discovery spec (platform-api-discovery-2026-12-07); MEMORY Comeet entry
- **Root cause:** Confirmed: platform requires publisher token for the API route.
- **Affected platforms/components:** comeet live verification + activation.
- **Proposed resolution:** U-D4 credential policy decision (recommendation: no credentialed integrations in -03 scope); token provisioned only under an approved credential route.
- **Implemented resolution:** None — blocked by design until credential decision.
- **Fixing commit:** —
- **Regression test:** Fixture suite passes offline
- **Verification results:** partial — implemented + fixture-verified; live not measured (blocked)
- **Remaining limitations:** Live verification impossible without authorized token.
- **Cross-track dependencies:** U-D4 credential policy (Uzair decision); B8 operator domain provisioned.
- **Closure justification:** Not closed: external restriction stands.

### ERR-D-2026-021 — Recruitee API sunset 2027-02-10 — token/route change outstanding

- **Discovered:** 2026-12-07
- **Team / wave / platform:** D (S7) / maintenance (U-D4) / recruitee
- **Component:** Recruitee connector token route
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ S7 preserved
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P3 — dated maintenance
- **Classification:** external change (scheduled deprecation)
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** DEFERRED
- **Expected behaviour:** Connector route remains valid.
- **Actual behaviour:** 2027 token change outstanding; sunset 2027-02-10 recorded. Connector live-verified 2026-12-07 on current route.
- **Sanitized message:** n/a (scheduled upstream change)
- **Reproduction:** n/a — calendar-bound; re-verify route before sunset.
- **Evidence location:** Discovery spec; MEMORY Recruitee entry (2027 token change outstanding)
- **Root cause:** Confirmed upstream deprecation schedule (vendor-announced).
- **Affected platforms/components:** recruitee after 2027-02-10 if unmaintained.
- **Proposed resolution:** Separate maintenance prompt before sunset (may reuse D3 feed template); token maintenance is U-D4 scope.
- **Implemented resolution:** None yet — deferred by U-D4 separation.
- **Fixing commit:** —
- **Regression test:** Existing fixture suite
- **Verification results:** pass (current route, 2026-12-07); post-sunset not measured
- **Remaining limitations:** Hard date 2027-02-10.
- **Cross-track dependencies:** U-D4 token maintenance separate prompt.
- **Closure justification:** Not closed: deferred maintenance with fixed deadline.

### ERR-D-2026-022 — SmartRecruiters wrong-identifier trap — T1–T3 test obligation

- **Discovered:** 2026-12-07
- **Team / wave / platform:** D (S7) / 1a-adjacent (out of -03 scope) / smartrecruiters
- **Component:** SmartRecruiters tenant-identifier validation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ S7 preserved
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P3
- **Classification:** verification obligation (wrong-identifier trap)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Wrong tenant identifier rejected as invalid tenant — never read as empty board or another tenant's data.
- **Actual behaviour:** Trap class identified in discovery (wrong-identifier returns plausible-but-wrong data risk); T1–T3 tests are the standing obligation for this connector family.
- **Sanitized message:** n/a (trap class, not an observed failure)
- **Reproduction:** Query with a wrong-but-wellformed identifier; assert invalid-tenant verdict, zero postings attributed.
- **Evidence location:** Discovery spec; -03 scope note (SmartRecruiters trap = T1–T3 obligation); robots/limiter decisions pending per MEMORY
- **Root cause:** Confirmed trap class from discovery measurement (platform behaviour).
- **Affected platforms/components:** smartrecruiters tenant validation; pattern applies wave-wide (T1–T3 standard).
- **Proposed resolution:** T1–T3 tests pinned in connector suite; robots + limiter decisions at Step 6.
- **Implemented resolution:** Trap closed in code: _posting now rejects any posting whose company.identifier differs from the tenant company (T1 listing, T2 detail); T3 synthetic-empty (unknown identifier -> 200 totalFound 0) remains indistinguishable in-connector and is guarded by onboarding slug validation (documented).
- **Fixing commit:** af4694b
- **Regression test:** tests/connectors smartrecruiters T1–T3 cases
- **Verification results:** pass (local, 2026-12-10): test_smartrecruiters.py 48 passed incl. test_wrong_identifier_trap_t1_t2; tenant-isolation and empty-oracle tests unchanged.
- **Remaining limitations:** Unknown-identifier synthetic empty cannot be distinguished from a legitimately empty board at API level; onboarding validation is the guard.
- **Cross-track dependencies:** B limiter encoding; Step 6 DEP-C-16 refresh.
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 robots/limiter dispositions for this platform.

### ERR-D-2026-023 — eJobSite: no real board located within the authorized research scope (D08-02 label constraint)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D8 probe Packet 4 + re-probe) / 1a/D8 / ejobsitesoftwarecom
- **Component:** Real-board sourcing (vendor clients list)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ n/a
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P3 — onboarding-time sourcing
- **Classification:** external restriction (sourcing)
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** A real production board available for FULL live verification (D08-02: FULL-capable only on a verified real board).
- **Actual behaviour:** No real board located within the authorized research scope: 5+ vendor-listed clients dead/migrated (NXDOMAIN, TLS mismatch, timeouts, migrated); one further candidate timed out (60 s). This is not proof that no real board exists. Demo-board FULL loop + PG16 linkage verified.
- **Sanitized message:** Candidate hosts unreachable/migrated (sanitized; no slugs guessed)
- **Reproduction:** Bounded sourcing from ejobsitesoftware.com/clients/ verbatim list only; observe dead/migrated outcomes.
- **Evidence location:** probe-ejobsite/PROBE_EVIDENCE.md; reprobe-ejobsite/PROBE_EVIDENCE.md (41/150 cumulative sends)
- **Root cause:** Confirmed within scope: vendor-listed client boards are dead or migrated; self-hosted variance unmeasured.
- **Affected platforms/components:** ejobsitesoftwarecom label ceiling: DOCUMENTED until real-board verification at onboarding.
- **Proposed resolution:** Source a real board at tenant onboarding; run FULL loop + identity + PG linkage; flip label on measured pass.
- **Implemented resolution:** Demo-loop defects closed (ERR-D-2026-005/006); sourcing remains blocked.
- **Fixing commit:** —
- **Regression test:** Demo-loop tests pass; real-board tests pending sourcing
- **Verification results:** partial — demo FULL pass measured; real-board verification not measured (blocked)
- **Remaining limitations:** Self-hosted board variance (latency 45 s-class slow periods observed in discovery era) unmeasured.
- **Cross-track dependencies:** Onboarding process; DEP-D-01 fix (ERR-D-2026-001) is the persistence prerequisite.
- **Closure justification:** Not closed: sourcing blocked within authorized scope.

### ERR-D-2026-024 — A24 DNS-rebinding IP pinning not measured in sandbox (all live verifications)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (all live verifications) / 1a/1b / all connectors (shared context)
- **Component:** src/jobindex/connectors/context.py destination validation + pinning
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 8039f3d era
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 — activation prerequisite
- **Classification:** verification gap (environment)
- **Evidence label:** unmeasured risk
- **Occurrences:** 14
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-033; d-b-paylocity-icims:ERR-D-2026-12-09-DB5; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:none (not-measured gaps); comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:none (gaps: template variance, cursor bound, production fit, A24); comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:none (gaps: production fit, unobserved fields, single-tenant, A24/A22)
- **Status:** NOT_MEASURED
- **Expected behaviour:** Connection pinned to validated IP with Host/SNI preserved, verified against rebinding.
- **Actual behaviour:** Sandbox synthetic DNS (198.18/15) prevents socket pinning measurement; DoH validation + delegating transport used in every live verification. Destination validation pass; pinning not measured.
- **Sanitized message:** n/a (environment limitation, disclosed in every probe evidence)
- **Reproduction:** Requires pinning-capable environment (real DNS + socket control); not reproducible in sandbox.
- **Evidence location:** STEP6_PACKET.md §3 (A24 row); every probe/reprobe evidence A24 note; integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Verdicts A24 pinning row; integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Design; §Live verification environment; §Coverage; integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Design A22 line; §Skipped / not measured; integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Live verification; §Not checked A24/A22 bullets; integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Dayforce Live verification; Errors #7; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Live verification; Errors DB5; Skipped; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Skipped; avature/EVIDENCE.md §10; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/sapsuccessfactors/EVIDENCE.md Security; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md header; ENGINE_DESIGN.md Contract rules (A24); integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md header + Not checked/skipped; integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md header + Limitations; integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md Limitations; jboard_pack.md; jobiqo_pack.md; jobboardly_pack.md Limitations; integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md Limitations + Live verification; jobmount.md; talenetic.md; integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md Verdicts + Skipped/not measured; exenzo.md; jobboardhq.md; nodex.md
- **Root cause:** Confirmed environment limitation, not a code defect (pinning code present per Milestone 1 verification).
- **Affected platforms/components:** Activation claims for all connectors (A24 acceptance).
- **Proposed resolution:** Verify pinning in a pinning-capable environment before activation claims (Step 6/hosted).
- **Implemented resolution:** Destination validation (all A/AAAA globally routable) verified; pinning code implemented Milestone 1.
- **Fixing commit:** —
- **Regression test:** Shared-security destination-validation tests pass offline
- **Verification results:** partial (2026-12-10): pinning logic D-side verified (Gate 5 M11/M12 covered cells, test_shared_security.py); production-network pinning behaviour not measured (sandbox egress limits).
- **Remaining limitations:** No activation claim may rest on A24 until measured.
- **Cross-track dependencies:** F security disposition; hosted activation gate.
- **Closure justification:** Not closed: measurement pending suitable environment.

### ERR-D-2026-025 — D coverage-migration PG17 cycle not measured

- **Discovered:** 2026-12-08
- **Team / wave / platform:** D (D7) / 1a/1b (Step 6 G14) / n/a (migrations)
- **Component:** 0026_wave1a_coverage (provisional) upgrade/downgrade/re-upgrade on PG17
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 200bd4c6 era
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2 — Step 6 gate G14
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** NOT_MEASURED
- **Expected behaviour:** Migration cycle verified on PG16 and PG17 with explicit revisions.
- **Actual behaviour:** PG16 cycle pass (15/15 rows each direction); PG17 local check not measured (binaries unavailable in VM during the run; S1 CI matrix covers PG17 at integration).
- **Sanitized message:** n/a
- **Reproduction:** Run explicit-revision upgrade/downgrade/re-upgrade against disposable PG17.
- **Evidence location:** IMPLEMENTATION_CHECKPOINT.md Milestones 2–3; STEP6_PACKET.md G14
- **Root cause:** Confirmed environment limitation at measurement time.
- **Affected platforms/components:** Step 6 migration acceptance (renumbered coverage migrations).
- **Proposed resolution:** PG17 cycle at Step 6 (B/E harnesses exist: pg17-fresh cluster pattern).
- **Implemented resolution:** PG16 verified; PG17 pending Step 6.
- **Fixing commit:** —
- **Regression test:** Migration cycle tests (explicit revisions; never bare upgrade head)
- **Verification results:** Partial: full tests/db suite passes on PG17 (383/0/12 @0026, coordinator-db-fix) proving engine parity for the current graph; the D coverage-migration upgrade/downgrade/re-upgrade cycle itself remains not measured — Step 6 central numbering + explicit-revision cycle outstanding.
- **Remaining limitations:** Wave 2/3 coverage data migration not yet created (central numbering at Step 6); its PG16+PG17 migration cycle is the outstanding measurement.
- **Cross-track dependencies:** E 0025 first; central allocation; S1 PG16+PG17 legs (Uzair dispatch).
- **Closure justification:** Not closed: PG17 cycle pending.

### ERR-D-2026-026 — SEC-08 hosted-activation blocker (Track F-owned dependency)

- **Discovered:** 2026-12-08
- **Team / wave / platform:** F (owner) / D (dependency) / hosted activation / hosted platform
- **Component:** Hosted activation security gate (F register)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ n/a
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 for activation; not a local-integration blocker
- **Classification:** external dependency (cross-track)
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** SEC-08
- **Status:** BLOCKED
- **Expected behaviour:** Hosted activation security disposition complete before any production activation claim.
- **Actual behaviour:** SEC-08 remains a hosted-activation blocker; D activation claims wait on F disposition. Local Step 6 integration is unaffected.
- **Sanitized message:** n/a (F register item)
- **Reproduction:** n/a D-side; F owns reproduction/disposition.
- **Evidence location:** STEP6_PACKET.md §3 (SEC-08 row); F coordination records
- **Root cause:** F-owned; D records dependency only.
- **Affected platforms/components:** Production activation of every connector; no effect on local implementation/integration.
- **Proposed resolution:** F disposition under its own prompt; D re-checks at activation gate.
- **Implemented resolution:** None D-side (by ownership).
- **Fixing commit:** —
- **Regression test:** n/a D-side
- **Verification results:** blocked — F disposition pending
- **Remaining limitations:** Hosted stays revision 0021, extraction off, zero publication approvals.
- **Cross-track dependencies:** Track F owner; M23 0 classes permitted stands.
- **Closure justification:** Not closed: F-owned blocker.

### ERR-D-2026-027 — Live disabled-feed tenant not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** eligibility T1/T2/T3
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Live disabled tenant sampled
- **Actual behaviour:** Eligibility pass offline; live disabled-tenant case not measured (no disabled tenant sampled)
- **Sanitized message:** disabled (404/403 + board alive) → FeedDisabledError proven offline only
- **Reproduction:** Offline tests only
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Verdicts Eligibility row; §Skipped / not measured
- **Root cause:** Unknown — no disabled tenant sampled
- **Affected platforms/components:** Eligibility live verdict; feed disablement prevalence (D3 risk 3)
- **Proposed resolution:** Onboarding probes measure via eligibility machine
- **Implemented resolution:** Offline eligibility machine
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 49 Teamtailor tests; eligibility offline cases
- **Verification results:** offline pass; live not measured
- **Remaining limitations:** Feed disablement prevalence across real tenants unknown
- **Cross-track dependencies:** Onboarding / coordinator
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-028 — Upstream gzip presence not measured live

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** feeds gzip seam W2-M2
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Live gzip-encoded feed observed
- **Actual behaviour:** Gzip round-trips through ConnectorContext offline; live responses arrived unencoded (content-encoding null in ledger — upstream gzip presence not measured live)
- **Sanitized message:** content-encoding null in ledger
- **Reproduction:** Live ledger 23 sends across three harness runs
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Verdicts Gzip seam row
- **Root cause:** Unknown — upstream did not send gzip in this run
- **Affected platforms/components:** W2-M2 live verdict
- **Proposed resolution:** none stated
- **Implemented resolution:** Offline gzip seam verified single page + full chain
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** gzip round-trip tests in 49-test suite
- **Verification results:** offline pass; live not measured
- **Remaining limitations:** Upstream gzip behaviour unproven live
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-029 — Custom-domain tenant live check not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** tenant identity host-keyed
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Custom-domain tenant verified live
- **Actual behaviour:** Host-keyed identity proven offline; both live tenants are *.teamtailor.com (career.teamtailor.com, huaweisweden.teamtailor.com)
- **Sanitized message:** Custom-domain tenant live check skipped
- **Reproduction:** Live tenants only career (19 postings) and huaweisweden (26 postings)
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Skipped / not measured
- **Root cause:** Unknown — no custom-domain tenant sampled
- **Affected platforms/components:** Tenant identity live coverage
- **Proposed resolution:** none stated
- **Implemented resolution:** Offline host-keyed identity proof
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** offline tests
- **Verification results:** offline pass; live not measured
- **Remaining limitations:** Custom domain behaviour unproven live
- **Cross-track dependencies:** DEP-D-01 URL policy host-keyed tenants
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-030 — Natural multi-page board at default page size not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** chain pagination next_url
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Natural multi-page board >~26 jobs at default page size
- **Actual behaviour:** Chain measured via per_page=2 seed: 10 pages, 19 postings, 19 distinct == total_expected 19, 21.79 s at 0.5 rps; default page size ≥26 measured, both tenants single-page at default
- **Sanitized message:** Natural multi-page board not sampled
- **Reproduction:** career per_page=2 walk
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Live verification detail; §Skipped
- **Root cause:** Unknown — sampled boards below natural multi-page threshold
- **Affected platforms/components:** Chain-exhaustion natural-shape confidence
- **Proposed resolution:** none stated
- **Implemented resolution:** per_page=2 measured chain mechanics
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** chain tests offline
- **Verification results:** measured via seeded pagination; natural not measured
- **Remaining limitations:** Boards >~26 jobs at default size unproven live
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-031 — Salary/remote corpus rates not re-measured at corpus scale

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** field mapping salary/remote
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Corpus-scale salary/remote rates vs spec ~5% estimate
- **Actual behaviour:** career salary 1/19, remote 0/19; spec's ~5% estimate not re-measured at corpus scale
- **Sanitized message:** salary 1/19 on career
- **Reproduction:** Live career 19 postings
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Live verification detail; §Skipped
- **Root cause:** Unknown — corpus not sampled
- **Affected platforms/components:** Field coverage estimates
- **Proposed resolution:** none stated
- **Implemented resolution:** Absent stays null mapping
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** mapping tests
- **Verification results:** not measured at corpus scale
- **Remaining limitations:** Corpus rates unknown
- **Cross-track dependencies:** Track C field coverage if applicable — not stated
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-032 — Future cross-host next_url chain would fail closed

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** next_url host-pinning
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** VERIFIED
- **Expected behaviour:** Chain continues if Teamtailor moves to CDN-hosted next_url
- **Actual behaviour:** next_url host-pinning rejects cross-host chains by design; a future CDN-hosted chain would fail closed (safe direction, labelled)
- **Sanitized message:** off-host feed/item/next_url rejected
- **Reproduction:** Offline off-host rejection tests
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Risks; §Verdicts Eligibility row
- **Root cause:** Unknown — hypothetical future upstream change
- **Affected platforms/components:** Multi-page chain availability if upstream changes host
- **Proposed resolution:** none stated; fail-closed accepted as safe direction
- **Implemented resolution:** Host-pinning rejection
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** off-host rejection tests
- **Verification results:** pass (local): test_next_url_off_host_rejected + test_next_url_cycle_fails_closed pin fail-closed behaviour (test_teamtailor.py green 2026-12-10).
- **Remaining limitations:** Would require policy change if CDN chain appears
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: VERIFIED locally; CLOSED at Step 6 consolidation. Cross-host chains remain fail-closed by design.

### ERR-D-2026-033 — Cursor id+hash bound 20,000 items fails closed incomplete beyond bound

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Teamtailor
- **Component:** cursor pagination
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none
- **Status:** VERIFIED
- **Expected behaviour:** Boards beyond bound complete
- **Actual behaviour:** Cursor carries id+hash set (bounded 20,000 items); boards beyond bound fail closed incomplete rather than truncating
- **Sanitized message:** bounded 20,000 items
- **Reproduction:** Design bound stated; no >20,000 board sampled (max 26 live)
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Risks
- **Root cause:** Unknown — bound is design limit per evidence
- **Affected platforms/components:** Very large Teamtailor boards >20,000
- **Proposed resolution:** none stated
- **Implemented resolution:** Fail-closed incomplete, no truncation
- **Fixing commit:** af4694b
- **Regression test:** none stated for bound
- **Verification results:** pass (local, 2026-12-10): test_item_bound_fails_closed pins MAX_ITEMS bound (monkeypatched bound, feed exceeds -> ConnectorParseError, run incomplete).
- **Remaining limitations:** Large-board completion blocked by bound
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: VERIFIED locally; CLOSED at Step 6 consolidation. Bound value 20,000 unchanged.

### ERR-D-2026-034 — Transient suite failures from parallel sibling WIP in shared worktree (incl. Phenom 6 failures during A22 migration)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1); D coordinator (Step 6) / 2 (feeds) / shared worktree (all connectors); Phenom (phenompeople)
- **Component:** tests/connectors suite
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** environmental failure
- **Evidence label:** environmental
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** slice1-teamtailor:none; step6-2026-12-09/dep-d-01:none (sibling WIP, not this change)
- **Status:** NOT_REPRODUCIBLE
- **Expected behaviour:** Full suite green | Full connectors green
- **Actual behaviour:** 2,403 passed / 57 failed during parallel sibling work; failures were transient sibling-WIP states (140 files changing concurrently; e.g. test_trinet failed mid-run, passes 11/11 standalone after); no Teamtailor/feeds failure observed | 2,346 passed 6 failed, all test_phenompeople.py, root-caused to sibling in-flight A22 parse_html_bounded migration in phenom.py/parsing.py under concurrent sibling edits in shared worktree
- **Sanitized message:** 2,403 passed / 57 failed | 6 test failures (Phenom A22 migration WIP)
- **Reproduction:** Full tests/connectors run during concurrent sibling edits | Full tests/connectors in shared worktree during sibling edits; isolated repro
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-teamtailor/EVIDENCE.md §Verdicts Fixture-verified row; integration/evidence/step6-2026-12-09/dep-d-01/EVIDENCE.md Verification table + Skipped
- **Root cause:** Unknown — attributed in evidence to transient sibling-WIP states, not established per-failure | Sibling WIP, not DEP-D-01 change (diff inspected)
- **Affected platforms/components:** Full-suite green claim deferred to Step 6 | Phenom suite at that milestone moment
- **Proposed resolution:** Full-suite green at integration remains Step 6's measurement | Coordinator reconcile at sibling milestone; A22 seam fix (HtmlElementClassLookup) - see a22 entry
- **Implemented resolution:** none; standalone re-run passes cited; none by DEP-D-01 team; A22 team fixed at seam
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 102 passed incl. boundary + shared-security; A22 re-run: 103 passed incl shared security; final full 2,869 passed 0 failed
- **Verification results:** partial; Step 6 to re-measure; A22 evidence supersedes: resolved
- **Remaining limitations:** Integration full-suite result pending; Shared-worktree concurrency contamination class also seen in coverage-perf shared run
- **Cross-track dependencies:** Step 6 integration; sibling slices; Track F / A22 (D-F); coordinator
- **Closure justification:** Not closed: not reproduced under stated conditions; monitor/reopen on recurrence.

### ERR-D-2026-035 — P-1: shared public_read Accept: application/json defect — text/detail routes return 406/404 (Jobvite robots 406, CareerPlug 406, Job Boardly 22/22 details 404)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1); D-C; D-D / 2/3 (shared seam) / Jobvite (app.jobvite.com); pattern also CSOD; CareerPlug (all three D-C connectors adopted fix); Job Boardly (also JBoard, Jobiqo exposure)
- **Component:** ConnectorContext public_read Accept header
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 3
- **Aliases (proposed IDs / cross-references):** slice1-jobvite:none; d-c-careerplug-firststage-gohire:no-ID; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:ERR-D-2026-027 (P-1)
- **Status:** VERIFIED
- **Expected behaviour:** robots.txt re-fetch returns 200 as in discovery capture (plain UA) | public_read default Accept: application/json works for HTML routes | HTML detail routes return 200 via public_read
- **Actual behaviour:** app.jobvite.com/robots.txt re-fetch returned 406 under public_read's Accept: application/json; discovery capture (200, plain UA) shows /CompanyJobs/Xml.aspx not disallowed — robots verdict pass on capture, live re-fetch partial | CareerPlug content-negotiates and answers 406 Not Acceptable to JSON Accept (CSOD precedent) | Boardly Rails stack content-negotiates detail routes to 404 under Accept: application/json; 22/22 details 404 via public_read, 200 via default path and via curl with either UA
- **Sanitized message:** 406 under public_read's Accept: application/json (the CSOD 406 pattern) | HTTP 406 on JSON Accept | HTTP 404 on detail routes under Accept: application/json
- **Reproduction:** Fetch app.jobvite.com/robots.txt via public_read; compare plain-UA capture 200 | GET CareerPlug listing via public_read with Accept: application/json | Fetch Boardly detail via public_read vs default path/curl on www.jobsindevon.uk
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Live-shape drift, Robots bullet; integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #1; careerplug.md Traps (Content negotiation); integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md P-1; jobboardly_pack.md Detail duties
- **Root cause:** Confirmed by three independent measurements: shared ConnectorContext public_read pins Accept: application/json; hosts that content-negotiate strictly answer 406 (Jobvite robots, CareerPlug) or 404 (Job Boardly details 22/22 via public_read vs 200 with default Accept). Same class as the earlier CSOD 406 pattern.
- **Affected platforms/components:** All connectors fetching HTML/text via public_read: Jobvite robots re-verification, CareerPlug detail/robots routes, Job Boardly details (22/22 404); CSOD 406 pattern precedent
- **Proposed resolution:** none stated in slice; robots verdict taken from discovery capture | CSOD posture: strip client credentials/cookies, Accept: text/html,application/xhtml+xml (text/plain for GoHire sitemap), follow_redirects=False | per-transport Accept (text/html for HTML) or connector-level accept override on public-read path (coordinator/context owner)
- **Implemented resolution:** Workarounds measured per slice (discovery-capture robots verdict for Jobvite); shared-seam fix not yet landed — coordinator-owned.
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** none stated; Transport fixture asserts credential headers absent; none stated for context fix; connector suites pass on default path (54 passed)
- **Verification results:** Verified locally (pass): per-transport Accept in context.py (HTML/EMBEDDED_JSON/HEADLESS → text/html…; API_JSON/BOARD_API unchanged); 17 new tests (test_context_accept.py), context suites 86 passed; connectors+boundary 2,891 passed; broad offline 3,499/0. Live re-verification of Job Boardly/CareerPlug detail routes not measured in the fix pass (header fix unit-proven) — integrated/live confirmation outstanding.
- **Remaining limitations:** HTML board connectors using public_read for detail/robots routes remain exposed until the shared fix lands.
- **Cross-track dependencies:** Shared ConnectorContext public_read (cross-platform, CSOD precedent); P-1: public_read Accept default is cross-track (CSOD precedent, Track B/context owner). FirstStage tolerated JSON Accept so defect is platform-dependent; Coordinator/context owner; shared needs item 4: fix before other HTML board connectors adopt public_read; ID collision: 027 also proposed by 4 sibling teams - coordinator renumber
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after live detail-route re-verification on the integrated candidate.

### ERR-D-2026-036 — Discovery sample understated feed: child postings and extra fields (live drift corrected)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Jobvite
- **Component:** jobvite.py mapping / identity guard
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-jobvite:none
- **Status:** VERIFIED
- **Expected behaviour:** Discovery-shape feed: flat jobs, j == job id
- **Actual behaviour:** Tyler Technologies 270 jobs, 2,069,147 B: 147 child postings id={parentId}-{suffix}, feed URLs carry j={parentId} (147/147); extra fields briefdescription, company_x0020_name (270/270), agency_x0020_access; salary on 220/270; jobtype empty 270/270; hiring_x0020_manager/created_x0020_by personal names present
- **Sanitized message:** 147 child postings; jobtype empty 270/270
- **Reproduction:** Live feed c=q6NaVfwI, 270 postings
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Live-shape drift found and corrected at build (W2-M1)
- **Root cause:** Unknown — discovery sample understated live feed per evidence
- **Affected platforms/components:** Identity guard, company_raw, salary_raw, employment type (stays null), personal-name handling
- **Proposed resolution:** Accept exactly parentId pairing; board source_url uses parent id; salary_raw only with ISO code evidence; drop personal names never retained
- **Implemented resolution:** Corrected in-connector as described
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 36 tests incl. child postings, salary composition, personal-name dropping; 89 passed with boundary+shared_security
- **Verification results:** live-verified 270/270 distinct, descriptions/locations/dates 270/270
- **Remaining limitations:** Board-page resolution of child ids not separately measured; employment type null while jobtype empty
- **Cross-track dependencies:** none stated
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-037 — parsing.py mypy --strict 8 union-attr errors during concurrent Step 6 A22 edit (shared-worktree WIP)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1); D-A (Wave 2 Slice 2); D-A (Wave 2 Slice 3); D-B; D-C; D-D / 2 (feeds) / shared (parsing.py); Dayforce+Paycom; Paylocity+iCIMS; SAP SuccessFactors; shared parsing.py (all connectors); shared parsing.py (all connectors; also affects jobkit per source); shared (all connectors using parsing.py); Talenetic; JobMount; Artha; shared parsing.py; shared parsing.py
- **Component:** parsing.py parse_html_bounded / parse_html_fragment_bounded / parse_xml_bounded
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 13
- **Aliases (proposed IDs / cross-references):** slice1-jobvite:none; slice1-dover:none; slice2-lag-eligibility:ERR-D-2026-032; slice3-sitemap:ERR-D-2026-029; d-b-dayforce-paycom:no-ID; d-b-paylocity-icims:ERR-D-2026-12-09-DB4; d-b-sap-avature:ERR-D-2026-037; d-c-engine-deel-freshteam:ERR-D-2026-032; d-c-careerplug-firststage-gohire:no-ID; d-c-hireology-pageup-recooty-trinet:no-ID; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:ERR-D-2026-030 (P-4); comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:DEP-D-2026-12-08-01 (referenced) + parsing.py mypy note; comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:ERR-D-2026-031 (proposed)
- **Status:** VERIFIED
- **Expected behaviour:** mypy --strict clean tree | mypy strict clean tree | mypy --strict clean | mypy strict clean at landing gate | Mypy --strict command clean overall | Mypy strict clean overall | Mypy strict command clean | mypy strict clean before Step 6 type gate | mypy strict clean | Mypy strict clean for Step 6 regression gate | Persistable pass; mypy clean
- **Actual behaviour:** Mypy strict on jobvite.py: 0 errors (8 pre-existing errors inside in-flight parsing.py are A22 workstream's, not this slice's) | Mypy strict: no errors in dover.py (8 pre-existing errors in sibling-modified parsing.py — not this slice's file; coordinator to re-verify at integration) | Mypy --strict clean on 3 slice modules; pre-existing parsing.py strict errors in shared worktree are another team's in-flight state | Mypy strict: slice files clean; 8 errors inside parsing.py (Step 6 A22 in-flight); proposal specifies 8 union-attr errors at parsing.py:274; not slice-owned; may already be known to D-F | 8 errors in parsing.py from A22 in-flight work; dayforce.py 1f8389cd2a732dd5 and paycom.py cf182c84ccfae822 clean | 8 errors inside parsing.py lines 221/274; file modified in worktree by Step 6 A22; not introduced by D-B | 8 pre-existing errors in parsing.py modified by Track F A22 in shared worktree; sapsuccessfactors.py 1056 lines 0 errors; combined coordinator 103 passed Ruff clean mypy partial | 8 errors reported inside parsing.py; D-C three owned files clean | 8 errors in shared parsing.py:274; 0 errors in the 3 new D-C modules; parsing.py not edited by this team | 8 errors, all in parsing.py; four D-C connector files clean; D-C did not edit parsing.py | Earlier run: 8 union-attr errors in shared parsing.py:274 from parallel A22 work | Persistable 0/3, integrated 0/3, activated 0/3; mypy strict clean on 3 modules, 8 pre-existing errors in shared parsing.py | 8 union-attr errors on lxml element types reproduce on Phenom baseline; not introduced here; mypy clean on 3 connectors
- **Sanitized message:** 8 pre-existing errors inside the in-flight parsing.py | 8 pre-existing errors in sibling-modified parsing.py | pre-existing parsing.py strict errors | 8 union-attr errors at parsing.py:274 | 8 mypy errors in parsing.py | 8 mypy errors parsing.py lines 221/274 | 8 mypy errors parsing.py | union-attr errors on _Element | tuple | None (8 errors, line 274 area) | 8 mypy strict errors at parsing.py:274 (details not quoted in this pack) | 8 mypy strict errors in parsing.py (texts not quoted) | 8 union-attr mypy errors at parsing.py:274 | no_url_policy; 8 mypy errors | 8 union-attr mypy errors
- **Reproduction:** mypy --strict on worktree during slice | mypy strict in shared worktree | mypy --strict in repo-ji03-connectors worktree | mypy strict on worktree | Run mypy --strict on dayforce+paycom modules in shared worktree | Run mypy strict on paylocity.py+icims.py in shared worktree | Run mypy --strict on sapsuccessfactors.py in shared worktree | Run mypy strict on html_engine/deel/freshteam; errors surface in parsing.py dependency | Run mypy strict on careerplug/firststage/gohire modules | Run mypy --strict on hireology/pageup/recooty/trinet modules | Run mypy --strict during parallel A22 work (first run in this task) | Ingest pre-fix; mypy --strict parsing.py | mypy --strict on Phenom baseline / parsing.py
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md header note (parsing.py paragraph); integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Tests; integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §Offline verification; §Proposed ERR-D-2026-032 (Status: open, external to slice); integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Offline results; §Errors ERR-D-2026-029; integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Tests; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Tests; Errors DB4; integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Coordinator verification SAP 037; sapsuccessfactors/EVIDENCE.md Test results original 031; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #6; Offline verification; integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #5; Offline verification; integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Offline results + Error list cross-team note; integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md P-4 + Offline verification; integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md Results + Shared needs 2,5; integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md ERR 5 + Offline verification
- **Root cause:** Unknown — attributed to concurrent Step 6 A22 work, specifics not in this slice | Unknown — sibling in-flight edit per evidence | Unknown — external in-flight state per evidence; count given as 8 in slice1/slice3 files, not counted here | Unknown — in-flight A22 working-tree edit per evidence | Concurrent Step 6 A22 edits to parsing.py | Concurrent Step 6 A22 edits | Sibling Track F A22 WIP parsing.py | Concurrent A22 streaming upgrade to parsing.py introduced union-attr type errors; not D-C owned | D-F-owned A22 work in flight in parsing.py | D-F A22 streaming work in progress in parsing.py | Parallel A22 work in shared parsing.py (sibling-owned) | DEP-D-01 tenant-host policy missing; sibling A22 parsing work | Pre-existing shared defect, D-F A22 work in flight
- **Affected platforms/components:** Tree-wide mypy gate at integration | Integration mypy gate | Landing mypy gate for all Wave 2 slices | Command-level mypy verdict only | Command-level mypy verdict | Command-level verdict partial | Step 6 type gate; all connectors importing parsing.py | Step 6 type gate; jobkit and all parsing.py consumers | Step 6 regression/type gate for all D-C connectors | Shared parsing consumers; type-check gate | All 3 platforms persistable state | Type-check gate for shared parsing consumers
- **Proposed resolution:** A22 workstream to resolve; coordinator re-verify at integration | Coordinator re-verify at integration | Owning team resolves; coordinator re-verify | A22 owner resolves before landing; flagged so gate not surprised | A22 agent/coordinator resolves parsing.py errors | Step 6 A22 owner fixes parsing.py | Coordinator/Track F owns parsing.py fix | Coordinator routes to A22 owner to fix before Step 6 type gate | D-F owner fixes; coordinator merge as ERR-D | Coordinator/D-F resolves before Step 6 regression gate | File owner fixes union-attr errors | Step6 DEP-D-01 fix; parsing hygiene at Step6 | D-F/coordinator fix in A22 work
- **Implemented resolution:** Resolved by Step 6 A22 workstream: mypy --strict clean on parsing.py at A22 completion; full connectors+boundary suite 2,869 passed / 0 failed (a22-streaming EVIDENCE.md).
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Ruff clean; 89 passed; 41 passed; combined 94 passed; Ruff clean; 87 passed; Ruff clean on 6 files; 39 passed; Ruff clean on 8 slice files; 46 passed; Ruff clean; 43 passed initially; 35 passed after final edits; Ruff clean all four files; 55 passed SF+boundary; module mypy pass; final mypy --strict: Success, no issues in 3 source files; 60 passed; Ruff clean; mypy clean on 3 modules; 66 passed (3 test files + boundary); Ruff clean
- **Verification results:** pass — A22 final run: Mypy strict clean parsing.py; 2,869 passed/0 failed; reporting teams each verified their own modules clean (0 errors) during WIP
- **Remaining limitations:** None for parsing.py typing; A22 security disposition itself is ERR-D-2026-003 (FIXED pending Track F).
- **Cross-track dependencies:** Step 6 A22 / Track F; also slice2 ERR-D-2026-032 and slice3 ERR-D-2026-029 describe same file; Step 6 A22; slice2 ERR-D-2026-032; slice3 ERR-D-2026-029; Same defect as slice3 ERR-D-2026-029 and slice1-jobvite/dover parsing.py entries — merge to one register entry; Same defect as slice2 ERR-D-2026-032 — merge; ID collides with slice2 ERR-D-2026-029 — coordinator renumber; D-F; Step 6 A22; merge candidate with DB4 and SAP ERR-D-2026-037; Step 6 A22; merge with Dayforce parsing note and SAP ERR-D-2026-037; Track F A22 Step 6; merge DB4/Dayforce parsing note; Same defect reported in all three source dirs (careerplug pack error #5; hireology pack cross-team note). Owner: D-F/A22. Merge to single entry; Duplicate sighting of ERR-D-2026-032 (engine pack) and hireology cross-team note; single register entry, owner D-F/A22; Duplicate of ERR-D-2026-032 (engine pack) and careerplug error #5; owner D-F/A22; Track F / A22 owner (D-F); Step6 a22-streaming later reports mypy strict clean on parsing.py; ID collision 030 x5; MERGE mypy note with Boardly P-4 / Exenzo 031; DEP-D-01 single lifecycle entry at Step6; Track F / D-F; ID collision 031 x5
- **Closure justification:** Verified resolved by owner (A22 final run); CLOSED at Step 6 consolidation when preserved.

### ERR-D-2026-038 — Production fit partial: list_page 16.9 s / 15.4 s sandbox; ~8 MB boards at risk; hosted not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Jobvite
- **Component:** list_page fetch+parse D08-08
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-jobvite:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Fit within hosted budget at large board sizes
- **Actual behaviour:** list_page 16.9 s first run / 15.4 s fit repeat on sandbox egress; offline parse of 2.07 MB feed 2.88 s, balance proxy download; hosted-egress fit not measured; verdict partial; ~8 MB boards estimated at risk
- **Sanitized message:** 16.9 s / 15.4 s; parse 2.88 s
- **Reproduction:** Live Tyler feed 2,069,147 B, 7 requests total
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Live verification Production fit bullet
- **Root cause:** Unknown — balance attributed to proxy download time in evidence, hosted split unmeasured
- **Affected platforms/components:** Large Jobvite boards ~8 MB estimated
- **Proposed resolution:** none stated
- **Implemented resolution:** none
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none stated
- **Verification results:** parse cost measured pass at this board size; hosted not measured
- **Remaining limitations:** Hosted fit and ~8 MB risk are estimates
- **Cross-track dependencies:** D08-08 hosted verification
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-039 — Empty-board live case and second tenant not measured; NoJobs shape third-party partial

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Jobvite
- **Component:** eligibility empty/NoJobs cross-check
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-jobvite:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Live empty tenant and second tenant verified
- **Actual behaviour:** Empty-board live case not measured (no empty tenant available; fixture + cross-check verified offline; NoJobs redirect shape from third-party report, partial); second live tenant not measured (Tyler only discovery tenant with EId on file)
- **Sanitized message:** NoJobs redirect shape from third-party report, partial
- **Reproduction:** Offline empty/NoJobs board cross-checks both ways
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md §Coverage; §Skipped / risks
- **Root cause:** Unknown — no empty/second tenant available in scope
- **Affected platforms/components:** Empty validity and multi-tenant generality
- **Proposed resolution:** none stated; onboarding company_eid resolution + eligibility recording
- **Implemented resolution:** Offline cross-check logic
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** empty/NoJobs tests in 36-test suite
- **Verification results:** offline pass; live not measured
- **Remaining limitations:** NoJobs live shape unconfirmed; feed-disablement prevalence unknown; rate-limit aggressiveness partial (no 429 encountered)
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-040 — feeds.py template did not exist; Jobvite self-contained, template extraction pending

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Jobvite / feed family
- **Component:** feeds.py shared template
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-jobvite:none
- **Status:** TRIAGED
- **Expected behaviour:** Shared feeds.py template reused
- **Actual behaviour:** feeds.py did not exist at start and still does not at Jobvite report; Jobvite self-contained; eligibility cross-check + single-response proof are template candidates for JazzHR/HireBridge (coordinator-owned extraction; not forked)
- **Sanitized message:** feeds.py did not exist
- **Reproduction:** Worktree inspection at slice start
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-jobvite/EVIDENCE.md header; §Shared-helper needs item 4
- **Root cause:** Unknown — parallel Slice 1 Teamtailor feeds.py landing timing not established in this file
- **Affected platforms/components:** Template reuse / duplication risk
- **Proposed resolution:** Coordinator-owned extraction at integration
- **Implemented resolution:** feeds.py template now exists and is consumed by 7 feed connectors (hirebridge, hiringthing, jazzhr, niceboard, smartjobboard, teamtailor, werecruit); Jobvite remains self-contained. Supersedes "template did not exist".
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 89 passed
- **Verification results:** implemented pass without template
- **Remaining limitations:** Jobvite template consolidation pending coordinator decision at integration (duplication/drift risk only; behaviour verified).
- **Cross-track dependencies:** Slice 1 Teamtailor feeds.py; Slice 2 JazzHR/HireBridge
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-041 — Jobs sitemap is structural subset of feed: FULL equality fails at scale (572 vs 566; 47 vs 30)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Dover
- **Component:** completeness proof feed vs jobs_sitemap set equality
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** external restriction
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-dover:none
- **Status:** TRIAGED
- **Expected behaviour:** Feed id set == jobs_sitemap id set (approved packet proof)
- **Actual behaviour:** xperteez feed 572 vs sitemap 566 (6 feed-only, 0 sitemap-only) partial; smart-gen-staffing 47 vs 30 (17 feed-only, 0 sitemap-only) partial; dover 5 vs 5 pass; feed-only ids span 2024–2026, identical mismatch second run, no feed field explains subset; runs correctly incomplete, close nothing
- **Sanitized message:** 572/566 and 47/30; sitemap-only ids: 0 on both boards
- **Reproduction:** Live ≈55 requests, 3 tenants + 1 T1, 0.5 rps; second run identical mismatch
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Live verification table + Measured drift item 3; §Shared needs item 4
- **Root cause:** Unknown — evidence establishes structural subset, not lagging mirror; subset criterion unobservable, no field (data_compliance/metadata/department/offices all empty) explains it
- **Affected platforms/components:** FULL completeness and closures on larger Dover boards; live-verified labelled partial for large-board equality
- **Proposed resolution:** Coordinator decision: keep equality (FULL rare, closures blocked — safe, low utility; recommended until stability signal exists) or approve revised proof (sitemap ⊆ feed + feed-stability) with Track B/C review
- **Implemented resolution:** Investigation complete (supersedes "in progress"): strict set equality implemented — subset runs reconcile incomplete via total_expected encoding and close nothing. Uzair disposition (2026-12-09): subset+stability = WINDOWED only, never FULL, never closures from subset evidence; current code is stricter (incomplete) and therefore compliant on closure safety.
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 41 tests incl. three mismatch directions and equal-count identity trap
- **Verification results:** Live-measured subset behavior on 3 tenants (572 vs 566 etc.); equality holds only on small board (5/5); connector tests pin mismatch=fail-closed.
- **Remaining limitations:** Subset criterion unobservable directly; large-board FULL intermittent; production fit tracked in ERR-D-2026-044.
- **Cross-track dependencies:** Track B/C proof review; coordinator proof-shape decision
- **Closure justification:** Not closed: residual question is accounting alignment (incomplete vs WINDOWED-complete run semantics for subset+stable runs) — D-O4/coordinator decision; closure safety is not at risk meanwhile.

### ERR-D-2026-042 — Display slug ≠ feed slug drift in absolute_url

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Dover
- **Component:** tenant identity / absolute_url validation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-dover:none
- **Status:** VERIFIED
- **Expected behaviour:** absolute_url slug equals feed slug
- **Actual behaviour:** xperteez serves xperteez-technology job URLs; about serves ediffy-consultancy-services URLs; both sitemaps key on feed slug
- **Sanitized message:** Display slug ≠ feed slug
- **Reproduction:** Live xperteez and about boards
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Measured drift item 1
- **Root cause:** Unknown — upstream aliasing observed, mechanism not established
- **Affected platforms/components:** Identity/proof keying; URL policy must include display-slug aliases
- **Proposed resolution:** Key identity/proof on UUIDs under feed slug; stripped absolute_url canonical; reject mixed display slugs; URL policy include aliases
- **Implemented resolution:** Corrected in-connector, contract-tested
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** display-slug rules tests in 41-test suite
- **Verification results:** live-measured
- **Remaining limitations:** Display-slug aliasing could change without notice (risk stated)
- **Cross-track dependencies:** DEP-D-01 URL policy design
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-043 — Remote enum semantics estimated (only/yes/no)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Dover
- **Component:** remote field mapping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-dover:none
- **Status:** VERIFIED
- **Expected behaviour:** Documented remote enum semantics
- **Actual behaviour:** Remote enum is only/yes/no (discovery observed only only): mapped remote/hybrid/onsite, semantics estimated against documented API model, raw preserved
- **Sanitized message:** only/yes/no
- **Reproduction:** Live boards measured
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Measured drift item 2
- **Root cause:** Unknown — semantics estimated, not vendor-confirmed in evidence
- **Affected platforms/components:** Remote/hybrid/onsite classification accuracy
- **Proposed resolution:** Preserve raw; mapping as implemented
- **Implemented resolution:** Mapped with raw preserved; unknown values rejected
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** remote enum + unknown rejection tests
- **Verification results:** pass (local): test_remote_enum_mapping + test_unknown_remote_value_rejected pin mapping and rejection (test_dover.py 41 passed 2026-12-10); raw preserved.
- **Remaining limitations:** yes→hybrid semantics unconfirmed
- **Cross-track dependencies:** Track C if remote used in matching — not stated
- **Closure justification:** Not closed: VERIFIED locally; CLOSED at Step 6 consolidation. yes->hybrid semantics remain estimated against the documented API model (limitation stands).

### ERR-D-2026-044 — Production fit partial: list_page up to 17.2 s vs 15 s budget; platform sitemaps ~1.46 MB dominate

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Dover
- **Component:** list_page + platform sitemap fetches D08-08
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** production-fit risk
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-dover:none
- **Status:** FIXED
- **Expected behaviour:** list_page within 15 s budget
- **Actual behaviour:** list_page 13.2 s (dover), 17.2/10.4 s (xperteez), 7.1/6.5 s (smart-gen-staffing) sandbox at 0.5 rps — partial/estimated vs 15 s; two platform sitemap fetches (~1.46 MB) dominate and are shareable; hosted egress not measured
- **Sanitized message:** 17.2/10.4 s (xperteez); ~1.46 MB
- **Reproduction:** Live tenants at 0.5 rps pacing
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Live verification Production fit; §Shared needs item 3
- **Root cause:** Unknown — sitemap fetch cost identified as dominant in evidence; hosted split unmeasured
- **Affected platforms/components:** Per-tenant per-run cost ~1.46 MB × tenants plus pacing budget
- **Proposed resolution:** feeds.py template: platform-level sitemap fetch sharing (careers+jobs sitemaps identical for every Dover tenant)
- **Implemented resolution:** SharedDocumentCache platform-sitemap sharing: Dover careers+jobs platform sitemaps fetched once and shared across tenants within the run (feeds.py template adopted in sitemap_engine/dover.py; 3f4649a, cherry-picked 8b8d906). Per-tenant re-fetch of identical ~1.46 MB platform documents eliminated.
- **Fixing commit:** 3f4649a (cherry-picked 8b8d906 on 8ac2ea7)
- **Regression test:** tests/connectors/test_sitemap_caches.py (shared-document hit across tenants, tenant isolation, stale-document revalidation)
- **Verification results:** sandbox measured; hosted not measured D-O3 measurement (2026-12-10): Dover parse 4.7 ms/posting at 500 synthetic postings — parse is not the bottleneck; list_page wall time is fetch/spacing-bound. Platform-sitemap sharing remains the proposed correction; hosted fit: not measured. | Final integration (2026-12-10): cherry-picked onto 8ac2ea7; D-local verification only (synthetic scale); hosted fit not measured.
- **Remaining limitations:** Hosted fit unproven; cross-process (multi-worker) sharing decision outstanding — cache is per-process/per-run; hosted 15 s budget fit requires hosted measurement.
- **Cross-track dependencies:** feeds.py template coordinator; Track B pacing
- **Closure justification:** Not closed: FIXED D-local; closure = hosted fit measurement + cross-process sharing decision. Not closable on synthetic evidence.

### ERR-D-2026-045 — A22 partial, A24 socket pinning not exercised, offices[] populated shape not measured, feed-disablement prevalence unknown

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 1) / 2 (feeds) / Dover
- **Component:** parsing bounds; transport; offices mapping; eligibility
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice1-dover:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** A22 full, pinning exercised, offices populated shape and disablement observed
- **Actual behaviour:** A22 partial (post-parse tree bounds pending Track F streaming); A24 validation pass only (sandbox proxy); offices[] empty on all measured jobs (parser accepts string or {name} dict, rejects others); no disabled Dover tenant observed (eligibility = careers_sitemap presence)
- **Sanitized message:** offices[] empty on all measured jobs
- **Reproduction:** Live 3 tenants; offices empty across 572+47+5 feed jobs as measured
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice1-dover/EVIDENCE.md §Design A22 line; §Skipped / not measured
- **Root cause:** Unknown — not sampled / sandbox limits stated
- **Affected platforms/components:** Security completeness; location mapping for offices-populated boards; disablement handling
- **Proposed resolution:** Track F streaming disposition; none stated for offices/disablement
- **Implemented resolution:** Parser accepts string/{name}, rejects others; feed error for listed slug fails closed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 41 tests incl. contract violations
- **Verification results:** partial / not measured
- **Remaining limitations:** Populated offices shape and disablement behaviour unproven live
- **Cross-track dependencies:** Track F
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-046 — HireBridge occurrence identity: jid repeats per location (locvalue); initial conflicting-duplicate failure live

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HireBridge
- **Component:** hirebridge.py identity reconciliation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-027
- **Status:** VERIFIED
- **Expected behaviour:** jid unique per posting
- **Actual behaviour:** One jid repeats per location (19 duplicated jids on Sovos cid=6875, 116 postings); locvalue distinguishes; initial conflicting-duplicate failure live
- **Sanitized message:** 19 duplicated jids on Sovos
- **Reproduction:** Live Sovos cid=6875 feed; Quikrete cid=8492 125 postings also reconciles after fix
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HireBridge occurrence identity; §Proposed ERR-D-2026-027
- **Root cause:** Unknown — established only that jid repeats per location and locvalue distinguishes occurrences
- **Affected platforms/components:** External identity, duplicate reconciliation, closures
- **Proposed resolution:** external_id = jid:locvalue
- **Implemented resolution:** Fixed (jid:locvalue)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Regression-tested per evidence; 87 passed slice+boundary
- **Verification results:** Live re-verified: Sovos 116/116, Quikrete 125 reconcile; HTML jids ⊆ feed jids both tenants
- **Remaining limitations:** none stated
- **Cross-track dependencies:** none stated; ID collides with slice3 ERR-D-2026-027 (different defect) — coordinator renumber on merge
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-047 — HiringThing invalid tenant answers 302→403, not direct 403; eligibility missed redirects

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HiringThing
- **Component:** hiringthing.py eligibility
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-028
- **Status:** VERIFIED
- **Expected behaviour:** Direct 403 for invalid tenant (earlier inference)
- **Actual behaviour:** Bogus subdomain feed 302s to a 403 page → classified InvalidTenantError after fix; earlier inferred 403 holds only after redirect resolution
- **Sanitized message:** 302 to a 403 page
- **Reproduction:** Live bogus subdomain probe 2026-12-09; epd tenant 8 postings valid
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HiringThing invalid-tenant; §Proposed ERR-D-2026-028
- **Root cause:** Unknown — redirect behaviour measured; eligibility missed redirects per proposal
- **Affected platforms/components:** Invalid-tenant classification
- **Proposed resolution:** Resolve redirects then classify
- **Implemented resolution:** Fixed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Tested per evidence
- **Verification results:** Live re-verified
- **Remaining limitations:** none stated
- **Cross-track dependencies:** ID collides with slice3 ERR-D-2026-028 (WeRecruit performance) — coordinator renumber
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-048 — JazzHR bogus-company board 302s off-host; eligibility indeterminate

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / JazzHR
- **Component:** jazzhr.py eligibility
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-029
- **Status:** VERIFIED
- **Expected behaviour:** Determinate invalid-tenant classification
- **Actual behaviour:** Bogus company: feed 404 + board 302 off-host (info.jazzhr.com) → InvalidTenantError after fix
- **Sanitized message:** feed 404 + board 302 off-host (info.jazzhr.com)
- **Reproduction:** Live bogus-company probe; ilsos valid tenant 24 postings
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §JazzHR bogus company; §Proposed ERR-D-2026-029
- **Root cause:** Unknown — off-host redirect measured; prior eligibility indeterminate per proposal
- **Affected platforms/components:** Invalid vs disabled eligibility distinction
- **Proposed resolution:** Off-host redirect + connect failure → invalid tenant
- **Implemented resolution:** Fixed as proposed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Tested per evidence
- **Verification results:** Live re-verified
- **Remaining limitations:** Feed-disabled real tenant still not measured (ERR-D-2026-034)
- **Cross-track dependencies:** ID collides with slice3 ERR-D-2026-029 (parsing.py mypy) — coordinator renumber
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-049 — HireBridge wrong-cid feed returns HTTP 500; invalid-tenant classification indeterminate (fail-closed)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HireBridge
- **Component:** hirebridge.py eligibility T1
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-030
- **Status:** TRIAGED
- **Expected behaviour:** 403/404 for wrong cid enabling invalid-tenant classification
- **Actual behaviour:** Wrong cid (999999) feed answers HTTP 500, not 403/404: propagates as incomplete run (fail-closed, closes nothing); invalid-tenant classification stays indeterminate by design
- **Sanitized message:** HTTP 500
- **Reproduction:** Live wrong-cid 999999 probe
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HireBridge wrong cid; §Proposed ERR-D-2026-030 (Status: open limitation)
- **Root cause:** Unknown — upstream 500 for wrong cid measured, mechanism not established
- **Affected platforms/components:** Tenant onboarding validation; invalid tenants indistinguishable from upstream errors
- **Proposed resolution:** Retain fail-closed indeterminate by design (open limitation)
- **Implemented resolution:** Fail-closed indeterminate retained by design: wrong-cid 500 is indistinguishable from transient 500 without a vendor error contract; run closes nothing.
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Eligibility T1–T3 paths covered offline
- **Verification results:** Live-measured 500 behaviour (Wave 2).
- **Remaining limitations:** No determinate invalid-tenant signal; onboarding cid validation is the guard.
- **Cross-track dependencies:** ID collides with slice3 ERR-D-2026-030 (NO_PROXY env) — coordinator renumber
- **Closure justification:** Not closed: external behaviour limitation; closes only if a determinate invalid-tenant signal is evidenced (vendor contract or distinguishing body/headers).

### ERR-D-2026-050 — HiringThing /sitemap.xml 404 on measured tenant; sitemap upgrade route unavailable at that path

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HiringThing
- **Component:** sitemap upgrade path / completeness oracle
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-031
- **Status:** DEFERRED
- **Expected behaviour:** /sitemap.xml available as completeness oracle upgrade
- **Actual behaviour:** /sitemap.xml measured 404 on epd; sitemap route not available at that path; PARTIAL/WINDOWED stands (total_expected null, never closure-eligible); upgrade needs different measured route
- **Sanitized message:** 404 on epd
- **Reproduction:** Live epd sitemap probe; epd feed 8 postings
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HiringThing sitemap upgrade; §Proposed ERR-D-2026-031
- **Root cause:** Unknown — 404 at that path measured; alternative route unknown
- **Affected platforms/components:** HiringThing completeness stays PARTIAL, never closes
- **Proposed resolution:** Find different measured route (deferred)
- **Implemented resolution:** none; PARTIAL retained
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none stated for sitemap route
- **Verification results:** 404 live-measured on epd only
- **Remaining limitations:** Not measured elsewhere; closures never eligible
- **Cross-track dependencies:** Slice 3 sitemap engine reuse candidate — not stated as adopted
- **Closure justification:** Not closed: deferred by recorded decision; revisit trigger stated.

### ERR-D-2026-051 — HireBridge populated-salary shape not measured (0 populated both tenants); fixture constructed

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HireBridge
- **Component:** salary mapping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-033
- **Status:** NOT_MEASURED
- **Expected behaviour:** Populated salary shape live-measured
- **Actual behaviour:** 0/116 and 0/125 populated; populated-salary fixture variant constructed in identical field shape and labelled as such
- **Sanitized message:** 0/116 and 0/125 populated
- **Reproduction:** Live Sovos 116 and Quikrete 125 feeds
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HireBridge salary; §Proposed ERR-D-2026-033
- **Root cause:** Unknown — no populated salary in sampled tenants
- **Affected platforms/components:** Salary parsing confidence
- **Proposed resolution:** Measure on a salary-populated tenant when available
- **Implemented resolution:** Constructed fixture variant, labelled
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture-variant tests
- **Verification results:** not measured live
- **Remaining limitations:** Real populated shape unconfirmed
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-052 — JazzHR feed-disabled real tenant not measured; disabled path fixture-verified only

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / JazzHR
- **Component:** eligibility disabled path
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-034
- **Status:** NOT_MEASURED
- **Expected behaviour:** Live disabled tenant verified
- **Actual behaviour:** No disabled tenant located within scope; disabled path fixture-verified
- **Sanitized message:** Feed-disabled real tenant not measured
- **Reproduction:** Offline fixtures; live ilsos is enabled (24 postings, {Open: 24})
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §JazzHR feed-disabled; §Proposed ERR-D-2026-034
- **Root cause:** Unknown — no disabled tenant located in scope
- **Affected platforms/components:** Disabled eligibility live confidence; disablement prevalence
- **Proposed resolution:** Measure at onboarding when disabled tenant found
- **Implemented resolution:** Fixture-verified disabled path
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Eligibility tests offline
- **Verification results:** fixture pass; live not measured
- **Remaining limitations:** Live disabled behaviour unproven
- **Cross-track dependencies:** U-D11 onboarding measurement
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-053 — HiringThing second live tenant not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HiringThing
- **Component:** live verification coverage
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:ERR-D-2026-035
- **Status:** NOT_MEASURED
- **Expected behaviour:** Second tenant live-verified
- **Actual behaviour:** Only epd in discovery scope (8 postings); second tenant not measured
- **Sanitized message:** only epd in discovery scope
- **Reproduction:** Live harness 5 sends/platform incl. robots
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HiringThing second tenant; §Proposed ERR-D-2026-035
- **Root cause:** Unknown — scope contained one tenant
- **Affected platforms/components:** Multi-tenant generality, incl. sitemap 404 generality (ERR-D-2026-031)
- **Proposed resolution:** Sample second tenant at integration/onboarding
- **Implemented resolution:** none
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** fixture tests
- **Verification results:** single-tenant live pass
- **Remaining limitations:** Generality unproven
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-054 — context.get raises HTTPStatusError on 403/404/3xx instead of returning response (template seam)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / shared feeds template consumers
- **Component:** ConnectorContext.get / feeds.py eligibility paths
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:none
- **Status:** TRIAGED
- **Expected behaviour:** Template helper returns response for eligibility classification
- **Actual behaviour:** context.get raises HTTPStatusError on 403/404/3xx rather than returning response, so eligibility paths catch it locally in each connector
- **Sanitized message:** raises HTTPStatusError on 403/404/3xx
- **Reproduction:** Eligibility paths in hirebridge/jazzhr/hiringthing catch locally
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §Template integration notes
- **Root cause:** Unknown — shared-context behaviour stated, design intent not established
- **Affected platforms/components:** Duplicated local catch logic in each connector
- **Proposed resolution:** Template-level helper could absorb at integration (not changed — shared file)
- **Implemented resolution:** Local catches per connector
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 87 passed incl. eligibility paths
- **Verification results:** working as implemented
- **Remaining limitations:** Template seam remains for coordinator
- **Cross-track dependencies:** feeds.py coordinator-owned template
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-055 — HireBridge closure lag ≤24 h estimated from documented daily rebuild; PARTIAL closures labelling

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / HireBridge
- **Component:** W2-M4 lag gate / closures
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:none
- **Status:** TRIAGED
- **Expected behaviour:** Measured closure lag bound
- **Actual behaviour:** Closures require reconciled complete run + ingestion stale-confirmation run; closure lag ≤24 h estimated from documented daily rebuild (observed generations Tue, 08 Dec 2026 10:51:06 GMT and 10:51:23 GMT refreshed within window); packet labelling PARTIAL closures
- **Sanitized message:** closure lag ≤24 h estimated
- **Reproduction:** Live generation stamps recorded per run
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §HireBridge Completeness paragraph
- **Root cause:** Unknown — daily rebuild documented, lag bound estimated not measured end-to-end
- **Affected platforms/components:** Closure timeliness
- **Proposed resolution:** Lag gate as implemented (generation stamp + stale-confirmation)
- **Implemented resolution:** W2-M4 lag gate encoded in total_expected proof
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** closure-proof arithmetic tests
- **Verification results:** estimated Targeted re-run 2026-12-10: hirebridge suite passes incl. closure-proof arithmetic (367 passed batch); the <=24 h lag magnitude remains estimated from documented daily rebuild, not measured.
- **Remaining limitations:** ≤24 h is estimate
- **Cross-track dependencies:** Ingestion stale-confirmation (Track B/E ingestion)
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-056 — JazzHR feed host app.jazz.co heavily rate-limited per vendor docs; poll ≤1/day constraint

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 2) / 2 (feeds) / JazzHR
- **Component:** limiter domains feed vs board host
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice2-lag-eligibility:none
- **Status:** TRIAGED
- **Expected behaviour:** Polling headroom measured
- **Actual behaviour:** Feed host app.jazz.co platform-shared, heavily rate-limited per vendor docs vs board host {company}.applytojob.com; poll ≤1/day (daily regeneration); no 429 encountered in 5 sends
- **Sanitized message:** heavily rate-limited per vendor docs
- **Reproduction:** Vendor docs cited; live harness 5 sends/platform, no 429
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice2-lag-eligibility/EVIDENCE.md §JazzHR route-aware limiter domains
- **Root cause:** Unknown — vendor-doc claim, limit values not measured in evidence
- **Affected platforms/components:** Poll cadence and multi-tenant shared-host budget
- **Proposed resolution:** Route-aware limiter domains (B4 input); poll ≤1/day
- **Implemented resolution:** Domains recorded in evidence
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none stated
- **Verification results:** not measured (no 429 encountered) Route-aware limiter domains landed B-side (B57; ERR-D-2026-189 FIXED on B candidate, JazzHR host-derived split fail-closed); D cross-check at Gate 5 §7 on the integrated candidate remains the closure path. Actual vendor limits: not measured (no 429 encountered).
- **Remaining limitations:** Actual limits unmeasured
- **Cross-track dependencies:** Track B B4 limiter
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-057 — SmartJobBoard sampled board serves access challenges on detail pages (AccessRestricted ×3); live detail BLOCKED

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / SmartJobBoard
- **Component:** detail fetch /job/ paths JSON-LD
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** external restriction
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:ERR-D-2026-027
- **Status:** BLOCKED
- **Expected behaviour:** Detail pages fetchable for enrichment
- **Actual behaviour:** jobs.rentalhousingjournal.com: listing 498 postings reconciled FULL; detail 3/3 AccessRestricted (access challenge on /job/ paths; sitemap/RSS unaffected); stopped per M10, no circumvention; detail fixture-verified only; enrichment fails closed per-fetch (permanent failure → never publishes)
- **Sanitized message:** AccessRestricted ×3
- **Reproduction:** Live detail probes 3/3 on sampled board, 2026-12-09
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §SmartJobBoard; §Errors ERR-D-2026-027; smartjobboard.md §Security/Verdicts
- **Root cause:** Unknown — access challenge on detail paths measured; challenge mechanism/posture not established
- **Affected platforms/components:** SmartJobBoard detail enrichment live verdict; listing unaffected
- **Proposed resolution:** Sample another SJB board at integration, or accept fixture-verified detail with fail-closed enrichment; or review challenge posture
- **Implemented resolution:** Fail-closed per-fetch; stopped, no circumvention
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail fixtures/tests offline (39 slice tests)
- **Verification results:** live BLOCKED on sampled board; fixture pass
- **Remaining limitations:** No live detail proof on any SJB board yet
- **Cross-track dependencies:** ID collides with slice2 ERR-D-2026-027 (HireBridge identity) — coordinator renumber; M10 stop-condition policy
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-058 — WeRecruit single-page-board first-page latency 16.37 s > 15 s listing budget

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / WeRecruit
- **Component:** sitemap enumeration + stable-set re-fetch
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** production-fit risk
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:ERR-D-2026-028
- **Status:** INVESTIGATING
- **Expected behaviour:** First page ≤15 s listing budget
- **Actual behaviour:** Fresh first-page 16.37 s vs 15 s; cost 2×(fetch+parse) ≈15.5 s; sitemap 3,457,159 bytes, 22,866 entries, ~2,512 boards, fetch 4.75 s parse 3.0 s; boards >200 jobs page 1 ≈7.8 s fits; fits 30 s hosted window either way
- **Sanitized message:** 16.37 s vs 15 s
- **Reproduction:** Live groupe-lavance 9 postings, single-page board terminal page
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §WeRecruit Production fit; §Errors ERR-D-2026-028; werecruit.md §Performance; ENGINE_DESIGN.md §Known limits Cost
- **Root cause:** Unknown — cost driver established as enumeration + stable-set re-fetch doubling fetch+parse; hosted split unmeasured
- **Affected platforms/components:** Single-page WeRecruit boards; larger platform sitemaps in Wave 3 reuse
- **Proposed resolution:** Coordinator options: accept (30 s bound), conditional-GET reuse, or defer stable-set proof to second run (weakens FULL — not recommended without B review)
- **Implemented resolution:** none; proof retained Mitigated 2026-12-10 (D-O3, ERR-D-2026-200): strong-ETag conditional proof halves wire bytes and removes the second parse; enumeration is resumable across runs; sitemap parse streams with deadline checks. Residual first-parse cost remains; status stays INVESTIGATING pending a live large-board measurement
- **Fixing commit:** 1ca7b36 (D-O3 cherry-pick of 57c5ddf onto 9bc1607; JI-PROMPT-2026-12-10-01)
- **Regression test:** 39 slice tests; performance live-measured
- **Verification results:** measured live 16.37 s D-O3 mitigation measured on synthetic workloads (proof bodies 2→1, wire 6.38→3.19 MB); live large-board latency within budget: not measured
- **Remaining limitations:** Decision pending at landing; hosted timing unmeasured
- **Cross-track dependencies:** Track B review for proof weakening; ID collides with slice2 ERR-D-2026-028 — coordinator renumber
- **Closure justification:** Not closed: investigation/reproduction in progress as stated.

### ERR-D-2026-059 — Niceboard variant A (range walk) fixture-verified only; no variant-A board in live budget

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / Niceboard
- **Component:** variant A /sitemaps/jobs/job_sitemap_details.xml range walk
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Variant A live-verified
- **Actual behaviour:** Variant A fixture-verified only; no variant-A board in ≤3-board live budget; variant B live-verified (ava 204 postings 2 pages; siliconflorist valid empty 0)
- **Sanitized message:** variant A fixture-verified only
- **Reproduction:** Offline fixtures both variants; live boards were variant B/empty
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Not checked; niceboard.md §Verdicts/Fixtures
- **Root cause:** Unknown — budget/scope limit stated
- **Affected platforms/components:** Variant A live confidence (1000/page, ≤200 pages, empty-page termination)
- **Proposed resolution:** Sample variant-A board at integration/onboarding
- **Implemented resolution:** Fixture coverage incl. 2 range calls per enumeration pass tested
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_niceboard.py variant A tests
- **Verification results:** fixture pass; live not measured
- **Remaining limitations:** Range-walk live behaviour unproven
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-060 — WeRecruit multi-board convergence across runs not live-run over multiple days (single board live)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / WeRecruit
- **Component:** U-D12 multi-run convergence / enrichment 20/run
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** NOT_MEASURED
- **Expected behaviour:** Multi-day multi-board convergence live-proven
- **Actual behaviour:** Live scope one board (groupe-lavance, 9 postings) + platform sitemap cost; multi-board convergence fixture/test-proven, not live-run over multiple days
- **Sanitized message:** 9 postings, distinct 9, total_expected 9
- **Reproduction:** Live single-board subset; offline U-D12 incomplete-window tests
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Not checked WeRecruit live scope; werecruit.md §Pagination
- **Root cause:** Unknown — scope/time limit stated
- **Affected platforms/components:** Convergence and incomplete-window behaviour at platform scale (~2,512 boards)
- **Proposed resolution:** none stated
- **Implemented resolution:** Cursor set-hash pinning; non-terminal total_expected=None tested
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** U-D12 incomplete-window test; stable-set drift fails closed
- **Verification results:** test-proven; multi-day live not measured
- **Remaining limitations:** Long-run convergence unproven live
- **Cross-track dependencies:** Enrichment budget 20/run (ingestion)
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-061 — SmartJobBoard RSS cap 50 bounds lag detection; RSS failure downgrades to WINDOWED

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / SmartJobBoard
- **Component:** RSS /rss/ cross-check
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** VERIFIED
- **Expected behaviour:** Lag detection across full board
- **Actual behaviour:** RSS cap 50: lag detection beyond RSS window not possible by design — bounded by stable-set proof; RSS-only ids included flagged sitemap_lag; RSS fetch/parse failure → WINDOWED (total_expected=None); RSS-only run never FULL; live 498==498, 0 lag ids
- **Sanitized message:** RSS cap 50
- **Reproduction:** Live 498-posting board; offline RSS-lag/failure tests
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Not checked RSS cap; smartjobboard.md §Oracle arithmetic
- **Root cause:** Unknown — RSS window cap is upstream/design bound per evidence
- **Affected platforms/components:** >50-job boards lag visibility
- **Proposed resolution:** Retain sitemap as enumeration carrier; stable-set proof bounds risk
- **Implemented resolution:** RSS cross-check only; WINDOWED downgrade on failure
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** RSS-lag inclusion+flag, RSS failure → WINDOWED, RSS-only never FULL tests
- **Verification results:** live 0 lag ids measured Targeted re-run 2026-12-10 (JI-PROMPT-2026-12-10-02): smartjobboard suite passes incl. RSS-lag inclusion+flag, RSS-failure WINDOWED downgrade, RSS-only never FULL (367 passed batch); live 498==498 with 0 lag ids previously measured. Status TRIAGED -> VERIFIED (locally).
- **Remaining limitations:** Lag beyond 50-item window undetectable via RSS
- **Cross-track dependencies:** none stated
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: Step 6 integrated verification; lag beyond the 50-item RSS window remains undetectable via RSS by design (stable-set proof bounds the risk)

### ERR-D-2026-062 — Sitemap rebuild lag risk: FULL proven over stale set possible (Wave 3 inheritance)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / WeRecruit / Niceboard / SmartJobBoard + Wave 3 boards
- **Component:** sitemap_engine require_stable_set proof
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** TRIAGED
- **Expected behaviour:** FULL reflects real inventory
- **Actual behaviour:** A board whose sitemap lags real inventory will prove FULL over stale set; mitigations RSS cross-checks (Niceboard subset, SJB lag inclusion); Wave 3 boards without second source inherit Taleo-style risk
- **Sanitized message:** prove FULL over a stale set
- **Reproduction:** Design analysis; no stale-set incident measured live (SJB 0 lag ids; Niceboard RSS 404 tolerated on ava)
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/ENGINE_DESIGN.md §Known limits Sitemap rebuild lag (W2-M4)
- **Root cause:** Unknown — hypothetical lag scenario, not measured incident
- **Affected platforms/components:** Closure correctness on lagging boards; Wave 3 reuse (Jobiqo, JBoard, JobBoardHQ named)
- **Proposed resolution:** Coordinator require lag assessment per Wave 3 board; RSS cross-checks where available
- **Implemented resolution:** RSS mitigations in Niceboard/SJB; stable-set proof
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Stable-set drift fails closed tests
- **Verification results:** not measured as incident Targeted re-run 2026-12-10: stable-set drift fail-closed tests pass (sitemap_engine/werecruit/smartjobboard in 367 passed batch); stale-FULL incident: not measured (none observed); risk bounded, not eliminated.
- **Remaining limitations:** Stale-FULL risk bounded, not eliminated
- **Cross-track dependencies:** Wave 3 coordinator; Taleo precedent
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-063 — Phantom sitemap entries (dead jobs) bounded not eliminated

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / sitemap family
- **Component:** detail enrichment 404 handling
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** suspected
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** VERIFIED
- **Expected behaviour:** Sitemap lists only live jobs
- **Actual behaviour:** Phantom entries: detail 404 → permanent enrichment failure → never publishes (deny-by-default); bounded, not eliminated
- **Sanitized message:** detail 404 → permanent enrichment failure
- **Reproduction:** Design analysis; no phantom measured live in slice (details 3/3 ok WeRecruit/Niceboard)
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/ENGINE_DESIGN.md §Known limits Phantom entries
- **Root cause:** Unknown — upstream sitemap staleness hypothetical
- **Affected platforms/components:** Enrichment budget waste; unpublished phantom postings
- **Proposed resolution:** Retain deny-by-default permanent-failure handling
- **Implemented resolution:** Fail-closed enrichment
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** tests/connectors/test_niceboard.py::test_phantom_sitemap_entry_detail_404_fails_closed (phantom enumerates unenriched with empty description; detail 404 raises HTTPStatusError; no posting fabricated)
- **Verification results:** not measured live Phantom regression pin added 2026-12-10 (JI-PROMPT-2026-12-10-02): niceboard suite passes with the new pin (51 passed batch). Live phantom occurrence: not measured (none observed). Status TRIAGED -> VERIFIED (locally).
- **Remaining limitations:** Phantoms consume listing slots until enrichment fails
- **Cross-track dependencies:** Ingestion enrichment
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: Step 6 integrated verification; phantom entries remain bounded (listing slots consumed until enrichment fails), not eliminated

### ERR-D-2026-064 — Sitemap engine bounds MAX_SITEMAPS=64 / MAX_ENTRIES=100,000 fail closed beyond bounds

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / sitemap family
- **Component:** sitemap_engine bounds
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** VERIFIED
- **Expected behaviour:** Boards beyond bounds enumerate
- **Actual behaviour:** MAX_SITEMAPS=64 documents, MAX_ENTRIES=100,000; both raise fail-closed beyond bounds (board outgrowing bounds needs coordinator decision, not silent truncation); largest measured 22,866 entries
- **Sanitized message:** MAX_SITEMAPS=64; MAX_ENTRIES=100,000
- **Reproduction:** Design bounds; WeRecruit platform sitemap 22,866 entries within bound
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/ENGINE_DESIGN.md §Bounds
- **Root cause:** Unknown — design bound per evidence
- **Affected platforms/components:** Future boards >100,000 entries or >64 sitemaps
- **Proposed resolution:** Coordinator decision if board outgrows bounds
- **Implemented resolution:** Bounds enforced in code: MAX_ENTRIES in parse iterator + SitemapWalk.observe; MAX_SITEMAPS in html_engine SitemapEnumerator, Niceboard, SmartJobBoard and WeRecruit walks (audit-verified per consumer).
- **Fixing commit:** af4694b
- **Regression test:** none stated for bounds
- **Verification results:** pass (local, 2026-12-10): test_entry_bounds_fail_closed pins parse + walk bounds (test_sitemap_engine.py green).
- **Remaining limitations:** Large-board support blocked pending decision
- **Cross-track dependencies:** Wave 3 reuse coordinator
- **Closure justification:** Not closed: VERIFIED locally; CLOSED at Step 6 consolidation.

### ERR-D-2026-065 — Discovery detail samples truncated before JSON-LD bodies (4096 B captures) — shapes unpinnable from samples

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3); D-B; D-D / 2 (feeds) / Niceboard / SmartJobBoard; Dayforce+Paycom; Job Boardly; JBoard; Jobiqo
- **Component:** detail fixtures JSON-LD
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 3
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none; d-b-dayforce-paycom:ERR-D-2026-034; comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:ERR-D-2026-031 (P-5)
- **Status:** VERIFIED
- **Expected behaviour:** Verbatim discovery detail fixtures | Discovery samples sufficient to pin payload shapes | Discovery detail samples contain JSON-LD bodies to pin fixtures
- **Actual behaviour:** Niceboard discovery detail sample truncated before JSON-LD block, fixture LD reconstructed from spec mapping — live detail 3/3 now covers real shape; SmartJobBoard discovery detail truncated mid-LD-block, fixture completed from spec mapping — live detail BLOCKED (ERR-D-2026-027 slice3) so real shape still unverified live for SJB | Discovery samples truncated at 4096 B; shapes unpinnable from samples; live probes required and done | Discovery detail samples (2026-12-07) truncated before JSON-LD bodies on all three platforms; fixtures are sanitized live-shape reconstructions
- **Sanitized message:** truncated before the JSON-LD block / truncated mid-LD-block | Samples truncated at 4096 B | truncated samples (no JSON-LD body)
- **Reproduction:** Fixture provenance notes | Inspect discovery samples vs live payload shapes | Inspect discovery samples vs live detail shapes 2026-12-09
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/niceboard.md §Fixtures/tests; smartjobboard.md §Fixtures/tests; integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Errors #8; integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md P-5 + Files; *_pack.md Fixtures sections
- **Root cause:** Unknown — discovery capture truncation per evidence | Truncated discovery capture | Discovery-harness sampling truncation
- **Affected platforms/components:** Fixture fidelity; SJB detail confidence | Spec/shape pinning for both platforms | Fixture fidelity for 3 platforms until live re-pin
- **Proposed resolution:** Live verification covers Niceboard; SJB pending unchallenged board (slice3 ERR-D-2026-027) | Run live probes to recover shapes | Live runs re-pin shapes; coordinator note sampling truncation as discovery-harness limitation
- **Implemented resolution:** Reconstructed fixtures; Niceboard live 3/3 verified; Live probes done; Dayforce body shape recovered from app JS chunks paginationStart 25/page; Fixtures labelled reconstructions; 2026-12-09 live runs re-pinned shapes, no fixture corrections needed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_niceboard.py / test_smartjobboard.py detail tests; Fixtures are live-capture derivatives: dayforce 6 fixtures, paycom 7 fixtures sitemap spec-shaped labelled; fixture suites pass (54); live shapes match fixtures
- **Verification results:** Niceboard verified live; SJB fixture-only; VERIFIED; verified-closed for these three platforms
- **Remaining limitations:** SJB LD shape live-unconfirmed; Paycom sitemap fixture remains spec-shaped labelled, not live urlset; Sampling truncation itself remains a discovery-harness limitation for coordinator to note (may affect other platforms' fixtures)
- **Cross-track dependencies:** Slice3 ERR-D-2026-027; Discovery evidence consolidation; Discovery harness owner / coordinator; ID collision 031 x5
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-066 — Niceboard crawl-delay 1 s observed; admission-side handling pending B Gate 1B

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / Niceboard
- **Component:** limiter / robots crawl-delay admission
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** FIXED
- **Expected behaviour:** Crawl-delay honoured by admission limiter
- **Actual behaviour:** Crawl-delay 1 s observed on ava robots (admission-side handling is B Gate 1B's); live run at 0.5 rps
- **Sanitized message:** crawl-delay 1 s observed on ava robots
- **Reproduction:** Live avajobboard.niceboard.co robots
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/niceboard.md §Rate domains
- **Root cause:** Unknown — admission handling ownership stated, mechanism not in evidence
- **Affected platforms/components:** Niceboard polling cadence compliance
- **Proposed resolution:** Track B Gate 1B admission handling
- **Implemented resolution:** B Gate 5 V2 §1 encodes crawl_delay_s admission handling (floors spacing, caps sustained rate at 1/delay; per-board robots read at activation may only tighten) with M20 as the conformance cell. Niceboard 1 s delay is already satisfied by the 0.5 rps default spacing (2 s).
- **Fixing commit:** B57 61911e0 (B-side)
- **Regression test:** none stated
- **Verification results:** B-side pass (B57 suites); D cross-check not measured — §7 M20 on integrated candidate is the closure evidence.
- **Remaining limitations:** Per-board robots crawl-delay read at activation remains the tightening source.
- **Cross-track dependencies:** Track B Gate 1B
- **Closure justification:** Not closed: FIXED on B candidate; CLOSED after D §7 M20 cross-check passes on the integrated candidate.

### ERR-D-2026-067 — Niceboard /jobs.rss 404 live on ava — RSS-absent path exercised (cross-check unavailable on that board)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-A (Wave 2 Slice 3) / 2 (feeds) / Niceboard
- **Component:** RSS subset cross-check
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** slice3-sitemap:none
- **Status:** VERIFIED
- **Expected behaviour:** RSS present for subset cross-check
- **Actual behaviour:** ava /jobs.rss 404 live — RSS-absent path exercised and tolerated (enumeration stands on sitemap proof); siliconflorist index + empty RSS verified
- **Sanitized message:** /jobs.rss 404 live
- **Reproduction:** Live ava board 204 postings
- **Evidence location:** integration/evidence/wave2-2026-12-09/slice3-sitemap/EVIDENCE.md §Niceboard; niceboard.md §Performance
- **Root cause:** Unknown — RSS absent on that board per measurement
- **Affected platforms/components:** RSS lag mitigation unavailable where RSS absent (cf. sitemap-lag risk)
- **Proposed resolution:** Tolerate absence; sitemap proof stands
- **Implemented resolution:** RSS-absent tolerated; T2 requires RSS empty/absent handling
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** RSS-absent tests
- **Verification results:** live-exercised pass Targeted re-run 2026-12-10 (JI-PROMPT-2026-12-10-02): niceboard suite passes incl. RSS-absent (404) tolerance paths (51 passed batch); ava /jobs.rss 404 previously exercised live. Status TRIAGED -> VERIFIED (locally).
- **Remaining limitations:** Boards without RSS lose lag cross-check
- **Cross-track dependencies:** Sitemap-lag risk entry
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: Step 6 integrated verification; boards without RSS lose the lag cross-check by design

### ERR-D-2026-068 — Dayforce discovery premise Cloudflare-403 for bare clients not reproduced

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Dayforce
- **Component:** search API discovery/spec
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-027
- **Status:** VERIFIED
- **Expected behaviour:** Search API Cloudflare-403 for bare clients per discovery spec
- **Actual behaviour:** CSRF + search answered 400→200 from probe egress with honest UA; GET /api/auth/csrf then POST /api/geo/{ns}/jobposting/search with X-CSRF-TOKEN reachable anonymously
- **Sanitized message:** Cloudflare-403 premise not reproduced
- **Reproduction:** Anonymous CSRF bootstrap + search POST on tenant diversified/CANDIDATEPORTAL
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Dayforce Method; Errors #1
- **Root cause:** Discovery premise/spec drift; measured route contradicts premise
- **Affected platforms/components:** Dayforce listing method/spec
- **Proposed resolution:** Build connector on measured CSRF+search route
- **Implemented resolution:** Connector built on measured route; spec corrected by measurement
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 46 passed dayforce+paycom+boundary; live walk 5 pages 102/102
- **Verification results:** Live M10: 102 postings, 102 distinct, total_expected 102 in 12.8s at 0.5 rps; detail job 20384 enriched 8334→17957 chars
- **Remaining limitations:** Single-tenant evidence; A24 pinning not measured in sandbox
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-069 — Paycom enumeration routes all fail on sample tenant; platform DOCUMENTED

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paycom
- **Component:** listing/enumeration sitemap + /api/ats/job-postings/ + portal root
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** external restriction
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-028
- **Status:** BLOCKED
- **Expected behaviour:** Robots-allowed enumeration route yields tenant job IDs
- **Actual behaviour:** Sitemap route 404-empty; all /api/ats/job-postings/ shapes 404 Paycom Disruption page; portal root + /jobs 404-empty; board listing path robots-disallowed and never fetched
- **Sanitized message:** Enumeration unproven live; sitemap missing/empty/non-urlset → incomplete, closes nothing
- **Reproduction:** Tenant Concerto Renal Services: fetch sitemap.php, api shapes, portal root//jobs within robots allow-list
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Paycom Method/Live verification; Errors #2
- **Root cause:** External restriction/unproven enumeration on sample tenant
- **Affected platforms/components:** Paycom listing completeness, persistable/integrated/activated all ✗
- **Proposed resolution:** Verify a tenant whose sitemap.php serves real urlset at onboarding; no further live enumeration probing without new evidence
- **Implemented resolution:** Fail-closed connector: sitemap missing/empty/non-urlset → ConnectorParseError incomplete; FULL-conditional proof shape fixture-verified only
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Sitemap 404/foreign-tenant fail-closed tests; 46 passed suite
- **Verification results:** Live listing fail-closed ConnectorParseError sitemap 404 as designed; detail job 628056 pass 4651 chars posted 2026-08-19; bad job 99999999 fail-closed; probes ≈18+≈6
- **Remaining limitations:** Listing blocked; detail pass only; DOCUMENTED ceiling until tenant sitemap verifies
- **Cross-track dependencies:** Step 6 onboarding gate; DEP-D-01 URL policy
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-070 — Dayforce coordinates string in search vs dict in detail

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Dayforce
- **Component:** payload schema coordinates
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-029
- **Status:** VERIFIED
- **Expected behaviour:** Consistent coordinates type across search/detail
- **Actual behaviour:** coordinates is string in search payload vs dict in detail payload
- **Sanitized message:** Schema variance coordinates string vs dict
- **Reproduction:** Compare search envelope jobPostings vs detail SSR jobs query payloads
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Errors #3
- **Root cause:** Upstream schema variance
- **Affected platforms/components:** Dayforce field mapping
- **Proposed resolution:** Ignore coordinates
- **Implemented resolution:** Connector ignores coordinates
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Covered in 46 passed dayforce+paycom+boundary suite
- **Verification results:** Live walk/detail pass 102/102
- **Remaining limitations:** Coordinates not mapped
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-071 — Dayforce POST initially forwarded client Authorization header

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Dayforce
- **Component:** CSRF/search POST credential handling
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** Client credentials stripped before public bootstrap/search POST
- **Actual behaviour:** Initial POST forwarded client Authorization header on non-public path; test caught leak
- **Sanitized message:** Authorization header leak to Dayforce POST
- **Reproduction:** Test assertion on outbound POST headers before fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Security; Errors #4
- **Root cause:** Missing credential stripping before bootstrap
- **Affected platforms/components:** Dayforce CSRF+search POST; security
- **Proposed resolution:** Apply CSOD credential-stripping pattern
- **Implemented resolution:** Credentials stripped before bootstrap; session cleared at walk completion
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Regression test asserts header absence; credential stripping assertions in 46 passed
- **Verification results:** FIXED+VERIFIED per evidence; Mypy strict clean both modules; Ruff clean
- **Remaining limitations:** POST single-attempt post_read_only=False until WS-F flip
- **Cross-track dependencies:** Track B limiter / WS-F POST review
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-072 — lxml pull-parser elements lack text_content() — bounded-parse trees are etree._Element, not HtmlElement

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B; D-C / 3 (HTML/JSON-LD) / Dayforce+Paycom; html_engine (shared); Deel, Freshteam consumers; Hireology, PageUp, Recooty, TriNet (shared parsing pattern)
- **Component:** parsing.py bounded HTML / etree vs HtmlElement
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 3
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-031; d-c-engine-deel-freshteam:ERR-D-2026-028; d-c-hireology-pageup-recooty-trinet:ERR-D-2026-027
- **Status:** VERIFIED
- **Expected behaviour:** text_content() available on parsed elements | HtmlElement API incl. text_content() available on bounded-parse trees
- **Actual behaviour:** text_content unavailable on parse_html_bounded elements (etree vs HtmlElement) | Trees are etree._Element without text_content(); first engine version raised AttributeError in 11 tests | Pull-parser elements lack text_content; initial code raised errors in 15 tests
- **Sanitized message:** lxml text_content unavailable | AttributeError (text_content missing on _Element) | AttributeError-class failure: text_content missing (exact message not quoted)
- **Reproduction:** Call text_content on parse_html_bounded element in either connector | Call text_content() on tree returned by parse_html_bounded; run engine test suite (11 failures) | Run initial D-C suites against bounded-parse trees calling text_content()
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Errors #5; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #2; integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-027
- **Root cause:** parse_html_bounded returns etree elements without HtmlElement text_content | Bounded parser uses pull parser producing _Element, not HtmlElement; engine assumed HtmlElement API | Bounded parser produces lxml pull-parser _Element without HtmlElement text_content API
- **Affected platforms/components:** Both Dayforce and Paycom text extraction | html_engine first version; latent same class in any connector assuming HtmlElement API on bounded-parse trees | All four D-C connectors initial implementation; latent in any connector assuming HtmlElement API
- **Proposed resolution:** Switch to itertext() | Replace text_content() with itertext() helper | Use itertext() everywhere
- **Implemented resolution:** itertext() helper adopted in html_engine and affected connectors (Dayforce/Paycom, Deel/Freshteam engine, Hireology group); regression tests pin bounded-tree text extraction.
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 46 passed dayforce+paycom+boundary; Regression pinned in engine tests (17 engine unit tests passing); 51 D-C tests passed (29 functions parametrized); 66 passed with boundary selection
- **Verification results:** pass — engine tests 17 passed; Hireology group 15 initial failures resolved; Dayforce/Paycom suite 46 passed
- **Remaining limitations:** none stated; Latent instances in other connectors not audited in this pack; None stated for these four modules
- **Cross-track dependencies:** Shared parsing.py / A22; Same defect class as ERR-D-2026-027 in d-c-hireology-pageup-recooty-trinet (15 failures there); merge as one register entry with two source sightings. ID 028 collides with Hireology 404 entry in other dir; Same defect as ERR-D-2026-028 in engine pack (11 failures there). ID 027 collides with Freshteam marker entry in engine pack; merge sightings, renumber
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-073 — Paycom nonexistent job returns HTTP 200 soft-404 with no JobPosting

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paycom
- **Component:** detail route
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** external restriction
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:ERR-D-2026-032
- **Status:** VERIFIED
- **Expected behaviour:** Nonexistent job returns 404 or explicit not-found
- **Actual behaviour:** Nonexistent job → 200 without JobPosting/marker; wrong clientkey → Job board does not exist marker T1
- **Sanitized message:** Soft-404: 200 with no JSON-LD/marker
- **Reproduction:** Fetch detail for bad job 99999999; wrong clientkey T1
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Paycom Method; Errors #6
- **Root cause:** Upstream soft-404 external shape
- **Affected platforms/components:** Paycom detail not-found handling
- **Proposed resolution:** Handle as parse-level not-found fail-closed
- **Implemented resolution:** 200 without JobPosting treated fail-closed parse-level not-found
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Bad job fail-closed in tests/live; JSON-envelope + HTML-JSON-LD routes tested
- **Verification results:** Live bad job 99999999 fail-closed; detail 628056 pass
- **Remaining limitations:** none stated
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-074 — Transient transport timeouts/resets recorded during probes (Dayforce/Paycom warm-up; JobMount/Flashlights RemoteProtocolError)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B; D-D / 3 (HTML/JSON-LD) / Dayforce; Paycom; JobMount; Talenetic tenant hunt
- **Component:** board SSR fetch transport
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** transient transport failure
- **Evidence label:** confirmed
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:no-ID; d-b-dayforce-paycom:no-ID; comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:none (transient observations, explicitly not defects)
- **Status:** NOT_REPRODUCIBLE
- **Expected behaviour:** Board fetch completes within 30s | Detail fetch without warm-up timeouts | n/a
- **Actual behaviour:** First fetch ReadTimeout at 30s; succeeded at 90s | Paycom detail timeouts warm-up occurred | As titled; vendor clients page unreachable (403) so JobMount second-tenant sourcing is onboarding work
- **Sanitized message:** ReadTimeout 30s | Detail timeouts warm-up | RemoteProtocolError; robots 403; casino-spam redirect
- **Reproduction:** First board fetch with 30s timeout | Initial Paycom detail probes | Live probes as in packs
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Errors #9; integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md Transient observations; jobmount.md Identity; talenetic.md
- **Root cause:** Unknown | Transient/external
- **Affected platforms/components:** Dayforce probe latency | Paycom detail probe latency | JobMount second-tenant sourcing; Talenetic tenant hunt
- **Proposed resolution:** Record only; no register entry proposed by source | Record only | Onboarding tenant sourcing (JobMount); vendor-confirmed tenant (Talenetic ERR 027)
- **Implemented resolution:** Hosts stopped per stop conditions; no circumvention
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** n/a
- **Verification results:** Succeeded at 90s; live walk 12.8s thereafter; Detail 628056 ultimately pass 4651 chars; measured
- **Remaining limitations:** Transient; JobMount template variance partial pending second tenant
- **Cross-track dependencies:** Onboarding; ID: none
- **Closure justification:** Not closed: not reproduced under stated conditions; monitor/reopen on recurrence.

### ERR-D-2026-075 — Dayforce live evidence single tenant; >=2-tenant oracle gate remains

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Dayforce
- **Component:** live verification coverage
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** >=2-tenant oracle gate from spec satisfied
- **Actual behaviour:** Only tenant diversified/CANDIDATEPORTAL live-verified: 102/102, 5 pages; single-tenant evidence labelled
- **Sanitized message:** Single-tenant evidence only
- **Reproduction:** Onboard second Dayforce tenant and run oracle comparison
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Dayforce Live verification; Verdicts
- **Root cause:** Unknown
- **Affected platforms/components:** Dayforce live-verified strength
- **Proposed resolution:** Run >=2-tenant oracle at onboarding verification
- **Implemented resolution:** None yet
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture T1/T2/T3 and FULL walk tests pass
- **Verification results:** 1 tenant pass; second tenant not measured
- **Remaining limitations:** Oracle gate remains
- **Cross-track dependencies:** Onboarding verification
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-076 — Dayforce search POST single-attempt until WS-F flip review

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Dayforce
- **Component:** POST limiter post_read_only=False D08-03
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:no-ID
- **Status:** DEFERRED
- **Expected behaviour:** Read-only-in-effect search POST eligible for normal retry/limiter treatment
- **Actual behaviour:** POST single-attempt post_read_only=False until WS-F flip; one CSRF re-bootstrap on 401/403 then blocked
- **Sanitized message:** POST single-attempt
- **Reproduction:** Force 401/403 on search POST and observe single re-bootstrap then blocked
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Dayforce Security; Shared needs
- **Root cause:** D08-03 POST-path caution pending WS-F/B review
- **Affected platforms/components:** Dayforce resilience/limiter behaviour
- **Proposed resolution:** WS-F flip review after B limiter review
- **Implemented resolution:** Single-attempt + one CSRF re-bootstrap implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** CSRF re-bootstrap + POST single-attempt tests pass
- **Verification results:** Implemented behaviour verified offline/live
- **Remaining limitations:** Flip not approved
- **Cross-track dependencies:** Track B limiter; WS-F
- **Closure justification:** Not closed: deferred by recorded decision; revisit trigger stated.

### ERR-D-2026-077 — Paycom detail-required production convergence gap 500-job tenant needs 3 runs

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paycom
- **Component:** production fit detail enrichment 10/page 20/run
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Few-second/full convergence in one run
- **Actual behaviour:** 500-job tenant needs 50 detail fetches per full sync; 20/run claim budget → 3 runs to converge; incremental fetches only new/changed via enrichment contract
- **Sanitized message:** 50 detail fetches; 3 runs estimated
- **Reproduction:** Model 500-job tenant at 10 details/page against 20/run budget
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Tests production fit
- **Root cause:** Detail-required design with per-fetch accounting
- **Affected platforms/components:** Paycom hosted visibility/convergence
- **Proposed resolution:** Rely on incremental enrichment contract; hosted acceptance to measure
- **Implemented resolution:** Detail-required listing pages 10/page implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Estimated only; hosted not measured
- **Remaining limitations:** Large-tenant convergence not live-measured
- **Cross-track dependencies:** Track B limiter 0.5 rps
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-078 — Dayforce salary employment company not published in measured payloads mapped None

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Dayforce
- **Component:** field mapping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-dayforce-paycom:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Salary/employment/company populated if published
- **Actual behaviour:** Salary/employment/company not published in measured payloads → None; attributes incl PayType retained raw only; PayType is pay basis not employment type mapping deliberately rejected
- **Sanitized message:** Fields not published → None
- **Reproduction:** Inspect search/detail payloads for salary/employment/company fields
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-dayforce-paycom/EVIDENCE.md Dayforce Field mapping
- **Root cause:** Upstream payloads do not publish fields in measured tenants
- **Affected platforms/components:** Canonical field completeness
- **Proposed resolution:** Keep None; retain raw attributes
- **Implemented resolution:** None mapping implemented; PayType raw only
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Field mapping covered in 46 passed
- **Verification results:** Live detail enriched description/updated_at; salary etc remain None
- **Remaining limitations:** Other tenants may publish fields not measured
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-079 — Paylocity task brief POST GetJobListings route not evidenced; GET pageData implemented

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paylocity
- **Component:** listing route selection
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:ERR-D-2026-12-09-DB1
- **Status:** VERIFIED
- **Expected behaviour:** POST GetJobListings route verified by discovery
- **Actual behaviour:** Discovery evidence verifies only GET pageData route; implemented evidenced GET route; POST route not measured
- **Sanitized message:** Brief named POST route; evidence verifies GET only
- **Reproduction:** Compare brief route vs discovery evidence/live GET board HTML window.pageData
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Errors DB1; paylocity/PACK.md Method
- **Root cause:** Brief/discovery mismatch
- **Affected platforms/components:** Paylocity listing method confidence
- **Proposed resolution:** Close when coordinator confirms route choice
- **Implemented resolution:** GET pageData board route + JSON-LD detail implemented and live-verified; implementation accepted in the 66-connector closure (Uzair 2026-12-09). POST GetJobListings route remains unevidenced and unused.
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_paylocity pass; live listing 119/119 in 1.23s
- **Verification results:** pass (live): GET route live-verified 119 postings, wrong-GUID fail-closed.
- **Remaining limitations:** POST route unknown; GET route is the supported surface.
- **Cross-track dependencies:** Coordinator route confirmation
- **Closure justification:** Not closed: VERIFIED; CLOSED at Step 6 consolidation. POST route stays not measured (limitation, not a defect).

### ERR-D-2026-080 — Discovery samples are JS shells (Paylocity detail_sample.html without ld+json; iCIMS listing shell)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paylocity; iCIMS
- **Component:** discovery evidence sample detail JSON-LD
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:ERR-D-2026-12-09-DB2; d-b-paylocity-icims:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Saved detail_sample.html contains JSON-LD proving detail route | Discovery listing sample contains server-rendered cards
- **Actual behaviour:** Saved detail_sample.html has no ld+json 9 KB shell class; live re-measurement 2026-12-09 confirms JSON-LD exists 4812-char description salary USD 68800.0-86000.0/YEAR | Discovery listing sample was a shell; fixtures use live-shape cards instead
- **Sanitized message:** detail_sample.html no ld+json 9 KB shell | Listing sample shell
- **Reproduction:** Inspect saved detail_sample.html for ld+json; fetch live detail | Inspect discovery listing sample vs live in_iframe=1 cards
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Errors DB2; Paylocity live; integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/icims/PACK.md Fixtures
- **Root cause:** Defective discovery sample artifact | Defective/shell discovery capture
- **Affected platforms/components:** Discovery evidence reliability | Fixture provenance
- **Proposed resolution:** Replace sample at coordinator consolidation | Use live-shape derivatives with README provenance
- **Implemented resolution:** Live re-measurement confirms spec conclusion stands; Fixtures under tests/fixtures/icims live-shape cards
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail JSON-LD tests pass; 35 passed final paylocity+icims; test_icims pass shell fail-closed etc
- **Verification results:** Live detail pass 4812 chars; Live listing 2043 reconciled
- **Remaining limitations:** Sample to be replaced; Original sample defective
- **Cross-track dependencies:** Discovery consolidation; DB2 class also iCIMS shell sample; Discovery consolidation DB2 class
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-081 — iCIMS page walk duplicate ids across pages due live churn 41-page portal

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / iCIMS
- **Component:** pagination pr=0..N-1 churn reconciliation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:ERR-D-2026-12-09-DB3
- **Status:** VERIFIED
- **Expected behaviour:** Stable distinct ids across sequential pages
- **Actual behaviour:** First walk failed closed on duplicate ids across pages; rows shifting across page boundaries mid-walk on 41-page portal
- **Sanitized message:** Duplicate job ids across pages
- **Reproduction:** Walk careers-brightspring 41 pages at 0.5 rps without dedup
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md iCIMS live; Errors DB3; icims/PACK.md Pagination
- **Root cause:** Live churn shifting rows across page boundaries
- **Affected platforms/components:** iCIMS completeness proof
- **Proposed resolution:** Identity dedup + overlap counting + one re-walk; sitemap reconciliation as proof
- **Implemented resolution:** Churn-overlap dedup + one re-walk implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Live re-walk pass 2043; offline overlap covered by dedup logic/sitemap-gap test
- **Verification results:** Second walk 2043 postings total_expected 2043 in 85.7s; detail 7251 chars FULL_TIME
- **Remaining limitations:** Large-portal resumable production shape pending
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-082 — Paylocity facet counts may be absent on some tenants weakening cross-check

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paylocity
- **Component:** completeness Departments/Locations facet-sum cross-check
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Departments/Locations facet sums always available for FULL cross-check
- **Actual behaviour:** Facet counts may be absent on some tenants; cross-check then rests on identity reconciliation alone still fail-closed
- **Sanitized message:** Facet counts may be absent
- **Reproduction:** Onboard tenant without facet counts and run listing
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Risk; paylocity/PACK.md Limitations
- **Root cause:** Unknown tenant variance
- **Affected platforms/components:** FULL proof redundancy
- **Proposed resolution:** Retain identity reconciliation fail-closed; measure absent-facet tenants at onboarding
- **Implemented resolution:** Facet mismatch test + identity reconciliation implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Facet mismatch test pass
- **Verification results:** Live tenant 119/119 FULL pass; absent-facet tenant not measured
- **Remaining limitations:** Tenant variance unmeasured
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-083 — iCIMS large-portal walk exceeds 15s worker budget; resumable streaming pending

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / iCIMS
- **Component:** production fit pagination/detail convergence
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** production-fit risk
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:no-ID
- **Status:** FIXED
- **Expected behaviour:** Listing fits single 15s worker budget
- **Actual behaviour:** 41-page walk 85.7s probe at 0.5 rps for 2043 jobs exceeds 15s; deadline-safe incomplete closes nothing; detail convergence ceil(2043/20)=103 runs estimated
- **Sanitized message:** 85.7s > 15s budget; 103 detail runs estimated
- **Reproduction:** Run 41-page walk at 0.5 rps under 15s budget
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md iCIMS Production fit; icims/PACK.md Performance
- **Root cause:** Page-per-walk design at 0.5 rps over 41 pages plus detail-required 20/run
- **Affected platforms/components:** iCIMS activation for large portals
- **Proposed resolution:** Cursor-resumable page-per-call streaming production shape before activation
- **Implemented resolution:** None yet Superseded 2026-12-10 (D-O3): resumable cursor-paginated walk implemented — one page per segment, validated walk-state cursors, terminal sitemap-reconciliation proof unchanged; synthetic 2,043-posting portal converges across segments and after stop-and-resume. See ERR-D-2026-199 for the defect record
- **Fixing commit:** 1ca7b36 (D-O3 cherry-pick of 57c5ddf onto 9bc1607; JI-PROMPT-2026-12-10-01)
- **Regression test:** Live walk pass after DB3 fix
- **Verification results:** FIXED locally (synthetic-measured, D-O3): 41 segments, worst 3.413 s contended, 2,043/2,043 converged; stop-after-10 resume converges. Live large-portal run: not measured. Closure condition: integrated-candidate verification (ERR-D-2026-199)
- **Remaining limitations:** Resumable shape pending; 10000/day conditional cap declared
- **Cross-track dependencies:** Track B limiter 10000/day; production runtime
- **Closure justification:** Not closed: FIXED locally. Closure condition: integrated verification on the Step 6 candidate (ERR-D-2026-199)

### ERR-D-2026-084 — iCIMS detail CDN gating possible on some tenants yielding partial records

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / iCIMS
- **Component:** detail JSON-LD fetch
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Detail JSON-LD reachable all tenants
- **Actual behaviour:** Detail CDN gating possible on some tenants partial records; live brightspring detail pass 7251 chars company Gateway Pediatric Therapy salary null
- **Sanitized message:** CDN gating possible
- **Reproduction:** Onboard CDN-gated tenant and fetch detail
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/icims/PACK.md Limitations
- **Root cause:** Unknown tenant CDN variance
- **Affected platforms/components:** Detail enrichment completeness
- **Proposed resolution:** Fail-closed/partial handling per contract; measure at onboarding
- **Implemented resolution:** Detail-required with 20/run budget; sitemap lastmod change detection
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail + foreign-posting tests pass
- **Verification results:** 1 tenant pass; gated tenant not measured
- **Remaining limitations:** Tenant variance
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-085 — Paylocity second live tenant and live empty-board not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paylocity
- **Component:** live coverage
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** >=2 tenants and live empty board measured
- **Actual behaviour:** Only GUID 270fd127… tenant live: 119/119; second tenant not measured; live empty-board not measured offline T2 tests cover
- **Sanitized message:** Second tenant/empty not measured
- **Reproduction:** Run live verify on second GUID and empty board
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Skipped; Paylocity live
- **Root cause:** Unknown
- **Affected platforms/components:** Live-verified breadth
- **Proposed resolution:** Measure at onboarding
- **Implemented resolution:** None yet
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Empty/facet/T1 offline tests pass
- **Verification results:** Partial coverage
- **Remaining limitations:** GUID discovery manual at onboarding
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-086 — iCIMS second tenant live empty vanity/JibeApply surfaces not measured/rejected

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / iCIMS
- **Component:** live coverage tenant validation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Second tenant, live empty, vanity domains measured
- **Actual behaviour:** Only careers-brightspring live 2043; second tenant/live empty not measured; vanity-domain and JibeApply rejected by tenant validation out of scope; wrong slug 404 T1 pass
- **Sanitized message:** Coverage gaps; vanity rejected
- **Reproduction:** Probe second slug, empty portal, vanity domain
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Skipped; icims/PACK.md Endpoint validation/Limitations
- **Root cause:** Scope/tenant validation design
- **Affected platforms/components:** iCIMS coverage breadth
- **Proposed resolution:** Onboarding measurement; slug discovery manual process
- **Implemented resolution:** Host regex rejects JibeApply/vanity
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Discovery/T1/shell tests pass
- **Verification results:** Partial
- **Remaining limitations:** Slug discovery manual
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-087 — PG16 ingestion replay not measured for Paylocity+iCIMS Step 6 owns

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Paylocity+iCIMS
- **Component:** PostgreSQL ingestion replay
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-paylocity-icims:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** PG16 ingestion replay proves persistable
- **Actual behaviour:** PG16 ingestion replay not run; Step 6 integration verification owns it
- **Sanitized message:** PG16 replay not measured
- **Reproduction:** Run Step 6 PG16 ingestion replay with both connectors
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-paylocity-icims/EVIDENCE.md Skipped
- **Root cause:** Integration phase not yet executed
- **Affected platforms/components:** Persistable verdict
- **Proposed resolution:** Step 6 integration verification
- **Implemented resolution:** None yet
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Not measured
- **Remaining limitations:** Persistable unproven
- **Cross-track dependencies:** Step 6 integration; Supabase/Postgres
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-088 — Avature raw-anchor offset stepping skips half board 24 anchors/12 ids

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** pagination jobOffset stepping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-027
- **Status:** VERIFIED
- **Expected behaviour:** Offset advances by jobs per page tenant pagination 0/12/24
- **Actual behaviour:** Task design raw-anchor stepping: verified tenant renders 2 anchors/job 24 anchors/12 ids page1; raw stepping would skip half board
- **Sanitized message:** 24 anchors / 12 ids
- **Reproduction:** Walk bloomberg.avature.net/careers stepping by raw anchor count
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature 027; avature/EVIDENCE.md §4 §11
- **Root cause:** Title+Apply anchor pairs per job
- **Affected platforms/components:** Avature completeness enumeration
- **Proposed resolution:** Distinct-id stepping
- **Implemented resolution:** Offset advances by distinct-id count; caps offset>200000 pages>2000 distinct>100000
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture contract walk + live walk 26 pages offsets 0…288 step12 terminal 300
- **Verification results:** Live 299/299 distinct==total 299 hash 2d9b0067433e96a982d2225951b546439d3e86efc3a7bcacee893f1a06409441 identical 2 runs
- **Remaining limitations:** Page size variance 6-20 across tenants fixture-covered
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-089 — Avature detail h1 is portal brand Bloomberg mis-titles postings

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** detail title extraction
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-028
- **Status:** VERIFIED
- **Expected behaviour:** h1 is job title
- **Actual behaviour:** Verified tenant h1 is portal brand Bloomberg; h1-first order would mis-title every detail; og:title is job title live
- **Sanitized message:** h1 = Bloomberg brand
- **Reproduction:** Extract detail title h1-first on bloomberg tenant 3 details
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature 028; avature/EVIDENCE.md §6 §11
- **Root cause:** Tenant theme uses h1 for brand
- **Affected platforms/components:** Avature detail title mapping
- **Proposed resolution:** og:title first; h1 only when != og:site_name
- **Implemented resolution:** Title order corrected og:title → h1≠site → title prefix
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail label/value + JSON-LD mapping tests; 56 passed avature+boundary
- **Verification results:** Live 3/3 detail titles match listing; 299/299 anchor titles
- **Remaining limitations:** Theme variance across tenants
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-090 — Avature label-class wrapper produces concatenated pseudo-label

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** detail label/value extraction
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-029
- **Status:** VERIFIED
- **Expected behaviour:** Leaf labels only e.g. location/business area/ref #
- **Actual behaviour:** Wrapper class containing label produced pseudo-label location sydney business area … in raw
- **Sanitized message:** Pseudo-label concatenated
- **Reproduction:** Parse verified-tenant detail label wrapper
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature 029; avature/EVIDENCE.md §11
- **Root cause:** Wrapper element class contains label substring
- **Affected platforms/components:** Avature raw labels/field mapping
- **Proposed resolution:** Leaf-label rule + regression fixture
- **Implemented resolution:** Leaf-label rule implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Container-label regression fixture in test_avature
- **Verification results:** Live labels exactly {business area, location, ref #} after fix 3/3
- **Remaining limitations:** none stated
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-091 — Avature live harness transport wrapper bypassed proxy mounts and pin path

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** live harness ledger/DoH pin
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** Harness ledger records requests and DoH validation runs
- **Actual behaviour:** First harness wrapped client transport bypassing proxy mounts empty ledger and disabled real-transport pin path DoH skipped
- **Sanitized message:** Empty ledger; DoH skipped run1
- **Reproduction:** Run first live harness version
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature 030; avature/EVIDENCE.md §11
- **Root cause:** Transport wrapper bypassed mounts
- **Affected platforms/components:** Run1 evidence validity
- **Proposed resolution:** Event-hook ledger; rerun
- **Implemented resolution:** Event-hook ledger fixed; run2 exercised DoH validation; run1 superseded identical result
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Two identical runs id-set hash equal
- **Verification results:** Cumulative 64/150 requests: 3 probe+1 failed connect+30 run1+30 run2; run2 pass 299/299
- **Remaining limitations:** Socket pinning still not measured
- **Cross-track dependencies:** Harness environment
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-092 — Sandbox direct (proxy-less) egress fails TLS (WRONG_VERSION_NUMBER / SSL) — live verification requires proxy egress

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B; D-C / 3 (HTML/JSON-LD) / Avature; sandbox live-verification environment
- **Component:** egress TLS proxy environment
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** environmental failure
- **Evidence label:** environmental
- **Occurrences:** 3
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-032; d-c-engine-deel-freshteam:ERR-D-2026-033; d-c-careerplug-firststage-gohire:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Direct egress TLS succeeds | Direct egress to live tenants succeeds | Ambient proxy env usable by httpx; direct egress available
- **Actual behaviour:** Proxy-less direct egress fails TLS WRONG_VERSION_NUMBER; live verification requires proxy environment | Direct egress fails SSL; live work required proxy route with DNS-over-HTTPS destination validation | Bracketed [::1] NO_PROXY entries break httpx URL parsing; direct egress fails SSL; live runs used proxy egress with NO_PROXY sanitized to localhost,127.0.0.1
- **Sanitized message:** WRONG_VERSION_NUMBER | SSL failure on direct egress (exact error not quoted) | httpx URL parsing failure under bracketed NO_PROXY; SSL failure on direct egress (exact texts not quoted)
- **Reproduction:** Unset proxy vars and attempt live fetch | Attempt direct HTTPS fetch from sandbox without proxy | Run httpx with sandbox NO_PROXY containing [::1]; attempt direct egress
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature 032; avature/EVIDENCE.md §11; integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #7; header egress note; integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md header Environment note
- **Root cause:** Sandbox egress requires proxy | Sandbox egress environment defect (not code); root cause not diagnosed in source | Sandbox env form incompatible with httpx parser; direct egress SSL defect (not code)
- **Affected platforms/components:** Live harness setup | All live verification from sandbox; A24 socket pinning could not be exercised on this route | All live verification in this pack (26 requests total across platforms)
- **Proposed resolution:** Do not unset proxy vars for live runs; offline tests correctly unset | Workaround: proxy route + DoH validation (probe precedent); production fit separate verdict per D08-08 | Sanitize NO_PROXY; proxy egress with DoH validation
- **Implemented resolution:** Recorded guidance; live runs via egress proxy hostname + DoH; Proxy workaround used for Deel (~12 sends) and Freshteam (~11 sends); Workaround applied for all live runs
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Live via proxy pass 299/299; Live verification completed via proxy route; stop conditions never triggered; Live runs completed: CareerPlug 12, FirstStage 10, GoHire 4 requests
- **Remaining limitations:** Direct egress not measured further; Socket IP pinning not exercised (A24 partial); direct-route behaviour unverified; Ambient env remains broken for future runs
- **Cross-track dependencies:** Sandbox environment; Same environment limitation in careerplug and hireology packs; merge with NO_PROXY and A24 entries as one environment cluster or keep separate per coordinator preference; Same environment defect as ERR-D-2026-033 (engine pack) and hireology pack NO_PROXY note; merge as one
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-093 — SAP RMK beyond-end wrap returns first-10 tiles forcing wasteful re-walk

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** RMK startrow pagination terminal
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-033
- **Status:** VERIFIED
- **Expected behaviour:** Beyond-end startrow returns empty fragment terminal
- **Actual behaviour:** uoguelph wraps startrow>=52 to first 10 tiles; startrow 52 and 100 both return first 10 ids; initial empty-only termination forced re-walk run1 8 pages 124 postings
- **Sanitized message:** Wrap terminal repeats first 10
- **Reproduction:** Fetch tiles startrow 52 and 100 on uoguelph total 52
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 033; sapsuccessfactors/EVIDENCE.md Pagination/Errors original 027
- **Root cause:** Server wrap behaviour instead of empty fragment
- **Affected platforms/components:** RMK completeness/efficiency
- **Proposed resolution:** Beyond-end repeat page is terminal confirmation; retain two-walk digest reconciliation
- **Implemented resolution:** Wrap terminal implemented; new ids beyond total mark drift
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Beyond-end wrap terminal test; 55 passed SF+boundary final
- **Verification results:** Live run2 4 pages 20+20+12+10wrap distinct 52==52 digest 7076a6f6c0269cd4 identical both runs
- **Remaining limitations:** Other tenants wrap variance unmeasured
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-094 — SAP CSB-shell doctype-only 16-byte tile body masked CSB fallback as malformed HTML

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** parse_html_bounded tiles fragment
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-034
- **Status:** VERIFIED
- **Expected behaviour:** Zero tiles triggers CSB fallback evaluation
- **Actual behaviour:** CSB-shell tile body doctype-only 16 bytes; parse_html_bounded raises Malformed HTML payload root None masking zero-tiles→CSB path
- **Sanitized message:** Malformed HTML payload
- **Reproduction:** Parse doctype-only tiles fragment from CSB-shell tenant
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 034; sapsuccessfactors/EVIDENCE.md Errors original 028
- **Root cause:** Bounded parser treats doctype-only as malformed
- **Affected platforms/components:** CSB route selection/T1
- **Proposed resolution:** Doctype-only/empty fragment → zero tiles
- **Implemented resolution:** Shell detection implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Doctype-only shell → CSB fallback test pass
- **Verification results:** talenteam correctly indeterminate blocked thereafter
- **Remaining limitations:** CSB live still not measured
- **Cross-track dependencies:** Shared parsing.py
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-095 — SAP transient tiles transport failures RemoteProtocolError and ReadTimeout

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** tiles endpoint transport
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** external restriction
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-035
- **Status:** VERIFIED
- **Expected behaviour:** Tiles endpoint stable
- **Actual behaviour:** RemoteProtocolError uoguelph shape probe; ReadTimeout talenteam probe
- **Sanitized message:** RemoteProtocolError; ReadTimeout
- **Reproduction:** Shape probes on uoguelph/talenteam tiles endpoints
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 035; sapsuccessfactors/EVIDENCE.md Errors original 029
- **Root cause:** Unknown external transient
- **Affected platforms/components:** SAP listing probes
- **Proposed resolution:** Context GET retry policy absorbs
- **Implemented resolution:** Context GET retry policy absorbs the transients; connector walk succeeded on retry paths (no code change required).
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture propagation tests; live run2 pass
- **Verification results:** pass (live, Wave 3): 42 requests across 3 tenants pass/blocked as expected; transients absorbed.
- **Remaining limitations:** External transient may recur; retry budget bounds impact.
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: VERIFIED on live evidence; CLOSED after integrated-candidate run shows no recurrence beyond retry absorption.

### ERR-D-2026-096 — SAP discovery accepted uppercase host urlsplit lowercases hostname

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** discover_tenant host canonicalization
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-036
- **Status:** VERIFIED
- **Expected behaviour:** Uppercase host rejected/canonical netloc enforced
- **Actual behaviour:** Discovery accepted uppercase host because urlsplit lowercases hostname; en-route test failure
- **Sanitized message:** Uppercase host accepted
- **Reproduction:** discover_tenant with uppercase host URL
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 036; sapsuccessfactors/EVIDENCE.md Errors original 030
- **Root cause:** Reliance on urlsplit hostname lowercasing without netloc check
- **Affected platforms/components:** Tenant identity canonicalization
- **Proposed resolution:** Canonical netloc == host check
- **Implemented resolution:** netloc==host check implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Discovery accept/reject tests pass 55
- **Verification results:** verified
- **Remaining limitations:** none stated
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-097 — jobs.sap.com Cloudflare 403 challenge on /search/ blocked not circumvented

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** jobs.sap.com tenant access Cloudflare
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** external restriction
- **Evidence label:** external restriction
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-038
- **Status:** BLOCKED
- **Expected behaviour:** /search/ reachable after robots 200
- **Actual behaviour:** Robots 200; single /search/ probe → Cloudflare 403 challenge; stopped blocked not circumvented
- **Sanitized message:** Cloudflare 403
- **Reproduction:** GET https://jobs.sap.com/search/ after robots check
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 038; sapsuccessfactors/EVIDENCE.md Live verification original 032
- **Root cause:** Tenant Cloudflare bot policy for this egress
- **Affected platforms/components:** jobs.sap.com tenant verification; CSB live measurement
- **Proposed resolution:** Vendor/allowlisted egress or tenant-side bot-policy change
- **Implemented resolution:** Recorded blocked; no circumvention
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Blocked tenant correctly stopped within 42-request ledger
- **Remaining limitations:** Tenant inaccessible from this egress
- **Cross-track dependencies:** External restriction; CSB unblock dependency
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-098 — talenteam CSB-shell + CSB robots-disallowed indeterminate tenant class blocked

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** talenteam tenant route selection robots /services/
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-039
- **Status:** BLOCKED
- **Expected behaviour:** Either RMK tiles/total or CSB route yields enumeration
- **Actual behaviour:** SF markers present locale en_GB; doctype-only tiles; no stated total; CSB robots-disallowed /services/ → indeterminate parse error closes nothing
- **Sanitized message:** Indeterminate: CSB-shell + CSB disallowed
- **Reproduction:** Probe talenteam.jobs.hr.cloud.sap robots/tiles/search/CSB allowance
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 039; sapsuccessfactors/EVIDENCE.md Live original 033
- **Root cause:** Tenant class CSB-shell with robots disallowing CSB route
- **Affected platforms/components:** talenteam-class tenants completeness
- **Proposed resolution:** Robots allows CSB or onboarding verifies emptiness with evidence empty_verified
- **Implemented resolution:** Correct fail-closed indeterminate implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Robots variants tiles+CSB disallowed fail-closed; empty_verified tests pass
- **Verification results:** Live blocked correctly handled
- **Remaining limitations:** Tenant class blocked until robots/onboarding evidence
- **Cross-track dependencies:** M23/robots policy
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-099 — SAP CSB JSON live shape not measured DOCUMENTED fixture-only

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** CSB POST /services/recruiting/v1/jobs per-locale
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:ERR-D-2026-041
- **Status:** NOT_MEASURED
- **Expected behaviour:** CSB live FULL per-locale proof measured
- **Actual behaviour:** Both reachable tenants robots-disallow /services/; jobs.sap.com Cloudflare-blocked; CSB field names page size 10 documented not enforced locale gating fixture-pinned only
- **Sanitized message:** CSB live shape not measured
- **Reproduction:** Probe robots-allowed CSB tenant POST jobs per locale
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md SAP 041; sapsuccessfactors/EVIDENCE.md Verdicts/Limitations original 035
- **Root cause:** No robots-allowed CSB tenant reached
- **Affected platforms/components:** CSB listing/completeness live-verified partial
- **Proposed resolution:** Future bounded probe of robots-allowed CSB tenant
- **Implemented resolution:** CSB DOCUMENTED implementation: single-attempt POST credentials stripped, frozen totalJobs, drift re-walk once, cross-locale dup incomplete
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** CSB 2-locale FULL, cross-locale duplicate, totalJobs drift, POST single-attempt exactly 1 on 500 tests pass
- **Verification results:** Fixture-verified pass; live not measured; RMK 52/52 pass separate verdict
- **Remaining limitations:** CSB remains DOCUMENTED; completeness partial
- **Cross-track dependencies:** Robots/M23; Track B 25/min cap PLATFORM_RATE_CAP_PER_MIN=25
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-100 — Avature JSON-LD detail leg fixture-only live tenant emits no JSON-LD

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** detail JSON-LD JobPosting
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** JSON-LD detail live-verified
- **Actual behaviour:** Label/value live 3/3 pass descriptions 6222-16453 chars; JSON-LD leg fixture-only; verified tenant emits no JSON-LD
- **Sanitized message:** JSON-LD not measured live
- **Reproduction:** Fetch 3 bloomberg details inspect ld+json
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature verdicts; avature/EVIDENCE.md §11 §12
- **Root cause:** Tenant does not emit JSON-LD
- **Affected platforms/components:** Detail verdict partial
- **Proposed resolution:** Measure JSON-LD-emitting tenant at onboarding
- **Implemented resolution:** JSON-LD preferred when emitted; label/value fills gaps
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail JSON-LD mapping test pass
- **Verification results:** Partial
- **Remaining limitations:** JSON-LD live unproven
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-101 — Avature confirm-phase two-enumeration leg b not measured live

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** completeness oracle leg b digest confirm
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** No-total tenant proves FULL via two identical enumerations digest (n,xor,ssum)
- **Actual behaviour:** Verified tenant prints total 299 so leg a live pass; leg b confirm enumeration live not measured
- **Sanitized message:** Confirm leg not measured
- **Reproduction:** Walk no-total Avature tenant twice compare digest
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature verdicts; avature/EVIDENCE.md §5 §11
- **Root cause:** Live tenant prints total
- **Affected platforms/components:** Completeness verdict partial for no-total tenants
- **Proposed resolution:** Measure no-total tenant
- **Implemented resolution:** Digest mismatch → distinct+1 sentinel incomplete; fixture FULL two-enumeration
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** No-total two-enumeration FULL + digest mismatch tests pass
- **Verification results:** Partial
- **Remaining limitations:** No-total live unproven
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-102 — Avature 406 deep-offset path not measured live risk >2000 offsets

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** SearchJobs deep offset 406 handling
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** 406 behaviour measured on large tenant
- **Actual behaviour:** Verified tenant 299 jobs returns no 406 within board; 406 at any offset → incomplete by design; very large tenants >2000 offsets documented risk need separately approved strategy
- **Sanitized message:** 406 deep-offset not measured
- **Reproduction:** Walk tenant with >2000 offsets / >299 jobs to deep offset
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Skipped; avature/EVIDENCE.md §5 §11 §13
- **Root cause:** Unknown large-tenant server limit
- **Affected platforms/components:** Large Avature tenants FULL completeness
- **Proposed resolution:** Separately approved strategy for deep-offset tenants; measure 406 tenant
- **Implemented resolution:** 406 → incomplete final page never terminal proof
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 406 deep-offset incomplete test pass
- **Verification results:** Fixture pass live not measured
- **Remaining limitations:** Large tenants may yield incomplete runs by design
- **Cross-track dependencies:** Large-board strategy approval
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-103 — Avature second tenant vanity multi-locale theme variance not live-measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** tenant variance coverage
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Multi-tenant live variance measured labels page size 6-20 total phrasing JSON-LD presence
- **Actual behaviour:** Only bloomberg.avature.net/careers live; no second tenant URL in discovery samples none guessed; vanity/multi-locale discovery/fixture only; theme variance pattern-covered not live-measured
- **Sanitized message:** Single tenant only
- **Reproduction:** Onboard second/vanity/multi-locale Avature tenant
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Skipped; avature/EVIDENCE.md §10 §13
- **Root cause:** No second tenant in discovery samples
- **Affected platforms/components:** Live-verified breadth
- **Proposed resolution:** Onboarding multi-tenant measurement
- **Implemented resolution:** Pattern-based extraction + fixtures
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 48 avature tests pass
- **Verification results:** Partial breadth
- **Remaining limitations:** Variance unmeasured live
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-104 — Avature employment salary posted remote usually unprinted not measured live

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** field mapping employment_type_raw salary_raw posted_at_raw
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Fields populated when tenant prints them
- **Actual behaviour:** Live tenant prints none: employment fixture pass not measured live; salary not printed live; posted none; connector carries only when labelled/JSON-LD else null
- **Sanitized message:** Fields unprinted live
- **Reproduction:** Inspect 3 live details labels {business area,location,ref #}
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/avature/EVIDENCE.md §6 §13
- **Root cause:** Tenant does not print fields
- **Affected platforms/components:** Canonical completeness
- **Proposed resolution:** Measure field-printing tenant
- **Implemented resolution:** Labelled/JSON-LD only mapping no invention
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Label/value + JSON-LD mapping tests pass
- **Verification results:** Not measured live
- **Remaining limitations:** Usually unprinted per discovery
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-105 — Avature large-board behaviour and hosted production fit not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / Avature
- **Component:** production fit walk/detail convergence
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Hosted acceptance at large scale measured
- **Actual behaviour:** 299-job walk 68-77s probe at 0.5 rps; detail convergence 1+299 fetches ~15 runs estimated at 20/run; large-board behaviour not measured; hosted/runtime not measured
- **Sanitized message:** 68-77s probe; ~15 runs estimated
- **Reproduction:** Run hosted large-board sync >299 jobs
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/EVIDENCE.md Avature production fit Skipped; avature/EVIDENCE.md §10
- **Root cause:** Probe duration not production evidence D08-08
- **Affected platforms/components:** Production fit claim
- **Proposed resolution:** Hosted acceptance measurement
- **Implemented resolution:** None yet
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Estimated only
- **Remaining limitations:** Large/hosted unmeasured
- **Cross-track dependencies:** Track B limiter 0.5 rps
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-106 — SAP large-board behaviour >10k postings MAX_PAGES MAX_JOBS not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** RMK/CSB scale bounds MAX_PAGES=400 MAX_JOBS=100000 MAX_LOCALES=20
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Large board >10k measured approaching bounds
- **Actual behaviour:** Live RMK only 52 jobs; large-board >10k and bounds approach not measured
- **Sanitized message:** >10k not measured
- **Reproduction:** Walk >10000-posting SF tenant
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/sapsuccessfactors/EVIDENCE.md Limitations; EVIDENCE.md Skipped
- **Root cause:** No large tenant probed
- **Affected platforms/components:** Scale completeness
- **Proposed resolution:** Large-tenant onboarding measurement
- **Implemented resolution:** Bounds enforced in cursor design
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture walks pass
- **Verification results:** Not measured
- **Remaining limitations:** Scale unproven
- **Cross-track dependencies:** Track B 25/min cap
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-107 — SAP RMK stated-total pattern variance yields indeterminate fail-closed

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** search page stated-total parsing Showing 1 to 20 of 52 Jobs
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** All tenant total phrasings parsed
- **Actual behaviour:** Patterns ordered most-specific values>100000 rejected; tenants stating totals in other shapes read indeterminate ConnectorParseError closes nothing until shape measured/added
- **Sanitized message:** Unknown total shape → indeterminate
- **Reproduction:** Probe tenant with different total phrasing
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/sapsuccessfactors/EVIDENCE.md Method/Limitations
- **Root cause:** Visible-text pattern variance
- **Affected platforms/components:** RMK FULL proof for variant tenants
- **Proposed resolution:** Measure and add shapes at onboarding
- **Implemented resolution:** Fail-closed indeterminate implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** No-total indeterminate + stated-total tests pass
- **Verification results:** uoguelph shape pass; variants not measured
- **Remaining limitations:** Variant tenants blocked fail-closed
- **Cross-track dependencies:** Onboarding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-108 — SAP 429 behaviour not measured beyond fixture propagation

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-B / 3 (HTML/JSON-LD) / SAP SuccessFactors
- **Component:** rate limiting PLATFORM_RATE_CAP_PER_MIN=25
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-b-sap-avature:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** 429 handling live-measured
- **Actual behaviour:** No 429 observed live 42 requests 0.5 rps; 429 behaviour not measured beyond fixture propagation; cap 25/min ~0.42 rps binds below 0.5 source default
- **Sanitized message:** No 429 observed
- **Reproduction:** Exceed 25/min platform cap on tenant
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-b-sap-avature/sapsuccessfactors/EVIDENCE.md Rate limits
- **Root cause:** Live runs stayed under cap
- **Affected platforms/components:** Limiter behaviour confidence
- **Proposed resolution:** B limiter encoding + fixture/live 429 measurement when encountered
- **Implemented resolution:** DEP_C_16 declares 25/min; context bounded GET retry; CSB POST single-attempt
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** POST single-attempt on 500 exactly 1 POST test pass
- **Verification results:** Fixture only for 429
- **Remaining limitations:** 429 live unproven
- **Cross-track dependencies:** Track B limiter encoding
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-109 — Freshteam listing container marker misread: data-portal-id vs id

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Freshteam
- **Component:** freshteam.py listing enumeration (link-set)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:ERR-D-2026-027
- **Status:** VERIFIED
- **Expected behaviour:** Listing container located via id="jobs_list" per discovery sample
- **Actual behaviour:** Live container is data-portal-id="jobs_list"; first implementation failed closed with drift error, no false data
- **Sanitized message:** Fail-closed drift error on live run (exact message not quoted in source)
- **Reproduction:** Run Freshteam connector against live tenant cashkaro listing; container lookup by id fails
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #1; Measured live facts (Freshteam)
- **Root cause:** Discovery sample grep matched attribute name inside a comment
- **Affected platforms/components:** Freshteam listing enumeration; fixtures derived from discovery sample
- **Proposed resolution:** Correct marker to data-portal-id="jobs_list" in connector and fixtures
- **Implemented resolution:** Connector + fixtures corrected
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture tests pin corrected marker (test_freshteam.py)
- **Verification results:** Live verification caught defect; corrected version live-verified: 46 postings, confirming enumeration ID-set identical
- **Remaining limitations:** None stated for this defect
- **Cross-track dependencies:** ID collision: ERR-D-2026-027 also proposed in d-c-hireology-pageup-recooty-trinet for lxml text_content defect; coordinator must renumber on merge
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-110 — RSC rsc_json_array fed trailing row content to bounded JSON parser (Extra data)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / html_engine RSC adapter; Deel consumer
- **Component:** html_engine.py rsc_json_array / decode_rsc_flight
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:ERR-D-2026-029
- **Status:** VERIFIED
- **Expected behaviour:** rsc_json_array extracts exact JSON array from RSC row and parses within bounds
- **Actual behaviour:** Initial implementation passed trailing row content to bounded parser, raising Extra data error
- **Sanitized message:** Extra data (JSON parse error)
- **Reproduction:** Parse Deel RSC flight row 1d jobPostings array with initial rsc_json_array
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #3; ENGINE_DESIGN.md Embedded payloads
- **Root cause:** No exact slice location before bounded parse; trailing row bytes included
- **Affected platforms/components:** RSC embedded-payload enumeration (Deel; any future RSC platform)
- **Proposed resolution:** Use raw_decode to locate exact array slice, then re-parse slice with parse_json_bounded so caps still enforced
- **Implemented resolution:** raw_decode slice + bounded re-parse implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Regression pinned in engine tests
- **Verification results:** Deel live: 85 postings parsed, 85==85 sitemap reconciliation twice, stable ID-set hash 992eaf65
- **Remaining limitations:** None stated
- **Cross-track dependencies:** ID collision: ERR-D-2026-029 also proposed in hireology pack for PageUp markup drift
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-111 — Deel compensation period key present (periodSlug) contrary to discovery sample

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Deel
- **Component:** deel.py compensation handling; discovery spec
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** Discovery sample: compensation has no period key
- **Actual behaviour:** Live currentCompensation carries periodSlug (annually/monthly); compensation null on 6/85 postings
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Inspect live Deel RSC jobPostings payload for tenant klarna; currentCompensation.periodSlug present
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #4; Measured live facts (Deel)
- **Root cause:** Spec-assumption error from 4 KB truncated discovery samples
- **Affected platforms/components:** Deel salary/compensation mapping assumptions
- **Proposed resolution:** Verbatim salary passthrough (never parse into money without period handling)
- **Implemented resolution:** Handled by verbatim salary passthrough; ld_salary_raw verbatim per ENGINE_DESIGN
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Live-verified Deel run 85==85 FULL proof twice
- **Remaining limitations:** External drift vs discovery; period semantics preserved verbatim, not normalized
- **Cross-track dependencies:** ID collision: ERR-D-2026-030 also proposed in hireology pack for Recooty rebrand
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-112 — Freshteam JSON-LD PostalAddress swaps city/state (external data defect)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Freshteam
- **Component:** freshteam.py detail JSON-LD location mapping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:ERR-D-2026-031
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** addressLocality=city, addressRegion=state
- **Actual behaviour:** addressRegion="Gurugram" (city), addressLocality="Haryana" (state): fields swapped upstream
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Fetch Freshteam detail for tenant cashkaro; inspect JSON-LD PostalAddress
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Errors encountered #5; Verdicts Freshteam Location mapping; Measured live facts
- **Root cause:** Upstream Freshteam JSON-LD generation swaps city/state (external defect)
- **Affected platforms/components:** Freshteam detail location fields; any consumer trusting LD address parts
- **Proposed resolution:** Listing-card location wins; keep LD parts verbatim in raw for audit; platform connectors own swap policy (ENGINE_DESIGN ld_location_parts verbatim)
- **Implemented resolution:** Mitigation implemented as proposed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture tests in test_freshteam.py (61-test suite passed)
- **Verification results:** Live: 3/3 details identity-verified; location mapping verdict pass with mitigation
- **Remaining limitations:** Upstream swap persists; mitigation depends on listing-card location availability
- **Cross-track dependencies:** ID collision: ERR-D-2026-031 also proposed in hireology pack for TriNet board emptied
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-113 — Deel FULL proof verified on one tenant class only (klarna); second tenant class not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Deel
- **Component:** deel.py completeness (sitemap reconciliation, proof-gated per run)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** FULL claim generalizes across tenant classes
- **Actual behaviour:** FULL proof 85==85 on klarna only (capture + two runs); per-tenant-class proof beyond klarna not measured
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Run Deel connector against a second tenant class; not yet done
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Open items; Deel verdicts
- **Root cause:** M10 scope used 2 tenants total (1 live board + 1 unknown-tenant case)
- **Affected platforms/components:** Deel FULL completeness claim scope
- **Proposed resolution:** Measure second tenant class; failing tenant fails closed rather than over-claiming (proof-gated per run)
- **Implemented resolution:** Proof-gated design: FULL only on per-run set equality
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Proof-failure contract tests per ENGINE_DESIGN reuse checklist
- **Verification results:** klarna FULL verified twice, stable hash
- **Remaining limitations:** Tenant-class variance unverified
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-114 — Deel workArrangementEnum REMOTE value not observed; unmapped values fail closed

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Deel
- **Component:** deel.py work-arrangement mapping
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** All enum values incl. REMOTE mapped from live evidence
- **Actual behaviour:** ON_SITE/HYBRID/absent observed; REMOTE not observed in 85 postings; unmapped values fail closed by design
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Inspect workArrangementEnum across klarna payload; REMOTE absent
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Measured live facts (Deel)
- **Root cause:** Sample tenant had no REMOTE postings
- **Affected platforms/components:** Deel remote/work-arrangement field for tenants with REMOTE postings (would fail closed, not mis-map)
- **Proposed resolution:** Observe REMOTE on a tenant that has it before mapping; keep fail-closed for unmapped
- **Implemented resolution:** Fail-closed on unmapped values
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** partial (2026-12-10): REMOTE mapping fixture-verified (test_remote_work_arrangement_mapping_fixture_verified, test_deel.py 22 passed); live observation of the REMOTE value still not measured.
- **Remaining limitations:** REMOTE mapping unverified; fail-closed may reject otherwise valid postings on REMOTE-heavy tenants
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-115 — Deel detail JSON-LD datePosted differs from payload createdAt (authoritative date unresolved)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Deel
- **Component:** deel.py posted-date source selection
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Single consistent posted date across listing payload and detail JSON-LD
- **Actual behaviour:** Detail JSON-LD datePosted differs from RSC payload createdAt (measured pair)
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Compare datePosted on Deel detail page vs createdAt in listing RSC payload for same posting
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Measured live facts (Deel)
- **Root cause:** Upstream emits two different timestamps; source does not state which is authoritative
- **Affected platforms/components:** Deel posted-date field correctness
- **Proposed resolution:** Determine authoritative source and document choice; not stated in source
- **Implemented resolution:** Authoritative source determined from captured payloads: detail JSON-LD datePosted equals jobPostingPublications[].currentState.createdAt (publication timestamp); entry createdAt is earlier record creation. Listing now maps posted_at_raw from the publication timestamp (_published_at; None when no publication state — record creation is never relabelled as posted), so listing and detail agree.
- **Fixing commit:** af4694b
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** pass (local, 2026-12-10): test_deel.py 22 passed; listing posted_at == 2026-10-13T15:44:33.777Z == detail datePosted (fixture-proven identity).
- **Remaining limitations:** Single-tenant-class live evidence (ERR-D-2026-113); publication-state shape on other tenants not measured live.
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after integrated-candidate regression pass.

### ERR-D-2026-116 — Freshteam has no completeness oracle: WINDOWED/PARTIAL by design, absence never closes jobs

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Freshteam
- **Component:** freshteam.py completeness (link-set + confirming enumeration)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:no-ID
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Oracle-backed FULL completeness if platform provided one
- **Actual behaviour:** No upstream oracle exists; confirming second enumeration ID-set identical (46) but completeness capped WINDOWED/PARTIAL
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Enumerate Freshteam board twice; no count/sitemap oracle to reconcile against
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Freshteam verdicts; ENGINE_DESIGN.md Confirming enumeration
- **Root cause:** Platform exposes no count/sitemap oracle on this route
- **Affected platforms/components:** Freshteam closure safety: incomplete windows never authorize closures
- **Proposed resolution:** Accept WINDOWED ceiling; confirming enumeration required before returning
- **Implemented resolution:** Confirming-enumeration hook used; WINDOWED declared
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Engine tests for confirming enumeration/proof failure
- **Verification results:** Live: 46 postings, second enumeration identical
- **Remaining limitations:** Permanent ceiling unless upstream adds oracle
- **Cross-track dependencies:** Same no-oracle WINDOWED pattern: CareerPlug, PageUp, TriNet in other packs
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-117 — Freshteam listing-time title sourced from slug attribute until detail enrichment

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Freshteam
- **Component:** freshteam.py listing title field
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-engine-deel-freshteam:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Listing title equals detail title at listing time
- **Actual behaviour:** Listing title comes from slug attribute until detail enrichment replaces it
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Compare Freshteam listing title vs detail JSON-LD title pre-enrichment
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-engine-deel-freshteam/EVIDENCE.md Open items for coordinator
- **Root cause:** Listing anchors carry slug-derived title only
- **Affected platforms/components:** Freshteam listing-stage title fidelity before enrichment
- **Proposed resolution:** Documented in connector; enrichment corrects title (per source)
- **Implemented resolution:** Documented; detail enrichment path live-verified 3/3
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** tests/connectors/test_freshteam.py::test_listing_title_is_slug_form_until_detail_enrichment (listing title == slug-form data-portal-title 'assistantmanager-finance'; detail JSON-LD title 'Assistant Manager - Finance' replaces it)
- **Verification results:** Detail titles verified live 3/3 Regression pin added 2026-12-10 (JI-PROMPT-2026-12-10-02): freshteam suite passes with the new pin (51 passed batch); detail titles previously verified live 3/3. Status TRIAGED -> VERIFIED (locally).
- **Remaining limitations:** Pre-enrichment titles slug-derived; consumers must not treat as authoritative
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: Step 6 integrated verification; pre-enrichment slug titles remain non-authoritative by design (documented)

### ERR-D-2026-118 — CareerPlug unknown-tenant 302 mimicked empty board (T1 false-empty trap)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / CareerPlug
- **Component:** careerplug.py listing fetch/status handling
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Unknown tenant rejected as invalid tenant, never read as empty board
- **Actual behaviour:** Listing 3xx (302 live-measured) was parsed as an empty board
- **Sanitized message:** 302 on listing for unknown tenant parsed as empty listing (no error raised, pre-fix)
- **Reproduction:** Fetch listing for wrong CareerPlug tenant; observe 302 and empty-board parse pre-fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #2; careerplug.md Traps T1
- **Root cause:** Non-200 listing status not treated as invalid tenant; redirect body parsed as board
- **Affected platforms/components:** CareerPlug tenant validation; closure safety (false-empty could close all jobs)
- **Proposed resolution:** Non-200 listing -> ConnectorParseError (invalid tenant)
- **Implemented resolution:** Implemented as proposed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_listing_redirect_is_invalid_tenant_not_empty
- **Verification results:** Live wrong-tenant correctly rejected (302 -> invalid tenant); 49 tests passed
- **Remaining limitations:** None stated
- **Cross-track dependencies:** T1 invalid-tenant-never-empty rule is cross-platform (Deel/Freshteam/FirstStage/Hireology/Recooty/TriNet all carry equivalents)
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-119 — CareerPlug detail pages frequently lack JobPosting JSON-LD (2/3 fastsigns sample)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / CareerPlug
- **Component:** careerplug.py detail extraction
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Detail pages carry JobPosting JSON-LD as primary structured source
- **Actual behaviour:** 2/3 sampled fastsigns details had no JobPosting JSON-LD; JSON-LD-only extraction would fail those postings
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Fetch fastsigns details 984528/990042; no JobPosting JSON-LD present
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #3; careerplug.md Traps + Live ledger
- **Root cause:** Upstream detail template omits JSON-LD on some postings (tenant/posting-dependent)
- **Affected platforms/components:** CareerPlug detail field extraction (title/description/location/employment/company)
- **Proposed resolution:** DOM fallback: h1 title (strip Future Opening:), .job-description-container description, .job-location; employment/company INFERRED with provenance in raw; posted/salary null on fallback
- **Implemented resolution:** DOM fallback implemented; JSON-LD primary with identity check when present
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture DOM-fallback detail tests (49-test suite)
- **Verification results:** Live re-run 6/6 details pass (fastsigns 2 via DOM fallback 1961/2540 chars, 1 via JSON-LD; surface-experts 3/3 JSON-LD)
- **Remaining limitations:** Fallback path yields INFERRED employment/company and null posted/salary; salary absent on all sampled details (honestly null)
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-120 — FirstStage chip scan exact-text match missed live markup (employment/remote chips not found)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / FirstStage
- **Component:** firststage.py chip extraction (employment/remote)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Chips extracted from visible chip text on detail pages
- **Actual behaviour:** Exact element.text match found no chips on live markup
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Run initial chip scan against live FirstStage detail; zero chips extracted
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #4 (first phase); firststage.md Traps
- **Root cause:** Chip text not equal to single element.text node in live markup (split/nested text)
- **Affected platforms/components:** FirstStage employment_type/remote fields (would be null despite visible chips)
- **Proposed resolution:** Scan short itertext strings instead of exact element.text
- **Implemented resolution:** itertext scan implemented (with non-element skip, see next entry)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture regression in test_firststage.py
- **Verification results:** Live: chips extract Full-time/Contractor + onsite/hybrid (INFERRED provenance)
- **Remaining limitations:** Chip-derived fields remain INFERRED provenance, null if absent
- **Cross-track dependencies:** None recorded
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-121 — FirstStage itertext chip scan crashed on HtmlComment nodes

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / FirstStage
- **Component:** firststage.py chip scan over bounded-parse tree
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Chip scan traverses all tree nodes safely
- **Actual behaviour:** itertext scan raised ValueError on HtmlComment nodes present in live pages
- **Sanitized message:** ValueError: Input object is not an XML element: HtmlComment
- **Reproduction:** Run itertext chip scan on live FirstStage detail containing HTML comments
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #4 (second phase); firststage.md Traps
- **Root cause:** Scan assumed every node is an XML element; comment/PI nodes are not
- **Affected platforms/components:** FirstStage detail extraction (crash, not just missing fields)
- **Proposed resolution:** Skip non-element nodes (comment/PI) during itertext scan
- **Implemented resolution:** Skip implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture now carries a comment node; regression pinned
- **Verification results:** Live 4/4 details pass; 49 offline tests passed
- **Remaining limitations:** None stated
- **Cross-track dependencies:** Same bounded-parse tree API-assumption class as text_content entries (ERR-D-2026-028 engine pack / ERR-D-2026-027 hireology pack)
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-122 — GoHire second-tenant host pattern unverified (INFERRED); FULL claim partial

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / GoHire
- **Component:** gohire.py tenant/host discovery and sitemap FULL proof
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Tenant-host pattern verified on at least two tenants before unqualified FULL claim
- **Actual behaviour:** Only careers.gohire.io verified live (sitemap 2 == listing 2); host pattern beyond it INFERRED; no second tenant sourced
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Source and live-verify a second GoHire tenant host; not yet done
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Errors found #6 + Verdicts; gohire.md Traps + Completeness proof
- **Root cause:** No second tenant available/sourced within M10 run
- **Affected platforms/components:** GoHire FULL completeness claim scope; multi-tenant host behaviour
- **Proposed resolution:** Verify second tenant before unqualified FULL claim (D2 amendment: FULL partial until then)
- **Implemented resolution:** FULL labelled partial; sitemap set accounting implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture tests for sitemap/listing/detail/getJobId shapes
- **Verification results:** Single-tenant live pass: listing 2==2, details 2/2 via JSON-LD
- **Remaining limitations:** Multi-tenant host behaviour not measured
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-123 — html_engine absent at implementation time: JSON-LD/salary/location helpers duplicated per module

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / CareerPlug, FirstStage, GoHire; Hireology, PageUp, Recooty, TriNet
- **Component:** careerplug.py/firststage.py/gohire.py shared-helper duplication (~40 lines each)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID; d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** TRIAGED
- **Expected behaviour:** Shared html_engine helpers reused; single implementation of JSON-LD/salary/location logic | Shared html_engine reuse per D4 design once available/reviewed
- **Actual behaviour:** html_engine.py did not exist at implementation time; each module self-contained on parsing.py helpers with ~40 lines duplicated helpers; no second engine forked | html_engine.py does not exist in worktree at implementation; connectors self-contained on parsing.py bounded parsers
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Inspect three modules for duplicated helper implementations | Check worktree for html_engine.py; absent
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Design summary (last bullet); Not checked/skipped; integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Files delivered note
- **Root cause:** Parallel D-C workstreams: engine landed concurrently in sibling pack, not available to this team at implementation time | Parallel workstreams: engine delivered in sibling pack concurrently, coordinator review pending
- **Affected platforms/components:** Maintainability; drift risk across three copies; future engine integration | Future maintenance/duplication across four connectors; engine migration effort
- **Proposed resolution:** Engine-integration need reported to coordinator; migrate to html_engine after coordinator review | Migrate to html_engine after coordinator review if directed
- **Implemented resolution:** html_engine.py now exists (Wave 3 D-C) with A22-bounded helpers; the 7 listed connectors still carry self-contained JSON-LD/salary/location helpers from before its existence. Supersedes "engine absent".
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 49 tests passed on self-contained modules; 51 tests passed; boundary/contract selection 66 passed, 10 skipped (pre-existing PG skips)
- **Verification results:** Checked engine absence 2026-12-09; offline suite green; Live passes per platform on self-contained code
- **Remaining limitations:** Migration to html_engine helpers pending coordinator/D-O4 decision; duplication/drift risk until then. Behaviour live-verified per platform on self-contained code.
- **Cross-track dependencies:** Engine pack delivers html_engine.py (coordinator review pending); hireology pack has same self-contained pattern. Cross-team integration item; Same pattern as careerplug pack html_engine-absent entry; engine pack owns html_engine.py
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-124 — Step 6 integration and PG16/PG17 linkage runs not checked for the three connectors

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / CareerPlug, FirstStage, GoHire
- **Component:** Integration test linkage (PostgreSQL 16/17)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** PG16/PG17 linkage runs pass at integration
- **Actual behaviour:** PG16/PG17 linkage runs skipped as Step 6 scope; integrated NO, activated NO
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** See Evidence location (measurement procedure recorded there)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Not checked/skipped; Verdicts Integration column
- **Root cause:** Step 6 gate not yet reached
- **Affected platforms/components:** Integration verdict for all three platforms
- **Proposed resolution:** Run PG16/PG17 linkage at Step 6
- **Implemented resolution:** None yet
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Offline MockTransport suite only (49 passed)
- **Remaining limitations:** DB linkage behaviour unverified
- **Cross-track dependencies:** Step 6 queue cross-track (A->B->E ordering per program context)
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-125 — CareerPlug large-board hosted fit not measured under 30 s ceiling

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / CareerPlug
- **Component:** careerplug.py page-walk + detail fan-out (detail-required, 20/run budget)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Hosted 30 s ceiling compliance measured for large boards
- **Actual behaviour:** 596-posting board walked in ~20 page fetches + confirmation; detail 1-2 fetches/posting (redirect hop); hosted 30 s ceiling not measured
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Run CareerPlug connector under hosted 30 s budget against 596-posting board; not yet done
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Production fit + Not checked/skipped; careerplug.md Production fit
- **Root cause:** Probe environment is not hosted environment
- **Affected platforms/components:** CareerPlug activation readiness for large boards; detail fan-out convergence across runs
- **Proposed resolution:** Measure hosted-fit timing at Step 6/activation; 20/run detail budget applies
- **Implemented resolution:** Detail-required class declared; per-fetch 20/run accounting
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Probe-duration walk completed live; hosted timing explicitly not claimed
- **Remaining limitations:** Large-board hosted timing unknown
- **Cross-track dependencies:** Same hosted-ceiling pattern measured as exceeded for Hireology 500-board in hireology pack (102 s listing)
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-126 — FirstStage large-board behaviour not measured (observed boards <=4 postings)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / FirstStage
- **Component:** firststage.py count-oracle walk (MAX_PAGES 50 probe)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Count-oracle + pagination probe verified at larger board sizes
- **Actual behaviour:** Live boards: solveai 4==4, firststage 1==1; large-board behaviour not measured
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Run against a large FirstStage board; none sourced
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/firststage.md Production fit; EVIDENCE.md Live verification
- **Root cause:** Only small tenants available within M10 scope
- **Affected platforms/components:** FirstStage FULL claim at scale; pagination probe path (?page=2..50) live-unexercised
- **Proposed resolution:** Measure large board when sourced; mismatch path raises (closes nothing) meanwhile
- **Implemented resolution:** Mismatch -> page probe -> raise; missing count -> parse error
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture listing_mismatch covers missing-count path
- **Verification results:** Count oracle live-verified at small scale; fixture-verified mismatch handling
- **Remaining limitations:** Scale behaviour and probe path live-unverified
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-127 — GoHire POST-form fallback walk not implemented (by design)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / GoHire
- **Component:** gohire.py enumeration fallback
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** DEFERRED
- **Expected behaviour:** Fallback enumeration if sitemap route unavailable (if design required it)
- **Actual behaviour:** POST-form fallback walk not implemented; sitemap.txt is sole enumeration authority
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** See Evidence location (measurement procedure recorded there)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/EVIDENCE.md Design summary + Not checked/skipped; gohire.md Traps
- **Root cause:** Deliberate design exclusion recorded in source
- **Affected platforms/components:** GoHire resilience if sitemap route changes/disappears
- **Proposed resolution:** Implement only if sitemap route proves insufficient; currently deferred by design
- **Implemented resolution:** None yet
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Sitemap route live-verified 2==2
- **Remaining limitations:** Single enumeration route dependency
- **Cross-track dependencies:** POST routes engage D08-03 single-attempt rule if ever implemented
- **Closure justification:** Not closed: deferred by recorded decision; revisit trigger stated.

### ERR-D-2026-128 — GoHire POST api.gohire.io/getJobId supplement fixture-verified only (live took JSON-LD path)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / GoHire
- **Component:** gohire.py detail supplement (single-attempt POST, post_read_only default False)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** POST supplement live-verified for JSON-LD-absent details
- **Actual behaviour:** Live details 2/2 took JSON-LD path; POST path never exercised live; daysAgo never used as posted date
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Fetch a GoHire detail without JSON-LD to trigger getJobId POST; none in live sample
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/gohire.md Traps; EVIDENCE.md Design summary
- **Root cause:** Live sample details all carried JSON-LD
- **Affected platforms/components:** GoHire detail completeness for JSON-LD-absent postings
- **Proposed resolution:** Live-verify POST path when a JSON-LD-absent posting is sourced; single-attempt rule D08-03
- **Implemented resolution:** POST supplement implemented, fixture-verified
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Fixture getJobId tests in test_gohire.py
- **Verification results:** Fixture-verified; live JSON-LD path 2/2 pass
- **Remaining limitations:** POST live behaviour (incl. response shape drift) unverified
- **Cross-track dependencies:** D08-03 POST single-attempt cross-platform rule
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-129 — CareerPlug WINDOWED by design: no count oracle, never closure-eligible

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / CareerPlug
- **Component:** careerplug.py completeness (?page=N walk + page-1 confirmation, MAX_PAGES 200)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-careerplug-firststage-gohire:no-ID
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Oracle-backed FULL if platform exposed one
- **Actual behaviour:** No count oracle exists; walk to zero-new-ids + page-1 confirmation yields WINDOWED (PARTIAL-capped); mismatch -> ConnectorParseError closes nothing
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Walk fastsigns board: 596 distinct == 596 total_expected observed set, no independent oracle
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-careerplug-firststage-gohire/careerplug.md Completeness proof shape; EVIDENCE.md Design summary
- **Root cause:** Platform exposes no count/sitemap oracle on HTML route
- **Affected platforms/components:** CareerPlug closure safety (never closure-eligible)
- **Proposed resolution:** Accept WINDOWED ceiling; confirmation re-fetch guards mid-walk drift
- **Implemented resolution:** Walk + confirmation implemented; WINDOWED declared
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Walk proof + drift tests in test_careerplug.py
- **Verification results:** Live: fastsigns 596==596, surface-experts 255==255 distinct==total observed
- **Remaining limitations:** Permanent WINDOWED ceiling on this route
- **Cross-track dependencies:** Same no-oracle pattern: Freshteam, PageUp, TriNet
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-130 — Hireology out-of-range page returns 404 not empty 200: walk termination defect

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Hireology
- **Component:** hireology.py page-walk termination (?page=N)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:ERR-D-2026-028
- **Status:** VERIFIED
- **Expected behaviour:** Out-of-range page returns empty 200 terminating walk
- **Actual behaviour:** GET ?page=51 returned 404; walk failed instead of terminating
- **Sanitized message:** HTTP 404 at ?page=51
- **Reproduction:** Walk atchealthcareservices-parentaccount board beyond last page (?page=51)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-028 + Run history Run 1/3; hireology.md Completeness proof
- **Root cause:** Platform returns 404 for out-of-range pages; walk treated 404 as fatal
- **Affected platforms/components:** Hireology listing enumeration for boards where walk probes past end
- **Proposed resolution:** 404 on page>1 with cards collected terminates walk; sitemap identity-set equality remains FULL arbiter; page-1 404 propagates as error (T1)
- **Implemented resolution:** Implemented as proposed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Walk proof + T1 tests in test_hireology.py (8 tests)
- **Verification results:** Live Run 3: 500 postings = sitemap 500 FULL; details 3/3
- **Remaining limitations:** Termination relies on sitemap arbiter; page-1 zero cards with non-empty sitemap is parse error (never validated empty)
- **Cross-track dependencies:** ID collision: ERR-D-2026-028 in engine pack is text_content defect
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-131 — PageUp detail markup drift: title in h2/title, description in #job-content (H1 assumption wrong)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / PageUp
- **Component:** pageup.py detail extraction
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:ERR-D-2026-029
- **Status:** VERIFIED
- **Expected behaviour:** Detail title in H1 (discovery-era assumption)
- **Actual behaviour:** No H1 title on live details; title in matching h2 and title tag (Job Details - {title}); description in #job-content; job number in .job-externalJobNo
- **Sanitized message:** Detail FAIL x3: no H1 title (Run 1)
- **Reproduction:** Fetch PageUp detail for tenant 1220/cw/en; H1 selector finds no title
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-029 + Run history; pageup.md Protocol
- **Root cause:** Discovery-era H1 assumption did not match live detail template
- **Affected platforms/components:** PageUp detail title/description/job-number extraction
- **Proposed resolution:** Title from matching h2/title; description #job-content; job number .job-externalJobNo; Work type/Advertised by regex
- **Implemented resolution:** Selectors corrected as proposed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail extraction tests in test_pageup.py (7 tests)
- **Verification results:** Live details 3/3 ok (description lengths 4742/2944/6216); listing 19 WINDOWED
- **Remaining limitations:** remote_raw/salary_raw null (not structured on this route); locale variants beyond cw/en fixture-only
- **Cross-track dependencies:** ID collision: ERR-D-2026-029 in engine pack is RSC Extra data defect
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-132 — Recooty platform rebrand: jobs.recooty.com redirects to careerspage.io; sitemap moved with ?src= suffixes

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Recooty
- **Component:** recooty.py host/discovery/sitemap oracle
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** jobs.recooty.com/{slug} serves board and sitemap as at discovery
- **Actual behaviour:** jobs.recooty.com/{slug} redirects to careerspage.io/{slug}; sitemap at careerspage.io/sitemap.xml with ?src= suffixes on locs; initial tenant validation failed on host rebrand redirect
- **Sanitized message:** Tenant validation failure on rebrand redirect (Run 1)
- **Reproduction:** GET jobs.recooty.com/leapswitch-networks-pvt-ltd; observe redirect to careerspage.io
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-030 + Run history; recooty.md Protocol
- **Root cause:** Upstream platform rebrand between discovery (2026-12-07) and verification (2026-12-09)
- **Affected platforms/components:** Recooty discovery, canonical host, sitemap identity (path is identity, ?src= ignored)
- **Proposed resolution:** Address canonical careerspage.io directly; discovery accepts both hosts; sitemap path-based identity
- **Implemented resolution:** Implemented as proposed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Discovery accept/reject tests in test_recooty.py (7 tests)
- **Verification results:** Live: 10 postings = sitemap 10 FULL
- **Remaining limitations:** Legacy host behaviour depends on upstream redirect persisting
- **Cross-track dependencies:** ID collision: ERR-D-2026-030 in engine pack is Deel periodSlug entry. This entry split from bundled 030: see duplicate-anchor and h3 entries sharing this ID
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-133 — Recooty duplicate generic Job Details button anchors per job (title integrity risk)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Recooty
- **Component:** recooty.py listing anchor parsing (/{tenant}/{job-slug}-{code})
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** One title anchor per job code
- **Actual behaviour:** Each job linked twice: title anchor + generic Job Details button anchor; naive parsing would take generic text as title or double-count
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Parse Recooty listing anchors; two anchors share one code, one with generic text
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-030 (duplicate button anchors); recooty.md Protocol + Traps T2
- **Root cause:** Listing template emits duplicate anchors per job
- **Affected platforms/components:** Recooty listing titles and code-set accounting
- **Proposed resolution:** Collapse by code; generic button texts never become titles; two distinct non-generic titles for one code fail closed
- **Implemented resolution:** Generic-anchor filtering + conflict fail-closed implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** T2 duplicate-anchor tests in test_recooty.py
- **Verification results:** Live FULL: listing code-set = sitemap code-set 10=10 with two passes agreeing
- **Remaining limitations:** Generic-text list must track upstream button wording changes
- **Cross-track dependencies:** Bundled under ERR-D-2026-030 in source; split here as distinct defect
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-134 — Recooty detail title in h3 and body in .job-details-content (H1 assumption wrong)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Recooty
- **Component:** recooty.py detail extraction
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** Detail title in H1 per initial fixture assumption
- **Actual behaviour:** Live detail title in h3, body in .job-details-content; details failed x3 in Run 3
- **Sanitized message:** Detail FAIL x3: title in h3 not h1 (Run 3)
- **Reproduction:** Fetch Recooty detail; H1 selector finds no title
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-030 + Run history Runs 3-5; recooty.md Protocol
- **Root cause:** Initial detail fixture INFERRED (discovery detail fetches timed out) with wrong heading assumption
- **Affected platforms/components:** Recooty detail title/description extraction; Published/employment regexes; [REMOTE] marker handling
- **Proposed resolution:** h3 title + .job-details-content body selectors
- **Implemented resolution:** Selectors corrected
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail tests in test_recooty.py; fixture now matches measured live shape
- **Verification results:** Live details 3/3 ok (2099/1842/1419 chars), 10=sitemap 10
- **Remaining limitations:** Salary null on HTML route; API-key JSON endpoints never used
- **Cross-track dependencies:** Bundled under ERR-D-2026-030 in source; split here. Same H1-assumption class as PageUp ERR-D-2026-029
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-135 — TriNet initial selectors missed live detail/listing shape (.job-name/.job-descr required)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / TriNet
- **Component:** trinet.py listing/detail selectors
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Initial selectors extract TriNet jobs/details
- **Actual behaviour:** Run 1 returned 0 postings with root cause unknown; fix adopted .job-name title and .job-descr body selectors; later probe confirmed board genuinely empty and detail-shape probe ok (6592 chars)
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Run initial TriNet connector against app.trinethire.com board/detail; selectors miss
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Run history Runs 1-2 + Run 4-5 probe; trinet.md Protocol
- **Root cause:** Selector assumptions did not match live TriNet markup (distinct from later board-emptying external change)
- **Affected platforms/components:** TriNet listing/detail extraction
- **Proposed resolution:** .job-name/.job-descr selectors; prose-only location/salary/type never promoted to structured fields
- **Implemented resolution:** Selectors corrected
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Detail extraction tests in test_trinet.py (7 tests)
- **Verification results:** Detail-shape probe on job 94923 ok (6592 chars, structured fields correctly null); listing validated empty
- **Remaining limitations:** Listing-to-detail flow on non-empty board fixture-verified only (see separate entry)
- **Cross-track dependencies:** Not numbered in source error list; distinct from ERR-D-2026-031 board-state change
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-136 — TriNet sampled board emptied between discovery and verification (external board-state change)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / TriNet
- **Component:** trinet.py listing validation (tenant 17298-hot-bread-kitchen-ltd)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:ERR-D-2026-031
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Board state at verification matches discovery (2026-12-07, jobs present)
- **Actual behaviour:** By 2026-12-09 board genuinely empty: No open text, branded title, 0 job links; discovery detail URL 94923 still resolves though delisted
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Fetch TriNet board 17298-hot-bread-kitchen-ltd jobs page; observe No open text and 0 job links
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Error list ERR-D-2026-031 + Run 4-5; trinet.md Verdicts
- **Root cause:** Employer emptied board upstream between discovery and verification; connector behaviour correct
- **Affected platforms/components:** TriNet live listing verification strength (empty-board + detail-shape only)
- **Proposed resolution:** Accept validated empty board; recommend second-tenant listing check at integration if non-empty TriNet tenant sourced
- **Implemented resolution:** Validated-empty handling (branding/canonical validation, T1) behaved correctly; no code fix needed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Validated empty board + T1 tests in test_trinet.py
- **Verification results:** Listing PASS as validated empty; detail PASS as shape probe (labelled, not listing-derived)
- **Remaining limitations:** Non-empty TriNet listing-to-detail flow live-unverified
- **Cross-track dependencies:** ID collision: ERR-D-2026-031 in engine pack is Freshteam city/state swap
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-137 — One live tenant per platform: multi-tenant shape variance fixture-verified only

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Hireology, PageUp, Recooty, TriNet
- **Component:** Tenant-shape generalization (Hireology child-org boards, PageUp locale variants, Recooty/TriNet tenant variance)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Live verification across tenant classes (M10 allows <=3 tenants)
- **Actual behaviour:** 1 live tenant per platform measured; Hireology child-org-only boards and PageUp locales beyond cw/en fixture-verified only
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Live-verify additional tenant classes; not yet done
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Limitations; hireology.md + pageup.md Production fit/limits
- **Root cause:** M10 run scope used single tenant per platform
- **Affected platforms/components:** FULL/WINDOWED claim generalization (Hireology FULL 500=500 on parent board; PageUp WINDOWED 19)
- **Proposed resolution:** Live-verify further tenant classes at integration
- **Implemented resolution:** Fixture coverage for discovery accept/reject, walk proofs, T1 traps per platform
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Discovery parametrized cases in 51-test suite
- **Verification results:** Single-tenant live PASS per platform
- **Remaining limitations:** Tenant-class variance live-unverified
- **Cross-track dependencies:** None recorded
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-138 — TriNet listing-to-detail flow on non-empty board fixture-verified only (live detail is delisted-posting shape probe)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / TriNet
- **Component:** trinet.py end-to-end listing->detail flow
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** verification gap
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** NOT_MEASURED
- **Expected behaviour:** Live listing-derived detail fetch verified
- **Actual behaviour:** Live detail verified only as shape probe against delisted posting 94923 (6592 chars), not listing-derived; flow on non-empty board fixture-verified only
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Source non-empty TriNet tenant and run listing->detail flow live; not yet done
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Limitations + Verdicts; trinet.md Verdicts
- **Root cause:** Sampled board emptied (ERR-D-2026-031); no non-empty tenant sourced
- **Affected platforms/components:** TriNet live-verified label strength (six-state live-verified yes with labelled caveat)
- **Proposed resolution:** Second-tenant live listing check at integration if non-empty tenant sourced
- **Implemented resolution:** Fixture flow tests (7 tests) + labelled shape probe
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_trinet.py listing/detail flow fixtures
- **Verification results:** Empty-board listing PASS + shape-probe detail PASS, both labelled
- **Remaining limitations:** End-to-end live flow unverified
- **Cross-track dependencies:** Consequence of ERR-D-2026-031 external board change
- **Closure justification:** Not closed: measurement outstanding as stated.

### ERR-D-2026-139 — Recooty discovery detail fetches timed out, forcing INFERRED detail fixture at first write

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Recooty
- **Component:** Discovery probe detail fetches; test fixtures
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** VERIFIED
- **Expected behaviour:** Discovery captures real detail pages for fixture derivation
- **Actual behaviour:** Discovery detail fetches timed out; detail fixture was INFERRED at first write (wrong H1 assumption, see h3 entry)
- **Sanitized message:** Discovery detail fetch timeouts (exact error not quoted)
- **Reproduction:** Discovery-phase detail fetch against Recooty; timeout
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Limitations; recooty.md Production fit/limits
- **Root cause:** Upstream/discovery fetch timeouts (cause not diagnosed in source)
- **Affected platforms/components:** Initial Recooty detail fixture fidelity
- **Proposed resolution:** Replace INFERRED fixture with live-measured shape
- **Implemented resolution:** Fixture now matches measured live shape (h3 + .job-details-content)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_recooty.py detail tests on corrected fixture
- **Verification results:** Live details 3/3 pass on corrected selectors
- **Remaining limitations:** Discovery timeout cause undiagnosed; may recur for other platforms
- **Cross-track dependencies:** Root contributor to Recooty h3 defect under ERR-D-2026-030
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-140 — Hireology 500-posting parent board needs ~102 s listing alone, exceeding 30 s hosted run

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / Hireology
- **Component:** hireology.py page-walk at 0.5 rps (~51 listing requests) + detail enrichment
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** TRIAGED
- **Expected behaviour:** Single hosted run within 30 s budget (D08-08 production fit)
- **Actual behaviour:** ~51 listing requests at 0.5 rps approx 102 s listing alone; exceeds one 30 s hosted run; details ride 20/run enrichment budget across runs
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** Walk 500-posting parent board at 0.5 rps; time listing phase
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/hireology.md Production fit/limits; EVIDENCE.md Verdicts production-fit note
- **Root cause:** Board size x rate limit arithmetic; parent boards aggregate child orgs
- **Affected platforms/components:** Hireology hosted activation for large parent boards; multi-run convergence required
- **Proposed resolution:** Multi-run convergence under enrichment budget; incomplete windows never authorize closures
- **Implemented resolution:** FULL only on sitemap set equality; mismatch closes nothing
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Walk proof + mismatch-incomplete tests
- **Verification results:** Live FULL 500=500 achieved in probe (per-run ~57 requests); hosted timing derived, not hosted-measured D-O3 cursor continuation (ERR-D-2026-199) measured cross-instance resume convergence on synthetic workloads 2026-12-10; hosted convergence latency: not measured.
- **Remaining limitations:** Single-run hosted completion impossible at this size/rate; convergence latency unmeasured hosted
- **Cross-track dependencies:** CareerPlug large-board hosted fit similarly unmeasured in careerplug pack
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-141 — PageUp quota unpublished: conservative 0.5 rps declaration (external gap)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-C / 3 (HTML/JSON-LD) / PageUp
- **Component:** pageup.py DEP-C-16 quota_cap_basis
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** d-c-hireology-pageup-recooty-trinet:no-ID
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Published quota basis for rate declaration
- **Actual behaviour:** PageUp quota unpublished on this route; conservative 0.5 rps declared
- **Sanitized message:** No runtime error message (see Actual behaviour)
- **Reproduction:** See Evidence location (measurement procedure recorded there)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-c-hireology-pageup-recooty-trinet/EVIDENCE.md Verdicts production-fit note; pageup.md Protocol
- **Root cause:** Upstream publishes no quota for public listing route
- **Affected platforms/components:** PageUp rate-limit safety margin and large-instance pagination speed (20/page)
- **Proposed resolution:** Keep conservative 0.5 rps until quota evidence emerges
- **Implemented resolution:** 0.5 rps declared in DEP-C-16 v1
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** None yet — outstanding (see Remaining limitations)
- **Verification results:** Live run ~8 requests, no 429/challenge encountered
- **Remaining limitations:** True upstream tolerance unknown; conservative rate may be slower than necessary or still exceed unpublished limits at scale
- **Cross-track dependencies:** DEP-C-16 quota basis cross-platform (cf. Freshteam Trial 10/min conditional API cap in engine pack)
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-142 — expired jobs remain in board sitemaps (external drift)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Job Boardly; Jobiqo
- **Component:** sitemap enumeration / detail handling
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:ERR-D-2026-028 (P-2)
- **Status:** VERIFIED
- **Expected behaviour:** Enumerated jobs resolve to details; expired jobs do not falsely close runs
- **Actual behaviour:** Boardly sitemap listed a job whose detail 404'd in first live attempt; Jobiqo enumeration contained /job/anaesthetic-odp-2 (404 live); Jobiqo live 39/40 details, 1 expired 404
- **Sanitized message:** detail 404 for expired enumerated job
- **Reproduction:** Live run www.nursingtimesjobs.com: detail /job/anaesthetic-odp-2 returns 404 while enumerated
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md P-2; jobiqo_pack.md; jobboardly_pack.md
- **Root cause:** External board drift: sitemap retains expired jobs
- **Affected platforms/components:** Boardly, Jobiqo (and by design JBoard same handling); FULL completeness accounting
- **Proposed resolution:** detail 404 skips job while total_expected keeps enumerated count so run records incomplete and closes nothing
- **Implemented resolution:** Implemented in connectors (skip + incomplete encoding)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** detail-404 regression test added after live drift; included in 54 passed
- **Verification results:** offline test + live observation on Jobiqo (19/20 page 1, run incomplete by construction)
- **Remaining limitations:** External drift persists; any run with an expired enumerated job stays incomplete
- **Cross-track dependencies:** External cause; connector handling is the fix; ID collision 028 x5 teams
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-143 — JBoard empty listed shard vs valid-empty

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JBoard (jboardio)
- **Component:** jboard.py sitemap shard parsing
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:ERR-D-2026-029 (P-3)
- **Status:** VERIFIED
- **Expected behaviour:** Empty sitemap-jobs-1.xml under valid index reads as valid empty board
- **Actual behaviour:** Initially raised parse error instead of valid empty
- **Sanitized message:** parse error on empty listed shard
- **Reproduction:** Fixture: valid sitemapindex with empty sitemap-jobs-1.xml
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md P-3; jboard_pack.md Method 2
- **Root cause:** Own implementation defect in shard empty handling
- **Affected platforms/components:** JBoard valid-empty boards
- **Proposed resolution:** Treat empty listed shard under valid index as valid empty board
- **Implemented resolution:** Fixed in jboard.py
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_valid_empty_board passes
- **Verification results:** 54 passed incl. valid-empty vs wrong-engine coverage
- **Remaining limitations:** none stated
- **Cross-track dependencies:** Own defect, fixed; ID collision 029 x5
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-144 — Jobiqo per-page re-enumeration cost

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Jobiqo
- **Component:** jobiqo.py list_page (sitemap+pager re-walk per cursor page)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** production-fit risk
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:ERR-D-2026-032 (P-6)
- **Status:** FIXED
- **Expected behaviour:** Per-run enumeration cost acceptable within production convergence
- **Actual behaviour:** list_page re-walks sitemap + pager per cursor page; at crawl-delay 10 the 2-page probe took 603.1 s (~60 requests estimated); 164-job board needs ~164x10s detail spacing plus full pager walk per run
- **Sanitized message:** 603.1 s probe duration at crawl-delay 10
- **Reproduction:** Live www.nursingtimesjobs.com 2-page probe; production: 164 jobs at 10s spacing
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md P-6; jobiqo_pack.md Production fit + Limitations
- **Root cause:** No per-run enumeration cache; sitemap+pager re-walked per list_page call
- **Affected platforms/components:** Jobiqo production convergence (multi-run); shared sitemap/pager engine consumers
- **Proposed resolution:** Per-run enumeration cache in shared sitemap/pager engine (U-D13)
- **Implemented resolution:** Per-run EnumerationCache in sitemap_engine (hash-pinned cursors; enumeration fetched/parsed once per run, pages served from cache); Jobiqo migrated to hash-pinned cursors; Niceboard/SmartJobBoard/WeRecruit migrated to the shared cache seam (3f4649a, cherry-picked 8b8d906).
- **Fixing commit:** 3f4649a (cherry-picked 8b8d906 on 8ac2ea7)
- **Regression test:** tests/connectors/test_sitemap_caches.py (10 tests: cache hit/miss, hash-pin drift fails closed, per-run isolation, cursor stability)
- **Verification results:** measured probe 603.1s; production fit estimated not measured (D08-08) | Final integration (2026-12-10): cherry-picked onto 8ac2ea7; targeted cache tests pass; full connectors regression in final-integration evidence (resume-2026-12-10/final-integration).
- **Remaining limitations:** FULL-at-scale production fit not measured (synthetic/fixture scale only); multi-run convergence retained as fallback.
- **Cross-track dependencies:** Coordinator / U-D13 one sitemap engine; shared needs item 6; ID collision 032 x5
- **Closure justification:** Not closed: FIXED locally; closure = integrated verification on the Step 6 candidate (enumeration-cache behaviour under integrated admission + PG ingestion), per task directive.

### ERR-D-2026-145 — Test-only defects found and fixed during development

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Job Boardly; JBoard; Jobiqo (test code)
- **Component:** tests/connectors/test_jobboardly.py, test_jboard.py, test_jobiqo.py
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:none (test-only group, coordinator may fold into one entry or none)
- **Status:** VERIFIED
- **Expected behaviour:** Tests pass clean
- **Actual behaviour:** client-closed RuntimeError from dedented test call; per-ID detail identity mismatches in test handlers; gzip test serving wrong-ID detail; Ruff RUF001/RUF002/E501 in new files
- **Sanitized message:** RuntimeError (client closed); identity mismatches; Ruff RUF001/RUF002/E501
- **Reproduction:** Run the 3 test files pre-fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md Errors last bullet
- **Root cause:** Test-code defects during development
- **Affected platforms/components:** Test suites only
- **Proposed resolution:** Fix test code; Ruff clean
- **Implemented resolution:** All fixed
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** 54/54 pass, Ruff clean
- **Verification results:** verified offline
- **Remaining limitations:** none
- **Cross-track dependencies:** Coordinator may fold into one register entry or none
- **Closure justification:** Verified fixed (54/54 tests pass in source evidence); CLOSED at Step 6 consolidation when preserved.

### ERR-D-2026-146 — JBoard/Jobiqo FULL-at-scale, Jobiqo oracle-agreement magnitude, A24 pinning, production fit not measured

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JBoard; Jobiqo; (Boardly production fit estimated)
- **Component:** live verification harness / sandbox
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** production-fit risk
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-boardly-joiqo-jboard:none (not-measured gaps)
- **Status:** TRIAGED
- **Expected behaviour:** FULL proof at full board scale; oracle decomposition recorded; A24 pinning exercised
- **Actual behaviour:** JBoard: enumeration 153, 140/140 details, stopped at probe cap (~148 requests, 240s), FULL-at-scale not measured (M10 ceiling). Jobiqo: total_expected 164, 39/40 details, FULL-at-scale not measured; oracle agreement magnitude not separately recorded (harness limitation). A24 IP-pinning cannot run under VM fake-IP DNS (198.18.x), probes used egress proxy + hostname validation. Production fit estimated per pack not measured (D08-08). Boardly sitemap sole oracle: sitemap omitting live jobs would under-enumerate undetectably
- **Sanitized message:** not measured (M10 ceiling / harness / sandbox)
- **Reproduction:** M10 bounded live runs as in packs
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-boardly-joiqo-jboard/EVIDENCE.md Limitations; jboard_pack.md; jobiqo_pack.md; jobboardly_pack.md Limitations
- **Root cause:** M10 request ceiling, crawl-delay budget, harness not recording decomposition, sandbox fake-IP DNS
- **Affected platforms/components:** FULL-at-scale claims for JBoard/Jobiqo; A24 verdict
- **Proposed resolution:** Fixture-verified proofs stand; multi-run production convergence by design; record oracle decomposition in future harness
- **Implemented resolution:** none (honest labels)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** fixture proofs + live enumeration/detail passes stand
- **Verification results:** live-verified enumeration/detail; FULL-at-scale not measured
- **Remaining limitations:** 13 JBoard details unfetched in probe; Jobiqo stopped at detail cap
- **Cross-track dependencies:** M10 bounds; sandbox A24 limitation shared across teams
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-147 — Talenetic discovery tenant nurses.co.uk is Jobiqo-powered (discovery-spec incorrect assumption)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Talenetic (nurses.co.uk actually Jobiqo)
- **Component:** discovery spec attribution / talenetic.py engine guard
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:ERR-D-2026-027
- **Status:** VERIFIED
- **Expected behaviour:** Discovery tenant is a Talenetic board usable for live verification
- **Actual behaviour:** nurses.co.uk is Jobiqo-powered: <meta name=owner content=jobiqo>, Jobiqo+nichejobs fingerprints, no Talenetic marker; spec attribution was 6sense-inferred and wrong. No vendor-confirmed live Talenetic tenant found: BritishMedicalJobs.com domain repurposed to casino spam; procontractjobs.talenetic.com preview-gated (2026-12-07); Africa Legal different stack (Dachser/paywall, no job links in SSR); Flashlights India RemoteProtocolError x2. Vendor publishes no customer list; 6sense lists 4 customers
- **Sanitized message:** competitor fingerprint (Jobiqo meta owner) -> not-this-engine
- **Reproduction:** Live guard probe nurses.co.uk: rejected, 2 requests. Tenant hunt as listed
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-027; talenetic.md Identity and attribution
- **Root cause:** Discovery-spec incorrect assumption (6sense-inferred attribution)
- **Affected platforms/components:** Talenetic live verification impossible; route shape rests on misattributed capture + spec; listing/detail live not measured
- **Proposed resolution:** Unblock = vendor-confirmed tenant: onboard vendor-confirmed Talenetic board (vendor demo/staging access or customer board with Talenetic fingerprints), re-probe route shape under M10, flip live verdicts on measured evidence
- **Implemented resolution:** Connector implemented fixture-verified with competitor guard; disposition DOCUMENTED (attribution blocker); route evidence reusable by Jobiqo (D-C)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** competitor guard test; 60 tests passed across 3 files
- **Verification results:** guard live-rejected nurses.co.uk (2 req); listing/detail live not measured; FULL-conditional design not live-proven
- **Remaining limitations:** Contract tests will fail loud if real Talenetic board differs; cursor ids bounded 5,000
- **Cross-track dependencies:** Jobiqo (Team D-C) route reuse; shared needs item 4; ID collision 027 x5
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-148 — Artha detail route 403 to honest UA (demo) + transport-level block (medskil)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Artha
- **Component:** artha.py detail route {board}.arthajobboard.com
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:ERR-D-2026-028
- **Status:** BLOCKED
- **Expected behaviour:** Detail pages fetchable with honest UA for JSON-LD parsing
- **Actual behaviour:** Demo detail 403 to honest research UA (bot protection); medskil detail connection closed mid-body (RemoteProtocolError after 2,012 of 5,489 bytes). Enumeration live-verified: demo 307/307, medskil 206/206 (5 req each incl robots)
- **Sanitized message:** HTTP 403 (demo); RemoteProtocolError after 2012/5489 bytes (medskil)
- **Reproduction:** GET detail on demo.arthajobboard.com / medskil.arthajobboard.com with honest UA (stop on 403, never circumvent)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-028; artha.md Detail route
- **Root cause:** External restriction: bot protection / transport-level block, persistent across 2026-12-07/09
- **Affected platforms/components:** Artha detail, completeness (WINDOWED, closures+content claims forbidden), persistence also DEP-D-01-blocked
- **Proposed resolution:** Unblock procedure (artha.md): (1) Uzair/policy decision: (a) board-operator permission/allowlisted egress for honest UA or (b) operator-run browser-route capture under M10 (<=3 boards, <=150 req, 0.5 rps, robots first); (2) re-probe demo+medskil, pin real detail fixtures, verify >=99% detail success; (3) flip to FULL-conditional (shard exhaustion AND detail >=99%), re-run M10
- **Implemented resolution:** Parser implemented JSON-LD-first + HTML fallback, fixture-verified vs spec-derived fixture (only saved discovery detail sample is Cloudflare challenge page); WINDOWED ceiling; DOCUMENTED disposition
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Artha 403-blocked + shard-exhaustion tests in 60 passed
- **Verification results:** enumeration live-verified 2 tenants; detail blocked measured
- **Remaining limitations:** Detail parser spec-derived fixture only until unblock
- **Cross-track dependencies:** Uzair/policy decision; browser-route capture would need browser-capable agent; ID collision 028 x5
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-149 — JobMount discovery spec total text drift (spec drift, corrected)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JobMount
- **Component:** discovery spec vs jobmount.py enumeration oracle
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:ERR-D-2026-029
- **Status:** VERIFIED
- **Expected behaviour:** Spec oracle 'Jobs: X-Y of N' total text present on category surfaces
- **Actual behaviour:** Spec total text not present; real oracle is 'generated N results' ('Your search generated N results') + /{surface}/{n} pagination (measured: health-care-medical 175, minnesota-mn 223, sales 21)
- **Sanitized message:** spec text absent on surfaces
- **Reproduction:** Fetch category surfaces on minnesotajobs.com and compare spec text
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-029; jobmount.md Enumeration
- **Root cause:** Discovery spec drift
- **Affected platforms/components:** JobMount enumeration proof design
- **Proposed resolution:** Implement measured shape (generated-total oracle + surface pagination)
- **Implemented resolution:** Connector implements measured shape
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** surface-total mismatch -> incomplete test; FULL walk arithmetic
- **Verification results:** live FULL walk 251==251
- **Remaining limitations:** single-tenant template evidence (see gap entry)
- **Cross-track dependencies:** Discovery spec owner; ID collision 029 x5
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-150 — JobMount first finalize treated sitemap lag as mismatch (connector defect, fixed)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JobMount (same fix applied to Talenetic)
- **Component:** jobmount.py finalize / identity reconciliation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:ERR-D-2026-030
- **Status:** VERIFIED
- **Expected behaviour:** Sitemap lag (surface-only recent postings) reconciles to FULL when surface totals prove surface ids
- **Actual behaviour:** First finalize treated sitemap lag (5 surface-only ids: 11463383, 11463792-11463795) as mismatch; sitemap 246 vs surface union 251, 0 sitemap-only
- **Sanitized message:** incomplete 251 vs 246 (pre-fix finalize)
- **Reproduction:** Live walk minnesotajobs.com through connector code (86 requests, 162s at 0.5 rps)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-030; jobmount.md Enumeration
- **Root cause:** Finalize compared sets without lag-tolerant identity reconciliation both directions
- **Affected platforms/components:** JobMount FULL proof; Talenetic same pattern
- **Proposed resolution:** Finalize redesign: identity reconciliation both directions (surface totals prove surface ids; sitemap-only ids detail-resolved <=20/run, 404=stale)
- **Implemented resolution:** Implemented in JobMount + same fix applied to Talenetic
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** sitemap-lag both directions tests
- **Verification results:** VERIFIED live FULL 251==251; 3 detail samples parsed fully
- **Remaining limitations:** template variance partial (single tenant)
- **Cross-track dependencies:** Talenetic shared fix; ID collision 030 x5
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-151 — Artha numeric slug suffix is shared template id, not per-job id (data-shape finding)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Artha
- **Component:** artha.py job identity
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:ERR-D-2026-032
- **Status:** VERIFIED
- **Expected behaviour:** Numeric suffix identifies job
- **Actual behaviour:** Suffix is shared template/batch id (1831205 spans 8 jobs demo); full slug is identity; shorter trailing digits are slug content ('-2','-42','-100')
- **Sanitized message:** duplicate suffix across distinct jobs
- **Reproduction:** Enumerate demo/medskil sitemaps, group by >=6-digit suffix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md ERR-D-2026-032; artha.md Enumeration
- **Root cause:** Data-shape assumption risk: suffix looks like per-job id but is template/batch id
- **Affected platforms/components:** Artha external_id/dedup if suffix used as identity
- **Proposed resolution:** Use full slug as identity; suffix kept in raw
- **Implemented resolution:** Fixed in connector (full-slug identity)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** enumeration tests; live 307/307, 206/206 unique slugs
- **Verification results:** VERIFIED live
- **Remaining limitations:** detail still blocked (ERR 028 this team)
- **Cross-track dependencies:** ID collision 032 x5
- **Closure justification:** Verified fixed/handled with evidence (see Verification); CLOSED at Step 6 consolidation when the fixing change is preserved.

### ERR-D-2026-152 — JobMount single-tenant variance partial; cursor id sets bounded 5,000; production-fit estimated (JobMount walk 162s at 0.5rps exceeds 15s worker budget, cursor-resumable; Talenetic Crawl-delay 10 ~953 jobs ~96 pages ~16min spacing multi-run; Artha enumeration 3 req/board fits); A24 socket pinning not exercised (DoH adaptation, synthetic 198.18/15) partial

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JobMount; Talenetic; Artha
- **Component:** connectors + live harness
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** production-fit risk
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-talenetic-jobmount-artha:none (gaps: template variance, cursor bound, production fit, A24)
- **Status:** TRIAGED
- **Expected behaviour:** Second-tenant template verified; large boards converge; A24 pinning exercised
- **Actual behaviour:** BuiltWith reports 108 live JobMount sites but second-tenant variance not measured; cursor-carried id sets bounded 5,000 (JobMount/Talenetic), larger boards need sitemap-lastmod convergence (not implemented); production fit estimated not measured hosted
- **Sanitized message:** not measured / estimated
- **Reproduction:** Second-tenant probe at onboarding; >5,000-id board; hosted run
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-talenetic-jobmount-artha/EVIDENCE.md Limitations + Live verification; jobmount.md; talenetic.md
- **Root cause:** Single-tenant evidence; design bound; sandbox DNS
- **Affected platforms/components:** FULL claims beyond measured tenant; large-board convergence
- **Proposed resolution:** Second tenant at onboarding; sitemap-lastmod convergence path (enrichment-level)
- **Implemented resolution:** Cursor-resumable design keeps runs correct (incomplete closes nothing)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** cursor validation tests
- **Verification results:** live-verified JobMount FULL 1 tenant; Artha enumeration 2 tenants
- **Remaining limitations:** As titled
- **Cross-track dependencies:** Onboarding; A24 sandbox shared limitation
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-153 — Live-harness robots parser missed Nodex pre-group Disallows

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Nodex (harness; coordinator gate owns robots in production)
- **Component:** live_verify harness robots parser (connector does not parse robots)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:ERR-D-2026-027 (proposed)
- **Status:** VERIFIED
- **Expected behaviour:** Pre-group Disallow lines apply to all agents
- **Actual behaviour:** emotivtech robots.txt places Disallow lines before first User-agent group; harness required UA group first and reported disallows=[]; real disallows: /search?*, /jobs/*?*, /login etc. Fetched paths (/search, /sitemap.xml, /job/{slug}/{id}) allowed under real rules, so run unaffected
- **Sanitized message:** disallows=[] (harness) vs real pre-group disallows
- **Reproduction:** Parse emotivtech robots.txt with harness parser
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md ERR 1; nodex.md Live ; integration/evidence/resume-2026-12-10/register-f/
- **Root cause:** Harness required UA group first; gate logic must treat pre-group rules as applying to all
- **Affected platforms/components:** Robots gate correctness for any pre-group robots.txt
- **Proposed resolution:** Treat pre-group rules as applying to all (coordinator gate)
- **Implemented resolution:** Pre-group rules now bind as * rules in every connector robots evaluator (html_engine robots_allows + robots_crawl_delay, avature, dover, jboard, jobboardly, jobiqo, sapsuccessfactors, taleo, zohorecruit, ultipro _robots_decision): rules seen before any User-agent line apply to all agents (fail-safe); first non-* group rules remain ignored. Supersedes harness-design-note-only fix.
- **Fixing commit:** this change (JI-PROMPT-2026-12-10-02 register-f worktree)
- **Regression test:** tests/connectors/test_html_engine.py pre-group tests (4: emotivtech-shaped disallows bind, pre-group allow vs longer * disallow, first non-* group still ignored, pre-group crawl-delay binds)
- **Verification results:** VERIFIED locally: new pre-group tests pass; affected suites (html_engine/freshteam/niceboard 51 passed; avature/dover/jobboardly/jobiqo/sap/taleo/zoho/ultipro/nodex/smartjobboard/hirebridge/sitemap_engine/werecruit 367 passed); full connectors 3,246 passed / 9 skipped (3,255 collected; +6 new tests vs 3,249 baseline, purely additive). Ruff clean; mypy --strict clean on 10 touched sources. Live re-verification on an emotivtech-shaped tenant: not measured (no live probe authorized this run)
- **Remaining limitations:** Connector-side verified locally. Closure condition: Step 6 integrated robots verification (live pre-group tenant shape or §7 integrated run)
- **Cross-track dependencies:** Coordinator robots gate owner; ID collision 027 x5
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: Step 6 integrated robots verification

### ERR-D-2026-154 — JobBoardHQ employer-list walking inert live (0 employer links)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JobBoardHQ
- **Component:** jobboardhq.py employer-list enumeration
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:ERR-D-2026-028 (proposed)
- **Status:** DEFERRED
- **Expected behaviour:** Employer lists linked from search page enable breadth beyond search page 1
- **Actual behaviour:** 0 /employerjoblist/ links on vandenberg search page (discovery found employer lists via search index, not on-page links); extraction breadth limited to search page 1 (20 codes; top-500 warning confirmed live)
- **Sanitized message:** 0 employer-list links
- **Reproduction:** GET /search on vandenberg.jobboardhq.com, count /employerjoblist/ links
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md ERR 2; jobboardhq.md Live+Limitations
- **Root cause:** External restriction / unmeasured route: employer lists not linked on-page on this board
- **Affected platforms/components:** JobBoardHQ extraction breadth (page 1 only)
- **Proposed resolution:** Postback paging passes WS-F review OR employer directory route verified; closures stay disabled regardless (500-result cap + unproven employer enumeration, test-pinned never closure-eligible)
- **Implemented resolution:** GET-only enumeration implemented; postback POST not implemented (WS-F gated)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_never_closure_eligible; total_expected is None asserted
- **Verification results:** measured live 0 links; details 3/3
- **Remaining limitations:** Single tenant; employer-enumeration proof NOT run (needs separate authorization)
- **Cross-track dependencies:** WS-F POST review (Track F); ID collision 028 x5
- **Closure justification:** Not closed: deferred by recorded decision; revisit trigger stated.

### ERR-D-2026-155 — JobBoardHQ detail fetch ReadTimeout 20s (ad-hoc re-fetch)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / JobBoardHQ
- **Component:** detail fetch (ad-hoc path)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** transient transport failure
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:ERR-D-2026-029 (proposed)
- **Status:** NOT_REPRODUCIBLE
- **Expected behaviour:** Detail fetch succeeds within timeout
- **Actual behaviour:** One ad-hoc detail re-fetch timed out at 20s (transient); connector run succeeded (details 3/3, descriptions 3,449-10,161 chars)
- **Sanitized message:** ReadTimeout (20s)
- **Reproduction:** Ad-hoc detail re-fetch (not reproduced in connector run)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md ERR 3; jobboardhq.md Live
- **Root cause:** Intermittent external/environmental, not reproduced in connector run
- **Affected platforms/components:** Detail reliability monitoring only
- **Proposed resolution:** Monitor; no code change
- **Implemented resolution:** none
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** connector run details 3/3 pass
- **Verification results:** NOT_REPRODUCIBLE in connector path
- **Remaining limitations:** May recur transiently
- **Cross-track dependencies:** ID collision 029 x5
- **Closure justification:** Not closed: not reproduced under stated conditions; monitor/reopen on recurrence.

### ERR-D-2026-156 — Exenzo D5 oracle wording tension (spec ambiguity)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Exenzo (jobboardsoftwarecom)
- **Component:** D5 spec / exenzo.py completeness (WINDOWED)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** schema / spec drift
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:ERR-D-2026-030 (proposed)
- **Status:** TRIAGED
- **Expected behaviour:** D5 unambiguously states closure eligibility
- **Actual behaviour:** D5 says both 'PARTIAL (permanent unless a total appears)' and 'runs may close only under spec FULL conditions'; implemented as WINDOWED (closures never authorized, total_expected never set) per permanent-PARTIAL reading; coordinator to confirm or amend
- **Sanitized message:** spec ambiguity (two readings)
- **Reproduction:** Read D5 §3.6 vs implemented WINDOWED
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md ERR 4; exenzo.md Completeness
- **Root cause:** Spec ambiguity in D5 oracle wording
- **Affected platforms/components:** Exenzo closure eligibility interpretation
- **Proposed resolution:** Coordinator confirm permanent-PARTIAL/WINDOWED reading or amend D5
- **Implemented resolution:** Implemented WINDOWED, closures never authorized; drift re-fetch joins new slugs without upgrading oracle
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** drift test asserts oracle unchanged; T1/T2/T3 tests
- **Verification results:** live: pages1-6 content, 7-8 empty (2-empty termination), drift re-fetch, 224/224 distinct slugs, details 3/3
- **Remaining limitations:** Production single-run fit estimated fail (see gap entry)
- **Cross-track dependencies:** Coordinator/D5 owner; ID collision 030 x5
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-157 — Exenzo production 15s fit partial estimated fail single-run (9 listing sends ~18s spacing at 0.5rps; walk 22.99s probe; detail convergence ceil(224/20)=12 runs; resumable page-per-call required); JobBoardHQ external apply anchor not observed on 3 live details (fixture-verified only), jobLocation/employmentType JSON-LD keys not observed live (location null); Nodex large-board sitemap scale not measured (35-job board); second live board per platform not measured (template variance); locale variance beyond en + Indeed feed unverified (Exenzo); A24 pinning not measured (DoH adaptation) partial; A22 partial; PG16/PG17 ingestion linkage not measured (DEP-D-01 blocked)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-D / 3 (HTML/JSON-LD boards) / Exenzo; JobBoardHQ; Nodex
- **Component:** connectors + harness
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** tooling / test-infrastructure defect
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex:none (gaps: production fit, unobserved fields, single-tenant, A24/A22)
- **Status:** FIXED
- **Expected behaviour:** Hosted 15s fit measured; second tenants verified; fields observed live
- **Actual behaviour:** As titled; JobBoardHQ fit pass estimated (1 search send), Nodex pass estimated (2 listing sends)
- **Sanitized message:** estimated fail (Exenzo single-run); not observed / not measured (others)
- **Reproduction:** Hosted run; second-board M10; large Nodex board
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-d-exenzo-jobboardhq-nodex/EVIDENCE.md Verdicts + Skipped/not measured; exenzo.md; jobboardhq.md; nodex.md
- **Root cause:** Single-tenant M10 scope; spacing-bound listing; sandbox DNS
- **Affected platforms/components:** Production-fit claims; field completeness (JobBoardHQ location null)
- **Proposed resolution:** Resumable streaming production shape (Exenzo); second-board verification at onboarding; Step6 linkage proves PG ingestion
- **Implemented resolution:** Connectors implemented; detail convergence via 20/run budget Superseded 2026-12-10 (D-O3): cursor-paginated walk implemented (one page per segment, validated cursors); WINDOWED semantics unchanged (no total ever). See ERR-D-2026-199
- **Fixing commit:** 1ca7b36 (D-O3 cherry-pick of 57c5ddf onto 9bc1607; JI-PROMPT-2026-12-10-01)
- **Regression test:** 66 passed incl gzip seam, T1/T2/T3
- **Verification results:** FIXED locally (fixture-measured, D-O3): cross-instance resume test-verified; single-run fit no longer required. Closure condition: integrated-candidate verification (ERR-D-2026-199)
- **Remaining limitations:** As titled
- **Cross-track dependencies:** Step6 DEP-D-01 + A22; onboarding second tenants
- **Closure justification:** Not closed: FIXED locally. Closure condition: integrated verification on the Step 6 candidate (ERR-D-2026-199)

### ERR-D-2026-158 — BrassRing listing enumeration unverified (session XHR timeout; official API credential-gated)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / BrassRing (brassring, row 6)
- **Component:** connector listing route (not implemented)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** transient transport failure
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-a:ERR-D-2026-027
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Enumerable public listing with completeness semantics
- **Actual behaviour:** TGnewUI Ajax ProcessSearch POST timed out; list-form HomeWithPreLoad 500; detail GET 200 for known jobids only (Helzberg partnerid 25949/siteid 5707/jobid 858051, 200 twice); home 200 (26683/5034); robots 404
- **Sanitized message:** TimeoutError('The read operation timed out') on ProcessSearch; HTTP 500 on list-form preload
- **Reproduction:** Discovery verification log samples/brassring/verification_log.md (do not re-probe guessed XHR payloads)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/errors_proposed.json ERR-D-2026-027; platforms/brassring.md
- **Root cause:** Listing XHR session-bound and undocumented; official TG Jobs API employer-credentialed (confirmed from spec evidence)
- **Affected platforms/components:** BrassRing coverage (78-inventory row 6); no downstream component (no connector exists)
- **Proposed resolution:** Employer-credentialed TG Jobs API (XML/RSS) per tenant or vendor permission for compliant enumeration: (a) TG Jobs API credentials (dummy-user Id + Credential(ClientId) + SiteId, employer-enabled) or (b) vendor permission record; then verify enumerable+completeness under M10, profile QIDs >=3 details/tenant, amend spec, implement
- **Implemented resolution:** none - blocked registry record created
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none runnable until unblock; unblock verification specified in pack
- **Verification results:** blocked - ceiling re-confirmed 2026-12-08
- **Remaining limitations:** Detail-only PARTIAL ceiling; per-tenant QID profiling (QIDs vary); closures forbidden; T1-T3 unsatisfiable publicly (wrong-tenant vs empty indistinguishable); multiple siteids
- **Cross-track dependencies:** employer-credential / vendor-agreement; U-D4 credential policy; ID collision 027 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-159 — Kula.ai all jobs endpoints require per-employer token (401 ERR_TOKEN_MISSING)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / Kula.ai (kulaai, row 30)
- **Component:** connector listing+detail routes (not implemented)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-a:ERR-D-2026-028
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Public or publicly-keyed jobs listing
- **Actual behaviour:** GET /v1/job-boards/job-posts -> 401 ERR_TOKEN_MISSING; GET /v1/jobs -> 401; api.kula.ai/robots.txt 200 HTML shell no directives
- **Sanitized message:** 401 {error:{code:ERR_TOKEN_MISSING}}
- **Reproduction:** samples/kulaai/verification_log.md rows 2-3 (unauthenticated GET)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/errors_proposed.json ERR-D-2026-028; platforms/kulaai.md
- **Root cause:** Every jobs endpoint requires per-employer Bearer token (job_boards scope, kula_pk_...) issued in customer Settings -> API Management (confirmed)
- **Affected platforms/components:** Kula.ai coverage (row 30)
- **Proposed resolution:** Uzair U-D4 credential-policy decision (D6 recommendation: no credentialed integrations in -03 scope, supersession needs explicit decision) + per-employer token + live token integration test (pagination, schema, completeness, wrong-token vs empty)
- **Implemented resolution:** none - blocked registry record created
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none runnable until token receipt
- **Verification results:** blocked
- **Remaining limitations:** Pagination/schema/completeness unverified without token (documented 200 req/min per key unverified); cross-employer extraction impossible without each customer; apply URL unverified; no fixtures from docs alone
- **Cross-track dependencies:** publisher-token per employer; uzair-policy U-D4; ID collision 028 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-160 — Paradox no public jobs endpoint; API 403 unauthenticated; feed per-account secret

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / Paradox (paradox, row 35)
- **Component:** connector listing+detail routes (not implemented)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-a:ERR-D-2026-029
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Public jobs listing endpoint or derivable public feed
- **Actual behaviour:** No public jobs endpoint documented (NOT FOUND); GET /api/v1/public/candidates -> 403 unauthenticated; Standard Job Feed URL is per-account admin secret (Jobs Manager -> Job Distribution); robots 404
- **Sanitized message:** 403 application/json
- **Reproduction:** samples/paradox/verification_log.md row 2 (unauthenticated GET)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/errors_proposed.json ERR-D-2026-029; platforms/paradox.md
- **Root cause:** Paradox exposes no public jobs resource; jobs data account-bound (feed/OAuth) or held in employer's ATS of record (confirmed from docs evidence)
- **Affected platforms/components:** Paradox coverage (row 35)
- **Proposed resolution:** Route B preferred: coverage via underlying ATS connector (map employers to ATS of record, record coverage-by-ATS). Route A: U-D4 decision + account feed access (jobreqid enabled) + completeness validation (jobreqid reconciliation across two stable polls)
- **Implemented resolution:** none - blocked registry record created
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none runnable until account access or ATS mapping
- **Verification results:** blocked
- **Remaining limitations:** Feed format not public; conversational (Olivia) apply flow no stable URL; dedup duty if both routes ever ingested; employment/remote/salary/dates NOT VERIFIED
- **Cross-track dependencies:** publisher-token per account; underlying-ATS connector coverage (Tracks D waves 1-3); ID collision 029 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-161 — Paycor robots.txt Disallow: / on recruitingbypaycor.com

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / Paycor (paycor, row 37)
- **Component:** connector listing+detail routes (not implemented)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-a:ERR-D-2026-030
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Robots-compliant public extraction route
- **Actual behaviour:** recruitingbypaycor.com/robots.txt: User-agent: * / Disallow: / - CareerHome HTML technically 200 (42 links, Armor Group tenant) but crawling prohibited; detail 200 technically, no JSON-LD
- **Sanitized message:** robots.txt Disallow: /
- **Reproduction:** samples/paycor/verification_log.md row 1 (robots fetch only; do not re-crawl)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/errors_proposed.json ERR-D-2026-030; platforms/paycor.md
- **Root cause:** Vendor robots policy disallows all crawling; official API requires per-legal-entity OAuth activation (confirmed)
- **Affected platforms/components:** Paycor coverage (row 37)
- **Proposed resolution:** Route A: Uzair policy decision + documented crawl permission (scope/UA/rate) then M10 re-proof. Route B: per-legal-entity official API activation (OAuth2 + Ocp-Apim-Subscription-Key) + clientId from employer link + token integration test
- **Implemented resolution:** none - blocked registry record created; no new requests made
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none runnable until permission/API activation
- **Verification results:** blocked
- **Remaining limitations:** clientId (32-hex) undiscoverable without employer link; no structured dates (third-party 0% posting dates); salary mostly absent (7.6% fill third-party); wrong-clientId vs empty not measured (gated)
- **Cross-track dependencies:** uzair-policy permission request; employer-credential; ID collision 030 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-162 — Rival robots.txt Disallow: / on tenant host; no API exists

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / Rival / SilkRoad OpenHire (rival, row 46)
- **Component:** connector listing+detail routes (not implemented)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-a:ERR-D-2026-031
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Robots-compliant public extraction route or documented API/feed
- **Actual behaviour:** valpo-openhire.silkroad.com/robots.txt: Disallow: / for *; ColdFusion listing technically 200 (31 links, company_id 16674) single unpaginated; no documented API/feed exists
- **Sanitized message:** robots.txt Disallow: /
- **Reproduction:** samples/rival/verification_log.md row 1 (robots fetch only; do not re-crawl)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/errors_proposed.json ERR-D-2026-031; platforms/rival.md
- **Root cause:** Tenant robots policy disallows all crawling and platform publishes no API/feed alternative (confirmed)
- **Affected platforms/components:** Rival coverage (row 46)
- **Proposed resolution:** Documented crawl permission per tenant host (only unblock; no API fallback): Uzair policy decision, permission record scope/UA/rate, per-tenant robots re-read + M10 verification (incl large-tenant pagination, T1/T2, two-pass completeness); unpermitted tenants stay BLOCKED individually
- **Implemented resolution:** none - blocked registry record created; no new requests made
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** none runnable until permission
- **Verification results:** blocked
- **Remaining limitations:** Legacy ColdFusion template variance per tenant; large-tenant pagination unverified; per-tenant permission granularity; no structured dates; legacy product route stability not measured
- **Cross-track dependencies:** uzair-policy permission request; ID collision 031 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-163 — TalentReef production search host unreachable from research egress (timeout, 0 bytes)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / TalentReef (talentreef, row 49)
- **Component:** connector listing route (not implemented)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** transient transport failure
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-a:ERR-D-2026-032
- **Status:** BLOCKED
- **Expected behaviour:** Anonymous _search call succeeds with hits.total present
- **Actual behaviour:** POST prod-kong.internal.talentreef.com/apply/proxy-es/en/posting/_search -> timeout, curl 28, 0 bytes; apply site robots allow-all (200, Disallow empty); SPA shell 200 (aparicio-dt); bundle contains posting/_search + prod-kong base
- **Sanitized message:** curl 28 timeout, 0 bytes
- **Reproduction:** D6 §3.3 O2 probe procedure (gated - do not run without Uzair authorization); discovery: bundle-derived ES query shape
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-a/errors_proposed.json ERR-D-2026-032; platforms/talentreef.md
- **Root cause:** unknown - production search host unreachable from research egress; whether route works from other egress is unmeasured (explicit unknown, not confirmed defect)
- **Affected platforms/components:** TalentReef coverage (row 49)
- **Proposed resolution:** O2 alternate-egress probe (<=10 requests: robots, tenant GET <=3, one _search POST external-only filter size<=5 success=200+hits.total.value, one search_after page; stop timeout/403/challenge, 1 retry max transient 5xx) under Uzair authorization; probe success reclassifies to probe-verified only, does not authorize connector
- **Implemented resolution:** none - blocked registry record created; probe not run (gated)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** O2 probe success criteria specified in pack
- **Verification results:** not measured
- **Remaining limitations:** Index name, query body, clientId resolution unverified; internal-posting filter safety-critical (internalOrExternal=external mandatory, PII boundary); createdDate future-date sanitization; endDate unreliable; POST single-attempt until WS-F read-only flip (D08-03)
- **Cross-track dependencies:** alternate-egress (Uzair authorization); WS-F POST flip; ID collision 032 x5; O2 decision shared with eJobBoard (Restricted B)
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-164 — Job Board Fire Cloudflare 403 from JobIndex egress

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / Job Board Fire (jobboardfire)
- **Component:** connector (not implemented); sitemap+detail route
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-b:ERR-D-2026-027
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** JobIndex-egress access to sitemap-jobs enumeration + detail JSON-LD
- **Actual behaviour:** 2026-12-07 JobIndex egress: Cloudflare 403 on jobs.greenbiz.com (robots/home/sitemap) and girlboss.jobboardfire.com home+sitemap (robots 200). 2026-12-08 crawler egress (partial): robots 200 (Disallow /*?*&*&*), sitemap.xml -> sitemap-jobs.xml /j/{slug}-{12-hex} 52+ URLs, one detail rendered full text incl salary line; JSON-LD presence NOT measured (text fetch strips scripts)
- **Sanitized message:** Cloudflare 403 (JobIndex egress)
- **Reproduction:** JobIndex-egress probe: robots -> sitemap -> one detail (M10 <=10 req, stop 403/429/challenge)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-b/EVIDENCE.md ERR 027; platforms/jobboardfire.md; blocked-registry-records.json jobboardfire
- **Root cause:** External WAF posture vs JobIndex egress (confirmed 2026-12-07; crawler differs)
- **Affected platforms/components:** Job Board Fire coverage; ceiling today none from JobIndex egress
- **Proposed resolution:** Board-owner allowlisted egress/UA or Enterprise API agreement (vendor-supplied docs, never guessed); then JobIndex-egress access probe 200 on sitemap + detail JSON-LD re-verified on first accessible board; spec amendment; FULL iff sitemap set == collected + 100% detail
- **Implemented resolution:** none - fail-closed BLOCKED registry record (closure_eligible false, extraction_enabled false)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** label-change: M10 access probe from JobIndex egress (robots, sitemap-jobs enumeration, one detail 200 with measured JSON-LD field set)
- **Verification results:** blocked; crawler results partial only
- **Remaining limitations:** JSON-LD field set, apply-CTA rule, T1/T2 traps unverified from JobIndex egress; custom domains need fingerprint confirmation (vendor logo lists stale); persistence DEP-D-01 subject
- **Cross-track dependencies:** vendor-agreement (unblock_owner); ID collision 027 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-165 — JobBoard.io auth-only API + CF-challenged public route (incl Niceboard-migration misattribution trap)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / JobBoard.io (jobboardio)
- **Component:** connector (not implemented); Enterprise keyed API
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-b:ERR-D-2026-028
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Public route or keyed FULL with status=all reconciliation
- **Actual behaviour:** 2026-12-07: servicenowjobs.jobboard.io + hackjobs.jobboard.io Cloudflare 403 incl robots; keyed endpoint without key -> 401/403. cancercareers.org + jobs.blooloop.com fingerprints match Niceboard (migrated, excluded; their 401s are Niceboard private-API). constructionjobsite.ca no fingerprint. 2026-12-08 crawler: servicenowjobs now 'job board currently unavailable' (tenant decommissioned, drift)
- **Sanitized message:** Cloudflare 403; keyed 401/403 without X-Api-Key
- **Reproduction:** Keyed integration test on one tenant (M10): search paging, total verification, status=all reconciliation, one detail-by-token
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-b/EVIDENCE.md ERR 028; platforms/jobboardio.md; blocked-registry-records.json jobboardio
- **Root cause:** Only documented route is Enterprise keyed API (X-Api-Key per board); public HTML Cloudflare-challenged on tested subdomains
- **Affected platforms/components:** JobBoard.io coverage; ceiling today none
- **Proposed resolution:** Enterprise API key per board (Uzair credential-policy decision U-D4) with keyed integration verifying total field + status=all reconciliation; OR tenant passing JobIndex-egress public-route access probe (robots->/search->detail 200s). Niceboard-fingerprinted hosts (robots /jobs/*/tracker) must route to Niceboard connector, never here
- **Implemented resolution:** none - BLOCKED registry record
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** label-change: keyed tenant integration test (paging exhaustion, total verification, status=all count reconciliation, detail-by-token shape)
- **Verification results:** blocked
- **Remaining limitations:** Param names, total-field existence, expiration semantics unverified (docs-based spec, no payload verified); FULL only on exhaustive termination + status=all reconciliation else PARTIAL; apply_email -> job URL never store email
- **Cross-track dependencies:** publisher-token (unblock_owner); U-D4 credential policy; Niceboard routing; ID collision 028 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-166 — Wiley Madgex detail WAF 403; sitemap-only access (discovery-only ceiling)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / Wiley Madgex (wileymadgex)
- **Component:** connector (not implemented); detail route
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-b:ERR-D-2026-029
- **Status:** EXTERNAL_RESTRICTION
- **Expected behaviour:** Detail 200 + JobPosting JSON-LD for content extraction; sitemap FULL
- **Actual behaviour:** 2026-12-07 JobIndex egress: educationweekjobs.co.uk robots 403 (Madgex WAF page, cdn.madgex.com - WAF refusal not robots directive); sitemap index 200 -> sitemap1-100.xml 200 (2,806 facet URLs ignored), sitemap2-1.xml 200 (656 job URLs); detail+category HTML 403. jobs.travelweekly.co.uk connection closed x3. 2026-12-08 crawler (partial): sitemap index 200 fresh lastmod 2026-12-08T20:23:50Z, children sitemap1-100..104, sitemap2-1, sitemap3-1, sitemap4-1, sitemap7; detail from JobIndex egress not measured this round (403 stands)
- **Sanitized message:** detail/category HTTP 403 (WAF); travelweekly connection closed x3
- **Reproduction:** Per-tenant M10 access probe: robots, sitemap union, one detail 200 + JSON-LD capture
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-b/EVIDENCE.md ERR 029; platforms/wileymadgex.md; blocked-registry-records.json wileymadgex
- **Root cause:** Madgex WAF posture vs JobIndex egress for detail HTML; sitemap discovery publicly reachable but yields URL/ID only (D6: discovery-only does not become connector without enumeration+content proof)
- **Affected platforms/components:** Wiley Madgex content coverage; ceiling today URL/ID discovery signals only (vanished IDs closure candidates never closures)
- **Proposed resolution:** Allowlisted access or Madgex partner webservice agreement (export webservices documented existing; endpoints/auth NOT FOUND - obtain from Wiley/Madgex, never guess); tenant detail probe 200 then field re-verification; FULL iff sitemap union (/job/ locs) == collected + 100% detail; >=2 tenants M10
- **Implemented resolution:** none - BLOCKED registry record; discovery-only interim (signals-only ingestion) would need separate Uzair design decision, not implemented
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** label-change: detail 200 + measured JSON-LD on >=1 tenant; sitemap-union completeness demonstration
- **Verification results:** blocked; sitemap current confirmed via crawler partial
- **Remaining limitations:** JSON-LD fields, apply-CTA rule, sitemap3/4 contents per tenant unverified; slug-derived title never canonical; persistence DEP-D-01 subject
- **Cross-track dependencies:** vendor-agreement (unblock_owner); ID collision 029 x5
- **Closure justification:** Not closed: external restriction stands; no circumvention attempted.

### ERR-D-2026-167 — CareerSiteCloud no tenant surface identified (no-method)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / CareerSiteCloud (careersitecloud)
- **Component:** connector (not implemented); tenant surface unknown
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-b:ERR-D-2026-030
- **Status:** BLOCKED
- **Expected behaviour:** Verified tenant listing surface with completeness proof
- **Actual behaviour:** 2026-12-07 JobIndex egress: www.careersitecloud.com robots/home/sitemap all 403 (118B); browser fetcher 502; no powered listing page identified/fetched. 2026-12-08 crawler (partial): vendor robots readable (Allow: /, disallows /core/wizard/*, /core/users) - vendor posture only, says nothing about tenants. Documented 'API for automatic posting' is inbound (posting INTO sites), not extraction; no public docs/endpoints (NOT FOUND)
- **Sanitized message:** vendor 403 (118B) / 502; no tenant surface
- **Reproduction:** Identify >=1 real tenant from public sources, bounded probe <=10 req: robots -> listing -> pagination/totals -> detail JSON-LD
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-b/EVIDENCE.md ERR 030; platforms/careersitecloud.md; blocked-registry-records.json careersitecloud
- **Root cause:** No verified extraction method; no public tenant identified; tenant key (career-site host) INFERRED only
- **Affected platforms/components:** CareerSiteCloud coverage; ceiling today none, after unblock unknown until tenant probed
- **Proposed resolution:** Tenant discovery (public-source identification from vendor customer references/example sites) then probe; define T1/T2/T3, completeness, field mapping only from observed behaviour (do not ship on inferred Aspen patterns); re-review when vendor publishes customer directory/API docs
- **Implemented resolution:** none - BLOCKED registry record
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** label-change: verified tenant listing surface with completeness proof from observed behaviour
- **Verification results:** blocked / not measured
- **Remaining limitations:** Google-for-Jobs auto-posting documented third-party implying JobPosting data - unverified; persistence DEP-D-01 subject
- **Cross-track dependencies:** alternate-egress / tenant discovery (unblock_owner); ID collision 030 x5
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-168 — JobBoard.com no live tenant verified (no-method)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / JobBoard.com (jobboardcom)
- **Component:** connector (not implemented); tenant sitemap/listing/detail
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** unmeasured risk
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-b:ERR-D-2026-031
- **Status:** BLOCKED
- **Expected behaviour:** Tenant sitemap set == collected set with measured detail fields
- **Actual behaviour:** 2026-12-07 JobIndex egress: vendor robots 200 (Crawl-delay 0.2; disallows /_feeds/, /_management/, /_integrations/, click/view .ashx; MJ12bot/ClaudeBot/Claude-Web/Bytespider fully disallowed, JobIndex UA not named); /jobs/ 200 zero job links; sitemap -> /xml-sitemaps/1.xml (27 locs, no jobs). No public API ('Offers API Not Supported' per directories); no developer docs (NOT FOUND). 2026-12-08 crawler: robots unchanged in substance; no tenant probed (none identified)
- **Sanitized message:** no tenant surface measured (vendor /jobs/ empty)
- **Reproduction:** Identify live tenant from public sources; M10 probe honouring Crawl-delay 0.2 + disallows: /xml-sitemaps/*.xml enumeration, /jobs/ pagination, one detail JSON-LD
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-b/EVIDENCE.md ERR 031; platforms/jobboardcom.md; blocked-registry-records.json jobboardcom
- **Root cause:** No live tenant listing verified; vendor host carries no listings; vendor Google-for-Jobs claim DOCUMENTED unverified
- **Affected platforms/components:** JobBoard.com coverage; ceiling today none, after unblock sitemap FULL per tenant if claim holds
- **Proposed resolution:** Tenant discovery then bounded probe; capture original apply target per tenant (tracking URLs never stored); FULL only on sitemap-set == collected-set; re-review on vendor tenant-directory publication
- **Implemented resolution:** none - BLOCKED registry record
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** label-change: tenant sitemap==collected demonstration with measured detail fields
- **Verification results:** blocked / not measured
- **Remaining limitations:** Tenant key patterns myjobboard.com / jobs.mysite.com vendor-documented only; network/partner apply flows documented; persistence DEP-D-01 subject
- **Cross-track dependencies:** tenant discovery (unblock_owner); ID collision 031 x5
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-169 — eJobBoard host unreachable; O2 probe gated (no-method)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-E / 4 (restricted) / eJobBoard (ejobboard)
- **Component:** connector (not implemented); tenant host unknown
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** comprehensive-2026-12-09/d-e-restricted-b:ERR-D-2026-032
- **Status:** BLOCKED
- **Expected behaviour:** Reachable tenant host + robots + listing/detail pattern measured
- **Actual behaviour:** 2026-12-07 JobIndex egress: www.ejobboard.co.uk robots/home/sitemap all RemoteDisconnected (empty replies); browser fetcher also failed; search-index text (~180 days old) features only; no API documentation (NOT FOUND). 2026-12-08/09: no probe executed (O2 gate)
- **Sanitized message:** RemoteDisconnected x3 (empty replies)
- **Reproduction:** O2 alternate-egress probe D6 §3.3 (gated): Uzair authorization, honest egress identity, <=10 requests total, tenant from public sources, robots -> listing/detail discovery <=5 req, stop timeout/403/challenge (1 retry max transient 5xx)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/d-e-restricted-b/EVIDENCE.md ERR 032; platforms/ejobboard.md; blocked-registry-records.json ejobboard
- **Root cause:** Host unreachable from JobIndex egress; no tenant identified; Google-schema integration vendor-claimed in indexed marketing text - unverified
- **Affected platforms/components:** eJobBoard coverage; ceiling today none, after unblock unknown until reachable tenant probed
- **Proposed resolution:** O2 probe as reproduction; probe success reclassifies to probe-verified only (implementation still requires own authorization); then spec amendment -> T1-T3 -> completeness from observed behaviour -> implement -> M10
- **Implemented resolution:** none - BLOCKED registry record; probe not executed per instruction
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** label-change: reachable tenant + robots + listing/detail pattern measured
- **Verification results:** blocked / not measured
- **Remaining limitations:** Tenant key (board host) INFERRED; persistence DEP-D-01 subject (board platform)
- **Cross-track dependencies:** alternate-egress (Uzair-authorized) (unblock_owner); O2 decision shared with TalentReef (Restricted A); ID collision 032 x5
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-170 — Eightfold vanity domains left fail-closed (.eightfold.ai suffix only)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Step 6) / Step 6 / Eightfold (eightfoldai)
- **Component:** url_policies.py resolver pattern
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/dep-d-01:none (decision pending, by design)
- **Status:** DEFERRED
- **Expected behaviour:** Per-tenant vanity-host policies if coordinator/F accepts
- **Actual behaviour:** Vanity hosts fail-closed before and after fix; resolver pattern applies if accepted later; D7 §5.3 records as coordinator/F decision, not assumed
- **Sanitized message:** no_url_policy / fail-closed (vanity hosts)
- **Reproduction:** Ingest Eightfold vanity-host posting
- **Evidence location:** integration/evidence/step6-2026-12-09/dep-d-01/EVIDENCE.md design table + Skipped
- **Root cause:** Policy decision not yet taken (not a code defect)
- **Affected platforms/components:** Eightfold vanity-domain tenants
- **Proposed resolution:** Coordinator/F decision on per-tenant policies; then apply resolver pattern
- **Implemented resolution:** none (deliberately fail-closed)
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** identity assertion includes eightfoldai fixed policy unchanged
- **Verification results:** fail-closed verified (pass)
- **Remaining limitations:** Blocked on coordinator/F decision
- **Cross-track dependencies:** Track F / coordinator D7 §5.3
- **Closure justification:** Not closed: deferred by recorded decision; revisit trigger stated.

### ERR-D-2026-171 — search_reader lacks SELECT (tenant_status) grant required by build_source_url_policies

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Step 6) / Step 6 / search routes (all board sources)
- **Component:** search.py build_source_url_policies selects source.tenant_status; CI S1 workflow + hosted grants
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** high / P1
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/dep-d-01:none (integration dependency / operator patch item)
- **Status:** BLOCKED
- **Expected behaviour:** search_reader can select tenant_status; search routes render board links
- **Actual behaviour:** search_reader currently lacks column grant in CI S1 workflow step + hosted grants
- **Sanitized message:** permission-denied (builder query) -> search routes 503 fail-closed
- **Reproduction:** Run test_search/test_api_routes without grant extension vs with
- **Evidence location:** integration/evidence/step6-2026-12-09/dep-d-01/EVIDENCE.md Integration dependency
- **Root cause:** New builder selects tenant_status column not in existing grant
- **Affected platforms/components:** Search/API routes at S1/hosted verification
- **Proposed resolution:** One-line grant extension in cumulative operator patch (D-5) before S1 dispatch: GRANT SELECT (tenant_status) ON source TO search_reader;
- **Implemented resolution:** Not made here; recorded for Step6 sequence to land grant before any S1/hosted search verification
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** test_search 37 + test_api_routes 11 passed with extension applied locally
- **Verification results:** measured locally PG16
- **Remaining limitations:** Hosted grant application not measured (no hosted access)
- **Cross-track dependencies:** Operator patch D-5 (coverage-perf-operator draft); S1 dispatch by Uzair
- **Closure justification:** Not closed: blocked as stated; unblock procedure recorded.

### ERR-D-2026-172 — Phenom JSON-LD extraction broke under pull-parsed plain _Element trees

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-F (Step 6) / Step 6 / Phenom (phenompeople)
- **Component:** parsing.py HTML pull parser / phenom JSON-LD isinstance(HtmlElement)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/a22-streaming:none (behavioural regression found+fixed within A22)
- **Status:** VERIFIED
- **Expected behaviour:** Phenom JSON-LD extraction works on pull-parsed trees
- **Actual behaviour:** Pull-parsed trees are plain _Element unless HtmlElementClassLookup set; Phenom isinstance(block, HtmlElement) check failed (2 tests); also DEP-D-01 run saw 6 phenompeople failures during sibling migration WIP
- **Sanitized message:** isinstance HtmlElement false on pull-parsed blocks
- **Reproduction:** Migrated-connector targeted suites (972 passed 2 failed pre-fix)
- **Evidence location:** integration/evidence/step6-2026-12-09/a22-streaming/EVIDENCE.md Bypass audit + Tests
- **Root cause:** Missing HtmlElementClassLookup on HTMLPullParser
- **Affected platforms/components:** Phenom detail JSON-LD; any HtmlElement-dependent code
- **Proposed resolution:** Set HtmlElementClassLookup on HTMLPullParser
- **Implemented resolution:** Fixed at seam
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** re-run 103 passed incl shared security; final full 2,869 passed 0 failed
- **Verification results:** verified
- **Remaining limitations:** none stated
- **Cross-track dependencies:** DEP-D-01 sibling-WIP entry cross-ref
- **Closure justification:** Verified fixed at seam (A22 final suite 2,869 passed/0 failed); CLOSED at Step 6 consolidation when preserved.

### ERR-D-2026-173 — test_deployment_entrypoint_rejects_local_opt_in fails in VM (pre-existing since Wave1a)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-G (Step 6) / Step 6 / deployment entrypoint test
- **Component:** tests (broad offline suite)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/coverage-perf-operator:none (pre-existing environmental failure, tracked separately)
- **Status:** VERIFIED
- **Expected behaviour:** Test passes as in S1 CI
- **Actual behaviour:** Single failure in candidate broad run 2,572 passed/1 failed; predates Wave1a
- **Sanitized message:** test_deployment_entrypoint_rejects_local_opt_in failure (VM)
- **Reproduction:** Broad suite tests --ignore=tests/db --ignore=tests/benchmarks in VM vs S1 CI at pin
- **Evidence location:** integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §1 Broad offline suite
- **Root cause:** Environmental (VM vs CI difference), pre-existing
- **Affected platforms/components:** Broad-suite acceptance interpretation (explicitly not G14b failure)
- **Proposed resolution:** Tracked separately (pre-existing); S1 CI is reference
- **Implemented resolution:** Root cause was ERR-D-2026-185 (eager conftest mock masking the limiter contract); fixed there. The ERR-179 test-side env workaround is removed.
- **Fixing commit:** af4694b
- **Regression test:** broad run 2,572/1
- **Verification results:** pass (local, 2026-12-10): test_deployment_entrypoint_rejects_local_opt_in passes with no search env configured.
- **Remaining limitations:** VM/CI environment parity for wall-clock tests remains load-dependent (ERR-D-2026-174).
- **Cross-track dependencies:** S1 CI; pre-existing register (not D-owned here)
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after S1 CI pass on the integrated candidate (S1 remains the reference environment).

### ERR-D-2026-174 — test_company_fallback_shares_deadline wall-clock flake 0.858s vs 0.85s bound under load (E5-recorded class)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-G (Step 6) / Step 6 / search/company fallback
- **Component:** tests (search routes area)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/coverage-perf-operator:none (load-dependent flake, recorded both ways)
- **Status:** TRIAGED
- **Expected behaviour:** Deadline test passes within 0.85s bound
- **Actual behaviour:** 0.858s vs 0.85s bound under load in isolated run; passed in broad candidate run
- **Sanitized message:** wall-clock bound exceeded by 0.008s under load
- **Reproduction:** Isolated search-routes run under load vs broad run
- **Evidence location:** integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §1 Broad offline suite
- **Root cause:** Load-dependent timing (shared VM contention)
- **Affected platforms/components:** Test stability signal only
- **Proposed resolution:** Record both ways; no change here (E5-recorded class)
- **Implemented resolution:** none
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** passed broad / failed isolated (both recorded)
- **Verification results:** labelled load-dependent | 2026-12-10 recurrence: company_fallback elapsed 1.50 s vs 0.85 s bound at load 20.4/1.5 CPU; zero_retry (same wall-clock family) failed 1.28-1.31 s vs 1.0 s bound at load 11-19 and passed at 0.80 s in probe — post-ERR-185 the real deadline path is exercised (previously masked by eager mock). Environmental; S1 CI is the disposition environment.
- **Remaining limitations:** May flake under contention in future runs
- **Cross-track dependencies:** E5 flake class; shared VM contention
- **Closure justification:** Not closed: triaged; resolution path recorded.

### ERR-D-2026-175 — Operator guard stale: workflow guard 247 vs DB collection 277; S1 workflow hardcodes 0024_s7_coverage x4

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D-G (Step 6) / Step 6 / S1 CI workflow / operator patch
- **Component:** S1 workflow guard count + revision hardcodes
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution; worktree changes uncommitted at report time)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16 where stated; sandbox egress (synthetic DNS 198.18/15, proxy) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** step6-2026-12-09/coverage-perf-operator:D-5 operator guard patch (prepared, not defect in D candidate)
- **Status:** FIXED
- **Expected behaviour:** Guard count equals integrated DB collection; workflow revision equals integrated head
- **Actual behaviour:** Guard 247 != 277 on D candidate; four 0024_s7_coverage hardcodes stale vs integrated head (to be <INTEGRATED_HEAD>)
- **Sanitized message:** guard mismatch 247 vs 277 (collection)
- **Reproduction:** Collect-only DB collection measurement on D candidate
- **Evidence location:** integration/evidence/step6-2026-12-09/coverage-perf-operator/EVIDENCE.md §3 D-5; OPERATOR_GUARD_PATCH_DRAFT.md 2815db8d...
- **Root cause:** Workflow guard/revision not yet updated for integrated candidate (by design finalization at integration)
- **Affected platforms/components:** S1 dispatch correctness
- **Proposed resolution:** Draft patch guard 247-><INTEGRATED_COUNT>, 0024 hardcodes-><INTEGRATED_HEAD>, six finalization steps: landing order, central migration allocation, integrated re-measure, apply, operator push+blob verification, S1 dispatch by Uzair; plus DEP-D-01 search_reader grant rides same cumulative patch
- **Implemented resolution:** Reconciliation complete (supersedes 247-vs-277 framing): collection decomposed 247 -> 277 -> 395 -> 383 post-skip-correction (ERR-D-2026-187); D-candidate guard value 383 measured; OPERATOR_GUARD_PATCH_DRAFT.md + STEP6_HANDOFF.md carry the finalization procedure (re-measure landed tree, never reuse 247/277/383/395 as integrated value).
- **Fixing commit:** — (uncommitted at merge; coordinator commits)
- **Regression test:** Integrated re-measure at finalization; S1 execution owns DB suite
- **Verification results:** pass (local): guard-command collections measured at four commits; decomposition zero removals/renames (test-reconciliation evidence).
- **Remaining limitations:** Integrated collection count and migration head unknown until Step 6 landing.
- **Cross-track dependencies:** Operator (Uzair S1 dispatch); DEP-D-01 grant dependency; Step6 D-5
- **Closure justification:** Not closed: FIXED D-side; CLOSED after integrated-candidate re-measure, D-5 patch application by Uzair, and S1 pass.

### ERR-D-2026-176 — Coverage-expectation staleness: seed test + verify_phase0 omitted Wave 1b tranche

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / all (coverage docs)
- **Component:** tests/db/test_platform_seed.py; scripts/verify_phase0.py
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect (stale test expectations)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Seed/phase0 expectations assert implemented for every platform recorded implemented in platforms.md
- **Actual behaviour:** tests/db/test_platform_seed.py implemented-set and scripts/verify_phase0.py expectation omitted Wave 1b, asserting outstanding for already-implemented platforms
- **Sanitized message:** Seed/verify_phase0 assertion mismatch on Wave 1b platforms
- **Reproduction:** Run DB seed suite / verify_phase0.py against post-Wave-1b platforms.md
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-registration/EVIDENCE.md §Defects (proposed ERR-D-2026-176)
- **Root cause:** Confirmed: expectation lists not extended when Wave 1b landed (same staleness class as ERR-D-2026-014, distinct surfaces).
- **Affected platforms/components:** Coverage reporting correctness (seed + phase0 gate)
- **Proposed resolution:** Extend both expectations to the full recorded set (S7+1a+1b+2/3)
- **Implemented resolution:** Both extended to the full recorded set in the registration pass
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** DB seed suite; verify_phase0.py PASS
- **Verification results:** Verified locally (pass): DB seed suite green; verify_phase0 PASS; full tests/db PG16+PG17 383/0/12. Integrated/CI verification outstanding.
- **Remaining limitations:** Expectations are list-based; ERR-D-2026-181 re-anchored the invariants twin to registry evidence.
- **Cross-track dependencies:** Step 6 coverage gates G14b/G14c
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 integrated verification.

### ERR-D-2026-177 — JBoard/Exenzo test+fixture naming mismatch vs platform keys suppresses IMPLEMENTED detection

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / jboardio, jobboardsoftwarecom
- **Component:** tests/connectors/test_jboard.py, test_exenzo.py; tests/fixtures/exenzo/
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect (naming/key mismatch)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Coverage CLI fixture-backed detection recognizes registered platforms with tests+fixtures as IMPLEMENTED
- **Actual behaviour:** test_jboard.py/test_exenzo.py + fixtures/exenzo/ did not match keys jboardio/jobboardsoftwarecom, so both would have stayed OUTSTANDING despite registration
- **Sanitized message:** Coverage computation keeps jboardio + jobboardsoftwarecom outstanding
- **Reproduction:** Run coverage CLI after registering jboardio/jobboardsoftwarecom with pre-rename test names
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-registration/EVIDENCE.md §Defects (proposed ERR-D-2026-177)
- **Root cause:** Confirmed: key-based detection requires key-named tests/fixtures (Wave 1b oracle→oraclerecruiting precedent).
- **Affected platforms/components:** Coverage states for jboardio, jobboardsoftwarecom
- **Proposed resolution:** Rename tests/fixtures to platform keys + update fixture paths
- **Implemented resolution:** Key-based renames applied; fixture-path references updated
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** Renamed suites green; coverage computation shows both IMPLEMENTED
- **Verification results:** Verified locally (pass): coverage 66 implemented includes both; connectors suite 2,891 passed. Integrated/CI outstanding.
- **Remaining limitations:** Renamed-away old paths linger remotely until the authorized cleanup (ERR-D-2026-186).
- **Cross-track dependencies:** Step 6 coverage gates
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after cleanup + integrated verification.

### ERR-D-2026-178 — Wave 1b platforms registered without any URL-policy route (fail closed no_url_policy)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / csod, taleo, zohorecruit, ultipro, workday, oraclerecruiting, phenompeople
- **Component:** src/jobindex/db/url_policies.py
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate
- **Classification:** defect (missing policy registration)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Every registered platform has exactly one URL-policy route so validated postings can persist
- **Actual behaviour:** ultipro, zohorecruit, csod, workday, oraclerecruiting, taleo, phenompeople registered with no policy route; postings fail closed no_url_policy
- **Sanitized message:** no_url_policy rejection at ingestion for all 7 Wave 1b platforms
- **Reproduction:** Ingest a validated posting for any Wave 1b platform pre-fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-registration/EVIDENCE.md (proposed ERR-D-2026-178); coordinator-err178-179/EVIDENCE.md (fix)
- **Root cause:** Confirmed: Wave 1b landed before policy registration; several platforms are tenant-host shaped (Workday/Oracle/Phenom multi-label/vanity hosts).
- **Affected platforms/components:** Persistable state of all 7 Wave 1b platforms
- **Proposed resolution:** Register per evidenced host shape: suffix (csod .csod.com, taleo .taleo.net, zohorecruit .zohorecruit.com), fixed hosts (ultipro ×3), tenant-host resolver (workday, oraclerecruiting, phenompeople); exactly-one-route asserted
- **Implemented resolution:** All 7 routes registered additively in url_policies.py; tenant-host set equality extended (not weakened)
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** tests/test_wave1b_policies.py (26); tests/db/test_wave1b_ingestion.py (17); resolution suite
- **Verification results:** Verified locally (pass): policy suites 203 passed; DB 17/17 on PG16 (7 persist / 7 wrong-host rejected / 3 unvalidated fail-closed); full tests/db PG16+PG17 383/0/12. Integrated/CI/hosted outstanding.
- **Remaining limitations:** Phenom apply URLs (system-of-record hosts) filter as off-host apply links by design; deferred Taleo TBE two-label shape stays outside the suffix.
- **Cross-track dependencies:** DEP-D-01 (ERR-D-2026-001) resolver; Step 6 landing
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 integrated verification.

### ERR-D-2026-179 — 5 search-route test failures: DEP-D-01 search-mirror vs stale route-test mocks (+1 environmental)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / search API routes
- **Component:** tests/test_search_routes.py (mocks); db/search.py:242 (production, correct)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect (test mocks stale vs production contract)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Search-route tests exercise the production mirror contract (per-attempt build_source_url_policies on the attempt session)
- **Actual behaviour:** 4 tests stubbed resolve/search but not the new policy build, so session.execute ran on mock sessions; 1 further failure environmental (conftest eager-raise, ERR-D-2026-185)
- **Sanitized message:** RuntimeWarning: coroutine 'AsyncMockMixin._execute_mock_call' was never awaited at db/search.py:242; calls == 0 where 1 asserted
- **Reproduction:** Run tests/test_search_routes.py pre-fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-registration/EVIDENCE.md (proposed ERR-D-2026-179); coordinator-err178-179/EVIDENCE.md (fix, stash proof)
- **Root cause:** Confirmed (two causes): (1) stale mocks vs the designed per-attempt mirror semantics — production code correct; (2) environmental conftest divergence, stash-proven independent of DEP-D-01.
- **Affected platforms/components:** Broad-suite acceptance claim (blocked until fixed)
- **Proposed resolution:** Stub the policy build at its real contract in route tests; strengthen per-attempt assertions; set presupposed search env in the deployment test
- **Implemented resolution:** _mock_url_policy_build helper applied in 5 tests; retry test asserts per-attempt build lockstep; deployment test sets its two search env vars. No production change.
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** tests/test_search_routes.py 45 passed, 0 warnings
- **Verification results:** Verified locally (pass): search routes 45/45; broad offline 616/0 in fix pass and 3,499/0 in full regression. Integrated/CI outstanding.
- **Remaining limitations:** Conftest mock eager-raise divergence itself unchanged (ERR-D-2026-185).
- **Cross-track dependencies:** DEP-D-01 (ERR-D-2026-001); D-5 GRANT unchanged
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 integrated verification.

### ERR-D-2026-180 — search_reader lacks SELECT on source.tenant_status — search routes fail closed 503

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / search API (hosted + CI)
- **Component:** search_reader grants: .github/workflows/s1/s4 steps, scripts/benchmark/generate_dataset.py, harness grants
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate
- **Classification:** defect (grant mirror gap)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** search_reader column grant covers every Source column the search path selects (incl. tenant_status)
- **Actual behaviour:** DEP-D-01 mirror selects Source.tenant_status via search_reader whose grant covered only (id, platform_key, tenant_key, display_name, entry_url) → permission-denied → 503
- **Sanitized message:** permission denied for table source (tenant_status); routes return 503 vs expected 200 (3× test_api_routes)
- **Reproduction:** Run tests/db api_routes on PG16/PG17 pre-fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-regression/EVIDENCE.md (failures); coordinator-db-fix/EVIDENCE.md (fix)
- **Root cause:** Confirmed: grant surfaces not extended when the mirror added the tenant_status read; production fix is the D-5 operator GRANT, harness must mirror it.
- **Affected platforms/components:** Search routes (all); S1/S4 CI test-role setup
- **Proposed resolution:** Add tenant_status to the existing column-level grant (never broader than GRANT SELECT (tenant_status) ON source TO search_reader) at every mirror surface
- **Implemented resolution:** Grant added at S1 workflow step, S4 workflow step, generate_dataset.py provision_search_reader, local harness grants file. Workflow lines held out of preservation push (D-5 material).
- **Fixing commit:** db035828 (preserved remotely 34389aad; workflow grant lines excluded, D-5)
- **Regression test:** tests/db PG16+PG17 full suite
- **Verification results:** Verified locally (pass): PG16 383/0/12 and PG17 383/0/12; search.py audit confirms no other ungranted Source column on the search path. Hosted grant application + S1 CI run outstanding (D-5 operator action).
- **Remaining limitations:** Hosted behaviour not measured; S1 not dispatched.
- **Cross-track dependencies:** D-5 operator patch (ERR-D-2026-175); DEP-D-01 (ERR-D-2026-001)
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after hosted grant application + S1 pass.

### ERR-D-2026-181 — Coverage-evidence invariant hardcoded S7+Wave 1a set — stale by 40 platforms vs seed

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / all (coverage evidence)
- **Component:** tests/db/test_invariants.py
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2
- **Classification:** defect (stale test expectation)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Coverage invariant fails iff DB coverage claims diverge from connector/evidence reality
- **Actual behaviour:** test_platform_coverage_matches_evidence hardcoded the S7+Wave 1a set (25 keys + greenhouse); seed (0002 parsing platforms.md) correctly records 1/65/12 — expectation stale by 40 platforms
- **Sanitized message:** Invariant failure: DB implemented set != hardcoded expected set
- **Reproduction:** Run tests/db/test_invariants.py pre-fix on PG16/PG17
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-regression/EVIDENCE.md; coordinator-db-fix/EVIDENCE.md (fix + negative control)
- **Root cause:** Confirmed: frozen name list not extended as waves landed; seed was correct.
- **Affected platforms/components:** Coverage-evidence gate integrity
- **Proposed resolution:** Re-anchor to independent evidence: DB claims == list_connectors() both directions; counts pinned 1/65/12; outstanding pinned to 12 Wave 4 BLOCKED keys; coverage_reason non-null
- **Implemented resolution:** Re-anchored as proposed (stricter than the frozen list); same node id
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** tests/db/test_invariants.py::test_platform_coverage_matches_evidence + negative control (brassring flip fails)
- **Verification results:** Verified locally (pass): PG16+PG17 383/0/12; negative control measured — flipping brassring→implemented fails with "coverage claims without registered connectors: [brassring]". Integrated/CI outstanding.
- **Remaining limitations:** Counts/outstanding pins force deliberate test updates when a Wave 4 platform lands (by design).
- **Cross-track dependencies:** Step 6 coverage gates; ERR-D-2026-176 (sibling surfaces)
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after Step 6 integrated verification.

### ERR-D-2026-182 — html_engine direct JSON parse sites bypass A22 bounded parsing (F residual-4)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / deel, freshteam (html_engine consumers)
- **Component:** src/jobindex/connectors/html_engine.py decode_rsc_flight, rsc_json_array
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** high / P1 — Step 6 gate G11
- **Classification:** security defect (parser bypass)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Every JSON parse routes through parsing.py bounded helpers (caps bind before materialization)
- **Actual behaviour:** html_engine.py:478 json.loads unescape of RSC flight chunks; rsc_json_array raw_decode probe materialized arrays before bounded re-parse (caps did not bind; deep nesting → uncaught RecursionError)
- **Sanitized message:** F bypass grep: direct json.loads outside parsing.py at html_engine.py:478
- **Reproduction:** Feed 5,000-deep nested array / 600k-element flood as RSC flight data pre-fix
- **Evidence location:** integration/evidence/step6-2026-12-09/a22-streaming/TRACK_F_DISPOSITION.md (residual 4); comprehensive-2026-12-09/html-engine-json-fix/EVIDENCE.md (fix)
- **Root cause:** Confirmed: Wave 3 html_engine post-dated the A22 audit and introduced two direct parse sites; the A22 bypass-audit claim held for the audited tree and is superseded for the Wave 3 tree.
- **Affected platforms/components:** Deel/Freshteam + html_engine consumers (A22 surface)
- **Proposed resolution:** Route unescape through parse_json_bounded preserving error contract; replace raw_decode probe with non-materializing bracket scan
- **Implemented resolution:** Both sites bounded; zero direct JSON parse sites remain in html_engine.py (json.dumps is output-side)
- **Fixing commit:** db035828 (preserved remotely 34389aad)
- **Regression test:** test_rsc_malformed_chunk_escape_keeps_error_contract; test_rsc_deep_nesting_aborts_bounded; test_rsc_node_flood_aborts_bounded
- **Verification results:** Verified locally (pass): html_engine+deel+freshteam 56 passed; shared-security 45 passed; Ruff + Mypy strict clean. Integrated preservation of controls outstanding (G11).
- **Remaining limitations:** Historical A22 evidence file unchanged; correction carried in fix evidence + this entry.
- **Cross-track dependencies:** ERR-D-2026-003 (A22); Track F disposition
- **Closure justification:** Not closed: VERIFIED locally; CLOSED with ERR-D-2026-003 after integrated verification.

### ERR-D-2026-183 — Wall-clock ceiling flakes under shared-VM contention (greenhouse scale 60 s; bamboohr ordering)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / n/a (test environment)
- **Component:** tests/db/test_greenhouse_scale.py; test_connector_ingestion bamboohr case; tests/test_search_routes.py::test_zero_retry_search_bounded_by_deadline
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** low / P3
- **Classification:** environmental (test contention)
- **Evidence label:** environmental
- **Occurrences:** 27
- **Aliases (proposed IDs / cross-references):** —
- **Status:** NOT_REPRODUCIBLE
- **Expected behaviour:** Timing-ceiling tests pass when run without sibling-suite contention
- **Actual behaviour:** PG17 full-suite attempts ×2: test_1500_posting_parse_and_ingest_bounds tripped 60 s ceiling (66.0/62.8 s vs 5.93 s baseline) while a sibling tests/db suite ran concurrently; bamboohr ordering flake ×1 in adjacent-suite run Resume addendum (JI-PROMPT-2026-12-10-02, 2026-12-10): 8 controlled reps on disposable identity-verified PG16.16/PG17 @0026 (synthetic_jobs(1500), nproc=4/1.5 shared CPUs, shared_buffers 128MB, fsync on): PG16 5/5 pass (ingest 48.96-52.30s, parse 1.47-2.06s, load 5-8.7); PG17 1/3 pass (53.48s pass at load ~4.8; ceiling-only fails 61.75s/74.10s at load 10.7/7.5-10.7). All functional assertions passed every rep. Phase probe: enrichment ~38.4s of ~53.9s ingest now dominant (per-posting DB round trips, epoll waits; B-owned greenhouse_ingestion._enrich_pay); persist 9.9-11.4s, flush 4.3-5.1s, parse_json_bounded cumtime 6.1s (prescan no longer dominant); 3,014 statements, no N+1. Estimated uncontended ingest ~30-40s (estimated, not a measured pass). Occurrences 25->27 (2 new ceiling fails). Stays OPEN pending integrated CI disposition; 60s assertion unweakened.
- **Sanitized message:** 382 passed / 1 failed (timing ceiling only; all correctness assertions passed)
- **Reproduction:** Run tests/db concurrently with a sibling tests/db suite on the shared VM
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-db-fix/EVIDENCE.md (contention record); coordinator-err178-179/EVIDENCE.md (bamboohr flake); integration/evidence/comprehensive-2026-12-09/skip-correction/EVIDENCE.md (occurrences 4-9); integration/evidence/overnight-2026-12-10/d-o1-o7/EVIDENCE.md (occurrence 11); integration/evidence/overnight-2026-12-10/d-o6/EVIDENCE.md (occurrences 12-23, controlled benchmark); integration/evidence/resume-2026-12-10/perf-runtime/EVIDENCE.md (8-rep table, probe phase timers, runs/)
- **Root cause:** Confirmed environmental: passes isolated (PG17 1 passed) and in final full run (383/0/12); no ceiling changed; correctness assertions never failed. Code-identity check: identical candidate code passed this test in the DB-fix-pass full runs (383/0/12 both engines); no ingest-path src change since — environment/host variance is the supported explanation for the later ceiling trips. Supersession (2026-12-10, D-O6): the purely-environmental root cause is corrected to mixed — contention-dominated wall-clock PLUS one genuine code inefficiency (A22 prescan per-character loop, which postdates the reference measurements the ceilings were set from; ERR-D-2026-202). The prescan component is fixed; residual ceiling failures are contention-attributed with measured load. No N+1 found (3,014 statements: INSERT 3,003 / SELECT 7 / UPDATE 3).
- **Affected platforms/components:** Test-signal reliability under parallel execution
- **Proposed resolution:** Record occurrences; serialize heavy PG suites (standing rule); no ceiling change
- **Implemented resolution:** Prescan inefficiency fixed (ERR-D-2026-202); contention component: occurrences recorded, heavy PG suites serialized (standing rule); no ceiling change
- **Fixing commit:** 97fd708 (prescan component, ERR-D-2026-202); contention component: — (environmental)
- **Regression test:** Isolated reruns + final full-suite runs PG16/PG17
- **Verification results:** Not reproducible without contention (pass isolated + final runs). Recurred 2026-12-09 during skip-correction verification: 5 further occurrences (PG16 full suite parse 10.6s>10s; PG16 rerun parse 12.0s; PG17 full suite ingest 83.2s>60s; PG16 rerun2 ingest 72.2s; PG16 rerun3 ingest 74.4s) under measured shared-VM load 4.4–6.8 on 1.5 CPUs; all functional assertions passed in every run. Recorded so future contention flakes reopen this ID instead of spawning duplicates. Occurrence 9 (2026-12-09, solo rerun after skip correction): parse 6.06s pass (<10s), first ingest 67.7s vs 60s ceiling under measured load 5.0 on 1.5 CPUs; all functional assertions passed (1500 postings, counts exact). Evidence: integration/evidence/comprehensive-2026-12-09/skip-correction/pg16-pytest.txt. Occurrence 10 (2026-12-09, second solo rerun): parse 5.01s pass (<10s), first ingest 68.5s vs 60s ceiling, unchanged refresh 63.3s; all functional assertions passed. Code-identity note: the identical candidate code passed this test in the DB-fix-pass full runs (383/0/12 on both engines) and no ingest-path src change has landed since — environment/host variance is the supported explanation; S1 on uncontended CI is the closure evidence. Occurrence 11 (2026-12-10, D-O1 broad run on pristine c6a1fb6): test_zero_retry_search_bounded_by_deadline measured 1.0095s vs <1.0s ceiling under measured shared-VM load 13–18 (broad run 3,524 passed / 1 failed / 8 skipped, 26:20); solo rerun on the same tree passed; assertion not weakened. Same environmental root cause (wall-clock ceiling under contention); status stays NOT_REPRODUCIBLE, entry remains open (not closed) pending integrated CI disposition per closure directive. Occurrences 12-23 (2026-12-10, D-O6 controlled benchmark, disposable PG16/PG17 @0026): 5 PG16 pre-fix + 5 PG16 post-fix + 2 PG17 post-fix ceiling failures of test_1500_posting_parse_and_ingest_bounds; every run's functional assertions passed, failures ceiling-only. Controlled investigation found a genuine inefficiency inside the contention: per-character _json_prescan cost 1.385s CPU (91% of parse_json_bounded CPU, 27x json.loads) on the 14.8MB scale payload and 65% of profiled ingest wall; fixed by tokenizer prescan (ERR-D-2026-202, commit 97fd708 cherry-pick of acc490b). Post-fix wall times improved ~3-4.4x at comparable load (PG16 parse 16.0-21.6s, ingest 130.3-177.3s, refresh 108.8-131.2s) but remain above ceilings under load 3-12.5 on 1.5 shared CPUs. CPU-normalized uncontended estimate (estimated, from measured CPU shares): parse ~3s, ingest ~30-40s, within ceilings. Full tests/db post-fix: PG16 382/1/0, PG17 382/1/0, sole failure the scale ceilings. Assertion never weakened; entry stays OPEN (NOT_REPRODUCIBLE without contention) pending integrated CI disposition. Occurrences 24-25 (2026-12-10, D-O6 landing consolidated regression at 97fd708, corrected grant sequence): PG16 382 passed/1 failed/0 skipped (first ingest 77.4s vs 60s, loadavg 5.94/7.24/5.76; parse ceiling passed), PG17 382/1/0 (first ingest 64.6s, loadavg 8.20/6.32/6.00). Closest post-fix margins yet (pre-fix ingest 432-600s); all functional assertions passed; assertion unweakened; closure still requires integrated CI. Resume: PG16 5/5 ceiling pass measured locally; PG17 1/3 (load-tracked fails); verdict partial — local passes do not close ERR-183.
- **Remaining limitations:** May recur under parallel load; contended runs are not acceptance evidence.
- **Cross-track dependencies:** Shared-VM scheduling (heavy PG benchmarks serialized rule)
- **Closure justification:** Not closed: NOT_REPRODUCIBLE under uncontended conditions after ERR-202 fix (estimated uncontended parse ~3s, ingest ~30-40s); closure requires integrated CI disposition on the landed tree. Reopen on recurrence.

### ERR-D-2026-184 — Preservation push orphaned by runtime restart — approved card executed nothing

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / n/a (GitHub preservation)
- **Component:** github push-files exec session proc_aeb3927c4294
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** medium / P2
- **Classification:** preservation failure (runtime interruption)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** CLOSED
- **Expected behaviour:** Approved preservation push executes and lands the 349-file milestone
- **Actual behaviour:** push-files exec session stopped in a runtime restart while waiting for approval; card later approved but nothing ran; remote stayed at 98ea7fba
- **Sanitized message:** Saved output shows only the preservation-prep directory listing; push did not run
- **Reproduction:** Runtime restart during approval wait (not user-reproducible)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/preservation-prep/EVIDENCE.md; memory 2026-12-09 preservation-interruption record
- **Root cause:** Confirmed: runtime restart stopped the waiting command before approval; approval alone does not re-execute.
- **Affected platforms/components:** Recoverability of the comprehensive milestone (local-only until re-issue)
- **Proposed resolution:** Re-issue the push after re-verifying package identity (local HEAD + manifest SHA), then 100% verify_tree blob verification
- **Implemented resolution:** Re-issued and landed: remote HEAD 34389aad28b567aaa676ab609206c391e0516e13 (349 files); package re-verified unchanged before re-issue (db035828, manifest 8e1c3e56…)
- **Fixing commit:** 34389aad (remote preservation commit)
- **Regression test:** verify_tree.py 349/349 (in progress at reconciliation)
- **Verification results:** Verified (pass): push landed 34389aad; verify_tree.py 349/349 matched, 0 missing, 0 mismatched; ancestry exact (parent 98ea7fba); main 58ba693e and final-backend-integration e17b5633 unchanged; zero Vercel deployments triggered. Preservation acceptance additionally requires the stale-path disposition (ERR-D-2026-186, cleanup dispatched).
- **Remaining limitations:** Stale-path cleanup (ERR-D-2026-186) dispatched; final tree-consistency claim follows it.
- **Cross-track dependencies:** JI-PROMPT-2026-12-09-01 preservation workflow
- **Closure justification:** CLOSED 2026-12-10 (D-O2 audit): stated conditions met — push landed @34389aad with 349/349 blob verification, stale-path cleanup landed @a070b3f6 (tree 939 = 947-8), final remote tree consistency verified through 83abde97 and 5f3a0ae7 (7/7).

### ERR-D-2026-185 — Conftest settings mock eager-raise diverges from production lazy settings resolution

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / search API tests
- **Component:** tests/conftest.py settings mock
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** low / P3
- **Classification:** defect (test harness divergence)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Test settings mock mirrors production resolution semantics (lazy require_* at use)
- **Actual behaviour:** Conftest mock raises ValueError eagerly when search env vars absent; production get_search_settings() resolves lazily and get_rate_limiter() maps missing limiter URL to its own fail-closed 503 — mock divergence masked the real contract in test_deployment_entrypoint_rejects_local_opt_in
- **Sanitized message:** Deployment test returned 500 instead of 503 with env absent (stash-proven independent of DEP-D-01)
- **Reproduction:** Run test_deployment_entrypoint_rejects_local_opt_in without JOBINDEX_SEARCH_DATABASE_URL/JOBINDEX_SEARCH_CURSOR_SECRET pre-fix
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/coordinator-err178-179/EVIDENCE.md §ERR-179 cause 2
- **Root cause:** Confirmed: mock raises at settings construction where production defers to use sites.
- **Affected platforms/components:** Route-test fidelity for settings-dependent paths
- **Proposed resolution:** Align conftest mock with lazy production semantics (conftest owner)
- **Implemented resolution:** Conftest mock aligned with production lazy semantics: construction never raises; require_search_database_url/require_search_cursor_secret raise ValueError at use with production messages. ERR-179 test-side env workaround removed from test_deployment_entrypoint_rejects_local_opt_in.
- **Fixing commit:** af4694b
- **Regression test:** tests/test_search_routes.py 45 passed (workaround)
- **Verification results:** pass (local, 2026-12-10): test_search_routes.py deployment-entrypoint test passes with no search env set (limiter contract reached, 503 as asserted); full file 43 passed with 2 wall-clock flakes under load 11-20 (ERR-D-2026-174 family, environmental — probe showed correct deadline cancellation at 0.80 s).
- **Remaining limitations:** Wall-clock deadline tests remain load-sensitive on the shared VM (ERR-D-2026-174).
- **Cross-track dependencies:** ERR-D-2026-179 (surfaced it)
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after integrated-candidate suite pass.

### ERR-D-2026-186 — Stale renamed-away remote paths linger after push-files (8 paths)

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / oraclerecruiting, phenompeople (tests/fixtures)
- **Component:** remote tree paths: tests/connectors/test_oracle.py, test_phenom.py; tests/fixtures/oracle/*, phenom/*
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 25aed6d (local HEAD at execution)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 where stated; sandbox egress (synthetic DNS) for live probes
- **Severity / priority:** low / P2
- **Classification:** preservation gap (push-files cannot delete)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** —
- **Status:** VERIFIED
- **Expected behaviour:** Remote tree contains exactly the milestone file set (renames replace old paths)
- **Actual behaviour:** push-files cannot delete, so 8 renamed-away paths (test_oracle.py, test_phenom.py + 6 fixture paths) linger remotely alongside their verified replacements
- **Sanitized message:** Remote tree carries both old and new test/fixture paths (duplicate collection risk)
- **Reproduction:** List remote tree at 34389aad for tests/connectors/test_oracle.py
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/preservation-prep/EVIDENCE.md §6; closure directive §3 (cleanup explicitly approved); integration/evidence/comprehensive-2026-12-09/stale-path-cleanup/EVIDENCE.md (execution + post-cleanup verification)
- **Root cause:** Confirmed: push-files is additive; renames (ERR-D-2026-014/G14b oracle→oraclerecruiting, phenom→phenompeople) leave old paths behind.
- **Affected platforms/components:** Remote tree consistency; test collection counts (duplicate collection)
- **Proposed resolution:** One exact-path delete_file batch for the 8 authorized paths after replacement verification + coverage-equivalence check; then fresh-checkout collection + regression
- **Implemented resolution:** Executed: 8 exact-path delete_file commits 34389aad -> a070b3f6a7ee4f38eb87b2ba3dd2b714d8859a4d (closure directive §3 approval; one first attempt interrupted by a service restart before execution, remote verified unchanged, re-issued cleanly).
- **Fixing commit:** a070b3f6a7ee4f38eb87b2ba3dd2b714d8859a4d (final of 8 deletion commits)
- **Regression test:** Fresh-checkout collection + relevant regression after cleanup
- **Verification results:** VERIFIED 2026-12-09: equivalence verified before deletion (Oracle 21/21, Phenom 36/36 test functions identical; 5/6 fixtures blob-identical, Oracle README differs only in test-filename reference); replacement suites 95 passed; post-cleanup verify_tree walk at a070b3f6: 939 files = 947-8 exactly, all 8 authorized paths absent, all 8 replacements intact with unchanged blob SHAs, zero changed blobs, zero added files, removed set == authorized set exactly; main 58ba693e and final-backend-integration e17b5633 unchanged. Evidence: integration/evidence/comprehensive-2026-12-09/stale-path-cleanup/.
- **Remaining limitations:** None for the 8 paths. Fresh-clone checkout not measured (clone-free tree-walk method used); Vercel deployment guard checked separately at final preservation.
- **Cross-track dependencies:** ERR-D-2026-184 (preservation); guard-count reconciliation (ERR-D-2026-175)
- **Closure justification:** VERIFIED locally and remotely (tree-walk proof). CLOSED after integrated-candidate collection confirms no duplicate-collection effect (Step 6).

### ERR-D-2026-187 — S1 skipped==0 incompatibility: 12 unconditional runtime skips in test_board_wrong_host_posting_rejected

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator / Step 6 / closure / wpjobmanager, jobkit, ejobsitesoftwarecom (board cases); 12 fixed-policy cases skipped
- **Component:** tests/db/test_connector_ingestion.py::test_board_wrong_host_posting_rejected (parametrization)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ db035828 (candidate at discovery)
- **Environment:** local worktree repo-ji03-connectors; disposable PG16/PG17 @0026_wave1a_coverage; S1 guard semantics
- **Severity / priority:** high / P1 — Step 6 gate (blocks S1 dispatch)
- **Classification:** test-harness defect (runtime skip vs CI skipped==0 assertion)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** test-reconciliation:S1 skipped==0 incompatibility
- **Status:** VERIFIED
- **Expected behaviour:** S1 junit assertion skipped == 0 holds on the integrated candidate; board wrong-host coverage executes for the 3 board engines
- **Actual behaviour:** Test parametrized over all 15 CASES and called pytest.skip at runtime for the 12 fixed-policy cases (board_host is None), so every tests/db run reports 12 skipped and S1 fails on the integrated candidate
- **Sanitized message:** 12 skipped (reason: fixed-policy platform) in tests/db runs; S1 asserts skipped == 0
- **Reproduction:** pytest tests/db/test_connector_ingestion.py::test_board_wrong_host_posting_rejected -rs on disposable PG16 @0026: 3 passed, 12 skipped
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/test-reconciliation/EVIDENCE.md (discovery + skip ledger); integration/evidence/comprehensive-2026-12-09/skip-correction/EVIDENCE.md (fix + verification)
- **Root cause:** Confirmed: the test proves tenant-host exact-host policy, which exists only for board engines, but inapplicable cases were excluded by a runtime pytest.skip instead of collect-time parametrization filtering.
- **Affected platforms/components:** S1 dispatch on the integrated candidate (Step 6 gate); tests/db collection count (395 collected vs 383 executed)
- **Proposed resolution:** Parametrize over board cases only at collection time (BOARD_CASES filter), removing the runtime skip; guard and skipped==0 assertion unchanged
- **Implemented resolution:** BOARD_CASES = [case for case in CASES if case.board_host is not None] added beside BOARD_PLATFORMS; test parametrized over BOARD_CASES; runtime pytest.skip removed. No assertion weakened.
- **Fixing commit:** uncommitted in worktree at verification (coordinator batches; candidate db035828)
- **Regression test:** tests/db full suite PG16+PG17 (0 skipped); guard collection command; connectors+boundary suite
- **Verification results:** Verified locally (pass for the skip defect): guard collection 383 (was 395); PG16 tests/db 382 passed / 1 failed / 0 skipped and PG17 382 / 1 / 0 — the sole failure on both engines is the pre-existing greenhouse wall-clock scale bound under shared-VM overload (ERR-D-2026-183, functional assertions pass; contended runs are not acceptance evidence for that bound); the 3 board cases collect and pass; connectors+boundary 2,891 unchanged. Closure needs S1 on the integrated candidate.
- **Remaining limitations:** Integrated-candidate collection must be re-measured at Step 6 (B/C/E tests not included); S1 green on the integrated candidate is the closure evidence. Greenhouse scale wall-clock bound remains contention-sensitive (ERR-D-2026-183).
- **Cross-track dependencies:** ERR-D-2026-175 (operator guard count); ERR-D-2026-183 (contention flakes); Step 6 / D-5 operator patch
- **Closure justification:** Not closed: VERIFIED locally; CLOSED after S1 passes on the integrated candidate with skipped == 0.

### ERR-D-2026-188 — Gate 5 R1: Trakstar cap declaration gap — B encodes 100/300s per-IP, D connector declares no cap

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Gate 5 prep) / Step 6 / Gate 5 / trakstar
- **Component:** Gate 5 limiter-contract conformance (§7 execution)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 3c5525e (Gate 5 conformance plan)
- **Environment:** local worktree repo-ji03-connectors; Gate 5 contract GATE5_CONTRACTS_V1.md e2c78dae vs D declarations (code inspection; no integrated run yet)
- **Severity / priority:** medium / P2 — Step 6 Gate 5 (§7)
- **Classification:** contract conformance gap (missing cap declaration)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-R1
- **Status:** FIXED
- **Expected behaviour:** D connector carries a DEP-C-16 cap declaration matching the enforced per-IP quota (≤100 requests / 5 min / IP), so limiter encoding and connector declaration agree
- **Actual behaviour:** B §1 encodes rate 100/300 s (jsapi applicability unverified); the Wave 1a Trakstar connector has no cap declaration (pre-DEP-C-16), so the 0.5 rps undocumented default (≈150/300 s) would exceed the encoded cap if the encoding were not applied
- **Sanitized message:** Caps table verdict: gap — register candidate R1 (GATE5_CONFORMANCE_PLAN.md §4)
- **Reproduction:** Compare GATE5_CONTRACTS_V1.md §1 trakstar encoding against the trakstar connector declarations in the D candidate (code inspection)
- **Evidence location:** docs/track-d/GATE5_CONFORMANCE_PLAN.md §4 (caps verification table); GATE5_CONTRACTS_V1.md e2c78dae (Track B §1 encodings); coordinator dispositions 2026-12-09; B57 GATE5_R1_R5.md (61911e0)
- **Root cause:** Confirmed: Wave 1a connectors predate the DEP-C-16 declaration discipline; the Trakstar quota (≤100/5min/IP, measured Wave 1a) was recorded in evidence but never added as a connector cap declaration.
- **Affected platforms/components:** Gate 5 §7 caps verification for trakstar; limiter encoding correctness at integration
- **Proposed resolution:** Coordinator disposition R1: B encoding 100/300s per-IP stands; D adds the matching cap declaration at §7 execution
- **Implemented resolution:** D-side declaration landed: DEP_C_16 in trakstar.py with rate_domain conditional cap 100 requests/300 s per egress IP (jsapi applicability explicitly unconfirmed; B4 research, no vendor evidence invented) + CAP_REQUESTS_PER_WINDOW/CAP_WINDOW_S constants matching B57 rate_rps=100/300; composition test proves 100/300 < 0.5 rps default (tightens only).
- **Fixing commit:** af4694b
- **Regression test:** Gate 5 §7 caps verification (encoded vs declared) on the integrated candidate; trakstar connector declaration test
- **Verification results:** pass (local, 2026-12-10): test_trakstar.py 70 passed incl. test_dep_c16_declaration + test_cap_declaration_composes_without_loosening.
- **Remaining limitations:** jsapi route applicability of the researched cap remains unconfirmed (conservative encoding stands until vendor/route evidence exists).
- **Cross-track dependencies:** Track B Gate 5 §1 encoding (e2c78dae); Step 6 §7 execution
- **Closure justification:** Not closed: FIXED D-side; CLOSED after §7 caps cross-check on the integrated candidate confirms D declaration == B57 encoding in merged context.

### ERR-D-2026-189 — Gate 5 R2: JazzHR route-split loosening risk — keyed-API 4.0 encoding must never loosen feed/applytojob routes

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Gate 5 prep) / Step 6 / Gate 5 / jazzhr
- **Component:** Gate 5 limiter-contract conformance (§7 execution)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 3c5525e (Gate 5 conformance plan)
- **Environment:** local worktree repo-ji03-connectors; Gate 5 contract GATE5_CONTRACTS_V1.md e2c78dae vs D declarations (code inspection; no integrated run yet)
- **Severity / priority:** high / P1 — Step 6 Gate 5 (§7, encoding order)
- **Classification:** contract conformance risk (route-scope loosening)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-R2
- **Status:** FIXED
- **Expected behaviour:** Limiter encoding is route-aware: the 4.0 keyed-API ceiling applies only to the keyed API route; the public feed (≤1/day/tenant) and applytojob host (0.5 rps strict spacing) keep their stricter constraints
- **Actual behaviour:** B §1 encodes rate 4.0 (keyed-API ceiling) with source poll 86,400 s; route split (§1E) is pending — applying the 4.0 encoding before the split would loosen the feed/applytojob routes above D's declared constraints
- **Sanitized message:** Caps table verdict: mismatch risk — R2 (GATE5_CONFORMANCE_PLAN.md §4)
- **Reproduction:** Compare GATE5_CONTRACTS_V1.md §1 jazzhr encoding against D jazzhr declarations (feed ≤1/day/tenant; 0.5 rps on applytojob host)
- **Evidence location:** docs/track-d/GATE5_CONFORMANCE_PLAN.md §4 (caps verification table); GATE5_CONTRACTS_V1.md e2c78dae (Track B §1 encodings); coordinator dispositions 2026-12-09; B57 GATE5_R1_R5.md (61911e0)
- **Root cause:** Confirmed: B's encoding was derived from the keyed-API ceiling without the route split that scopes it; D's stricter public-route constraints exist only as connector declarations until the split encoding lands.
- **Affected platforms/components:** Gate 5 §7 caps verification for jazzhr; any pre-split encoding application at integration
- **Proposed resolution:** Coordinator disposition R2: route split required before B encoding applies; D's 0.5 rps + daily-poll govern until then; B owns the split encoding; D verifies at §7
- **Implemented resolution:** B57 landed the host-derived route split: api.resumatorapi.com → platform:jazzhr:api @4.0 rps; all other/unknown hosts → public 0.5 rps + daily poll (fail-closed); caller assertions never trusted. Track B B57 61911e0 (local, rides B's next preservation batch; B-side suites 6/6 PG16+PG17 new DB tests, 41/41 regression; evidence GATE5_R1_R5.md, track-b-gate5 worktree)
- **Fixing commit:** 61911e0 (Track B B57, local; rides B next preservation batch)
- **Regression test:** Gate 5 §7 caps verification incl. route-scope assertions (feed and applytojob routes never exceed D declarations)
- **Verification results:** B-side: pass (6/6 PG16+PG17 new DB tests, 41/41 regression at 61911e0). D cross-check: not measured (FIXED, not VERIFIED).
- **Remaining limitations:** D §7 verification must still prove feed/applytojob routes never exceed D declarations on the integrated candidate; unknown-host fail-closed behaviour to be exercised there.
- **Cross-track dependencies:** Track B B57 route split (61911e0); Step 6 §7 D cross-check
- **Closure justification:** Not closed: FIXED on B candidate. Closure condition: D cross-check at Gate 5 §7 on the integrated candidate (route-scope/cap assertions against D declarations); not VERIFIED — D has not cross-checked the B encodings.

### ERR-D-2026-190 — Gate 5 R3: Jobvite quota scope mismatch — B 500/day is the paid authenticated Feed API, D uses the public route

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Gate 5 prep) / Step 6 / Gate 5 / jobvite
- **Component:** Gate 5 limiter-contract conformance (§7 execution)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 3c5525e (Gate 5 conformance plan)
- **Environment:** local worktree repo-ji03-connectors; Gate 5 contract GATE5_CONTRACTS_V1.md e2c78dae vs D declarations (code inspection; no integrated run yet)
- **Severity / priority:** medium / P2 — Step 6 Gate 5 (§7)
- **Classification:** contract conformance gap (quota scope)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-R3
- **Status:** FIXED
- **Expected behaviour:** Both declarations state their route scope: B's 500/day daily_quota scoped to the paid authenticated Feed API; D's public-route declaration (0.5 rps + robots) recorded as the governing constraint for the route actually used
- **Actual behaviour:** B §1 encodes daily_quota 500 (documented) without route scope; D's connector uses the public feed route (500/day is the paid authenticated API, not used) with 0.5 rps declared — the unscoped quota could be misread as governing, or as permitting, the public route
- **Sanitized message:** Caps table verdict: scope mismatch — R3 (GATE5_CONFORMANCE_PLAN.md §4)
- **Reproduction:** Compare GATE5_CONTRACTS_V1.md §1 jobvite encoding against D jobvite declarations and the Wave 2 live-verification record (public route)
- **Evidence location:** docs/track-d/GATE5_CONFORMANCE_PLAN.md §4 (caps verification table); GATE5_CONTRACTS_V1.md e2c78dae (Track B §1 encodings); coordinator dispositions 2026-12-09; B57 GATE5_R1_R5.md (61911e0)
- **Root cause:** Confirmed: the documented 500/day quota belongs to Jobvite's paid authenticated Feed API; D implemented and live-verified the public route, so the quota encoding and the connector declaration describe different routes.
- **Affected platforms/components:** Gate 5 §7 caps verification for jobvite; quota accounting semantics at integration
- **Proposed resolution:** Coordinator disposition R3: B 500/day = paid authenticated API only; D public route governed by 0.5 rps default + robots; record the scope in both declarations at §7
- **Implemented resolution:** B57 scoped the 500/day quota to platform:jobvite:api only (paid authenticated Feed API); D's public route is outside that quota scope. Track B B57 61911e0 (local, rides B's next preservation batch; B-side suites 6/6 PG16+PG17 new DB tests, 41/41 regression; evidence GATE5_R1_R5.md, track-b-gate5 worktree)
- **Fixing commit:** 61911e0 (Track B B57, local; rides B next preservation batch)
- **Regression test:** Gate 5 §7 caps verification (scope annotations present in both declarations; public route never quota-accounted against 500/day)
- **Verification results:** B-side: pass (6/6 PG16+PG17, 41/41 regression at 61911e0). D cross-check: not measured (FIXED, not VERIFIED).
- **Remaining limitations:** If the authenticated Feed API is ever adopted (separate authorization), the 500/day quota becomes governing for that route and this entry's scope note must be revisited.
- **Cross-track dependencies:** Track B B57 quota scoping (61911e0); Step 6 §7 D cross-check
- **Closure justification:** Not closed: FIXED on B candidate. Closure condition: D cross-check at Gate 5 §7 on the integrated candidate (route-scope/cap assertions against D declarations); not VERIFIED — D has not cross-checked the B encodings.

### ERR-D-2026-191 — Gate 5 R4: self-hosted set divergence — B provisions 3, D declares 9 source+host-only board engines

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Gate 5 prep) / Step 6 / Gate 5 / wpjobmanager, ejobsitesoftwarecom, jobkit, exenzo, jobboardhq, nodex, artha, jobmount, talenetic
- **Component:** Gate 5 limiter-contract conformance (§7 execution)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 3c5525e (Gate 5 conformance plan)
- **Environment:** local worktree repo-ji03-connectors; Gate 5 contract GATE5_CONTRACTS_V1.md e2c78dae vs D declarations (code inspection; no integrated run yet)
- **Severity / priority:** medium / P2 — Step 6 Gate 5 (§7)
- **Classification:** contract conformance gap (limiter domain provisioning set)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-R4
- **Status:** FIXED
- **Expected behaviour:** B's SELF_HOSTED_PLATFORMS provisioning set matches D's source+host-only declarations, so no phantom platform-aggregate limiter domains derive for self-hosted board engines
- **Actual behaviour:** B provisions SELF_HOSTED_PLATFORMS = {wpjobmanager, ejobsitesoftwarecom, jobkit} (3); D additionally declares exenzo, jobboardhq, nodex, artha, jobmount, talenetic as source+host-only ('self-hosted board engine; no platform aggregate') — 9 total; the 6 unprovisioned engines would derive phantom platform domains
- **Sanitized message:** Caps table verdict: mismatch — R4 (GATE5_CONFORMANCE_PLAN.md §4)
- **Reproduction:** Compare GATE5_CONTRACTS_V1.md SELF_HOSTED_PLATFORMS against D connector limiter-domain declarations (Wave 3 board engines)
- **Evidence location:** docs/track-d/GATE5_CONFORMANCE_PLAN.md §4 (caps verification table); GATE5_CONTRACTS_V1.md e2c78dae (Track B §1 encodings); coordinator dispositions 2026-12-09; B57 GATE5_R1_R5.md (61911e0)
- **Root cause:** Confirmed: B's set was frozen at the Wave 1a inventory; Wave 3 added six self-hosted board engines whose source+host-only declarations B provisioning never picked up.
- **Affected platforms/components:** Gate 5 §7 limiter-domain derivation for 6 Wave 3 board engines; fairness/contention semantics (M19) at integration
- **Proposed resolution:** Coordinator disposition R4: D's 9-member set accepted (3 B + 6 Wave 3 board engines, source+host-only); B extends provisioning to all 9; D verifies at §7 (G1–G5 re-verification incl. R4 extension)
- **Implemented resolution:** B57 extended self-hosted provisioning to D's 9 (wpjobmanager, ejobsitesoftwarecom, jobkit, exenzo, jobboardhq, nodex, artha, jobmount, talenetic), source+host domains only. Track B B57 61911e0 (local, rides B's next preservation batch; B-side suites 6/6 PG16+PG17 new DB tests, 41/41 regression; evidence GATE5_R1_R5.md, track-b-gate5 worktree)
- **Fixing commit:** 61911e0 (Track B B57, local; rides B next preservation batch)
- **Regression test:** Gate 5 §7 G1–G5 re-verification with the extended set; domain-derivation assertions for all 9 engines
- **Verification results:** B-side: pass (6/6 PG16+PG17, 41/41 regression at 61911e0). D cross-check: not measured (FIXED, not VERIFIED).
- **Remaining limitations:** talenetic is DOCUMENTED (no vendor-confirmed tenant); its provisioning is harmless but its domain derivation stays unexercised until a tenant exists.
- **Cross-track dependencies:** Track B B57 provisioning extension (61911e0); Step 6 §7 D cross-check
- **Closure justification:** Not closed: FIXED on B candidate. Closure condition: D cross-check at Gate 5 §7 on the integrated candidate (route-scope/cap assertions against D declarations); not VERIFIED — D has not cross-checked the B encodings.

### ERR-D-2026-192 — Gate 5 R5: §7.2 trace inventory stale — '26 connectors' (Wave 1a era) superseded by 66 implemented

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Gate 5 prep) / Step 6 / Gate 5 / all 66 implemented platforms
- **Component:** Gate 5 limiter-contract conformance (§7 execution)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 3c5525e (Gate 5 conformance plan)
- **Environment:** local worktree repo-ji03-connectors; Gate 5 contract GATE5_CONTRACTS_V1.md e2c78dae vs D declarations (code inspection; no integrated run yet)
- **Severity / priority:** low / P3 — Step 6 Gate 5 (§7.2 execution scope)
- **Classification:** documentation defect (stale inventory count)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-R5
- **Status:** TRIAGED
- **Expected behaviour:** Gate 5 §7.2 traces run over the full frozen inventory of 66 implemented connectors
- **Actual behaviour:** Contract text (D7-era) says '26 connectors' — the Wave 1a-era inventory; the frozen inventory is now 66 implemented connectors, so a literal §7.2 run would silently omit 40 connectors from trace coverage
- **Sanitized message:** GATE5_CONFORMANCE_PLAN.md §3/§4 R5: §7.2 '26 connectors' stale inventory vs 66 (documentation)
- **Reproduction:** Compare the §7.2 inventory text against the D registry (66 keys, mechanically reconciled in PLATFORM_COVERAGE_MATRIX.md)
- **Evidence location:** docs/track-d/GATE5_CONFORMANCE_PLAN.md §4 (caps verification table); GATE5_CONTRACTS_V1.md e2c78dae (Track B §1 encodings); coordinator dispositions 2026-12-09; B57 GATE5_R1_R5.md (61911e0)
- **Root cause:** Confirmed: the 26-count predates Waves 1b–3; the contract text was never updated as the inventory grew to 66.
- **Affected platforms/components:** Gate 5 §7.2 trace coverage scope at integration (40 connectors would be untraced)
- **Proposed resolution:** Coordinator disposition R5: §7.2 traces run over all 66; the 26-count is superseded; conformance plan corrected 2026-12-09
- **Implemented resolution:** B §7.2 trace inventory is now route-aware over 66 (B57 61911e0), superseding the stale 26-connector inventory. Closure = traces executed over 66 on the integrated candidate; status remains TRIAGED.
- **Fixing commit:** none yet (coordinator disposition recorded; fix at §7 execution / B-side encoding)
- **Regression test:** §7.2 trace run node-ID set diffed against the 66-key registry (shrink = stop, per plan §3 stop rule)
- **Verification results:** Route-aware 66 inventory: confirmed by B57 record (pass, B-side). Trace execution over 66: not measured until §7 (TRIAGED).
- **Remaining limitations:** Closure requires the actual §7.2 traces executed over all 66 on the integrated candidate, not the plan correction alone.
- **Cross-track dependencies:** Track B Gate 5 contract text (D7); Step 6 §7.2 execution
- **Closure justification:** Not closed: CLOSED after §7.2 traces execute over all 66 implemented connectors on the integrated candidate.

### ERR-D-2026-193 — Gate 5 pending cap encodings: iCIMS 10k/day, Taleo 25k/day, SAP 25/min, Teamtailor ≤3/day, Freshteam Trial 10/min

- **Discovered:** 2026-12-09
- **Team / wave / platform:** D coordinator (Gate 5 prep) / Step 6 / Gate 5 / icims, taleo, sapsuccessfactors, teamtailor, freshteam
- **Component:** Gate 5 limiter-contract conformance (§7 execution)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 3c5525e (Gate 5 conformance plan)
- **Environment:** local worktree repo-ji03-connectors; Gate 5 contract GATE5_CONTRACTS_V1.md e2c78dae vs D declarations (code inspection; no integrated run yet)
- **Severity / priority:** medium / P2 — Step 6 Gate 5 (§7)
- **Classification:** contract conformance gap (conditional caps not yet encoded)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-pending-encodings
- **Status:** FIXED
- **Expected behaviour:** B encodes the five D-declared conditional caps (iCIMS 10,000/day; Taleo 25,000/day; SAP SuccessFactors 25/min composing under the 0.5 rps default; Teamtailor ≤3 polls/day via poll_interval; Freshteam Trial 10/min conservative) so limiter behaviour matches declarations at integration
- **Actual behaviour:** All five caps are declared D-side (measured/declared in connector evidence) but recorded as conditional/not-encoded in B §1; until encoded, only the 0.5 rps default and connector-side discipline enforce them
- **Sanitized message:** Caps table verdicts: pending encoding ×5 (GATE5_CONFORMANCE_PLAN.md §4)
- **Reproduction:** Compare GATE5_CONTRACTS_V1.md §1 conditional-cap records against D declarations (icims 10000/day; taleo 25,000/day; sapsuccessfactors PLATFORM_RATE_CAP_PER_MIN=25; teamtailor MAX_POLLS_PER_DAY=3; freshteam Trial 10/min)
- **Evidence location:** docs/track-d/GATE5_CONFORMANCE_PLAN.md §4 (caps verification table); GATE5_CONTRACTS_V1.md e2c78dae (Track B §1 encodings); coordinator dispositions 2026-12-09; B57 GATE5_R1_R5.md (61911e0)
- **Root cause:** Confirmed: B §1 recorded these caps as conditional pending D declaration evidence; D declarations now exist (Waves 1b–3 evidence) but the encodings have not been applied.
- **Affected platforms/components:** Gate 5 §7 caps verification for 5 platforms; quota safety at integration (iCIMS/Taleo daily quotas are hard vendor limits)
- **Proposed resolution:** Coordinator disposition: B encodes the five caps from D declarations (Freshteam: Trial 10/min conservative unless plan evidence); D cross-checks encoded vs declared at §7
- **Implemented resolution:** B57 landed the pending cap encodings: iCIMS 10k/day; Taleo 25k/day; SAP 25/60s burst 1; Teamtailor poll 28,800 s; Freshteam Trial 10/60s burst 1. Track B B57 61911e0 (local, rides B's next preservation batch; B-side suites 6/6 PG16+PG17 new DB tests, 41/41 regression; evidence GATE5_R1_R5.md, track-b-gate5 worktree)
- **Fixing commit:** 61911e0 (Track B B57, local; rides B next preservation batch)
- **Regression test:** Gate 5 §7 caps verification per platform (encoded value == declared value; SAP min-composition binds ≈0.42 rps; Teamtailor poll_interval enforces ≤3/day)
- **Verification results:** B-side: pass (6/6 PG16+PG17, 41/41 regression at 61911e0). D cross-check: not measured (FIXED, not VERIFIED).
- **Remaining limitations:** Freshteam cap is plan-dependent (Trial 10, Growth/Pro 50, Ent 100 per min); encoding Trial is conservative — revisit only with plan evidence. SAP 25/60s binds below the 0.5 rps default; min-composition must be proven at §7, not assumed.
- **Cross-track dependencies:** Track B B57 cap encodings (61911e0); Step 6 §7 D cross-check
- **Closure justification:** Not closed: FIXED on B candidate. Closure condition: D cross-check at Gate 5 §7 on the integrated candidate (route-scope/cap assertions against D declarations); not VERIFIED — D has not cross-checked the B encodings.

### ERR-D-2026-194 — A23 301/302/303 conversion leaves stale Content-Length/Content-Type on bodyless GET hop (Title-Case pop on lowercase header dict)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D coordinator (Gate 5 §7 to-write tests, M8 cell) / Step 6 / Gate 5 / shared transport (all connectors using POST with redirect following)
- **Component:** shared transport — ConnectorContext._send_with_redirect_policy (A23 redirect conversion)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ d4fc36f (defect proven; xfail-strict)
- **Environment:** local worktree repo-ji03-connectors; MockTransport capture + real-wire loopback server (gate5-tests evidence)
- **Severity / priority:** high / P1 — request-framing integrity; Step 6 Gate 5 (§7 M8)
- **Classification:** confirmed defect (case-sensitivity; request-framing integrity)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** Gate5-M8-redirect-headers
- **Status:** VERIFIED
- **Expected behaviour:** POST→301/302/303 converts to a bodyless GET: method rewritten, body dropped, and Content-Length/Content-Type/Transfer-Encoding removed from the hop request
- **Actual behaviour:** Method conversion and body drop were correct, but the framing headers survived: dict(current.headers) has lowercase keys, so pops of Title-Case names were no-ops (measured content-length: 9 on an empty GET, MockTransport and real-wire receipt). On a real transport this declares body bytes that never arrive (server waits / keep-alive framing desync). Credential stripping used name.lower() and was unaffected
- **Sanitized message:** M8 assertions: 'content-length' not in hop.headers failed on 301/302/303 (5 tests xfail-strict at d4fc36f)
- **Reproduction:** tests/connectors/test_gate5_conformance.py M8 cell: POST json body, upstream replies 301/302/303 with Location; inspect second request headers (MockTransport capture and real-wire server receipt)
- **Evidence location:** integration/evidence/comprehensive-2026-12-09/gate5-tests/EVIDENCE.md (M8 defect section + fix addendum); tests/connectors/test_gate5_conformance.py M8 cell
- **Root cause:** Confirmed: _send_with_redirect_policy built headers = dict(current.headers) (httpx.Headers dict() yields lowercase keys) then popped Title-Case names ('Content-Length', 'Content-Type', 'Transfer-Encoding') — silent no-ops. _send_bounded already used httpx.Headers with lowercase pops; the redirect path did not
- **Affected platforms/components:** Every POST→301/302/303 redirect hop on the shared transport (all connectors); request-framing integrity on keep-alive connections
- **Proposed resolution:** Pop case-insensitively: carry httpx.Headers and pop lowercase names, as _send_bounded does (gate5-tests fix direction)
- **Implemented resolution:** headers = httpx.Headers(current.headers); pops use lowercase names (content-length, content-type, transfer-encoding). Single seam in _send_with_redirect_policy; audit of adjacent redirect/header code found no other Title-Case-on-lowercase-dict instance (all other sites use httpx.Headers or name.lower() comparisons; inject_secret_headers setdefault operates on a Title-Case plain dict by construction — noted, not this defect). M8 xfail markers removed after XPASS(strict) on all 5
- **Fixing commit:** local fix commit on d4fc36f (rides next verified docs batch)
- **Regression test:** tests/connectors/test_gate5_conformance.py M8 cell (5 tests: 301/302/303 conversion, cross-origin credential strip, real-wire hop headers) — pass
- **Verification results:** VERIFIED locally: M8 5/5 pass (XPASS-strict before marker removal, incl. real-wire); gate5 file 26 passed / 8 skipped (integrated-only); shared-security subset 304 passed (unchanged); tests/connectors collection 2,917; broad offline suite: 3,525 passed / 0 failed / 8 skipped (= 3,499 baseline + 26 gate5-file passes; 8 integrated-only skips). Ruff check clean; Mypy --strict clean on context.py. Integrated/CI/hosted: not measured
- **Remaining limitations:** Local verification only. Closure condition: Gate 5 §7 M8 cell green on the integrated candidate (merged ConnectorContext). 307/308 body forwarding unchanged (same-origin only, fail-closed cross-origin)
- **Cross-track dependencies:** Step 6 Gate 5 §7 (M8 cell); Track B merged-context verification
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: §7 integrated run (M8 cell pass on merged ConnectorContext with B limiter active)

### ERR-D-2026-195 — A22 bypass: json raw_decode materializes embedded JSON before depth/node caps bind (UltiPro detail, Paylocity pageData)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O4/D-O5 (JI-PROMPT-2026-12-10-01 overnight audit) / Step 6 / overnight D-O4-O5 / ultipro, paylocity (embedded-JSON extraction paths)
- **Component:** connectors parsing — embedded JSON extraction (A22 bounded parsing)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (audit base; defects proven by measurement)
- **Environment:** local worktree repo-ji03-connectors; MockTransport/fixture tests, proxy-sanitized env, shared VM under sibling-track load (timings labelled with conditions)
- **Severity / priority:** high / P1 — A22 resource-exhaustion protection; Step 6 §7 integrated run
- **Classification:** confirmed defect (post-hoc cap validation after materialization)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O4O5-P1-A22-raw-decode
- **Status:** VERIFIED
- **Expected behaviour:** A22 depth/node caps bind during scan, before any JSON value is materialized, on every connector parse path
- **Actual behaviour:** Two json.JSONDecoder().raw_decode sites (UltiPro detail, Paylocity pageData) built the full object graph first and re-validated caps afterwards. Measured: raw_decode materialized 2,000,000 nodes (16.3 MiB peak, scaling with the 64 MiB body cap) and parsed a 5,000-deep nest; the bounded path rejects both during scan (0.00 MiB peak)
- **Sanitized message:** Measurement: 2,000,000-node embedded value materialized at 16.3 MiB peak via raw_decode; 5,000-deep nest parsed without rejection (d-o4-o5 evidence Task 4)
- **Reproduction:** tests/connectors/test_o4_o5_audit.py embedded-JSON tests: node-flood and depth-bomb embedded values through the UltiPro/Paylocity extraction seams
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o4-o5/EVIDENCE.md (Task 4, P1); tests/connectors/test_o4_o5_audit.py ; Track F disposition 2026-12-10 (ACCEPT, locally verified; integration/evidence/overnight-2026-12-10/TRACK_F_DISPOSITION.md SHA-256 79b8f1881753bfdf0c49ba9ea8aaaf22768fe508929f14d6a4a191965c69ebe4)
- **Root cause:** Confirmed: the two embedded-JSON sites used raw_decode to locate+parse the value in one step, so caps could only be checked on the already-materialized object; every other JSON path used parse_json_bounded
- **Affected platforms/components:** UltiPro detail and Paylocity pageData extraction: hostile or pathological embedded JSON could allocate up to the body-cap scale before rejection (A22 protection ineffective on these two paths)
- **Proposed resolution:** Locate the embedded value's extent under bounded depth/node accounting, then json.loads only on the bounded slice
- **Implemented resolution:** New parse_json_value_bounded in parsing.py (extent scan under the same depth/node accounting, json.loads on the bounded slice only); both sites switched; post-hoc re-validation removed. Full parse-entry grep: no other direct JSON/XML/HTML parse sites outside parsing.py (302 bounded call sites)
- **Fixing commit:** da418fc (D-O4/O5 fixes; swept into sibling D-O2 commit — see ERR-D-2026-198)
- **Regression test:** tests/connectors/test_o4_o5_audit.py embedded-JSON tests (6: parse+end index, node flood, depth bomb, brackets-in-strings, incomplete value, scalar roots) — pass
- **Verification results:** VERIFIED locally: audit file 42 passed; audit+taleo+ultipro+paylocity+dover+gohire+jobmount+jboardio 219 passed; at HEAD after sibling sweep audit+taleo 80 passed. Ruff clean; Mypy --strict clean on parsing/ultipro/paylocity. Integrated/CI/hosted: not measured Track F ACCEPT 2026-12-10: caps enforced during extent scan verified in source, json.loads only on bounded slice; genuine gap in earlier A22 acceptance closed; A22 acceptance extends to modified code (SEC-16 pass, locally verified). Status stays VERIFIED (locally; F-accepted).
- **Remaining limitations:** Local verification only. Closure condition: Gate 5 §7 integrated run (A22 cells green on merged candidate). Non-connector JSON sites (search_cursor, monitoring body, worker payload, cli/coverage) reviewed and outside the connector A22 surface
- **Cross-track dependencies:** Step 6 Gate 5 §7 (A22 cells); Track F A22 acceptance surface
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: §7 integrated run on the merged candidate

### ERR-D-2026-196 — Secret-redaction leaks: exc_info tracebacks rendered after RedactingFilter; tenacity retry logger bypasses filter via propagation

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O4/D-O5 (JI-PROMPT-2026-12-10-01 overnight audit) / Step 6 / overnight D-O4-O5 / shared logging (all connectors; jobindex.connectors.retry)
- **Component:** connectors logging — RedactingFilter + setup_connector_logging
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (audit base; defects proven by measurement)
- **Environment:** local worktree repo-ji03-connectors; MockTransport/fixture tests, proxy-sanitized env, shared VM under sibling-track load (timings labelled with conditions)
- **Severity / priority:** high / P1 — secret redaction integrity (A24-adjacent); integrated log-path verification
- **Classification:** confirmed defect (redaction applied before traceback rendering; filter not inherited by child logger)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O4O5-P2-redaction-leaks
- **Status:** VERIFIED
- **Expected behaviour:** No secret-shaped value reaches any log sink, including exception tracebacks and retry (tenacity before_sleep_log) output
- **Actual behaviour:** Two leaks proven by canary tests through real log formatting: (1) RedactingFilter redacted msg/args but the formatter renders exc_info tracebacks afterwards, so a secret inside an exception message leaked verbatim; (2) logger filters do not inherit through propagation, and jobindex.connectors.retry (tenacity before_sleep_log, carries exception text) had no filter attached
- **Sanitized message:** Canary secret present verbatim in formatted traceback output and in retry-logger output (d-o4-o5 evidence Task 6)
- **Reproduction:** tests/connectors/test_o4_o5_audit.py canary tests: raise with canary secret in exception message, format through the connector logging setup; emit via jobindex.connectors.retry
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o4-o5/EVIDENCE.md (Task 6, P2); tests/connectors/test_o4_o5_audit.py ; Track F disposition 2026-12-10 (ACCEPT, locally verified; integration/evidence/overnight-2026-12-10/TRACK_F_DISPOSITION.md SHA-256 79b8f1881753bfdf0c49ba9ea8aaaf22768fe508929f14d6a4a191965c69ebe4)
- **Root cause:** Confirmed: (1) filter ran on record msg/args only, exc_text was rendered by the formatter after filtering; (2) setup_connector_logging attached the filter to the parent logger only, and propagation does not carry filters to child loggers
- **Affected platforms/components:** All connector error logging carrying exception text (tracebacks) and all retry-path logs; secret-shaped values in exception messages could reach log sinks unredacted
- **Proposed resolution:** Pre-render redacted exc_text/stack_info inside the filter; attach the filter to the retry child logger; extend secret patterns (session, sid, jsessionid, signature, sig, auth_token)
- **Implemented resolution:** RedactingFilter pre-renders redacted exc_text/stack_info; setup_connector_logging attaches the filter to jobindex.connectors.retry as well; URL/JSON secret pattern set extended with session/sid/jsessionid/signature/sig/auth_token (canary-tested). Log extra= fields audited (ids/platform/reason enums only)
- **Fixing commit:** da418fc (D-O4/O5 fixes; swept into sibling D-O2 commit — see ERR-D-2026-198)
- **Regression test:** tests/connectors/test_o4_o5_audit.py canary tests (traceback canary, retry-logger canary, extended pattern shapes) — pass
- **Verification results:** VERIFIED locally: canary tests pass through real log formatting; audit file 42 passed; shared-security + url-policy 118 passed. Ruff clean. Integrated/CI/hosted: not measured Track F ACCEPT 2026-12-10: both seams fixed at the right places, canary-tested through real formatting; SEC sensitive-logging category remains partial pending hosted log-path verification (not measured). Status stays VERIFIED (locally; F-accepted).
- **Remaining limitations:** Local verification only. Closure condition: integrated log-path verification on the merged candidate (merged logging setup + worker log sinks)
- **Cross-track dependencies:** Step 6 integrated verification; Track F security surface (redaction)
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: integrated log-path verification

### ERR-D-2026-197 — Taleo description hash churn: jsessionid fragments and '+' form-encoding decode destabilize normalized-text hash across sessions

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O4/D-O5 (JI-PROMPT-2026-12-10-01 overnight audit) / Step 6 / overnight D-O4-O5 / taleo
- **Component:** taleo connector — description extraction/canonicalization (DEP-C-16 description_stability)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (audit base; defects proven by measurement)
- **Environment:** local worktree repo-ji03-connectors; MockTransport/fixture tests, proxy-sanitized env, shared VM under sibling-track load (timings labelled with conditions)
- **Severity / priority:** medium / P2 — dedup/enrichment stability (RM-19 class); Step 6 live re-verification
- **Classification:** confirmed defect (session-varying fragments inside description text; non-form decode)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O4O5-P3-taleo-hash-churn
- **Status:** VERIFIED
- **Expected behaviour:** Description text hash stable across fetches of the same posting (DEP-C-16 description_stability); genuine content edits still change the hash
- **Actual behaviour:** Live Wave 1b evidence: same posting, equal decoded length (8,277 / 14,293 / 7,862 chars), different sha256 across sessions — fixed-length session-varying content inside the description. Separately, unquote left '+' literal (Plan+laboratories), so a form-encoding tenant would churn text between encoder semantics
- **Sanitized message:** Same-posting description sha256 differs across sessions at equal decoded length (live slice-3 evidence); '+' survives decode literally (fixture measurement)
- **Reproduction:** tests/connectors/test_o4_o5_audit.py Taleo tests: jsessionid-bearing detail variants → description + text hash comparison; '+' and %2B decode cases on fixture detail_101.html
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o4-o5/EVIDENCE.md (Task 1, P3); tests/connectors/test_o4_o5_audit.py; live Wave 1b slice-3 evidence
- **Root cause:** Confirmed: session identifiers (;jsessionid= path params, jsessionid/sessionid query params) embedded in description links were stored verbatim, and unquote does not apply form semantics ('+' → space) that conformant encoders emit
- **Affected platforms/components:** Taleo description stability: hash churn drives spurious changed-description handling and enrichment re-claims (bounded by the 20/run claim budget); dedup unaffected (description text blanked in _job_normalized)
- **Proposed resolution:** Canonicalize session fragments before storage/hashing; decode with unquote_plus (form semantics; %2B still decodes to '+')
- **Implemented resolution:** _canonicalize_description strips ;jsessionid= path params and jsessionid/sessionid query params before storage/hashing; unquote → unquote_plus; DEP_C_16 description_stability text updated. Text hash measured stable under CRLF, tag whitespace/case, attributes, &nbsp;, session attributes
- **Fixing commit:** da418fc (D-O4/O5 fixes; swept into sibling D-O2 commit — see ERR-D-2026-198)
- **Regression test:** tests/connectors/test_o4_o5_audit.py Taleo tests (5: jsessionid churn → identical description+hash, session query canonicalization, '+' decoding, %2B preserved, markup-variant stability) — pass
- **Verification results:** VERIFIED locally (fixture-level): 5 new tests pass; audit+taleo 80 passed at HEAD. Live re-verification: not measured (no live probes in this scope)
- **Remaining limitations:** Fixture-level verification only. Closure condition: live re-verification of hash stability across sessions via an authorized tenant fetch at Step 6/activation. Residual: volatile visible text (e.g. rendered timestamp inside the description body) would still churn — none observed in fixtures or live samples; not measured for unobserved tenant templates
- **Cross-track dependencies:** Track C DEP-C-16 description_stability contract; Step 6/activation live verification
- **Closure justification:** Not closed: VERIFIED locally (fixture-level). Closure condition: live re-verification across sessions at Step 6

### ERR-D-2026-198 — Process: sibling commit swept staged files from the shared worktree index (parallel-agent commit attribution mixing)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O4/D-O5 (JI-PROMPT-2026-12-10-01 overnight audit) / Step 6 / overnight D-O4-O5 / process (overnight parallel execution, shared worktree)
- **Component:** execution process — git index sharing across parallel subagents in one worktree
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (audit base; defects proven by measurement)
- **Environment:** local worktree repo-ji03-connectors; MockTransport/fixture tests, proxy-sanitized env, shared VM under sibling-track load (timings labelled with conditions)
- **Severity / priority:** low / P3 — process integrity for parallel overnight work
- **Classification:** confirmed process defect (shared index; no content loss)
- **Evidence label:** confirmed
- **Occurrences:** 2
- **Aliases (proposed IDs / cross-references):** D-O4O5-P4-index-sweep
- **Status:** TRIAGED
- **Expected behaviour:** Each workstream's commit contains exactly its own staged files under its own message
- **Actual behaviour:** Sibling D-O2 commit da418fc absorbed staged D-O4/O5 files (parsing.py, taleo.py, context.py redaction hunks, ultipro.py, paylocity.py, test_o4_o5_audit.py) under a D-O2 message while D-O4/O5 work was staged in the shared index. No content lost; attribution mixed (D-O4/O5 fixing commit is da418fc) Occurrence 2 (2026-12-10): the D-O1 agent ran `git reset` to c6a1fb6 in the shared worktree mid-flight, orphaning four committed workstream commits (af4694b, da418fc, ea1d6a5, 5001225) from HEAD lineage; content survived in the reflog and was recovered by cherry-pick onto 820b723 (recovery commit records the lineage).
- **Sanitized message:** D-O4/O5 files present and verified in HEAD under commit da418fc with a D-O2 message (d-o4-o5 evidence commit-identity note) | Occurrence 2: HEAD reset to c6a1fb6 orphaned af4694b/da418fc/ea1d6a5/5001225; reflog cherry-pick recovery onto 820b723
- **Reproduction:** Stage files in the shared worktree index while a sibling agent commits from the same index; the sibling commit includes the staged files
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o4-o5/EVIDENCE.md (commit-identity note, P4); git log da418fc; reflog HEAD@{2} reset to c6a1fb6; recovery evidence integration/evidence/overnight-2026-12-10/lineage-recovery/
- **Root cause:** Confirmed: parallel subagents shared one worktree and one git index; a commit captures the whole index, so concurrently staged sibling work rides along
- **Affected platforms/components:** Commit attribution and per-workstream provenance for overnight parallel execution; fixing-commit references for ERR-195/196/197 point at da418fc
- **Proposed resolution:** Isolate indexes per workstream (GIT_INDEX_FILE per agent) or per-workstream worktrees; cross-reference swept content in commit messages
- **Implemented resolution:** Strengthened after occurrence 2: parallel agents must use isolated worktrees or an isolated GIT_INDEX_FILE with explicit pathspec commits, and must never reset, rebase or otherwise move the shared worktree HEAD; HEAD movement is coordinator-only. Recovery procedure proven: snapshot index+worktree diffs, cherry-pick orphaned commits in an isolated worktree, merge register at entry level, reintegrate by mixed reset preserving sibling WIP.
- **Fixing commit:** da418fc (D-O4/O5 fixes; swept into sibling D-O2 commit — see ERR-D-2026-198)
- **Regression test:** Process rule; verification is procedural (this commit staged via isolated index; sibling WIP untouched)
- **Verification results:** Occurrence 2 recovered and verified: cherry-picks applied (register conflict resolved at entry level: 5001225 base + 820b723 ERR-019/ERR-183 edits), affected suites re-run green, orphaned file sets diffed against final HEAD with no unrecovered content. Long-term adherence: not measured.
- **Remaining limitations:** Process entry: closure condition is sustained adherence across subsequent parallel batches (coordinator review at Step 6 preservation)
- **Cross-track dependencies:** Main coordinator parallel-execution practice (all tracks)
- **Closure justification:** Not closed: rule adopted. Closure condition: coordinator confirms index isolation held across the Step 6 preservation batches

### ERR-D-2026-199 — iCIMS/Hireology/Exenzo deadline-restart defect: single-call listing walks reject cursors, so a worker-deadline stop discards all progress

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O3 (JI-PROMPT-2026-12-10-01 overnight runtime compatibility) / Step 6 / overnight D-O3 / icims, hireology, exenzo
- **Component:** connector listing walks (icims.py, hireology.py, exenzo.py list_page implementations)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (D-O3 measurement base; defect measured on synthetic workloads)
- **Environment:** local worktree repo-ji03-connectors; synthetic/fixture workloads only, no live requests; proxy-sanitized env; shared VM load 11–26 during measurement (structural quantities exact, absolute wall times contention-dominated and labelled as such)
- **Severity / priority:** high / P1 — completion starvation for large portals; Step 6 integrated verification
- **Classification:** confirmed defect (non-resumable single-call walks; cursor rejection)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O3-deadline-restart
- **Status:** FIXED
- **Expected behaviour:** A listing walk stopped by the worker deadline resumes from a cursor on the next run and converges to the complete set across runs; incomplete runs close nothing
- **Actual behaviour:** All three connectors walked every listing page inside one list_page call and rejected cursors. Measured (synthetic): iCIMS 2,043-posting/41-page portal = 42 requests, ≥84 s wall time at production 0.5 rps spacing — beyond the worker budget — so every run restarted from page 0 and completion could starve indefinitely. Hireology (~25 pages for a 500-posting board, ≥50 s spacing alone) and Exenzo carried the same shape
- **Sanitized message:** list_page rejects cursors / walks all pages in one call; deadline stop returns zero resumable progress (synthetic measurement, D-O3 evidence)
- **Reproduction:** tests/connectors/test_runtime_compat.py cross-instance resume tests (iCIMS stop-after-10-segments resume; Hireology/Exenzo resume; invalid/foreign cursor rejection); bench_runtime.py 2,043-posting synthetic in d-o3 evidence
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o3/EVIDENCE.md (iCIMS + priority-4 sections); tests/connectors/test_runtime_compat.py
- **Root cause:** Confirmed: the three list_page implementations performed the full page walk internally and raised on cursor input, so no walk state survived a deadline stop; per-run progress was discarded by construction
- **Affected platforms/components:** Large-portal completion for iCIMS (supersedes ERR-D-2026-083 pending state), Hireology FULL proof reachability, Exenzo production fit (ERR-D-2026-157). Closure safety was never at risk (incomplete runs close nothing); the defect starves completeness, not correctness
- **Proposed resolution:** Cursor-paginated walks: one page per segment with validated walk-state cursors (bounded ID sets), terminal proofs unchanged in strength (iCIMS sitemap reconciliation, Hireology sitemap set-equality, Exenzo WINDOWED no-total)
- **Implemented resolution:** Implemented in D-O3: icims.py/hireology.py/exenzo.py emit one page per segment with validated walk-state cursors (≤100k IDs); churn-overlap dedupe carried in cursor state; page-total change mid-walk fails closed; terminal proofs unchanged. Measured after (synthetic, load ~22): iCIMS 41 segments, worst segment 3.413 s, 2,043/2,043 converged with total_expected=2043; stop-after-10 + fresh-instance resume converges 2,043/2,043 unique
- **Fixing commit:** 1ca7b36 (D-O3 cherry-pick of 57c5ddf onto 9bc1607; JI-PROMPT-2026-12-10-01)
- **Regression test:** tests/connectors/test_runtime_compat.py (15 tests: cross-instance resume ×4 connectors incl. iCIMS/Hireology/Exenzo, invalid/foreign cursors, CSOD spacing) — pass; test_hireology.py + test_jobboardsoftwarecom.py updated to walk cursors — pass
- **Verification results:** FIXED locally (synthetic/fixture-measured): targeted 49 passed; full connectors suite 3,238 passed / 0 failed / 9 skipped on the D-O3 tree; integration re-run on the cherry-picked tree recorded in the D-O3 integration evidence. Integrated-candidate verification outstanding
- **Remaining limitations:** Synthetic/fixture workloads only; live large-portal behaviour not measured. Cursor ID sets grow linearly with board size (~60 KB at 10k postings, bounded 100k) — flagged for Step 6 ingestion review. Closure condition: integrated-candidate verification of resumable walks (Step 6 §7/ingestion matrix)
- **Cross-track dependencies:** Step 6 ingestion/claim-fencing matrix (Track B worker budgets); ERR-D-2026-083 and ERR-D-2026-157 superseded by this fix
- **Closure justification:** Not closed: FIXED locally with synthetic measurement. Closure condition: integrated verification on the Step 6 candidate

### ERR-D-2026-200 — WeRecruit runtime limitation: unconditional proof re-fetch/re-parse of a multi-MB platform sitemap per run and non-resumable enumeration (mitigated)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O3 (JI-PROMPT-2026-12-10-01 overnight runtime compatibility) / Step 6 / overnight D-O3 / werecruit
- **Component:** werecruit connector + sitemap_engine (enumeration and stable-set proof)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (D-O3 measurement base; limitation measured on synthetic workloads)
- **Environment:** local worktree repo-ji03-connectors; synthetic/fixture workloads only, no live requests; proxy-sanitized env; shared VM load 11–26 during measurement (structural quantities exact, absolute wall times contention-dominated and labelled as such)
- **Severity / priority:** medium / P2 — production-fit for large boards; closure needs a live large-board measurement
- **Classification:** confirmed runtime limitation (redundant proof transfer/parse; single-call enumeration) — mitigated, not closed
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O3-werecruit-runtime
- **Status:** FIXED
- **Expected behaviour:** Enumeration and stable-set proof complete within the worker budget on large boards, resume across runs after a deadline stop, and never close postings from an incomplete window (U-D12)
- **Actual behaviour:** Before (measured, synthetic 3.19 MB / 24,600-entry sitemap): full walk fetched and parsed the document twice (enumeration + unconditional proof re-fetch/re-parse; 6.38 MB wire, 2 bodies); enumeration was single-call, so a deadline stop made zero resumable progress (the recorded 16.37 s first-page path, ERR-D-2026-058). After: proof fetch is conditional on a strong ETag (304 reuses the prior document record; bodies served 1, wire bytes halved to 3.19 MB), enumeration resumes via a host-validated cursor with total_expected=None on incomplete segments (closes nothing), and sitemap parsing streams with board-filtering during parse and deadline checks every 512 entries
- **Sanitized message:** Proof body transfers 2→1 and wire bytes 6.38→3.19 MB after mitigation (synthetic measurement); weak/absent validators re-parse; conditional drift fails closed (test-verified)
- **Reproduction:** tests/connectors/test_runtime_compat.py WeRecruit tests (conditional proof, weak-tag never proves, drift fails closed, cross-instance resume, foreign-host cursor rejection); bench_runtime.py / bench_parse_variants.py in d-o3 evidence
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o3/EVIDENCE.md (WeRecruit section); tests/connectors/test_runtime_compat.py
- **Root cause:** Confirmed: the stable-set proof unconditionally re-fetched and re-parsed the full platform sitemap, and enumeration held no resumable state across a deadline stop
- **Affected platforms/components:** WeRecruit large-board production fit (ERR-D-2026-058); per-run bandwidth/parse cost on the shared platform sitemap. Correctness invariants preserved: a 304 never authorizes closures by itself (terminal proof still requires the full enumeration + stable-set chain); weak ETags never prove; U-D12 incomplete-window-closes-nothing preserved
- **Proposed resolution:** Strong-ETag conditional proof fetch (If-Modified-Since only alongside a strong ETag; an IMS-only 304 is never proof-grade), resumable enumeration cursor, streaming sitemap parse with bounded caps unchanged
- **Implemented resolution:** Implemented in D-O3: parsing.iter_xml_subtrees bounded streaming iterator; sitemap_engine.iter_sitemap_entries + SitemapValidators/SitemapFetch conditional fetch; context if_none_match/if_modified_since params with 304 returned unfollowed; werecruit per-document records + validators, host-validated enumeration cursor, conditional terminal proof. Ceilings unchanged; no rate increases
- **Fixing commit:** 1ca7b36 (D-O3 cherry-pick of 57c5ddf onto 9bc1607; JI-PROMPT-2026-12-10-01)
- **Regression test:** tests/connectors/test_runtime_compat.py WeRecruit tests (conditional proof reuse, weak-tag re-parse, drift fail-closed, cross-instance resume, foreign cursor rejection) — pass
- **Verification results:** FIXED locally as mitigation (synthetic-measured): targeted tests pass; structural deltas exact (bodies 2→1, wire halved). Whether the real WeRecruit CDN serves strong ETags is not measured — without one the connector falls back to unconditional proof re-parse (correct, slower) and resumable enumeration still applies. Streaming peak-memory advantage not separately demonstrable at 3.26 MB scale and not claimed
- **Remaining limitations:** Residual: first enumeration still parses the full document once per run (streaming-filtered, deadline-checked). Closure condition: a live large-board run measuring within budget (authorized bounded live verification at Step 6/activation)
- **Cross-track dependencies:** ERR-D-2026-058 (16.37 s first-page latency) remains INVESTIGATING pending the same live measurement; Step 6 activation verification
- **Closure justification:** Not closed: mitigation FIXED locally. Closure condition: live large-board measurement within budget

### ERR-D-2026-201 — fetch_sitemap_document return-type widening broke mypy --strict at legacy unpack sites (niceboard, smartjobboard)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O3 integration (JI-PROMPT-2026-12-10-01) / Step 6 / overnight D-O3 integration / niceboard, smartjobboard (via sitemap_engine)
- **Component:** sitemap_engine.fetch_sitemap_document return contract
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 57c5ddf (D-O3 commit; defect introduced there, found at integration)
- **Environment:** isolated integration worktree; mypy --strict over src/jobindex/connectors/ (78 files); proxy-sanitized pytest env
- **Severity / priority:** low / P3 — type-gate integrity; runtime unaffected
- **Classification:** confirmed defect (typing contract; runtime behaviour correct)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O3-sitemap-fetch-typing
- **Status:** VERIFIED
- **Expected behaviour:** mypy --strict clean across all connector sources; the return-shape rule (legacy 3-tuple vs SitemapFetch) encoded in the type signature
- **Actual behaviour:** D-O3 widened fetch_sitemap_document's return to tuple | SitemapFetch; the three legacy unpack sites (niceboard.py:240, niceboard.py:296, smartjobboard.py:243) then failed mypy --strict with 'SitemapFetch object is not iterable' (3 errors, 2 files). Runtime was unaffected: the legacy tuple is returned exactly when neither validators nor stream is used, which is how those sites call it. D-O3's mypy run covered only its 7 touched files, so the breakage at untouched call sites was missed
- **Sanitized message:** mypy --strict: src/jobindex/connectors/niceboard.py:240/296 error: "SitemapFetch" object is not iterable [misc] (3 errors in 2 files)
- **Reproduction:** mypy --strict src/jobindex/connectors/ on 1ca7b36 (pre-fix) reports the 3 errors; on ea9b020 reports Success (78 files)
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o3-integration/EVIDENCE.md; mypy output recorded there
- **Root cause:** Confirmed: the union return type did not encode which argument shapes yield which return shape, and the D-O3 verification scope (touched files only) excluded the affected call sites
- **Affected platforms/components:** Type-gate integrity for the sitemap-engine family; no runtime or correctness impact (all connector suites passed before and after)
- **Proposed resolution:** Encode the return-shape rule with overloads: (validators=None, stream=False) → legacy tuple; stream=True → SitemapFetch; validators given → union
- **Implemented resolution:** Overloads added to fetch_sitemap_document in sitemap_engine.py (ea9b020); no runtime change. mypy --strict clean on all 78 connector source files; niceboard/smartjobboard/werecruit/sitemap_engine/runtime-compat suites 55 passed
- **Fixing commit:** ea9b020 (D-O3 integration overload fix on 1ca7b36)
- **Regression test:** mypy --strict src/jobindex/connectors/ (gate); tests/connectors/test_niceboard.py + test_smartjobboard.py + test_werecruit.py + test_sitemap_engine.py + test_runtime_compat.py — 55 passed
- **Verification results:** VERIFIED locally: mypy --strict Success (78 files) at ea9b020; affected suites pass. The pre-fix failure and post-fix pass are both recorded in the D-O3 integration evidence
- **Remaining limitations:** Verification-scope lesson: mypy/ruff gates must cover callers of changed shared seams, not only touched files. Closure condition: integrated-candidate type gate green at Step 6
- **Cross-track dependencies:** Step 6 integrated verification gates
- **Closure justification:** Not closed: VERIFIED locally. Closure condition: Step 6 integrated type gate

### ERR-D-2026-202 — A22 JSON prescan per-character loop consumed 91% of bounded-parse CPU on multi-MB payloads

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O6 (JI-PROMPT-2026-12-10-01) / Step 6 / overnight D-O6 / n/a (shared parsing seam)
- **Component:** src/jobindex/connectors/parsing.py _json_prescan
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ c6a1fb6 (base at discovery); A22 prescan introduced earlier, postdates 2026-12-07 ceiling reference
- **Environment:** disposable PG16/PG17 @0026, loopback; 1.5 shared CPUs, load 3-23 recorded per run; CPU via process_time microbenchmark
- **Severity / priority:** medium / P2 — genuine ingest-path inefficiency inside ERR-183 contention
- **Classification:** confirmed defect (performance; correctness and caps unaffected)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O6-prescan-tokenizer
- **Status:** VERIFIED
- **Expected behaviour:** Bounded JSON parse cost dominated by json.loads, prescan a small fraction; scale ceilings (parse <10s, ingest <60s) met uncontended
- **Actual behaviour:** Per-character Python prescan loop cost 1.385s CPU on the 14,805,175-char scale payload = 91% of parse_json_bounded CPU (1.519s), 27x json.loads (0.050s); 376.6s of 574.7s profiled ingest wall (65%) pre-fix. No N+1 (3,014 statements). All functional assertions passed; failure mode is ceiling-only
- **Sanitized message:** cProfile: _json_prescan tottime 376.6s (65% of ingest); microbench prescan 1.385s CPU vs json.loads 0.050s
- **Reproduction:** CPU microbenchmark of parse_json_bounded on the 14.8MB synthetic scale payload (process_time); cProfile of test_1500_posting_parse_and_ingest_bounds ingest phase
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o6/EVIDENCE.md §1-4; runs/diff-prescan3.txt (562 cases x 3 depths, 0 divergences), runs/diff-prescan-committed.txt (400 cases, 0 fails) ; Track F disposition 2026-12-10 (ACCEPT, locally verified; integration/evidence/overnight-2026-12-10/TRACK_F_DISPOSITION.md SHA-256 79b8f1881753bfdf0c49ba9ea8aaaf22768fe508929f14d6a4a191965c69ebe4)
- **Root cause:** Confirmed: _json_prescan scanned every character in a Python loop with per-char state updates; on multi-MB payloads this dominates bounded-parse CPU. The prescan postdates the 2026-12-07 reference measurements from which the scale ceilings were set, so it is a real regression component of ERR-183, not contention
- **Affected platforms/components:** Every connector parsing multi-MB JSON through parse_json_bounded; Greenhouse scale ingest path measured
- **Proposed resolution:** Replace per-character loop with a regex tokenizer (complete string with possessive runs / lone quote / structural / whitespace / literal run) feeding the identical counting state machine and caps (MAX_JSON_NODES 500,000, MAX_JSON_DEPTH 100)
- **Implemented resolution:** Tokenizer prescan landed (97fd708, cherry-pick of acc490b): prescan CPU 1.385s -> 0.175s (7.9x), parse_json_bounded 1.519s -> 0.208s (7.3x), probe prescan tottime 376.6s -> 7.4s. Differential equivalence 562 cases x 3 depths, 0 divergences; cap boundary exact; adversarial unterminated/backslash inputs linear (possessive quantifiers; an intermediate quadratic-backtracking pattern was caught by the differential run and fixed pre-commit). Caps and reject behaviour unchanged; A22/SEC-16 bounds preserved. parse_json_value_bounded and iter_xml_subtrees verified retained after cherry-pick
- **Fixing commit:** 97fd708 (cherry-pick of acc490b onto 0f54a33)
- **Regression test:** tests/connectors/test_shared_security.py::test_json_prescan_tokenizer_equivalence_cases + test_json_prescan_adversarial_strings_stay_linear (new); test_o4_o5_audit.py + gate5 files re-run
- **Verification results:** VERIFIED locally: differential 0 divergences; targeted suites (shared_security+o4_o5+gate5 conformance+traces) 380 passed / 9 skipped (integrated-only) on 97fd708; consolidated regression at 97fd708: connectors 3,240 passed / 9 skipped (3,249 collected), broad 3,911 passed / 9 skipped (tests --ignore=tests/db), tests/db PG16 382/1/0 + PG17 382/1/0 (sole failure ERR-183 scale ceilings: ingest 77.4s/64.6s vs 60s under load 6-8; parse ceiling passed both engines). Node-ID diff purely additive (+2 prescan tests; baselines refreshed 3,249/3,865/306). Ruff check clean; mypy --strict clean on parsing.py Track F ACCEPT 2026-12-10: 562-case differential equivalence accepted; identical counting semantics/caps; adversarial linear-time. Status FIXED -> VERIFIED (locally; F-accepted).
- **Remaining limitations:** Closure requires integrated CI disposition + §7 integrated run. CPU-normalized uncontended timings are estimated, not measured pass evidence. Remaining ingest costs: ORM flush per-row INSERTs (ERR-D-2026-203) and MockTransport enrich amplification (ERR-D-2026-204)
- **Cross-track dependencies:** Step 6 integrated CI (S1, Uzair dispatches); §7 Gate 5 integrated run
- **Closure justification:** Not closed: VERIFIED locally (F-accepted). Closure condition: integrated CI scale-test disposition + §7 integrated run on the landed tree

### ERR-D-2026-203 — ORM flush emits 3,003 per-row INSERTs per 1,500-posting ingest (bulk-insert candidate)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O6 (JI-PROMPT-2026-12-10-01) / Step 6 / overnight D-O6 / n/a (ingestion persistence)
- **Component:** ingestion persist/flush path (3,003 INSERTs, 3 flush calls per 1,500-posting ingest)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 97fd708 (measured post-ERR-202 fix)
- **Environment:** disposable PG16 @0026 post-fix probe, load 7.19/8.43/7.80 -> 12.32/7.28/7.12 (contended; wall times contention-dominated)
- **Severity / priority:** low / P3 — optimization candidate, not a correctness defect
- **Classification:** unmeasured risk / optimization candidate (measured statement shape; benefit estimated)
- **Evidence label:** confirmed (statement shape); benefit not measured
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O6-flush-bulk-insert
- **Status:** DEFERRED
- **Expected behaviour:** Ingest persistence cost scales with batching where semantics allow; per-row INSERT count is a candidate for bulk-insert batching
- **Actual behaviour:** Post-fix probe: persist loop 88.3s wall contended, flush 32.9s across 3 calls emitting 3,003 per-row INSERTs for 1,500 postings (3,014 statements total: INSERT 3,003 / SELECT 7 / UPDATE 3 — no N+1 in the query-count sense) Resume measurement (JI-PROMPT-2026-12-10-02): controlled A/B on disposable PG16/PG17, 1,500 wide rows, rolled back: per-row INSERT 0.953s (PG16)/1.167s (PG17) vs executemany 0.118s/0.117s. Raw insert ~1s of ~54s ingest; flush total 4.3-5.1s; estimated bulk-insert saving <=~4s — real but not dominant (enrichment round trips ~38s dominate). Measurement only; not implemented.
- **Sanitized message:** Statement census: INSERT 3,003 / SELECT 7 / UPDATE 3 per 1,500-posting ingest
- **Reproduction:** Statement-counting probe in D-O6 benchmark (runs/ under d-o6 evidence)
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o6/EVIDENCE.md §1-2; integration/evidence/resume-2026-12-10/perf-runtime/EVIDENCE.md (ERR-203 A/B)
- **Root cause:** ORM unit-of-work flush inserts row-by-row; whether bulk insert preserves event/identity semantics (change_event emission, idempotency, occurrence persistence) is unmeasured — not implemented in D-O6 because it touches event/identity semantics and needs its own gated change
- **Affected platforms/components:** Ingest wall-clock at scale; no correctness impact measured
- **Proposed resolution:** Coordinator/Track B evaluation of bulk-insert batching with EXPLAIN (ANALYZE, BUFFERS) before/after and full dedup/closure/change-event regression; adopt only with measured benefit and unchanged semantics
- **Implemented resolution:** None (DEFERRED candidate recorded; no code change)
- **Fixing commit:** — (deferred candidate)
- **Regression test:** — (candidate; adoption requires tests/db full PG16+PG17 + change-event parity tests)
- **Verification results:** Not measured: statement shape measured; bulk-insert benefit and semantic safety not measured
- **Remaining limitations:** Contended wall times; uncontended flush cost not measured. Adoption gated on coordinator/Track B decision + measured evidence Measured potential <=~4s (estimated saving); implementation remains coordinator/B-gated (event/identity semantics); does not change ERR-183 disposition.
- **Cross-track dependencies:** Track B (ingestion semantics owner); Step 6 coordinator
- **Closure justification:** Not closed: DEFERRED candidate. Closure condition: coordinator/Track B disposition (adopt with measured evidence, or reject with rationale)

### ERR-D-2026-204 — Scale-test MockTransport returns full 14.8MB listing body for detail fetches, amplifying enrich cost

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O6 (JI-PROMPT-2026-12-10-01) / Step 6 / overnight D-O6 / n/a (test harness)
- **Component:** tests/db scale-test MockTransport detail responses (_enrich_pay path)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 97fd708 (measured post-ERR-202 fix)
- **Environment:** disposable PG16 @0026 post-fix probe (contended wall times)
- **Severity / priority:** low / P3 — test-signal fidelity
- **Classification:** confirmed defect (test harness; production detail bodies are small)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O6-mocktransport-amplification
- **Status:** TRIAGED
- **Expected behaviour:** Scale-test enrich timing reflects production shape (small detail bodies), so ceiling margins measure production-representative work
- **Actual behaviour:** _enrich_pay cost 56.8s wall contended post-fix, driven by 21 prescans of the mock 14.8MB listing body returned for detail fetches; production detail bodies are small, so the scale test overstates enrich cost vs production shape
- **Sanitized message:** Probe: _enrich_pay 56.8s; 21 prescans of 14.8MB mock body
- **Reproduction:** D-O6 phase probe (runs/ under d-o6 evidence)
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o6/EVIDENCE.md §1-2
- **Root cause:** Confirmed: the scale-test MockTransport serves the full listing payload for detail requests instead of a small detail-body fixture
- **Affected platforms/components:** Scale-test ceiling margins (ERR-183 signal fidelity); no production impact
- **Proposed resolution:** Serve a small detail-body fixture for detail fetches in the scale test so enrich timing reflects production shape; re-baseline ceiling margins after the change (assertion values unchanged unless separately approved)
- **Implemented resolution:** None yet (recorded; harness change needs coordinator agreement because it changes what the scale ceilings measure)
- **Fixing commit:** — (pending)
- **Regression test:** Scale test itself (margins re-measured after fixture change)
- **Verification results:** Not measured: amplification measured; post-fixture margins not measured
- **Remaining limitations:** Changing the harness changes ceiling-margin interpretation; coordinate with ERR-183 integrated CI disposition so margins stay comparable
- **Cross-track dependencies:** ERR-183 disposition; Step 6 coordinator
- **Closure justification:** Not closed: TRIAGED. Closure condition: detail-body fixture landed + scale margins re-measured, or coordinator rejects with rationale

### ERR-D-2026-205 — D-5 operator-patch draft stale/incomplete (guard basis 277, 0024 literals undercounted, S4 bare upgrade head, perf_repro hardcodes)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O6 (JI-PROMPT-2026-12-10-01) / Step 6 / overnight D-O6 / n/a (D-5 operator patch / workflow finalization)
- **Component:** OPERATOR_GUARD_PATCH_DRAFT.md + STEP6_HANDOFF.md D-5 section; .github/workflows/s1/s4 literals (read-only inspection)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 0f54a33 (tree inspected); draft basis 25aed6d
- **Environment:** local worktree read-only inspection of in-tree workflow files; D-5 workflow diffs unstaged (Uzair-applied)
- **Severity / priority:** medium / P2 — D-5 finalization correctness (Uzair applies the patch; a stale draft risks a wrong guard/head)
- **Classification:** confirmed defect (documentation/draft staleness)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O6-D5-findings-F1-F6
- **Status:** FIXED
- **Expected behaviour:** D-5 draft lists every literal to replace, the current D-candidate guard basis, and explicit-revision migration steps, so finalization at landing is mechanical
- **Actual behaviour:** F1: draft guard basis 277@25aed6d stale (D-candidate basis 383@c6a1fb6, D basis only). F2: in-tree workflows carry 9 0024 literals (S1 lines 105, 110, 190, 607, 612, 626, 629; S4 lines 207, 211); draft listed 4 and omitted S4. F5: S4 line 185 bare 'alembic upgrade head' (forbidden with multiple terminals; explicit revision required). F6: perf_repro.py hardcodes port 55471 / 25aed6d. F3 verified good: GRANT SELECT (tenant_status) ON source TO search_reader present uncommitted (S1:144/S4:258), SELECT-only single column/table/role, required by search.py:238, rides D-5 via Uzair. F4 resolved: node-ID decomposition 2,917 = 2,883 + 34
- **Sanitized message:** grep 0024 .github/workflows/: 9 literals; draft listed 4
- **Reproduction:** Read-only grep of in-tree workflow files + draft comparison (D-O6 EVIDENCE §6)
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o6/EVIDENCE.md §6 (F1-F6); runbook/STEP6_PG_RUNBOOK.md + D5_READINESS.md
- **Root cause:** Confirmed: draft written against an earlier tree (25aed6d, guard 277) and an S1-only literal census; S4 literals and the bare upgrade head were never inventoried
- **Affected platforms/components:** D-5 finalization accuracy (guard value, migration head literals, S4 migration step); no runtime impact until Uzair applies D-5
- **Proposed resolution:** Correct STEP6_HANDOFF.md D-5 section: D-candidate guard basis 383 (integrated guard still = re-measure landed tree, never 247/277/395); replace all 9 0024 literals incl. S4 with the integrated head and verify zero remain; S4 bare upgrade head -> explicit revision; parameterize perf_repro.py port/baseline; tenant_status GRANT rides D-5 unchanged
- **Implemented resolution:** STEP6_HANDOFF.md D-5 section corrected in this change (F1/F2/F5/F6 recorded with exact line census; F3/F4 recorded as verified/resolved). Workflow files untouched by Muse (Uzair applies D-5)
- **Fixing commit:** this change (STEP6_HANDOFF.md D-5 correction on 97fd708 lineage)
- **Regression test:** D-5 finalization checklist at landing: grep -n 0024 .github/workflows/ == 0 after patch; guard == integrated re-measured collection; S4 explicit revision present
- **Verification results:** FIXED locally (handoff corrected; census re-verifiable by grep). Closure requires D-5 finalization against the integrated head + Uzair applying the patch
- **Remaining limitations:** Integrated head and guard re-measure do not exist yet (coordinator landing pending); line numbers are point-in-time and must be re-censused at finalization
- **Cross-track dependencies:** Step 6 coordinator (landing); Uzair (D-5 application + S1 dispatch)
- **Closure justification:** Not closed: FIXED locally. Closure condition: D-5 finalized on integrated head, applied by Uzair, S1 dispatched

### ERR-D-2026-206 — Step 6 runbook sequencing drops search-role table grants before the DB suite (migrate cycle between pg_up grants and suite)

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D-O6 landing (JI-PROMPT-2026-12-10-01) / Step 6 / overnight D-O6 landing / n/a (verification harness)
- **Component:** integration/evidence/overnight-2026-12-10/d-o6/runbook/scripts (pg_up.sh grants -> migrate_cycle.sh -> run_db_suite.sh; run_step6.sh same order)
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 97fd708 (tree under test); runbook scripts at D-O6 evidence state
- **Environment:** disposable PG16+PG17 @0026_wave1a_coverage, loopback, identity-verified clusters
- **Severity / priority:** low / P3 — harness sequencing; no product-code impact
- **Classification:** confirmed defect (test harness / runbook sequencing)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** D-O6-runbook-grant-loss
- **Status:** FIXED
- **Expected behaviour:** DB suite runs with the least-privilege search-role grants pg_up.sh created, so search tests exercise the production privilege shape
- **Actual behaviour:** First landing regression sequence (pg_up -> migrate_cycle -> suite): PG16 38 failed / 345 passed, PG17 39 failed / 344 passed, every failure asyncpg InsufficientPrivilegeError 'permission denied for table source' (search-role tests). migrate_cycle's downgrade-base/re-upgrade drops and recreates tables, discarding the table grants pg_up issued; roles survive, grants do not
- **Sanitized message:** asyncpg.exceptions.InsufficientPrivilegeError: permission denied for table source (38 PG16 / 39 PG17 failures)
- **Reproduction:** VER=16 PORT=55476 HEAD_REV=0026_wave1a_coverage: pg_up.sh, migrate_cycle.sh, run_db_suite.sh PASSES=1 (landing runs/pg16-pytest-grantloss.txt)
- **Evidence location:** integration/evidence/overnight-2026-12-10/d-o6-landing/runs/pg16-pytest-grantloss.txt + pg17-pytest-grantloss.txt (broken sequence); pg16-pytest.txt + pg17-pytest.txt (corrected sequence)
- **Root cause:** Confirmed: runbook step order places the destructive migrate cycle after grant creation; downgrade base drops tables and their ACLs, re-upgrade recreates tables without the search-role grants. run_step6.sh carries the same order (its privilege-check step would stop the run, which is how the flaw stays detectable)
- **Affected platforms/components:** Step 6 PG verification signal only; product code and migrations unaffected (migrate cycle itself passed both engines)
- **Proposed resolution:** Re-apply the pg_up grant block after migrate_cycle (or run the suite before the cycle and the cycle as a separate verification); amend run_step6.sh order: pg_up -> suite -> migrate cycle -> re-grant -> privilege checks -> suite pass 2
- **Implemented resolution:** Landing regression re-run with corrected sequence (pg_up -> suite, grants intact; migrate cycle verified separately, exit 0 both engines). Runbook amendment recorded here for the coordinator's Step 6 execution
- **Fixing commit:** this change (register + evidence; runbook scripts live in evidence, coordinator amends at Step 6)
- **Regression test:** Corrected-sequence suites PG16+PG17 (landing evidence); run_step6.sh privilege-check step must pass after re-grant
- **Verification results:** Broken sequence measured (38 PG16 / 39 PG17 permission failures, grantloss outputs retained); corrected sequence re-run at 97fd708: PG16 382 passed / 1 failed / 0 skipped, PG17 382/1/0 — sole failure both engines the ERR-183 scale ceiling, zero permission failures. Migrate cycle verified separately both engines (MIGRATE_CYCLE_OK, platform_count=78)
- **Remaining limitations:** Runbook scripts in evidence still carry the old order until the coordinator amends them for Step 6; the privilege-check step in run_step6.sh detects the flaw (fail-stop) but the documented order wastes a cycle
- **Cross-track dependencies:** Step 6 coordinator (runbook owner at landing)
- **Closure justification:** Not closed: FIXED locally (corrected sequence verified). Closure condition: run_step6.sh amended order executed green at Step 6

### ERR-D-2026-207 — iCIMS cursor-carried ids absent from sitemap were not re-validated, weakening connector completeness proof

- **Discovered:** 2026-12-10
- **Team / wave / platform:** D resume perf/runtime (JI-PROMPT-2026-12-10-02) / Resume / Step 6 support / iCIMS
- **Component:** src/jobindex/connectors/icims.py cursor walk / terminal reconciliation
- **Branch / commit:** ji-2026-12-08-03-remaining67 @ 93c8c2c (base at discovery)
- **Environment:** local fixture/synthetic runtime tests (tests/connectors/test_runtime_compat.py); disposable PG16/PG17 @0026 for restart-recovery DB tests
- **Severity / priority:** medium / P2 — connector proof integrity (downstream ingestion already failed closed)
- **Classification:** confirmed defect (proof weakening; no false closure observed — ingestion count check fails closed downstream)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** resume-icims-carried-id
- **Status:** FIXED
- **Expected behaviour:** A cursor carrying ids absent from both the sitemap and the current page must fail closed (run incomplete) unless each carried id resolves; terminal FULL proof requires sitemap subset of collected with every carried id accounted for.
- **Actual behaviour:** Terminal reconciliation checked sitemap subset of collected only; a tampered/foreign cursor id inflated total_expected and was never re-validated at connector level, so the connector-level proof accepted a cursor state it had not verified (downstream ingestion count check still failed closed).
- **Sanitized message:** Tamper test: cursor with injected foreign id completed the walk without connector-level rejection (pre-fix); post-fix the run is incomplete unless the id resolves via detail fetch.
- **Reproduction:** tests/connectors/test_runtime_compat.py::test_icims_tampered_cursor_fails_closed (fails pre-fix, passes post-fix); sitemap-lag counterpart test_icims_carried_sitemap_lag_id_resolves.
- **Evidence location:** integration/evidence/resume-2026-12-10/perf-runtime/EVIDENCE.md (runtime re-verification); commit bb8ec28
- **Root cause:** Confirmed: cursor-carried ids were trusted across segments without re-validation against sitemap/page membership or resolvability; reconciliation was one-directional (sitemap subset of collected).
- **Affected platforms/components:** iCIMS connector cursor walks (large portals); pattern checked against Hireology/Exenzo cursor walks in the same suite (their terminal proofs unchanged in strength; restart tests added).
- **Proposed resolution:** Carried ids absent from sitemap and current page must resolve via detail fetch or the run stays incomplete (closure-ineligible); preserve sitemap-lag tolerance for resolvable ids.
- **Implemented resolution:** Landed bb8ec28 (cherry-picked f49fc09): carried-id resolution check in icims.py; tampered cursor fails closed, resolvable sitemap-lag ids complete; restart-recovery tests added (mid-walk crash resume, deadline segment closure-ineligible, PG segmented-run closure gate).
- **Fixing commit:** bb8ec28 (cherry-picked as f49fc09 in resume integration)
- **Regression test:** tests/connectors/test_runtime_compat.py::test_icims_tampered_cursor_fails_closed, test_icims_carried_sitemap_lag_id_resolves, test_icims_midwalk_crash_resume_converges, test_icims_deadline_segment_is_closure_ineligible; tests/db/test_cursor_restart_recovery.py (PG16+PG17)
- **Verification results:** FIXED locally: runtime suite pass (connectors 3,244 passed/9 skipped at bb8ec28; re-verified in resume integration regression); DB restart-recovery pass PG16+PG17 (segmented run closes 0, resume converges, STALE then close exactly 1 after 73h).
- **Remaining limitations:** Closure requires integrated run (Step 6 candidate §7/trace execution); live iCIMS portal behavior not re-measured (no new live probes authorized).
- **Cross-track dependencies:** Step 6 integrated candidate (coordinator); §7.2 trace execution
- **Closure justification:** Not closed: FIXED locally. Closure condition: integrated candidate run green incl. iCIMS trace/conformance paths.

### ERR-D-2026-208 — Distributed-limiter send path bypassed A21 bounded decode and A24 destination validation/pinning (merged-context composition defect)

- **Discovered:** 2026-12-11
- **Team / wave / platform:** INT-05 (JI-PROMPT-2026-12-11-02) / Final backend integration / Step 6 §7 / merged ConnectorContext (all 66 connectors under distributed limiter)
- **Component:** src/jobindex/connectors/context.py `_send_once` / `_do_request_distributed`
- **Branch / commit:** ji11-02-int-d @ 9a4f44d (base at discovery)
- **Environment:** disposable PG16.16/PG17.5 @0045_c_epoch_suspect_atomicity, loopback 55436/55437; MockTransport + forced real-transport validation seam; proxy env unset (NO_PROXY sanitization)
- **Severity / priority:** high / P1 — A21/A24 protections absent on the production distributed path
- **Classification:** confirmed defect (reproduced by INT-05 §7 admission-half tests pre-fix)
- **Evidence label:** confirmed
- **Occurrences:** 1
- **Aliases (proposed IDs / cross-references):** int05-distributed-send-bypass
- **Status:** FIXED
- **Expected behaviour:** Merged ConnectorContext composes B admission around D's send path: A24 pin → A21 streaming cap → A23 redirect rules on every distributed attempt/hop (GATE5_CONTRACTS V3.2 §7).
- **Actual behaviour:** `_send_once` used `client.send`/`client.request` directly: oversized bodies materialized unbounded (M1/M2), private-IP destinations dispatched without A24 validation (M12), gzip double-decode protection absent (M4 class), non-429 errors returned without engaging the retry loop (M14 read-only retries starved).
- **Sanitized message:** INT-05 pre-fix: M1/M2/M12/M13 tests failed (no ResponseTooLargeError/DestinationBlockedError/HTTPStatusError) with dispatches proceeding.
- **Reproduction:** tests/db/test_gate5_int05_db.py (fails pre-fix on M1/M2/M12/M13, passes post-fix PG16+PG17)
- **Evidence location:** docs/track-d/int-05-conformance-2026-12-11.md
- **Root cause:** Confirmed: the Gate 2 distributed path was built beside, not around, the legacy bounded send; `_send_with_redirect_policy`/`_send_bounded`/`_pin_destination` were only wired into the legacy branch.
- **Affected platforms/components:** All sends with `distributed_limiter` set (production worker path); legacy local-limiter path unaffected.
- **Proposed resolution:** Route distributed sends through `_send_with_redirect_policy(follow=False)` per hop; pre-validate destination before admission (M10/M12 rejection consumes nothing); raise non-429 errors into the retry loop.
- **Implemented resolution:** INT-05 fix in context.py: `_send_once` (public + non-public) via `_send_with_redirect_policy(follow=False)`; `_pin_destination` pre-validation before `limiter.acquire` on real transport; non-429 `raise_for_status` in distributed loop final return.
- **Fixing commit:** INT-05 commit on ji11-02-int-d (this change)
- **Regression test:** tests/db/test_gate5_int05_db.py (75 nodes PG16+PG17 incl. 66-connector §7.2 distributed accounting)
- **Verification results:** FIXED locally: int05 suite 75/75 PG16; 101/101 combined PG17 (int05+ratelimit_db+ratelimit_gate5); ratelimit_db unchanged green.
- **Remaining limitations:** Closure requires S1 integrated CI + hosted verification; M17 transport spacing remains contended-cell partial (S1 timing authority).
- **Cross-track dependencies:** Step 6 §7 (this run); S1 dispatch (Uzair)
- **Closure justification:** Not closed: FIXED locally. Closure condition: S1 green on landed tree + hosted send-path verification.

### CI-2026-12-12-01 — Migration 0039 grants to literal role `postgres`; S1 upgrade fails where the superuser is `jobindex` (CI compatibility defect)

- **Discovered:** 2026-12-12 (S1 run against preserved candidate c46520b5, both PG16/PG17 legs, step 8)
- **Component:** migrations/versions/0039_f06_mf2_privilege_hardening.py:145; downstream S1 incompatibilities F1–F5 (WS-A NOLOGIN roles, publication-record snapshot leak, Figma 0024 schema, readiness environment, job timeout)
- **Severity / priority:** high / P1 — blocks S1 CI acceptance entirely
- **Classification:** confirmed defect (reproduced verbatim on disposable jobindex-superuser PG16.16/PG17.12)
- **Status:** FIXED locally (closure = S1 green on landed tree)
- **Root cause:** 0039 materializes the pg_default_acl entry by granting EXECUTE to the owner, but named the owner literally (`TO postgres`). Local/hosted executors are `postgres`, masking it; CI's initdb superuser is `jobindex`, so the role does not exist. Full-repo sweep: 0039:145 was the only executable grant to a role neither created by lineage/CI nor existence-guarded (160/161 grant targets safe).
- **Fix:** `TO CURRENT_USER` (valid grantee PG16+PG17; materializes identical `{postgres=X/postgres}` entry where executor is postgres — byte-identical, proven; binds executor under any SET ROLE posture). Downstream: tests/db conftest publication-record isolation (trigger-guarded delete of test-created records); Figma benchmark retargeted 0024→0049; skills conn() DSN-user parsing (3 WOULD-FAIL-ONLY-IF sites); operator patch gains WS-A create-or-alter LOGIN, JOBINDEX_ENVIRONMENT=development on readiness steps, timeout 30→120, guard 878→880 (2 new regression tests).
- **Regression tests:** test_default_acl_materialized_for_migration_executor + test_migrations_have_no_literal_executor_role_grants (tests/db/test_privilege_hardening.py).
- **Verification:** patched-S1 rehearsal on jobindex-superuser clusters: PG16 full two-pass 880/880 ×2, snapshot diffs empty, Figma pass (persist 0.92s), downgrade/re-upgrade pass, readiness pass; PG17 targeted 112/112 + cycles pass. Evidence: workspace ci-repair-2026-12-12/investigation-b/EVIDENCE.md (phase 1 reproduction + phase 2 rehearsal).
- **Closure condition:** S1 PG16+PG17 green on the preserved repair tree; hosted application of 0039 remains separately gated (hosted at 0021, 0039 corrected pre-hosted).

### CI-2026-12-12-02 — Dictionary v1 artefact absent from preserved tree; clean-checkout offline suite fails (14 FAILED + 2 ERROR, 3 canonical tests silently skipped)

- **Discovered:** 2026-12-12 (S1 run on preserved repair tree 9f78dce4 + operator workflow commit; both legs identical offline: 15 failed, 2 errors, 4514 passed, 21 skipped, 952 deselected; DB 880/880 x2 both legs — CI-2026-12-12-01 database repair CLOSED by that evidence)
- **Component:** data/skill_dictionary/build/dictionary_v1.json (21,661,302 B, sha256 3b9f3598...984e) excluded from preserved tree by recorded snapshot-ceiling decision (§39/§65); loader requires build_manifest.json + dictionary_v1.json hash-verified fail-closed
- **Severity / priority:** high / P1 — blocks S1 CI acceptance
- **Classification:** confirmed defect (reproduced verbatim in fresh checkout, Python 3.12.16: 15 failed/46 passed/2 errors targeted; canonical 3 skipped)
- **Status:** FIXED locally (closure = S1 green on landed tree)
- **Root cause:** canonical artefact tracked only in dev workspace; preserved tree carries preserved/dictionary_v1.json.gz.b64 + SHA256SUMS + manifest, but nothing materialized build/dictionary_v1.json in a clean checkout. Local untracked/tracked artefact masked CI failure. Provenance verified byte-for-byte: local == canonical v1 == decoded preserved wrapper (cmp identical).
- **Fix:** scripts/skills/provision_dictionary_v1.py (stdlib; hashes read from manifest+SHA256SUMS cross-checked; existing mismatch fails without overwriting; absent -> decode/verify/atomic-write/re-verify, fail-closed) wired via pytest_sessionstart in tests/conftest.py (before collection, so canonical skipif sees file; session aborts on mismatch, never skips); .gitignore entry prevents accidental 21.6 MB commit; raw artefact NOT pushed (single-file transport ceiling; 413 already at 9.1 MB). Provisioning is NOT activation: v1 remains DO NOT ACTIVATE, activation flags untouched.
- **Regression tests:** tests/skills/dictionary/test_provisioning.py (materialize+no-op, drifted-target refusal, corrupt-wrapper fail-closed, manifest/sums disagreement fail-closed).
- **Closure condition:** S1 PG16+PG17 green on landed tree; canonical-v1 3 tests run (not skipped) in CI.

### CI-2026-12-12-03 — IPv4-mapped IPv6 admitted by IP validator under Python 3.12.16 classification tables

- **Discovered:** 2026-12-12 (same S1 run; tests/connectors/test_o4_o5_audit.py::test_embedded_and_special_ips_rejected[::ffff:8.8.8.8] assert True is False)
- **Component:** src/jobindex/connectors/context.py _ip_is_public
- **Severity / priority:** high / P1 — SSRF-class embedded-form bypass, version-dependent
- **Classification:** confirmed defect (reproduced in fresh checkout Python 3.12.16; local 3.12.3 rejected only incidentally via is_reserved ::/8 table)
- **Status:** FIXED locally (closure = S1 green on landed tree)
- **Root cause:** validator relied solely on CPython is_global/is_private/is_reserved tables; mapped addresses inherit embedded IPv4 classification, so ::ffff:8.8.8.8 is "global" and table differences across patch versions flipped admission. Same fragility: NAT64-public, SIIT-public, IPv4-compatible.
- **Fix:** table-independent outright rejection of embedded/scoped forms before unchanged classification conjunction: scope_id, ipv4_mapped, sixtofour, teredo, 64:ff9b::/96, 64:ff9b:1::/48, ::ffff:0:0:0/96 (SIIT), ::/96 (IPv4-compatible). Strengthen-only; plain public v4/v6 unchanged. Residual noted, out of scope: ORCHIDv2 2001:20::/28 + Drone-ID 2001:30::/28 classified global by CPython (follow-up candidate).
- **Regression tests:** test_embedded_ipv4_forms_rejected_outright (13 cases) in test_o4_o5_audit.py; file 55 passed, +test_shared_security 102 passed.
- **Closure condition:** S1 green on landed tree.

### CI-2026-12-12-04 — Offline skip reconciliation (21 skipped): 3 dictionary-masked, 8 stale Gate-5 stub rationales, 8 S11 unstaged fixtures, 2 env-gated DB

- **Discovered:** 2026-12-12 (same S1 run; skip sets byte-identical both legs)
- **Status:** RECONCILED locally (closure = S1 green; S11 staging decision remains Uzair's)
- **Findings:** 3 canonical-v1 skips = CI-2026-12-12-02 root cause, must run post-fix. 8 Gate-5 integrated-only stubs: merged ConnectorContext exists, bodies are pass stubs, real coverage is DB-marked tests/db/test_gate5_int05_db.py — skip reasons reworded to point there (un-skipping would fake-pass). 2 env-gated DB (JOBINDEX_DATABASE_URL, S11_PG16_SMOKE_DSN) legitimate. 8 S11 artifact-loader: fixtures not staged on runner, legitimate gate but file unexercised in CI — coverage gap recorded, staging is operator decision. No skip masks a failing assertion; 11/21 left dictionary/artifact coverage unexercised via explicit gates.
- **Closure condition:** S1 run shows canonical 3 running; remaining 18 skips as reconciled.

### CI-2026-12-12-05 — S1 R3 large-pool fixture commit timeouts (deferred liveness guards + stale-statistics plan flip)

- **Discovered:** 2026-12-12 (S1 R3 run 48948006816 on preserved 6fc43cd4 + operator 0d44a6ba; PG16 pass1 880 pass2 878, PG17 879; commit timeouts in test_oversized_pool_blocking, test_partitioned_progresses_25k_new_admission, test_partitioned_progresses_oversized_pool)
- **Component:** tests/db/test_partitioned_dedup_db.py _bulk_jobs; tests/db/test_partition_reserve_db.py call site
- **Severity / priority:** high / P1 — blocks S1 CI acceptance; no production defect measured (persist commits <=0.034s)
- **Classification:** confirmed defect (harness transaction size; mechanism production-real)
- **Status:** FIXED locally (closure = S1 green on landed tree)
- **Root cause:** 18.4k/25k Job+Occurrence rows in one transaction fire 36.8k/50k deferred liveness-guard triggers (0011) in the single COMMIT capped at command_timeout=30; stale job statistics after TRUNCATE+autoanalyze (reltuples~0) flip guard lookups pkey -> status_sort scan (~12x/guard), degraded commit 50-93s local vs healthy 3.4-8.2s. Lineage: B35 timing class / ERR-D-2026-183 contention register (this entry is the S1-specific record; ERR-183 itself unchanged, still open pending CI).
- **Fix:** test-only chunked fixture commits, chunk=1000, exactly the 3 large-pool call sites (92f22b6); offset preserves index-derived fields; dataset/assertions/deadlines/timeout unchanged; partitioned_dedup OFF.
- **Verification (LOCAL):** targeted 5x2 consecutive pass, same DB, ANALYZE-empty before each rep, worst commit 0.548s PG16 / 0.619s PG17 (M2 bar 15s), aggregates exact (18400/55200, 25000/124023); full rehearsal PARTIAL (DB pass1 PG16 879/880 ERR-183 scale 64.4s, PG17 878/880 ERR-183 63.5s + test_t_s1_08 10k fixture commit TimeoutError same mechanism out of scope; offline 4560/9 local-env, ruff/mypy/Phase0/read-only/search-vector/Figma/downgrade-cycle/readiness pass; guard 880).
- **Residual / follow-up:** guard/counter/stale-mark plan stability under stale statistics (latent cliff for large single-txn ingest/backfill); test_t_s1_08 _bulk_insert_jobs 10k single-txn fixture same exposure — coordinator decision whether to chunk; unpinned dev deps.
- **Operator verification (2026-12-12, OPERATOR-REPORTED PASS — raw evidence on unavailable laptop, NOT independently inspected):** WSL Ubuntu 12 CPU/13 GiB, Python 3.12.16, PG16.16/PG17.12, base 6fc43cd4, candidate.patch applied, 6/6 test-file blob hashes matched, collection 880; targeted 10 node IDs x5 reps/engine = 100/100 pass, worst commit 0.327s, headroom 29.673s (98.91%) vs unchanged 30s timeout, M2 <=15s all reps. Extended chunking cad6adf targeted scope thereby operator-reported verified. Full regression rehearsal UNVERIFIED; ERR-183 unchanged OPEN pending CI.
- **Closure condition:** S1 green on landed tree (880/880 twice both legs, skipped=0).

## Change history

- 2026-12-09: register seeded with 26 entries (ERR-D-2026-001…026) by Team D-H; sync check pass.
- 2026-12-09: coordinator merge B — 223 team proposals merged into 149 new permanent entries (ERR-D-2026-027…175) plus lifecycle updates to seeded entries; collisions renumbered with aliases preserved; true duplicates grouped with occurrence counts. Sync check: see evidence pack `integration/evidence/comprehensive-2026-12-09/coordinator-register-merge/`.
- 2026-12-09: final reconciliation (closure directive §4–5) — 11 new permanent entries ERR-D-2026-176…186 (registration defects 176–179, search_reader grant 180, coverage invariant 181, html_engine JSON bypass 182, contention flakes 183, preservation interruption 184, conftest divergence 185, stale remote paths 186); lifecycle updates: ERR-D-2026-001/002 VERIFIED locally, ERR-D-2026-003 VERIFIED (Track F final acceptance, SEC-16 pass locally verified, disposition 85347efc…), ERR-D-2026-017/018/019 FIXED on Track B candidate (integrated harness run outstanding), ERR-D-2026-035 VERIFIED locally, ERR-D-2026-016 occurrences +1, ERR-D-2026-025/175 verification text updated. No entry CLOSED where Step 6 integrated/CI/hosted verification remains outstanding. Fixing commits updated to db035828 / remote 34389aad where preserved.
- 2026-12-09: skip correction (closure directive §8) — ERR-D-2026-187 added (S1 skipped==0 incompatibility; collect-time BOARD_CASES filter; VERIFIED locally, closure needs S1 on integrated candidate); ERR-D-2026-183 occurrences 3→8 (5 greenhouse scale wall-clock recurrences under shared-VM overload during verification; functional assertions passed). One duplicated change-history line from the prior generation removed by regeneration.
- 2026-12-09: Gate 5 coordinator dispositions filed — 6 new permanent entries ERR-D-2026-188…193 (R1 Trakstar cap declaration gap; R2 JazzHR route-split loosening risk; R3 Jobvite quota scope; R4 self-hosted set divergence 3-vs-9; R5 §7.2 26-count superseded by 66; 193 pending encodings iCIMS/Taleo/SAP/Teamtailor/Freshteam). All TRIAGED: dispositions recorded, fixes execute at Step 6 §7 (B-side encodings/provisioning; D declaration edits + verification). No entry CLOSED — closure requires §7 verification on the integrated candidate. Evidence: docs/track-d/GATE5_CONFORMANCE_PLAN.md §4; GATE5_CONTRACTS_V1.md e2c78dae.
- 2026-12-10: ERR-D-2026-194 added + fixed same day (M8 redirect header defect proven by Gate 5 §7 to-write tests at d4fc36f; httpx.Headers case-insensitive pops in _send_with_redirect_policy; VERIFIED locally — M8 5/5 incl. real-wire, shared-security 304 unchanged, collection 2,917; closure needs §7 integrated run). Evidence: integration/evidence/comprehensive-2026-12-09/gate5-tests/.
- 2026-12-10 (JI-PROMPT-2026-12-10-01 D-O2 register audit, local commits af4694b + da418fc): ERR-188 FIXED (Trakstar cap declaration); ERR-115/185/173/013/022/095/079/032/033/043/064 -> VERIFIED with local evidence; ERR-175/066 -> FIXED (D/B-side, integrated cross-check = closure); ERR-041/049 -> TRIAGED with corrected text; ERR-011 -> EXTERNAL_RESTRICTION; ERR-005..009 + ERR-184 -> CLOSED (conditions met, evidence cited); ERR-174 recurrence +1 (environmental); ERR-040/123 text corrected (feeds.py/html_engine.py exist); ERR-114/024 verification updated. Full 194-entry classification in overnight-2026-12-10/d-o2 evidence.
- 2026-12-10 (JI-PROMPT-2026-12-10-01 D-O4/O5 audit): ERR-195 A22 raw_decode bypass FIXED via parse_json_value_bounded, VERIFIED locally (closure = §7 integrated run); ERR-196 redaction traceback + retry-logger leaks FIXED, canary-verified locally (closure = integrated log-path verification); ERR-197 Taleo description hash churn FIXED via canonicalization, VERIFIED locally fixture-level (closure = live re-verification); ERR-198 shared-index sweep process defect TRIAGED (index-isolation rule adopted). Fixing commit da418fc (swept). Evidence: overnight-2026-12-10/d-o4-o5.
- 2026-12-10: B65 PERF-04 closure-equivalence fix recorded on ERR-D-2026-019 (alias PERF-2026-12-10-04, occurrence 2; FIXED B candidate bc0c7bd, sweep 8/8 PG16+PG17 B-side; D G8 integrated re-run remains closure authority); ERR-D-2026-183 occurrence 11 (search deadline 1.0095s vs 1.0s under load 13–18, solo-passed; environmental, status unchanged).
- 2026-12-10 (JI-PROMPT-2026-12-10-01 D-O3 integration, cherry-pick 1ca7b36 of 57c5ddf onto 9bc1607): ERR-199 iCIMS/Hireology/Exenzo deadline-restart defect FIXED locally (cursor-paginated walks; closure = integrated verification); ERR-200 WeRecruit runtime limitation mitigated FIXED locally (strong-ETag conditional proof + resumable enumeration; closure = live large-board measurement). Supersessions: ERR-083 BLOCKED→FIXED and ERR-157 TRIAGED→FIXED by the same fix; ERR-058 mitigation recorded, stays INVESTIGATING. Evidence: overnight-2026-12-10/d-o3.
- 2026-12-10 (JI-PROMPT-2026-12-10-01 D-O3 integration): ERR-201 added — fetch_sitemap_document return-type widening broke mypy --strict at legacy unpack sites (niceboard/smartjobboard); runtime unaffected; fixed by overloads at ea9b020, VERIFIED locally (mypy clean on 78 connector sources). Node-ID baselines refreshed (connectors 3,247 / broad 3,863 / shared-security 304 identical; purely additive). Evidence: overnight-2026-12-10/d-o3-integration.
- 2026-12-10: D-O6 landing (JI-PROMPT-2026-12-10-01) — prescan tokenizer fix cherry-picked (97fd708); ERR-D-2026-183 occurrences 11 -> 23 (12 D-O6 controlled-benchmark ceiling failures; root cause superseded to mixed contention + genuine prescan inefficiency, now fixed; stays open pending integrated CI, assertion unweakened); ERR-D-2026-202 (prescan inefficiency, FIXED locally), ERR-D-2026-203 (flush bulk-insert candidate, DEFERRED), ERR-D-2026-204 (MockTransport enrich amplification, TRIAGED), ERR-D-2026-205 (D-5 draft staleness F1-F6, FIXED locally via STEP6_HANDOFF correction) added. Generator validated byte-identical before regeneration; sync check pass at 205 entries. Evidence: integration/evidence/overnight-2026-12-10/d-o6/ + d-o6-landing/.
- 2026-12-10: D-O6 landing regression found ERR-D-2026-206 (runbook migrate-cycle sequencing drops search-role grants; 38 PG16 / 39 PG17 permission failures in the broken sequence, corrected sequence re-run); register 206 entries, sync check pass. Node-ID baselines refreshed 3,249/3,865/306 (purely additive +2 prescan tests).
- 2026-12-10 (JI-PROMPT-2026-12-10-02 resume, register-f): Track F disposition ACCEPT recorded on ERR-195/196 (stay VERIFIED locally, F-accepted) and ERR-202 (FIXED -> VERIFIED locally, F-accepted; 562-case differential equivalence accepted; §7 integrated run remains closure evidence). §14 audit completions: ERR-153 pre-group robots rules fixed across 10 connector evaluators + 4 regression tests -> VERIFIED locally; ERR-117 Freshteam slug-title regression pin -> VERIFIED; ERR-063 phantom-detail regression pin -> VERIFIED; ERR-061 RSS-cap and ERR-067 RSS-absent targeted re-runs -> VERIFIED locally. Evidence notes (status unchanged): ERR-044, ERR-055, ERR-056, ERR-062, ERR-140. Renderer reconstructed and validated byte-identical before regeneration. Evidence: integration/evidence/resume-2026-12-10/register-f/.
- 2026-12-10 (JI-PROMPT-2026-12-10-02 resume integration): ERR-183 occurrence addendum (8 reps: PG16 5/5 pass 48.96-52.30s, PG17 1/3; occurrences 25->27; enrichment round trips now dominant; stays OPEN pending CI); ERR-203 measured potential recorded (<=~4s estimated, stays DEFERRED); ERR-D-2026-207 filed (iCIMS carried-id cursor gap, medium, FIXED bb8ec28). Register 207 entries.
- 2026-12-11 (INT-05, JI-PROMPT-2026-12-11-02): ERR-D-2026-208 filed+FIXED (distributed send path bypassed A21/A24; §7 M1/M2/M4/M12/M13/M14 admission halves); ERR-183 occurrences 27->29 (integrated candidate @0045: PG16 75.69s, PG17 68.89s vs 60s, contended cell, assertion unweakened, stays OPEN). Register 208 entries.
- 2026-12-10 (JI-PROMPT-2026-12-10-02 final integration): ERR-144 TRIAGED -> FIXED (per-run EnumerationCache, 3f4649a/8b8d906; closure = integrated verification); ERR-044 INVESTIGATING -> FIXED D-local (SharedDocumentCache platform-sitemap sharing; closure = hosted fit + cross-process decision, not closable on synthetic). Register 207 entries.
- 2026-12-12 (CI repair, Uzair directive): CI-2026-12-12-01 filed+FIXED locally (0039 literal `TO postgres` -> CURRENT_USER; F1-F5 downstream S1 incompatibilities fixed in code/operator patch; guard 880; patched-S1 rehearsal green PG16 full + PG17 targeted; closure = S1 green on landed tree). Register 209 entries.
- 2026-12-12 (S1 on 9f78dce4 + clean-checkout rehearsal, Uzair directive): DB 880/880 x2 both legs — CI-2026-12-12-01 database repair CLOSED; overall CI FAILED offline (15F/2E/4514P/21S/952D). CI-2026-12-12-02 (dictionary provisioning), -03 (embedded-IP rejection), -04 (skip reconciliation) filed+FIXED/RECONCILED locally; closure = S1 green on landed tree. Register 212 entries.
- 2026-12-12 (JI-PROMPT-2026-12-12-01): CI-2026-12-12-05 filed+FIXED locally (chunked large-pool fixture commits chunk=1000, 3 sites; targeted 5x2 pass worst commit 0.619s; rehearsal partial ERR-183; closure = S1 green). Register 213 entries.
- 2026-12-12 (operator handover resume, JI-PROMPT-2026-12-12-01): CI-2026-12-12-05 targeted scope OPERATOR-REPORTED PASS 100/100 (worst commit 0.327s; raw evidence unavailable, not inspected); full rehearsal UNVERIFIED, amendment proposed to transfer to S1 R4 CI; ERR-183 stays OPEN. Register 213 entries.
