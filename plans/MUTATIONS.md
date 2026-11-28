# Plan mutations

Every change to wave sequencing, step scope, dependencies, or an accepted decision is
recorded here with its reason and its effect on invariants. Silent reordering is a
process defect (`plans/jobindex-blueprint.md` §6).

---

## M-001 — Phase 0 adversarial review remediation

- **Date:** 2026-11-13
- **Trigger:** adversarial architecture review of the Phase 0 package returned a
  **No-go** verdict: 12 critical, 13 major, 11 minor findings.
- **Scope:** documents only. No runtime code exists yet, which is why the whole set
  could be fixed before S1 instead of being deferred into migrations.
- **Dependency graph:** **changed.** `S9` now depends on `S7 + S12` (was `S7`); `S13`
  now depends on `S7, S8, S10, S11, S12` (was `S11, S12`); `S14` now depends on
  `S9 + S13` (was `S9, S12`). S2 gained the coverage generator.
- **Invariants:** 1, 2, 3 and 5 are strengthened. None weakened. No acceptance
  criterion was lowered.

### Critical findings

| ID | Finding | Resolution | Where |
|---|---|---|---|
| C1 | `job` had a random UUID and no natural key, so re-runs duplicated jobs | `UNIQUE (origin_source_id, origin_external_id)`; `job_occurrence` keyed `(source_id, external_id)` | `docs/schema.md` §5, §6 |
| C2 | No legal state for the losing row of a merge | `job_cluster` + `is_canonical` + partial unique index; losing jobs stay with occurrences intact | `docs/schema.md` §5 |
| C3 | Liveness trigger was on `job`, but occurrence updates never touch `job`, so it never fired | deferred constraint triggers on `job_occurrence` (`is_live`, `job_id`) and on `job.status` | `docs/schema.md` §8 |
| C4 | Absence-based closure had no defined start point or predicate | `job.stale_since_at`, `fetch_run.listing_complete`, and the closure predicate written as SQL | `docs/schema.md` §11 |
| C5 | `fetch_run` written at completion was lost entirely on a crash | written at **claim**, finalized at completion, `abandoned` outcome on heartbeat expiry | `docs/schema.md` §7, ADR 0003 |
| C6 | Queue uniqueness was vacuous (`gen_random_uuid()` per insert) | partial unique index on `source_id` for `pending`/`running` | `docs/schema.md` §10, ADR 0003 |
| C7 | 23 ATS rows had no owning step; S12 claimed 13 boards out of 11; four rows carried wrong transport facts (Taleo TBE/TEE endpoints swapped, Eightfold given Phenom's path, Teamtailor auth wrong) | `Wave` column on all 78 rows + §1a ownership table; counts asserted to sum to 78; transport facts corrected and unverified endpoints marked TBD | `docs/platforms.md` |
| C8 | Dedup (S9) was gated on S7 only, where cross-source overlap is near zero | S9 deps `S7 + S12`; eval set drawn from board-vs-ATS overlap | plan §2, S9 |
| C9 | `verified` was hand-edited until S14, i.e. a claim with no evidence | coverage generator ships in **S2**; `verified` is generated; S14 extends it | plan S2, S7, S14; `docs/platforms.md` |
| C10 | "500k jobs" was assumed to follow from 78 platforms; it does not | ADR 0005 states the arithmetic: ~8–10k tenants needed, discovery strategies, and that the number is measured in S14 | `docs/adr/0005-tenants-and-secrets.md` |
| C11 | Keyset pagination on `posted_at` silently drops NULL rows and is not a valid cursor | `sort_at = coalesce(posted_at, first_seen_at)` generated NOT NULL; `(sort_at, id)` cursor; matching indexes | `docs/schema.md` §5, ADR 0004 |
| C12 | S14 could run before the last connector wave, producing a premature coverage claim | S14 deps `S9 + S13` | plan §2, S14 |

### Major findings

| ID | Finding | Resolution | Where |
|---|---|---|---|
| M1 | S3 rollback said "delete the source row; occurrences cascade" — occurrences never cascade and must not be deleted | rollback is `source.enabled = false`; dev-only DB reset otherwise | plan S3 |
| M2 | `MAX_CLUSTER_SIZE` cap had no terminating algorithm | weight-ordered union-find with pre-union size check; rejected edges logged | ADR 0002 §6 |
| M3 | Blocking keys referenced columns that do not exist (`company_key`, `city_key`, `apply_host`) | keys restated on real columns; vacuous same-source key removed | ADR 0002 §2 |
| M4 | Veto rule 1 had no NULL semantics | veto fires only when all compared components are non-NULL; otherwise score capped at 0.85 | ADR 0002 §4 |
| M5 | Liveness guard was described but not implementable, and status/liveness ordering was unspecified | deferred constraint triggers, reopen path as one transaction | `docs/schema.md` §8 |
| M7 | Circuit breaker had no `degraded → healthy` transition | recovery transition added, plus per-`error_class` counter semantics | ADR 0003 |
| M8 | Replayed runs could duplicate `change_event` rows | `UNIQUE (occurrence_id, field, new_value, fetch_run_id)` | `docs/schema.md` §9 |
| M9 | Heartbeat/reclaim and the `abandoned` state path were unspecified | `heartbeat_at`, reclaim SQL, 3-attempt abandon rule, abandoned≠failure | ADR 0003, `docs/schema.md` §10 |
| M10 | Search ADR used a non-existent `salary_min_normalized`, mixed 100k/500k scales, and `search_tsv` had two definitions | `salary_min`; 500k as the single scale; column defined once in schema, ADR indexes it | ADR 0004 |
| M13 | `platform` registry did not exist, so class/wave lived only in Markdown and coverage could not be DB-backed | `platform` table seeded from `docs/platforms.md`; drift test | `docs/schema.md` §3 |

The remaining major findings — **M6, M11, M12** — were documentation-consistency
items (stale cross-references, an implicit S1 table set, inconsistent table names such
as `dedup_candidate_queue` vs `dedup_candidate`). They are fixed in place by the edits
listed under the minor findings and in the plan/schema diffs above, which is why they
have no separate row here. No major finding was dropped.

### Minor findings

| ID | Finding | Resolution |
|---|---|---|
| m1 | ADR 0003 cross-referenced "ADR-0002-era rules" for closure | now cites the S6 suite and `docs/schema.md` §11 |
| m2 | A job could only keep one apply URL | `job_occurrence.apply_urls text[]` + generated `apply_url` |
| m3 | `description` nullable in places where it is always required | `NOT NULL DEFAULT ''` on both columns |
| m4 | `next_due_at` was computed non-sargably | materialized column + partial index |
| m5 | `format: email`-style enum drift | enums centralized in `docs/schema.md` §2 |
| m6 | Queue `state` index did not match the claim query | partial index on `available_at WHERE state='pending'` |
| m7 | S1's table set was implicit, inviting a rewritten baseline migration | explicit S1 table set in `docs/schema.md` §13 and plan S1 |
| m8 | `apply_url` had no primary/tie-break rule | `apply_urls[1]` is the primary, documented |
| m9 | Taleo endpoints were swapped (TBE vs TEE) | corrected |
| m10 | Phenom and Eightfold shared an identical endpoint claim | Eightfold marked TBD; probe-first |
| m11 | README's schema section reference was stale | corrected to §11 |

### Accepted and deferred (deliberately not fixed in Phase 0)

These are **not** oversights. Each is deferred to a named step because it cannot be
resolved without runtime evidence.

| Item | Why deferred | Resolved by |
|---|---|---|
| Live probe of every platform endpoint | Requires network access and real tenants; Phase 0 has no runtime | S2 capture tool, then each wave's probe-first rule |
| Which C2 rows demote to C3 | Depends on probing | S8/S10/S11 demotion rule |
| Dedup thresholds and precision number | Must come from a ≥400-pair labeled set | S9, ADR 0002 stays `Proposed` |
| The actual tenant count and job count | Depends on the acquisition job | ADR 0005 mechanism; measured in S14 |
| Cost model figures | Depends on measured tenant count and request volume | S15 `docs/cost-model.md` |
| PR/CI automation | `gh` is absent; direct mode is the accepted workflow | not planned; commits are the review artifact |
| Full NFR numbers | Need 7 days of production-shaped runs | S14 `docs/nfr.md` |

### Verification of this mutation

- `docs/platforms.md`: 78 data rows, 78 distinct waves-owners, wave counts sum to 78,
  class counts match the stated distribution.
- `docs/schema.md` v2 is the single source for identity, liveness, closure and the S1
  table set; no other document redefines those.
- ADR 0002 remains `Proposed`; ADR 0005 is `Proposed` pending tenant-count approval.
  ADRs 0001, 0003, 0004 are `Accepted`.
- The approval gate in plan §7 now names three things to approve: wave sequencing,
  platform inventory, tenant-count target.

---

## M-002 — findings caught while verifying M-001

- **Date:** 2026-11-13
- **Trigger:** re-running the consistency checks over the remediated documents rather
  than trusting the edit list.
- **Scope:** documents only; no dependency or scope change.

| ID | Finding | Resolution | Where |
|---|---|---|---|
| V1 | `job_cluster.canonical_job_id` and `job.is_canonical` could disagree, producing a cluster with **zero** canonical rows — a job silently absent from `/v1/jobs`, which is worse than a duplicate. The partial unique index constrains two canonical rows, not zero. | `canonical_job_id` named the authority; `is_canonical` a maintained denormalization; deferred constraint trigger `cluster_has_canonical` asserts the cluster has a canonical member at commit | `docs/schema.md` §5 |
| V2 | `job_cluster.canonical_job_id` and `job.cluster_id` are mutually referential, and no write order was documented — the obvious "insert cluster first" order cannot work | documented the only valid three-step order in one transaction | `docs/schema.md` §5 |
| V3 | ADR 0003's Enqueue section said "two statements" and showed three; the schedule-advance statement also advanced `open` sources, delaying a half-open probe by up to a full tier interval | three statements, fixed order, `health <> 'open'` excluded from the advance | `docs/adr/0003-scheduling-and-queue.md` |
| V4 | ADR 0005's reversal cost implied `source` rows may be deleted, contradicting the no-delete rule that protects occurrences | `candidate`/`rejected` rows (no occurrences) may be disabled; a `validated` source is disabled, never deleted | `docs/adr/0005-tenants-and-secrets.md` |
| V5 | Major findings were numbered M1–M13 with M6, M11, M12 absent from the table, which reads as three dropped findings | stated explicitly that they were the documentation-consistency items, fixed in place, none dropped | this file |
| V6 | README said "two things must be approved" while the gate lists three | corrected to three, self-reference fixed | `README.md` |
| V7 | Plan §7 quoted "~10–20k jobs" at 1–2 tenants per platform while ADR 0005 derives ~20k–50k; two documents, two answers to the same arithmetic | plan now quotes ADR 0005's figure | plan §7 |

**Verification of M-002:** the platform-count script reports 78 data rows, class counts
`{C1: 11, C2: 31, C3: 18, C4: 9, EX: 9}`, wave counts
`{S3: 1, S7: 10, S8: 15, S10: 8, S11: 8, S12: 9, S13: 18, EX: 9}`, no blank or multi-wave
cell, no duplicate platform name, no row claiming `Verified` ≠ `no`; step `Deps` lines
match plan §2; every `docs/schema.md` §-reference resolves to an existing section.

> Those counts are **historical**. The authoritative inventory is brief-exact v1.0 and
> is recorded in M-003 below; the M-002 text is preserved as history, not rewritten.

---

## M-003 — restore the brief's exact platform inventory (scope authority)

- **Date:** 2026-11-13
- **Trigger:** the project owner supplied the brief's authoritative list — **58 ATS +
  20 board software platforms, by exact name**. The v0.2 inventory was a reconstruction:
  it renamed platforms (`Cornerstone OnDemand` for `CSOD`, `UKG Pro` for `UltiPro`,
  `Oracle Recruiting Cloud` for `Oracle Recruiting`, `ADP Workforce Now` for `ADP`), kept
  platforms the brief does not name (Softgarden, Sympa, Newton, Gupy, Factorial, Kenoby,
  SilkRoad, Talentsoft, eRecruiter, Bullhorn, PeopleSoft, JobScore, PCRecruiter, CATS,
  ClearCompany, Harri, Built In, Otta), invented nine consumer board rows
  (Remote OK, Remotive, …), and marked nine rows `EX`.
- **Scope:** documents only. No dependency-graph change; the wave graph
  `S3 → {S7, S10, S12} → {S8, S11} → S9 → S13 → S14` is unchanged.
- **Authority:** `docs/brief-platforms.txt` is now the frozen manifest. `docs/platforms.md`
  is checked against it row-for-row, both directions.

### What changed

| Area | Before (v0.2) | After (v1.0) |
|---|---|---|
| Platform names | reconstructed / renamed / substituted | the brief's exact 58 + 20, verbatim |
| Board family | consumer boards (Remote OK, Remotive, …) | **job-board software platforms** (Niceboard, WP Job Manager, SmartJobBoard-class) |
| Exclusions | 9 `EX` rows with reasons | **0 exclusions**; `outstanding` is the only alternative to `verified` (ADR 0005 §A) |
| Class counts | C1 11, C2 31, C3 18, C4 9, EX 9 | **C1 11, C2 21, C3 26, C4 20** |
| Wave counts | S3 1, S7 10, S8 15, S10 8, S11 8, S12 9, S13 18, EX 9 | **S3 1, S7 10, S8 6, S10 8, S11 7, S12 20, S13 26** |
| Forecast | 64 of 78 with evidence or exclusion | **52 of 78 point, range 48–58, 0 excluded, 26 named outstanding** |
| `platform_class` | `C1,C2,C3,C4,EX` | `C1,C2,C3,C4` |
| Coverage | hand-edited `Verified = yes/no` | generated `coverage_state` across `implemented`, `tested`, `verified`, `outstanding` |
| Transport changes | one-way C2→C3 demotion | demotion **and** C3→C2 promotion, each with probe evidence |

### Files touched

- `docs/brief-platforms.txt` — new; frozen verbatim manifest.
- `docs/platforms.md` — v1.0; brief-exact 78 rows, wave ownership, forecast, demotion and
  promotion rules, no exclusions section.
- `docs/schema.md` — §1 wording, §2 `platform_class` without `EX` plus new
  `coverage_state` enum, §3 `coverage_state`/`coverage_reason` and
  `outstanding_requires_reason`; `exclusion_reason`/`ex_requires_reason` removed.
- `plans/jobindex-blueprint.md` — S0 verification, S2 coverage wording, S7/S8/S10/S11/
  S12/S13 platform lists, S14 `Coverage`, S15 outstanding platforms, §5 risk row, §7
  inventory wording.
- `docs/adr/0005-tenants-and-secrets.md` — current-state note now says v1.0 brief-exact.
- `README.md` — platform/tenant/connector/job definitions, brief-exact 78, consumer
  boards out of scope, A/B/C approval framing.
- `scripts/verify_phase0.py` — new gate; asserts the inventory contract and schema refs.

### Invariants

None weakened. Two are strengthened:

- Invariant 6 ("nothing claimed working without a live example and a `fetch_run` row")
  now applies to a `coverage_state` machine rather than a boolean.
- The no-exclusion rule means a hard platform cannot leave scope by being relabelled.

### Verification of this mutation

`python scripts/verify_phase0.py` must exit 0 and print:

- manifest: `ATS = 58`, `BOARD = 20`, `total = 78`;
- inventory: 78 data rows, exact-name match both directions, no duplicates;
- no `EX` class, no missing or multi-valued `Wave`;
- wave counts `{S3: 1, S7: 10, S8: 6, S10: 8, S11: 7, S12: 20, S13: 26}`, sum 78;
- class counts `{C1: 11, C2: 21, C3: 26, C4: 20}`, sum 78;
- every step `Deps` target exists; every `docs/schema.md §N` reference resolves;
- every coverage state is one of the four allowed values.

---

## M-004 — S4 public API contract and frontend architecture (contract preparation only)

- **Date:** 2026-11-28
- **Trigger:** S4-B directive to prepare the versioned public API contract and
  architecture decision documentation before implementing any API handlers or frontend
  components.
- **Scope:** documents and contract only. No API handler implementation, no frontend
  implementation, no migrations, no live database access, no deployment, no changes to
  the original `D:\ATS` worktree, no staging/commit/push.
- **Dependency graph:** unchanged.
- **Invariants:** none weakened. The closure, liveness, dedup, and no-exclusion
  invariants are preserved in the publication policy.

### What changed

| Area | Before | After |
|---|---|---|
| UI (ADR 0001) | Jinja server-rendered, no SPA build step | Next.js frontend, independently replaceable, separate Vercel project (ADR 0006) |
| API contract | None (planned inline in S4) | `docs/openapi.yaml` v1.0.0: `/v1/jobs`, `/v1/jobs/{id}`, `/v1/sources`, `/v1/coverage` |
| Search ADR (0004) | Opaque cursor `(sort_at, id)` | Signed, versioned cursors with filter fingerprint; description-search restriction; frontend 5s polling note |
| Build plan (S4) | Jinja minimal UI | Contract-first, Next.js frontend, deny-by-default publication, test strategy |
| Documentation index | ADRs 0001–0005 | Adds ADR 0006 + `openapi.yaml` to `docs/README.md`; root README updated |

### Files touched

- `docs/openapi.yaml` — new; versioned public API contract
- `docs/adr/0006-frontend-api-contract.md` — new; ADR 0006
- `docs/adr/0001-tech-stack.md` — UI supporting decision amended
- `docs/adr/0004-search.md` — cursor, description-search, polling amendments
- `plans/jobindex-blueprint.md` — §4 S4 amended
- `docs/README.md` — index updated (ADR 0006, openapi.yaml)
- `README.md` — table, read order, out-of-scope, next milestone updated
- `plans/MUTATIONS.md` — this entry

### Acceptance criterion (preserved)

A complete visual redesign must be possible without modifying FastAPI, the database
schema, extraction workers, or the public API contract.

### Stop point

Contract review of `docs/openapi.yaml` is required before any handler or frontend
implementation.

---

## M-005 — S4-B2 OpenAPI contract corrections and final architecture review

- **Date:** 2026-11-28
- **Trigger:** S4-B2 directive to correct the OpenAPI contract, ADR, blueprint and
  relevant documentation before any API handler or frontend implementation.
- **Scope:** Contract and documentation corrections only. No API handler
  implementation, no frontend implementation, no database migration, no live database
  access, no external requests, no deployment, no changes to the original `D:\ATS`
  worktree, no staging/commit/push.
- **Dependency graph:** unchanged.
- **Invariants:** none weakened. The closure, liveness, dedup, no-exclusion, and
  publication-policy invariants are preserved.

### What changed

| Area | Before | After |
|------|--------|-------|
| Keyword search (`q`) | Matched title + description via `search_tsv`; restricted-description queries rejected 400/403 | Matches approved fields only (title, company, structured location, raw location); `search_tsv` not used for public matching; valid query with no approved match returns HTTP 200 empty; ordinary keyword searches never rejected 400/403 |
| Visibility predicate | Listing-only eligibility | Same visibility predicate for listing and direct detail: canonical status open, canonical record designated, canonical origin independently allowlisted, ≥1 eligible live occurrence with approved application URL, synthetic records excluded, every occurrence independently allowlisted; deny-by-default kept; Figma/Boulevard pending |
| Source attribution | Platform, source URL, apply URL | Stable public source key, platform key, platform display name, employer display name, approved original source URL, primary live application URL, approved multi-source attribution, multiple original application URLs in detail; inactive occurrences return null/empty application-link fields; internal UUIDs/private metadata not exposed |
| Search filters | Keyword, company, location, remote, employment type, salary_min/currency/period, posted_after, sort, limit, cursor | Adds `status` (initially `open` only) and explicit `platform` filter; status/currency/period enum values verified against schema; trimming, normalization, wildcard treatment, company exact/trigram fallback defined; repeated and unknown scalar params rejected consistently; limit 50/20/100; cursor ≤2048 chars with bounded decoded payload |
| Salary semantics | salary_min/currency/period loosely coupled | `salary_min`, `salary_currency`, `salary_period` required together; invalid combinations 422; match compatible currency+period only, no conversion/annualization; null≠zero; estimated excluded by default; lossless decimals; currency/period verified against schema |
| Pagination | `(sort_at, id)` opaque cursor | Deterministic total ordering (newest: `sort_at DESC, id DESC`; relevance: `rank DESC, sort_at DESC, id DESC`); cursor preserves version, sort keys, lossless rank, filter fingerprint, sort mode, company exact/fuzzy decision, publication-policy fingerprint, expiry, integrity signature; rejects tampered/expired/malformed/oversized/filter-mismatched cursors; insert-only guarantee, no snapshot claim |
| Sources endpoint | Unbounded list | Bounded, paginated `GET /v1/sources` with optional platform filter, validated limit, stable ordering, opaque cursor, approved source identity, employer/platform attribution, safe original board URL; restricted/synthetic/private/internal fields excluded |
| Coverage endpoint | Aggregated stats | Separates contractual platform coverage (58 ATS + 20 boards = 78 required) from environment-specific public inventory; implemented/tested/live-verified platform and tenant counts; evidence timestamp; optional public inventory stats; live verification ≠ publication |
| Response models / errors | 200/400/401/403/422/429/500 | Adds 503; 400 for malformed cursor/request, 422 for invalid values/combinations, 404 for unavailable/hidden job, 429 with Retry-After, 503 for DB unavailable/exhausted budget/temporary failure; malformed UUID defined; strict public projections; examples marked synthetic |
| Search security | Read-only search role (partial) | Clarified: search DB role read-only for search path only (not entire FastAPI); extraction credentials/write separate; search restricted to necessary columns/projections; no restricted descriptions/raw payloads/operational tables; rate limiting across serverless instances; caching accounts for environment/publication policy/normalized params; publication revocation invalidates cache; Vercel + Supabase only; no infra changes this phase |
| Performance benchmark | 500k rows, p95 < 300ms | Preserved; reproducible benchmark protocol defined (warm-up, sample size, concurrency 1 and 8, p50/p95/p99, query plans, separate latency reporting); no live DB access or benchmark execution this phase |
| Folder documentation | Not established | Every authored folder/subfolder must contain its own README.md (9 required sections); added to architecture docs, root README, and S4 acceptance criteria; automated offline doc completeness check proposed |
| EOF whitespace | `plans/MUTATIONS.md` missing trailing newline | Trailing newline added |

### Files touched

- `docs/openapi.yaml` — revised public API contract (v1.0.0)
- `docs/adr/0004-search.md` — keyword search and description-search restriction amendments
- `docs/adr/0006-frontend-api-contract.md` — visibility predicate, pagination, salary, security amendments
- `plans/jobindex-blueprint.md` — §4 S4 exit criteria amended (folder README)
- `docs/README.md` — folder documentation rule added
- `README.md` — folder documentation rule added
- `plans/README.md` — new (folder documentation)
- `docs/adr/README.md` — new (folder documentation)
- `api/README.md` — new (folder documentation)
- `plans/MUTATIONS.md` — this entry

### Stop point

Full OpenAPI specification validation is required before any handler or frontend
implementation. `openapi-spec-validator` is not installed offline; validation is
limited to PyYAML structural parsing plus manual ref/consistency checks. Full schema
validation is deferred to contract review.
