# Track D Workstream D1 — Verified Inventory (JI-PROMPT-2026-12-08-03)

**Baseline pin:** `e17b5633cc5d720f7e91a4737274c40c62271520` (S1 run 47900828363 green PG16/17, guard 247, migration `0024_s7_coverage`). **Environment:** local read-only verification, 2026-12-08. Code read at `~/workspace/jobindex-q22/repo-integration` local HEAD `42d1d16` (= `15754f5` pin code + checkpoint docs; two uncommitted Track A §37 documentation edits were present in the working tree and were not touched). Discovery evidence: `integration/evidence/platform-api-discovery-2026-12-07/` (matrix, specs, dossiers, samples, all dated 2026-12-07). Review reconciled: `jobindex-remaining67-review-2026-12-08.md` §1–2.

**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports, @integrated_state_verification — all available, read and followed. No code, DB, or GitHub state was modified.

## Verdict summary

| Question | Verdict |
|---|---|
| Q1 Implemented 11 verified from primary code evidence | **pass** (one wording correction on "live-verified", below) |
| Q2 Remaining 67 counts (47 ATS + 20 boards; waves; routes 22/9/24/12) | **pass** — every review §1–2 number re-counted exact from the matrix |
| Q3 Discovery specs exist and are complete at summary level for all 67 | **pass** (proof-strength varies; 13 not provable/blocked) |
| Q4 Shared extraction-engine surface identified for template reuse | **pass** |

## Q1 — Implemented 11 (pass)

Primary evidence: `src/jobindex/connectors/` contains exactly 11 platform modules plus shared machinery (`base.py`, `registry.py`, `context.py`, `strategy.py`, `strategy_greenhouse.py`, `__init__.py`). `registry.py` registers exactly 11 factories (greenhouse first, then the S7 C1 tranche). Coverage state source: `docs/platforms.md` table (78 rows: 1 verified, 10 implemented, 67 outstanding — counted) seeded by migration 0002, advanced by data migrations `0023_greenhouse_coverage` (greenhouse → `verified`) and `0024_s7_coverage` (10 S7 keys → `implemented`). Every implemented platform has a fixture-backed test module in `tests/connectors/` and fixtures in `tests/fixtures/<key>/`.

| Platform | Module | Completeness | Transport | Coverage state | Live status (precise) |
|---|---|---|---|---|---|
| Greenhouse | `greenhouse.py:224` | FULL | API_JSON | verified (0023) | **verified** — hosted live runs indexed real jobs (Boulevard, Figma); `total_expected=meta["total"]` (`greenhouse.py:338`) |
| Ashby | `ashby.py:211` | FULL | API_JSON | implemented (0024) | live-captured at implementation (ashby board, 72 jobs); hosted verification pending |
| Breezy HR | `breezyhr.py:291` | FULL | API_JSON | implemented (0024) | live-captured (reiss, 224 positions); hosted pending |
| Comeet | `comeet.py:177` | FULL | API_JSON | implemented (0024) | **blocked** — no publisher token; `MissingTokenError` fails closed (`comeet.py:53`), never a silent empty listing |
| Lever | `leverco.py:232` | FULL | API_JSON | implemented (0024) | live-captured (leverdemo, palantir); hosted pending |
| Manatal | `manatal.py:150` | FULL | API_JSON | implemented (0024) | live-captured (count=32, crew-life-at-sea 766); hosted pending |
| Personio | `personio.py:219` | FULL | BOARD_API | implemented (0024) | live-captured (ottonova, 10 positions); hosted pending |
| Pinpoint | `pinpoint.py:256` | FULL | API_JSON | implemented (0024) | live-captured (workwithus, 2 postings); hosted pending |
| Recruitee | `recruitee.py:224` | FULL | API_JSON | implemented (0024) | live-captured (vandebron, 13 offers); hosted pending; 2027 token change outstanding |
| SmartRecruiters | `smartrecruiters.py:167` | FULL | API_JSON | implemented (0024) | live-captured (totalFound=2 + detail); hosted pending; API-host robots decision pending |
| Workable | `workable.py:176` | FULL | API_JSON | implemented (0024) | live-captured (huggingface, 9 jobs); hosted pending |

Live-capture evidence: matrix `verification_status` per platform (all 11 `VERIFIED 2026-12-07` with tenant + counts; Comeet `VERIFIED gating` — unauthenticated probe → 400 Token is missing). `docs/coverage.md` reconciles the same state: Implemented 11, Live-verified 1 machine-counted (Greenhouse hosted), S7 9/10 live-captured public boards at implementation, hosted live verification awaits activation.

### Registry-vs-code findings

1. **Wording correction (review §1):** "9 live-verified" overstates the machine state. Precise: 9 S7 connectors are **implemented + live-captured** (real public boards fetched at implementation, Phase H evidence); the coverage machine state is `implemented`, and hosted `verified` requires hosted run evidence that does not exist yet (extraction off). Greenhouse alone is `verified`. The review's §6 acceptance wording should use the precise labels.
2. **No registry-vs-code mismatch (pass):** registry keys == platform modules == `platforms.md` non-outstanding rows == 0023+0024 key sets, exactly 11, no duplicates, no orphan modules. `coverage.md`'s offline CLI snapshot shows Greenhouse as IMPLEMENTED with Verified 0/78 — that is the no-DB snapshot's machine view (no live fetch recorded), not a contradiction; `platforms.md` + 0023 carry the verified state. Flagged so the review does not cite the snapshot as the state source.
3. **Comeet FULL declaration (pass, by design):** Comeet declares `Completeness.FULL` while live-blocked. This is safe because completeness only gates closure eligibility after a successful complete listing; without a token every fetch raises `MissingTokenError` before any listing exists, so `listing_complete` can never become true. Documented in-module (`comeet.py:16-21`).
4. **Personio transport (pass):** `BOARD_API` vs `API_JSON` for the other 10 — intentional (XML feed transport), not drift.

## Q2 — Remaining 67 (pass)

Re-counted from `platform_api_matrix.csv` (78 rows, no duplicate keys): family 58 ATS + 20 boards; implemented set (11 keys) subtracted → **67 remaining = 47 ATS + 20 boards**. Every review §1–2 number confirmed exact:

| Dimension | Review claim | Re-count | Verdict |
|---|---|---|---|
| Waves | S8=6, S10=8, S11=7, S12=20, S13=26 | 6 / 8 / 7 / 20 / 26 | pass |
| Route: Public API verified | 22 | 22 (`Public API available and verified`) | pass |
| Route: Public feed | 9 | 9 (`Public feed available`) | pass |
| Route: Public HTML/JSON-LD | 24 | 24 (`Public HTML extraction available`) | pass |
| Route: Blocked/gated/unverified | 12 | 12 (Restricted 5 + Auth-required 3 + No method 3 + API-unverified 1) | pass |

Per-platform route sets match the review §2 lists name-for-name (review "Exenzo" = matrix key `jobboardsoftwarecom`, display "jobboardsoftware.com (Exenzo)"; "JBoard" = `jboardio`). 55 of 67 have a verified public route; 12 cannot honestly be claimed implemented-live today — confirmed.

### The 67 by wave and route

Route tags: **API** = public API verified · **FEED** = public feed · **HTML** = public HTML/JSON-LD · **BLK** = blocked/gated/unverified. Proof bucket from the matrix `completeness_proof` field (see Q3): **O** = upstream-total oracle · **X** = exhaustion (sitemap/feed + 100% detail) · **P** = provisional (probe/two-pass gate at implementation) · **N** = not provable/blocked.

**S8 (6, all ATS C2):** bamboohr API·O · deel HTML·P · hibob API·O · rippling API·O · teamtailor FEED·X · zohorecruit API·O (robots policy decision pending)

**S10 (8, all ATS C2):** brassring BLK·N (restricted) · csod API·O · icims HTML·P · oraclerecruiting API·O · phenompeople API·O · sapsuccessfactors HTML·P · taleo API·P · workday API·O

**S11 (7, all ATS C2):** adp API·O · dayforce HTML·P · freshteam HTML·P · hiringthing FEED·X · paycom HTML·P (robots policy pending) · paylocity HTML·P · ultipro API·O (robots policy pending)

**S12 (20, all boards C4):** artha HTML·X · careersitecloud BLK·N (no method) · ejobboard BLK·N (no method) · ejobsitesoftwarecom API·O · jboardio HTML·X · jobboardcom BLK·N (no method) · jobboardfire BLK·N (restricted, CF 403) · jobboardhq HTML·N (500-cap, proof unproven) · jobboardio BLK·N (auth) · jobboardly HTML·X · jobboardsoftwarecom HTML·P · jobiqo HTML·X · jobkit API·X · jobmount HTML·X · niceboard FEED·X · nodex HTML·X · smartjobboard FEED·X · talenetic HTML·X · wileymadgex BLK·N (restricted) · wpjobmanager API·O

**S13 (26, all ATS C3):** applicantpro API·O · avature HTML·P · careerplug HTML·P · dover FEED·X · eightfoldai API·O · firststage HTML·P · gemcom API·O · gohire HTML·P · hirebridge FEED·X · hirehive API·O · hireology HTML·P · isolvedhire API·O · jazzhr FEED·X · jobvite FEED·X · joincom API·O · kulaai BLK·N (auth) · pageup HTML·P · paradox BLK·N (auth) · paycor BLK·N (restricted) · polymer API·O · recooty HTML·P · rival BLK·N (restricted) · talentreef BLK·N (API unverified) · trakstar API·O · trinet HTML·P · werecruit FEED·X

### Proof-strength buckets (partial — implementation must re-prove per connector)

| Bucket | Count | Meaning for the review's M4 |
|---|---:|---|
| O — upstream-total oracle | 20 | FULL candidate: equality against a vendor total (meta.total, TotalJobsCount, X-WP-Total, facet sums…) |
| X — exhaustion proof | 17 | FULL candidate: sitemap/feed enumeration exhausted + 100% detail success |
| P — provisional | 17 | Proof gated on implementation-time probes (embedded totals, two-pass agreement, per-tenant pagination validation); FULL only if the probe holds, else WINDOWED/PARTIAL |
| N — not provable / blocked | 13 | The 12 blocked-route platforms + jobboardhq (HTML route, 500-cap proof unproven): fail-closed BLOCKED entries or PARTIAL-only, never closure-eligible |

Bucketing is derived from matrix `completeness_proof` text at summary level — **partial**: each connector's acceptance must re-prove its bucket against a real tenant (review M4/M6). FULL declarations in code must match the bucket that survives that proof; the engine supports all three outcomes (`FULL`/`WINDOWED`/`UNKNOWN`, Q4).

## Q3 — Discovery specs (pass)

- **Existence (pass):** `specs/` holds 78 spec files + README — exactly the 78 matrix keys, none missing, none extra. `platforms/` dossiers: 78/78. `samples/`: 78 platform dirs (+ README). All 67 remaining platforms have spec + dossier + samples.
- **Completeness sections (pass):** every remaining-67 spec carries a pagination + completeness-proof section (term present 67/67; spot-read workday, brassring, jobiqo, jboardio, jobboardfire, smartjobboard in full — each states its proof or explicitly declares PARTIAL/never-provable). Matrix `completeness_proof` is non-empty for 67/67; `detail_endpoint` and `auth_requirement` populated for 67/67; every row carries blocker notes (67/67 non-empty).
- **Spec structure (pass, summary level):** specs run 30–77 lines (median 59) with a consistent shape — endpoints (listing/detail/tenant-key rule/headers-auth), pagination loop + completeness proof, field mapping table with per-field evidence labels (VERIFIED/DOCUMENTED/INFERRED/NOT FOUND), apply-URL rule, empty-board/incomplete handling, rate limits. Verification labels in the matrix: 53 of 67 carry a `VERIFIED…` status (listing+detail fetched 2026-12-07); the rest are AUTH-401/403-VERIFIED (2), ROBOTS-RESTRICTED (2), BLOCKED/BLOCKED-UNREACHABLE (4), Docs-only (1), Partial/PARTIAL (2) and three descriptive partials — consistent with the 12-platform blocked bucket plus edge cases.
- **Caveat (partial):** spec completeness is summary-level verified (existence, sections, fields), not line-by-line re-verified against live tenants in this workstream. Discovery evidence is dated 2026-12-07; endpoint drift since then is **not measured** here — each wave's bounded live verification (review M6/R3) is the re-proof point.

## Q4 — Shared extraction-engine surface (pass)

The 67 build on one template; nothing per-platform needs new engine machinery for the API/FEED/HTML routes:

- **Connector contract** (`connectors/base.py`): runtime-checkable `Connector` Protocol — `platform_key`, `transport`, `completeness` attributes + `list_page(tenant, cursor)` / `fetch_detail(tenant, posting)`. `Completeness` enum `FULL`/`WINDOWED`/`UNKNOWN`; only `FULL` is closure-eligible (`closure_eligible`, base.py:33). `ListingPage` carries `total_expected` + `http_status` proof inputs (base.py:82-93). `Tenant.config` rejects secret keys (ADR 0005 secret-by-source-id).
- **Registry pattern** (`connectors/registry.py`): explicit `_registry.register(key, Factory)` lines only — no filesystem walking; duplicate keys rejected; `get()` validates attributes, methods, Protocol conformance and key match. Adding a connector = one module + one registration line.
- **Completeness declaration in code:** class attribute `completeness = Completeness.FULL` (all 11 current connectors, file:line in Q1 table) plus per-page `total_expected` where an oracle exists — upstream total (greenhouse `meta["total"]`, manatal envelope `count`, smartrecruiters `total`, pinpoint `total`), distinct-count (ashby/breezyhr/comeet/personio/recruitee/workable `len(...)`), or exhaustion count at last page (leverco `len(self._seen)`). Generic ingestion reconciles: `listing_complete` requires exhaustion + no error + `closure_eligible` + `discovered_total == total_expected` (`db/ingestion.py:736-748`); a mismatch downgrades the run to a PARSE error, never a closure. Incomplete extraction closes nothing — enforced in ingestion, not per connector.
- **Transport/context** (`connectors/context.py`): `ConnectorContext` (context.py:790) owns the httpx client, per-host rate limiting (`RateLimiter`/`TokenBucket`), deadline-bounded retries (`create_connector_retry_policy`, deadline getter — the PERF-02 monotonic deadline), error classification (`classify_error`, `AccessRestricted` for 401/403-style restrictions), secret resolution by source id (`resolve_secret`, context.py:463) and redacting logs. New connectors inherit deadline + limiter-debt behaviour by construction; they must not bypass the context's request path.
- **Worker path** (`cloud/worker.py:437-467`): claimed task → `get_connector(platform_key, context)` → generic ingestion (`db/ingestion.py:924` routes greenhouse to its legacy path, everything else generic). `strategy.py`/`strategy_greenhouse.py` are the Greenhouse production-method catalog — new platforms do **not** extend the strategy path; they register and run generic.
- **Per-connector deliverable shape (template reuse, pass):** `connectors/<key>.py` implementing the Protocol with an honest `completeness` declaration + `total_expected`/exhaustion proof per its spec; one registry line; fixture-backed tests under `tests/connectors/test_<key>.py` + `tests/fixtures/<key>/`; `docs/platforms.md` row state advance; one coverage data migration per wave in landing order (0023/0024 pattern: idempotent UPDATE, reversible downgrade, hosted application not authorized by existence). Shared-engine wins named in the review check out against specs: applicantpro + isolvedhire share the `/core/jobs/{domainId}` core (matrix + specs agree); S12 boards share sitemap-enumeration + JobPosting JSON-LD parsing (specs for jboardio/jobiqo/jobboardly/smartjobboard/niceboard/talenetic/jobmount/nodex all specify the same shape).

## Corrections to review §1–2

1. **Gate 0 line superseded:** review §1 "-06 preservation push in progress / Gate 0 not passed" is stale. Gate 0 **passes**: pin `e17b5633…`, S1 run 47900828363 green both legs, guard 247, head `0024_s7_coverage` (verified in the Gate 0 workstreams; this inventory takes the pin as given per its brief).
2. **Local HEAD line superseded:** review §1 "Local HEAD `15754f5`, clean tree" → local HEAD is now `42d1d16` (pin code + checkpoint docs) with two uncommitted Track A §37 documentation edits in the working tree. Code content read here equals pin code; the uncommitted edits are documentation only and were not touched.
3. **"9 live-verified" → "9 live-captured, hosted verification pending"** (Q1 finding 1). Counts unchanged; labels corrected.
4. **All §1–2 counts stand** (78 / 11 / 67 / waves / routes 22-9-24-12 / 55-with-route / 12-blocked): re-counted exact, **pass**. The `*` robots-policy set (Zoho, UltiPro, Paycom + SmartRecruiters API host) matches matrix blocker notes.

## Skipped / not checked

- Live re-verification of any endpoint or tenant (discovery evidence dated 2026-12-07 taken as read; drift since then **not measured** — each wave's bounded live check is the re-proof).
- Line-by-line spec audit (summary-level structure/field checks only); sample payload contents not re-parsed.
- Hosted database state (coverage rows as applied hosted) — **not measured**; local migrations/docs are the evidence here. Hosted remains at 0021 per prior records.
- Tenant discovery/acquisition feasibility per platform (how tenant keys are found at scale) — specs state tenant-key rules; acquisition is a sibling concern, not inventoried here.
- S1/CI re-run — none dispatched; pin taken from Gate 0 evidence.

## Risks

- **Proof-bucket downgrade at implementation:** P-bucket platforms (17) may fail their probes and land WINDOWED/PARTIAL, reducing closure-eligible coverage below the 55-with-route headline. The review's M4 gate must be applied per connector, not per bucket.
- **Discovery staleness:** specs/samples are 2026-12-07 captures; undocumented endpoints (eightfoldai, dover, applicantpro, joincom, gohire) can drift silently — the M6 schema-drift/contract test is load-bearing.
- **Board heterogeneity:** S12 "boards" are vendor platforms hosting many instances; per-instance variance (robots, caps, sitemap quality) means platform-level FULL proofs must be re-proven per tenant class, or boards will over-claim completeness.
- **Comeet precedent:** a FULL-declaring but token-blocked connector is safe only while every fetch path raises before listing; new auth-gated connectors (kulaai, paradox, jobboardio) must copy the fail-closed shape exactly, never an empty-listing fallback.
