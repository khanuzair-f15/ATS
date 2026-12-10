# D8 — DOCUMENTED-route unblock probe packets (PREPARATION ONLY)

Assignment: Track D D8 under JI-PROMPT-2026-12-08-07. **No live probe was
executed for this document; no live request of any kind was made.**
Live-probe authorization is a pending Uzair decision — §6 of each packet
carries the exact wording he would grant. Skills: @ponytail,
@karpathy-guidelines, @evidence_labelled_engineering_reports — all
available and read.

Scope: Wave 1a's 4 DOCUMENTED platforms (live-verification ledger
2026-12-08, `remaining67-wave1a-2026-12-08/live-verification/README.md`):
HiBob, Gem, JOIN, eJobSite. The other 11 Wave 1a platforms are
live-verified and out of scope.

## 0. Common controls (apply to every packet; packets cite this section)

**M10 bounds (binding):** ≤3 tenants per platform; ≤150 requests per
platform total (ledger in each packet counts every request incl. robots
and retries); 0.5 rps per host, concurrency 1; honest UA
`JobIndex-Research/1.0 (+https://github.com/khanuzair-f15/ATS)`; robots.txt
snapshot fetched and recorded **before** any other request to that host;
disallowed paths are never fetched.

**Stop conditions (hard):** 429 → honour `Retry-After` once, then stop
that platform; any challenge/anti-bot response (`AccessRestricted`) →
stop; 401/403/login redirect → stop (except HiBob's *expected* no-Referer
401 control probe, Packet 1 step 3, which is itself the measurement);
any response requiring credentials → stop. No token/account creation, no
hosted writes, no publication, no UA spoofing, no alternate-egress retry
to evade a stop.

**A21–A24 controls (shared infrastructure, verified at Wave 1a milestone
1; A22 partial — post-parse HTML bounds, Track F review item):** all
probe traffic runs through `ConnectorContext` (never raw HTTP): A21
response-byte + decompression caps (64/32 MiB as resized to measured
legitimate payloads); A22 parser depth/node bounds on every parse; A23
authenticated-redirect policy (redirects bounded, host-validated, no
credential/header carry across origins, POST bodies never re-sent
cross-origin); A24 logging redaction + DNS-rebinding validation on the
**actual connection destination** (IPv4/IPv6, incl. every redirect hop).
POST retries only where read-only semantics are verified (WS-F policy,
§5 below); unverified POSTs run `post_read_only=False` — single attempt.

**Permission separation (binding on every packet):** the four permissions
stay distinct — (i) bounded live-verification permission (what Uzair
would grant here), (ii) production extraction (NOT authorized; connectors
stay disabled-by-default), (iii) publication approval (none), (iv)
skill-derivation permission (none; M23 F acknowledgement = 0 classes
permitted for all four platforms). A 200 response proves none of (ii)–(iv)
and does not by itself prove completeness — completeness is proven only
by the oracle arithmetic named in each packet. Probe results may upgrade
a platform's *evidence label* (DOCUMENTED → live-verified); they change
no permission state.

**Evidence pack (R3 format, captured per probe):** tenant slug(s) +
sourcing; robots snapshot hash + allow/disallow reading for every path
fetched; timestamped request ledger (endpoint class, status, bytes) vs
budget; completeness arithmetic; SHA-256 of sanitized captures committed
as fixtures (what was sanitized recorded); disposable-PG16 run outcome
(fetch_run linkage ≥1 job for live-verified); DEP-C-16 v1 declaration
re-confirmation; verdict line. Stored at
`remaining67-wave1b-prep-2026-12-08/d8-probes/evidence/<platform>/`
with a README per folder.

**Label outcomes:** live-verified = probe success criteria met in full;
DOCUMENTED = probe ran but a named sub-gap remains (state it); BLOCKED =
named external blocker (robots/auth/challenge) with unblock path.
Implemented (coverage state) is unaffected by probe outcome.

---

## Packet 1 — HiBob (Referer-header tenant rule)

### 1.1 Blocker + evidence

DOCUMENTED because the M10 text-fetch route cannot set headers: GET
`iren.careers.hibob.com/api/job-ad` without Referer returned **401**
(live-verification ledger, 2 requests), confirming the Referer
requirement live but leaving the 200 path unmeasured in Wave 1a.
Secondary gaps (family-a README, HiBob gaps): `jobAdDetails` inner field
names INFERRED (discovery sample truncated at 4 KiB of 2,870,486 bytes,
inside `filterGroups`); no count oracle recorded → oracle class
**PARTIAL → Completeness.WINDOWED**, `total_expected=None`, absence never
closes jobs. Spec: `specs/hibob.md` (endpoint VERIFIED 2026-12-07 with
Referer; field names INFERRED). Connector: `hibob.py:201-204` sends
`Referer: https://{slug}.careers.hibob.com/jobs` via the header-carrying
GET path (public_read strips custom headers), redirects unfollowed.

### 1.2 Objective + success criterion

Objective: execute the connector's exact request shape live and pin the
inner field names. **Success (→ live-verified):** 200 JSON with
`jobAdDetails` array; every consumed field name in `hibob.py` (id, title,
site, workspaceType, employmentType, applyUrl, description blocks)
confirmed present with expected types in ≥1 full ad entry; connector
parses the live payload without `ConnectorParseError`; disposable-PG16
run links ≥1 job to a complete fetch_run. Oracle arithmetic: HiBob has
no total-count oracle — completeness stays WINDOWED; the probe proves
*shape + count recorded*, cross-checked against the `/jobs` HTML
job-link count if extractable (spec completeness proof). A WINDOWED
live-verified label is the ceiling; FULL requires a future oracle
(**not measured**, out of probe scope).

### 1.3 Bounded procedure

Tenant: `iren` only (discovery sample tenant; slug copied from sample,
never guessed). Host: `iren.careers.hibob.com`.

| # | Request | Purpose |
|---|---|---|
| 1 | GET `/robots.txt` | Snapshot + reading (discovery snapshot on file, hash `c9e40630…`; re-snapshot) |
| 2 | GET `/api/job-ad` with `Referer: https://iren.careers.hibob.com/jobs`, `Accept: application/json` | The measurement: 200 + full payload (expect ~2.9 MB; A21 caps sized for it) |
| 3 | GET `/api/job-ad` **without** Referer (control) | Confirm 401 behaviour (INFERRED → measured); expected 401 is the success signal for this step, not a stop |
| 4 | GET `/api/career-site` | Company/branding cross-check (spec VERIFIED endpoint) |
| 5 | GET `/jobs` (HTML) | Job-link count cross-check vs `len(jobAdDetails)` |
| 6 | Connector run on disposable PG16 against captured payload | fetch_run linkage (offline replay of captured bytes; no extra live request) |

Budget ledger: 5 live requests planned; hard cap 150; retries: GETs
retry per shared policy (deadline-bounded, Retry-After honoured) — the
header-carrying path surfaces 429/5xx at once (family-a note), so a 429
stops the platform after one Retry-After-honoured pause. Rate 0.5 rps.
A21–A24 per §0; the 2.9 MB payload is the A21 sizing case — record
actual bytes. Redirects: unfollowed on this path; any 3xx is recorded
as evidence (invalid-tenant signal class), not followed.

### 1.4 Permission separation

M23 `permission_basis`: 0 classes acknowledged, derivation not permitted
(family-a DEP-C-16 declaration). Probe establishes: endpoint behaviour
with/without Referer, inner field names, WINDOWED completeness evidence.
Probe does **not** establish: publication permission, extraction
authorization, skill-derivation permission, or FULL completeness.

### 1.5 Evidence pack

§0 pack plus: full `jobAdDetails[0]` entry (sanitized) as the pinned
fixture replacing the truncated sample; field-name confirmation table
(consumed name → observed name/type → match/mismatch); 401-control
result; `/jobs` link count vs array length; payload byte size.

### 1.6 Failure branches

- 200 but field names differ → stay DOCUMENTED; correct `hibob.py` +
  fixture under a follow-up change, re-probe once (counts against the
  150 cap). Label: DOCUMENTED (field-name gap measured).
- 401 **with** Referer → BLOCKED (header rule changed / auth added);
  unblock: spec re-discovery, no credential workaround.
- 403/challenge → BLOCKED per §0 stop; unblock: none within policy.
- Empty `jobAdDetails` with 200 → valid WINDOWED empty page only if
  `/jobs` also shows zero links; otherwise DOCUMENTED (count mismatch).
- 5xx/timeout → one bounded retry per policy, then DOCUMENTED
  (transport not measured to completion).

### 1.7 Decision ask (exact wording)

> "I authorize a bounded live-verification probe of HiBob tenant `iren`
> (≤150 requests, 0.5 rps, robots snapshot first, stop on
> 429/challenge/auth) executing Packet 1 of D8 PROBE_PACKETS.md,
> including the no-Referer control request. This grants bounded
> live-verification permission only — no production extraction, no
> publication, no skill derivation."

---

## Packet 2 — Gem (GraphQL POST count cross-check + unknown-slug)

### 2.1 Blocker + evidence

DOCUMENTED because the GraphQL count cross-check is a POST the
text-fetch route did not probe, and unknown-slug behaviour is
unmeasured (live-verification ledger: REST GET 200, 1 posting, full
shape; 2 requests). Family-b gaps: (1) unknown-slug REST behaviour
unverified — `test_unknown_slug_gap_*` pins the gap; (2) exact GraphQL
query documents are spec-derived (discovery GraphQL listing capture
timed out; only detail shape captured) — operation/field names pinned
by contract tests, unconfirmed live; (3) GraphQL POST read-only
semantics unverified → `post_read_only=False` on every POST
(`gem.py:34,234-239`). Spec: `specs/gemcom.md`. Oracle class:
**WINDOWED** — REST 200 + valid array is the listing; GraphQL
`JobBoardList` count sets `total_expected` for reconciliation
(family-b arithmetic: REST 3 vs GQL 3 → 3; mismatch → total_expected =
GQL count, ingestion reconciles incomplete, nothing closes).

### 2.2 Objective + success criterion

Objective: confirm the pinned GraphQL documents live, measure
unknown-slug behaviour on both surfaces, and test POST read-only
semantics. **Success (→ live-verified):** (a) `JobBoardExternal`
returns boardId for slug `gem`; (b) `JobBoardList` count == REST array
length (oracle arithmetic reconciles); (c) `ExternalJobPosting` detail
returns the pinned fields for the live posting; (d) unknown-slug probe:
REST behaviour observed + GraphQL `jobBoardExternal: null` confirmed
(invalid-tenant ≠ empty-board proven); (e) identical repeated count
POST returns identical count with no session state (read-only evidence
for the WS-F flip decision); (f) PG16 run links ≥1 job. Ceiling:
WINDOWED live-verified (no REST total field exists).

### 2.3 Bounded procedure

Tenants: board `gem` (discovery-verified; live REST re-confirmed
2026-12-08). Invalid-tenant probe slug: a deliberately non-existent
slug (e.g. `jobindex-nonexistent-probe`) — this is an invalid-tenant
*measurement*, not tenant enumeration; exactly one such slug, both
surfaces, no dictionary probing. Hosts: `api.gem.com` (REST),
`jobs.gem.com` (GraphQL) — separate per-host limiter domains.

| # | Request | Purpose |
|---|---|---|
| 1 | GET `jobs.gem.com/robots.txt` + `api.gem.com` robots check | Snapshot (discovery: 404, no robots published — re-confirm) |
| 2 | GET `api.gem.com/job_board/v0/gem/job_posts/` | REST listing (re-baseline count N) |
| 3 | POST `jobs.gem.com/api/public/graphql/batch` `JobBoardExternal(vanityUrlPath:"gem")` | boardId resolution; confirm pinned document |
| 4 | POST batch `JobBoardList(boardId)` | Count cross-check: count == N |
| 5 | POST batch `JobBoardList` again, identical body | Read-only/idempotence evidence (identical count, no state) |
| 6 | POST batch `ExternalJobPosting(boardId, extId)` for the live posting | Detail shape + compensationHtml presence |
| 7 | GET REST unknown slug | Invalid-tenant REST behaviour (status/body class) |
| 8 | POST `JobBoardExternal` unknown slug | Confirm `jobBoardExternal: null` not-found shape |
| 9 | PG16 connector run on captured payloads | fetch_run linkage (offline) |

GraphQL bodies: the connector's pinned documents verbatim
(`gem.py:84-93`): `query JobBoardExternal($vanityUrlPath: String!)`,
`query JobBoardList($boardId: ID!) { oatsExternalJobPostings(boardId:
$boardId) { jobPostings { id } } }`, `query ExternalJobPosting($boardId:
ID!, $extId: String!) { oatsExternalJobPosting(...) }` — all `query`
operations, variables JSON-encoded, never string-interpolated (WS-F §5).
Headers: `content-type: application/json`, `origin: https://jobs.gem.com`
(spec VERIFIED). Read-only justification: GraphQL `query` operation
type (no mutation), public unauthenticated board endpoint the hosted
board itself calls; step 5 is the empirical idempotence check WS-F
requires before any `post_read_only=True` flip — the probe itself runs
`post_read_only=False` (single attempt per POST; a timeout = recorded
failure branch, not a retry, except the one spec-documented transient
25 s timeout retry, counted in the ledger).

Budget: 8 live requests planned (+≤2 timeout retries); cap 150. Rate
0.5 rps per host. A21–A24 per §0; GraphQL `errors` arrays = parse-level
failure, partial data (`data`+`errors`) = incomplete, closes nothing
(WS-F policy 4).

### 2.4 Permission separation

M23 `permission_basis`: 0 classes permitted (family-b declaration;
robots 404 = no robots restrictions published — absence of robots is
not permission). Probe establishes: GraphQL document validity, count
reconciliation, invalid-tenant semantics, POST idempotence evidence.
Does **not** establish: publication/extraction/derivation permission,
FULL completeness, or `post_read_only=True` by itself (the flip is a
recorded WS-F decision on this evidence, §5).

### 2.5 Evidence pack

§0 pack plus: the three pinned documents as sent (hashes); REST count
vs GraphQL count arithmetic; unknown-slug responses (status + body
class, sanitized); idempotence pair (steps 4–5) with timestamps;
detail capture incl. compensationHtml presence/absence.

### 2.6 Failure branches

- GraphQL document rejected (field/operation error) → DOCUMENTED
  (document drift measured); correct documents + contract tests, one
  re-probe within cap.
- Count mismatch REST≠GQL → DOCUMENTED; ingestion already reconciles
  incomplete (nothing closes); record both counts + board-churn note.
- Unknown slug returns 200 empty array on REST → gap confirmed as
  hazardous: connector must rely on GraphQL null-board check before
  any empty-board recording (already the design); label stays
  DOCUMENTED until that path is live-proven (step 8 covers it).
- POST timeout/5xx → single-attempt rule: record, stop POST leg;
  REST-only evidence → DOCUMENTED.
- 429/challenge/auth → BLOCKED per §0.

### 2.7 Decision ask (exact wording)

> "I authorize a bounded live-verification probe of Gem board `gem`
> plus one deliberately non-existent slug for invalid-tenant
> measurement (≤150 requests, 0.5 rps per host, robots snapshot first,
> GraphQL POSTs single-attempt, stop on 429/challenge/auth) executing
> Packet 2 of D8 PROBE_PACKETS.md. This grants bounded
> live-verification permission only — no production extraction, no
> publication, no skill derivation."

---

## Packet 3 — JOIN (GraphQL POST publicJobs + job-page capture)

### 3.1 Blocker + evidence

DOCUMENTED because the GraphQL listing POST and the job-page
embedded-JSON detail were not probed by the text-fetch route
(live-verification ledger: company page GET 200 "3 of 3 results"
corroborating `rowCount=3`; 2 requests). Family-f gaps: embedded-JSON
shapes (company object, detail description fields) INFERRED — discovery
HTML samples truncated at ~4 KB; detail/company parsing is
contract-tested against synthetic derivatives only (**partial**); POST
read-only semantics not live-verified → `post_read_only=False` stands
(`join.py:30,252`). Spec: `specs/joincom.md` (POST VERIFIED 2026-12-07:
`saxenhammer-co1` → companyId 110109, rowCount 3). Oracle: **FULL** by
rowCount reconciliation — `unique_open + skipped == rowCount ==
items_seen`, pageCount/rowCount stable across pages (`join.py:15-19,
274-327`).

### 3.2 Objective + success criterion

Objective: execute the pinned `publicJobs` query live, capture one full
company page + one full job page to re-pin the embedded-JSON extractor,
and test POST read-only semantics. **Success (→ live-verified):**
(a) company page resolves slug→companyId and slug validation passes;
(b) `publicJobs` page 1 returns `pageInfo{pageCount,rowCount}` with
rowCount reconciling (`items_seen == rowCount`, unique_open + skipped
== rowCount); (c) one job page's embedded JSON yields description +
salary fields matching the extractor's pinned paths (or drift is
measured and the extractor corrected + re-probed); (d) identical
repeated POST returns identical rowCount/items (read-only evidence);
(e) PG16 run links ≥1 job with detail. Ceiling: FULL live-verified
(rowCount oracle) — the only one of the four packets whose ceiling is
FULL.

### 3.3 Bounded procedure

Tenant: `saxenhammer-co1` only (discovery-verified; companyId 110109
from sample — re-resolve from the live page, never hardcode). Host:
`join.com`.

| # | Request | Purpose |
|---|---|---|
| 1 | GET `/robots.txt` | Snapshot (discovery: Disallow `/*/lp/` only — re-confirm; probe paths `/companies/…`, `/candidate-api/graphql` not disallowed) |
| 2 | GET `/companies/saxenhammer-co1` | Full company page capture (~160 KB class): companyId resolution + slug validation + embedded-JSON company shape |
| 3 | POST `/candidate-api/graphql` `publicJobs` page 1 (pageSize = connector PAGE_SIZE) | Listing + rowCount/pageCount |
| 4 | POST `publicJobs` page 1 again, identical body | Read-only/idempotence evidence |
| 5 | POST remaining pages (only if pageCount > 1) | Full reconciliation arithmetic |
| 6 | GET `/companies/saxenhammer-co1/{idParam}` for one listed job | Full job-page capture: embedded-JSON description/salary shape |
| 7 | PG16 connector run on captured payloads | fetch_run linkage (offline) |

GraphQL body: connector's pinned document (`join.py:60-63`):
`publicJobs(input: $input) { … pageInfo { pageCount rowCount } }` with
variables `{input:{companyId, paginationPage:{page,pageSize}}}` —
`query` operation only, variables JSON-encoded (WS-F §5). Read-only
justification: GraphQL `query` semantics + the endpoint is the public
careers page's own read; step 4 supplies the empirical idempotence
evidence WS-F requires. Probe runs `post_read_only=False`; the
spec-observed transport timeout retry (http1.1) is permitted once and
ledger-counted. Budget: 5–7 live requests planned; cap 150. Rate
0.5 rps. A21–A24 per §0; A22 note: job-page HTML parse is the
post-parse-bounds partial — record page bytes + node counts for the
Track F review. Slug validation: returned company slug must match
requested slug (join.com may serve another tenant's page for unknown
slugs — spec warning); mismatch = stop, label DOCUMENTED.

### 3.4 Permission separation

M23 `permission_basis`: 0 classes permitted, F acknowledgement 0
(family-f declaration; robots disallowing only `/*/lp/` grants no
permission). Probe establishes: POST liveness + rowCount arithmetic,
embedded-JSON shapes, idempotence evidence. Does **not** establish:
publication/extraction/derivation permission; the candidate GraphQL is
undocumented — live success does not make it a supported API.

### 3.5 Evidence pack

§0 pack plus: full company page + job page captures (sanitized,
hashes) replacing the 4 KB truncations; extractor re-pin diff (pinned
paths vs observed paths); rowCount reconciliation arithmetic;
idempotence pair; slug-validation result.

### 3.6 Failure branches

- Embedded-JSON shape drift → DOCUMENTED (drift measured); correct
  extractor + contract tests, one re-probe within cap.
- rowCount mismatch / page failure → incomplete per connector rules;
  DOCUMENTED with arithmetic recorded; nothing closes.
- Slug mismatch (wrong tenant served) → stop; DOCUMENTED
  (tenant-validation gap measured).
- GraphQL `errors` / partial data → parse-level failure; DOCUMENTED.
- 429/challenge/auth → BLOCKED per §0.
- Company page no longer carries companyId → BLOCKED (resolution path
  gone); unblock: spec re-discovery.

### 3.7 Decision ask (exact wording)

> "I authorize a bounded live-verification probe of JOIN tenant
> `saxenhammer-co1` (≤150 requests, 0.5 rps, robots snapshot first,
> GraphQL POSTs single-attempt, stop on 429/challenge/auth) executing
> Packet 3 of D8 PROBE_PACKETS.md, including one full company-page and
> one full job-page capture. This grants bounded live-verification
> permission only — no production extraction, no publication, no
> skill derivation."

---

## Packet 4 — eJobSite (POST search on a real board)

### 4.1 Blocker + evidence

DOCUMENTED because the search endpoint is POST (not probed by the
text-fetch route) and **only the vendor demo instance has ever been
sampled** (live-verification ledger: robots fetched, 1 request;
family-d: demo `POST /jobboard_demo/app/search/` → 200 XML,
`<total>18</total>`, 18,788 bytes; demo host slow — 20 s timeouts, 45 s
retry succeeded). Spec: `specs/ejobsitesoftwarecom.md` (documented
public search API, no auth; tenant = board host; demo VERIFIED).
Connector: `ejobsite.py:217-263` — `context.post(..., data={act:
search, start_index}, post_read_only=True)` on vendor-docs pure-query
evidence (WS-F posture recorded in family-d; retries bounded by
`config.max_attempts` + Retry-After through the context limiter).
Oracle: **FULL** — loop terminates with distinct collected IDs ==
`<total>` and a final probe at `start_index=end` returning zero new
IDs; total change / premature empty page = incomplete.

### 4.2 Objective + success criterion

Objective: prove the POST search contract on a **real (non-demo)**
board, or — if no real board can be sourced within policy — re-prove
it end-to-end on the demo with the connector's exact loop and record
the real-board gap as the standing blocker. **Success (→
live-verified):** (a) first response is XML root `<jobs>` with
`<status>success</status>` (self-hosted variance probe); (b) paging
loop reconciles: distinct IDs == `<total>`, each window
`len(jobs) == end−start+1`, terminating probe returns zero new IDs;
(c) one `<url>` job page resolves 200 (apply-URL pattern check);
(d) PG16 run links ≥1 job. On the demo alone the ceiling is
**DOCUMENTED (demo-proven, real-board variance not measured)** —
live-verified requires a real board, because self-hosted variance is
the unmeasured risk.

### 4.3 Bounded procedure

Tenant sourcing (policy-bound): real board host must come from the
vendor's own public references or an employer's careers link — never
guessed, never dictionary-probed. If sourcing yields no board within
the authorization, execute the demo leg only and label accordingly.
Demo tenant: `ejobsitesoftware.com/jobboard_demo` (discovery-verified).

| # | Request | Purpose |
|---|---|---|
| 1 | GET `{board}/robots.txt` | Snapshot + reading (vendor host: Allow `/`, Disallow `/search/` root-only, `/wp-json/`, `/admin/`; demo route `/jobboard_demo/app/search/` not matched — re-confirm per board; honour Crawl-delay if stricter) |
| 2 | POST `{board}/app/search/` `act=search&start_index=0` | Variance probe + first window (45 s timeout class; demo host slow) |
| 3 | POST `start_index=end` repeatedly | Paging loop until terminating probe returns zero new IDs |
| 4 | POST repeat of step 2, identical body | Read-only/idempotence evidence (identical total + ID set) |
| 5 | GET one `<url>` job page | Apply-URL pattern + date-sanity check (demo carries 1999 placeholder timestamps) |
| 6 | PG16 connector run on captured XML | fetch_run linkage (offline) |

POST semantics: form-encoded pure query, vendor-documented Auth '—',
verified unauthenticated in discovery; no credentials, auth-gated
endpoints (`apply_job`, logins) never touched; application submission
never performed. `post_read_only=True` already stands on documented
pure-query evidence (family-d WS-F posture); step 4 adds empirical
idempotence. Secret posture: eJobSite sources must never be configured
with a per-source secret (context would inject Authorization) —
integration constraint recorded for the coordinator. Budget: demo
total=18 fits one window + terminating probe ≈ 6 requests; real-board
budget = pages + 3, hard cap 150. Rate 0.5 rps, concurrency 1,
exponential backoff on timeout/5xx, stop on 403. A21–A24 per §0
(XML parse under A22 bounds; duplicate `<industry>` tolerated,
first-wins, per sample).

### 4.4 Permission separation

M23 `permission_basis`: 0 classes acknowledged (family-d declaration).
Probe establishes: POST contract + FULL arithmetic on the probed
board(s). Does **not** establish: publication/extraction/derivation
permission, or variance safety across all self-hosted boards (one
board proves one board; the variance probe + FULL loop are the
per-board guard).

### 4.5 Evidence pack

§0 pack plus: board sourcing record (how the real board was found, or
the sourcing failure); per-window arithmetic table (start/end/total/
new IDs); idempotence pair; job-page capture; date-sanity observations;
timeout/backoff ledger (demo host latency measured).

### 4.6 Failure branches

- No real board sourced → demo leg only → DOCUMENTED (real-board
  variance not measured); unblock: board sourcing via vendor/employer
  references at onboarding time.
- 404 on `/app/search/` → wrong board base (not_found), not an empty
  board; DOCUMENTED for that board.
- 200 non-XML / non-success status → parse failure; DOCUMENTED
  (variance measured).
- Total changes mid-loop / premature empty page → incomplete per
  connector rules; DOCUMENTED with arithmetic; nothing closes.
- Persistent timeouts (>45 s class) → DOCUMENTED (transport);
  backoff exhausted counts against cap.
- 403/429/challenge → BLOCKED per §0 (stop on 403, no circumvention).

### 4.7 Decision ask (exact wording)

> "I authorize a bounded live-verification probe of eJobSite
> (≤150 requests, 0.5 rps, robots snapshot first, POST search only —
> no auth-gated endpoints, no application submission — stop on
> 403/429/challenge) executing Packet 4 of D8 PROBE_PACKETS.md on the
> vendor demo board and on one real board sourced from vendor or
> employer public references if available. This grants bounded
> live-verification permission only — no production extraction, no
> publication, no skill derivation."

---

## 5. WS-F POST-path review summary (Gem / JOIN / eJobSite)

Owner: Track D coordinator (U-D7); Track B reviews the limiter
surface; Track F reviews under -06. Governing record:
`remaining67-wave1a-2026-12-08/coordination/WS_F_POST_PATH_REVIEW.md`
(written for JOIN + ADP; its five policies extend to Gem and eJobSite
POSTs as applied in family-b/family-d evidence).

**POST semantics per platform:**

| Platform | POST | Read-only basis today | Retry posture | Probe's read-only evidence |
|---|---|---|---|---|
| Gem | GraphQL batch (`JobBoardExternal`, `JobBoardList`, `ExternalJobPosting`) | GraphQL `query` type; documents spec-derived, unconfirmed live | `post_read_only=False` (single attempt) | Identical count POST ×2 → identical count (Packet 2 step 5) |
| JOIN | `publicJobs` GraphQL | GraphQL `query` type; endpoint VERIFIED 2026-12-07 | `post_read_only=False` | Identical page-1 POST ×2 → identical rowCount/items (Packet 3 step 4) |
| eJobSite | form `act=search` | Vendor-documented no-auth pure query; verified unauthenticated | `post_read_only=True` (bounded retries via connector, Retry-After honoured) | Identical search ×2 → identical total/ID set (Packet 4 step 4) — empirical confirmation of the documented basis |

**Binding policies (WS-F):** (1) read-only semantics verified per
endpoint before any retry — verification = spec evidence + bounded
live probe showing pure query (no state change, idempotent result for
identical body); until recorded, `post_read_only=False`. GraphQL
connectors send only `query` operations; contract tests pin the
documents; variables JSON-encoded, never string-interpolated.
(2) SSRF/redirect = shared A23/A24 path, no exceptions: destination
validation + IP pinning on actual destinations incl. redirects,
bounded redirects, cross-origin body refusal; POST targets are fixed
platform origins built from the validated tenant key, never
tenant-supplied URLs. (3) Response handling: GraphQL `errors` /
partial data = incomplete, closes nothing; error envelopes never read
as empty boards. (4) No credentials on any POST (public-read posture);
a future token requirement exits Wave 1a scope.

**Track B limiter-surface review points (for B's gate):** POSTs admit
through the same source/host/platform/shared domains as GETs under
Gate 1B Option 1A (per-request PG reservations, atomic multi-domain
admission); POST-specific quota semantics enter B's domain table as
constraint types. Per-platform domain notes: Gem splits across two
hosts (`api.gem.com` REST, `jobs.gem.com` GraphQL — separate host
domains, one platform domain); JOIN single host `join.com` (GraphQL +
page GETs share the host domain); eJobSite per-board host domains
(each self-hosted board its own host domain under one platform
domain). Actual request-host attribution must be checked per request
(Gate 1B binding verification): redirect hops re-attribute to the
destination host's domain; shared cooldowns apply across GET/POST on
the same host; every retry path (incl. eJobSite's connector-level
POST retries and the GraphQL timeout retry) consumes reservation
attempts against the same domains. 0.5 RPS initial defaults apply
pending publication approval; 4.0 s persistence reserve unchanged.
Wave 1a pins the draft contract; re-verification against B's
versioned contract occurs at Step 6 integration.

**Flip rule:** a probe's idempotence evidence is necessary but not
sufficient to flip `post_read_only` to `True` — the flip is a
recorded coordinator decision in the family evidence pack citing the
probe evidence, with B's limiter-surface review noted. eJobSite's
existing `True` stands on documented pure-query evidence; Packet 4
step 4 either confirms it empirically or reopens it.

## 6. Combined decision ask (all four packets)

> "I authorize bounded live-verification probes for HiBob, Gem, JOIN
> and eJobSite executing Packets 1–4 of D8 PROBE_PACKETS.md (≤150
> requests per platform, 0.5 rps, robots snapshot first per host,
> stop on 429/challenge/auth, POSTs per WS-F posture). This grants
> bounded live-verification permission only — no production
> extraction, no publication, no skill derivation. Results upgrade
> evidence labels only; `post_read_only` flips remain recorded
> coordinator decisions on probe evidence."

Packets are independently authorizable; partial approval (any subset)
is coherent — no packet depends on another.

## 7. Skipped / not checked / risks

Skipped: live requests of any kind (by assignment); real-board
sourcing for eJobSite (probe-time step, Packet 4 §4.3); HiBob oracle
upgrade design (FULL requires a count cross-check design beyond this
probe); ADP POST premise (live-verified via GET route; POST variant
not measured — outside D8 scope). Not checked: endpoint liveness
today (discovery evidence 2026-12-07, Wave 1a M10 run 2026-12-08 —
drift since then **not measured**); Gem GraphQL document validity
(spec-derived); JOIN embedded-JSON current shape.

Risks: undocumented endpoints (JOIN candidate GraphQL, Gem public
GraphQL) may have drifted since 2026-12-07 — packets treat drift as a
measured DOCUMENTED outcome, not a failure of the probe. HiBob's
2.9 MB payload is the A21 sizing case; a larger tenant could exceed
caps (record actual bytes; cap resize is a coordinator decision, not
a probe improvisation). eJobSite demo latency (45 s class) makes its
probe the slowest; budget is request-counted, not time-counted, but
deadline behaviour must be recorded. The Gem unknown-slug probe uses
one deliberately non-existent slug — bounded and labelled; it must
not grow into slug enumeration.
