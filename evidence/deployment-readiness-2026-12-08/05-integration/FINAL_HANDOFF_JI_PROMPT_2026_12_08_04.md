# Final handoff — JI-PROMPT-2026-12-08-04 (Track F)

**Prompt:** Deployment readiness, security & activation preparation
(preparation only). Approved by Uzair 2026-12-08 01:13 IST with 10
mandatory amendments. Executed in 5 parallel workstreams +
integration. **No hosted mutation, hosted backup execution, hosted
migration, SSL change, credential creation, publication approval,
extraction activation, hosted benchmark execution, commit, push,
deployment, production promotion or frontend implementation was
performed.** Every hosted step below needs its own named approval.

Status words: pass / fail / partial / estimated / not measured /
blocked. Baselines: preparation `42d1d16…`; Gate 0 pin
`e17b5633…` **pass** (S1 47900828363 both legs green); final
integrated release candidate — does not exist yet, readiness
revalidates against it (`REVALIDATION_CHECKLIST.md`); deployed
0021 / Preview `becb9657…`.

## 1. Gate-by-gate readiness

| Gate | Status | Evidence |
|---|---|---|
| G-A Baseline pin | **pass** | `00-baseline-and-registry/` + supersession note; S1 47900828363 PG16/17 green, 247×2/leg |
| G-B1 Limiter (PERF-06) | **blocked** | Track B disposition pending; SEC-11 (high, B-owned) |
| G-B2 Persistence deadline | **blocked** | Track B cost model + large-board measurement pending (≈29s@5K estimated) |
| G-B3 Enrichment convergence | **blocked** | Track B M26 state model + convergence proof pending |
| G-C Storage (Track E) | **blocked** | U-10a–e approved; S-1 accounting/monitoring/emergency-stop implementation waits Track E phases; F consumes 0025 size signal (R-4) |
| G-D Publication readiness | **blocked** | Kill-switch: caches + concurrent extraction **pass**; search/detail/cursors/republication **partial** (production wiring blocked SEC-26/27); figma/boulevard P2/P4 outstanding; U-03 per-source decisions outstanding |
| G-E Hosted schema | **blocked** (pack ready) | WS-B pack simulated **pass** (422 checks, 15/15 stages); hosted execution not measured — needs backup-execution + migration approvals |
| G-F Security | **partial** | 35 findings (0 critical, 1 high B-owned, 16 medium, 15 low, 3 info); TLS leg1 pass / leg2 **fail** (B3 plaintext) / leg3 pass; SEC-08 cron-secret GUC readable by reader roles (**fail**, fix before activation); SEC-28 synthetic source publishable (**fail**) |
| G-G Activation + soak | **blocked** | G-B…G-F + U-04; sequence specified in `04-activation-promotion/ACTIVATION_GATES.md` |

## 2. What was produced (evidence index)

- `00-baseline-and-registry/` — Gate 0 read-back (12 pass / 4 not
  measured / 1 blocked / 1 partial at 19:51Z) + supersession to
  PASS; -04 registry uniqueness **pass**; renumbering preserved.
- `01-hosted-schema-pack/` — run-bound S0–S5 operator pack +
  verification contract (31 queries, 13× 42501 negatives) +
  disposable simulation (run `20261207200402-ce5dffa7`, 422
  checks pass, deliberate failures stopped correctly) +
  post-0024 extension + Track E addendum (0025
  reserved-by-decision; quota accounting not measured, route
  named).
- `02-security/` — permanent register SEC-2026-12-08-01…35
  (pass 2 / fail 4 / partial 22 / not measured 5 / blocked 2),
  TLS three-leg matrix, credential inventory + U-15 hardening
  design, B4 probe design, pip-audit (project deps clean; 12
  advisories in pip 24.0 build-time only).
- `03-publication-readiness/` — kill-switch verification (48
  checks, PG16.15 @0024; F-KS-01…07), per-source evidence
  (figma/boulevard blocked P2/P4), robots + Comeet briefs.
- `04-activation-promotion/` — benchmark pack (W1–W17, W4-COLD
  fail carried, M-W1…M-W5 matching interface), activation gates
  G-A…G-G, promotion decision sheet (10 decisions decidable now).
- `05-integration/` — this handoff, M23 acknowledgement (0
  classes permitted; framework adopted), checkpoint §38 draft,
  register updates, revalidation checklist.

## 3. Decisions for Uzair, in dependency order

Each is its own named approval; none is authorized by -04.

1. **Publication wiring fix prompt** (SEC-26/27 + F-KS-03/04/05):
   wire record-loaded policy into routes, populate search-path
   URL policies, synthetic-source denylist, PENDING enforcement,
   revoke-not-disable runbook rule. Blocks: kill-switch rows 1–3
   re-run, all positive-path claims. (New prompt; Track F
   preparation scope, code change under its own approval.)
2. **SEC-08 cron-secret GUC fix** (secret readable by
   `search_reader`/`search_limiter` via `supabase/cron.sql`) —
   fix before any activation; may ride decision 1's prompt if
   scoped there explicitly.
3. **Hosted backup execution** (WS-B pack S1+S2: fresh 0021
   backup + PG17 restore drill). Unblocks G-E.
4. **Hosted migrations 0022–0024** (pack S3+S4, after 3).
5. **SSL Enforcement (U-08)**: enable pre-promotion with
   per-leg verification, or signed acceptance of SEC-01.
6. **Per-source publication approvals (U-03)** for figma/
   boulevard after P2 ToS/robots + P4 dry-run evidence; robots
   policy (SmartRecruiters API host, Zoho/UltiPro/Paycom) and
   Comeet token decisions per WS-D briefs.
7. **Hosted benchmark execution (U-06)**: option (a)
   pre-promotion fail-with-cause block (recommended) vs (b)
   SSO-gated promotion with NOT MEASURED recorded.
8. **Promotion bundle (U-07)**: P-1…P-12 from the decision sheet
   (Route A, guard restore-after, CRON Option 2, SSO-gated
   first, branch protection, S4 route decidable now; Pro/PITR
   gated on plan-tier dashboard check — not measured).
9. **Extraction activation (U-04)**: only after G-B (Track B),
   G-C (Track E), G-D, G-E, G-F pass on release-candidate
   evidence.

## 4. Cross-track state

- Track B (-01): limiter/persistence/enrichment gates own G-B;
  SEC-11 cross-referenced, not duplicated.
- Track C (-05): M23 acknowledgement recorded (0 permitted);
  matching workloads interface defined (DEP-F-02); QF-12 joint
  freeze at Gate 1; kill-switch skill re-proof at activation
  (QF-11b).
- Track D (-03): review only, unapproved; per-wave coverage
  migrations reserve numbers at wave start (DEP-D-04).
- Track E (-02): 0025 reserved-by-decision; F consumes its size
  signal; quota accounting measurement named in the addendum.
- Track A: Gate 0 closed; checkpoint §37 is Track A closure,
  Track F draft is §38.

## 5. Not measured / blocked (explicit)

Hosted S0–S5 execution; PG17 restore drill; hosted RTO; hosted
benchmark (all cells); W4-COLD closure; B4 exhaustion probe;
function EXECUTE inventory (hosted); resume-matching privacy +
exposure (Track C integration); Supabase plan tier/pausing;
hosted quota accounting incl. WAL/backups; PowerShell parse of
pack snippets (ASCII-checked only); Ignored Build Step field
value (no connector route — behavioral zero-deployment held);
direct new-vs-local full traversal (MCP 429, equality derived).

## 6. Skipped / not checked (ponytail)

No new tooling where G2/WS5/Phase H artifacts sufficed; no
dynamic fuzzing or live SSRF probes (static audit only); no
hosted re-measurement (authorization boundary); sibling tracks'
in-flight drafts consumed from their reviews, not re-measured.
Risk: every verdict describes preparation baseline `42d1d16…` /
pin `e17b5633…` — revalidation against the final release
candidate is mandatory before any activation claim, and several
benchmark workloads fail 1–15× on VM evidence, so a hosted pass
must not be presumed.
