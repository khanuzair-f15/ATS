# Track B Gate 5 contracts — version 3

JI-PROMPT-2026-12-08-01, published 2026-12-10 under the overnight
directive (2026-12-10 02:17 IST, §11/§14).

**Supersession.** This version **supersedes** `GATE5_CONTRACTS_V2.md`
(SHA-256 `30b7a8174b2de5573f8a988d4c517b29a83feef18ec61c8b193778cfea1bb922`,
B59 `88c38d7`). V2 is retained in the repository, marked superseded;
consumers must pin **this** version, not V2 (V1 `e2c78dae…` remains
superseded by V2). Deltas over V2:

- **B60 poll-token semantics (§1):** poll caps govern poll
  initiations only (migration `0034_poll_anchor`,
  `rate_domain.last_poll_at`); pagination/detail/enrichment requests
  are never poll-gated. Fixes a defect where the pre-B60 floor
  anchored on `next_slot_at` and deferred every request on
  poll-capped sources by the full poll interval.
- **B61 reconciliation sweep (§4):** bounded, durably checkpointed
  sweep job (migration `0035_reconcile_sweep`) with measured
  pricing and the batch-sizing requirement (500-cluster batches
  exceed the 15 s budget uncontended; size per-company at
  integration). Integration-preparation plan; no hosted sweep
  authorized.
- **B53 partitioned reserve (§2B/§4B, EXPERIMENTAL):** fitted
  `R_part` formula, frontier-closure admission estimate,
  `node_cap` mid-segment revalidation and measured operating
  envelope recorded as a flag-OFF experimental contract.
  **Decided 2026-12-10 (V3.2): approved as preserved experimental
  research only; permanent adoption NOT approved; flag OFF for
  beta.** Consumers size with §2A only.
- **B64 storage lifecycle (§6):** PERF-2026-12-10-06…09 fixes —
  aggregate-growth Phase B token reservation (-07), expired lone
  reservation re-reserve (-08), resident-semantics parity with
  E's S-1 definition (resident excludes staging relations; E
  D-E-37 parity — E must confirm identical semantics in canonical
  `retention.py` at integration) (-09).
- **B65 correctness sweep (§1/§4/§5):** PERF-2026-12-10-01…05
  fixes — dispatched-reservation inflight expiry (-01),
  DB-authoritative dispatch revalidation (-02), post-hold 429
  cooldown recheck (-03), Greenhouse C-4 mass-closure guard
  parity (-04), enrichment aged-tier FIFO (-05).
- **Migration allocation (§8):** chain extended to
  `0035_reconcile_sweep` (0026–0035); E `0025` remains canonical.
- **Unified candidate (§8):** B60+B61+B53+B64+B65 merged into one
  candidate (B67/B68); full chain 0024 → E-seed → 0035 verified
  PG16+PG17 (B63/B67).

**Amendment V3.1 (B74, 2026-12-10) — SUPERSEDED by V3.2 below;
retained for audit.** Surgical amendment, not a
rewrite; V3 body unchanged except this note, the base-state
candidate line, §8 and §9. Deltas: (1) final candidate is B73
`3492041` (B68 + Workstream F repairs B69–B72 + full-regression
evidence B73: 1,854 collected, offline 1,434/1,434, DB 418/420
PG16 + 418/420 PG17 with 4 solo-passed timing dispositions —
`gate5/FULL_REGRESSION.md`); (2) PERF-2026-12-10-10…13 recorded
(F's repairs renumbered from its colliding -01…-04: -10 harness
teardown, -11 staged claim revalidation in `_lock_generation`
(generation → task-queue → dedup advisory → job lock order),
-12 zero-page crash-outcome parity, -13 SUSET `deadlock_timeout`
removal + 40P01 classification in the vendored E module — E
mirrors -13 in canonical `retention.py` at integration);
(3) acceptance matrix updated to 46 rows (30 PASS local /
11 PARTIAL / 2 BLOCKED / 3 NOT MEASURED). Consumers pin V3.1.

**Amendment V3.2 (B78, 2026-12-10).** Surgical amendment recording
Uzair's acceptance decisions of 2026-12-10 16:46 IST (§39.77);
V3/V3.1 body unchanged except the points below. Consumers pin
**V3.2**. Deltas:

- **(1) Retry-After quarantine (§1, B77, PERF-2026-12-10-15):** the
  86,400 s persisted sanity cap is superseded. A shared domain never
  resumes before a valid upstream Retry-After expires; valid values
  beyond 86,400 s persist in full as a fail-closed quarantine
  (`quarantine_reason=retry_after_exceeds_sanity_cap`, migration
  `0036_retry_after_quarantine` provisional; >30 days additionally
  sets `quarantine_review_required`), never silently truncated.
  Malformed/absent/non-finite values take a bounded 1.0 s default
  and never quarantine. Cross-worker + restart + expiry verified
  9/9 PG16+PG17; integrated cross-worker re-verification remains a
  Step 6 requirement (§1C).
- **(2) B53 disposition (§2B/§4B):** formula + node-cap approved as
  preserved experimental research only. Permanent adoption NOT
  approved; `partitioned_dedup` OFF for beta; the approved default
  adaptive reserve (§2A), structural blocking, bounded backoff,
  coverage-limited status and storage reclamation are retained; no
  universal oversized-pool liveness is claimed. Future adoption
  requires: wall-clock-based reserve validation; fail-closed
  handling of unstable or truncated frontier estimates; deadline
  and memory enforcement during expansion, not merely after
  fetching; explicit bounds on component-signature memory;
  exactness and interruption-safety verification; Track E storage
  accounting; integrated and hosted verification. The reached-node
  cost term, quadratic-memory finding, truncated-frontier
  limitations and durable component-cursor design are preserved as
  future development items. No new architecture phase is
  commissioned.
- **(3) Restart-spacing verdict (§1, B76, PERF-2026-12-10-14):**
  the Workstream F 0.10 s vs ≥0.8 s result is a harness
  measurement-basis defect, not a pacing violation — instrumented
  reproduction proved slot gap 1.000 s, persisted bucket state and
  no early dispatch in every run; slot-anchored assertions replace
  the elapsed proxy (strictly stronger). No transport-spacing or
  quota assertion was weakened. Controlled-load integration
  re-verification and hosted spacing re-measurement remain
  required; the full regression suite is NOT declared
  unconditionally green (offline 1,434/1,434; DB 418/420 PG16 +
  418/420 PG17 accepted as substantial local verification; the
  four timing failures are retained for controlled-load
  integration verification).
- **(4) Base state:** B60–B74 preservation landed @ `ae287a7a`
  (53/53 verified); stale-migration deletions landed (`c981a814`,
  `2fbe7437`); remote HEAD `2fbe74374f4b26faf20f02a79f96c0ebac798dea`
  is a runnable chain; main and `final-backend-integration`
  unchanged. Acceptance matrix: 46 rows — 31 PASS local /
  11 PARTIAL / 1 BLOCKED / 3 NOT MEASURED / 0 FAIL
  classifications. Matrix classifications are requirement-row
  verdicts and are distinct from the four actual regression test
  failures above. Candidate: B76 `aba40c6` + B77 `53acebf` merged
  `fc74cc6` + B78 closeout (B75–B78 preservation batch).

This document is the versioned contract set Track D re-verifies
against at Step 6 (gate G3/G4 of the Step 6 packet), Track C
consumes for adaptive segment sizing (DEP-C-32), and Track E
coordinates storage admission against (E-R08/E-R10). The cumulative
acceptance matrix is `ACCEPTANCE_MATRIX.md` (same directory).

**Base state:** Track B milestones B1–B74 remotely verified on
`track-b/gate2-limiter-2026-12-08` (B46–B50 @
`3bb9c3a7dc182c969b608080d7200c1dfe8cac64`; B51–B62 @
`734b22b9579f78e09cb8398e5598e19a2e968fb2`, 32/32; B60–B74 @
`ae287a7a15a7d31e6dc8531d2189e5b7f8f2bfa6`, 53/53; stale-migration
deletions `c981a814` + `2fbe7437` landed; remote HEAD
`2fbe74374f4b26faf20f02a79f96c0ebac798dea`, runnable chain —
V3.2). Candidate: B76 `aba40c6` + B77 `53acebf` merged `fc74cc6`
+ B78 closeout on `ji-2026-12-08-01-gate5` (B73 `3492041` was the
V3.1 final candidate; B74 packaging, B75 post-push verification). Gate 0 pin:
`final-backend-integration` @
`e17b5633cc5d720f7e91a4737274c40c62271520`; `main` @
`58ba693eab9ca00247d7d00be57c3cf749f409ac` (untouched).

**Status vocabulary:** pass / fail / partial / estimated /
not measured / blocked. **Hosted behaviour is NOT measured anywhere
in Track B** — every result below is local disposable PostgreSQL
16/17 unless labelled otherwise. Hosted production state throughout:
revision 0021, 152 jobs, extraction off, zero publication approvals.

**How to read this document.** Each contract (§1–§6) separates five
classes, in this order:

- **(A) Approved and locally verified** — behaviour consumers may
  rely on now, with its local evidence.
- **(B) Feature-flagged experimental** — present in code, default
  OFF, not approved architecture.
- **(C) Integrated verification requirements** — what Step 6 must
  re-prove on the merged candidate before the behaviour is claimed
  integrated.
- **(D) Hosted verification requirements** — what the activation
  phase must re-measure; nothing here may be inferred from local
  results.
- **(E) Unresolved acceptance blockers** — named items that keep the
  contract from final acceptance, with owners.

§7 is the §2.6 merged-context conformance matrix Track D executes
at Step 6. §8 lists cross-contract invariants (lock order, budgets,
fencing). §9 is the versioning rule for this document.

Authoritative running record: `IMPLEMENTATION_CHECKPOINT.md` §39.
Companion handoff: `TRACK_B_HANDOFF.md` (same directory).

---

## 1. Rate-limiter contract (`src/jobindex/cloud/ratelimit.py`, `PgRateLimiter`)

Architecture: Gate 1B Option 1A (approved 2026-12-08 14:50 IST) —
PostgreSQL-backed per-request reservations with atomic multi-domain
admission. **No slot leasing** (fallback only with evidence +
separate selection). Per-source single-task claim exclusion and
atomic stale-reclaim fencing are mandatory and independent of the
limiter.

### 1A. Approved and locally verified

**Domains.** Configurable source / host / platform / shared quota
domains. `DomainConfig` fields keep distinct semantics and are never
conflated: `rate_rps`, `burst`, `max_concurrency`, `daily_quota`,
`min_spacing_s`, `poll_interval_s`, `crawl_delay_s`.
`crawl_delay_s` floors spacing and caps the sustained rate at
1/delay (D7 gap G3; admission-side).

Domain derivation per request (`domain_keys_for` + `_configs_for`):

- `source:{source_id}` — always; carries `_SOURCE_CAPS`.
- `host:{host_of(url)}` — the actual request host; `host_of`
  lowercases, elides default ports, and strips trailing dots so
  `host.` and `host` cannot split into two domains (G4).
- `platform:{platform_key}` — unless the platform is self-hosted:
  `SELF_HOSTED_PLATFORMS` (9 members, R4 amendment below:
  wpjobmanager, ejobsitesoftwarecom, jobkit, exenzo, jobboardhq,
  nodex, artha, jobmount, talenetic) derive **source + host only**
  (G1). Platform caps still apply to the host domain (e.g.
  talenetic's crawl-delay floor).
- **Route-distinct platform domains (R2/R3 amendment).** Route
  classification derives from the request's actual host
  (`route_of`): `ROUTE_API` iff the host is the platform's
  documented authenticated API host (jazzhr →
  `api.resumatorapi.com`; jobvite → `api.jobvite.com`); every other
  host, including unknown ones, is `ROUTE_PUBLIC` (fail-closed).
  API-route requests derive `platform:{key}:api` with the API caps;
  public requests derive `platform:{key}` and can never be admitted
  under an API domain — classification never trusts a caller
  assertion. Source-domain poll caps are public-route semantics; an
  API-route source does not inherit a public feed poll floor.
  Cooldowns are route-distinct the same way (`note_rate_limited`).
- `shared:{key}` — where provisioned. `SHARED_CORE_KEYS` provisions
  by default: applicantpro + isolvedhire →
  `applicantpro-isolvedhire-core`; comeet → `comeet-operator`;
  `source.config["shared_domain_key"]` overrides (G2). Provisioning
  happens in the limiter's domain derivation, so the shared domain
  cannot silently vanish when the config key is unset.
- Undocumented platforms: **0.5 rps, burst 1** initial conservative
  default on platform + host domains (`DEFAULT_RATE_RPS = 0.5`).
  This is an operating default pending U-03 vendor evidence and
  publication approval — **not** permanent policy and **not**
  evidence-based (B7: 0.5 rps has no official evidence on unverified
  routes).

**Encoded caps** (Gate 1B domain table + B7 research; code
`_PLATFORM_CAPS` / `_SOURCE_CAPS`):

| Platform | Encoding | Basis |
|---|---|---|
| csod | rate 0.1, spacing 10 s, crawl_delay 10 | robots Crawl-delay 10 (verified) |
| leverco | rate 1.0, spacing 1 s | documented floor (zero margin — caution) |
| smartrecruiters | rate 10.0, concurrency 8 | documented (per-credential scope; encoding conservative) |
| jazzhr (public) | rate 0.5 default; source poll 86,400 s | feed ≤1/day/account + applytojob board checks; 4.0 must never govern these routes (B7) |
| jazzhr (API route) | `platform:jazzhr:api` rate 4.0 | 240 calls/min keyed API (official, zero headroom, scope unstated); host `api.resumatorapi.com` only |
| trakstar | rate 100/300 s | 100 req / 5 min per egress IP (jsapi applicability unverified); R1: encoding stands, D adds the connector declaration |
| jobiqo, talenetic | crawl_delay floor 10 | boards declaring Crawl-delay 10; per-board robots read at activation may only tighten |
| personio | source poll 900 s | ≤1 poll / 15 min / board |
| hirebridge | source poll 86,400 s | ≤1/day, inferred (U-03) |
| teamtailor | source poll 28,800 s | ≤3 polls/day (D `MAX_POLLS_PER_DAY = 3`) |
| jobvite (public) | rate 0.5 default, no daily quota | public route numeric limit unpublished; per-board crawl-delay may only tighten |
| jobvite (API route) | `platform:jobvite:api` daily_quota 500 | 500 calls/day Job Feed API (paid add-on, key + secret, per-customer); host `api.jobvite.com` only |
| icims | daily_quota 10,000 | conditional vendor cap (D-declared) |
| taleo | daily_quota 25,000 | conditional cap (D-declared) |
| sapsuccessfactors | rate 25/60 rps, burst 1 | 25/min sustained (D `PLATFORM_RATE_CAP_PER_MIN = 25`); burst-1 token bucket never admits >25 in any rolling minute |
| freshteam | rate 10/60 rps, burst 1 | Trial-plan 10/min (plan-dependent; Trial encoded conservatively pending plan evidence); D uses the public HTML route, whose limit is unpublished — the encoding only tightens |

Conditional caps recorded but not encoded (B7): kulaai 1,000/hr
(official conflict unresolved), zohorecruit Free 5,000
credits/day, eightfoldai 20/min customer-API-only, recruitee
2027-02-10 token deadline, polymer throttling confirmed / numeric
unpublished. Track D encodes quota caps in its limiter sections at
Step 6 against this table; encoding a cap never loosens an existing
stricter constraint.

**Admission mathematics (M24).** Token-bucket form per domain i:
`avail_i(t) = min(burst_i, tokens_i + rate_i·(t − updated_at_i))`;
`eligible_i` is the earliest t with `avail_i(t) ≥ 1`, raised to each
floor: strict spacing (`next_slot_at_i + min_spacing_i` and
`last_dispatch_at_i + min_spacing_i`), polling floor
(`last_poll_at_i + poll_interval_i`, poll initiations only — B60), cooldown (`cooldown_until_i`),
daily quota (next UTC midnight when today's quota is exhausted).
The common eligible dispatch time is `T = max_i eligible_i`.

- If T is past the caller's deadline, admission **rejects and
  updates nothing** (`RateLimitRejected` carries the earliest
  eligible time). A deadline rejection consumes no tokens, no
  quota, no fairness credit — domain state is byte-identical.
- Otherwise, in one short transaction under the merged Gate C lock
  order (§8): `tokens_i := avail_i(T) − 1`, `updated_at_i := T`,
  `next_slot_at_i := T`, daily quota consumed, fairness counter
  bumped (C2 folded counter), reservation row inserted with a
  fencing token.
- Transactions are short and never span a network wait. The caller
  sleeps until T holding no connection, then revalidates at dispatch
  time (M16).
- **Poll-token semantics (B60, migration `0034_poll_anchor`).**
  Poll caps govern **poll initiations only**, never pagination,
  detail or enrichment requests. The worker calls
  `mark_poll_initiation()` for fresh runs only (no cursor/seen-id
  checkpoint; continuations and enrichment never mark); the next
  `acquire` is the poll initiation, admitted against the floor
  `rate_domain.last_poll_at + poll_interval_s` and stamps
  `last_poll_at` atomically at admission (poll-capped domains
  only). All other requests ignore the floor; rate/burst/spacing/
  quota/cooldown semantics are unchanged. Poll-start frequency is
  unchanged (≤1 per interval per source). The pre-B60 behaviour —
  floor anchored on `next_slot_at`, re-stamped by every admission,
  so every request on a poll-capped source deferred by the full
  interval and multi-page listings could not complete — is
  superseded; the original failure evidence is retained in
  `gate2b/POLLCAP_SEMANTICS.md` (checkpoint §39.62). Verified:
  pollcap 5/5 + provisioning 12/12 PG16, gate5+walopt+connector
  ratelimit 35/35, enrichment 11/11, PG17 pollcap+gate5 11/11;
  0034 down/up PASS.
- Unlocked pre-checks (C4 poll pre-check, C5 deadline pre-check)
  only decide whether to enter the locked path; they **never
  authorize** admission. C6 provisioning is SELECT-compare and
  preserves concurrent updates. C10: revalidation retry sleep floor
  50 ms.
- Domain coordination uses transaction-scoped advisory locks
  (`lock_domains`, `pg_advisory_xact_lock` on
  `hashtextextended(domain_key)`) acquired in sorted `domain_key`
  order by every domain-mutating path (admission, revalidation,
  finish, cooldown, provisioning) — WAL optimization C1. Advisory
  locks write no WAL.

**Dispatch-time revalidation (M16/M28).** The reservation must still
be live, its fencing token must match, the owning task claim must
still be current, no domain may be in cooldown, strict-spacing
domains must respect spacing from the last *actual* dispatch, and
concurrency caps must have a free slot. A reservation that cannot
dispatch within its grace window `min(50 ms, 0.2 / max_rate)`
expires and the caller re-reserves; the wasted slot only ever slows
the aggregate rate. Admission correctness, observed dispatch pacing
and residual races are reported separately; **no guaranteed maximum
race window is claimed** (M28).

**Pacing and strict spacing.** Pacing state lives in PostgreSQL and
persists across worker/invocation boundaries (M14). Strict
minimum-spacing domains use a dispatch-only send margin derived
from the DB row, `min(0.25, max(0.1, 0.1·spacing))` s, plus
post-send anchoring (`_finish` re-stamps `last_dispatch_at`).
Post-fix local evidence (B6): **0 transport violations** on PG16
(scenarios 1/1b/3/4/5/6/7, min server-received gaps
1.153–10.4084 s) and PG17 (1/3/4/6, min 1.1204–1.2218 s). Trade-off:
strict-domain throughput couples to response time (gaps 1.2–1.6 s
at 1.0 s nominal). Actual HTTP send timestamps are recorded (the
strict-spacing gap is closed by measurement, not by assumption).

**Fairness.** Admission is gated by a waiter queue: a source may
admit only when it heads the queue for every domain it touches.
Queue order is round-robin (fewest admissions on that domain
first), then enqueue time, with aging promotion for waiters older
than `AGING_WINDOW_S = 30 s`. Opportunistic pruning runs under the
same lock discipline; reservation retention 600 s, waiter retention
300 s.

**Cooldowns / Retry-After composition (B14 Decision 3; B77
quarantine policy, V3.2).** `note_rate_limited` persists the
**full** upstream Retry-After on the domain, so no worker sharing
the domain can dispatch early; a shared domain never resumes
before a valid upstream Retry-After expires. The former 86,400 s
sanity cap (`MAX_COOLDOWN_S`) no longer truncates: valid values
beyond 86,400 s persist in full as a fail-closed quarantine
(`quarantine_reason=retry_after_exceeds_sanity_cap`, migration
`0036_retry_after_quarantine` provisional), with duration equal to
the upstream value and release exactly at `cooldown_until`; values
beyond 30 days additionally set `quarantine_review_required`
(fail-closed, operator-visible via `domain_status`). Quarantine
fields follow the GREATEST-winning expiry, so a later shorter
cooldown never shortens a quarantine; `prune()` clears bookkeeping
only after expiry. Malformed, absent, non-positive or non-finite
values are handled separately and bounded (1.0 s default cooldown,
never quarantine). In-call retry-sleep caps bound one invocation's
sleep only, not domain resume. Cross-worker block, restart
persistence and expiry release are regression-tested on PG16+PG17
(B77, 9/9 both engines). Composition rule: domain cooldown (full
Retry-After) + run-level deferral never admits early; the
composition and the quarantine policy are re-verified at Step 6
(§7). Evidence: `gate2b/RETRY_AFTER_POLICY.md`.

**Claim fencing.** Dispatch revalidation checks the task claim;
failure raises `StaleWorker` → `LostFence`, terminal, never retried
in place. Recorded caveat (Gate C): claim revalidation at dispatch
is an unlocked SELECT (M28) — dispatch is not proof of claim
validity at persist; persist-side fencing is enforced by Track E's
`validate_persist_claim` share-lock before job locks, and by the
staged-generation fencing in §3.

**Redirects and retries (merge behaviours, B8).** The merged
context must compose B admission (per attempt, per hop, against
actual-host domains) around D's send path. Contract behaviours:

- `public_read` 3xx passthrough: the 3xx response is returned
  **charged** (admitted) and **unfollowed**; the redirect target is
  never fetched.
- Per-hop redirect re-admission with re-attribution to the actual
  destination host (each hop is a new admission against the
  destination's host domain).
- Cross-origin redirects strip `Authorization` / `Cookie`.
- 307/308 cross-origin bodies fail closed (refused); 301/302/303
  convert to bodyless GET per A23.
- Every retry consumes a fresh reservation. POST retries: fresh
  reservations, shared cooldowns. POST single-attempt rule stands
  unless `post_read_only=True` is declared and reviewed (Gem/JOIN
  flips reviewed and supported B-side; Taleo flip review pending,
  §1E).

**WAL bounds** (approved framework, Uzair 2026-12-08 18:43 IST; B14
measured on local disposable PG16+PG17). The original 600 B/slot
bound and its replacement rationale are preserved in
`gate2b-wal/REPORT.md` §2.3 (the prototype basis covered domain
updates only and cannot cover the mandated lifecycle).

| Quantity | Approved bound | B14 measured | Verdict |
|---|---|---|---|
| Lifecycle (3-domain, ≤4 workers, ≤5 rps, optimized) | ≤3,200 B | 2,633–3,199 B | pass (local) |
| Lifecycle (current-code framework ceiling) | ≤4,000 B | — | framework |
| Attempt | ≤2,200 B | ≤1,581 B | pass (local) |
| Rejection | ≤100 B | ≤96 B | pass (local) |
| Poll | ≤50 B | 0 B | pass (local) |
| Provisioning | ≤100 B/task | 0 B | pass (local) |
| Readmits @≤5 rps | ≤0.05 | 0.015–0.040 (least-contended) | pass; contended-run failures remain visible (§1E) |
| Aggregate @9,000 tenants | ≤2.5 GB/day | 0.94–1.11 GB/day | pass (**modelled**, not hosted disk) |
| 4-domain lifecycle (≤4w, ≤5 rps) | ≤3,600 B (derived, approved 2026-12-09) | 3,030–3,206 B | pass (local) |
| 10-rps lifecycle @4w | ≤5,200 B conditioned on admission p95 ≤250 ms (derived, approved) | 4,214–4,601 B least-contended; contended to 8,647 B (readmit-dominated) | pass conditioned; contended visible |

Lifecycle WAL is flat 2,623–2,624 B from 549 → 20,081 domains
(cardinality run). Admission p95 locally: 63 ms (1 worker) /
97–104 ms (4 workers) on the contended VM (Gate 2B). Full
attempt/rejection/retry/revalidation/WAL accounting is maintained
in `LimiterStats` (every attempt, not only successful dispatches).

**Storage reservation (DEP-E-S5, accepted 2026-12-08 15:43 IST).**
`rate_domain` measured 0.547 MiB at beta cardinality (1 MiB target
met, beta-only) and 4.57 MiB @10,000 tenants (B14 cardinality run).
Reservation: **9.28 MiB conservative provisional @10,000 tenants**
(range 5.2 estimated – 9.28 measured). Thresholds unchanged (400 MiB
budget, T-S1 320, T-S2 360, tombstone 24/40, U-6 A). Track E
reconciles at integration; limiter storage is never double-counted
against staging storage (§6).

**Fail-closed.** Any database error propagates; callers must not
dispatch. Storage fail-closed defers new postings while
updates/closures persist, and the rate slot is not refunded
(Gate C).

**Local evidence.** Gate 1A: 11/11 correctness PG16+PG17, zero slot
violations. Gate 2: limiter DB 15/15 PG16+PG17. B14: DB 287/287
PG16; limiter/WAL-opt/enrichment 40/40 PG17. B6 spacing: 0
violations PG16+PG17. B16: Retry-After composition passes PG17.
Track E B14 deadlock re-verification: PASS 10/10 PG16+PG17
(counters 0; caveat: E fixture ran 0029-on-0027 vs remote
0029-on-0028, schema diff-proven identical — full-chain
verification at integration, §1C).

### 1B. Feature-flagged experimental

None. Slot leasing is **not implemented** and remains a fallback
requiring evidence and separate selection; it must not be enabled
by configuration.

### 1C. Integrated verification requirements

1. §2.6 merged-context conformance matrix (§7) passes on the
   integrated candidate, including the live-gzip case.
2. Admission-trace assertions per connector family (§7 item 2):
   every send (list/detail/robots/sitemap/POST/redirect hop/retry)
   produces exactly one admission against the expected
   source/host/platform(/shared) keys — route-distinct platform
   keys for jazzhr/jobvite (public sends never under `:api`).
3. Shared-domain proof by contention (ApplicantPro + iSolvedHire
   seeded sources contend on one `shared:` domain), not by config
   inspection.
4. Transport-spacing harness re-run on the integrated candidate;
   strict-spacing claims only at the strength the transport
   evidence supports.
5. Limiter DB suites green on disposable PG16 **and** PG17 on the
   merged context; full `tests/db` per the Step 6 procedure.
6. Full-chain migration verification E 0025 → B 0026→0027→0028→
   0029→0030→0031→0032→0033 (head `0033_lone_reservation_token`;
   provisional numbers; §8) on the integrated lineage,
   up/down/re-up PG16+PG17 — closes the 0029-on-0027 fixture
   caveat.
7. Cross-system deadlock test (merged lock order) re-proven on the
   integrated candidate (B14 local PASS is necessary, not
   sufficient).
8. WAL bounds re-measured on the integrated candidate at realistic
   cardinality/mixes/rates; index removals (0029) re-verified
   against the query inventory + EXPLAIN + parity.
9. Suite re-verification under controlled load (fairness timing
   flake + 3 B16 environment errors are load-timing class; timing
   results recorded with load).

### 1D. Hosted verification requirements

- Admission p95 under the hosted pooler (production defaults
  NullPool, pre-ping ON, read retries 0 — unchanged).
- Transport spacing with hosted network jitter; send-margin sizing
  re-derived if the hosted mark-to-send differential exceeds the
  local measurement.
- WAL per lifecycle/attempt/rejection at hosted rates + hosted
  disk aggregate (the ≤2.5 GB/day figure is modelled).
- `rate_domain` storage + bloat at real tenant cardinality against
  the 9.28 MiB provisional reservation.
- Fairness (round-robin + aging) under hosted concurrency.
- Cooldown composition with real upstream Retry-After values.

### 1E. Unresolved acceptance blockers

- PERF-2026-12-07-06 stays **OPEN** until integrated Step 6
  verification + hosted re-measurement (activation phase).
- Contended-run WAL/readmit exceedances remain visible by design:
  the readmit bound is scoped to ≤5 rps as approved; the 10-rps
  bound is conditioned on admission p95 ≤250 ms. Integrated +
  hosted re-measurement is required before final WAL acceptance.
- U-03 vendor quota clarification (71 platforms drafted) is gated —
  no messages sent; sending needs Uzair approval. The 0.5 rps
  default stands until evidence + publication approval.
- JazzHR route-aware domain split: **encoded** (B57, R2/R3
  dispositions; §1A route-distinct domains). Residual: the 4.0
  API ceiling has zero headroom and unstated scope (U-03
  clarification drafted, gated); D's Trakstar cap declaration
  (R1) is D-owned and pending D-side.
- Taleo POST-path flip: B reviews the limiter surface when D's
  evidence pack arrives (Gem/JOIN pattern).
- SEC-11 limiter security disposition: Gate 2B local acceptance
  supported; hosted activation blockers SEC-08/36 remain F-owned.

---

## 2. Adaptive segment-sizing contract (`src/jobindex/db/staged.py`: `reserve_s`, `choose_segment_size`)

This is the complete sizing contract Track C consumes (DEP-C-32).
**A fixed segment size is not an approved operating mode.** Any
consumer that persists or recomputes over a candidate pool must
size its segments with `choose_segment_size` semantics below (or a
published equivalent), not with a fixed 500-posting approximation.

### 2A. Approved and locally verified

**Reserve formula (approved 2026-12-09, pairs coefficient approved
2026-12-09 14:58 IST):**

```
R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N + 0.001·pairs))
```

Inputs and semantics:

- `N` — candidate-pool cardinality: the same-company cross-source
  pool the segment's dedup/persistence work runs against. **N is
  the pool size, not the board size.** A 10,000-posting board in a
  15,000-job cross-source pool is sized at N=15,000 (verified B20:
  max segment 1.65 s).
- `S` — actual segment size, **maximum 500** (`MAX_SEGMENT`),
  chosen adaptively (below).
- `T` — touched count in the segment window: postings that are
  new, content-changed, reopened, or stale-version (the full
  touched-filter invalidation set, §4). When the touched count is
  unknown, `T = S` conservatively. Implementation detail consumers
  must preserve: the touched term uses `t = min(touched_estimate,
  S)`, so a zero-touched identical-refresh window remains feasible
  slightly beyond the touched bound.
- `pairs` — estimated candidate multiplicity per touched posting,
  `pairs ≈ N / distinct_titles` over pool ∪ staged titles
  (implementation: `duplicate_density = 1 − distinct_titles /
  pool_jobs`, then `pairs_per_touched = N / max(1, N·(1 −
  density))`). `pairs` is an **estimated multiplicity, not a
  guaranteed upper bound** on matching work. Coefficient **0.001**
  (fitted 0.00086, rounded up); **do not lower it without separate
  evidence + approval**. Normal pools (pairs ≈ 1) are unchanged by
  the term.
- The index-construction term `0.00047·N` is charged **per
  invocation** — never amortized across independent invocations
  (corrected provisional reserve, Uzair 2026-12-09). It may be
  omitted only where the path demonstrably avoids index
  construction.
- The `1.25` factor is the approved safety multiplier on the whole
  estimate.

**Admission rule.** A segment is admitted only if all of:

1. `R ≤ 12.0 s` (`RESERVE_CEILING_S`) — the maximum persistence
   reserve within the **15 s** task budget (`TASK_BUDGET_S`).
2. `R` fits the **actual remaining invocation deadline** after
   reserving subsequent-operations time:
   `budget = min(12.0, remaining_s − subsequent_s)`, with
   `SUBSEQUENT_RESERVE_S = 3.0` s provisional (fetch / validation /
   checkpoint / closure / finalization, measured independently —
   B28 local subsequent-operations total 1.0–1.5 s; hosted fetch /
   cold start / multi-worker waits not measured).
3. Estimated segment memory fits the strict **64 MB**
   segment-attributable budget (`SEGMENT_MEMORY_BUDGET_MB = 64.0`):
   pool index ≈ 2.1 KB/job (`N·2.1/1024` MB, B15-measured) plus
   per-posting payload (`avg_payload_kb/1024 + 0.004` MB, default
   `avg_payload_kb = 8.0`).

**`choose_segment_size` algorithm (normative).** Inputs:
`n_pool`, `touched_estimate` (or `None`), `remaining_s`,
`subsequent_s` (default 3.0), `memory_budget_mb` (default 64.0),
`avg_payload_kb` (default 8.0), `duplicate_density` (default 0.0).
It returns the **largest** feasible `S ≤ 500`, or `None` to defer:

1. `budget = min(12.0, remaining_s − subsequent_s)`; if
   `budget ≤ 0`, return `None`.
2. `index_mb = N·2.1/1024`; if `index_mb > memory_budget_mb`,
   return `None`.
3. `mem_cap = (memory_budget_mb − index_mb) / per_posting_mb`;
   `cap = min(500, mem_cap)`.
4. For `s` from `cap` down to 1: `t = touched_estimate` if given
   else `s`; `t = min(t, s)`; if `reserve_s(N, s, t, density) ≤
   budget`, return `s`.
5. No feasible `s` → return `None` (**fail-closed deferral**).

Consumers must reproduce this search order (largest feasible
first) and the `None`-means-defer rule. Sizing by board size, by
fixed 500, or by amortizing the index term across invocations are
contract violations.

**Operating points (local, disposable PG16+PG17; independent
subprocess per segment).**

- N=10,000 normal pools: adaptive S ≈ 230–250 (implementation grid:
  max S = 236 at T=S, density 0); every segment inside reserve.
- N=10,000 duplicate-dense (density 0.995, pairs ≈ 200): S ≈ 18–26;
  duplicates-10,000 max segment 8.12 s (B20) / 7.51 s (B25 refresh
  shape), worst measured/reserve ratio 0.65.
- N=15,000 cross-source pool (board 10,000): max segment 1.65 s —
  sizing used pool, not board.
- Base reserve without the pairs term was invalidated for
  duplicate-dense pools (worst segment 17.23 s > 15 s budget, B20);
  the pairs term is what bounds them. Median measured/reserve on
  normal pools 0.18 (B20/B25).
- B28 full-invocation timing (honest 15 s from process start, load
  ~2.2): max wall **4.11 s** across 1,500/10,000 normal+duplicates,
  zero deferrals; under load 4–13 segments defer fail-closed as
  designed (contention artefact, recorded).
- Memory: strict 64 MB segment-attributable target **met locally**
  after the B33 column-light closure fix — finalize incremental
  33.2 MB (initial-10k), 28.5 MB (duplicates-10k), 24.5/19.1 MB
  @5,000; non-finalizing max 36.4 MB (matched same-process baseline
  67 MB). The pre-fix exceedance (74.5 MB) and its measurement are
  preserved in `ADDENDUM_MEMORY_TIMING.md`; the bound was not
  relaxed.

**DEP-C-32 ceiling disposition (binding for Track C).** A fixed
S=500 whole-pool-shaped invocation exceeds the 12 s ceiling
formula-side at N≥5,000 (R = 13.5–36.2 s, C's VA measurement,
encoding-independent). That operating point is **outside** the
approved contract, not a reserve failure: under adaptive sizing S
shrinks as N grows and every segment stays inside reserve.
Track C's recompute worker sizes segments with this contract
(§39.48, accepted by C). Segment-level re-proof at Step 6/Gate 5
is retained (§2C).

**Liveness bound and oversized-pool blocking (B36).** The index
term alone reaches the ceiling at `1.25×(1 + 0.00047·N) = 12` →
**N ≈ 18,298** (simplified form; the earlier 19,318 figure implied
a 12.6 s ceiling and was an arithmetic error). Implementation-exact
bounds (144-cell grid, `liveness_bound_b36.json`):

| Bound | N |
|---|---|
| Simplified 1.25×(1+0.00047N)=12 | 18,298 |
| Implementation-exact, S=1, T=1, density 0 | 18,252 |
| Implementation-exact, S=1, T=0 (identical refresh) | 18,288 |
| Remaining deadline 14 s (budget 11 s), T=1 | 16,552 |
| Memory structural (index estimate >64 MB) | 31,208 |

Above the applicable bound no segment fits, and the contract
behaviour is explicit structural blocking, never silent starvation:

- Structural classification (`_structural_block_reason`):
  `oversized_pool_memory` if `N·2.1/1024 > 64 MB`; else
  `oversized_pool_reserve` if `reserve_s(N, 1, t, density) > 12`
  with `t = 0` only for a zero-touched window, else `t = 1`.
  Deadline-only infeasibility is transient (`deferred`), never
  blocked.
- A structurally blocked generation records reason, pool size,
  attempts and `next_retry_at` (migration 0031 columns), with
  exponential backoff `min(3600, 300·2^(attempts−1))` s — no
  indefinite high-frequency retries.
- Retries inside the backoff window return `blocked` immediately
  without re-running admission; the first feasible segment clears
  the block.
- Retained staged payloads are accounted on every blocked/deferred
  result and via `generation_status()` (count + payload bytes,
  `coverage_limited: true`, reason, pool size, retry time) — the
  coverage limitation is exposed, not silent.
- Closure protection: blocked generations hold staged rows, so
  complete-generation proof cannot pass; `_finalize_locked`
  carries an explicit `blocked_reason is None` proof term.
  Verified: pool jobs remain open, none closed.
- Supersession releases retained payloads via the B30 cleanup
  (same-transaction deletion; generation rows retained as audit).
- A blocked/deferred live worker counts as progress for
  dormant-expiry purposes (`last_progress_at` refresh, B37) — its
  reservation is held deliberately, not abandoned.

**Convergence accounting (B28, provisional-correctness evidence,
not an efficiency guarantee).** Duplicates-10,000: 580 invocations,
1,487 s total, overhead fraction 0.51 (~1.3 s
startup/connect/limiter/fetch per invocation). Initial-10,000: 56
invocations, 133 s, overhead 0.53. Invocation count is
pairs-coefficient-bound; lowering the coefficient needs separate
approval and is not adopted.

### 2B. Feature-flagged experimental — partitioned reserve (B53)

**Status: fitted candidate, flag OFF — approved 2026-12-10 as
preserved experimental research only; permanent adoption NOT
approved (V3.2).** Consumers size with §2A only. Future adoption
requires: wall-clock-based reserve validation; fail-closed
handling of unstable or truncated frontier estimates; deadline and
memory enforcement during expansion, not merely after fetching;
explicit bounds on component-signature memory; exactness and
interruption-safety verification; Track E storage accounting;
integrated and hosted verification.

B53 replaced B36's round-1 COUNT admission estimate with a
**frontier-closure admission estimate**: signature-level fetch
simulation (stable flag on round-cap truncation), so the initial
estimate prices work introduced by later component expansion.
`dedup_partitioned` is instrumented (fetched, rounds, round trips,
phase times, pairs, signatures, nodes, max component).

**Fitted reserve (CPU basis, 131 segments, NNLS + 3.97× for ≥99%
coverage):**

```
R_part = 1.25 × (0.5 + 0.1651·S + 0.002378·F + 0.1834·T + 0.03387·P_est)
```

S = segment size, F = frontier-closure fetched estimate,
T = touched count, P_est = estimated pairs. CPU coverage 130/131
(sole miss: truncated chain, ratio 2.10); in-envelope 123/123,
worst ratio 0.465. All hard limits retained (12 s ceiling, 15 s
budget, 64 MB, S ≤ 500, 0.85, conflict-freedom); no limit was
increased to fit the measurements.

**Mid-segment revalidation.** `node_cap = int(1.5·F) + 100`
(fetched/estimated max 1.184, stable). If reached nodes or max
component exceed `node_cap`, the segment raises **before** any
union writes, rolls back, and records
`blocked_reason='oversized_component'` — no invalid partial
partition is ever committed.

**Measured operating envelope (local, contended VM):**
F ≤ 3,680 single-seed ceiling; diverse-25k converges (83
invocations); dominant-60k, long-chain-40k and giant-component
pools block explicitly; 50%-multiplicity families and ~2,000-node
components are outside the envelope. A single touched posting
whose closure is a 5,001-node chain blocks at admission (1.08 s
under fitted coefficients; a provisional run paid 553 s wall fetch
first). **Universal liveness is NOT claimed.** 8 wall>reserve
failure rows under contention (all ≤8.31 s, CPU ≤0.39); no 15 s /
64 MB breaches. PG17 spot 5/5 + diverse-25k converged.

**Adoption recommendation (recorded, not adopted):** a
reached-node reserve term (per_node 0.0053) would widen the
envelope ~4×; a durable component-cursor continuation design for
oversized components exists as design only (no durable serialized
index snapshots; separate approval required). Evidence:
`gate3-phased/ADDENDUM_PARTITION_RESERVE.md` (checkpoint §39.54).

### 2C. Integrated verification requirements

1. Segment-level re-proof of this contract on the integrated
   candidate (DEP-C-32): adaptive sizing at 140 / 1,500 / 5,000 /
   10,000 × initial / identical / churn / duplicates / large
   payloads / multi-source pools, PG16+PG17.
2. Reserve integration checks: skewed title distributions,
   oversized duplicate groups, cross-source pools, expensive
   component unions (`pairs` is an estimate, not a bound);
   full-segment re-validation of B29's thin chain/variants margins
   (0.87–0.90 dedup phase alone, contended).
3. B35 conflict-free dedup cost under controlled load: adversarial
   timing tests `test_chain_skew_distinct_titles_giant_component`
   and `test_variant_dense_pool_pairs_adequacy` failed on
   dedup-phase reserve ratios 1.52–1.63 under VM contention
   (reproduced identically on the pre-merge B42 tree — not
   merge-caused; functional assertions pass). Closure requires an
   uncontended integrated run; contended ratios are not acceptance
   evidence.
4. Independent segment-invocation benchmarks on the integrated
   candidate: median/p95/max wall time, memory (matched baseline +
   true incremental), deferrals, convergence (total extraction wall
   time, invocation count, overhead).
5. Liveness/blocking behaviour re-verified integrated: structural
   block records, backoff cadence, retained-payload accounting,
   closure protection, block clearing on first feasible segment.
6. Termination at every boundary (before commit, after commit,
   during checkpoint advancement, during finalization), overlapping
   generations, claim loss, retry storms, concurrent unions —
   on the integrated candidate.

### 2D. Hosted verification requirements

- Reserve coefficients (0.0045, 0.00047, 0.005, 0.0000006,
  0.001·pairs) re-measured hosted; any material change returns for
  approval.
- Full invocation wall time incl. cold start, hosted fetch,
  multi-worker limiter waits (the 3.0 s subsequent-operations
  allowance is provisional and locally measured only).
- Segment memory / total process peak RSS on the hosted runtime
  (maxDuration 30 s; task budget 15 s), incl. native allocations
  and larger cross-source pools; mass-absence finalize memory
  (bulk updates bounded by id lists, not separately measured
  locally).
- SEC-18 timeout derivation: actual remaining deadline with
  rollback/cleanup headroom (local basis: abort by ≈14.65 s of
  15 s → 14.5 s timeout, provisional; rollback measured locally
  write-txn 0.6–1.7 ms, finalize-failure 0.337 s). Hosted rollback
  re-measurement required before final.

### 2E. Unresolved acceptance blockers

- PERF-2026-12-07-07 stays **OPEN** until integrated verification +
  hosted re-measurement, and oversized-pool relief is verified.
- Pools above N ≈ 18,298 (touched bound 18,252) cannot progress
  under the approved reserve — fail-closed by contract, but
  permanent extraction starvation is not accepted as the final
  architecture. Relief path: partitioned dedup (§4B) under the
  approved re-derivation; until it returns an approved formula,
  the blocking behaviour above is the contract.
- Single-touched-posting oversized closure: **confirmed
  possible** (B53: 5,001-node chain from one touched posting).
  Bounded segmentation cannot safely process such a component in
  one invocation; the contract behaviour is explicit
  `oversized_component` blocking (§2B). The durable
  component-cursor continuation design is recorded design-only;
  universal liveness is not claimed. Adoption of `R_part` and any
  continuation architecture remains gated on Uzair's approval.
- B35 dedup-phase timing finding (ratios 1.52–1.63 contended)
  remains open until the controlled-load integrated run (§2C.3).

---

## 3. Persistence contract (`src/jobindex/db/staged.py`, Phase D)

Durable staged persistence: a listing generation is staged durably
page by page, persisted in adaptive segments (§2), and finalized
only with complete-generation proof. Schema: migration
`0030_staged_ingestion` (`ingest_generation`,
`ingest_staged_posting`, RLS + role-guarded revokes), extended by
0031 (blocking columns), 0032 (staging-bound reservation columns),
0033 `0033_lone_reservation_token` (B-owned storage-deferral +
lone-token columns, guarded FK to E's
`storage_admission_reservation`) — all provisional numbers (§8).
No B migration creates E S-1 tables; E `0025` is canonical (B58).

### 3A. Approved and locally verified

**Generation identity and fencing.** Every segment/finalize
transaction locks the generation row (`_lock_generation`,
`SELECT … FOR UPDATE`) and verifies: state ∈ {`staging`,
`persisting`}, `claim_token` match, and the generation is the
source's latest (`generation_no` = max for the source). A
superseded or claim-lost generation can never commit another
segment (`GenerationFenced`); stale generations cannot overwrite
newer observations.

**Atomic segment + checkpoint.** Segment persistence and checkpoint
advancement commit in one transaction. SIGKILL-mid-segment test
(B20): checkpoint == persisted rows == jobs; continuation converges
exactly.

**Idempotent retry / continuation.** Worker termination at any
boundary — before commit, after commit, during checkpoint
advancement, during finalization — resumes safely. Finalization
retries are safe. Staged rows are deleted at finalization.
Page replay adds 0 rows; retry storms keep a single reservation
(§6).

**Complete-generation proof before closure.** Closures are
evaluated only under proof (`_finalize_locked`):

```
proof = pagination_complete
        AND pending staged rows == 0
        AND blocked_reason IS NULL
        AND (total_expected IS NULL
             OR seen_count + rejected_count == total_expected)
```

Partial pages, interrupted extraction, changing upstream
pagination, or a blocked generation never close anything. Without
proof the result state is `incomplete` and no closure evaluation
runs.

**Closure evaluation.** Under proof only: column-light closure
inputs (`_load_closure_inputs`, B33 — job
id/origin_external_id/status/stale_since_at; occurrence
id/external_id/job_id/is_live; same `FOR UPDATE` lock order, job
rows by id then occurrence rows by id), bulk Core UPDATE transitions
at the same visibility points as the pre-B33 ORM path,
`updated_at = now()` preserved, identity-map synced via
`set_committed_value`. The **mass-closure guard (C-4) is
preserved**: only jobs already confirmed absent under the guard's
rules close; deferred closures are counted
(`closures_deferred`), never forced. Closure evidence records
`ABSENT_FROM_FULL_LISTING` with timestamp. Incomplete extraction
closes nothing — this is an invariant, not a tuning parameter.

**Track E seams.**

- Staging hands persistence the complete listing **without
  pre-filtering unknown identities** (Gate C lookup seam).
- Tombstone lookup (`TombstoneLookup`) is consulted at
  finalization for absent identities before closure evaluation;
  tombstoned identities are treated as seen for absence purposes
  (E owns their lifecycle).
- Storage admission (`StorageAdmission`) defers **new** postings
  only under storage fail-closed; updates and closures persist.
  New = no existing job for the segment's external id.
- Enrichment `observe_listing` runs inside the persist transaction
  (§5); closure cancels pending follow-ups.

**Worker routing.** Generic ingestion dispatches `staged=True` with
claim fencing; `defer_finalize` is preserved (worker claim-fenced
finalize owns the run outcome; closure evaluation consumes the
provisional SUCCESS).

**Supersession cleanup (B30).** `create_generation` deletes
superseded generations' staged postings in the same transaction
(generation rows retained as audit). Post-fix: staged rows bounded
at one board across abandonment cycles. The pre-fix unbounded
orphan defect is preserved in the failure register (handoff §5.2).

**Staging storage (physical; logical deletion ≠ physical
reclamation).** Measured B30 (disposable PG16): physical peak
@10,000 staged **6.898 MiB** (heap 5.586 + indexes 1.219 +
generation 64 KiB); logical payload+hash 4.871 MiB (511 B/row);
physical/logical 1.40×; jobs displaced at peak **2,951** (2,451
B/job). Full-run transient ≈10.2 MiB pre-vacuum (≈4,359 jobs);
VACUUM truncates heap to 0 with exact reuse (run-2 heap peak ==
run-1); indexes retain a high-water mark (1.219→2.070 MiB after one
cycle; 5.51 MiB after four). The **27.21 MiB rapid-cycle
measurement stays visible**; no universal 2× bound is claimed.
Periodic REINDEX/VACUUM FULL is a Track E ops item. Concurrent
3×10,000 peak 20.77 MiB (8,887 jobs, linear). Track E consumes the
physical peak into G5 without double-counting against the 9.28 MiB
limiter reservation; the enforced concurrent envelope is §6.

**Local evidence.** Staged 7/7 PG16, 6/6 PG17 (B20); staged 8/8
incl. B30 cleanup regression; combined staged+ingestion+greenhouse
38/38 (B20), 64/64 PG16 (B30). Migration 0030 up/down/re-up PASS
PG16+PG17. B33 memory: §2A.

### 3B. Feature-flagged experimental

None in the persistence path itself. The partitioned candidate
generator (§4B) plugs into segment persistence behind
`partitioned_dedup=False` (default OFF); segments remain the
durable unit either way.

### 3C. Integrated verification requirements

1. Staged suites on the integrated candidate PG16+PG17, incl.
   termination-at-every-boundary, overlapping generations, claim
   loss, retry storms, concurrent unions, closure proof,
   storage-admission deferral (new-postings-only).
2. Greenhouse closure equivalence: dedup invocation is equivalent
   (B19, §4); Greenhouse **closure** semantics verified against the
   generic path at Step 6. No connector ingestion path is declared
   equivalent until verified.
3. Full-chain migration verification (§1C.6) incl. 0030→0033
   continuation after E 0025.
4. Staging transient peaks re-measured integrated against the
   400 MiB budget with E's resident corpus (G5 staging term).
5. E seams verified integrated: tombstone lookup, storage
   fail-closed (updates/closures persist, new postings defer),
   Gate C lookup seam (no pre-filtering of unknown identities).

### 3D. Hosted verification requirements

- Staging transient peaks vs the 400 MiB budget with real data;
  drain window (300 s provisional) and dormant TTL (3600 s) vs
  hosted autovacuum behaviour.
- Finalization memory incl. mass-absence case on the hosted
  runtime.
- Closure guard behaviour on real boards (absence evidence,
  deferred-closure rates).

### 3E. Unresolved acceptance blockers

- PERF-2026-12-07-07 (§2E) — staged persistence is locally
  verified; integrated + hosted verification outstanding.
- Index high-water growth across abandonment cycles (5.51 MiB
  after four cycles locally; 13.203 MiB retained post-vacuum after
  a 100k cycle, B43) — maintenance cadence is an E ops decision at
  integration; no universal physical bound is claimed.
- Blocked-generation reclamation policy: **implemented locally
  (B55, §6)** — sweep supersession at 20 non-progress deferrals or
  3,600 s without progress, audit/boundary report retained.
  Integrated verification outstanding (§6C.3).

---

## 4. Deduplication contract (`src/jobindex/dedup/__init__.py`, `src/jobindex/db/ingestion.py`)

Contract C-3 as amended 2026-12-09 (Uzair Decision 1, reaffirmed
2026-12-09 23:48 Decision 3). `DEDUP_VERSION =
"phase-h-v2-conflict-free"`. Dedup never deletes occurrences;
ingestion assigns `job.cluster_id`, `job.is_canonical`,
`job.merged_into_job_id`.

### 4A. Approved and locally verified

**Duplicate decision (unchanged by the amendment).** A pair is a
duplicate iff: same `company_normalized` (different or unknown
company is never a duplicate), title token-set Jaccard similarity
≥ **0.85** (`is_duplicate_with_tokens`, threshold 0.85), and no
hard-attribute conflict (below). Sub-threshold pairs never link —
threshold semantics must not be changed to satisfy harness
expectations (pairs at 0.75/0.80 correctly stay unclustered;
PERF-03 organic case disposition).

**Hard conflicts (`dedup.hard_conflict`).** Known on both sides and
disagreeing: country, employment type, city (unless both postings
are REMOTE — the remote-location exception: two remote postings
tagged with different hub cities can be one job), remote-vs-onsite.
Unknown attributes never conflict pairwise.

**Component-level conflict-freedom (C-3 amendment).** A cluster
(component) must contain **no pair of members with a known
hard-attribute conflict**. Partition policy
(`dedup.partition_conflict_free`, deterministic):

- Nodes are postings grouped by profile signature (country,
  employment, cities, remote; unknowns last). Postings sharing a
  signature always stay together.
- Edges between signatures are processed Kruskal-style: duplicate
  edges first, then existing-cluster co-membership edges (weaker
  connectivity preserving PERF-03 steal-case unions), each class
  ordered by (smaller endpoint profile signature, larger endpoint
  profile signature, signature indices).
- An edge unions its groups iff the merged group stays pairwise
  conflict-free (decided exactly on merged-profile summaries);
  otherwise it is skipped.
- An unknown-attribute bridge between two mutually conflicting
  sides attaches to exactly one side — the signature-smallest
  conflict-free side — and **never merges the sides**. A bridge
  conflicting with every linked group stays unclustered (its own
  group), never arbitrarily assigned.
- Group membership always respects duplicate-connectivity: a
  posting joins only a group it is duplicate-linked to.

**Determinism.** The partition is a pure function of attributes,
duplicate edges and order keys; ingestion order does not enter.
Verified: 120-permutation bridge partition + canonical determinism
(PG16; PG17 spot 7/7); B29 bridge chain + diamond identical
partition + canonical across all 24 permutations.

**Canonical selection.** Deterministic (`choose_canonical`):
live first, then earliest `first_seen_at`, then description length,
then stable tie-breaks ending in id. Canonical ownership is
recomputed per group after every partition; survivor cluster =
canonical winner's cluster when unclaimed, else lowest-id unclaimed
involved cluster, else new; emptied clusters are deleted. Invalid
canonical moves still abort (0028 deferred triggers re-read current
state).

**Existing-cluster reconciliation.** Whenever dedup touches any
member, the node set is the closure under duplicate edges **and**
cluster co-membership, re-partitioned and re-applied
(`_partition_and_apply` → `_apply_partition`, plan-then-write,
targeted canonical-flag clearing, Gate C lock order, split
reconciliation, empty-cluster deletion). Pre-amendment clusters
containing conflicts split deterministically on first touch.
**Untouched** pre-amendment clusters are not rewritten until
touched; a backfill sweep is an integration decision (§4E) — no
hosted backfill is authorized.

**Convergence guarantee (B54).** From any pre-existing cluster
history — forged pre-amendment clusters (including a forged
canonical-pointer collision), first-match-semantics histories,
partially enriched histories with staged enrichment flips,
concurrent cross-source updates, and 6 touch-order permutations —
touch-driven reconciliation converges to the **identical**
partition + canonicals as the from-scratch
`partition_conflict_free` reference, pairwise conflict-free and
idempotent (7/7 PG16, 7/7 PG17; B35+OP-A regressions 19/19 both
engines). B54 found and fixed a defect: `_apply_partition` could
abort the whole ingest transaction on pre-amendment histories
(plan-phase insert violating `job_cluster.canonical_job_id`
unique; write-phase canonical flag violating
`job_one_canonical_per_cluster`) when a forged cluster's
canonical lands in a later group. Fix: repoint the claimed
survivor to its planned canonical before insert and clear all
locked canonical flags before writes; regression-tested; policy
unchanged. **Reconciliation plan (document only, no hosted
backfill):** measured sweep costs at 10k/50k/100k pools — batched
sweep (500/call) one-off WAL 44.9/258.2/659.9 MB (≈22–33
KB/cluster); naive per-cluster sweep scans 10× rows;
dominant-employer touch 1.66 s/10k rows; wall times are
contended upper bounds (re-measure uncontended at integration).
Recommendation: integration-time one-off sweep with a scheduled
sweep as recurring backstop; touch-driven only is insufficient
(dormant boards never reconcile). Post-sweep partitions verified
equal to the reference at every pool size. Evidence:
`gate3-opa/ADDENDUM_CONVERGENCE.md`.

**Candidate generation (production, V3fix).** Column-light
same-company pool loaded once per call, each title tokenized once,
prefix-filtered inverted index with the exact Jaccard bound (no
candidate caps — caps rejected, recall 0.03–0.07). Partition equals
the brute-force reference exactly on randomized/adversarial boards
(B15). Peak pool+index memory 21.26 MB @10,000 (≈2.1 KB/job);
index build 0.00047·N s. Neighbours are scored once per (company,
tokens, country, employment, city, remote) signature through the
prefix index, keeping duplicate-dense pools linear. Touched-filter
(full invalidation set): new / content-changed / reopened /
stale-version postings plus enrichment-path re-evaluation;
identical refresh touches 0.

**Concurrency.** Per-company advisory lock `dedup:<company>`
(sorted) is taken before the pool snapshot and before
`load_existing` in generic/staged/Greenhouse paths (lock order:
claim/share → advisory → job → cluster; §8). Two B29 defects are
fixed and regression-tested: (1) canonical-flip commit abort when a
concurrently created cluster was invisible to the pre-lock snapshot
— fix: lock members, re-expand co-membership from locked rows
until closed; (2) concurrent cross-source split clusters that
identical refreshes never re-bridge — fix: the per-company advisory
lock. Post-fix: one survivor, no orphans, no deadlock in tested
scenarios. Documented residual: exotic double-bridge via direct
`_assign_dedup` callers holding job locks outside the three persist
paths — PG deadlock detection aborts one transaction, correctness
preserved.

**Greenhouse path (PERF-2026-12-08-04).** `persist_greenhouse_posts`
invokes the shared `_assign_dedup` with generic-equivalent
touched/version-check semantics; regression test proves duplicate
merge + canonical in both directions. Greenhouse closure logic
remains its own implementation — paths are **not** declared fully
equivalent (§3C.2).

**PERF-02/-03 fixes.** PERF-02: migration 0028 (deferred canonical
trigger re-reads current state; membership trigger) + B24 union
completeness (full duplicate component: transitive closure +
cluster co-membership). PERF-03: atomic cluster union with Gate C
lock order (job → job_cluster by id), canonical ownership transfer,
loser deletion, no orphans; two-session concurrency verified.
D harness PERF-02/03b/04 PASS on the B candidate PG16+PG17.

**Recall trade-off record (Decision 3; synthetic corpus — not
production proof).** Ground-truth corpus (`conflict_recall.py`, 125
postings, 44 truth groups, 132 true pairs): pre-amendment connected
components 530 false-merge pairs / 0 false splits (recall 1.000);
conflict-free partition **53 false merges / 35 false splits (recall
0.735)**; 477 false merges prevented. Residuals are inherent
unknown-attribute ambiguity (a (None, None) posting is pairwise
identical against several truth groups; the policy attributes it to
the signature-smallest conflict-free side). No persisted group
contains a hard conflict. This corpus measures the trade-off; it
is not evidence of production matching quality.

**Local evidence.** Offline partition 7/7; DB conflict-free 5/5
PG16 + PG17 spot 7/7; adversarial+OPA correctness 31/31 PG16;
staged/enrichment/Greenhouse/ingestion 50/50; B24 dedup-OPA 14/14
PG16+PG17, combined 63/63 PG16. Skew timing: B35 shapes at loadavg
1.72 ratios 0.134–0.497 (pass); contended repeats 0.94–1.97 at
loadavg 3.1–7.8 recorded as contention (§2C.3). Dedup marginal cost
(B15): 5.78/7.28/10.04 ms/job @1,500/5,000/10,000.

### 4B. Feature-flagged experimental — partitioned dedup (B36+B53)

**Status: prototype with fitted reserve candidate, flag OFF —
approved 2026-12-10 as preserved experimental research only;
permanent adoption NOT approved; OFF for beta (V3.2).** Selected
by Uzair 2026-12-09 as bounded research/design/prototypes; B53's
re-derivation returned the proposed formula + envelope in §2B,
which Uzair approved as experimental research only. The approved
default adaptive reserve, structural blocking, bounded backoff,
coverage-limited status and storage reclamation are retained; no
universal oversized-pool liveness is claimed. Permanent
activation remains unapproved. Entry points:
`_assign_dedup(..., partitioned=True)` /
`persist_next_segment(..., partitioned_dedup=False)` — default
`False` everywhere; no production path enables it. No durable
serialized index snapshots are used or implemented.

Design (exactness-preserving):

- Partition key: lexicographic prefix of the title token set
  (`dedup.prefix_tokens`, prefix-filter theorem), stored per job
  at write time (`job.dedup_prefix` + `dedup_token_count`,
  GIN-indexed, migration 0031; maintained in both persist paths).
  NULL-prefix (unbackfilled) rows are always fetched, so exactness
  holds in mixed state; adoption requires a backfill-completion
  gate to retire that term.
- Candidate generation: frontier-driven fetch closure (neighbour
  signatures + cluster co-members per round until closed);
  token-count bound as a second exact necessary condition.
- Grouping/persistence: the fetched node set is closed across
  partitions **before** conflict evaluation, then fed into the
  production `_partition_and_apply` (B42 merge; B67 merge combined
  the B54 holder-repoint and B53 placeholder/deferred-insert
  canonical-collision fixes) — partitions generate candidate edges
  only and cannot split a B35 conflict decision.
- Admission (B53): frontier-closure estimate + fitted `R_part`
  (§2B) + `node_cap` mid-segment revalidation before union writes;
  oversized components block explicitly
  (`blocked_reason='oversized_component'`), never partially commit.

Verification: B36 — 0 component mismatches vs the full-pool
reference at 25,000 / 40,000 / degenerate-25,000; partitioned ==
production components + canonicals. B53 — CPU coverage 130/131,
in-envelope 123/123 (worst 0.465); diverse-25k converges (83
invocations); dominant-60k / long-chain-40k / giant block
explicitly; PG17 spot 5/5. Prefix storage: B36 planning bound
≈100 B/job incl. GIN; B55 measured steady 39.3 B/job @100k
synthetic (29.0 column + 6.3 GIN + 4 count), backfill 80.3 s/100k
contended with ~435 B/job row-version transient until VACUUM
FULL — E accounting at adoption; selective prefix indexing for
oversized employers is a research alternative only.

**Adoption prerequisites (all required; V3.2):** (1) wall-clock-
based reserve validation; (2) fail-closed handling of unstable or
truncated frontier estimates; (3) deadline and memory enforcement
during expansion, not merely after fetching; (4) explicit bounds
on component-signature memory; (5) exactness and
interruption-safety verification; (6) Track E storage accounting
(≈100 B/job planning bound + backfill peaks + maintenance);
(7) integrated and hosted verification. The reached-node cost
term, quadratic-memory finding, truncated-frontier limitations
and durable component-cursor design are preserved as future
development items; no new architecture phase is commissioned. Limits (12 s, 15 s, 64 MB, S ≤ 500,
0.85, conflict-freedom) are not increased to accommodate failed
measurements. Oversized-component continuation (durable
component-cursor) is design-only; no durable serialized index
snapshots without separate approval.

### 4A.1 Reconciliation sweep for pre-amendment clusters (B61)

Integration-preparation plan (Uzair Decision 3; **no hosted sweep
authorized**). `src/jobindex/db/reconcile_sweep.py` + migration
`0035_reconcile_sweep`: bounded batches (keyset cursor, 500
clusters/transaction), durable checkpoint advancing atomically
with batch writes, claim-token fencing (stale-heartbeat takeover;
`SweepFenced`), lock order checkpoint → `dedup:<company>`
advisory → job → cluster. Tests 4/4 PG16 + 4/4 PG17; 0035 cycle
PASS PG17; regressions sweep+convergence+conflict-free 16/16
PG16. Post-sweep partition == from-scratch reference at every
pool size.

Measured pricing (disposable PG16; wall contended, WAL/storage
load-independent): 10k — 48.9 MB WAL (24.4 KB/cluster); 50k —
381.7 MB (38.2 KB); 100k — 760.3 MB (38.0 KB); PG17 10k spot
22.7 KB/cluster. Storage transient ≤8.57 MiB (≤3,667 jobs
displaced). Sweep-only RSS incremental 25.7 MB (PG17 per-batch
sampling). Kill-resume (50k): SIGKILL after 3 committed batches;
resume completed the remaining 9,700 clusters; re-run selects 0
(no double effects). Concurrent ingestion (10k): sweep + 40 live
touches complete, partition == reference, no deadlock.
Steady-state backstop cost tracks churn, not corpus (50k: 0% —
0.089 s/8 KB; 1% — 3.775 s/2.12 MB; 10% — 43.952 s/22.96 MB).

**Batch-sizing requirement (binding at integration):**
500-cluster batches exceed the 15 s task budget uncontended
(batch medians 49–101 s contended); batch size must be derived
per-company from the §2 reserve and pool cardinality before any
hosted run. Plan retained: Step 6 one-off + recurring backstop;
touch-driven only is insufficient (dormant boards never
reconcile). Evidence: `gate3-opa/ADDENDUM_SWEEP_PRICING.md`
(checkpoint §39.63).

### 4C. Integrated verification requirements

1. D PERF harness on the integrated candidate: G6 (PERF-02), G7
   (PERF-03 mechanism via 03b + corrected organic case), G8
   (PERF-04) close only when `perf_repro.py` passes integrated —
   B-candidate passes are necessary, not sufficient. D retains the
   original harness evidence; the corrected threshold-scope
   expectation (≥0.85 pairs) is documented separately.
2. Conflict-freedom matrix integrated: order independence, unknown
   bridges, hard negatives, existing-cluster
   reconciliation/splitting, canonical ownership, concurrent
   unions, cross-source recall, false merges/splits,
   enrichment-driven attribute changes — including convergence
   across different pre-existing cluster histories and concurrent
   updates (Decision 3).
3. Reconciliation plan for untouched pre-amendment clusters
   prepared and decided at integration (touch-reconciliation is
   the current behaviour; a backfill sweep is an explicit
   integration decision, not assumed).
4. Greenhouse closure equivalence (§3C.2).
5. Controlled-load timing re-verification (§2C.3).

### 4D. Hosted verification requirements

- Component-union cost and canonical determinism on real
  cross-source pools/boards.
- Matching quality on real data (the 0.735 synthetic recall figure
  is not production evidence either way).
- Enrichment-driven attribute-change split rates at real change
  rates.

### 4E. Unresolved acceptance blockers

- PERF-2026-12-08-01…04 are fixed locally; closure requires the
  integrated Step 6 re-runs (G6/G7/G8).
- Untouched pre-amendment clusters: reconciliation plan required
  (Decision 3); no hosted backfill authorized.
- Partitioned dedup adoption: gated on §4B prerequisites; the
  oversized-pool liveness limit (§2E) stands until then.
- OP-B (stored tokens, 163 B/job) preserved as a future
  alternative only, not approved.

---

## 5. Enrichment contract (`src/jobindex/cloud/enrichment.py`, Gate 4)

Normative source: `gate4/CONTRACT_V1.md` (v1.0, 2026-12-08,
`83cd2486…`); this section publishes its consumer-facing summary
for Gate 5. Where the two differ, CONTRACT_V1 governs and this
document is corrected by version bump (§9). Consumers: Track C
(DEP-C-32/33 inputs, extraction hook ordering), Track D (detail
eligibility + DEP-C-16 declarations), Track E (exactly-once via
`job_origin_identity`).

### 5A. Approved and locally verified

**Task kind and idempotency.** Task kind `enrichment_followup` on
`serverless_task_queue`, enqueued **immediately** when a listing run
observes an eligible posting lacking required detail — never
deferred to the next listing cycle. Idempotency key
`(job_origin_identity, detail_revision)`; duplicate enqueue is a
no-op. Payload: `{job_origin_identity, source_id, detail_revision,
trigger}`, trigger ∈ {`initial`, `detail_change`,
`freshness_expiry`, `reprocessing`, `source_reactivation`}. Claims
use the listing claim/fencing path; a worker that loses its fence
must not write detail fields (`LostFence` terminal for the attempt,
never retried in place).

**Six-state machine** (exactly one state per posting; every
transition records trigger + timestamp):

| State | Meaning | Eligible |
|---|---|---|
| `needs_detail` | Required detail fields missing | yes |
| `enriched` | Detail present and fresh | no |
| `stale_detail` | Detail present but invalidated (M26 trigger) | yes |
| `detail_unavailable_transient` | Last fetch failed transiently | after backoff |
| `detail_unavailable_permanent` | Fetch failed permanently / attempts exhausted | no (until trigger) |
| `closed` | Posting closed | no; enrichment stops |

Transitions: `needs_detail`/`stale_detail` —fetch ok→ `enriched`
(records `enriched_at`, `detail_revision`); eligible —transient
failure→ `detail_unavailable_transient` (attempts+1,
`next_eligible_at = now + backoff`); eligible —permanent failure
or attempts = max→ `detail_unavailable_permanent` (terminal for the
revision); `enriched` —M26 trigger→ `stale_detail` (attempts reset
to 0, trigger recorded); any —closure observed→ `closed` (pending
follow-ups cancelled); `detail_unavailable_permanent` —source
re-activation / authorized reprocessing→ `stale_detail`. There are
no silent re-enrichment loops: attempts bounded, backoff mandatory,
terminal states leave only via an explicit trigger.

**M26 freshness/invalidation triggers** (applied at
listing-observation time by `observe_listing`, inside the persist
transaction, in both generic and Greenhouse paths): initial
observation lacking detail; detail-relevant listing change
(`detail_change`); freshness expiry (default window 7 days,
per-platform override via `platform_caps["freshness_window_days"]`);
authorized reprocessing; source re-activation. Closure cancels
pending follow-ups.

**Claim and budget.** Fairness-ordered claim: aged first (30 s,
matching the limiter's `AGING_WINDOW_S`), then round-robin by
lifetime source admissions, then FIFO. One in-flight task per
source (claim predicate + one-running-per-source unique index).
**Claim-time budget: at most 20 fetches claimed per source per
dispatch run** (`DETAIL_BUDGET_PER_RUN = 20`); the 21st eligible
posting is never claimed, so its attempts stay unchanged. Detail
fetches admit through the same limiter domains as listing traffic
(§1) via the existing `fetch_detail` path — enrichment has no
separate quota or priority. Per-task budget 15 s in the dispatch
loop.

**Failure taxonomy.** Transient: exponential backoff base 30 s,
±50% jitter, cap 3,600 s, max **4 attempts per detail_revision**,
then permanent. Permanent (incl. HTTP 401/403/404/410): terminates
the revision. Budget/deadline stop: attempts **unchanged**, task
returns to pending with a 30 s reschedule delay
(`BUDGET_STOP_RESCHEDULE_S`). Empty/unparseable detail is
transient-class.

**Convergence evidence (prototype, disposable PG16, synthetic).**
Figma-like board: 136/140 eligible converged in 8 cycles, 0 budget
violations. Round-robin + aging bounds small-source wait to
5.5–7.7 s (the FIFO gradient 6.3→12.5 s was the PERF-08
mechanism). Retry-20% case converges in 13 cycles at 1.30×
overhead, no unbounded path.

**DEP-C-33 planning value: f = 0.20** (fraction of postings needing
detail fetch per cycle). Mechanics measured, change rates assumed:
steady f ≈ 0.18, spike ≈ 0.30. Budget 20 is marginally insufficient
at W=6 workers (needs ≥23/cycle or W≥8 — recorded as a Step 2
input). Track C stability re-check: N≈70 sustainable at f=0.20 (47
during spike). Re-measure post-beta; f is a planning value, not a
measured production rate.

**Local evidence.** Conformance §9.1–§9.11 of CONTRACT_V1: **11/11
pass** B-side (`tests/db/test_enrichment_db.py`). Migration
`0027_enrichment` up/down/re-up PASS PG16+PG17 (0027 PG17 verified
B16).

### 5B. Feature-flagged experimental

None.

- **Aged-tier fairness (B65, PERF-2026-12-10-05):** the aged tier
  is FIFO by `created_at`; the fresh tier keeps round-robin. The
  pre-B65 aged ordering (lifetime admissions) allowed unbounded
  wait under churn. Regression-tested PG16+PG17
  (`gate5/CORRECTNESS_SWEEP.md`, checkpoint §39.67).

### 5C. Integrated verification requirements

1. Enrichment conformance §9.1–§9.11 in the integrated suite
   (Step 6 gate G5) — B-side 11/11 is local.
2. `observe_listing` seam verified in both integrated persist paths
   (generic + Greenhouse) incl. closure cancellation and
   enrichment-driven dedup re-evaluation (§4).
3. Detail-fetch admission traces integrated (§7 item 2): detail
   fetches produce exactly one admission each; budget accounting
   (20/source/run, claim-time) holds under the merged context.
4. DEP-C-16 declaration refresh alignment: `detail_budget_class`
   shared-counter statements per platform (D-owned, C consumes).

### 5D. Hosted verification requirements

- Measured f on real change rates (planning 0.20 assumed);
  convergence under hosted pacing (0.5 rps modelled; prototype
  scaled to 5 rps).
- Freshness-window behaviour at real listing cadences; retry/backoff
  behaviour against real upstream failure mixes.

### 5E. Unresolved acceptance blockers

- PERF-2026-12-07-08 stays **OPEN**: code/CI closure is supported
  locally; integrated conformance + hosted verification
  outstanding.
- Budget-20 marginality at W=6 (needs ≥23/cycle or W≥8) — sizing
  input for activation, not resolved by this contract.

---

## 6. Storage-admission contract (B37 envelope + E S-1 lone path)

Two layers, both DB-enforced. Layer 1 (B37): a global staging
concurrency envelope. Layer 2 (B48/B49, E-R08 Option (a),
Uzair-approved 2026-12-09): storage-aware lone-board admission
against Track E's authoritative S-1 accounting. Budgets: **340 MiB
usable / 400 MiB hard** (E-owned; B preserves both and never
bypasses 400).

### 6A. Approved and locally verified

**Layer 1 — global byte-aware staging bound (B37).** Enforced
inside `stage_postings` under one transaction-scoped advisory lock
(`pg_advisory_xact_lock(hashtext('jobindex:staging_bound'))`,
acquired before any generation row lock; the persist path never
takes it — no lock cycle, §8).

- Envelope: **≤3 concurrently admitted staged boards AND ≤30 MiB
  effective charges** (`STAGING_MAX_BOARDS = 3`,
  `STAGING_BYTE_BUDGET = 30 MiB`).
- Charge per generation:
  `charge = max(count_est × 700 B, logical_bytes × 1.40) × 1.47`
  (B30-derived: 700 B/posting ≈ 723 B/posting physical peak;
  1.40 physical/logical; 1.47 drain factor prices the drain-phase
  transient up front). `count_est` = `total_expected` when known,
  refined by actual staged payload sizes; unknown-size boards
  reserve a 10,000-posting default until pagination completes. A
  25k board charges ≈24.53 MiB.
- Drain accounting: finalization/supersession convert the
  reservation to a drain charge (recomputed from actual payloads at
  finalization) for a provisional **300 s** drain window; drains
  count against the budget and release via the admission sweep.
- Idempotent reservations: the charge is recomputed and stored on
  the generation row — retries, page replays and claim reclamation
  never double-reserve.
- Crash safety: dormant expiry (idle > 3,600 s provisional TTL,
  plus a global cap of 8 idle active generations beyond the board
  envelope) supersedes via the B30 cleanup (payloads deleted,
  generation row retained as audit, reservation → drain charge →
  release). Persist deferrals bump `last_progress_at`, so
  actively-retried B36-blocked generations are not expired.
- Fairness: initial admission FIFO by first-deferral stamp
  (`admission_requested_at`); admitted boards grow ahead of
  unadmitted ones; the oldest admitted board may grow past the
  envelope as a progress backstop (subject to Layer 2); a lone
  board larger than the envelope is admitted on an empty system
  (subject to Layer 2) — no permanent starvation by envelope
  alone.
- Deferral: `StagingDeferred('concurrency-deferred')` with a
  bounded 60 s retry cadence, surfaced via
  `IngestionResult.retry_after_seconds` — distinct from B36
  oversized-pool blocking and from Layer-2 reasons. No staging
  deletion outside finalization/supersession paths.
- Measured (3×10k + 25k + 5k bench, overlapping drains, 612
  samples): peak charge 29.44 MiB (0 samples over budget), peak
  boards 3, **peak staged physical 28.297 MiB** (≈12,100 jobs
  displaced — the G5 staging term under the envelope), FIFO held,
  crash reclaim PASS.

**Layer 2 — storage-aware lone-board admission (B49; E S-1
contract).** Problem (B43): the envelope is exceeded by design
above ~30,570 postings, and pre-B48 staging admission never
consulted resident corpus — at an E-cap corpus (362.4 MiB) a lone
60k board totals ~415.9 MiB and 100k ~445 MiB, past the 400 MiB
contract. Layer 2 closes that bypass on the staging side.

- B consumes E's `reserve_lone_board` / `revalidate_lone_board` /
  `release_lone_board` / `storage_footprint_snapshot` (vendored
  verbatim in `src/jobindex/db/storage_admission.py`, marked
  E-owned; replaced by E's `retention.py` at integration — contract
  changes land in E). B's B37 charge is passed explicitly as
  `candidate_peak_bytes` (B owns the formula, so pricing cannot
  drift). The charge itself is the projected peak (conservative:
  the ~0.75 physical/charge ratio is not applied on top of the
  1.47 drain factor).
- E footprint: `resident_bytes` (staging relations excluded) +
  `outstanding_reservation_bytes` (reconciliation-absorbed, never
  double-counted) + `measured_at`/epoch/drift; missing snapshot →
  `None` (fail-closed). Headrooms: 400 MiB hard, **340 MiB usable;
  the lone cap is remaining headroom to 340**.
- Atomicity: E's reservation is atomic under the budget lock
  (merged-order position 1) and **commits before** B takes the
  staging-bound lock (position 4); the committed E reservation row
  is the atomic token B verifies by plain read under its staging
  lock. B never holds the staging lock while requesting the budget
  lock. Releases run post-commit only (finalize / supersede /
  dormant-expiry drain). Token lifecycle: growth revalidates the
  same token (a deferral retains the charge); claim-token rotation
  reserves fresh (orphan TTL-bounded); release is fenced
  exactly-once via the reservation's stored token.
- Scope: lone admission (others == 0, charge > envelope) and
  oldest-admitted growth beyond the envelope require Layer-2
  headroom. Growth revalidation runs at every charge refinement
  that increases the reservation beyond the envelope (unknown-size
  boards included; no growth → no revalidation). The candidate's
  own reservation is excluded from "other" charges, so its peak is
  counted exactly once.
- Fail-closed scope: missing / stale (>120 s lone bound) / drifted
  (>1 MiB) accounting defers **only** the lone/growth path
  (`accounting_stale`); ordinary in-envelope admission continues
  under Layer 1 + E's persist seam. Insufficient headroom splits
  into `storage_headroom` (fits once outstanding reservations
  clear; retryable) vs `oversized_blocked` (cannot fit even
  cleared at the current resident size; carries
  `supported_max_postings = (headroom − 1) // 1029`).
- Persistent non-fit: after 5 attempts the generation records the
  boundary report in `generation_status()` (supported max, coverage
  limitation, alternatives: wait for retention/drain, reduce board
  scope, operator review of corpus caps with E) with backoff
  cadence; a parked generation does not FIFO-block fitting boards
  behind it; its request stamp is retained so priority reasserts
  when headroom returns. Successful admission clears the block.
  Retry/crash/fencing/fairness semantics are preserved throughout.
- Measured boundary (B49): resident 290 MiB admits 40k (39.25 MiB
  charge), rejects 60k/100k. B48 (pre-alignment, 400 MiB gate):
  @350 MiB resident, supported_max = 50,951 postings; two workers
  racing for one 60k headroom reserve exactly once; corpus drain
  350→290 MiB admits the deferred board (eventual progress);
  unknown-size growth 10k→40k→60k @350 admits 40k, defers 60k,
  prior reservation retained.
- Supported-size boundaries (B43, pre-Layer-2 accounting):
  processing boundary pool ≤ ~18,298 (§2); storage boundary
  N_max(corpus) ≈ 392,544 @112.6 MiB, ≈99,818 @320 MiB, ≈39,972
  @362.4 MiB. E-side: supported_max_postings 91,712 @250 MiB
  resident, 20,386 @320 MiB (E file 35).

**Cadence mechanism (B55; freshness bound not relaxed).** E
reconciles every 300 s (`RECONCILE_CADENCE_S`) but the lone
staleness bound is 120 s. Resolved without relaxing freshness: on
`accounting_stale`, B triggers E's on-demand
`refresh_lone_footprint` (re-measure `pg_database_size`, absorb
committed reservations, carry active reservations to the new
epoch, ledger recompute — under the budget lock; no-op when
fresh, so ≤1 refresh per staleness window) and retries the
reserve once. The 120 s bound is met by a genuinely fresh
measurement; missing row or timeout still fails closed. Verified
locally: admission at 200 s snapshot age succeeds with one epoch
roll; active reservations survive the carry and revalidate at
grown peaks; >1 MiB counter drift is healed by ledger
recomputation. `relation_bytes` decomposition remains E's
full-reconcile duty; E owns the refresh entry point at
integration. Original failure evidence retained: pre-B55, lone
admission failed closed between reconciliations (B49 §6E cadence
blocker, superseded by this mechanism; integrated verification
§6C.2).

**Token-carry fixes (B55).** Two deferral paths previously
orphaned a committed E token (FIFO/board-cap deferrals after
Phase B; token-insufficient deferrals carrying the generation's
stale `lone_reservation_id`). Both now carry the committed token
so `record_storage_deferral` persists it and retries revalidate
the same token. Phase C charge growth beyond the token defers
(in-call re-reserve would violate lock order 1→4) and the retry
revalidates at the grown peak — regression-tested.

**Blocked-generation reclamation (B55).** The admission sweep
supersedes storage-blocked generations at **20 non-progress
deferrals or 3,600 s without progress** (B30 path: staged
payloads deleted, reservation converts to drain charge, lone
token released post-commit, generation row + boundary report
retained as audit; `generation_status()` reports
`storage_reclaimed`). Deferrals never stamp `last_progress_at`,
so progressing generations are exempt; no closures are evaluated
for reclaimed generations; the next poll re-creates the
generation; capacity returns after the 300 s drain window.
Original failure evidence retained: pre-B55, a persistently
blocked generation could retain its staging reservation and lone
token indefinitely through backoff-echo retries (B55 audit).

**Migrations.** `0032_staging_bound` (down `0031`),
`0033_lone_reservation_token` (down `0032`; B-owned columns
`storage_deferrals`, `storage_supported_max`,
`storage_blocked_reason`, `lone_reservation_id`,
`lone_reservation_epoch` + guarded FK
`fk_ingest_generation_lone_reservation` → E's
`storage_admission_reservation(id)` ON DELETE SET NULL, added
only where E's table exists). E `0025` is the canonical S-1
schema; the B48 `0033_storage_footprint` and B49
`0034_e_s1_contract` definitions are **deleted** (B58). All
provisional numbering (§8). Full chain 0026→0033 up/down/re-up
PASS PG16+PG17 (B58).

**Local evidence.** Storage-aware 25/25 PG16 (usable-cap boundary,
headroom/oversized split, missing/stale/drift fail-closed,
lock-order audit — reserve recorded before staging lock — competing
workers exactly-one-admitted with E counter == one peak, growth
revalidation, release on supersede + exactly-once, drain progress,
both boundary reports, retry-storm single token); combined
staging-bound+staged+storage-aware 41/41 PG16; PG17 spot 33/33;
ingestion+greenhouse+enrichment 42/42 PG16. B55: coord+aware+
bound+staged 49/49 PG16, coord+aware 33/33 PG17 (cadence refresh
at 200 s age, drift healing, token-carry regressions, reclamation
bounds + capacity return). B58: storage-aware+staging-bound+
staged+enrichment 52/52 PG16 and PG17 against E-shaped seed
tables. E-side verification: 25k–100k × resident
100/250/320/362.4 MiB PG16+PG17, concurrent no-double-reserve,
stale/drift fail-closed, growth re-charge, crash reclaim.

- **Storage-lifecycle semantics (B64, PERF-2026-12-10-06…09).**
  The full lifecycle is verified locally (atomic
  reserve/revalidate/release, initial + growth admission, lone
  oversized, ≤3-board concurrency, byte-aware + drain-inclusive
  charging, stale fail-closed, on-demand refresh, 120 s bound,
  300 s cadence alignment, dormant cleanup, 20/3,600 s
  reclamation, SIGKILL crash recovery, retry storms,
  competing-worker single reservation, token carry/release
  exactly-once; PG16 4/4 lifecycle, PG17 lifecycle+coord 11/11).
  Binding semantics from the fixes: **(-07)** Phase B reserves an
  E lone token whenever admitted + growth + aggregate charges
  breach the envelope (not only single-charge breaches); Phase C
  re-verifies the oldest generation — the multi-board growth
  deadlock is closed. **(-08)** an expired (300 s TTL) lone
  reservation is never revalidated as `accounting_stale` forever:
  live rows revalidate, non-live rows take a fresh reserve.
  **(-09) Resident semantics (E D-E-37 parity):** the S-1
  snapshot's `resident_bytes` **excludes staging relations**;
  counting whole-DB size double-counts staged bytes on growth
  revalidation (pre-fix: lone 100k wedged at 98,000 postings with
  DB at 188 MiB). E must confirm identical semantics in canonical
  `retention.py` at integration. Post-fix lone 100k stages fully
  (peak physical 111.0 MiB vs charges 162.42 MiB, ratio 1.46 ≈
  1.47 drain factor; ≈47,500 jobs displaced at peak, contended
  bench). **(-06)** test-fixture defect (suite-order false pass)
  fixed; no contract change. Evidence:
  `gate3-phased/ADDENDUM_STORAGE_LIFECYCLE.md` (checkpoint
  §39.66). Hosted TTL/drain/high-water cadence NOT measured.

### 6B. Feature-flagged experimental

None. Partitioned staging tranches (staging an oversized board in
bounded tranches) remain a future candidate, **not authorized**;
they would additionally need §4B dedup relief.

### 6C. Integrated verification requirements

1. All initial-admission and growth-backstop paths consume the
   authoritative E reservation contract on the integrated
   candidate (Decision 4) — no path admits or grows past the
   envelope without a committed E token.
2. On-demand footprint refresh verified integrated (E-owned
   entry point replacing the vendored implementation) without
   relaxing the 120 s freshness bound or the 1 MiB drift
   tolerance; refresh rate bounded (≤1 per staleness window)
   under concurrent lone admissions.
3. Blocked-generation reclamation (B55) verified integrated:
   20-deferral / 3,600 s bounds, audit + fencing + closure safety
   preserved, capacity return measured against the integrated
   corpus.
4. Prefix-index cost coordination (§4B), measured B55: steady
   39.3 B/job @100k (29.0 column + 6.3 GIN + 4 count; synthetic
   short titles — ≈100 B/job retained as planning bound);
   backfill 80.3 s/100k contended with ~435 B/job row-version
   transient until VACUUM FULL (batch inside E's maintenance
   accounting); index build 0.95 s. Selective prefix indexing for
   oversized employers is the recommended research outcome if
   partitioned dedup activates (NULL-prefix fetch preserves
   exactness) — not implemented.
5. E-R10 (E-side) completion; E-R08 closes on B integration +
   E-R10.
6. Cross-system deadlock test integrated (§1C.7) covering budget
   lock (1) → staging lock (4) ordering under concurrent lone
   admissions, growth, drains and dormant expiry.
7. G5 staging term re-measured integrated: envelope peak physical
   (28.297 MiB local) and lone transients against the integrated
   resident corpus; no double-counting vs the 9.28 MiB limiter
   reservation.

### 6D. Hosted verification requirements

- Drain window (300 s) and dormant TTL (3,600 s) vs hosted
  autovacuum/reclaim behaviour; index high-water maintenance
  cadence.
- S-1 accounting authority at real corpus sizes: resident
  accounting for in-envelope growth (the 400 MiB contract still
  depends on E's S-1 resident accounting there).
- Staleness/drift bounds under hosted reconciliation load.

### 6E. Unresolved acceptance blockers

- E-R08: B-side complete (B49 accepted as integration candidate,
  Decision 4); closes on integration + E-R10 (E-side).
- Cadence mismatch (120 s vs 300 s): mechanism implemented
  locally (B55 on-demand refresh); closes on integrated
  verification (§6C.2) with E's owned entry point.
- E-R09 correction accepted (105,219 pre-reserve scenario, not
  guaranteed capacity); E measures the retained change_event term +
  maintenance feasibility in parallel (E-owned).

---

## 7. §2.6 merged-context conformance matrix (Track D executes at Step 6)

Source: D7 §2.6 (Step 6 re-verification procedure), republished
here as the Gate 5 conformance obligation. D executes on the
integrated candidate; B reviews the limiter surface. **Stop
condition: any matrix failure.** The merged `ConnectorContext` must
compose B admission (per attempt, per hop, against actual-host
domains, §1) around D's send path (A24 pin → A21 streaming cap →
A23 redirect rules → `public_read` passthrough → POST
single-attempt rule). Neither tree alone is acceptable.

### 7.1 Matrix cells (one test per cell, all must pass, each with the distributed limiter active)

| # | Cell | Assertion |
|---|---|---|
| M1 | A21 oversized body | Streaming cap refuses; admission charged exactly once for the attempt |
| M2 | A21 decompression bomb | Bounded decode refuses; no unbounded materialization; admission trace intact |
| M3 | A21 declared-length mismatch | Refused per A21; admission trace intact |
| M4 | **Live-gzip** (D-measured `_send_bounded` double-decode defect class) | Live-gzip-shaped response decodes exactly once (no `DecodingError` from double-decode); rebuilt response carries correct decoded body + headers; admission charged once. MockTransport alone is insufficient — the cell must use a live-gzip-shaped transport that exercises the real decode path |
| M5 | A23 redirect bound | Hop limit enforced; each followed hop re-admitted against the destination host domain |
| M6 | A23 cross-origin credential strip | `Authorization`/`Cookie` absent on the cross-origin hop request; destination host charged |
| M7 | A23 307/308 cross-origin refusal | Refused (fail closed); no body forwarded; the refused hop is not dispatched |
| M8 | A23 301/302/303 bodyless conversion | Converted to bodyless GET; hop admitted against destination host |
| M9 | `public_read` 3xx passthrough | 3xx returned charged + unfollowed; redirect target never fetched (no admission for the target host) |
| M10 | A24 rebinding answer blocked | Rebound/private answer refused before dispatch; no admission consumed by a dispatch that never sends (rejection consumes nothing) |
| M11 | A24 pinning (Host + SNI) | Pinned destination used; Host header + SNI match the validated host; admission against the pinned actual host |
| M12 | A24 private IP literal blocked | Blocked before dispatch |
| M13 | POST single-attempt (`post_read_only=False`) | Exactly one attempt, exactly one admission; no retry |
| M14 | POST `post_read_only=True` | Retries permitted only under the declared read-only semantics; every retry consumes a fresh reservation; shared cooldowns apply |
| M15 | 429 / Retry-After | Full Retry-After persisted on host+platform(+shared) domains; next admission waits (no worker dispatches early); composition with run deferral never admits early |
| M16 | Deadline rejection | Domain state byte-identical after rejection (consumes nothing); `RateLimitRejected.earliest` is the common eligible time |
| M17 | Strict spacing at transport | Server-received gaps ≥ nominal spacing on strict domains (margin + post-send anchoring); reported separately from admission slots |
| M18 | Claim fencing | Stale-claim worker cannot dispatch (`StaleWorker`/`LostFence`); fenced worker never retried in place |
| M19 | Fairness | Round-robin + 30 s aging order observed under multi-source contention on a shared domain |
| M20 | Crawl-delay floor | Domain with `crawl_delay_s` floors spacing and caps rate at 1/delay (admission-side) |

### 7.2 Admission-trace assertions per connector family

For each of the **66 implemented connectors** (R5 amendment: the
earlier "26 connectors" was the Wave 1a-era inventory; the frozen
inventory is 66 — original 11 + Waves 1a/1b/2/3), a MockTransport
run asserting every send (list / detail / robots / sitemap / POST /
redirect hop / retry) produced exactly one admission against the
expected source/host/platform(/shared) keys; cross-host redirects
charge the destination host; 429 sets cooldown on
host+platform(+shared) and the next admission waits; deadline
rejection consumes nothing. Route-aware traces: jazzhr/jobvite
public sends admit against `platform:{key}` at the 0.5 rps default
(never `platform:{key}:api`); API-host sends admit against
`platform:{key}:api` under the API caps. Per-connector
host-attribution checklist (D7 §2.2) is normative, extended to
Wave 2/3 families (feed hosts, sitemap hosts, board-engine
canonical hosts, html_engine adapters), including: self-hosted
source+host-only sets (the 9-member set: WP Job Manager, eJobSite,
JobKit, Exenzo, JobBoardHQ, Nodex, Artha, JobMount, Talenetic);
shared domains (ApplicantPro/iSolvedHire core, Comeet operator);
canonical-host attribution for board engines (alias hosts never
become second uncharged domains); validated-but-unfetched posting
URLs produce no admission; sitemap/robots fetches are admitted
like any request; detail calls inside `list_page` admit per
request, not per run. The 11 pre-existing connectors re-verify
under the same checklist; documented caps (Lever 1 s spacing,
SmartRecruiters 10 rps + 8 concurrent, Personio 15 min poll,
iCIMS 10,000/day, Taleo 25,000/day, SAP 25/min, Teamtailor ≤3
polls/day, Freshteam Trial 10/min, Trakstar 100/300 s) confirmed
against §1A.

### 7.3 Suites and proofs

1. DB suite on disposable PG16 + PG17: B's
   `tests/db/test_ratelimit_db.py` + `test_ratelimit_walopt_db.py`
   and D's `tests/db/test_connector_ingestion.py` green on both
   engines; full `tests/db` per the Step 6 procedure.
2. Transport-spacing harness re-run (B `gate2b-spacing` method):
   server-received gaps reported separately from admission slots.
3. Shared-domain proof by contention (§1C.3).
4. Full shared-security suite re-run (932 baseline at D7); count
   may grow with merged-context tests; any shrink is a stop.
5. B8 gap dispositions G1–G5 re-verified against §1A (G1
   self-hosted set — 9 members after R4, G2 shared provisioning,
   G3 crawl-delay, G4 trailing-dot canonicalization, G5 cooldown
   composition — route-distinct after R2/R3).
6. Enrichment conformance §9.1–§9.11 integrated (gate G5).
7. PERF harness gates G6/G7/G8 (§4C.1).

---

## 8. Cross-contract invariants

**Merged lock order (Gate C, binding).** All paths acquire locks in
this order and no other:

```
storage_budget_state (1) → retention_state (2) → rate_domain
(key order; advisory locks) → rate_reservation → job (id order) →
job_cluster (id order) → job_occurrence → change_event →
job_tombstone → storage_admission_reservation
```

Track B refinements, reconciled against the implementation at
B59 (code read of `ratelimit.py`, `staged.py`,
`storage_admission.py`, `ingestion.py`; B49 lock-order audit test;
B55 Phase A/B/C; E's B14 deadlock re-verification 10/10
PG16+PG17). Per-path acquisition sequences:

- **Limiter admission** (`PgRateLimiter`): unlocked C4/C5
  pre-checks (never authorize) → `lock_domains` advisory locks in
  sorted key order (`rate_domain` position) → domain row reads/
  updates under those locks → `rate_reservation` row
  `FOR UPDATE` at dispatch revalidation. No `job` locks are taken
  by the limiter. Callers that also lock storage tables hold
  `storage_budget_state`/`retention_state` first (documented at
  `lock_domains`).
- **Staging admission** (`create_generation`, `stage_postings`):
  Phase A unlocked reads (no staging-relation lock held) → Phase B
  E lone reservation under the budget lock
  (`storage_budget_state … FOR UPDATE`, position 1) in its own
  transaction, committed → Phase C staging-bound advisory lock
  (position 4) → generation row locks (`FOR UPDATE`; dormant/
  blocked sweep `SKIP LOCKED`) → token verified by plain read.
  B never holds the staging lock while requesting the budget
  lock. `expire_dormant_generations` runs under the staging lock
  with `SKIP LOCKED` generation rows.
- **Persist path** (`persist_next_segment`): generation claim
  lock (`_lock_generation` `FOR UPDATE` + claim-token/latest
  checks) → `dedup:<company>` advisory locks (sorted, B29) →
  job rows `FOR UPDATE` (id order) → occurrence rows → cluster
  rows; closure inputs (`_load_closure_inputs`) lock job then
  occurrence rows in the same order. The persist path never
  takes the staging-bound lock, so admission waiting on a
  persist-held generation row cannot cycle.
- **Finalization/supersession**: generation lock → job/occurrence
  closure locks (above) → staged-row deletion; E lone-reservation
  releases are queued and run **post-commit only**
  (`_drain_lone_releases` → budget lock in a fresh transaction),
  never under the staging lock.
- **Deferral bookkeeping** (`record_storage_deferral`): fresh
  transaction, generation row `FOR UPDATE` only; no budget or
  staging lock.
- **Reconciliation sweep** (`reconcile_sweep.py`, B61): sweep
  checkpoint row → `dedup:<company>` advisory → job rows →
  cluster rows (same order as persist after the checkpoint;
  claim-token fenced). Concurrent-ingestion test: no deadlock
  vs live persists.
- **E storage functions** (`storage_admission.py`, E-owned):
  budget row `FOR UPDATE` (position 1) → reservation row
  `FOR UPDATE`; plain snapshot reads are advisory only.

Divergence check (B59): no description/code divergence found in
the acquisition sequences above; V1's summary omitted the Phase
A/B/C staging sequence, the closure-input lock order, and the
deferral-bookkeeping path — all stated here. The one real defect
found by B59 verification was in migration 0030's revokes (§8),
not in lock order. Integrated cross-system deadlock re-proof
remains §1C.7.

**Migration allocation (provisional).** Ingestion order: -02 (E) →
-01 (B) → -05 (C) → -03 (D). Track B chain (final numbers +
`down_revision` set at central allocation; `0026_limiter` rebases
to E `0025`):

| Revision (provisional) | Down (current local) | Content |
|---|---|---|
| `0026_limiter` | `0024_s7_coverage` → rebase to E `0025` | `rate_domain`, `rate_reservation`, waiter/fairness state; RLS + revokes |
| `0027_enrichment` | `0026_limiter` | `job_enrichment` (RLS + revokes), task-queue index split |
| `0028_cluster_canonical_fix` | `0027_enrichment` | PERF-02 deferred-trigger fix |
| `0029_limiter_wal_opt` | `0028_cluster_canonical_fix` | C7 drop `source_idx`; C8 partial dispatch index |
| `0030_staged_ingestion` | `0029_limiter_wal_opt` | `ingest_generation`, `ingest_staged_posting` (RLS + revokes) |
| `0031_partitioned_dedup_proto` | `0030_staged_ingestion` | B36 blocking columns + `job.dedup_prefix`/`dedup_token_count` + GIN |
| `0032_staging_bound` | `0031_partitioned_dedup_proto` | B37 reservation columns + 2 partial indexes (renumbered from `0031_staging_bound` at the B44 merge) |
| `0033_lone_reservation_token` | `0032_staging_bound` | B-owned storage-deferral + lone-token columns on `ingest_generation`; guarded FK to E's `storage_admission_reservation` (B58; B48 `0033_storage_footprint` and B49 `0034_e_s1_contract` deleted — E `0025` canonical) |
| `0034_poll_anchor` | `0033_lone_reservation_token` | B60 `rate_domain.last_poll_at` poll-initiation anchor (renumbered from `0035_poll_anchor` at the B67 merge; backfill preserves live floors) |
| `0035_reconcile_sweep` | `0034_poll_anchor` | B61 sweep checkpoint table (renumbered from `0034_reconcile_sweep` at the B67 merge) |

Every B migration up/down/re-up **pass** locally. B63 full chain
matrix (PG16.15 + PG17.12): fresh install (0024 → E 0025 seed →
0033), downgrade to 0024 and to base, re-upgrade, upgrade from
every predecessor 0026–0032 — all PASS both engines; index/
constraint/trigger/RLS PASS (0028 canonical triggers reject
second canonical, canonical removal, non-member canonical); RLS
enabled on all 6 B tables (0 policies = deny-by-default);
effective privileges PASS under both role orders (F bootstrap
positive grant verified functional). B67: full chain 0024 →
E-seed → 0035 up, downgrade 0024, re-up 0035 PASS both engines.
Evidence: `gate5/MIGRATION_VERIFICATION.md` (checkpoint §39.65,
§39.69). **Remote-tree state (V3.2):** stale remote files
`0033_storage_footprint.py` / `0034_e_s1_contract.py` were deleted
(`c981a814`, `2fbe7437`); verify_tree @ `2fbe7437` confirms both
absent and `0033_lone_reservation_token` / `0034_poll_anchor` /
`0035_reconcile_sweep` present — the remote tree is a runnable
chain. Migration `0036_retry_after_quarantine` (B77, provisional)
rides the B75–B78 preservation batch.
Full-chain verification on the integrated lineage is §1C.6.
Alembic: explicit revisions only, never bare
`alembic upgrade head`.

**Role-privilege verification (B58/B59).** Per-role revokes in
0026/0027/0030 are existence-guarded (`pg_roles` checks), so the
chain applies under either role-creation order. Verified B59 on
disposable PG16 + PG17 (chain to `0033_lone_reservation_token`,
E S-1 tables seeded from E 0025 DDL): effective privileges via
`has_table_privilege` are **identical** under roles-first and
roles-after orders, and **none** (no SELECT/INSERT/UPDATE/DELETE)
for `search_reader`, `search_limiter`, `anon` and
`authenticated` on `job_enrichment`, `ingest_generation`,
`ingest_staged_posting`, `rate_domain`, `rate_reservation`,
`storage_budget_state`, `storage_admission_reservation`, `job`
and `job_cluster`. RLS enabled on the B-owned tables
(`job_enrichment`, `ingest_*`, `rate_*`); E S-1 tables carry no
RLS in the seeded DDL (E-owned posture). Positive grants
(e.g. `search_reader` SELECT on search-visible tables) come from
the F bootstrap / operator patch, not the B chain, and are
verified at integration. B59 found and fixed one defect:
0030's per-role revokes were unguarded (chain failed roles-absent
before B59); 0021/0022/0026/0027 were already guarded.

**S1 guard.** Stays at 247 in the workflow. The DB collection grew
247 → 262 → 263 → 277 → 288 (B15/B14/B20 era) and further with
B35/B36/B37/B48/B49 suites (test counts in the handoff §5). The
guard change is an operator-owned patch at integration, re-measured
cumulatively **once** on the integrated candidate — never summed
from per-track counts (D's candidate guard is 383; never reuse
277).

**Budgets and defaults (unchanged).** 400 MiB database budget
binding (340 MiB usable for lone admission); production defaults
NullPool, pre-ping ON, read retries 0; deny-by-default; exact
search semantics; filtering/ordering/pagination in PostgreSQL;
incomplete extraction closes nothing; mass-closure guard and claim
fencing preserved. Task budget 15 s, reserve ceiling 12 s, segment
memory 64 MB, S ≤ 500 (§2).

**PERF register (summary; full register in handoff §4; cumulative
acceptance matrix in `ACCEPTANCE_MATRIX.md`).**
PERF-2026-12-07-06/-07/-08 OPEN (local closures supported;
integrated + hosted outstanding). PERF-2026-12-08-01 root cause
verified, fixed by V3fix. PERF-2026-12-08-02/-03/-04 fixed locally
(-04 closure equivalence closed locally by B65's C-4 guard parity);
close on D's integrated re-runs (G6/G7/G8). PERF-2026-12-10-01…09
fixed locally (B65 -01…-05, B64 -06…-09), each reproduced pre-fix
with regression tests PG16+PG17; integrated verification
outstanding for all. ERR-D-2026-183 (D-owned contention
wall-clock flakes) remains open until integrated CI disposition.
B35 dedup-phase contention ratios (1.52–1.63) remain open until
the controlled-load integrated run (§2C.3). `note_rate_limited`
Retry-After policy decided 2026-12-10 and implemented (B77,
PERF-2026-12-10-15): fail-closed quarantine beyond 86,400 s, no
silent truncation (§1); integrated cross-worker re-verification
outstanding.

**Unified candidate (B67/B68).** B60 (pollcaps), B61 (sweep),
B53 (partitioned reserve), B64 (storage lifecycle) and B65
(correctness sweep) are merged into one candidate on
`ji-2026-12-08-01-gate5` (B68 `d7960d77`; migration renumbering
0034/0035 per the table above). Targeted suites on the merged
tree: PG16 33/33; PG17 32/33 in batch + partitioned-25k solo
PASS (asyncpg COMMIT `TimeoutError` under sibling load — the
B42 environmental flake class; re-verify at the integration gate
under controlled load). B69 runs the full unified regression
against this candidate; B70 (this publication) records it.
**V3.1 update:** Workstream F completed the full regression on
the repaired candidate (B73 `3492041`): 1,854 tests (1,434
offline + 420 DB); offline 1,434/1,434; DB 418/420 PG16 +
418/420 PG17 (4 timing failures solo-passed with mechanisms
recorded; controlled-load re-verification at the integration
gate); PERF-2026-12-10-10…13 fixed and re-verified.

**Authorization boundaries.** This publication authorizes no hosted
mutation, hosted migration, extraction activation, publication
approval, integration merge, deployment, frontend implementation,
or modification of `main`. Hosted production remains revision
0021, 152 jobs, extraction off.

---

## 9. Versioning

- This is **Gate 5 contracts v3** (2026-12-10). Consumers pin
  behaviour to this version; §7 matrix results are reported
  against it. V2 (`30b7a817…`) is superseded and retained for
  audit; do not pin V2. V1 (`e2c78dae…`) remains superseded by V2.
- **Supersession record:** V1 (B56+B57) → V2 (B59: B54/B55/B57/
  B58 reconciliation, lock-order + privilege verification) → V3
  (B70: B60 poll-token semantics, B61 sweep + pricing, B53
  experimental `R_part` contract with adoption PENDING, B64
  -06…-09 + E D-E-37 resident parity, B65 -01…-05, migration
  allocation 0026–0035, unified candidate B68).
- **V3.1 (B74, 2026-12-10):** final candidate B73 `3492041`;
  PERF-2026-12-10-10…13 deltas; acceptance matrix 46 rows.
  Consumers pin V3.1.
- **V3.2 (B78, 2026-12-10):** Uzair acceptance decisions —
  Retry-After fail-closed quarantine (§1, B77, migration 0036
  provisional); B53 approved as preserved experimental research
  only, adoption NOT approved (§2B/§4B prerequisites); B76
  restart-spacing harness-basis verdict (PERF-2026-12-10-14);
  B60–B74 preservation + deletions landed @ `2fbe7437`; matrix
  31 PASS local / 11 PARTIAL / 1 BLOCKED / 3 NOT MEASURED /
  0 FAIL classifications (distinct from the four retained
  regression timing failures). Consumers pin **V3.2**; V3.1 is
  superseded by this amendment.
- Amendments land as v3.x (additive clarifications) or v4
  (behaviour changes: partitioned-reserve adoption on approval,
  cap encodings, threshold or coefficient changes — each
  requiring its own approval where §1–§6 say so). Supersessions
  are stated visibly in the new version; v3 is the Step 6
  baseline until superseded.
- Evidence pointers: `docs/track-b-evidence-2026-12-08/`
  (`gate2/`, `gate2b/`, `gate2b-spacing/`, `gate2b-wal/`,
  `gate2b-wal-opt/`, `gate3-profiling/`, `gate3-opa/`,
  `gate3-phased/`, `gate4/`, `gate5/`, `gate1b-quota-research/`,
  `step6-perf-rerun/`), `ACCEPTANCE_MATRIX.md` (same directory),
  and `integration/evidence/distributed-limiter-2026-12-08/`
  (gate0, gate1a, gate1b, gate3). Running record:
  `IMPLEMENTATION_CHECKPOINT.md` §39 (§39.71 records this
  publication).
