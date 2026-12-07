# Approved prompt JI-PROMPT-2026-12-08-01 — complete text (preserved verbatim)

Approval: Uzair approved the revised prompt with mandatory amendments M22–M29 on 2026-12-08 01:02 IST. Source review: jobindex-distributed-limiter-review-2026-12-08.md (SHA-256 a3a2e59a… at B1; §1 Gate 0 state updated after approval). This file preserves §3 (mandatory corrections M1–M21, revision additions, approval amendments M22–M29) and §6 (final prompt) verbatim so the approved scope survives independent of workspace paths.

## 3. Mandatory corrections for any implementation prompt

- **M1 — Unique prompt IDs.** Adopt the renumbered registry above (-01 this track,
  -02 storage, -03 Remaining 67, -04 deployment, -05 resume matching). *Accept:* every
  approval names exactly one prompt. *Reject:* an approval of "-01" or "-02" stays
  ambiguous across chats and the gate's purpose (named-prompt approval) is defeated.
  **Accepted by Uzair 2026-12-08.**
- **M2 — Gate 0 sequencing.** No code changes before the -06 preservation push is
  pinned (32/32 blobs, ancestry, main untouched) and fresh S1 is green on PG16+PG17
  at collection 247. This track re-verifies the pin itself; it does not duplicate the
  main-chat push flow. *Reject:* limiter work builds on an unpinned baseline and any
  later -06 correction forces rework or a second preservation cycle.
- **M3 — Define the rate domain before choosing the mechanism.** The design must state
  which aggregates are guaranteed — per source, per host, per platform — against the
  terms each publication review (U-03) will certify, noting all tenants of a platform
  share one API host. A per-source-only guarantee must be labelled as such and cannot
  be presented as platform-terms compliance. *Reject:* the fix closes the registered
  blocker on paper while the platform-level aggregate stays unbounded at 8,000–10,000
  tenants.
- **M4 — Throughput model before mechanism choice, measured not asserted.** Model
  refresh-cycle time and per-tenant detection latency for each candidate (shared
  reservation bucket; bounded concurrency incl. platform-serial; per-source
  acceptance at bounded W) using Phase H board/page distributions and the refresh
  tiers, against the few-second update objective (website refresh vs DB visibility vs
  scheduler frequency vs upstream detection latency kept distinct). The objective is
  not permanently downgraded on estimates alone; where a candidate cannot meet it,
  the model states the measured ceiling and Uzair decides. *Reject:* mechanism chosen
  on elegance, ceiling discovered at activation.
- **M5 — Fix the generic claim's source-token overwrite.** Any bounded-concurrency
  element must claim at most one live task per source (batch-internal dedup + live-
  claim exclusion + source-row locking, following the strategy claim's pattern), and
  stale reclaim must clear the source claim atomically so a crashed worker cannot
  block a source forever or leave two holders. Two-worker adversarial tests must prove
  same-source exclusion. *Reject:* "bounded concurrency" remains a claim the SQL does
  not enforce — the exact failure mode of the current unconditional token overwrite.
- **M6 — `rate_snapshot` contract preserved or explicitly replaced.** Detail-budget
  derivation consumes live bucket state (`context.rate_snapshot`). A shared limiter
  must expose equivalent state (or a proven replacement derivation) so
  `derive_detail_budget` keeps its deadline guarantees under shared state, with tests.
  *Reject:* enrichment budgets silently derive from stale/local state and the PERF-02
  deadline discipline regresses.
- **M7 — Fail closed, no process-local fallback.** Limiter-backend failure (DB
  unreachable, reservation error) must stop upstream requests for that domain, per the
  search limiter's precedent — never fall back to an unbounded local bucket.
  Reservation semantics must be deadline-aware (a slot beyond the deadline is not
  reserved) and lease-aware (a reservation whose worker dies wastes at most its slot;
  it never double-spends). DB clock is the time authority. *Reject:* the first hosted
  DB hiccup reopens the aggregate-rate exceedance the blocker exists to close.
- **M8 — Persistence cost model measured at scale before any staged-commit design.**
  Disposable-PG16 benchmarks at 140 / 1,500 / 5,000 / 10,000 postings measuring
  listing, persist, closure, dedup and commit separately, incl. the final-task
  closure load and `load_existing` O(board) cost per task. The reserve formula is
  re-derived from these measurements, not extrapolated. *Reject:* staged commits
  designed around the 140-posting Figma point repeat the -06 lesson at larger scale.
- **M9 — Staged persistence preserves the safety invariants.** Any chunking, deadline
  check inside the persist loop, or separate closure task must preserve: incomplete
  extraction closes nothing; mass-closure guard; claim fencing on every completion
  write; idempotent resume from checkpoint; closure eligibility only on a recorded
  completeness proof. A persist-phase deadline stop must leave a resumable state, not
  a partial closure. *Reject:* large boards become fast by weakening the closure
  evidence the whole lifecycle model rests on.
- **M10 — Enrichment convergence by construction.** Eligibility must consult stored
  state (stored description hash / salary presence and a per-posting enrichment
  attempt marker), ordering must rotate by least-recently-attempted (never-attempted
  first), and a complete listing with deadline-deferred details must enqueue a bounded,
  idempotent enrichment follow-up (respecting source backoff and 429/Retry-After)
  instead of waiting for the next refresh. Convergence proof required: every eligible
  posting attempted within a bounded number of runs at a stated rate, demonstrated by
  test/benchmark, with refresh tasks not starved by enrichment follow-ups in claim
  order. *Reject:* deferral counters keep reporting a tail that structurally never
  converges.
- **M11 — One claim-semantics change set with the storage track.** Storage admission
  Gate C (claim-time deferral above 360 MiB) interacts with claim exclusion and
  enrichment follow-ups; the claim SQL is changed once, jointly specified with
  JI-PROMPT-2026-12-08-02, not raced by two prompts. *Reject:* two tracks rewrite
  claim/deferral semantics independently and neither aggregate guarantee stays
  provable.
- **M12 — Hosted boundary unchanged (corrected by M25 to match M20).** Any schema
  need (e.g. a reservation table or enrichment markers) is a local migration
  verified on disposable **PG16 and PG17**, numbered according to actual landing
  order across tracks with **no pre-claimed revision number** (M20, storage
  correction 13). Hosted migrations 0022–0024, hosted extraction, publication
  approvals, Vercel changes and production promotion remain separate decisions;
  this prompt activates nothing. *Reject:* a performance fix smuggles in an
  activation step, or a PG16-only migration claims the PG17 gate it never ran.
- **M13 — Evidence labels stay exact.** Multi-worker exceedance: demonstrated.
  Starvation and persist-overrun mechanisms: code-confirmed. All magnitudes at scale,
  hosted behaviour, and any candidate's throughput ceiling: **not measured** until
  this prompt's benchmarks run. No claim of source-wide enforcement from
  process-local tests. *Reject:* the Figma benchmark gets cited as resolving items it
  never exercised.

### Mandatory corrections added at revision (2026-12-08, Uzair)

- **M14 — Persistent rate enforcement across worker and task boundaries.** Pacing
  state (next-slot / debt state per rate domain) must persist in PostgreSQL so that
  sequential tasks, process restarts and worker handoffs preserve pacing: a new task
  or process inherits the domain's outstanding reservations and cannot spend a fresh
  burst. Per-source single-task claim exclusion (M5) is mandatory but is never
  presented as sufficient for rate correctness on its own. Tests must prove pacing
  across (a) two sequential tasks for one source with a process restart between
  them, (b) a worker handoff mid-window, and (c) a task ending with unspent
  reservations. *Reject:* every restart or task boundary silently resets the bucket
  and the aggregate exceedance returns at exactly the moments serverless workers
  churn most.
- **M15 — Atomic multi-domain admission without partial reservations.** A request
  governed by several domains (e.g. source + host + platform + shared quota) is
  admitted only if **all** domains reserve atomically in one transaction; if any
  domain cannot admit within the deadline, **no** domain's state is consumed. Lock
  acquisition order across domains is fixed and documented (deadlock-free by
  construction), and the all-or-nothing property is proven under concurrent
  multi-domain contention. *Reject:* partial reservations leak capacity in some
  domains while blocking in others, distorting every domain's pacing and making the
  aggregate guarantee unprovable.
- **M16 — Actual HTTP dispatch pacing verification.** Rate correctness is verified
  at the moment of actual HTTP dispatch (send timestamp), not at reservation time
  alone. Required cases: a reservation delayed past its slot (worker stall, GC,
  queueing) must revalidate or re-reserve rather than dispatch late in a burst;
  simultaneous wake-ups of multiple waiters must serialize onto distinct slots, not
  dispatch together; an expired reservation window must be re-reserved under current
  domain state, never treated as a licence to catch up. Verification uses a
  recording synthetic transport asserting inter-dispatch gaps per domain under
  concurrency, delay injection and clock control. *Reject:* reservations are correct
  on paper while real dispatches bunch after every stall — the aggregate the
  upstream actually sees is the dispatch pattern, not the reservation ledger.
- **M17 — Evidence-based quota-domain configuration.** Source, host, platform and
  shared quota domains are configurable per platform from verified upstream policy
  evidence (discovery specs, published limits, terms, robots). No mapping may assume
  one platform = one host = one shared quota. Each platform's domain assignment
  carries its evidence label (verified / documented / assumed-conservative); assumed
  mappings default to the more shared domain until evidence separates them, and the
  publication review (U-03) certifies against the configured domains, not against a
  generic per-source rate. *Reject:* the limiter enforces a domain structure the
  upstream never agreed to, and publication approvals certify the wrong aggregate.
- **M18 — PostgreSQL limiter cost benchmarked against Supabase constraints.** Before
  the shared-coordination design is accepted, measure on disposable PostgreSQL:
  reservation latency (p50/p95/p99) and throughput per domain; contention scaling
  with concurrent workers and domains; connection consumption under the production
  posture (NullPool, pre-ping on, session pooler) including connections held during
  waits (waits must not pin connections); WAL generation per reservation and its
  checkpoint/IO implication; reservation-table storage growth against the binding
  400 MiB budget (state cost in MiB and, where it displaces job storage, jobs
  displaced). Results are reported against Supabase compute/pooler limits as
  measured constraints, not estimates. If measurements reject the first design
  (e.g. one write per request), the fallback (e.g. batched slot leasing with bounded
  lease size, still persistent and fail-closed) is benchmarked the same way and
  presented at the Gate 1 decision point. *Reject:* the limiter becomes the
  bottleneck or the storage problem it was meant to coexist with, discovered at
  activation scale.
- **M19 — Stale, expired or superseded workers cannot initiate new upstream
  requests.** Immediately before each dispatch, the worker must prove it still holds
  the live claim (claim-token fencing) and that its reservation is still valid
  (not expired, not superseded by reclaim). A worker that lost its claim, whose
  lease expired, or whose reservation window lapsed initiates no further requests
  and stops cleanly. Remaining distributed-dispatch limitations are stated
  explicitly in the handoff, including at minimum: a request already dispatched
  cannot be recalled; fencing is proven at dispatch-check time, so the residual
  race window (check-to-send) is bounded and measured, not claimed to be zero;
  upstream-side enforcement (429/Retry-After) remains a backstop, not the primary
  guarantee. *Reject:* a zombie worker keeps spending rate budget after reclaim,
  double-spending against its replacement.
- **M20 — PostgreSQL 16 and 17 compatibility and distributed correctness.** Any
  migration and all distributed-correctness tests (M5, M14–M16, M19) run and pass on
  disposable PostgreSQL 16 **and** 17, including upgrade/downgrade/re-upgrade and
  definition-level parity, matching the S1 matrix standard. Migration numbering
  follows landing order across tracks (storage correction 13): this prompt
  pre-claims no revision number; at creation time it renumbers onto the actual head
  and re-runs the parity checks. *Reject:* correctness proven on one major version
  only, or a competing Alembic head created against the 0024 pin.
- **M21 — Parallel subagent execution, single lead.** Execution uses parallel
  subagents wherever available, coordinated by one lead agent who owns integration,
  evidence labels and the checkpoint. Independent workstreams (limiter, persistence
  benchmarks, enrichment convergence, PG17 compatibility, contract documentation)
  run in parallel; shared surfaces (claim SQL, ingestion persist phase, migration)
  are sequenced by the lead, never raced. If subagent execution is unavailable, the
  lead reports that honestly and proceeds sequentially without claiming parallel
  verification. *Reject:* parallel tracks rewrite shared claim/ingestion semantics
  independently, or sequential work is reported as parallel-verified.

### Mandatory amendments at approval (2026-12-08 01:02 IST, Uzair)

- **M22 — Correct latency definitions.** Five distinct quantities, never conflated:
  *website refresh frequency* — how often the JobIndex website's presented data
  refreshes for a viewer (UI/cache refresh cadence); it is **not** tenant-board
  re-extraction frequency. *Upstream polling frequency* — how often a tenant board
  is re-extracted (polled) upstream. *Scheduler frequency* — how often the
  scheduler dispatches due work. *Upstream detection latency* — time from an
  upstream change to our first observation of it (bounded below by polling
  interval and extraction duration). *Database visibility latency* — time from a
  persistence commit to the change being visible to search reads. Every model,
  benchmark and claim names which quantity it measures. *Reject:* a "few-second
  update" claim that silently substitutes website refresh for detection latency
  promises what polling cannot deliver.
- **M23 — Correct benchmark sequencing.** Gate 1 splits into **Gate 1A** (disposable
  prototypes and coordination cost benchmarks) and **Gate 1B** (domain and
  mechanism selection). Gate 1A prototypes **both** per-request reservations and
  bounded slot leasing on disposable PostgreSQL and benchmarks them (M18 metrics)
  before any permanent implementation is selected. Gate 1B selects domains and
  mechanism from Gate 1A evidence plus the domain table and throughput model, and
  states the numeric bounds the permanent implementation must meet. **Gate 2B
  validates the integrated implementation against those selected bounds** — it is a
  validation gate, not the first measurement. *Reject:* mechanism selected on
  argument, benchmarked only after it is built into every connector.
- **M24 — Correct multi-domain reservation mathematics.** For a request governed by
  domains D1…Dn, compute a **mutually eligible dispatch time**: the earliest time
  at which every domain's pacing state (its rate, burst semantics and outstanding
  reservations) admits the request. Atomically update **every** domain's pacing
  state according to that common time, each domain's individual rate and its burst
  semantics (M15 all-or-nothing preserved). If the common time exceeds the task
  deadline, no domain is updated. Correctness is proven under overlapping quota
  domains (a request counted in several domains, domains sharing members),
  concurrency, rejection, cancellation and delayed dispatch (M16), including that
  no domain's realized dispatch rate exceeds its configured rate and burst bound.
  *Reject:* per-domain slot computation that takes each domain's earliest slot
  independently and dispatches at the max without updating the other domains'
  state to that common time — the domains drift apart and the tightest domain is
  violated by construction.
- **M25 — Remove contradictory migration requirements.** M12 is corrected to match
  M20: disposable PG16 **and** PG17 verification, migration numbering according to
  actual landing order, no pre-claimed revision number. Any other text in this
  prompt implying PG16-only verification or a pre-claimed "next after 0024" number
  is superseded. *Reject:* two gates demanding different verification matrices, so
  either reading can be claimed after the fact.
- **M26 — Enrichment freshness and invalidation.** Listing-content change is not the
  only re-eligibility condition. Eligibility accounts for: detail-only upstream
  changes (detail payload changed while listing is unchanged — detected via stored
  detail hash / upstream detail validators where available); configurable freshness
  expiry (enrichment older than its freshness horizon becomes re-eligible);
  transient failures (retry-eligible with bounded backoff) vs permanent failures
  (terminal until a stated re-eligibility trigger); authorized reprocessing (an
  explicit operator/approval path that re-enqueues enrichment); and closed jobs
  (no enrichment spend on closed postings; closure during enrichment terminates the
  follow-up cleanly). The policy prevents both unlimited retries and permanent
  stale enrichment, and each transition is test-proven. *Reject:* enrichment that
  is fresh forever on paper and stale forever in fact, or a retry loop with no
  terminal state.
- **M27 — Durable staged persistence.** Chunked flushes, durable commits and
  checkpoints are distinguished explicitly: a flush inside an open transaction is
  not durable; only a committed checkpoint survives interruption. Any staged design
  must survive transaction interruption, worker termination and retry, resuming
  from the last durable checkpoint without duplicating or losing observations.
  Overlapping extraction generations are fenced: a newer generation's observations
  supersede an older run's, stale closure proofs cannot close jobs against a newer
  generation, and an older run finishing late cannot overwrite newer observations
  (generation/claim fencing on every staged write and on closure). All existing
  completeness, mass-closure and fencing invariants (M9) are preserved, and
  kill-and-resume tests at each stage boundary prove them. *Reject:* "staged"
  persistence that is one long transaction with extra flushes — the first worker
  kill loses everything and the livelock returns.
- **M28 — Precise distributed-dispatch guarantees.** Three claims are kept separate
  and labelled separately: (1) *database admission correctness* — reservations
  admitted by PostgreSQL satisfy M24's mathematics (provable in-database);
  (2) *observed dispatch pacing* — recorded dispatch timestamps at the transport
  satisfy each domain's rate/burst bounds under the tested conditions (measured);
  (3) *residual check-to-send races* — the window between the pre-dispatch fencing
  check (M19) and the actual send. No guaranteed maximum race window may be
  claimed solely from measurements; measurements report observed distributions,
  and any bound claimed must rest on a mechanism (e.g. reservation validity
  re-checked inside the dispatch path), stated as such. If bounded slot leasing is
  selected: lease invalidation on claim loss, unused-slot return/expiry, shared
  cooldown propagation (a 429/Retry-After in one domain reaches all lease holders
  before further dispatch), and worker termination mid-lease are each verified.
  *Reject:* an observed p99 presented as a guarantee, or leases that keep spending
  after their holder was superseded.
- **M29 — Evidence separation.** Local PostgreSQL measurements, documented Supabase
  resource limits and actual hosted measurements are three different evidence
  classes and are never merged. Local pooler simulations are labelled local
  simulations, never measured hosted behaviour; hosted behaviour remains **not
  measured** until a separately authorized hosted check runs. The Figma convergence
  workload (140 postings, 136/140 deferrals) is reproduced with recorded or
  synthetic fixtures; live upstream requests for benchmarks require separate
  authorization. Every reported number names its class, dataset and environment.
  *Reject:* a local simulation cited at activation time as hosted proof.


## 6. Proposed final prompt — JI-PROMPT-2026-12-08-01 (revised)

> **JI-PROMPT-2026-12-08-01 — Distributed rate limiting (hybrid), large-board
> persistence and enrichment convergence**
>
> **Authorization boundary (read first).** This prompt was **approved by Uzair on
> 2026-12-08 with amendments M22–M29**, authorizing **local implementation,
> disposable database experiments, verification, documentation and local commits in
> the cloud workspace**, inside the gates below. No additional general
> prompt-approval round is required. It does **not** authorize any push: a
> consolidated push to `final-backend-integration` requires a **separate explicit
> approval** at the Gate 5 push gate, naming the verified local HEAD and manifest
> (D8). No pushes, hosted migrations, hosted mutations, extraction activation,
> publication approvals, Vercel changes, production deployment, frontend
> implementation or changes to main are authorized. The Vercel + Supabase-only beta
> architecture, documentation rules — checkpoint and problem register maintained,
> exact evidence labels (M13/M29), **README.md in every new folder and parent
> documentation (cloud, connectors, db and root READMEs) updated in the same change
> set as the code they describe** — and mandatory skill invocations (@ponytail,
> @karpathy-guidelines, @supabase, @supabase_postgres_best_practices — invoked and
> reported honestly, unavailability stated, never falsely claimed) are preserved.
> Execution uses parallel subagents wherever available under one lead coordinator
> (M21); shared claim SQL, ingestion interfaces and migrations are sequenced by the
> lead, never raced across tracks. Progress updates are informational; interrupt
> only for genuine out-of-scope blockers or the named decision gates (Gate 1B
> architecture selection, D6 objective trade-off, Gate 3 operating point, Gate 5
> push). Independent authorized work proceeds in parallel wherever it does not
> violate Gate 0 or another dependency.
>
> **Gate 0 — Baseline pin.** Re-verify the -06 preservation result (remote
> `e715be2…`, 32/32 blobs, ancestry, main `58ba693` untouched, deployment guard) and
> establish the final pin as the **post-operator SHA** once Uzair's operator S1
> guard patch (239→247, expected blob `3351624a…`) is verified and fresh S1 reads
> back green on PG16+PG17 at collection 247. If the pin is not established, stop and
> report; do not build on `15754f5`/`e715be2` as if S1-pinned. Direct new-vs-local
> full traversal remains labelled **not measured** unless this gate measures it.
>
> **Gate 1A — Disposable prototypes and coordination cost benchmarks (M23).**
> Prototype **both** coordination granularities on disposable PostgreSQL —
> per-request reservations and bounded slot leasing — implementing the M24
> mathematics (mutually eligible dispatch time across domains, atomic update of
> every domain) at prototype fidelity. Benchmark both (M18): reservation/lease
> latency p50/p95/p99 and throughput, contention scaling across workers and
> domains, connection consumption under NullPool/pre-ping/session-pooler posture
> (waits pin no connection), WAL bytes per admission, and state-table storage
> against the 400 MiB budget. Prototype-verify the M28 lease properties (lease
> invalidation, unused slots, shared cooldown propagation, worker termination) and
> the M16 dispatch cases with a recording synthetic transport. All results labelled
> by evidence class (M29): local measurements, documented Supabase limits, hosted
> **not measured**. Prototypes live outside the repo's permanent code until Gate 1B
> selects; Gate 1A may run in parallel with Gate 0 because it changes no repo code.
>
> **Gate 1B — Domain and mechanism selection (architecture decision gate).**
> (a) Build the per-platform quota-domain evidence table (M17): source/host/
> platform/shared domains from verified upstream policy evidence, each assignment
> labelled verified / documented / assumed-conservative. (b) Model the five
> latencies **separately** under M22's definitions — *website refresh frequency*
> (presented-data refresh for a viewer; **not** tenant-board re-extraction),
> *upstream polling frequency* (tenant-board re-extraction cadence), *scheduler
> frequency* (due-work dispatch cadence), *upstream detection latency* (upstream
> change to first observation), *database visibility latency* (commit to
> search-visible) — for the hybrid architecture using Phase H board/page
> distributions, refresh tiers and Gate 1A's measured overheads. (c) Present the
> domain table, the model, measured/estimated ceilings per latency quantity vs the
> few-second update objective, and the selected mechanism with the **numeric
> bounds Gate 2B will validate against**. The objective is not permanently
> downgraded without presenting the measured constraints and obtaining Uzair's
> approval (D6). Permanent limiter implementation starts only after this gate's
> selection is recorded; if Gate 1A evidence cannot distinguish the granularities,
> say so and state what measurement would.
>
> **Gate 2 — Hybrid limiter implementation.** Implement the Gate 1B selection:
> per-source single-task claim exclusion with atomic stale-reclaim fencing (M5,
> following the strategy claim's pattern; batch-internal dedup + live-claim
> exclusion + source-row locking); persistent PostgreSQL-backed pacing state per
> domain (M14); atomic multi-domain admission computing a mutually eligible
> dispatch time and updating every domain's state to that common time (M15/M24);
> dispatch-time pacing with revalidation of delayed/expired reservations and
> serialization of simultaneous wake-ups (M16); pre-dispatch fencing — live claim
> token + valid reservation/lease proven immediately before each HTTP dispatch
> (M19), with the three M28 guarantee classes kept separate in code, tests and
> reporting; `rate_snapshot` contract preserved or explicitly replaced with proven
> budget derivation (M6); fail-closed on limiter-backend failure, deadline-aware
> reservations, DB clock as time authority (M7). Claim-SQL changes are specified
> jointly with JI-PROMPT-2026-12-08-02 (storage admission Gate C, M11): one
> claim-semantics change set, sequenced by the lead; Gate C's claim-time deferral
> is implemented only as jointly specified, never raced. Adversarial tests, on
> disposable PG16 **and** PG17 (M20): two or more workers racing one source; two
> sources sharing a platform/host domain; overlapping quota domains under
> concurrency, rejection, cancellation and delayed dispatch (M24); sequential tasks
> with process restart between them (M14); lease expiry mid-wait and, if leasing
> was selected, lease invalidation / unused slots / shared cooldown propagation /
> worker termination (M28); stale/superseded worker attempting dispatch (M19);
> delayed reservation and simultaneous wake-up dispatch patterns asserted at send
> time (M16); multi-domain partial-admission attempts consume nothing (M15);
> limiter-backend failure stops dispatch; deadline-rejected reservations consume
> nothing; cancelled waits never accelerate the aggregate.
>
> **Gate 2B — Integrated validation against the selected bounds (M23).** Re-run the
> M18 benchmark suite against the **integrated** implementation and validate it
> against the numeric bounds recorded at Gate 1B: admission latency/throughput,
> contention scaling, connection consumption, WAL per admission, state storage vs
> the 400 MiB budget, and observed dispatch pacing per domain (M28 class 2), each
> labelled by evidence class (M29). If the integrated implementation misses a
> selected bound, stop and return to the Gate 1B decision point with measurements;
> do not proceed on an unvalidated design or silently relax the bound.
>
> **Gate 3 — Persistence cost model, operating-point approval, then staged
> architecture (sequence corrected at approval).** Step 1 — measure: run the M8
> benchmarks (140/1,500/5,000/10,000 postings; listing/persist/closure/dedup/commit
> separated; final-task closure load and `load_existing` O(board) cost measured)
> and re-derive the persistence reserve from measurements. **No fixed large-board
> threshold is adopted before this evidence** (D4). Step 2 — approve: present the
> measured operating point (maximum board one task absorbs vs staged persistence
> above the measured threshold, with the cost model behind it) and obtain Uzair's
> approval of the operating point. Step 3 — implement: only after Step 2 approval,
> implement the smallest deadline discipline the approved operating point supports
> (R4) under M9 invariants and M27 durability: chunked flushes distinguished from
> durable commits/checkpoints; staged state survives transaction interruption,
> worker termination and retry; overlapping extraction generations fenced so stale
> closure proofs and late-finishing older runs cannot overwrite newer observations.
> Synthetic large-board tests prove: no task exceeds its budget, a deadline stop
> and a worker kill at each stage boundary resume without partial closure or lost
> observations, and final closure completes within a bounded number of tasks.
> Ingestion-surface changes are sequenced with -02's tombstone lookup and -05's
> extraction hook per storage correction 13; each change set re-verifies against
> the contract that landed before it.
>
> **Gate 4 — Enrichment convergence, freshness and invalidation.** Implement M10
> with Uzair's preferred shape: **immediate bounded, idempotent follow-ups** — a
> complete listing with deadline-deferred details enqueues an enrichment follow-up
> promptly (respecting source backoff and 429/Retry-After) rather than waiting for
> the next refresh. Eligibility consults stored state (stored description/detail
> hash, salary presence, per-posting attempt marker, enrichment timestamp) under
> M26: re-eligibility triggers include listing-content change, **detail-only
> change**, **configurable freshness expiry**, transient-failure backoff expiry and
> **authorized reprocessing**; permanent failures reach a terminal state with
> reason until a stated trigger; **closed jobs** receive no enrichment spend and
> closure during enrichment terminates the follow-up cleanly. Ordering ages by
> least-recently-attempted with never-attempted first; cross-source fairness is
> enforced in claim order (per-source follow-up caps and interleaving so refresh
> tasks and other sources are not starved); failure termination is explicit —
> bounded total attempts per posting per version, preventing both unlimited retries
> and permanent stale enrichment. Prove convergence and freshness by test: at a
> stated rate and board size every eligible posting is attempted within a bounded
> number of runs, already-enriched fresh postings are not re-fetched, stale
> enrichment refreshes within its horizon, detail-only changes are picked up,
> refresh tasks are not starved, and permanently failing postings terminate
> instead of consuming budget forever. Reproduce the Figma convergence workload
> (136/140 deferrals draining across follow-ups, reported with run counts) using
> **recorded or synthetic fixtures** (M29); live upstream requests require separate
> authorization.
>
> **Gate 5 — Integrated verification, contract handoff and push gate.** (a)
> Affected-component regressions plus full suite on disposable PG16 and the
> distributed/migration suites on PG17 (M20); state collection counts; Ruff/Mypy
> clean; checkpoint section and register dispositions for PERF-2026-12-07-06 and
> the two preserved risks updated with exact evidence labels (M13). (b) Publish the
> versioned shared limiter + deadline contract for JI-PROMPT-2026-12-08-03
> (Remaining 67): limiter API, `rate_snapshot` semantics, quota-domain
> configuration schema, deadline/budget derivation, and conformance tests every new
> connector must pass; connectors built before this contract lands are re-verified
> against it, and no connector may claim source-wide enforcement beyond what this
> contract proves. (c) State the distributed-dispatch guarantees in M28's three
> separate classes — database admission correctness, observed dispatch pacing,
> residual check-to-send races (observed distributions reported; no guaranteed
> maximum race window claimed from measurements alone) — and the remaining
> limitations explicitly (M19): dispatched requests cannot be recalled. All results
> labelled by M29 evidence class: local PostgreSQL measurements, documented
> Supabase limits, hosted behaviour **not measured**. Documentation is completed in
> the same change sets: README.md in every new folder, parent READMEs updated,
> checkpoint section and register dispositions written.
> (d) **Push gate — stop.** Present the complete changed-file manifest, secret
> scan, local HEAD, test evidence and migration landing-order state, and await
> Uzair's **separate push approval** (D8). Only after that approval: one
> consolidated push-files snapshot (raw bytes, explicit staging, blob-equality
> hard stop, ancestry/main/deployment-guard verification), operator S1 guard patch
> if collection changed, and fresh S1 dispatch PG16+PG17. Handoff states: rate
> domains guaranteed and their proof, dispatch-pacing evidence, coordination costs
> measured, large-board operating point, enrichment convergence bound, and what
> remains **not measured**.
>
> **Prohibited throughout:** hosted migrations or any hosted mutation, extraction
> activation, publication approvals, Vercel changes/redeployment, main changes or
> PRs, frontend, paid infrastructure, unapproved tokens, weakening closure or
> completeness semantics, process-local fallback on limiter failure, pre-claiming a
> migration revision number, and treating approval of this prompt as push
> authorization.


