# D7 — Shared security + integration verification preparation (JI-PROMPT-2026-12-08-07)

Track D assignment D7. **Preparation / verification-design only** — no
code was changed, nothing was pushed, and no Track B limiter or Track E
ingestion surface was modified. All checks were read-only (git
read-backs, GitHub blob read-backs, code/evidence reads, one
collect-only pytest run). No disposable PostgreSQL was needed or used
in D7; no DB test was executed.

Baseline: Wave 1a complete locally + preserved — local HEAD `5d1ddae`
in `~/workspace/jobindex-q22/repo-ji03-connectors` (clean tree),
remote `ji-2026-12-08-03-remaining67` @ `200bd4c6…` (178/178 blobs).
Authoritative pin `e17b5633…` on `final-backend-integration`; `main`
untouched `58ba693e…`. Wave 1a measured (prior evidence, not re-run in
D7): family suites 880 passed; shared security 932 passed vs the 11
existing connectors; DB ingestion 30/30; DB collection 277; offline
2,240 passed; Ruff + Mypy strict clean; migration
`0026_wave1a_coverage` PG16 upgrade/downgrade/re-upgrade pass.

Skills read and applied: @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices (references lock-skip-locked,
lock-short-transactions, schema-constraints, query-partial-indexes),
@evidence_labelled_engineering_reports,
@integrated_state_verification. **None unavailable.**

Claim labels: pass / fail / partial / estimated / not measured /
blocked. "Measured" always names its environment; local results never
upgrade hosted claims.

---

## 1. A21–A24 preservation audit

### 1.1 Preserved state matches local HEAD — **pass**

- `git diff --name-only 8356059..HEAD` = 178 paths, set-equal to
  `wave-end/push_manifest.txt` (SHA-256 `c3eff19d…`), re-verified in
  D7 (diff empty). Local tree clean at `5d1ddae`.
- Remote object `200bd4c6` is a snapshot push: it preserves bytes, not
  ancestry, so it is not present in local git — expected, not a gap.
- 13 blob spot-checks (GitHub read-back vs local `git hash-object`)
  all exact: `context.py` `4cba573e…`, `parsing.py` `f44895cb…`,
  `registry.py` `fb480491…`, `bamboohr.py` `fdc01ba4…`,
  `applicantpro_core.py` `75e2a080…`, `adp.py` `b5c4b91f…`,
  `url_policies.py` `9f2185dd…`, `0026_wave1a_coverage.py`
  `cc1233e5…`, `platforms.md` `6a40440b…`, `coverage.md` `9fd0bcbf…`,
  `test_connector_ingestion.py` `5751664a…`,
  `test_shared_security.py` `5348e0d0…`,
  `IMPLEMENTATION_CHECKPOINT.md` `7af9de12…`.
- Verdict: the A21–A24 code audited below is byte-identical to the
  preserved remote. **Pass (measured, read-back).**

### 1.2 A21 — response byte / decompression caps — **pass, with rationale recorded**

Current state (`src/jobindex/connectors/context.py`):

- `MAX_RESPONSE_BYTES` = 64 MiB decompressed, `MAX_COMPRESSED_BYTES`
  = 32 MiB declared-wire (`context.py:77-78`).
- Enforcement is streaming (`context.py:1014-1033`): declared
  `Content-Length` pre-check against the wire cap, then a running
  total over decoded chunks; overflow raises `ResponseTooLargeError`
  (classified PERMANENT, `context.py:463-466`) — the body is never
  truncated into a falsely complete listing.
- Caps are fixed constants for all 26 connectors, not per-platform.

Resize rationale (commit `d01bb67`, recorded here as the A21
evidence): the 1,500-posting Greenhouse scale test measured a
**14.7 MB legitimate payload** (~9.8 KB/posting), exceeding the
initial 10/5 MiB caps. 64 MiB admits ~6,500 postings at that width
with headroom while staying bounded; the 32 MiB declared-wire cap
rejects pathological declared lengths before streaming. Node caps
were raised 250k→500k in the same fix (`parsing.py:33-34`; ~30
nodes/posting ⇒ ~16,000 postings). Scale + shared-security +
Greenhouse suites passed after the resize (87 tests, per commit
record). Residual, stated honestly: a legitimate board above
~6,500 postings at Greenhouse width would fail closed with
`ResponseTooLargeError` rather than ingest partially — acceptable
under deny-by-default, and any future raise needs the same
measured-payload justification, not a benchmark inference.

### 1.3 A22 — parser bounds: precise partial

A22 is **partial** (Track F review item). Where each bound actually
applies, by format (`src/jobindex/connectors/parsing.py`):

| Format | Bound | When it applies | Verdict |
|---|---|---|---|
| JSON depth | string-aware bracket pre-scan, ≤100 (`parsing.py:38-64`) | **Pre-parse**, before `json.loads` | pass |
| JSON node count | iterative count, ≤500k (`parsing.py:66-79,96`) | **Post-parse** — `json.loads` materializes the full object graph first | partial |
| XML | `huge_tree=False`, entity resolution + network + DTD load off (`parsing.py:119-122`); DTD rejection + tree caps after `etree.fromstring` (`parsing.py:123-138`) | Parser-hardened during parse (libxml2 internal limits), node/depth caps post-parse | partial (stronger than HTML) |
| HTML | `check_tree_bounds` node/depth caps (`parsing.py:100-112`) called **after** `html.fromstring` / `fragment_fromstring` in every connector (e.g. `ashby.py:35-43`, `join.py:103-106`, `hirehive.py:58-59`, `polymer.py:57-58`, `trakstar.py:61-62`) | **Post-parse only** — lxml materializes the whole tree before any cap runs | partial (the open item) |

Secondary precision notes:

- `check_tree_bounds` counts element nodes; text/tail strings are not
  counted as nodes, so a single text node can approach the 64 MiB
  body cap. The A21 body cap bounds the worst case; the node cap
  does not bound text volume.
- JSON node counting counts containers + scalar values; dict keys are
  not counted as nodes. Key volume is bounded by the body cap and
  depth pre-scan, not by the node cap.
- Existing test coverage (`tests/connectors/test_shared_security.py`):
  JSON depth + brackets-in-strings + malformed, XML DTD rejection +
  well-formed parse. No HTML pathological-input test exists —
  consistent with the partial label.

**What pre-parse bounding would require** (design, not implemented):

1. HTML/XML: a shared `parse_html_bounded` / streaming path using an
   incremental parser (lxml pull/target parser or `iterparse` with
   start/end events) that counts elements, depth and text bytes
   *during* tree construction and aborts past the caps, with an
   explicit `HTMLParser(huge_tree=False, …)` configuration whose
   recovery semantics are pinned by tests against the current
   `fromstring` behaviour (description fragments must parse
   identically for legitimate inputs).
2. JSON: a tokenizer-level pre-scan counting tokens/containers/
   scalars before `json.loads` builds objects, or an incremental
   JSON parser with mid-stream abort. The existing depth pre-scan
   already proves the pre-scan pattern; node counting is the missing
   half.
3. All call sites move to the shared bounded helpers (today each
   connector calls lxml directly, then `check_tree_bounds`).

**F-review evidence pack outline** (what D should hand Track F at
integration): (a) this bound-location table with file:line;
(b) adversarial fixtures — deep nesting (HTML/XML/JSON), node bombs
(>500k elements), entity-expansion attempts, single huge text node,
malformed-HTML recovery cases — each with measured peak memory / CPU
on the current code vs the 64 MiB body-cap bound; (c) residual-risk
statement: worst case is bounded by A21 (64 MiB input), the exposure
is transient memory/CPU amplification during parse, not unbounded
growth; (d) the pre-parse design above with cost (call-site count,
regression surface on description-fragment parsing); (e) F decision
requested: accept partial with the body-cap bound, or commission the
streaming guard as its own gated change. Until F decides, A22 stays
labelled **partial** in every coverage/security claim.

### 1.4 A23 — redirect policy — **pass in D tree; merge risk at integration (see §2.4)**

D tree (`context.py:1044-1096`): manual redirects, ≤5 hops; per-hop
destination validation + IP pinning; credentials stripped
cross-origin; 307/308 cross-origin refused (no POST body forwarding);
301/302/303 POST→GET bodyless; `public_read` returns the 3xx to the
connector unfollowed (BambooHR invalid-tenant detection depends on
this). Tests: `test_shared_security.py:92-139`. **Pass (measured,
offline MockTransport).**

### 1.5 A24 — DNS-rebinding / destination validation — **pass in D tree**

`resolve_public_ips` (`context.py:398-432`): every A/AAAA answer must
be globally routable (`_ip_is_public`, `context.py:381-395`) or the
destination is blocked outright; the connection is pinned to a
validated IP with `Host` + `sni_hostname` preserved
(`context.py:978-1006`), so a rebinding flip between validation and
connect cannot redirect the request. POST is single-attempt unless
`post_read_only=True` (`context.py:1222-1223`). MockTransport tests
skip real resolution (stated limitation of the offline evidence).
**Pass (measured offline; live DNS behaviour not measured).**

---

## 2. Limiter integration verification plan vs B Gate 1B

### 2.1 Where the two trees stand (read in D7)

**D tree (current, legacy limiter)** — gaps vs Gate 1B, all verified
by code read:

| # | Gap | Location |
|---|---|---|
| L1 | Process-local token buckets only; no cross-worker/invocation state (violates Gate 1B M14 persistence) | `context.py:233-236,359-361` |
| L2 | Bucket key is raw `scheme://netloc` — case/port/userinfo/trailing-dot variants split buckets | `context.py:359-361` |
| L3 | First-config-wins per host: a second source's stricter config on a shared host is silently ignored | `context.py:238-245,341-344` |
| L4 | Limiter acquired once per attempt on the **initial** URL; redirect hops (up to 6 sends) are not separately charged, and a cross-host redirect never charges the destination domain | `context.py:1237` |
| L5 | 429 handling is a Retry-After wait inside the retry policy only — **no persistent shared cooldown** across sources/workers | `context.py:756-816` |
| L6 | Public-read long Retry-After returns the response for caller deferral with no domain cooldown recorded | `context.py:1265-1270` |
| — | Retries do reacquire per attempt (correct behaviour to preserve) | `context.py:1328` |

**B tree (`worktrees/track-b-limiter-01`, Gate 2 implemented)** —
read in D7: `PgRateLimiter` (`cloud/ratelimit.py`) implements
per-request reservations with atomic multi-domain admission (domain
rows locked `FOR UPDATE` in fixed `domain_key` order — the
lock-short-transactions discipline), deadline rejection consuming
nothing, RR+aging fairness, dispatch revalidation with claim fencing,
and `note_rate_limited` shared cooldown (host+platform+shared, capped
300 s). `host_of` (`ratelimit.py:145-153`) canonicalizes hostname +
default-port elision (fixes L2 except trailing-dot). The distributed
context path (`context.py:1096-1166` in B tree) re-admits every
redirect hop and every retry, and propagates 429 cooldowns (fixes
L4/L5/L6). Gate 2B evidence (B report): 15/15 DB tests PG16+PG17;
admission p95 97–104 ms; **WAL bound not met** (2.05–3.22 KB/slot vs
600 B bound — revision decision required); **storage 1 MiB target
infeasible at 8–10k tenants** (DEP-E-S5 accepted 9.28 MiB
conservative provisional); strict transport spacing **fails** (10/132
server-received gaps below nominal, worst 0.9336 s; margin fix
experimented at harness level, `strict_send_margin_s` now in code).
Gate 2B acceptance is therefore **partial/blocked** on Uzair's bound
revisions, and the versioned contract lands at B Gate 5. D verifies
against Gate 5, not against today's B tree.

### 2.2 Per-connector host-attribution checklist (Wave 1a 15)

Quota domains per Gate 1B: source + host + platform by default;
**shared** where a shared operator/IP core is evidenced; **source +
host only** for self-hosted (WP Job Manager, eJobSite). Undocumented
platforms: 0.5 rps platform+host initial default, concurrency 1 per
source, pending U-03. Every request — list, detail, robots, sitemap,
POST, every redirect hop, every retry — must be attributed to the
**actual destination host** at send time.

| Connector | Request hosts (actual destinations) | Domain mapping | D7 checklist items |
|---|---|---|---|
| adp | `workforcenow.adp.com` (GET list/detail) | source+host+platform | POST premise not measured — if a POST route is ever adopted it admits through the same domains; `lang` pinning does not affect domains |
| applicantpro | `{tenant}.applicantpro.com` (board/list/detail/sitemap); feeds host onboarding-only, never in `list_page` | source+host+platform+**shared** (shared core with iSolvedHire) | shared domain must exist (see gap G2); sitemap fetches are platform-domain requests; detail calls inside `list_page` (cross-check/fallback) admit per request, not per run |
| bamboohr | `{slug}.bamboohr.com` | source+host+platform | 3xx to marketing = invalid tenant, unfollowed (`public_read`) — the 3xx response itself must still be admitted/charged; redirect target never fetched |
| eightfoldai | per-tenant career host incl. vanity domains (robots/list/detail same host) | source+host+platform | host domain = vanity host actually fetched; robots fetch admitted like any request; URL-policy suffix ceiling is separate (DEP-D-01 adjacency, §5) |
| ejobsitesoftwarecom | per-board host, POST search | **source+host** (self-hosted) | `post_read_only=True` (`ejobsite.py:225`) rests on documented pure-query semantics; live POST unprobed (DOCUMENTED) — retry posture must be re-confirmed at probe time (register #5 class) |
| gemcom | `api.gem.com` (REST list), `jobs.gem.com` (GraphQL POST detail) | source+host+platform, two host domains | POST `post_read_only=False` (`gem.py:239`) — single attempt; REST and GraphQL hosts charged separately |
| hibob | `{tenant}.careers.hibob.com`, header-carrying GET (Referer) | source+host+platform | non-public-read path: error statuses surface without context retry (family pack) — a 429 must still record the shared cooldown even though no retry follows (verify in merged context) |
| hirehive | `{tenant}.hirehive.com` | source+host+platform | payload `language` field does not affect domains |
| isolvedhire | `{tenant}.isolvedhire.com`; multi-MB sitemap only on shortfall | source+host+platform+**shared** | shared domain with ApplicantPro (G2); sitemap admission charged as platform-domain request |
| jobkit | board host (custom domain canonical, e.g. `jobs.rubyonrails.org`; `rails.jobkit.io` alias) | source+host (+platform? board engine — see G1) | host domain = canonical host from validated `entry_url`; alias host must never become a second uncharged domain — discovery canonicalization owns this |
| joincom | `join.com` (company GET, GraphQL POST, detail GET) | source+host+platform | POST `post_read_only=False` (`join.py:252`) single attempt; all three routes same host domain |
| polymer | `api.polymer.co` (shared) | source+host+platform | shared API host across tenants — host domain is the binding constraint; posting URLs on `jobs.polymer.co` validated, not fetched |
| rippling | `api.rippling.com` (shared) | source+host+platform | posting URLs on `ats.rippling.com` validated, not fetched — no admission for unfetched hosts |
| trakstar | `jsapi.recruiterbox.com` (shared) | source+host+platform | `hosted_url` on `{slug}.hire.trakstar.com` / `{slug}.recruiterbox.com` validated, not fetched |
| wpjobmanager | per-instance host (probe/terms/list/detail) | **source+host** (self-hosted) | probe requests admitted; per-instance Crawl-delay is a scheduler/polling constraint, not an admission (see G3) |

The 11 pre-existing connectors (Greenhouse, Ashby, BreezyHR, Comeet,
Lever, Manatal, Personio, Pinpoint, Recruitee, SmartRecruiters,
Workable) re-verify under the same checklist at Step 6; documented
caps already encoded by B (Lever 1 s spacing, SmartRecruiters
10 rps + 8 concurrent, Personio 15 min poll) must be confirmed
against the Gate 5 domain table, and Comeet's shared-operator domain
provisioned (G2). All 26 connectors route HTTP through
`ConnectorContext` — no direct httpx clients exist outside
`context.py` (verified by grep in D7) — so admission coverage is a
context-level property, not per-connector wiring.

### 2.3 Gaps D must see closed (B-owned, D-verified)

- **G1 — self-hosted domain set.** Gate 1B selection: WP Job Manager
  and eJobSite get **source + host** (no platform domain). B's
  `_configs_for` (`ratelimit.py:331-346`) always adds
  `platform:{key}`. A platform domain at 0.5 rps would serialize
  unrelated self-hosted boards against each other — conservative but
  contrary to the selection. Gate 5 contract must either special-case
  self-hosted platforms or record a selection amendment. **Partial.**
- **G2 — shared-domain provisioning.** The shared domain exists only
  when `source.config["shared_domain_key"]` is set
  (`worker.py:468`); nothing in B or D code sets it (grep-verified).
  ApplicantPro/iSolvedHire (shared core) and Comeet (shared operator)
  would silently run without their shared domain. The Gate 5 contract
  must name who provisions `shared_domain_key` (source onboarding /
  seed) and D verifies a seeded source actually produces the
  `shared:` key in admission traces. **Blocked until provisioned.**
- **G3 — Crawl-delay.** Wave 1a declarations claim per-instance
  robots Crawl-delay honoring (WP Job Manager, JobKit, eJobSite).
  Neither context implements Crawl-delay; Gate 1B classifies polling
  frequency as scheduler-side. D verifies at Step 6 that the
  scheduler enforces per-source poll floors for these engines, or
  the declarations are corrected. **Not measured.**
- **G4 — trailing-dot hosts.** `host_of` does not strip a trailing
  dot; `host.` and `host` would split domains. Minor; Gate 5
  canonicalization should state the rule. **Partial.**
- **G5 — cooldown cap.** `note_rate_limited` caps cooldown at 300 s.
  Longer Retry-After values rely on ingestion-level deferral (D
  public-read path returns the response). Step 6 verifies the
  composition: domain cooldown (≤300 s) + run deferral (full
  Retry-After) never admits early. **Not measured on integrated
  candidate.**

### 2.4 The context merge is the critical Step 6 surface — **blocked until merged candidate exists**

D and B both rewrote the request path in `context.py` from the same
pin base. B's tree has **no A21 streaming caps and no A24 pinning**
(grep-verified: no `MAX_RESPONSE`, `_pin_destination`,
`sni_hostname`, `aiter_bytes`), and its distributed loop
(`context.py:1096-1166`, B tree) follows redirects in ways that
conflict with D's A23 rules:

1. `public_read` 3xx passthrough is broken: `_send_once` returns the
   302, then the distributed loop follows it manually — BambooHR
   invalid-tenant detection and every `public_read=True` call site
   (39 across the 26 connectors) would change semantics.
2. 307/308 cross-origin POST bodies are forwarded (only 301/302/303
   are converted to bodyless GET) — A23 refuses these.
3. No cross-origin credential stripping: `client.request` rebuilds
   from client headers each hop, resending `Authorization`
   cross-origin — A23 strips it.
4. No per-hop A24 destination validation/pinning inside the
   distributed loop.

Integration package §3 assigns `ConnectorContext` to D as integration
writer with B reviewing the limiter surface. The merged context must
compose: B admission (per attempt, per hop, against actual-host
domains) **around** D's send path (A24 pin → A21 streaming cap →
A23 redirect rules → public_read passthrough → POST single-attempt
rule). D's Step 6 verification (§2.6) is written against that
composition; neither tree alone is acceptable.

### 2.5 What B Gate 2B / Gate 5 evidence must contain for D to verify

1. Gate 2B acceptance record: WAL bound disposition (lifecycle basis
   or re-measurement), storage budget disposition (DEP-E-S5 already
   accepted the 9.28 MiB provisional), strict-spacing disposition
   (margin sizing + re-run of the transport harness; until then
   strict domains are "reservation-spaced with measured transport
   shrink", never claimed strict at transport).
2. Versioned contract at Gate 5: domain-derivation function semantics
   (canonicalization incl. G4), per-platform domain sets (G1),
   shared-key provisioning contract (G2), constraint semantics per
   domain kind (rate/burst/concurrency/daily-quota/polling kept
   distinct), cooldown composition (G5), deadline/rejection
   semantics (rejection consumes nothing), fairness claim order,
   reservation grace + send-margin values, migration final number +
   RLS/revoke parity, and the conformance test suite D re-runs.
3. Measured bounds on PG16+PG17: zero slot violations / early
   dispatches, admission p95, WAL per admission (lifecycle basis),
   pruned state size, observed dispatch pacing reported separately
   from admission correctness (M28 three-claim separation).
4. The 4.0 s persistence reserve stays held until Gate 3 Step 2 is
   approved; the Gate 5 contract pins the reserve D's detail-budget
   derivation consumes.

### 2.6 Step 6 re-verification procedure (D executes on integrated candidate)

1. **Merged-context conformance matrix** — one test per cell, all
   must pass: A21 oversized/decompression-bomb/declared-length;
   A23 redirect bound, cross-origin credential strip, 307/308
   cross-origin refusal, 301/302/303 bodyless conversion,
   `public_read` 3xx passthrough; A24 rebinding answer blocked,
   pinning (Host + SNI), private IP literal blocked; POST
   single-attempt vs `post_read_only=True`; **each of the above
   with the distributed limiter active**, asserting admission traces
   (domain keys per hop/attempt) match §2.2.
2. **Admission-trace assertions per connector family**: for each of
   the 26 connectors, a MockTransport run asserting every send
   (list/detail/robots/sitemap/POST/redirect hop/retry) produced
   exactly one admission against the expected source/host/platform
   (/shared) keys; cross-host redirect charges the destination
   host; 429 sets cooldown on host+platform(+shared) and the next
   admission waits; deadline rejection consumes nothing (domain
   state byte-identical).
3. **DB suite on disposable PG16 + PG17**: B's
   `tests/db/test_ratelimit_db.py` (15) + D's
   `tests/db/test_connector_ingestion.py` (30) green on both
   engines; full `tests/db` per §4.3.
4. **Transport-spacing harness re-run** on the integrated candidate
   (B's `gate2b-spacing` method): server-received gaps reported
   separately from admission slots; strict-spacing claims only at
   the strength the transport evidence supports.
5. **Shared-domain proof**: seeded ApplicantPro + iSolvedHire
   sources contend on one `shared:` domain (G2 closed by evidence,
   not by config inspection).
6. Re-run the full shared-security suite (932 baseline) — count may
   grow with merged-context tests; any shrink is a stop.

---

## 3. Extraction-contract v1 compatibility (DEP-C-16 audit)

Frozen v1 source: Track C Gate 1 freeze §11 (10-field set, final;
supersession mapping from the D3 draft recorded there). Declarations
audited: the 15 Wave 1a declarations in
`remaining67-wave1a-2026-12-08/family-{a,b,c,d,e,f}/README.md`.

### 3.1 Field presence — **pass**

All 15 declarations present; all 10 frozen v1 fields present in
15/15 (machine-checked in D7). No draft field names used. Posture
correct everywhere: F acknowledgement state (0 classes permitted,
derivation not permitted) and the four-permission distinction
(bounded live-verification / production extraction / publication /
skill-derivation) stated in all 15.

### 3.2 Semantic gaps by field — **partial overall**

| Field (frozen content) | Finding |
|---|---|
| `description_availability` (listing/detail/both/none + completeness qualifier) | Prose values ("detail-required", "listing-inline") map cleanly but are not canonical enum values; completeness qualifier with length evidence present only for ApplicantPro/iSolvedHire (truncated-capture qualifier) and Gem (full). Normalize to enum + qualifier at refresh. |
| `description_format` (format + sanitization notes) | Format stated 15/15; sanitization notes only in Family C ("inert escaped text"); Families E/F state upstream HTML stored verbatim without naming where sanitization happens (downstream render/search). Add the sanitization-owner note. |
| `detail_fetch_route` | **Pass** — endpoint + method + identity check stated; HiBob/eJobSite "none" with reason. |
| `detail_budget_class` (shared 20/run counter consumption class) | Only ApplicantPro/iSolvedHire state the shared 20/run budget explicitly. A/D state attempt class ("optional enrichment, single attempt") without counter consumption; Eightfold "bounded by derived detail budget" (no 20/run figure); Polymer "one detail GET per posting" (convergence ⌈N/20⌉ unstated); JOIN/ADP "1+N" (no counter class); JobKit sitemap-diff resolutions (≤500/run, "listing work") need an explicit ruling on whether resolution fetches consume the detail counter. Ingestion-side classification (benchmark.md): detail-required = ApplicantPro, iSolvedHire, Polymer, BambooHR, Rippling, HiBob, Eightfold, JOIN, ADP; listing-inline = HireHive, Trakstar, WP Job Manager, JobKit, Gem, eJobSite. Two internal inconsistencies to reconcile at refresh: (a) benchmark.md classes HiBob detail-required, but the HiBob declaration is listing-inline with no detail route — one of the two is wrong; (b) benchmark.md states "connectors never fetch details inside `list_page`", but the ApplicantPro/iSolvedHire declarations place completeness-critical detail-endpoint probes (sitemap cross-check / fallback) inside `list_page` under the `.detail` operation class — the coordinator must rule whether those probes consume the shared 20/run detail counter or a listing-completeness allowance, and both documents must then agree. Refresh must state counter consumption per platform. |
| `rate_domain` (source+host+platform, Track B) | Declarations predate the Gate 1B domain set: mostly per-host only. Only Family F states source/host/platform. Missing: shared domain for ApplicantPro/iSolvedHire; self-hosted source+host set for WP Job Manager/eJobSite; Crawl-delay mechanism (G3). Refresh against Gate 5 domain table. |
| `extraction_state_mapping` (outcomes → M19 states incl. retryable/terminal) | Only Family E maps to M19 states explicitly (needs_detail / enriched / transient / permanent-unavailable / confirmed-removed). A/D map fields; B maps enums + closure; C maps ingestion completeness (listing_complete/incomplete/invalid-tenant), not extraction states; F maps closure states (open/accounted-closed). 13/15 need an M19 addendum mapping each connector outcome (detail success / detail 404 / transient HTTP / parse drift / empty description / budget deferral) to the frozen M19 states (pending, failed_transient, budget_deferred, unavailable_retryable, outdated; success/none_recognized, failed_permanent, unavailable_terminal, permission_blocked). Note: with 0 M23 classes permitted, every platform's skill-extraction state is currently `permission_blocked` — implied by `permission_basis` but nowhere stated in the mapping. |
| `description_languages` (expected languages for V1 stratification) | Honest but thin: payload language field retained for Rippling/HireHive (pass); ADP pinned by tenant `lang` (pass); JOIN German-market sample (partial); ApplicantPro/iSolvedHire English observed manually (partial); 10 platforms "not measured / single-language assumed". V1 stratification for those 10 is unsupported until live captures are measured — label stays not measured, never estimated into strata. |
| `description_stability` (change-detection basis = hash input definition) | Pass: Gem `hash(id, title, content, updated_at)`, Eightfold list-hash inputs, ApplicantPro/iSolvedHire listing-field hash inputs + sitemap `lastmod`. Partial: A (description HTML bytes — no canonicalization; byte-level HTML instability risks spurious re-extraction, RM-19 class), D JobKit/eJobSite ("content hash" / "field hash" without field lists), WP Job Manager (bytes + `modified_gmt`, acceptable but state hash input explicitly). Fail vs tightened definition: C ("payload at fetch, re-read in full" — no hash input; relies on downstream `description_hash` unstated), F ("SSR embedded JSON basis; trigger = contract failure" — no hash input definition). |
| `permission_basis` (M23 class ID + F ack state + checklist reference) | Posture pass 15/15; **no M23 class ID anywhere** (no class assigned yet — per-platform checklists outstanding, so this is an honest absence, not an error). Explicit checklist references only in Families A/D (QF routes) and E (QF-02/QF-07 + ack file + robots snapshot — strongest). B/C/F cite the acknowledgement + read basis without a checklist reference. Refresh at F re-acknowledgement with class IDs. |
| `coverage_claim_basis` | **Stale 15/15**: family packs say DOCUMENTED / live-verification pending; central M10 upgraded 11 to live-verified (bamboohr, rippling, eightfoldai, hirehive, polymer, trakstar, wpjobmanager, jobkit, applicantpro, isolvedhire, adp) and left 4 DOCUMENTED with named unblocks (hibob Referer 401, gemcom GraphQL POST unprobed, ejobsitesoftwarecom POST unprobed, joincom GraphQL POST unprobed). Refresh all 15 with M10 evidence references; keep IMPLEMENTED vs machine TESTED/VERIFIED (0) distinct. |

### 3.3 Refresh obligations at integration (D-owned)

1. Rewrite the 15 declarations against the frozen field contents
   (enum values, counter classes, Gate 5 domain sets, M19 mappings,
   hash inputs, M10 coverage basis). Declarations live in connector
   specs; the refresh lands with the D slice at Step 6.
2. The 11 pre-freeze connectors need v1 declarations before their
   coverage claims stand under contract v1 (freeze §11:
   "pre-freeze connectors re-verified before coverage claims
   stand"). D7 scope was Wave 1a; Step 6 must schedule the 11.
3. No declaration change alters runtime behaviour; this is a
   contract-conformance refresh, gated by C's consumption at Gate 3.

---

## 4. Coverage / registry reconciliation + migration lineage

### 4.1 Coverage claim 26/52 — **pass**

- `docs/coverage.md`: 26 rows `IMPLEMENTED`, 52 rows `OUTSTANDING`
  (counted in D7); summary table states Implemented 26 / Tested 1
  (machine snapshot 0) / Live-verified 1 hosted (machine snapshot 0)
  / Unsupported 52 — the machine TESTED/VERIFIED zeros are correctly
  distinguished from local evidence.
- `docs/platforms.md`: frozen inventory 58 ATS + 20 boards = 78;
  26 + 52 = 78 reconciles.
- Registry: 26 registrations (`registry.py:141-170` — Greenhouse +
  10 S7 + 15 Wave 1a), each disabled-by-default (no source created
  enabled, no publication approval).
- DB collection re-measured in D7 (collect-only, read-only):
  **277 tests collected**, exit 0, with `PYTHONPATH` pinned to the
  D tree. Environment caveat recorded: the shared venv resolves
  `jobindex` to the older `repo/src` unless `PYTHONPATH=<tree>/src`
  is pinned — an unpinned collect produced 208 + 6 import errors
  against the wrong tree. Every integration command in §4.3 pins
  `PYTHONPATH` for this reason (test-identity discipline).

### 4.2 Migration 0026 lineage — **pass locally; renumbering required at landing**

- `0026_wave1a_coverage`: `down_revision = "0024_s7_coverage"`
  (`migrations/versions/0026_wave1a_coverage.py:31-32`), data-only
  idempotent UPDATE of the 15 platform keys, downgrade restores
  `outstanding`; hosted application explicitly not authorized.
- `alembic heads` (D7): `0018_task_e_eligibility_flag` (retired
  second head) + `0026_wave1a_coverage` — bare `alembic upgrade
  head` remains forbidden; explicit revisions only.
- Landing order (integration package §1): E `0025` → B limiter
  (reparented to 0025) → F M-F2 → M-F4 → M-F3 → M-F1 → C Gate 3
  schema → **D coverage last**: reparent `down_revision` to the
  landed head, rename file + `revision` string together to the
  coordinator-allocated number, update lineage tests in the same
  commit, re-verify up/down/re-up on PG16 **and** PG17 at the final
  number before landing.
- PG16 cycle: pass (Wave 1a evidence, 15/15 rows). **PG17 cycle:
  not measured** — required before landing (integration package §1
  rule b).

### 4.3 PG17 verification outstanding + exact integration commands

Outstanding: (a) 0026 (renumbered) PG17 up/down/re-up cycle;
(b) full `tests/db` PG17 parity on the integrated candidate (S1
matrix provides the CI leg; local parity run precedes the operator
patch); (c) limiter DB tests PG17 on the merged context (§2.6).
Commands for the integration run (disposable clusters only; pin
`PYTHONPATH`; explicit revisions; never bare `head`):

```bash
cd <integrated-candidate>
export PYTHONPATH=$PWD/src
PY=~/workspace/jobindex-q22/venv/bin/python

# 1. Guard re-measure (collection only, no DB needed)
$PY -m pytest tests/db --collect-only -q | grep -cE "tests/db/test.*::"

# 2. Migration cycle at final number, per engine (repeat for PG16)
export JOBINDEX_DATABASE_URL="postgresql+asyncpg://<user>:<pw>@127.0.0.1:<pg17-port>/<disposable-db>"
~/workspace/jobindex-q22/venv/bin/alembic upgrade <final_d_revision>
~/workspace/jobindex-q22/venv/bin/alembic downgrade <landed_head_before_d>
~/workspace/jobindex-q22/venv/bin/alembic upgrade <final_d_revision>
# assert: 15 platform rows implemented; downgrade restored outstanding

# 3. Full DB suite, twice per leg (S1 pattern), PG16 then PG17
$PY -m pytest tests/db -q
$PY -m pytest tests/db -q

# 4. Offline regression + static checks
$PY -m pytest tests/ -q -m "not db"
~/workspace/jobindex-q22/venv/bin/ruff check src tests
~/workspace/jobindex-q22/venv/bin/mypy src

# 5. Coverage snapshot (offline; write to a separate file, retain summary)
$PY -m jobindex.cli coverage --no-db --dry-run
```

Preconditions to verify before running: conftest protected-DSN set
includes `q26_deployment_125k` (E-owned hardening); the disposable
DSN passes the test-database safety guards unweakened; VM load
recorded with timings (contended ≠ acceptance).

### 4.4 S1 workflow hardcoded-0024 items — **operator patch must cover all**

`.github/workflows/s1-postgresql-verification.yml` (D tree read):
`EXPECTED_DB_TEST_COUNT: "247"` (line 18); upgrade steps target
`0024_s7_coverage` (lines 105-110, 607-612); re-upgrade assertion
`test "$applied" = "0024_s7_coverage"` (line 629); role-grant /
snapshot table lists frozen at the 0024 schema. The cumulative
operator patch (integration package §5) must therefore update:
migration target + assertion + guard value + table lists (E/B/F/C
new tables) + SEC-14 hardening + WS-A S1 role step — not the count
alone. D's standalone 247→277 patch
(`wave-end/OPERATOR_GUARD_PATCH.md`) is superseded by the cumulative
patch; 277 is a D-tree measurement, never an input to the integrated
guard.

---

## 5. DEP-D-2026-12-08-01 — tenant-host URL policy (design only)

### 5.1 Root cause — **verified from code**

- `validate_posting(posting, platform_key)`
  (`src/jobindex/db/ingestion.py:83-106`) resolves the URL policy by
  platform only: `policy = platform_url_policy(platform_key)`
  (`ingestion.py:96`); `None` ⇒ reject `"no_url_policy"`
  (`ingestion.py:97-98`).
- The three multi-instance board engines (WP Job Manager, JobKit,
  eJobSite) intentionally have **no platform policy**
  (`src/jobindex/db/url_policies.py:65-74`): their posting hosts are
  per-tenant origins, so no fixed host/suffix set can express them.
- Result: every posting from the 3 engines is rejected
  `no_url_policy` at both call sites — listing
  (`ingestion.py:435`) and detail revalidation
  (`ingestion.py:521`) — even though `source` and `tenant` are
  already in scope at both (tenant built at `ingestion.py:368` from
  `source.tenant_key/entry_url/discovery_url`).
- Existing tests prove only the fail-closed default and persistence
  under a **test-registered** policy
  (`tests/db/test_connector_ingestion.py:601-609,691-710`);
  production resolution does not exist. Connectors validate
  tenant-host URLs in-connector meanwhile (identity checks), so no
  unsafe URL can persist — the failure mode is safe incompleteness,
  not exposure. **Fail-closed meanwhile: pass.**

### 5.2 Fix design (coordinator-owned ingestion-template change; D makes zero edits to `db/ingestion.py` under M11)

1. **Resolve once per ingest, before the fetch phase, outside any
   DB transaction** (lock-short-transactions discipline: policy
   resolution is pure computation over the validated source row; it
   must not extend the persistence transaction). Resolution order:
   (a) registered platform policy if one exists (23 platforms,
   byte-identical behaviour); (b) for the 3 multi-instance engines,
   derive an **exact-host policy** from the source's validated
   `Tenant.entry_url` host — HTTPS, exact host, `board_hosts` = same
   host — canonicalized by the platform's own discovery rule
   (`wpjobmanager.py:88,188-189`; `jobkit.py:76,164-165`;
   `ejobsite.py:99,163-172`). Never derive from posting-supplied
   URLs. (c) Fail closed (`no_url_policy`) when the entry_url host
   cannot be canonicalized by the platform rule or the tenant is
   not validated.
2. **Thread the resolved policy** into `validate_posting` at both
   call sites (resolved-policy parameter; keep the platform-only
   path unchanged for the other 23 platforms). Per-posting rejection
   semantics unchanged (rejection never fails the listing);
   incomplete runs still close nothing.
3. **Mirror the resolver in search wiring.** Search resolves
   per-source policies from a dict keyed by
   `source_key_for(platform, tenant)` (`db/search.py:697-715,
   1785-1788`). The publication layer must build tenant-host
   policies for approved board-engine sources from the same
   resolver, else persisted jobs stay link-suppressed — fail-closed
   at read (safe) but silently incomplete. One resolver, two
   consumers; no duplicated derivation logic.
4. **Alias rule:** policy host = canonical tenant host from
   `entry_url` (JobKit: `jobs.rubyonrails.org`). Alias hosts
   (`rails.jobkit.io`) are resolved by discovery canonicalization
   at onboarding, never by widening the policy to a suffix.
5. **Sequencing:** lands with the B/E ingestion-template sequence at
   integration step 6 (integration package §7), after E's template
   and B's claim-fencing changes; D re-verifies the 3 engines after
   landing (DEP-G-10 release condition), including A24
   DNS-rebinding validation on actual tenant-host destinations
   incl. redirects.

### 5.3 Adjacent findings (same defect class)

- **Eightfold vanity domains:** policy suffix `.eightfold.ai` only
  (`url_policies.py:78`); vanity career hosts fail closed
  `invalid_source_url`. Same resolver pattern applies if the
  coordinator/F accept per-tenant Eightfold policies — decision
  needed, not assumed.
- **Trakstar legacy domain (new in D7):** the connector accepts
  `hosted_url` on `{slug}.hire.trakstar.com` **or**
  `{slug}.recruiterbox.com` (`trakstar.py:154-173`), but the
  platform policy carries only suffix `.hire.trakstar.com`
  (`url_policies.py:86`). Legacy-domain tenants' postings are
  rejected `invalid_source_url` — fail-closed (safe) but
  incomplete. Fix is a one-line policy-table correction
  (add `.recruiterbox.com` suffix) in the same coordinator-owned
  change; D flags it, coordinator lands it. **Partial (defect
  confirmed by code read; live legacy-tenant impact not measured).**

### 5.4 Test obligations (fix acceptance)

1. Resolver unit tests: canonical host, alias host, deceptive
   suffix (`evil-example.com` vs `example.com`), userinfo, non-
   default port, `http://` entry_url, uppercase host, trailing
   dot — exact-host match only.
2. DB tests replacing the test-registered-policy fixture with
   production resolution: board-engine postings persist under the
   derived policy; unvalidated tenant still `no_url_policy`;
   off-host apply URLs filtered; incomplete run closes nothing
   (unchanged).
3. Search-layer test: an approved board-engine source's jobs render
   links (policy present via the mirrored resolver); unapproved
   source stays suppressed.
4. Regression: the 23 fixed-policy platforms byte-identical
   (existing ingestion suite green unmodified); Trakstar
   legacy-domain posting persists after the suffix correction;
   Eightfold vanity behaviour matches the coordinator/F decision.

---

## 6. Step 6 integration readiness checklist

### 6.1 Queue dependencies (integration package §7 order)

| Step | Landing | State at D7 | D dependency |
|---|---|---|---|
| 1 | A §37 (closure docs) | preserved `e736244c…` | none |
| 2 | B §39/§39.2 + register base; E §40–42 + `0025` | B preserved `32b74765…`; E preserved `33240db2…`, Phase 3 executing unverified | E template is DEP-D-01's landing vehicle (§5.2) |
| 3 | B limiter (`0026` reparented, B5 content, Gate C contract) | Gate 2 preserved `02bec4d0…` (main-parented base deviation — content-snapshot treatment per integration package §6); Gate 2B acceptance **partial** (WAL/storage/strict-spacing dispositions pending); Gate 5 contract not yet published | §2.5 evidence must exist before D re-verification |
| 4 | F M-F2 → M-F4 → M-F3 → M-F1 + §44; SEC register | F complete + preserved `c740adbc…` | A22 F-review (§1.3) decided here or explicitly deferred |
| 5 | C §45 (Gates 0–2 docs/code; no Gate 3 schema) | preserved `a274dce4…`; Gate 3 blocked (DEP-C-32/33, M24) | DEP-C-16 refresh (§3.3) consumed by C at Gate 3 |
| 6 | **D Wave 1a + renumbered coverage migration + §46; DEP-G-10 policy resolution** | preserved `200bd4c6…`; PG17 cycle outstanding | this document |
| 7 | §47 Gate C record; full local regression PG16+PG17 | — | §4.3 commands |
| 8 | Guard re-measure → cumulative operator patch → Uzair S1 | — | §6.2 |
| 9 | Unfreeze; tracks rebase | — | — |

Integration execution itself remains gated on Uzair's decision #9.
**Blocked (approval), correctly.**

### 6.2 Operator patch + S1 prerequisites

- D standalone patch (247→277) prepared and preserved in Wave 1a
  evidence — **superseded** by the cumulative patch (SEC-14 + WS-A
  S1 role step + integrated guard + §4.4 workflow items). Do not
  apply the standalone patch.
- Guard value = collection measured on the **integrated candidate**
  (§4.3 step 1). Standalone counts (B 262 / D 277 / E 302 / F 302)
  are tree-local and must never be summed or patched directly.
- Patch protocol: coordinator prepares exact diff, verifies
  `git apply --check` locally and records expected S1 blob
  before/after; **Uzair applies + dispatches S1** (Muse never edits
  workflow files or dispatches Actions). Guard stays 247 until then.
- S1 dispatch prerequisites: integrated candidate landed on
  `final-backend-integration`; local PG16+PG17 regression green
  (§4.3); migration cycles at final numbers green both engines;
  DEP-D-01 fix landed or explicitly deferred with fail-closed
  retained; no duplicate S1 dispatch; S4 not dispatched (U-D5).

### 6.3 D-side entry criteria for Step 6 (all must hold)

1. B Gate 5 versioned contract published; G1/G2 dispositions
   recorded (§2.3).
2. Merged `context.py` passes the §2.6 conformance matrix.
3. DEP-C-16 declarations refreshed (§3.3) in the D slice.
4. Coverage migration renumbered + PG17 cycle green (§4.2-4.3).
5. DEP-D-01 fix landed via coordinator template change, or
   fail-closed explicitly carried with the 3 engines' persistence
   labelled incomplete (never silently).
6. A22 F-review pack delivered; F decision recorded (accept partial
   or commission streaming guard).
7. Checkpoint §46 + register appends ready; preservation push of
   the integrated D slice blob-verified before S1.

---

## Skipped items

- No DB test execution and no disposable-PG use in D7 (task scope:
  preparation only). All DB-suite figures cited are prior Wave 1a /
  B Gate 2 measurements, labelled as such.
- Live re-verification of the 4 DOCUMENTED platforms (hibob, gemcom,
  ejobsitesoftwarecom, joincom) — register #4/#5 decisions, not D7.
- Hosted behaviour of every mechanism (limiter, spacing, caps) —
  not measured anywhere in this program yet (M29); D7 claims are
  local/offline only.
- The 11 pre-freeze connectors' DEP-C-16 declarations (§3.3 item 2)
  — scheduled at Step 6, not audited here beyond the obligation.
- Wave 1b connector preparation — sibling D7-adjacent assignments
  (D1–D6, D8) own it.

## Risks

1. **Context merge risk (highest):** D and B rewrote the same
   request path; a careless merge silently drops A21/A24 or breaks
   `public_read` semantics across 39 call sites. Mitigation: §2.6
   conformance matrix as a hard gate; D owns the file, B reviews
   the limiter surface.
2. **Shared-domain silence:** without `shared_domain_key`
   provisioning, ApplicantPro/iSolvedHire/Comeet run without their
   shared quota domain — an upstream-courtesy and correctness risk
   that produces no error. Mitigation: G2 evidence requirement
   (§2.6 item 5).
3. **Strict-spacing overclaim:** reservation spacing ≠ transport
   spacing (measured shrink ≤66 ms locally, hosted not measured).
   Any "strict 1 s" claim to an upstream before the margin re-run
   would be false. Mitigation: M28 three-claim labelling retained.
4. **A22 residual:** post-parse HTML bounds leave transient
   memory/CPU amplification bounded only by the 64 MiB body cap.
   Acceptable only as an explicit F decision, not by default.
5. **Guard miscount via environment:** the shared venv resolves
   `jobindex` to a stale tree unless `PYTHONPATH` is pinned (§4.1);
   an unpinned collection would set a wrong S1 guard. Mitigation:
   pinned commands + collect-only cross-check on the candidate.
6. **DEP-C-16 staleness:** C Gate 3 consuming unrefreshed
   declarations would bake wrong M19 mappings and stale coverage
   bases into the extraction contract. Mitigation: §3.3 refresh is
   a Step 6 entry criterion.
7. **Fail-closed incompleteness mistaken for coverage:** DEP-D-01
   (3 engines persist nothing) and the Trakstar legacy-domain gap
   mean "26 implemented" overstates persistable coverage until §5
   lands. Coverage labels must keep IMPLEMENTED distinct from
   persistable until then.
