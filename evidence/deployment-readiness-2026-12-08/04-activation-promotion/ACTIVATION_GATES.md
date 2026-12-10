> **ERRATA (2026-12-08, JI-PROMPT-2026-12-08-06 WS-F, F-R01):**
> G-A "blocked — S1 not measured" below is **superseded**: S1 run
> 47900828363 passed both legs at `e17b5633…`; G-A is **pass**
> (see `GATE_A_SUPERSESSION.md`). The G-D line "kill-switch test
> not measured" is likewise superseded: WS-D ran 48 checks
> (caches + concurrent extraction pass; search/detail/cursors/
> republication partial — production wiring blocked, SEC-26/27;
> Phase 2 WS-A re-runs wired). All other gate statuses stand.
> Original text preserved.

# Activation gates — extraction activation checklist (Track F WS-E, JI-PROMPT-2026-12-08-04)

**Status: checklist prepared; extraction activation not measured and
not authorized.** Every gate below must reach **pass** on evidence
measured against the final integrated release candidate (RC) before
Uzair's activation decision (U-04) can be taken. A gate whose
evidence was measured against an earlier baseline is **partial** and
must be revalidated against the RC (amendment 3).

Status words used here, and only these: pass / fail / partial /
estimated / not measured / blocked.

Baselines (amendment 3): initial preparation baseline
(`15754f5…`/`e715be2…` + operator `e17b5633…`) → PERF-preserved CI
baseline (`e17b5633…` + fresh S1 green) → final integrated RC
(sibling change sets landed + S1 green at that SHA) → deployed
revision (hosted revision + deployment SHA at activation time).
Gates bind to the RC; activation executes on the deployed revision
only if it equals the RC.

## Gate summary

| Gate | Owner | Status today | Consuming decision |
|---|---|---|---|
| G-A Baseline pin | Track A (preservation/CI) | **blocked** — S1 at `e17b5633…` not measured | All later gates |
| G-B Limiter + persistence + enrichment dispositions | Track B (-01) | **blocked** — PERF-2026-12-07-06 open; Gate 1 evidence not measured | U-04 activation |
| G-C Storage capacity gate | Track E (-02) | **blocked** — policy approved; implementation/evidence pending Gate 0 | U-04 activation |
| G-D Publication readiness | Track F WS-D + Uzair (U-03) | **blocked** — kill-switch test not measured; zero approvals | U-04 activation |
| G-E Hosted schema applied | Track F WS-B pack + Uzair approval | **blocked** — pack prepared; execution not authorized | U-04 activation |
| G-F Security gate | Track F WS-C + Uzair (U-08/U-15) | **partial** — B3/B4 characterized (measured scope); dispositions open | U-04 activation, promotion |
| G-G Activation execution + soak | Track F + Uzair (U-04) | **blocked** — gates G-A…G-F open | Activation itself |

## G-A — Baseline pin

- **Evidence required:** fresh S1 run at `e17b5633…` (or successor
  pin) with both PG16 and PG17 legs fully green, DB collection 247
  asserted, tested SHA == pin, `main` untouched, zero deployments
  for the pin SHA; pin recorded in the checkpoint. Dispatch alone
  is not evidence. For the RC: the same S1 evidence at the RC SHA
  after sibling integration.
- **Status today: blocked.** Preservation push landed `e715be2…`
  (32/32 blobs, pass); operator patch landed `e17b5633…` (exactly
  one workflow file, guard 239→247, blob `3351624a…`, zero Vercel
  deployments — pass). Fresh S1 dispatch is Uzair's UI action;
  result **not measured**.
- **Unblocking evidence:** S1 run record (run id, both legs green)
  at the pin. Every later gate's evidence must name the pin/RC it
  was measured against; drift from the pin blocks affected
  baseline-dependent conclusions only — unrelated offline
  preparation continues.

## G-B — Track B dispositions (limiter, persistence deadline, enrichment)

Owner: Track B (-01, approved with M22–M29). Track F consumes the
dispositions; it does not implement competing changes.

### G-B1 — Distributed limiter (PERF-2026-12-07-06, activation blocker)

- **Acceptance criterion (amendment 8):** the accepted disposition
  must demonstrate that **aggregate requests across all permitted
  workers remain within the authorized source limits** — per rate
  domain (M17/M24 domain table), under the maximum permitted worker
  count, including retries and detail fetches. A per-process
  measurement never satisfies this criterion.
- **Evidence Track B must supply, by disposition type:**
  - *Shared PostgreSQL limiter:* multi-domain reservation
    mathematics (M24: reservations admitted by PostgreSQL satisfy
    the domain bounds — provable in-database, M28); Gate 1A
    prototype measurements for per-request reservations and the
    alternative mechanism, costed against Supabase constraints
    (M18: DB write cost per reservation at benchmark load,
    connection budget interaction with the B4 session pool);
    fail-closed behaviour when coordination state is unavailable
    (never an unbounded local fallback); aggregate-rate proof:
    N workers × worst-case request pattern stays within each
    domain's authorized rate, measured on disposable PG16+PG17.
  - *Bounded concurrency (per-source exclusion):* proof that claim
    fencing admits at most the bounded number of concurrent tasks
    per rate domain (including stale-claim and retry paths);
    throughput ceiling measured against the few-second update
    objective using the M22 latency definitions (detection latency
    vs visibility latency stated separately); aggregate rate =
    bounded concurrency × per-task rate, shown within authorized
    limits per domain.
  - *Per-source acceptance:* a record per source citing the
    upstream terms/rate policy evidence (M17) showing the
    aggregate rate at the bounded worker count is within the
    upstream-authorized limit. Acceptance **never bypasses**
    upstream restrictions: where terms are silent or stricter than
    the aggregate, acceptance is not available for that source and
    one of the two mechanisms above is required. Robots-gated
    sources (Zoho, UltiPro, Paycom, SmartRecruiters API host) stay
    disabled until Uzair's robots policy decision, regardless of
    limiter disposition.
- **Status today: blocked.** Exceedance by multiple workers is
  demonstrated (measured defect); rate domains not yet defined;
  Gate 1A/1B evidence **not measured**.

### G-B2 — Mandatory persistence vs task deadline (large boards)

- **Evidence required:** persistence cost model (board size,
  description bytes, normalization/dedup, closure) with the
  reserve derived from it (M8); durable staged persistence (M27:
  chunked flushes with durable commits — not one long transaction
  with extra flushes) preserving "incomplete extraction closes
  nothing" and mass-closure guards; large-board measurement
  (≥5,000-posting board class; the Figma 140-posting 0.737 s
  persistence-initial result does not settle it — a linear
  extrapolation to ≈29 s at 5,000 postings is **estimated** from
  that single point and must be replaced by measurement).
- **Status today: blocked.** Overrun mechanism code-confirmed;
  magnitude **not measured**.

### G-B3 — Deferred-enrichment convergence

- **Evidence required:** enrichment state stored per posting
  (M26 freshness/invalidation: listing change, detail change,
  freshness-horizon expiry, operator re-enqueue, closed-job
  termination — each transition test-proven); idempotent
  follow-up tasks with per-source caps respecting 429/Retry-After;
  convergence proof under production-shaped conditions (shared
  enrichment budget, deadline-derived budgets, transient failures,
  fairness vs refresh tasks) with stated capacity/arrival
  assumptions — a controlled best case alone is **partial**.
- **Status today: blocked.** Starvation is structural
  (code-confirmed: eligibility ignores stored state);
  time-to-full-enrichment **not measured**.

## G-C — Track E storage gate (amendment 7)

Owner: Track E (-02, Option A approved as amended). Track F
references Track E's thresholds as Track E-owned; this checklist
does not finalize provisional warning thresholds.

- **Approved capacity policy (U-10a–e, approved 2026-12-08):**
  closed-job horizons 90 d (approved sources) / 30 d (unapproved);
  +509 promotion result-set change accepted gated on W1–W17 rerun;
  tombstones 3 years then field-shed; tombstone-only quota
  deferral with hot 2× / warm 1× / cool 0.5× / dormant 0.25×
  multipliers; queue/log retention 30 d, `fetch_run` per the
  stale-dependency rule. Interim skill reserve 174–182 B/job +
  3–6 MiB fixed (**estimated**, Track C M18 basis) until the
  realized measurement replaces it; 400 MiB budget binding.
- **Evidence required before activation:**
  1. Admission accounting concurrency-safe (S-1): in-flight writes
     charged against the budget (admitted-but-not-persisted and
     persisted-but-not-yet-reflected bytes), atomic reservation
     ledger with expiry for dead workers, fail-closed (defer,
     never admit) on unavailable/stale accounting state,
     reconciliation against measured relation sizes with drift
     reported. Tests: concurrent-admission race, reservation
     expiry, stale-accounting fail-closed, reconciliation drift.
  2. Capacity monitoring live: size-cache (`pg_database_size` +
     per-relation) feeding scheduler budget gates and alerts;
     hosted quota accounting confirmed (whether WAL/backup bytes
     count against the tier quota — **not measured** today).
  3. Retention safeguards: batched bounded resumable eviction
     (500–1,000 rows/txn) with per-batch timing measured; tombstone
     lookup in the same change set as eviction (repost-rejoin
     proven); tombstone sub-budget with pressure review (S-2:
     automatic responses limited to field-shedding and
     admission-side tightening; horizon shortening only on
     reported measured evidence); deferred postings reconsidered
     only on re-presentation in a complete listing (S-4).
  4. Emergency-stop behaviour, specified and tested: what stops
     (admission deferral first, claim-time deferral second,
     extraction pause third), at what measured trigger (Track
     E-owned thresholds — T-S1/T-S2 class triggers as finalized by
     Track E, referenced here, not set here), triggered by what
     (scheduler gate on the size-cache signal; operator action as
     the manual path), and what never stops (search reads,
     closure evidence integrity, tombstone retention of unexpired
     `closed_evicted` rows without review). Claim-time deferral
     (Gate C) is specified jointly with Track B's claim changes —
     one claim-SQL change, jointly specified.
- **Status today: blocked.** Policy approved (pass as a decision);
  P2+U-09 rehearsal and schema implementation wait on Gate 0;
  batched-eviction timing, real-`fetch_run` lifecycle, λ/L inflow
  parameters and hosted quota accounting **not measured**. Hosted
  corpus is 152 jobs — storage pressure today: pass (no pressure);
  the gate exists so inflow never arrives before the policy is
  test-proven.

## G-D — Publication readiness

- **Evidence required:** WS-D kill-switch verification **pass**
  across the amendment-6 surface (search results, direct detail
  endpoints, existing cursors, applicable caches, concurrent
  extraction, accidental republication — each measured on
  disposable infrastructure; resume-matching exposure added after
  Track C integration, recorded as pending until then); per-source
  evidence packs complete (identity, ToS/attribution, robots/rate
  posture, URL policy, data-quality sample, monitoring readiness);
  Uzair's per-source U-03 approvals recorded through the 0022
  mechanism (hosted recording exists only after G-E).
- **Status today: blocked.** Greenhouse packs prepared (partial);
  kill-switch test **not measured**; ToS/robots review outstanding;
  approvals zero. No blanket approvals: each source key is approved
  by name or not at all.

## G-E — Hosted schema applied

- **Evidence required:** WS-B hosted-schema pack executed under its
  own named approval: fresh verified backup of the pre-change
  hosted state + restore drill pass (timed RTO recorded), hosted
  0022–0024 applied, post-change verification (identity MD5s,
  counts, deny-by-default intact, Data API exposure 0, privilege
  matrix + 42501 negatives re-proven hosted, sources still
  disabled, extraction still off). Post-0024 migrations from
  Tracks E/C/B (DEP-F-03) extend the same pack discipline under
  the central migration reservation (0025 = Track E schema first;
  later schemas renumber onto the actual head) — each hosted
  application is its own approval.
- **Status today: blocked.** Hosted at 0021 (measured); pack
  prepared by WS-B; execution not authorized. Downgrade is not the
  hosted rollback path — restore from the verified backup is.

## G-F — Security gate

- **Evidence required:** B3 disposition closed one of two ways —
  SSL Enforcement enabled with per-segment TLS verification
  (application→pooler, pooler→database, direct connections each
  measured; configuration alone never claims end-to-end encryption
  — amendment 5) or Uzair's signed acceptance of the plaintext
  pooler→DB leg with the limitation recorded; B4 disposition
  (hosted >15-concurrent exhaustion probe measured, or recorded
  acceptance with the measured G7 scope stated); credential
  hardening (U-15: minimal operational role replacing `postgres`
  in the operational env, with negative tests) or recorded
  acceptance of the exception; WS-C security findings register
  with every critical finding closed or explicitly accepted by
  Uzair; credential inventory re-verified (bypass count 0, env
  names/scopes only).
- **Status today: partial.** B3 characterized: client→pooler
  verify-full pass (measured hosted); pooler→DB plaintext fail as
  a limitation (measured, recorded — not a pass). B4: adequate at
  G7 load (measured: peak 2/15); exhaustion **not measured**.
  U-15 hardening not implemented. Register: WS-C owns; criticals
  status consumed from WS-C at gate time.

## G-G — Activation execution sequence (only after G-A…G-F pass)

Sequencing rule (DEP-C-18 / D-8): skill extraction precedes initial
full-extraction activation — either Track C's extraction hook is
integrated in the RC, or Uzair records an explicit sequencing
decision to activate search-only extraction first with skill
backfill bounded and measured. Silence is not a sequencing
decision.

1. **Preconditions re-verified at execution:** deployed revision ==
   RC; G-A…G-F evidence re-read against the RC; fresh logical
   backup immediately before activation; monitoring minimum live
   (PROMOTION_DECISION_SHEET § monitoring); storage size-cache
   signal healthy.
2. **Switches, in order:** set `JOBINDEX_CRON_SECRET` (operator-
   entered, never in chat/Git/evidence) → set
   `JOBINDEX_REAL_EXTRACTION=1` → enable scheduler (pg_cron
   primary per standing decision; Vercel Cron only if the
   secret-name bridge is measured working — currently **not
   measured**, verify before relying on it). Each flip is recorded
   with timestamp and verifier.
3. **First-batch bounds:** first activation batch limited to the
   U-03-approved sources only (expected: hosted Greenhouse sources
   figma/boulevard class), one source at a time, bounded worker
   already enforced by G-B disposition; per-source monitoring
   watched live (fetch runs, closure counts, limiter bucket
   behaviour, DB size delta per batch).
4. **Positive verification:** hosted positive-path checks per
   source (search hit, detail, sources listing, attribution +
   original apply URLs, no unapproved-source leakage), limiter
   spot check (60→429 on one persistent connection), error-leak
   scan clean.
5. **Soak criteria:** ≥7 days at first-batch scope with: zero
   unapproved exposure; per-source failure streaks <3 sustained;
   DB size within Track E triggers; enrichment convergence
   counters moving (deferred count decreasing across runs, no
   starvation tail growth); limiter aggregate within authorized
   limits (G-B evidence re-observed hosted). Expansion batches
   (H4) each repeat steps 3–5 per batch.
6. **Abort / rollback mapping (Phase H A0–A8, adapted):**

| Trigger | Response | Resulting state |
|---|---|---|
| A0 — RC/drift mismatch at execution | Stop; report drift; re-plan under a new prompt | Hosted state untouched |
| A1 — zero U-03 approvals at activation time | Halt activation; promotion-without-publication only via explicit U-07 variant | Deny-by-default preserved |
| A2 — first-batch failure | `REAL_EXTRACTION=0`, unset `CRON_SECRET` (fail-closed 503); de-publish source; DB restore from pre-activation backup only if data integrity is in doubt | Preview back to pre-activation posture |
| A3 — unapproved exposure (hard fail) | De-publish offending source immediately (kill-switch, G-D); halt expansion; fix under new prompt | Public surface safe; activation paused |
| A4 — per-source batch failure | Per-source pause/de-publish; other sources continue | Blast radius = one source |
| A5 — benchmark fail under U-06 option (a) | Promotion blocked; optimization exits to its own measured-evidence prompt | Staging state preserved |
| A6 — restore spot-check fail | Promotion blocked; backup procedure fixed and re-proven before promotion | No promotion on unproven recovery |
| A7 — promotion smoke fail | Redeploy prior production/Preview SHA; DB untouched unless restore invoked | Production = previous known-good |
| A8 — soak incident | Per-source de-publish first; full extraction kill-switch second; deployment rollback third | Graduated response, cheapest first |

- **Status today: blocked.** Sequence specified; execution
  requires U-04 approval after G-A…G-F pass on RC evidence.

## Consuming decisions (each its own named approval)

U-04 extraction activation (after G-A…G-F) · per-source U-03
approvals (G-D) · hosted schema application (G-E) · U-08 SSL
Enforcement or signed B3 acceptance (G-F) · U-15 credential
hardening or recorded acceptance (G-F) · robots policy for Zoho,
UltiPro, Paycom, SmartRecruiters API host (G-B1/G-D) · Comeet
publisher token (source stays blocked/fail-closed without it) ·
D-8 sequencing decision if Track C extraction is not in the RC
(G-G).

Skipped/not checked: no hosted state was read or changed for this
checklist; gate statuses rest on checkpoint/packet evidence cited
per gate. Track B/E/C evidence is consumed, not re-measured here —
their gate records are the authority at activation time. Risk:
gates measured against the preparation baseline will read partial
at RC time until revalidated; the checklist prices that
revalidation instead of hiding it.
