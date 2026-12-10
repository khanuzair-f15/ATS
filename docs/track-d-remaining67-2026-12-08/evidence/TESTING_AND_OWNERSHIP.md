# Track D Workstream D4 — Testing, Acceptance, Assignments & File Ownership

**Prompt:** JI-PROMPT-2026-12-08-03 (Remaining 67 Platform Connectors), review phase — no implementation authorized by this document.
**Baseline pin:** `e17b5633cc5d720f7e91a4737274c40c62271520` on `final-backend-integration` (S1 run 47900828363 both legs green; DB guard 247; migration head `0024_s7_coverage`). Local study tree: `repo-integration` at `42d1d16` (code content `15754f5` + checkpoint; two uncommitted Track A §37 doc edits, no code drift vs pin for connectors/tests — **pass**, read 2026-12-08).
**Skills:** @ponytail, @karpathy-guidelines, @evidence_labelled_engineering_reports, @integrated_state_verification — all available, read before work. No skill unavailable.
**Scope of this workstream:** design/record only. No code written, no tests executed, no DB touched, no live requests made. Every claim below is labelled pass / fail / partial / estimated / not measured / blocked with its evidence basis.

---

## 1. Verified starting state (what Wave 1a builds on)

| Fact | Verdict | Evidence (read 2026-12-08) |
|---|---|---|
| Connector contract: `Connector` protocol = `list_page` + `fetch_detail`, `Completeness` FULL/WINDOWED/UNKNOWN, only FULL is closure-eligible | pass | `src/jobindex/connectors/base.py:25-111` (`closure_eligible` FULL-only; `ListingPage.total_expected` reconciled before complete; `Tenant` rejects secret-bearing config) |
| Shared context: per-host token bucket, retries honouring 429/`Retry-After`, deadline checks, error classification, secret redaction, `public_read` GET-only mode | pass | `src/jobindex/connectors/context.py` (1,114 lines; `derive_detail_budget`, `persistence_reserve_s`, `DeadlineExceeded`); offline suites `test_deadline.py`, `test_ratelimit.py`, `test_retry.py`, `test_errors.py` |
| Registry is explicit, duplicate-rejecting, deterministic; 11 platforms registered | pass | `registry.py:136-148` (greenhouse + 10 S7); `tests/connectors/test_registry.py` |
| Generic ingestion engine already proves the integrated invariants with a fake connector | pass | `tests/db/test_ingestion_generic.py`: incomplete closes nothing (:223), legit-empty succeeds (:243), per-posting rejection never fails listing (:252), total mismatch not complete (:269), mass-closure guard defers then confirms (:317), dedup preserves occurrences (:374), windowed never completes (:426), remote/unknown honesty (:442) |
| S7 connector shape: one module (~260–460 lines), `discover_*` URL canonicalizer, strict parse-or-`ConnectorParseError`, `total_expected` set, `fetch_detail` returns listing posting when no detail endpoint exists | pass | `ashby.py` (304 lines) read in full; module sizes 258–459 lines across S7 |
| Per-connector offline tests: 11–15 tests each (discovery, unsafe-URL rejection, mapping+detail, empty board complete, board isolation, malformed never yields closure evidence, HTTP failure classes, salary honesty) | pass | `tests/connectors/test_ashby.py` 15 tests; `test_workable.py` 11; `test_smartrecruiters.py` 12 (counts read 2026-12-08) |
| Fixture format: per-platform case dirs with `manifest.json` (hashes, redaction status) + `request.json` + `response.json`; capture/replay tooling exists | pass | `tests/fixtures/README.md`; `tests/connectors/test_capture_replay.py`; fixtures present for all 11 implemented platforms |
| Coverage machinery: platform seed parses `docs/platforms.md` (0002); coverage state advanced by idempotent data migrations (0023 Greenhouse, 0024 S7); `test_platform_seed.py` + `test_coverage_sync.py` guard seed/coverage consistency; verified state requires a complete successful fetch_run with a live job | pass | `migrations/versions/0024_s7_coverage.py` (idempotent, reversible, hosted application explicitly not authorized); `test_coverage_sync.py` 17 tests incl. partial/incomplete/zero-jobs cannot verify |
| S1 guard mechanics: workflow derives expected count from actual `tests/db` collection and asserts equality with `EXPECTED_DB_TEST_COUNT`, then asserts JUnit total == expected, 0 skipped/failures/errors, twice per leg | pass | `.github/workflows/s1-postgresql-verification.yml:306-334`; pin blob `3351624a…` carries `"247"` (local tree still shows `"239"` pre-operator-patch — expected, pin is authoritative) |
| Per-platform URL policies registered centrally; generic ingestion validates posting URLs against them | pass | `src/jobindex/db/url_policies.py` (`_BUILTIN_POLICIES`, `register_platform_policy`); test fake registers its own policy (`test_ingestion_generic.py:45`) |
| Strategy catalog has exactly one reviewed capability set (Greenhouse) | partial | `strategy_greenhouse.py:47` only; S7 connectors run on the generic ingestion path without strategy entries — Wave 1a follows the S7 precedent (§6.4) |
| Wave 1a discovery evidence: specs for all 15 platforms; sample dirs with verification logs + robots.txt for 13/15; Gem and JOIN verified in-spec (board `gem`; tenant `saxenhammer-co1`) without sample dirs under those names | pass | `platform-api-discovery-2026-12-07/specs/` + `samples/` listing read 2026-12-08; `specs/gemcom.md`, `specs/joincom.md` |
| POST-path constraint: `public_read` mode is GET-only; JOIN listing is a read-only GraphQL POST and ADP search is POST — both need the non-`public_read` client path with SSRF/redirect policy review | partial | Waves plan §3.2 (WS2 G7); `specs/joincom.md` (POST `publicJobs` verified); ADP in S11 POST list (waves plan §3.3) |

**Consequence for D4:** the engine-side invariants (closure, dedup, fencing, deadlines) are already proven once, generically. Wave 1a acceptance therefore concentrates on what is actually per-platform: enumeration proof, parse honesty, URL policy, fixtures, and live evidence. Re-proving engine invariants 15 times would be waste (ponytail); §2 splits criteria accordingly.

---

## 2. Per-connector acceptance checklist (M6 refined)

A connector is **implemented** only when every row below passes or carries an explicit DOCUMENTED/BLOCKED label (§3.3). Helper-level passes never upgrade an integrated claim (integrated_state_verification). "Level" = where the evidence is produced: **OFF** = offline unit/fixture test (`tests/connectors/`, not guard-counted), **DB** = disposable-PostgreSQL test (`tests/db/`, guard-counted), **LIVE** = bounded live verification (§3), **DOC** = recorded artifact reviewed by coordinator.

| # | Criterion | Pass criteria (exact) | Level |
|---|---|---|---|
| A1 | Spec-exact listing | `list_page` implements the discovery spec's endpoint, method, headers and tenant-key rule verbatim; any deviation is recorded as a spec amendment with probe evidence before code lands. Unknown/invalid tenant is distinguished from empty board (e.g. BambooHR redirect-to-marketing = invalid tenant, never empty) | OFF + LIVE |
| A2 | Pagination past caps | Multi-page fixture (≥2 pages, last page partial) enumerates every posting exactly once; cursor terminates; a page failure mid-listing yields incomplete, never a truncated "complete" listing. Single-response platforms prove no pagination exists (spec citation + response shape) instead | OFF |
| A3 | Completeness label with oracle arithmetic | Declared `Completeness` matches the proof: FULL only with a count oracle reconciled in code (`total_expected` set and equality enforced — BambooHR `meta.totalCount == len(result)`, JOIN `rowCount` equality, WP `X-WP-Total`); WINDOWED where enumeration is a slice/cap; UNKNOWN where unproven. The arithmetic is shown in the tenant evidence pack (§3.2) | OFF + DOC |
| A4 | Incomplete closes nothing | Truncated/mismatched/malformed listing produces no `listing_complete=true` and no closure: connector-level (malformed fixture raises or returns incomplete — S7 precedent `test_malformed_never_returns_closure_evidence`) **and** one DB-level run through generic ingestion with the platform's own fixture listing truncated (engine behaviour itself is already proven by `test_incomplete_run_closes_nothing`; the per-platform DB case proves the connector's output shape reaches that guard) | OFF + DB |
| A5 | Legit-empty board | Zero-posting valid board completes successfully with `total_expected=0` (S7 precedent `test_empty_board_is_complete`); empty ≠ invalid tenant ≠ error | OFF |
| A6 | Dedup preserves every occurrence | Duplicate external IDs within a listing: identical payloads dedupe to one posting; conflicting payloads raise (Ashby precedent). Across sources, ingestion dedup clusters without deleting occurrences (engine-proven, `test_dedup_clusters_without_deleting_occurrences`); per-platform DB case asserts occurrence count preserved for its fixture listing | OFF + DB |
| A7 | Field honesty — salary | `salary_raw` is null unless the payload carries structured compensation; structured tier preferred over summary text; display-suppression flags honoured (Ashby precedent tests). Free-text salary is never parsed into structured fields by the connector | OFF |
| A8 | Field honesty — remote/type | `remote_raw` carries the payload's verbatim workplace value only; `remote_class` is never inferred from negative flags (engine honesty test `test_remote_and_unknown_normalization_honesty` covers normalization; connector must not pre-infer). Employment-type labels mapped cautiously where the label is worker class, not FT/PT (BambooHR spec warning) | OFF |
| A9 | Field honesty — dates/company | `posted_at_raw` only from a payload date field; absent → null and first-seen labelling downstream (never fabricated). `company_raw` only from payload or tenant config, never guessed from slug | OFF |
| A10 | Apply-URL verbatim | `apply_urls`/`source_url` are the payload's URLs verbatim after host/shape validation against the platform URL policy (exact hosts + path pattern + HTTPS, Ashby `_posting_url` precedent); constructed fallback only where the spec defines it (BambooHR share-URL fallback) and recorded as constructed in the spec amendment | OFF |
| A11 | URL policy + discovery | `discover_*` canonicalizer accepts exactly the platform's board/job URL shapes and rejects unsafe/unknown ones (parametrized rejection tests, S7 precedent); `SourceUrlPolicy` registered in `url_policies.py` with exact approved/board hosts | OFF |
| A12 | Transaction boundaries | Connector performs HTTP only through `ConnectorContext` (no DB access in connector module — boundary test precedent `test_greenhouse_http_fetch_is_outside_database_transaction`); claim-commits-before-HTTP and persist+fenced-finalize atomicity are engine properties (proven generically) — per-platform obligation is only: no connector-side state, no session-level state, `fetch_detail` identity-checked against tenant/source (Ashby precedent) | OFF |
| A13 | Deadline/limiter integration | All requests go through context rate limiting (0.5 rps default host bucket unless spec evidence sets otherwise); detail fetching respects `derive_detail_budget` (15 s task budget minus persistence reserve); deferral counters increment when budget exhausts instead of overrunning; 429/`Retry-After` honoured via shared retry policy; connector never claims source-wide rate enforcement (PERF-2026-12-07-06 remains open under Track B) | OFF (context suites) + LIVE (observed behaviour recorded) |
| A14 | Sanitized fixtures | ≥2 tenants' captures (or 1 with recorded reason, waves-plan §2.3) in `tests/fixtures/<platform_key>/<case>/` with manifest hashes + redaction status; committed fixtures are publication-safe derivatives (real IDs/counts, synthetic text — Greenhouse precedent); what was sanitized is recorded; replay suite passes offline | OFF + DOC |
| A15 | Schema-drift contract test | Mandatory for undocumented endpoints (Eightfold, JOIN, ApplicantPro/iSolvedHire core, Gem GraphQL fallback): a contract test pinning the exact response fields the parser consumes, failing loudly on shape change (missing/renamed field → `ConnectorParseError`, never silent nulls). Documented APIs get the same test at lower strictness (required-field presence) | OFF |
| A16 | DEP-C-16 declaration | Connector spec/evidence declares description availability: **listing-inline** (description in listing payload), **detail-required** (description only via detail fetch — counts against the shared 20/run detail budget), or **detail-unavailable** (no public description; skill extraction impossible for this platform until route changes). Declaration cites spec/sample evidence | DOC |
| A17 | Registry disabled-by-default | Explicit `registry.py` registration (coordinator-owned edit, §5.3); platform seed row stays non-publication-approved; no source is created enabled; deny-by-default intact (`test_publication_policy.py` unaffected) | OFF + DB (seed test) |
| A18 | Coverage registry updated | `docs/platforms.md` row + coverage data migration (§4.4) move the platform to `implemented` only with fixture-backed tests landed; `test_platform_seed.py`/`test_coverage_sync.py` pass; counts restated as implemented X/78 with live-verified subset named separately | DB |
| A19 | Live verification or honest label | §3 protocol executed on ≥1 real tenant → **live-verified**, or the platform ships labelled **DOCUMENTED** (spec-verified, live run not yet done) or **BLOCKED** (named blocker + unblock path). Registry presence alone is never implementation | LIVE / DOC |
| A20 | Benchmark bound | On the verification tenant, a full sync either fits the 15 s task budget or deadline-deferral counters prove bounded resumable behaviour (checkpoint advances; no invocation overruns). Bytes/sync and CPU/sync recorded in the evidence pack | LIVE + DB (resumable pagination precedent `test_resumable_pagination_checkpoint`) |

**Guard-counted DB tests per connector (estimated):** A4 + A6 as one parametrized DB module (`tests/db/test_connector_ingestion.py`, 2 cases × 15 platforms = **+30** collection, estimated) plus seed/coverage assertions already covered by existing tests (A17/A18 add 0–2). Everything else is offline. The wave guard delta is re-measured, never assumed (§4.3).

**What acceptance is not:** no connector claims publication approval, hosted behaviour, source-wide rate enforcement, or tier/cadence promises. `implemented` (registered + fixture-backed) ≠ `tested` (offline suite green) ≠ `live-verified` (real tenant complete run) — the three states stay distinct in every report (waves-plan §2, ADR 0005 states).

---

## 3. Live-verification protocol

### 3.1 Bounds (hard)

- **Tenants:** ≥1 real public tenant per platform for live-verified; ≤3 tenants per platform in Wave 1a (second tenant only to prove tenant isolation / multi-instance shape, e.g. WP Job Manager instances). Tenant slug copied from the employer's own careers link or discovery sample — never guessed, never enumerated by dictionary attack.
- **Request budget per tenant run:** listing pages as enumerated + detail fetches capped by the shared detail budget (20/run maximum, Track C D-5 counter semantics; listing-inline platforms spend 0). Total live requests per platform ≤ 150 (estimated bound: 3 tenants × (≤10 listing pages + ≤20 details + robots + retries)) — the actual count is recorded and any overrun stops the run.
- **Rate:** shared context limiter, 0.5 rps default per host, concurrency 1, honest User-Agent identifying JobIndex research. Discovery/probe share ≤10% of a platform's daily budget (waves-plan §2.1).
- **Robots:** `robots.txt` fetched and recorded per tenant host before the run; disallowed paths are not fetched. A robots/ToS-restricted route ends live verification for that platform at BLOCKED (M5) — no bypass, no alternate-UA tricks, no CAPTCHA solving.
- **Stop conditions:** 429/`Retry-After` honoured once, then stop; any challenge/anti-bot response (`AccessRestricted`) stops the run and is recorded; auth walls (401/403/login redirect) stop the run — no credentials are created, borrowed, or brute-forced.
- **Never:** create tokens/accounts, write to any hosted system, run against hosted Supabase, publish anything, or exceed the recorded budget to "finish" a tenant. Live verification writes only to the disposable local DB and the evidence folder.

### 3.2 Tenant evidence pack (R3) — required contents per platform

Stored at `evidence/remaining67-2026-12-08/wave1a/<platform_key>/` (README per folder, §7):

1. Tenant slug(s) + entry URL(s) and how each was sourced (discovery sample / employer careers link).
2. Robots check: robots.txt snapshot hash + the allow/disallow reading for every path fetched.
3. Request ledger: timestamped count by endpoint class (listing/detail/robots), total vs budget, any 429/challenge encountered.
4. Completeness arithmetic: oracle value, enumerated count, unique-ID count, reconciliation result (e.g. `totalCount 9 == len(result) 9`), label claimed (FULL/WINDOWED/UNKNOWN) with the proof sentence.
5. Sample hashes: SHA-256 of sanitized fixture responses committed to `tests/fixtures/`; what was sanitized.
6. Run outcome: fetch_run linkage (≥1 job linked to a successful complete fetch_run for live-verified), jobs/occurrences persisted on disposable PG16, deferral counters, bytes/sync + CPU/sync measured.
7. DEP-C-16 declaration (§2 A16) with evidence citation.
8. Verdict line: live-verified / DOCUMENTED / BLOCKED with the single next action if not live-verified.

### 3.3 Labelling rules

| Label | Meaning | Required evidence |
|---|---|---|
| **live-verified** | Real tenant run produced ≥1 job linked to a successful complete fetch_run on disposable PG16 | Full §3.2 pack |
| **DOCUMENTED** | Spec verified against discovery samples/docs; connector implemented + fixture-tested; live run not yet executed or tenant not yet sourced | Spec + fixtures + named reason live run is pending |
| **BLOCKED** | A named external blocker prevents live verification (token, robots/ToS, auth, no reachable tenant) | Blocker evidence + unblock path + owner (Uzair decision / publisher token / policy) |
| **implemented** (coverage state) | Registered connector + fixture-backed tests landed | A1–A18 pass; live label carried separately |

A platform may be `implemented` + DOCUMENTED (ships in the wave, live run scheduled) but the wave handoff must never call it live-verified. Comeet is the standing precedent: implemented, live BLOCKED (no publisher token), fails closed — **pass** as precedent.

### 3.4 Wave 1a live-verification feasibility (from discovery evidence, read 2026-12-08)

| Platform | Known public tenant evidence | Feasibility |
|---|---|---|
| BambooHR | Sample dir complete; spec verified tenant `flyio` (totalCount 9) | live-verified expected — **pass** (basis) |
| HiBob | Sample dir (career-site + listing samples, robots, log) | live-verified expected — **pass** (basis) |
| Rippling | Sample dir complete | live-verified expected — **pass** (basis) |
| Gem | Spec verified board `gem` (REST 200, full content inline); no sample dir under `gem` | live-verified expected; capture fixtures during build — **partial** (basis) |
| HireHive | Sample dir incl. page-2 + two tenant listings | live-verified expected — **pass** (basis) |
| Polymer | Sample dir complete | live-verified expected — **pass** (basis) |
| Trakstar | Sample dir complete | live-verified expected — **pass** (basis) |
| WP Job Manager | Multi-instance samples (several board robots files, WP-JSON index, sitemap) | live-verified expected on ≥2 instances — **pass** (basis) |
| JobKit | Sample dir (listing JSON + RSS + sitemap) | live-verified expected — **pass** (basis) |
| eJobSite | Sample dir (listing + countries) | live-verified expected — **pass** (basis) |
| ApplicantPro | Shared-core samples (listing/detail core) | live-verified expected via shared core — **pass** (basis) |
| iSolvedHire | Shared-core samples (listing/detail core) | live-verified expected via shared core — **pass** (basis) |
| JOIN | Spec verified tenant `saxenhammer-co1` (rowCount 3, SSR detail 200); no sample dir | live-verified expected; POST-path review first (§5.2 WS-F) — **partial** (basis) |
| Eightfold | Samples incl. two tenant listings (netapp, pcsx) + v2 detail | live-verified expected, dual-engine detect — **pass** (basis) |
| ADP | Sample dir complete; `cid=` tenant-key discovery is per-employer (waves-plan §3.3) | live-verified expected on sampled tenant; tenant discovery is the risk — **partial** (basis) |

"Basis pass" means discovery evidence supports a live run; it is not a live-verification result. All 15 live outcomes are **not measured** until §3.1 runs execute.

---

## 4. Wave verification gates

Sequence per wave (M3: one push + one S1 cycle per wave; each wave gated on the prior wave's CI acceptance):

### 4.1 Per-connector gate (before coordinator merge)

1. Offline suite for the connector green: `tests/connectors/test_<platform>.py` + `test_registry.py` + `test_connector_boundary.py` + `test_platform_inventory.py` (affected suites only — completed verified suites are not re-run wholesale per connector).
2. DB cases green on disposable PG16: the platform's parametrized cases in `tests/db/test_connector_ingestion.py` (A4/A6) + `test_platform_seed.py` + `test_coverage_sync.py`.
3. Fixture replay green (`test_capture_replay.py` pattern) with manifest hashes matching committed fixtures.
4. §2 checklist A1–A20 signed off in the platform evidence pack with per-row evidence pointers; coordinator spot-re-reads at least the completeness arithmetic and one fixture (integrated_state_verification: read back state, don't trust the report).

### 4.2 Wave-end gate (before preservation push)

1. **Full disposable-PG16 regression:** entire suite (offline + DB) on the wave candidate; baseline 1659/0 at pin content is the comparison floor — any count change is explained by added tests, any failure blocks the wave.
2. **PG17 parity scope:** DB suite + migration cycle on PG17 (S1's PG17 leg is the parity proof; locally, the DB subset covering new connectors + coverage migration runs on PG17 before push — full PG17 local run is **not measured** as a requirement, S1 leg is authoritative).
3. **Ruff + Mypy strict** clean on touched files (S1 runs both; local pre-check mirrors S1 commands).
4. **Migration cycle:** wave coverage migration upgrade → downgrade → re-upgrade on disposable PG16 with explicit revision selection (bare `upgrade head` is unsafe — two terminal revisions exist, retired 0018; Track E lineage protocol).
5. **Benchmark bound:** each platform's verification-tenant sync measured against the 15 s task budget (A20); a platform exceeding it without deferral-counter proof fails the wave gate for that platform (ships DOCUMENTED/BLOCKED or is dropped from the wave, wave proceeds).
6. **Secret scan:** content-level scan of the full push set (fixtures included — sanitized derivatives only; manifest `redacted` flags verified).

### 4.3 Collection re-measure + operator guard patch

1. Re-measure: `python -m pytest tests/db --collect-only -q | grep -cE "tests/db/test.*::"` on the wave candidate (the exact S1 derivation). Delta vs 247 is reported with the per-platform DB-test arithmetic (§2: estimated +30 for Wave 1a → 277, **estimated** until measured).
2. The guard value changes only via the operator patch route: coordinator prepares the one-line `EXPECTED_DB_TEST_COUNT` patch with the measured count; Uzair applies it as the operator push after the wave preservation push lands (GitHub App cannot write workflows). One cumulative guard patch per push cycle (Track E S-6 queue rule).
3. S1 dispatch (Uzair) → both legs green at the wave SHA with guard assertion holding = **wave CI acceptance**. A red leg is a wave defect: fix on the wave branch, re-push, re-dispatch — never rationalize a count mismatch.

### 4.4 Coverage migration per wave

- One data migration per wave (0023/0024 pattern): idempotent, reversible, moves exactly the wave's platform rows to `implemented` in `docs/platforms.md` seed terms; TESTED/VERIFIED machine states are not claimed by the migration (CI/hosted evidence governs those).
- Number allocated at creation against the actual integrated head (0025 = Track E storage, reserved; Wave 1a takes the next free number at authoring time — expected 0026 if nothing intervenes, **estimated**; coordinator confirms head before authoring).
- `down_revision` chains explicitly; hosted application is never authorized by the migration's existence (0024 precedent wording retained).

### 4.5 Preservation + rollback

- One consolidated push-files snapshot per wave (raw bytes, explicit staging, per-file blob equality hard stop, fresh-checkout verification, zero-deployment check) onto the actual S1-green remote head; checkpoint section allocated in queue order (§7).
- **Rollback path:** connectors ship disabled-by-default with no enabled sources, so rollback is: revert the wave snapshot commit (or supersede with a fix snapshot), downgrade the coverage migration (restores `outstanding` rows), re-measure collection, operator guard patch back. No hosted state exists to roll back (M7). A single defective connector is disabled by removing its registry entry in a fix snapshot — the wave is not reverted wholesale for one platform defect unless the defect is in shared code.
- **Revert rehearsal:** downgrade path exercised locally at §4.2 step 4 before push (rehearsal = the downgrade/re-upgrade cycle itself, **pass** criterion).

### 4.6 What wave gates never do

Dispatch S4, touch hosted Supabase/Vercel, enable sources, approve publications, or claim hosted performance. Hosted p95 / 500K remain **not measured** throughout Track D.

---

## 5. Parallel assignments and file ownership (Wave 1a)

### 5.1 Coordinator (single owner of shared state)

One Track D coordinator owns: worktree/branch, sequencing, all shared-file edits (§5.3), coverage migration authoring, collection re-measure + operator patch preparation, preservation push, checkpoint/register updates, and the wave handoff. Workstream subagents never push, never edit shared files, and never dispatch CI. Coordinator merges workstream outputs one family at a time, running §4.1 per connector.

### 5.2 Workstreams by shared engine/template (15 platforms)

Sequencing rule: **template-first**. WS-A lands first and proves the list+detail template end-to-end (including the first parametrized DB cases and the first evidence pack). WS-B…F start in parallel with WS-A on spec/fixture preparation, but their code merges only after WS-A's template is coordinator-accepted — template defects surface on 3 platforms, not 15.

| WS | Platforms | Shared pattern | Why grouped |
|---|---|---|---|
| **A (template)** | BambooHR, Rippling, HiBob | Tenant-subdomain JSON list + per-job detail; count oracle (`totalCount`/list equality); description detail-required (DEP-C-16) | Proves list+detail + detail-budget accounting + oracle arithmetic once |
| **B** | Gem, Eightfold | Cross-check/dual-engine: Gem REST array + GraphQL count cross-check; Eightfold v2 + legacy engine detect | Undocumented-endpoint contract tests (A15) are the shared hard part |
| **C** | HireHive, Polymer, Trakstar | Paginated JSON listing + detail (HireHive page-2 sample proves pagination shape) | Pagination-past-caps proof (A2) repeats |
| **D** | WP Job Manager, JobKit, eJobSite | Board engines, many instances per connector; WP REST / RSS+sitemap / totals enumeration | Multi-instance tenant handling + board closure caution (board removal ≠ employer closure; WINDOWED unless enumeration proven per engine) |
| **E** | ApplicantPro + iSolvedHire | One shared `/core/jobs/{domainId}` core, two platform registrations | Build once, parameterise (review §2 shared-engine win); one module, two registry entries, per-platform fixtures |
| **F** | JOIN, ADP | POST-path platforms: JOIN read-only GraphQL POST + SSR detail; ADP requisitions POST + per-employer `cid=` discovery | Both blocked on the POST client-path policy review (SSRF/redirect, non-`public_read` mode) — coordinator clears that review before WS-F code merges; ADP tenant discovery detector ships with the connector |

### 5.3 File ownership

**Per-workstream owned files** (workstream creates/edits; coordinator reviews):

- `src/jobindex/connectors/<platform_key>.py` (WS-E: one shared-core module + two thin platform bindings)
- `tests/connectors/test_<platform_key>.py`
- `tests/fixtures/<platform_key>/<case>/` (manifest + request + response)
- `evidence/remaining67-2026-12-08/wave1a/<platform_key>/` (evidence pack §3.2 + README)
- Spec amendment notes appended to the platform's discovery spec copy in the evidence pack (discovery originals are read-only evidence)

**Coordinator-only shared files** (workstreams propose diffs in their reports; coordinator applies):

- `src/jobindex/connectors/registry.py` (one registration line per platform)
- `src/jobindex/db/url_policies.py` (one policy entry per platform)
- `tests/db/test_connector_ingestion.py` (parametrized cases — coordinator adds each platform's cases at merge, keeping guard arithmetic single-sourced)
- `docs/platforms.md` (coverage rows) + the wave coverage migration (`migrations/versions/`)
- Ingestion template touchpoints: **none expected** — S7 connectors needed no per-platform ingestion changes (generic path + URL policy only). If a platform proves to need one, it follows the ~5-lines/path helper pattern in a coordinator-owned change, re-verified against Tracks B/C/E ingestion sequencing (Track E S-6: -02 lookup → -01 fencing → -05 hook → -03 paths; Wave 1a merges after -02's lookup lands or re-verifies against it)
- `src/jobindex/connectors/README.md` platform list, checkpoint + problem register, `IMPLEMENTATION_CHECKPOINT.md` wave section
- `.github/workflows/s1-postgresql-verification.yml` — never edited by Muse; operator patch prepared for Uzair (§4.3)

**Collision rule:** two workstreams never edit the same file. `context.py`, `base.py`, `ingestion.py`, `strategy.py` are frozen for Wave 1a unless the coordinator approves a shared change with re-verification of all landed connectors (a shared change re-opens §4.1 for every platform already merged).

### 5.4 Ponytail scope discipline — what does NOT get built

- No per-connector ingestion forks, persist adapters, or dedup logic (generic engine owns them; proven once).
- No new strategy-catalog entries by default (S7 precedent: generic path; strategy entry only if a platform needs multi-method fallback, coordinator decision with evidence).
- No token/credential paths, no browser automation, no CAPTCHA handling (M5/M7).
- No new fixture format, capture tooling, or test harness (existing manifest format + replay tooling reused).
- No per-connector DB test suites duplicating generic engine tests (2 parametrized cases/platform maximum, §2).
- No tenant-discovery automation in Wave 1a (manual tenant sourcing from discovery samples; discovery channels are a separate track concern — ADP detector is the single exception, scoped to URL fingerprinting in `discover_adp`).
- No speculative configurability: tenant config carries only what the spec's tenant-key rule requires (secrets rejected by `Tenant` already).

### 5.5 Later waves reuse the pattern

| Wave | Platforms | Pattern change vs Wave 1a |
|---|---|---|
| 1b enterprise APIs (7: Workday, Oracle, Taleo, CSOD, Phenom, UltiPro, Zoho) | Facet-partition completeness proofs (Workday sums past 2,000; Oracle `TotalJobsCount` + facet-split past 10,000); POST search APIs; per-tenant variant probing (Taleo TBE/TEE) | Same §2 checklist; A3 oracle arithmetic becomes facet-sum reconciliation; WS grouping by search-API family; Zoho/UltiPro live runs wait on Uzair robots/ToS policy decision (M5) |
| 2 feeds (9) | RSS/XML feed enumeration; WINDOWED default (feeds are recent slices) | A3 expects WINDOWED unless feed proves full enumeration; closure via positive evidence only |
| 3 HTML/JSON-LD (24) | Shared sitemap-enumeration + JobPosting JSON-LD parser built once (review §2), per-platform selectors only | One engine workstream first (template), then per-platform selector workstreams; A15 contract tests pin JSON-LD fields; Paycom robots decision gates its live run |
| 4 blocked/probe-first (12) | Fail-closed BLOCKED registry entries + probe evidence; TalentReef/eJobBoard alternate-egress probes (O2) | Acceptance = honest BLOCKED/DOCUMENTED labels with unblock paths; no connector code for restricted platforms beyond the registry entry + probe record |

Each wave: own dated prompt ID assigned at proposal (R2), own coverage migration, own S1 cycle, own handoff. Wave N+1 code starts only after Wave N CI acceptance (M3).

---

## 6. Cross-track dependencies affecting testing/ownership

| Track | Dependency | D4 consequence |
|---|---|---|
| B (-01 limiter) | PERF-2026-12-07-06/07/08 open; shared limiter + staged persistence + enrichment convergence in flight; Gate C claim-SQL sequencing | Connectors integrate the *current* context deadline/limiter contract (A13) and claim no source-wide enforcement; if -01 lands its persist/fencing change mid-wave, coordinator re-verifies merged connectors against it before the wave gate (ingestion order -02 → -01 → -05 → -03) |
| C (-05 resume matching) | Contract v1 at Gate 1 freeze (hook after `normalize_posting`, 20/run counter, M19/M23 states); DEP-C-16 declarations; pre-freeze connectors re-verified against v1 before coverage claims stand (M10) | A16 declaration is mandatory from Wave 1a day one; Wave 1a live-verified labels stand, but skill-extraction readiness claims wait for contract-v1 re-verification |
| E (-02 storage) | 0025 reserved; ingestion tombstone lookup lands before -03 paths; push queue serialized onto S1-green heads; one cumulative guard operator patch per cycle | Wave coverage migration numbers allocate after 0025 against actual head (§4.4); Wave 1a push queues behind any in-flight E push; guard patch prepared once per cycle |
| F (-04 deployment readiness) | Publication wiring absent fail-closed (SEC-26/27); M23 permission classes (0 permitted at F close) | Connector-verified ≠ publication-approved stays absolute; no Wave 1a test may assert publishability; description-derived evidence retention follows F's M23 acknowledgement |

---

## 7. Documentation obligations per wave

1. **README in every new folder:** each `wave1a/<platform_key>/` evidence dir, each new `tests/fixtures/<platform_key>/` case dir inherits the fixtures README format, any new code folder gets a README before code lands.
2. **Coverage counts:** handoff states implemented X/78, live-verified subset by name, DOCUMENTED/BLOCKED by name with reasons; `docs/platforms.md` updated in the same changeset as the coverage migration.
3. **Defect/problem IDs:** every defect found gets a permanent ID in the problem register (existing PERF/WS numbering continues; new connector defects take the next register IDs, never reused); rejected alternatives recorded with reasons.
4. **Evidence labelling:** every verdict in packs and handoffs uses pass/fail/partial/estimated/not measured/blocked with environment + dataset named (disposable PG16/PG17, tenant, request counts); helper-level results never upgrade integrated claims; corrections stated as supersessions.
5. **Checkpoint sections:** one checkpoint section per wave (allocated in push-queue order), recording pin base, per-platform verdict table, guard delta arithmetic, migration number, S1 run ID/URL on acceptance, and the exact next-wave decision for Uzair.
6. **Spec fidelity:** discovery specs are the contract; deviations land as dated spec amendments in the evidence pack with probe evidence, never as silent code divergence.

---

## 8. Skipped / not checked, and risks

**Skipped (by design):** no code, no test execution (not even collect-only — guard arithmetic in §2/§4.3 is **estimated** from the S7 pattern and must be re-measured at wave gate), no live requests, no DB inspection beyond file reads, no S4 anything.

**Not checked:** per-platform spec details beyond BambooHR/Gem/JOIN (read in full) — WS assignments for Polymer/Trakstar/HiBob/Rippling grouping rest on sample-dir shapes and review §2 routes, to be confirmed at each workstream's probe step; Eightfold dual-engine specifics beyond sample listing; ADP `cid=` discovery mechanics beyond the waves-plan note; whether `strategy_worker` still rejects non-Greenhouse sources at pin content (waves-plan statement predates Phase H generic ingestion — coordinator verifies before WS-A merges; if the strategy path is still Greenhouse-only, Wave 1a uses generic ingestion exclusively, which is the S7 precedent anyway).

**Risks the coordinator must carry:**
- POST-path policy review (WS-F) is on the critical path for JOIN/ADP; if it slips, WS-F platforms ship DOCUMENTED and the wave proceeds without them.
- Guard arithmetic: if per-platform DB cases grow beyond 2/platform, the operator patch delta grows; §4.3 re-measure catches it, but S1 red-leg risk rises with each unmeasured assumption — keep DB cases parametrized and minimal.
- Shared-file contention with Tracks B/C/E ingestion changes landing mid-wave: freeze rule (§5.3) + re-verification at wave gate is the mitigation; a mid-wave -01 persist change re-opens §4.1 for merged platforms.
- Live-verification tenant churn: discovery tenants from 2026-12-07 may have changed boards by execution time; evidence packs record the run-date tenant state, and a vanished tenant downgrades the platform to DOCUMENTED with a named re-probe action rather than failing the wave.
- Board-engine closure semantics (WS-D): board expiry is weaker closure evidence than origin-ATS removal; WINDOWED default stands until per-engine enumeration proof exists — labelling a board FULL on sitemap presence alone would mass-close live jobs.

**Single next action for the parent review:** fold §2 (checklist), §4 (gates) and §5 (assignments/ownership) into the -03 final prompt's verification and execution sections; the open Uzair decisions this workstream surfaces are: R2 per-wave prompts vs single prompt, O1 S8 pilot, and the WS-F POST-path review ownership (Track D coordinator vs Track B).
