# Enrichment follow-up contract v1 (JI-PROMPT-2026-12-08-01 Gate 4)

Version: 1.0 — 2026-12-08. Supersedes ENRICHMENT_FOLLOWUP_CONTRACT_DRAFT.md
(Gate 1B). Status: contract finalized + prototype-verified on disposable
PG16 (see REPORT.md); production wiring lands with Gate 2 limiter
integration; no hosted behaviour is claimed. Consumers: Track C (-05,
DEP-C-32/33 inputs, extraction hook ordering), Track D (-03 connectors,
detail-fetch eligibility + DEP-C-16 declarations), Track E (S-4
exactly-once via job_origin_identity). Closes the design half of
PERF-2026-12-07-08; closure at code/CI level requires the conformance
tests in §9 passing in the integrated suite.

## 1. Task kind and idempotency

- Task kind: `enrichment_followup` on `serverless_task_queue`.
- Enqueued **immediately** when a listing run observes an eligible posting
  lacking required detail fields — never deferred to the next listing
  cycle (Gate 1B D3).
- Idempotency key: `(job_origin_identity, detail_revision)`. Duplicate
  enqueue is a no-op (unique constraint + `ON CONFLICT DO NOTHING`).
  A freshness re-trigger increments `detail_revision` (or appends a
  cycle qualifier), so re-enrichment is a new task, not a duplicate.
- Payload: `{job_origin_identity, source_id, detail_revision,
  trigger}` where trigger ∈ {initial, detail_change, freshness_expiry,
  reprocessing, source_reactivation}.
- Claims use the same claim/fencing path as listing tasks
  (`claim_batch`, claim_token fencing, stale reclaim). A worker that
  loses its fence must not write detail fields (`LostFence` is terminal
  for that attempt, never retried in-place).

## 2. Eligibility states and transitions

Per posting, exactly one state:

| State | Meaning | Eligible |
|---|---|---|
| `needs_detail` | Required detail fields missing | yes |
| `enriched` | Detail present and fresh | no |
| `stale_detail` | Detail present but invalidated (§3) | yes |
| `detail_unavailable_transient` | Last fetch failed transiently | after backoff |
| `detail_unavailable_permanent` | Fetch failed permanently / attempts exhausted | no (until §3 trigger) |
| `closed` | Posting closed | no; enrichment stops |

Transitions:
- `needs_detail`/`stale_detail` --fetch ok--> `enriched`
  (records `enriched_at`, `detail_revision`).
- eligible --transient failure--> `detail_unavailable_transient`
  (attempts+1, `next_eligible_at = now + backoff`, §6).
- eligible --permanent failure OR attempts = max--> 
  `detail_unavailable_permanent` (terminal for this revision).
- `enriched` --§3 trigger--> `stale_detail` (attempts reset to 0,
  trigger recorded).
- any --closure observed--> `closed` (pending follow-ups cancelled;
  tombstone/retention rules are Track E's, unchanged).
- `detail_unavailable_permanent` --source re-activation / authorized
  reprocessing--> `stale_detail`.

Every transition records its trigger and timestamp; there are no silent
re-enrichment loops: attempts are bounded, backoff is mandatory, and
terminal states require an explicit §3 trigger to leave.

## 3. Freshness / invalidation triggers (M26)

1. **Detail-only change**: listing hash stable, detail hash changed on a
   later listing observation.
2. **Freshness expiry**: `enriched_at` older than the platform's
   configurable freshness window (default proposed: 7 days; per-platform
   override in the quota-domain registry). Expiry is evaluated at
   listing-observation time, not by a separate sweeper.
3. **Authorized reprocessing**: operator/decision-driven (e.g. parser
   fix); scoped by platform/source/revision and recorded.
4. **Source re-activation after closure**: posting reappears open;
   prior permanent-failure state does not carry over.

The freshness fraction **f** (share of enriched postings going stale per
listing cycle) is published per change-rate assumption in REPORT.md
(DEP-C-33 input); C's stability condition λ < S_skill(1−f) consumes it.

## 4. Budgets

- **Per-run detail budget: 20 fetches per source per listing run**
  (Track C D-5; hard cap, not a target). A run that exhausts its budget
  leaves remaining postings eligible; the next run continues — budgets
  bound latency, never correctness.
- Per-source follow-up cap per window: bounded by the source's quota
  domains (§7); no separate numeric cap in v1.
- Wall-clock: follow-up fetches run inside the task deadline under the
  persistence reserve (reserve value itself is Gate 3 Step 2, not set
  here). A budget/deadline stop is resumable: unattempted postings stay
  eligible with attempts unchanged.
- Budget accounting counts **fetches attempted**, including transient
  failures; a permanent failure also consumes budget (it was a real
  upstream request).

## 5. Fairness and starvation prevention

- Claim order across sources: **aging first** (a follow-up waiting
  longer than the aging window — v1: 30 s, matching the limiter's
  `AGING_WINDOW_S` — outranks all non-aged work), then **round-robin**
  (source with fewest lifetime admissions first), then FIFO within a
  source.
- Bounded-wait sketch: with S sources sharing a platform domain of
  service rate μ, round-robin guarantees each source ≥ μ/S admissions
  per unit time while it has eligible work; aging caps any single
  task's wait at (aging window + one round-robin round). A large board
  therefore cannot indefinitely defer a small source: worst-case small-
  source wait is bounded by its own queue length × S/μ, independent of
  the large board's size. (Prototype evidence: REPORT.md scenario B.)
- Per-source claim exclusion (one in-flight task per source, M5) is
  preserved: fairness operates across sources, never by parallelizing
  one source beyond its claim.

## 6. Retries and convergence

- Transient failures (429/5xx/timeout/connection): bounded attempts,
  **max 4 per detail_revision** (v1), exponential backoff base 30 s
  production (prototype used 0.5 s scaled), jitter required in
  production wiring.
- Permanent failures (404/gone/auth-wall/robots-denied): terminal for
  the revision; no retry until a §3 trigger.
- Convergence condition: enrichment converges iff aggregate eligible
  arrival rate λ (new + stale per unit time) < effective service rate
  μ_eff = min(platform domain rate, Σ per-source budget rate), with
  retry load included: λ·(1 + p_t/(1−p_t)) < μ_eff for transient rate
  p_t. Under the 0.5 rps platform default and 20/run budgets, the
  throughput model (Gate 1B) already showed enrichment demand binds:
  97% eligibility overloads 11 platforms at 9,000 tenants (ρ 1.33).
  When λ ≥ μ_eff the system does not diverge silently: budgets keep
  listing traffic intact, backlogs age visibly, and the remedy is
  demand reduction (listing-carried descriptions, longer freshness
  windows) or evidenced quota increases — never budget overrun.
- Every eligible posting reaches `enriched` or a terminal state in
  finite attempts; unbounded retry is a contract violation.

## 7. Limiter interaction

- Every enrichment fetch admits through the distributed limiter against
  the same source/host/platform/shared domains as listing traffic
  (Gate 1B selection). Enrichment has **no separate quota** and no
  priority over listing requests within a domain; fairness (§5)
  orders enrichment tasks among themselves, the limiter orders
  admissions across all request kinds.
- 429 responses feed the shared domain cooldown (Gate 2 behaviour);
  a cooldown defers enrichment exactly like listing traffic.
- Redirects and retries re-enter admission against the actual request
  host (Gate 2 Decision 4 verification applies).
- Hosted request counts: enrichment fetches are ordinary upstream
  requests for quota/robots purposes; publication approval gates
  apply unchanged.

## 8. Failure taxonomy

| Class | Examples | State | Retry |
|---|---|---|---|
| transient | 429, 5xx, timeout, conn reset | `detail_unavailable_transient` | bounded, backoff |
| permanent | 404, 410, auth wall, robots denial | `detail_unavailable_permanent` | only via §3 trigger |
| budget stop | run budget / deadline exhausted | unchanged (stays eligible) | next run |
| fence loss | claim reclaimed mid-fetch | unchanged | new claim; no write |
| parse failure | 200 but unparseable detail | transient-class, attempts counted | bounded; parser fix = reprocessing trigger |

## 9. Conformance tests (Tracks C/D bind to these)

1. Idempotent enqueue: duplicate (identity, revision) enqueue is a no-op.
2. Immediate follow-up: eligible posting observed in a listing run has
   a claimable follow-up before the next listing cycle.
3. Budget: a run performs ≤20 detail fetches per source; the 21st
   eligible posting remains eligible with attempts unchanged.
4. Starvation: 1 large board + ≥5 small sources on one platform
   domain — every small source's first enrichment completes before the
   large board's queue drains (bounded wait, §5).
5. Retry bound: persistent transient failure reaches
   `detail_unavailable_permanent` at max attempts; no further fetches.
6. Permanent failure: 404-class response → terminal immediately.
7. Freshness: detail-only change and freshness expiry each move
   `enriched` → `stale_detail` exactly once per trigger; re-enrichment
   restores `enriched` with a new revision.
8. Closed jobs: closure cancels pending follow-ups; no fetch after
   closure.
9. Fencing: a worker whose claim is reclaimed mid-fetch writes nothing.
10. Limiter: enrichment fetches appear in domain admission accounting;
    a domain cooldown defers enrichment and listing identically.
11. Convergence: under λ < μ_eff, a Figma-like board (≥95% eligible)
    reaches all-terminal-or-enriched within the stated cycle bound.

## 10. Versioning

v1.0 (2026-12-08). Changes require a version bump + conformance-test
update; Tracks C/D pin to a version. Open items for v1.1: production
backoff base/jitter values, per-platform freshness windows (U-03
evidence), f measured on real change rates (post-beta).
