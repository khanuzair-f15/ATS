# Track F Phase 2 — prompt review (JI-PROMPT-2026-12-08-06 proposed)

**Date:** 2026-12-08 · **Reviewer:** Track F (Deployment Readiness,
Security & Activation Preparation) · **Brief:** Uzair, 2026-12-08
01:51 IST — consolidate independently implementable Track F
security/publication repairs into one coordinated initiative;
preparation/read-only only until the final prompt is approved.
**Skills invoked:** @ponytail, @karpathy-guidelines, @supabase,
@supabase_postgres_best_practices — all available, read and
followed. **Parallel verification:** 4 subagent workstreams
(V1–V4), evidence under
`~/workspace/jobindex-q22/integration/evidence/track-f-phase2-review-2026-12-08/`.

JI-PROMPT-2026-12-08-04 is accepted as completed within its
preparation scope. Track F, production security, publication
readiness and deployment readiness are **not** completed. This
review does not repeat the -04 audit; it verifies its findings
against the current baseline and scopes the repairs.

## 1. Verified baseline and prompt registry

- **Local baseline:** `4032085d77e4a8b869b514025eaa901650c515d0`
  (Track A §37 closure, docs-only over `42d1d16…`; working tree
  clean). `git diff --stat 42d1d16..4032085` = exactly 2
  documentation files — **no code changed since the -04 audit
  baseline**, so all SEC file:line evidence carries forward and
  was re-verified at HEAD (V1).
- **Remote CI baseline / Gate 0 pin:**
  `e17b5633cc5d720f7e91a4737274c40c62271520` (S1 47900828363,
  both legs green). Hosted: revision 0021, extraction off, zero
  publication approvals, Preview SSO-protected.
- **Registry (verified):** -01 Track B, -02 Track E, -03 Track D
  (review only), -04 Track F (complete), -05 Track C.
  **JI-PROMPT-2026-12-08-06 reserved** for this Phase 2 prompt
  (no sibling claim found; reservation recorded in the
  cross-track register).

## 2. Disposition of all 35 SEC findings

All 35 conditions **still hold** at `4032085…` (V1, 35/35
re-read; hosted-evidence findings SEC-01/02/07/10 carry forward
on Phase G records, hosted not re-measured). No finding
disappears. Full table with file:line evidence:
`v1-sec-verification/SEC_DISPOSITION.md` (SHA-256 `b16d2617…`).

| Classification | Count | Findings |
|---|---|---|
| Implementation required now | 18 | SEC-03, 04, 06, 08, 13, 14, 19, 21, 22, 25, 26, 27, 28, 29, 30, 31, 32, 33 |
| Verification required now | 4 | SEC-10, 15, 23, 24 |
| Owned by another track | 6 | SEC-11, 18 (B); SEC-12, 16, 17, 20 (D shared requirements) |
| Separate architecture decision | 3 | SEC-05, 09, 35 |
| Requires hosted approval | 3 | SEC-01, 02, 07 |
| Pending final integration | 1 | SEC-34 (Track C) |
| Accepted design limitation | 0 | — |

## 3. F-R01…F-R10 dispositions (V2 audit, SHA-256 `caa69982…`)

- **F-R01 partial** — folder-level supersessions exist, but
  mid-file readers still hit un-superseded verdicts
  (`BASELINE_AND_REGISTRY.md:86,111-112,127-129,192,279`;
  `ACTIVATION_GATES.md:25,197`; `BENCHMARK_PACK.md:17`);
  `gate0_state.json` has no supersession key. **Disposition:**
  WS-F banner errata on the three files + JSON supersession
  sidecar; originals preserved.
- **F-R02 confirmed** — BENCHMARK_PACK §5.1 mandates one bucket
  key for limiter-sensitive cells; §5.3 specifies distinct keys
  on the single-identity client — the exact key-spread condition
  §5.1 invalidates. **Disposition:** WS-F rewrite §5.3 (one key,
  ≤60 admitted + 429-verified remainder), coordinated with
  Track B's limiter disposition.
- **F-R03 confirmed** — cache "pass" is seam-level only:
  production binds the `lru_cache`d empty `default_policy()`, so
  a production revoke is unobservable; "0-request staleness"
  describes the harness. **Disposition:** re-scope to
  pass(seam)/blocked(production) now; verdict earned only by the
  WS-A wired re-run with `no-store` assertions.
- **F-R04 partial** — measured bound: 0-request staleness for
  transactions starting after commit; one in-flight attempt
  bounded by "the request deadline". Undefined: numeric bound,
  multi-instance window, cursor-chain bound. No artifact claims
  instantaneous revocation (that part refuted). **Disposition:**
  WS-A defines the numeric bound (one attempt's lifetime:
  deadline budget + cancel-propagation class, never across
  requests) + multi-worker test.
- **F-R05 confirmed** — only PG16.15 ran. PG17 binaries present;
  needs fresh PG17 cluster + harness parametrization + 48-check
  re-run. **Disposition:** WS-A acceptance on PG16 **and** PG17.
- **F-R06 confirmed** — no pwsh in VM; 8 PS blocks ASCII-clean,
  parse not measured (pack states this honestly).
  **Disposition:** WS-F installs pwsh-7 for syntax parse (≠ 5.1
  semantics, labelled) + operator PS 5.1 parse as pack S0
  preflight step.
- **F-R07 confirmed** — Route A merge triggers build and S1
  concurrently with no S1-at-merge-SHA gate; P-8 branch
  protection not in force; P-10 "SHA == RC" unsatisfiable for a
  merge commit. **Disposition:** decision D8 (below); promotion
  procedure rewritten in WS-F.
- **F-R08 confirmed** — Stage 0 not measured; no harness code
  exists. **Disposition:** WS-F builds the harness
  (seeder/identity-check/validators/shard-writer/verdict
  assembler) and runs Stage 0 on PG16+PG17 with
  deliberate-failure shards before any hosted benchmark request.
- **F-R09 partial** — schema downgrade cycle + restore rollback
  proven (SQL-level); zero app×schema cells tested.
  **Disposition:** WS-F/WS-C 2×2 matrix {app 0021, app 0024} ×
  {schema 0021, schema 0024}; mismatched cells must fail closed.
- **F-R10 confirmed** — severities are SSO-scoped. At public
  launch SEC-05/02/07/30/28/09 rise to high, SEC-24/33 to
  medium, SEC-19 to low. **Disposition:** WS-F re-rate addendum
  at the public-exposure gate; the risers become public-launch
  blockers (decision D10).

## 4. Mandatory implementation tasks (by workstream)

**WS-A Publication architecture (SEC-26…33, F-KS-01…07):**
effective-policy view (owner-rights, `DISTINCT ON` over
`publication_approval_record`, `GRANT SELECT` to `search_reader`
on the view only — base-table 42501 revokes untouched,
F-KS-07 preserved; view exposes derived source keys/platform
pairs only, never approver identity or notes); per-request load
inside the existing REPEATABLE READ search transaction (`_op`)
so policy and job data share one snapshot and disconnect-retry
re-resolves; URL-policy resolution from the authoritative
registry via the existing `resolve_approved_sources` adapter;
synthetic-source permanent exclusion at CHECK constraint +
policy construction (view and Python fold) + write path (not at
extraction enqueue); `record_seq` identity + latest-per-source
index for deterministic ordering (parity test: only
same-timestamp ties change); pending-source semantics per D2;
extraction/publication separation pinned by tests + runbook
rule "kill-switch = revoke record"; `Cache-Control: no-store`
via one helper in four routes + error responses; fail-closed on
policy-load error (503), missing config, DB unavailable, invalid
policy; numeric in-flight revocation bound + multi-worker test;
no-overrides acceptance suite on PG16+PG17 (positive/negative
controls, revoke→new request, detail revocation, cursor
continuation, mixed-source clusters, cache/headers, concurrent
extraction+revocation, synthetic exclusion, backdated/duplicate
approvals, policy DB failure, role isolation, republication
prevention); query counts + EXPLAIN (ANALYZE, BUFFERS) on
changed paths; measured policy-load latency/connection cost.

**WS-B Credential & API hardening (SEC-03, 04, 08, 19, 22, 23,
25; SEC-05 per D5):** SEC-08 replacement per D4 with disposable
sentinel verification (unauthorized roles cannot retrieve,
scheduler can, missing fails closed, no secret in logs/errors/
evidence, no new SECURITY DEFINER escalation) + operator
rotation/GUC-removal procedure (hosted execution not
authorized); hosted DSN startup assertion (`ssl=verify-full` +
CA resolvable) with wrong-CA negative test, local-dev
compatibility preserved without weakening hosted config;
constant-time CRON compare; bounded request-body processing on
authenticated POSTs; fixed public error contracts (`/readyz`
class-name removal); SEC-23 reachability verification (prove
dead or fix encoding); SEC-10 re-verification checklist at
promotion.

**WS-C Database security (SEC-06, 07, 21; U-15 matrix):** one
hardening migration codifying G4/G5b posture (table + default
privileges, function EXECUTE revokes incl.
`dispatch_serverless_tasks`, `security_invoker` on
`job_closure_candidates`, operational RPC exposure closed);
positive controls + exact 42501 negatives (missing relation/
function never counts as enforcement); restore/rebuild
consistency proof on disposable PG16+PG17; U-15 minimal
operational-role decision pack (complete worker/readiness/
policy-loading permission matrix) prepared separately for
Uzair's decision. SEC-07 hosted EXECUTE inventory prepared as
operator read pack (hosted execution needs its approval).

**WS-D Dependency & supply chain (SEC-13, 14, 15):** lockfile
per D7 with hash verification; build-system constraints;
CI/Vercel install parity; Actions full-SHA pinning (7 sites) +
least-privilege `permissions:` blocks via **one Track
A-coordinated operator patch**; dependency vulnerability
scanning step; SEC-15 re-audit of the locked set. Lockfile/
pyproject/vercel.json land as ordinary commits before/with the
operator patch. Current audit is not claimed to cover future
resolutions.

**WS-E Source permission (QF-01 priority):** P2 documentary
review for figma + boulevard (5 document sets; per-dimension
records: collection/derivation/retention/publication/
retention-after-withdrawal/attribution/robots/request limits;
verbatim citations per M23 cell — silence on derivation/
retention does not flip cells); clarification/permission-request
briefs where terms are ambiguous (both stay
`restricted_no_retain` until evidence flips cells); exact P4
dry-run execution request prepared (G-16 real UA prerequisite, 2
board GETs + ≤20 reachability probes at ≤0.5 rps,
persist-nothing, no derivation, ≥95% completeness) — execution
needs its own approval; Track C notified via register only when
evidence legitimately changes a cell. Fixture-based Track C work
stays independent.

**WS-F Verification & deployment-pack corrections (F-R01…10):**
banner errata + JSON sidecar; BENCHMARK_PACK §5.3 rewrite;
promotion procedure reconciling tested commit / merge commit /
deployment identity / hosted migration revision per D8 (no
unverified merge SHA builds or promotes); benchmark harness
build + Stage 0 rehearsal PG16+PG17; app×schema 2×2 rollback
matrix; PS parse route (pwsh-7 syntax + operator 5.1 S0 step);
severity re-rate addendum per D10; hosted-class cost/limits
verification (Supabase plan tier, compute, pausing — dashboard
read pack for Uzair) before any benchmark authorization request;
W4-COLD preserved as historical fail; no verdict transfer
between compute tiers.

## 5. Optional recommendations

- Consolidate the two F migrations into one if landing order
  puts them adjacent (fewer lineage steps; slightly larger blast
  radius per migration). Default: keep separate (publication vs
  hardening review cleanly apart).
- SEC-17 private-IP/DNS-rebinding guard as defense-in-depth in
  the shared connector transport (Track D-owned; F recommends
  adopting with SEC-12/16/20 shared requirements rather than
  accepting the limitation).
- Startup assertion also covering `PGSSLROOTCERT` file
  fingerprint vs the bundled CA (extends SEC-03).
- `SADeprecationWarning` + `context.py:678` deprecation fixes
  (Track A closure warnings) — small, prevents future breakage;
  include only if Uzair wants them in scope.

## 6. Architecture decisions requiring approval

- **D1 Policy-loading mechanism:** (d) effective-policy view
  (recommended: zero extra connections, one snapshot, derived-
  keys-only surface, fail-closed by construction) vs (c)
  SECURITY DEFINER function (SQL-encapsulated denylist) vs (b)
  dedicated policy_reader role (heaviest) vs (a) operational
  session (rejected: owner role in public path + consistency
  gap).
- **D2 Pending-source semantics:** record-authoritative, delete
  dead `PENDING_PUBLICATION_SOURCES` pretense (recommended) vs
  enforce pending set as pre-approval gate (needs its own
  source of truth).
- **D3 Ordering primary:** keep `decided_at` primary +
  `record_seq` tie-break (recommended; preserves WS-D evidence
  semantics) vs insertion-order primary.
- **D4 SEC-08 storage:** restricted table (role-scoped, local-
  verifiable end-to-end, migration) vs Supabase Vault (managed,
  but hosted extension enablement + hosted verification steps).
  Either way: GUC removal + rotation operator procedure;
  hosted rotation not in Phase 2.
- **D5 SEC-05 OpenAPI exposure:** disable docs in production
  (recommended at public launch; harmless under SSO today) vs
  keep behind SSO vs keep public with recorded acceptance.
- **D6 U-15 operational role:** minimal role split (worker/
  readiness/policy roles per WS-C matrix) vs recorded acceptance
  of owner-credential posture. WS-C prepares; Uzair decides;
  implementation of the split, if chosen, is a follow-on scope
  decision (may ride Phase 2 if approved now).
- **D7 Lockfile:** uv (`uv.lock`, `uv sync --locked`;
  recommended, conditional on Vercel uv support verified at
  gate) vs pip-tools hash-pinned requirements (zero-risk
  fallback). Poetry rejected.
- **D8 Merge-SHA promotion route:** fast-forward merge (no
  merge commit; RC SHA deploys) vs S1-gated build at merge SHA
  vs direct RC deploy with merge for history only; P-8 branch
  protection enabled before merge in all routes.
- **D9 Migration count:** two F migrations (publication,
  hardening) vs one consolidated. Numbers via central registry
  in landing order after Track E 0025; local development uses
  provisional next-free numbers with renumbering re-verification
  (WS-B extension protocol).
- **D10 Public-exposure severity gate:** adopt F-R10 re-ratings
  as public-launch blockers (recommended) vs advisory only.

## 7. Parallel workstream & file-ownership matrix

| WS | Owns (exclusive) | Shared-file coordination |
|---|---|---|
| A | `src/` publication modules, `api/search_routes.py` policy wiring, publication migration, publication tests | checkpoint/register via coordinator |
| B | `api/monitoring.py`, `api/app.py` error/DSN surfaces, `supabase/cron.sql` replacement + operator pack, settings | SEC-08 migration (if D4=table) via registry |
| C | hardening migration, privilege test suite, U-15 pack | migration registry; hosted packs via WS-B pack format |
| D | `pyproject.toml`, lockfile, `vercel.json`, audit step | workflows: operator patch coordinated with Track A |
| E | P2 evidence packs, clarification briefs, P4 request | M23 cells via register → Track C |
| F | benchmark harness, pack errata, promotion procedure, rollback matrix | BENCHMARK_PACK §5.3 with Track B |

Branch: `track-f/phase2-06` from `4032085…`, local commits only;
push/preservation under separate approval. S1 guard count
re-measured at each test-adding workstream; guard changes ride
the Track A operator-patch route. Checkpoint §39 draft at
integration (applies under preservation approval).

## 8. Migration requirements & registry coordination

Two migration requirements submitted to the central registry:
**(M-F1)** publication: `record_seq` identity + latest-per-source
index + effective-policy view/grant + synthetic-tenant CHECK.
**(M-F2)** hardening: G4/G5b codification + function EXECUTE
revokes + `security_invoker` view. **0025 remains Track E's.**
Landing order per register (E 0025 first, then C renumbering;
F migrations allocate at landing). No historical migration
altered; no hosted permission changed. Each migration: explicit-
revision lineage verification, definition parity, privilege
re-proof (42501 matrix), downgrade/re-upgrade cycle on
disposable PG16+PG17.

## 9. Regression acceptance criteria

- Full suite green on disposable PG16 **and** PG17; Ruff +
  Mypy clean; migration parity (definition-level) for M-F1/M-F2;
  dependency audit clean on the locked set.
- Publication acceptance: actual wiring, **no policy dependency
  overrides, no manual URL-policy registry population**;
  approved positive controls; unapproved negatives; revoke→new
  request; detail revocation; cursor continuation; mixed-source
  clusters; cache + `no-store` headers; concurrent extraction +
  revocation; synthetic exclusion (incl. erroneous approval
  record); backdated + duplicate approvals; policy DB failure →
  503 fail-closed; search-role isolation (42501 on base records,
  view-only access); accidental-republication prevention;
  retry re-resolution case; multi-worker revocation bound test.
  Every F-KS finding explicitly reconciled to its new verdict.
- Query counts + EXPLAIN (ANALYZE, BUFFERS) for changed paths;
  policy-load latency/connection cost measured; no performance
  budget regression without named review.
- SEC-08 sentinel suite (retrieval matrix, fail-closed missing
  secret, log/error leak scan).
- Privilege suite: positive controls + exact 42501 negatives,
  restore/rebuild consistency.
- Benchmark Stage 0 rehearsal pass PG16+PG17 with
  deliberate-failure shards; app×schema 2×2 fail-closed.
- Resume-matching checks remain pending (SEC-34) until Track C
  interfaces exist — recorded, not passed.

## 10. Cross-track dependencies & ownership

Track A: CI baseline acceptance, operator workflow patch, S1
guard changes, preservation coordination. Track B: SEC-11,
SEC-18 value coordination, F-R02 limiter conditions, G-B gates.
Track C: resume implementation + privacy contracts; F consumes
V6 spec at Gate 1 freeze, re-acknowledges M23 cells on WS-E
evidence, integrated privacy verification at final integration.
Track D: SEC-12/16/17/20 as shared connector acceptance
requirements (response-byte + decompression limits, parser-depth
bounds, authenticated-redirect policy, logging redaction) —
common infrastructure, not 67 workarounds. Track E: 0025 +
size signal (F consumes, no duplicate ops table); migration
landing order. Register rows DEP-F-01…04, DEP-C-17/22/29 updated
at integration.

## 11. Accept/reject consequences (significant decisions)

- **D1 view (accept):** smallest privilege surface, zero extra
  connections, snapshot-consistent policy; denylist logic split
  between CHECK + view + Python fold (three binding points to
  keep in parity — tests mandated). **Reject → definer
  function:** single SQL home for logic, but SECURITY DEFINER
  surface needs its own hardening proof. **Reject → policy
  role:** cleanest role separation, heaviest ops (new DSN/
  engine/rotation), cross-transaction gap remains.
- **D4 restricted table (accept):** fully local-verifiable now;
  F owns rotation mechanics. **Vault:** managed storage, but
  hosted enablement + verification steps delay closure and add
  a hosted dependency decision. Rejecting both leaves SEC-08 —
  a mandatory activation blocker — open; activation stays
  blocked.
- **D8 fast-forward (accept):** deployed SHA == CI-accepted RC
  SHA by construction; requires branch discipline. **S1-gated
  merge build:** allows merge commits, costs one S1 cycle per
  promotion. Rejecting all three keeps F-R07 open: an unverified
  merge SHA could deploy — promotion stays blocked.
- **D7 uv (accept):** modern locking + hashes; Vercel support
  must verify at gate or fall back. **pip-tools:** universal
  compatibility, slower resolution, manual hash refresh.
- **D6 U-15 split (accept):** removes owner credential from
  operational env (SEC-09 closes; SEC-09 is a public-launch
  riser under F-R10). **Recorded acceptance:** SEC-09 stays
  open as an accepted limitation; public launch carries it.
- **Rejecting the Phase 2 prompt entirely:** SEC-26/27 wiring,
  SEC-08, and the kill-switch production proof remain open;
  G-D/G-F stay blocked; Track C Gate 3 scope stays empty
  (QF-01 unresolved); hosted schema/promotion decisions proceed
  without their security prerequisites.

## 12. Final proposed prompt — JI-PROMPT-2026-12-08-06

> **JI-PROMPT-2026-12-08-06 — Track F Phase 2: consolidated
> security, publication and deployment-readiness repairs.**
> Baseline: local `4032085…` (branch `track-f/phase2-06`);
> remote CI baseline `e17b5633…`; hosted 0021 untouched.
> Mandatory skills: @ponytail, @karpathy-guidelines, @supabase,
> @supabase_postgres_best_practices (report unavailability
> honestly). Parallel subagent execution with separate file
> ownership per §7 of the review; shared files coordinated via
> the cross-track register; permanent IDs (SEC-01…35,
> F-KS-01…07, F-R01…10) preserved; README in every affected
> folder/subfolder/parent.
>
> Scope: WS-A publication wiring (SEC-26…33) with decisions
> D1–D3 as approved; WS-B credential/API hardening (SEC-03, 04,
> 08, 19, 22, 23, 25; SEC-05 per D5; SEC-08 mandatory activation
> blocker, sentinel-verified); WS-C database security (SEC-06,
> 07, 21 + U-15 pack per D6); WS-D supply chain (SEC-13, 14, 15;
> D7; one Track A-coordinated operator workflow patch); WS-E
> QF-01 P2 documentary review + P4 request preparation (no live
> execution); WS-F F-R01…10 corrections (errata, §5.3 rewrite,
> promotion procedure per D8, benchmark harness + Stage 0,
> app×schema matrix, PS parse route, severity addendum per D10,
> hosted-class cost verification pack).
>
> Migrations M-F1/M-F2 via central registry in landing order
> (0025 is Track E's; provisional numbers locally, renumbering
> re-verification mandatory). Acceptance per §9 of the review:
> PG16+PG17 full regression, no-overrides publication suite,
> measured policy-load cost, 42501 privilege matrix, sentinel
> suite, Stage 0 rehearsal, 2×2 rollback matrix. Local commits
> only on `track-f/phase2-06`; S1 guard re-measured per
> test-adding change (operator route for workflow edits).
>
> Not authorized: hosted backups/migrations/mutations, SSL
> Enforcement changes, real credential changes or rotation
> execution, hosted benchmarks, pushes, deployments, frontend,
> publication approvals, live extraction (incl. P4 execution),
> token acquisition, production promotion. Each hosted step
> requires its own subsequent named approval. Vercel + Supabase
> exclusive; 400 MiB budget binding; NullPool/pre-ping/read-
> retries defaults frozen; SQL-side filtering/pagination
> preserved; W4-COLD historical fail preserved.

**Approval requested:** approve JI-PROMPT-2026-12-08-06 with
decisions D1–D10 (defaults recommended in §6), or amend named
decisions. On approval, execution begins immediately in parallel
workstreams; progress updates informational; one consolidated
final report at the review gate.

**Outcome (2026-12-08 02:03 IST):** Uzair approved
JI-PROMPT-2026-12-08-06 with D1–D10 as recommended (D4 extended
to HMAC scheduler authentication; D6 implemented locally in
Phase 2; D8 fast-forward preferred subject to protection
compatibility; D10 stricter public-exposure gates) and mandatory
amendments M1–M9 (view security + non-login owner; historical
migration integrity with fail-closed ambiguity handling; SEC-08
extended with new finding SEC-36 pg_net header exposure + HMAC
signed requests; central migration coordination; operational-
role implementation; benchmark population separation; uv.lock
reproducibility; exact-SHA promotion safety; per-launch-scope
security verdicts). Execution began immediately: branch
`track-f/phase2-06` from `4032085…`, six parallel workstreams
in isolated worktrees, local commits authorized, no push.
Evidence: `integration/evidence/track-f-phase2-2026-12-08/`.
