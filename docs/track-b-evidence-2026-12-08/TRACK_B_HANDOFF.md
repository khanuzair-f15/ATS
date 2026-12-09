# Track B — Final Implementation Handoff (JI-PROMPT-2026-12-08-01)

Prepared 2026-12-09 under Uzair Decision 5 (2026-12-09 14:58 IST);
reconciled 2026-12-09 under the final decisions (17:57 IST, §39.35).
Worktree `~/workspace/jobindex-q22/worktrees/track-b-limiter-01`,
branch `ji-2026-12-08-01-limiter`, HEAD at reconciliation:
`55ec6ac` (B33, on B34 `cbf0cb6`). This document is milestone
**B32**, reconciled in **B38** (the B28–B34 preservation batch).

**Status vocabulary:** pass / fail / partial / estimated /
not measured / blocked. Every claim below is labelled. **Hosted
behaviour is NOT measured anywhere in Track B** — all results are
local disposable PostgreSQL 16/17 unless stated otherwise. Hosted
production state throughout: revision 0021, 152 jobs, extraction
off, zero publication approvals (unchanged by this track).

**Scope:** PERF-2026-12-07-06 (distributed rate limiter),
PERF-2026-12-07-07 (large-board persistence deadline),
PERF-2026-12-07-08 (deferred-enrichment convergence), plus
PERF-2026-12-08-01…04 found during execution. Prompt approved
2026-12-08 01:02 IST with amendments M22–M29; verbatim approved
prompt: `docs/track-b-evidence-2026-12-08/APPROVED_PROMPT_JI-PROMPT-2026-12-08-01.md`.
Authoritative running record: `IMPLEMENTATION_CHECKPOINT.md` §39
(§39.1–§39.38 landed; §39.39 records this preservation package.
B28–B34 results are folded in below; B35/B36/B37 are in flight —
see §10).

**Gate 0 pin:** `final-backend-integration` @
`e17b5633cc5d720f7e91a4737274c40c62271520`; `main` @
`58ba693eab9ca00247d7d00be57c3cf749f409ac` (unchanged throughout);
S1 run 47900828363 green PG16+PG17 (247/247 DB tests twice per
leg). Pin record:
`integration/evidence/distributed-limiter-2026-12-08/gate0/GATE0_PIN_2026-12-08.md`.

---

## 1. Milestone branches and remote SHAs

Remote repository: `khanuzair-f15/ATS`. Preservation method:
push-files raw bytes, explicit staging, 100% blob verification
(per-file pre-2026-12-09; bulk `verify_tree.py` under
JI-PROMPT-2026-12-09-01 thereafter). Sync record:
`~/workspace/jobindex-q22/repo-integration.muse-github-snapshot-sync.json`.

### 1.1 Branch heads (remote, verified)

| Branch | Remote head | Contents |
|---|---|---|
| `track-b/gate1b-b1-2026-12-08` | `32b74765…` (coordinator head after B4) | B1–B4 (Gate 1A/1B/3 Step 1 evidence) |
| `track-b/gate2-limiter-2026-12-08` | `0ce1f427825dc69e52d5a9e04aa401aaac690d4d` | B4-G2…B27 cumulative (see §1.2) |
| `final-backend-integration` | `e17b5633…` (pin; untouched by Track B) | integration base |
| `main` | `58ba693e…` (untouched) | — |

### 1.2 Per-milestone register

Remote SHAs are snapshot commits on the branches above; local SHAs
are commits on `ji-2026-12-08-01-limiter` (or its merged
workstreams). "Remotely verified" = blob equality confirmed after
push. Cumulative supersession applies to
`IMPLEMENTATION_CHECKPOINT.md`: each preservation carries the
final cumulative checkpoint state, superseding intermediate
states (recorded §39.29/§39.33).

| Milestone | Content | Local | Remote | Status |
|---|---|---|---|---|
| B1 | Gate 1A prototype + evidence | — | `0ccba1712c347e5811c43dfe06d0e97d4a98e5a1` | remotely verified |
| WIP | evidence snapshot | — | `47589c39…` | remotely verified |
| B2 | Gate 3 Step 1 closeout, PERF-2026-12-08-01 registered, prompt preserved | `739b88f` | `f8256a53c4430fc7c349c54e77916039042ff664` | remotely verified (28/28) |
| B3 | WAL investigation start / Gate 3 segments 15–20 | — | `421b49606359e439d5d55a8cec36f3a594a85143` | remotely verified |
| B4 | Gate 1B checkpoint preservation | — | `32b74765…` | remotely verified |
| B4-G2 | Gate 2 limiter implementation | `7648b3b…` | `02bec4d02ef6cad6c64edc669aaaf6b662d2f785` | remotely verified (16/16); **base deviation**: branch parented on `main` (create_branch ignored from_sha) — contents exact, ancestry reconciled at integration, do not blindly merge |
| B5 | Gate C changes (0026 RLS/revokes, lock order) | — | `0c2fdb4107bf51c09e0de811784f6f2bec7a235d` | remotely verified (4/4) |
| B6 | Strict-spacing fix | `cb7629f` | `94e43bcec6ea99ed8a25ccfd6102c1afc67a4635` | remotely verified (9/9) |
| B7 | Vendor quota research | `1f59c45` | `2629aca3…` (final, after CRLF byte fix; sync record also holds pre-fix snapshot `5d8ad1fb…`) | remotely verified (8/8) |
| B8 | D7 gap dispositions G1–G5 + merge behaviours | `b896761` | `9b3f1253…` | remotely verified (4/4) |
| B9 | Gate 4 enrichment contract v1 + verification | `19fc158` | `1699a10cbedc590117495547f0e860452acdd297` | remotely verified (6 files) |
| B10 | WAL investigation + decision packet | `3247d42` | `000c3b29aa71b2faf8804ee14bb06db22c4d65cc` | remotely verified (24 files) |
| B11 | Gate 4 enrichment implementation | `c994144` | `e9e6e3433860f1e3d6b48e2bb8ef27138e0426cc` | remotely verified (16/16) |
| B12 | Dedup profiling (PERF-01 root cause, PERF-02/-03 found) | `17192b1` | `69426883d4801f486034eb208db9141f60f6ac41` | remotely verified (43 files) |
| B13 | WAL + Gate 3 Step 2 decisions recorded | `0ec4497` | `f4bcc932…` (with B16) | remotely verified |
| B14 | WAL optimizations C1–C8+C10 | `c27acdc` | `4bf5cd04c2045074f8907ab0cbed29352acd6b46` | remotely verified |
| B15 | OP-A dedup integrity + V3fix | `c010726` | `dd7326f47c4c1a5099de81a8ea4c167b0b96f7c0` | remotely verified |
| B16 | PG17 verification + Retry-After composition | `0ba34ad` | `f4bcc932…` (with B13) | remotely verified |
| B17 | Track E B14 deadlock re-verification PASS recorded | `e326c9c` | `789d5581ce8c5670477ceedd57d549fa961e11f5` | remotely verified |
| B18 | Phase D approval with amendments (§39.20) | `6a771c8` | `0ce1f427…` (consolidated) | remotely verified |
| B19 | Phase D staged persistence + PERF-04 fix | `f9e662e` | `0ce1f427…` | remotely verified |
| B20 | Phase D verification, reserve re-derivation | `872f434` | `0ce1f427…` | remotely verified |
| B21 | JI-PROMPT-2026-12-09-01 adopted | `0852a75` | `0ce1f427…` | remotely verified |
| B22 | Track D Step 6 PERF reproductions recorded | `23d68fe` | `0ce1f427…` | remotely verified |
| B23 | Step 6 harness re-run + preservation package | `8d01cc4` | `0ce1f427…` | remotely verified |
| B24 | PERF-02 union-completeness fix | `6fb4696` | `0ce1f427…` | remotely verified |
| B25 | Benchmark refresh under B24 semantics | `4c161b7` | `0ce1f427…` | remotely verified |
| B26 | Pairs coefficient approved; outstanding verification recorded | `d6b7618` | `0ce1f427…` | remotely verified |
| B27 | Consolidated preservation package B18–B26 | `4c2c716` | `0ce1f427…` | remotely verified (verify_tree 39/39 + manifest blob; §39.33) |
| B28 | Memory + full-invocation timing + convergence verification (Decision 3 items 1, 2, 5; §39.30) | `4478749` | — | local; in B28–B34 batch |
| B29 | Dedup adversarial verification (Decision 3 item 3; §39.31) | `e81d6e2` | — | local; in B28–B34 batch |
| B30 | Staging physical-storage verification + superseded-generation cleanup (Decision 3 item 4; §39.32) | `93fcf54` | — | local; in B28–B34 batch |
| B31 | Preservation landing record (§39.33) | `bd93ef2` | — | local; in B28–B34 batch |
| B32 | This handoff (Decision 5) | `bea43d4` | — | local; in B28–B34 batch |
| B33 | Column-light closure inputs — finalize memory 74.5→33.2 MB @10k (§39.34) | `55ec6ac` | — | local; in B28–B34 batch |
| B34 | Final decisions recorded: conflict-freedom, partitioned dedup, preservation (§39.35) | `cbf0cb6` | — | local; in B28–B34 batch |
| B35 | C-3 component conflict-freedom implementation + verification | — | — | **in flight** (matching-policy amendment approved 2026-12-09; §10) |
| B36 | Oversized-pool liveness reconciliation + blocking/backoff record | — | — | **in flight** (§10) |
| B37 | Signature-partitioned dedup design + disposable prototypes | — | — | **in flight** (bounded research; adoption gated on evidence; §10) |
| B38 | Handoff reconciliation + B28–B34 preservation package (§39.39) | (this commit) | — | local; this batch |

Merge commit `6f233b4` joins `ji-2026-12-08-01-phase-d` (B19/B20)
into the main Track B branch. Workstream branches (local):
`ji-2026-12-08-01-limiter` (main), `ji-2026-12-08-01-wal-opt`
(B14), `ji-2026-12-08-01-dedup-opa` (B15),
`ji-2026-12-08-01-phase-d` (B19/B20).

**Base divergence (integration disposition required):** the
full-tree diff between the local lineage and
`track-b/gate2-limiter-2026-12-08` @ `789d5581` is 330 files; 39
were milestone scope (pushed), the other **291 are pre-B18 base
divergence** (pin lineage vs the main-parented branch base,
unchanged since B17) plus the remote-only `LICENSE` (main
lineage, untouched). Recorded §39.29 for coordinator disposition
at integration — milestone preservation, not base replacement.

---

## 2. Migration dependencies and allocated order

All Track B migration numbers are **provisional**; final numbers
and `down_revision` are set at central allocation. Allocated
ingestion order: **-02 (Track E) → -01 (Track B) → -05 (Track C)
→ -03 (Track D)**.

| Order | Revision (provisional) | Owner | down_revision (current local) | Content |
|---|---|---|---|---|
| 1 | `0025` (storage) | Track E | (E lineage) | single storage migration incl. size-cache/sub-budget state |
| 2 | `0026_limiter` | B | `0024_s7_coverage` locally; **rebase to 0025 at allocation** | `rate_domain`, `rate_reservation`, waiter/fairness state; RLS + revokes (anon/authenticated/search_reader/search_limiter denied) |
| 3 | `0027_enrichment` | B | `0026_limiter` | `job_enrichment` (RLS + revokes), task-queue index split (one-running-per-source, one-live-refresh, enrichment idempotency), dispatcher re-scoped to refresh kind |
| 4 | `0028_cluster_canonical_fix` | B | `0027_enrichment` | PERF-02 fix: deferred canonical trigger re-reads current cluster row; deferred job-membership trigger |
| 5 | `0029_limiter_wal_opt` | B | `0028_cluster_canonical_fix` | C7 drop `source_idx`; C8 partial dispatch index |
| 6 | `0030_staged_ingestion` | B | `0029_limiter_wal_opt` | `ingest_generation`, `ingest_staged_posting` (RLS + revokes) |

Verification (local, disposable): every B migration up/down/re-up
**pass** PG16; 0026/0027/0029/0030 also PG17 (0027 PG17 verified
B16; 0029 PG16+PG17 B14; 0030 both majors B20). **Full-chain
verification on the integrated lineage (0029-on-0028, 0030
continuation after E 0025) is outstanding** — Track E's B14
deadlock fixture ran 0029-on-0027 with schema diff-proven
identical; the integrated chain must be re-verified at the
integration reservation (§7).

**S1 workflow guard:** stays at 247 in the workflow. The DB test
collection grew 247 → 262 (Gate 2) → 263 (Gate C) → 277 (B11) →
288 (B15/B14/B20 era). The guard change is an **operator-owned
patch at integration**, re-measured cumulatively on the
integrated candidate (Track D's collection also grew; the
cumulative number is measured once, on the integrated tree —
never summed from per-track counts).

---

## 3. Contracts

### 3.1 Rate limiter (`src/jobindex/cloud/ratelimit.py`, `PgRateLimiter`)

Architecture (Gate 1B Option 1A, approved 2026-12-08 14:50 IST):
PostgreSQL-backed per-request reservations; **no slot leasing**
(fallback only with evidence + separate selection). Per-source
single-task claim exclusion + atomic stale-reclaim fencing are
mandatory and independent of the limiter.

**Domains.** Configurable source / host / platform / shared quota
domains (`DomainConfig`: `rate_rps`, `burst`, `max_concurrency`,
`daily_quota`, `min_spacing_s`, `poll_interval_s`,
`crawl_delay_s` — distinct semantics, never conflated).
`crawl_delay_s` floors spacing and caps rate at 1/delay (G3).
Domain derivation per request (`_configs_for`): source domain
(with `_SOURCE_CAPS`), host domain (actual request host via
`host_of`, trailing dots stripped — G4), platform domain (with
`_PLATFORM_CAPS`) unless self-hosted, shared domain where
provisioned.

- `SELF_HOSTED_PLATFORMS = {wpjobmanager, ejobsitesoftwarecom, jobkit}`
  → source+host only, no platform domain (G1).
- `SHARED_CORE_KEYS`: applicantpro/isolvedhire →
  `applicantpro-isolvedhire-core`; comeet → `comeet-operator`,
  provisioned by default; `source.config["shared_domain_key"]`
  overrides (G2).
- Undocumented platforms: **0.5 rps, burst 1** initial
  conservative default (`DEFAULT_RATE_RPS = 0.5`) for platform +
  host domains — an operating default pending U-03 vendor
  evidence and publication approval, **not** permanent policy and
  **not** evidence-based (B7 research: 0.5 rps has no official
  evidence on unverified routes; REPORT `6bc10e82…`).

**Encoded caps** (from Gate 1B domain table
`21280589…` + B7 research; code `_PLATFORM_CAPS` / `_SOURCE_CAPS`):

| Platform | Encoding | Basis |
|---|---|---|
| csod | rate 0.1, spacing 10 s, crawl_delay 10 | robots Crawl-delay 10 (verified) |
| leverco | rate 1.0, spacing 1 s | documented floor (zero margin — caution) |
| smartrecruiters | rate 10.0, concurrency 8 | documented (per-credential scope; encoding conservative) |
| jazzhr | rate 4.0; source poll 86,400 s | 4.0 = keyed-API ceiling, zero headroom; feed ≤1/day/account. **Route-aware domain split pending at Step 6** (§8) |
| trakstar | rate 100/300 s | 100 req / 5 min per egress IP (jsapi applicability unverified) |
| jobiqo, talenetic | crawl_delay floor 10 | boards declaring Crawl-delay 10; per-board robots read at activation may only tighten |
| personio | source poll 900 s | ≤1 poll / 15 min / board |
| hirebridge | source poll 86,400 s | ≤1/day, inferred (U-03) |
| jobvite | daily_quota 500 | documented |

Conditional caps recorded but not all encoded (B7 §39.8):
freshteam Trial 10/min, icims 10,000/day, kulaai 1,000/hr
(official conflict unresolved), sapsuccessfactors 25/min, taleo
25,000/day, zohorecruit Free 5,000 credits/day, eightfoldai
20/min customer-API-only, teamtailor feed ≤3 polls/day,
recruitee 2027-02-10 token deadline, polymer throttling
confirmed / numeric unpublished. Track D encodes quota caps in
its limiter sections at Step 6 against this contract.

**Admission.** Atomic multi-domain admission under the merged
Gate C lock order: `storage_budget_state → retention_state →
rate_domain (key order) → rate_reservation → job → job_cluster →
job_occurrence → change_event → job_tombstone →
storage_admission_reservation`. Dedup paths additionally take
the per-company advisory lock `dedup:<company>` (B29) in the
order claim/share → advisory → job → cluster, before pool
snapshots; a staging-bound refinement is pending with B36. C1 advisory locks
(`lock_domains`, merged-order hook exported) guard every
domain-mutating path. M24: common eligible dispatch time across
all domains; a deadline rejection (`RateLimitRejected`) consumes
nothing. Grace `min(50 ms, 0.2/max_rate)` plus
ordering-preserving late-dispatch rule. C4 unlocked poll
pre-check and C5 deadline pre-check **never authorize** — the
locked path is authoritative. C6 provisioning is
SELECT-compare (preserves concurrent updates). C2 folded fairness
counter; C3 single-transaction waiter; C10 revalidation retry
floor 50 ms.

**Pacing and spacing.** Persistent pacing: waits sleep outside
transactions; no connection is pinned while waiting (measured 0).
Strict minimum-spacing domains: dispatch-only send margin
(DB-row derived, `min(0.25, max(0.1, 0.1·spacing))` s) +
post-send anchoring (`_finish` re-stamps `last_dispatch_at`).
Post-fix: **0 transport violations** PG16 (scenarios
1/1b/3/4/5/6/7, min gaps 1.153–10.4084 s) and PG17 (1/3/4/6, min
1.1204–1.2218 s). Trade-off: strict-domain throughput couples to
response time (gaps 1.2–1.6 s @1.0 s nominal). Admission
correctness / measured dispatch pacing / residual races are
separately classified; **no maximum race window is claimed**
(M28). Hosted spacing re-measurement outstanding.

**Fencing.** Claim fencing at dispatch revalidation:
`StaleWorker` → `LostFence`, terminal, never retried in place.
Recorded caveat (Gate C): claim revalidation is an unlocked
SELECT (M28) — dispatch is not proof of claim validity at
persist; persist-side fencing is enforced by Track E's
`validate_persist_claim` share-lock before job locks.

**Cooldowns.** `note_rate_limited` persists the **full**
Retry-After on the domain (86,400 s sanity cap replaces the
earlier 300 s cap — B14 Decision 3), so no worker sharing the
domain can dispatch early; cross-worker block regression-tested
PG16+PG17. Storage fail-closed defers new postings; the rate
slot is not refunded (Gate C).

**Fairness.** Round-robin + 30 s aging across sources.
Opportunistic pruning; reservation retention 600 s, waiter
retention 300 s.

**Redirects / retries (merge behaviours, B8):** public_read 3xx
passthrough (charged, unfollowed); per-hop redirect
re-admission with re-attribution to the actual request host;
cross-origin redirects strip Authorization/Cookie; 307/308
cross-origin bodies fail closed; every retry consumes a fresh
reservation. POST retries: fresh reservations, shared cooldowns
(D reviews POST paths; B reviews limiter surface — Gem/JOIN
flips reviewed and supported; Taleo flip review pending, §8).

**WAL bounds** (approved framework, Uzair 2026-12-08 18:43 IST;
B14 measured, local disposable PG16+PG17; hosted **not
measured**). Original 600 B/slot bound + replacement rationale
preserved in `gate2b-wal/REPORT.md` §2.3 (prototype basis:
domain updates only — cannot cover the mandated lifecycle).

| Quantity | Approved bound | B14 measured | Verdict |
|---|---|---|---|
| Lifecycle (3-domain, ≤4w, ≤5 rps, optimized) | ≤3,200 B | 2,633–3,199 B | pass (local) |
| Lifecycle (current-code framework ceiling) | ≤4,000 B | — | framework |
| Attempt | ≤2,200 B | ≤1,581 B | pass |
| Rejection | ≤100 B | ≤96 B | pass |
| Poll | ≤50 B | 0 B | pass |
| Provisioning | ≤100 B/task | 0 B | pass |
| Readmits @≤5 rps | ≤0.05 | 0.015–0.040 (least-contended) | pass; **contended-run failures remain visible** (§5) |
| Aggregate @9,000 tenants | ≤2.5 GB/day | 0.94–1.11 GB/day | pass (**modelled**, not hosted disk) |
| 4-domain lifecycle (≤4w, ≤5 rps) | ≤3,600 B (derived, approved 2026-12-09) | 3,030–3,206 B | pass (local) |
| 10-rps lifecycle @4w | ≤5,200 B conditioned on admission p95 ≤250 ms (derived, approved) | 4,214–4,601 B least-contended; contended to 8,647 B (readmit-dominated) | pass conditioned; contended visible |

Lifecycle WAL is flat 2,623–2,624 B from 549 → 20,081 domains.
Admission p95: 63 ms (1w) / 97–104 ms (4w) local contended VM
(Gate 2B). Integrated + hosted re-measurement required before
final WAL acceptance.

**Storage (DEP-E-S5, accepted 2026-12-08 15:43 IST):**
`rate_domain` 0.547 MiB at beta cardinality (1 MiB target met,
beta-only); 4.57 MiB @10k tenants (B14 cardinality run);
reservation **9.28 MiB conservative provisional @10,000 tenants**
(range 5.2 estimated – 9.28 measured); thresholds unchanged
(400 MiB, T-S1 320, T-S2 360, tombstone 24/40, U-6 A). Track E
reconciles at integration; no double-counting with staging
storage (§3.2).

### 3.2 Staged persistence (`src/jobindex/db/staged.py`, Phase D)

Durable generations (`ingest_generation`) + staged postings
(`ingest_staged_posting`), migration 0030. Contract:

- **Generation identity + fencing:** durable generation rows;
  superseded generations are fenced (stale generations never
  overwrite newer observations); claim-token + generation
  fencing on every segment.
- **Atomic segment + checkpoint:** segment persistence and
  checkpoint advancement commit in one transaction.
  SIGKILL-mid-segment test: checkpoint == persisted rows ==
  jobs; continuation converges exactly (B20, pass).
- **Idempotent retry / continuation:** worker termination at any
  boundary (before commit, after commit, during checkpoint
  advancement, during finalization) resumes safely; finalization
  retries are safe; staged rows are deleted at finalization.
- **Complete-generation proof before closure:** closures are
  evaluated only after the generation's complete listing is
  proven; partial pages / interrupted extraction / changing
  upstream pagination never close anything. Staging hands Track
  E's seam the complete listing without pre-filtering unknown
  identities (Gate C lookup seam).
- **E seams:** tombstone lookup at finalization; storage
  admission defers **new** postings only (updates/closures
  persist) under storage fail-closed.
- **Worker routing:** generic ingestion dispatches `staged=True`
  with claim fencing; `defer_finalize` preserved.

**Reserve (approved 2026-12-09, Decision 1):**

```
R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N + 0.001·pairs))
```

- S = actual segment size, **maximum 500**, chosen adaptively by
  candidate-pool cardinality N (same-company cross-source pool,
  **not** board size), touched count T (`T_seg = S`
  conservatively when unknown), actual remaining deadline, and
  memory availability (`choose_segment_size`).
- Index-construction cost (0.00047·N) is charged **per
  invocation** — never amortized across independent invocations;
  omitted only where the path demonstrably avoids index
  construction.
- `pairs` ≈ N / distinct_titles over pool ∪ staged titles —
  an **estimated candidate multiplicity, not a guaranteed upper
  bound** on matching work. Coefficient 0.001 (fitted 0.00086,
  rounded up); **do not lower without separate evidence +
  approval**. Skewed title distributions, oversized duplicate
  groups, cross-source pools and expensive component unions must
  be verified at integration.
- Admission: R ≤ **12.0 s** ceiling within the **15 s** task
  budget, **and** R must fit the actual remaining invocation
  deadline with subsequent-operations time reserved
  (`SUBSEQUENT_RESERVE_S = 3.0`, provisional). B28 measured the
  phases independently (local): subsequent-operations total
  1.0–1.5 s (imports ~0.9 s, connect 0.05 s, limiter ~0.07 s,
  synthetic fetch+validate ~0.05 s — no network; hosted fetch /
  cold start / multi-worker waits **not measured**). Fail closed
  / defer safely when no feasible segment fits.
- **Oversized-pool liveness bound (corrected, B30/B34):** the
  index term alone, 1.25 × (1 + 0.00047·N) = 12, gives
  **N ≈ 18,298** (not 19,318 as first reported). Above it every
  segment defers permanently — fail-closed per contract, but
  such pools cannot progress. B25 verified N=15,000. Relief
  selected: exactness-preserving signature-partitioned dedup
  (B37, bounded research/prototypes; permanent adoption gated
  on evidence; durable serialized index snapshots NOT
  implemented). Until relief is verified: explicit
  oversized-pool blocking record, no indefinite high-frequency
  retries, closure protection preserved, retained staged
  payloads accounted, coverage limitation exposed (B36).
  Permanent extraction starvation is not accepted as the final
  architecture.
- Validation (B20 + B25, independent subprocess per segment,
  local PG16+PG17): base reserve invalidated for duplicate-dense
  pools (worst 17.23 s > 15 s); with pairs term: duplicates
  10,000 max 8.12 s (B20) / 7.51 s (B25 refresh shape), worst
  measured/reserve ratio 0.65, all other scenarios max ≤6.13 s;
  multi-source pool N=15,000 (board 10,000) max 1.65 s — sizing
  used pool, not board. B29 skew re-validation (dedup phase):
  post-fix measured/reserve 0.27–0.90 across skew shapes;
  chain/variants at 0.87–0.90 for the dedup phase alone under
  contention — full-segment re-validation at integration still
  required; no coefficient change. B28 full-invocation timing
  (honest 15 s from process start, load ~2.2): max wall
  **4.11 s** across 1,500/10,000 normal+duplicates, zero
  deferrals; under load 4–13 segments defer fail-closed as
  designed (contention artefact, recorded).

**Memory:** strict 64 MB segment-attributable target
(`SEGMENT_MEMORY_BUDGET_MB = 64.0`), unchanged. B28
matched-baseline measurement (same-process baseline 67 MB, not
~77): finalizing invocation incremental 74.5 MB (initial-10k) /
73.0 MB (duplicates-10k) — **target NOT met** (exceedance
~10 MB); every non-finalizing segment ≤36 MB; finalize at
5,000 ≤43 MB. Cause: `_finalize_locked` whole-board ORM
materialization. **B33 fix** (column-light closure inputs,
same lock order/semantics): finalize incremental **33.2 MB**
(initial-10k), 28.5 MB (duplicates-10k), 24.5/19.1 MB @5,000;
non-finalizing max 36.4 MB — **strict 64 MB target met
locally**; hosted re-measurement (incl. native allocations,
larger cross-source pools) still required.

**Staging storage (B30, physical — logical deletion ≠ physical
reclamation):** physical peak @10,000 staged **6.898 MiB**
(heap 5.586 + indexes 1.219 + generation 64 KiB); logical
payload+hash 4.871 MiB (511 B/row), physical/logical 1.40×;
jobs displaced at peak **2,951** (measured 2,451 B/job).
Finalization deletes rows; physical retained pre-vacuum
10.125 MiB (full-run transient ≈10.2 MiB ≈ 4,359 jobs);
VACUUM truncates heap to 0 with exact reuse (run-2 heap peak ==
run-1); indexes retain a high-water mark (1.273→2.070 MiB
after one cycle; 5.51 MiB after four abandonment cycles) —
periodic REINDEX/VACUUM FULL is a Track E ops item. The
**27.21 MiB rapid-cycle measurement remains visible**; no
universal 2×-single-run physical bound is claimed. **Orphan
defect fixed (B30):** superseded generations previously kept
all staged rows forever (unbounded); `create_generation` now
deletes superseded generations' staged postings in the same
transaction (generation rows retained as audit). Concurrent
3×10,000 peak 20.77 MiB (8,887 jobs, linear). Storage-admission
deferral bounded (staged rows stable at 10,000 across repeated
closed-admission calls). Track E consumes the physical peak
into G5 (replacing the 6.84 MiB logical placeholder), no
double-counting vs the 9.28 MiB limiter reservation;
pre-staging admission, dormant-generation expiry, audit
retention and index maintenance coordinated with E (B36).

**Convergence (B28):** duplicates-10,000 = **580 invocations,
1,487 s total, overhead fraction 0.51** (~1.3 s
startup/connect/limiter/fetch per invocation); initial-10,000
= 56 invocations, 133 s, 0.53. Provisional-correctness
evidence only, **not** a final efficiency guarantee; invocation
count is pairs-coefficient-bound (lowering needs separate
approval, not adopted).

### 3.3 Deduplication (`src/jobindex/db/ingestion.py`, OP-A + B24)

- **V3fix:** column-light pool loaded once per call,
  tokenize-once, prefix-filtered inverted index with exact
  Jaccard bound (no candidate caps — caps rejected, recall
  0.03–0.07). Partition equals brute-force reference exactly on
  randomized/adversarial boards (B15). Peak pool+index memory
  21.26 MB @10,000 (≈2.1 KB/job); index build 0.00047·N s.
  OP-B (stored tokens, 163 B/job) preserved as future
  alternative only, not approved.
- **Touched-filter:** new / content-changed / reopened /
  stale-version postings plus enrichment-path invalidation
  (full invalidation set); identical refresh touches 0.
- **Duplicate decision:** `is_duplicate_with_tokens` at
  **0.85** direct-match threshold (contract C-3). **Do not
  change threshold semantics** to satisfy harness expectations;
  sub-threshold pairs (e.g. 0.75/0.80) correctly stay
  unclustered.
- **Component unions (B24):** each touched job's full duplicate
  component — transitive closure over duplicate edges plus
  existing cluster co-membership — is unioned via
  `_union_component` (Gate C lock order job→job_cluster by id,
  canonical ownership transfer, loser deletion, no orphans, DB
  re-expansion by cluster as safety). Neighbours scored once per
  (company, tokens, country, employment, city, remote) signature
  through the prefix index — duplicate-dense pools stay linear.
  Deterministic canonical selection (first_seen_at, id).
  **Adversarial verification (B29, PG16+PG17):** bridge chain +
  diamond — all 24 ingestion permutations give identical
  partition + canonical (**pass**); hard negatives — direct
  country/employment/city/remote conflicts and
  partial-signature bridges never link (**pass**); skew timing
  — pre-fix dedup phase exceeded reserve on every skew shape
  (chain 2.85×, variants 5.99× contended), three
  exactness-preserving fixes (signature prefix index +
  per-signature scoring, prefix probing, bulk union UPDATEs +
  token cache), post-fix ratios 0.27–0.90 (see §3.2);
  **two concurrent-union defects reproduced and fixed:**
  (1) canonical-flip commit abort when a concurrently created
  cluster row was invisible to the pre-lock snapshot — fix:
  lock members, re-expand co-membership from locked rows until
  closed; (2) concurrent cross-source split clusters that
  identical refreshes never re-bridge — fix: **per-company
  advisory lock (`dedup:<company>`)** before the pool snapshot
  and before `load_existing` in generic/staged/Greenhouse
  paths (lock order: claim/share → advisory → job → cluster).
  Post-fix: one survivor, no orphans, no deadlock in tested
  scenarios. **Characterization → C-3 amendment (B35 in
  flight):** an unknown-attribute bridge can merge components
  with known hard-attribute conflicts under pairwise
  connected-components semantics; Uzair approved
  component-level conflict-freedom as matching-policy direction
  (2026-12-09): unknown-attribute bridges must not merge
  conflicting components, ambiguous bridges treated
  conservatively, 0.85 threshold + remote-location exceptions
  retained; verification covers order independence, unknown
  bridges, hard negatives, existing-cluster
  reconciliation/splitting, canonical ownership, concurrent
  unions, cross-source recall, false merges/splits,
  enrichment-driven attribute changes.
- **PERF-02 fix:** migration 0028 (deferred trigger re-reads
  current state; membership trigger) + B24 union completeness.
  Invalid canonical moves still abort.
- **PERF-03 fix:** atomic cluster union; two-session concurrency
  verified; no cross-cluster steal, no orphans.
- **PERF-04 fix:** `persist_greenhouse_posts` now invokes shared
  `_assign_dedup` with generic-equivalent touched/version-check
  semantics; regression test proves duplicate merge + canonical.
  **Greenhouse closure logic remains its own implementation —
  ingestion paths are NOT declared fully equivalent**;
  Greenhouse closure equivalence is a Step 6 item (§7).
- Dedup marginal cost (B15): 5.78/7.28/10.04 ms/job @1,500/
  5,000/10,000. Initial ingest 2.38/24.53/81.80/179.56 s
  @140/1,500/5,000/10,000 (single-task, pre-staging).

### 3.4 Enrichment (`src/jobindex/cloud/enrichment.py`, Gate 4)

Contract: `gate4/CONTRACT_V1.md` (`83cd2486…`), REPORT
`306e509d…`. Implementation conformance §9.1–§9.11: **11/11
pass** B-side (`tests/db/test_enrichment_db.py`).

- Task kind `enrichment_followup`; enqueued immediately on
  observation of an eligible posting (never deferred to next
  listing cycle); idempotency key `(job_origin_identity,
  detail_revision)`.
- Six-state machine: `needs_detail`, `enriched`,
  `stale_detail`, `detail_unavailable_transient`,
  `detail_unavailable_permanent`, `closed`; every transition
  records trigger + timestamp; M26 triggers incl. 7-day
  freshness expiry, detail change, reprocessing, source
  reactivation; closure cancels pending follow-ups.
- Claim: fairness-ordered aging → round-robin → FIFO; claim-time
  budget 20/source/run; max-4 jittered retries; fenced
  persistence (`LostFence` terminal); detail fetches admitted
  through the limiter via the existing `fetch_detail` path.
  `observe_listing` seam in both generic and Greenhouse persist
  paths.
- Verification (prototype, disposable PG16, synthetic):
  Figma-like 136/140 eligible converged in 8 cycles, 0 budget
  violations; RR+aging bounds small-source wait 5.5–7.7 s
  (FIFO gradient 6.3→12.5 s was the PERF-08 mechanism); retry
  20% converges in 13 cycles, 1.30× overhead, no unbounded path.
- **DEP-C-33 published: planning f = 0.20** (mechanics measured,
  change rates assumed; steady f ≈0.18, spike ≈0.30; budget 20
  marginally insufficient at W=6 — needs ≥23/cycle or W≥8,
  recorded as Step 2 input; re-measure post-beta). Track C
  stability re-check: N≈70 sustainable at f=0.20 (47 during
  spike).

---

## 4. Permanent PERF register

PERF-2026-12-07-01…05 were CLOSED 2026-12-08 at code/CI level
(hosted explicitly not verified) — outside this track's scope,
recorded for completeness.

| ID | Defect | Status | Closure condition |
|---|---|---|---|
| PERF-2026-12-07-06 | Process-local limiter state lets concurrent workers exceed upstream quotas (distributed rate-limiter activation blocker) | **OPEN** — Gate 2B bounds pass locally (WAL, spacing, storage disposition, Decision 5, E deadlock re-verification) | Integrated Step 6 verification + hosted re-measurement (activation phase) |
| PERF-2026-12-07-07 | Mandatory persistence can exceed the task deadline on large boards | **OPEN** — staged persistence verified locally (B19/B20/B25); reserve approved; B28 full-invocation wall max 4.11 s local; oversized-pool liveness bound N≈18,298 open (B36/B37) | Integrated verification + hosted re-measurement; oversized-pool relief verified |
| PERF-2026-12-07-08 | Deferred-enrichment convergence / starvation | **OPEN** — code/CI closure supported locally (design + 11/11 conformance) | Integrated Step 6 conformance + hosted verification |
| PERF-2026-12-08-01 | Dedup bottleneck: whole-board ORM materialization + 4× tokenization per candidate (candidate SQL 7.6 ms) | Root cause **VERIFIED** (B12); fixed by V3fix (B15), 13–40×, recall 1.0 | Integrated verification (Step 6) |
| PERF-2026-12-08-02 | Deferred `cluster_has_canonical` trigger aborts whole ingest commit on mid-transaction canonical flips (stale `NEW.canonical_job_id`) | **FIXED locally**: 0028 (B15) + union completeness (B24) + concurrent-flip lock/re-expand fix (B29); D harness PASS PG16+PG17 | D's integrated Step 6 re-run (G6) |
| PERF-2026-12-08-03 | Cross-cluster steal without union → UniqueViolation + orphaned cluster (silent corruption) | **FIXED locally**: atomic union (B15, B24 component form) + per-company advisory lock against concurrent splits (B29); harness 03b PASS; organic case = threshold-scope disposition (0.75/0.80 < 0.85, contract behaviour) | D's integrated Step 6 re-run with corrected harness expectation (G7) |
| PERF-2026-12-08-04 | Greenhouse path never invoked dedup (`persist_greenhouse_posts` left `cluster_id` NULL; reverse path excluded the Greenhouse job) | **FIXED locally**: shared `_assign_dedup` invocation (B19); harness PASS both directions | D's integrated Step 6 re-run (G8) + Greenhouse **closure** equivalence verification |

D reproduced PERF-02/-03/-04 on clean candidate `25aed6d` @0026
(PG16.16); harness:
`integration/evidence/step6-2026-12-09/coverage-perf-operator/`
(`perf_repro.py`, `perf_results.json`). B-side re-runs:
`step6-perf-rerun/` (B23 results, B24 addendum). D retains the
original harness evidence; the corrected threshold-scope
expectation is documented separately (D accepted 2026-12-09:
steal scenario will use ≥0.85 pairs; threshold unchanged).

---

## 5. Test inventory and original failure dispositions

### 5.1 Track B test files (counts at B34 HEAD, `grep -c 'def test_'`)

| File | Tests | Covers |
|---|---|---|
| `tests/db/test_ratelimit_db.py` | 20 | limiter admission, pacing, fencing, fairness, spacing, cooldowns, RLS/role denial |
| `tests/db/test_ratelimit_walopt_db.py` | 10 | C1–C8+C10 WAL optimizations, Retry-After full-persist |
| `tests/db/test_rate_limiter_db.py` | 4 | (earlier limiter DB cases) |
| `tests/db/test_enrichment_db.py` | 11 | Gate 4 conformance §9.1–§9.11 |
| `tests/db/test_staged_db.py` | 8 | generations, checkpoints, fencing, termination, closure proof, superseded-generation cleanup regression (B30) |
| `tests/db/test_dedup_opa_db.py` | 14 | OP-A integrity, V3fix equivalence, B24 component unions (3 regression tests) |
| `tests/db/test_dedup_adversarial_db.py` | 17 | B29 adversarial: bridge determinism, hard negatives, skew, concurrent unions (landed `e81d6e2`) |
| `tests/db/test_ingestion_generic.py` | 13 | generic persist path (touched by staged refactor) |
| `tests/db/test_greenhouse_ingestion.py` | 14 | Greenhouse persist incl. PERF-04 regression |
| `tests/connectors/test_ratelimit.py` (+ offline math/unit) | 19 (grep across ratelimit test files) | M24 mathematics, domain derivation |

Suite results by milestone (local disposable; load conditions in
evidence): Gate 2 — limiter DB 15/15 PG16+PG17, fresh-PG17 full
DB suite 262/262; B11 — full DB 277/277 PG16, offline 1,415;
B14 — DB 287/287 PG16, limiter/WAL-opt/enrichment 40/40 PG17,
offline 1,415; B15 — DB PG16 286/288 (see §5.2), PG17 affected
35/35, offline 1,414 + 1 pre-existing failure; B20 — staged 7/7
PG16, 6/6 PG17, combined staged+ingestion+greenhouse 38/38;
B24 — dedup-OPA 14/14 PG16+PG17, combined 63/63 PG16; B29 —
adversarial+OP-A 31/31 PG16, adversarial 17/17 PG17, ingestion/
greenhouse/staged/enrichment regression 50/50 PG16; B30 —
staged 8/8, combined 64/64 PG16; B33 — 46/46 PG16
(staged+ingestion+dedup-OPA+enrichment) + 35/35
(adversarial+greenhouse), PG17 spot 35/35. Ruff +
mypy strict clean on B-owned modules (2 pre-existing
greenhouse union-attr mypy errors on base; 1 pre-existing S311
on the seeded B15 fixture RNG).

Evidence roots: `docs/track-b-evidence-2026-12-08/` (gate2,
gate2b-spacing, gate2b-wal, gate2b-wal-opt, gate3-profiling,
gate3-opa, gate3-phased, gate4, gate1b-quota-research,
step6-perf-rerun) and
`integration/evidence/distributed-limiter-2026-12-08/` (gate0,
gate1a, gate1b, gate3). Key report SHA-256s: gate2 REPORT
`07424448…`; gate2b-wal `bdc4989b…`; gate2b-wal-opt
`ea1c3b03…`; gate3-profiling `e785e3c1…`; gate3-opa
`69f320ca…`; gate3-phased `00bd82d9…`; gate4 CONTRACT_V1
`83cd2486…`, REPORT `306e509d…`; quota research `6bc10e82…`;
spacing `7ebc1ecf…` (fix addendum `c80b5845…`).

### 5.2 Original failure dispositions (preserved, not hidden)

| Failure | Disposition |
|---|---|
| Gate 3 quiet attempt 1: `AssertionError` at `tests/benchmarks/figma_persistence.py:273` | Harness/database-state defect suspected; not a product verdict; root cause not verified; superseded by attempt 2 (§39.1) |
| Gate 3 quiet attempt 2: stopped paginated-10000 segment 14/20 | **Partial** (segments 15–20 completed in B3); VM load ~14–16 during "quiet" runs — timings load-contended, labelled |
| Gate 2 full tests/db on reused local DB: 252 passed / 10 failed | Same failure classes reproduced on unmodified baseline (local DB-reuse artifacts); fresh PG17 database: 262/262 pass |
| Proxy-env artifact: bracketed `no_proxy` entries break httpx URL parsing | Environment-only; isolated and reproduced; matches Track E env-artifact class. **Tests must unset proxy vars incl. `no_proxy`/`NO_PROXY`** (§9) |
| Strict-spacing pre-fix: 10/132 receive gaps <1.0 s (worst 0.9336 s) | Real FAIL, fixed B6 (margin + post-send anchoring); margin alone insufficient under load (0.7889 s) — combined fix verified |
| Fairness timing flake (B8, B16 concurrent full-suite, B15) | Load-timing class: passes isolated / under controlled load (loadavg 1.99–4.22, B20 re-runs PASS); originals preserved; **suite re-verification at integration gate** |
| Greenhouse scale wall-clock: 66.6 s vs 60 s bound (B15, DB 286/288) | Load-timing; re-run PASS under controlled load (B20) |
| B16 concurrent full-suite: 3 environment errors | Environment class under parallel-agent load; suite re-verification at integration gate |
| WAL contended runs: readmits 0.67–0.97 @10 rps, lifecycle to 8,647 B; 50 rps lifecycle 6.6–6.9 KB | **Visible, not hidden**: readmit bound is scoped to ≤5 rps as approved; 10-rps bound conditioned on admission p95 ≤250 ms; contended evidence in `gate2b-wal-opt/` (lifecycle_contended JSON) |
| B20 base reserve: worst segment 17.23 s > 15 s budget (duplicate-dense) | Real model invalidation → pairs term re-derived (B20), re-validated B25; coefficient approved 2026-12-09 |
| B25 environment incidents: /tmp tmpfs fill; VM restart mid-run | Recorded in addendum; clusters relocated; partial state discarded, not measured |
| PERF-03 organic harness fail | Threshold-scope: pairs 0.75/0.80 < 0.85 contract threshold; D corrects harness expectation, original evidence retained |
| B28 finalize memory 74.5 MB vs strict 64 MB @10,000 | Real exceedance (matched baseline 67 MB); **fixed B33** (column-light closure inputs → 33.2 MB); original measurement preserved in `ADDENDUM_MEMORY_TIMING.md` |
| B29 skew dedup phase up to 5.99× reserve (contended) | Real defects (per-job scoring, full-token probing, per-member flush); fixed exactness-preserving; post-fix 0.27–0.90, chain/variants margin thin — full-segment re-validation at integration |
| B29 concurrent canonical-flip abort + cross-source split | Two defects reproduced deterministically; fixed (lock/re-expand; per-company advisory lock); exotic double-bridge via direct `_assign_dedup` callers holding job locks outside the three persist paths: PG deadlock detection aborts one txn, correctness preserved (documented) |
| B30 superseded generations kept staged rows forever | Real unbounded-orphan defect; fixed transactionally in `create_generation`; regression test added |
| B30 liveness bound first reported as ~19,318 | Arithmetic corrected: **N ≈ 18,298** (1.25 × (1 + 0.00047N) = 12); reconciliation vs `choose_segment_size` in B36 |
| B28/B30/B33 VM restarts + /tmp tmpfs fills mid-run | Recorded in addenda; partial state discarded or preserved as labelled fail-closed evidence, never measured as pass |

---

## 6. Integrated Step 6 acceptance requirements

Step 6 is Track D's central integration (separately gated; B
supplies the candidate + contracts). B-side acceptance items:

1. **D PERF harness on the integrated candidate:** gates G6
   (PERF-02), G7 (PERF-03 mechanism via 03b + corrected organic
   case), G8 (PERF-04) close only when `perf_repro.py` passes
   on the integrated candidate — B-candidate passes (B23/B24)
   are necessary, not sufficient.
2. **Greenhouse closure equivalence:** dedup invocation is
   equivalent (B19); Greenhouse closure semantics verified
   against the generic path at Step 6. No connector ingestion
   path declared equivalent until verified.
3. **B8 G1–G5 + §2.6 conformance matrix** re-verified by D
   against the Gate 5 versioned limiter/deadline contract,
   including the live-gzip case (D measured a `_send_bounded`
   double-decode defect D-side).
4. **Enrichment conformance** §9.1–§9.11 in the integrated
   suite (B-side 11/11 is local).
5. **Cumulative test collection re-measured once** on the
   integrated candidate (B 288-era + D growth); S1 guard updated
   by the operator patch to the measured cumulative number.
   Never sum per-track counts.
6. **Full-chain migration verification:** E 0025 → B
   0026→0027→0028→0029→0030 on the integrated lineage,
   up/down/re-up PG16+PG17 (closes the 0029-on-0027 fixture
   caveat).
7. **Suite re-verification at the integration gate:** fairness
   flake + 3 environment errors (B16) and full DB suite under
   controlled load; timing results recorded with load.
8. **Cross-system deadlock test** (E Phase 4, merged lock
   order) on the integrated candidate — B14 PASS (10/10
   PG16+PG17, counters 0) must be re-proven integrated.
9. **Base-divergence disposition:** 291 pin-lineage files +
   remote-only LICENSE (§1.2); B4-G2 main-parented ancestry
   reconciled against the pin (contents exact, no blind merge).
10. **Merge order:** A → B1 → E#1-rebased (coordinator-owned);
    checkpoint divergence reconciled into one checkpoint;
    shared-file ownership + migration landing order verified
    before every push; raw-byte equality + post-push blob
    verification (100% via `verify_tree.py`).
11. **Reserve integration checks:** skewed title distributions,
    oversized duplicate groups, cross-source pools, expensive
    component unions (pairs is an estimate, not a bound);
    full-segment re-validation of B29's thin chain/variants
    margins (0.87–0.90 dedup phase alone).
12. **C-3 conflict-freedom (B35):** component-level
    conflict-free formation verified (order independence,
    unknown bridges, hard negatives, cluster
    reconciliation/splitting, canonical ownership, concurrent
    unions, recall, false merges/splits, enrichment-driven
    changes) before Step 6 G6/G7 closure.
13. **Oversized-pool relief (B36/B37):** partitioned design
    evidence + adoption decision; until then explicit blocking
    records, bounded retries, coverage limitation exposed.
12. **D-5 operator action** (D-owned, noted): `GRANT SELECT
    (tenant_status) ON source TO search_reader` rides the D-5
    patch before S1 dispatch.

---

## 7. Hosted verification requirements (all NOT measured)

Nothing below may be inferred from local results. Each item
requires the activation-phase hosted re-measurement (separately
gated; hosted mutations/migrations 0022–0024, extraction
activation, publication approvals, SSL, Vercel changes all need
their own approvals):

- Limiter: admission p95 under the hosted pooler (NullPool,
  pre-ping ON, read retries 0 — production defaults unchanged);
  transport spacing with hosted network jitter; WAL per
  lifecycle/attempt/rejection at hosted rates + hosted disk
  aggregate; `rate_domain` storage + bloat at real tenant
  cardinality; fairness under hosted concurrency.
- Persistence: reserve coefficients (0.0045, 0.00047, 0.005,
  0.0000006, 0.001·pairs) re-measured hosted; full invocation
  wall time incl. cold start; segment memory / process RSS on
  the hosted runtime (maxDuration 30 s; task budget 15 s);
  staging transient peaks vs the 400 MiB budget with real data.
- Dedup: component-union cost on real cross-source pools;
  canonical determinism on real boards.
- Enrichment: measured f on real change rates (planning 0.20
  assumed); convergence under hosted pacing (0.5 rps modelled,
  5 rps scaled in prototype).
- End-to-end: hosted p95 for website refresh + DB visibility
  (seconds-scale objectives retained; upstream detection
  latency is tier-bound — Gate 1B model, estimated).

---

## 8. Remaining security, storage and cross-track dependencies

| ID | Item | Status / owner |
|---|---|---|
| SEC-18 | Statement timeout for persistence path | **OPEN (local basis accepted by F).** B28 local derivation: abort/rollback by ≈14.65 s of the 15 s budget (0.5 s headroom → **14.5 s timeout**, provisional local input only; use actual remaining deadline, not a fresh per-statement timeout). Rollback measured: write-txn 0.6–1.7 ms, finalize-failure 0.337 s. Hosted rollback re-measurement required before final |
| SEC-11 | Limiter security disposition | Gate 2B local acceptance supported (notified to F); hosted activation blockers SEC-08/36 remain F-owned |
| DEP-C-32 | Reserve contract for Track C | **Locally supported** (approved reserve + 12 s ceiling published 2026-12-09); integrated/hosted verification outstanding |
| DEP-C-33 | Enrichment f for Track C | Delivered: planning f = 0.20 (§3.4) |
| DEP-E-S5 | Limiter storage reservation | Accepted: 9.28 MiB provisional @10k; E reconciles integrated; staging **physical** peak 6.898 MiB @10k (full-run transient ≈10.2 MiB; 27.21 MiB rapid-cycle visible) consumed by E G5 without double-counting; index high-water maintenance = E ops item |
| C-3 amendment | Component-level conflict-freedom | **Approved direction (Uzair 2026-12-09); B35 implementing.** 0.85 threshold + remote exceptions retained; all affected tracks notified |
| DEP-D-2026-12-08-01 | Tenant-host URL policy | D-owned fix verified D-side; lands at integration |
| U-03 | Vendor quota clarification (71 platforms drafted) | **Gated** — no messages sent; sending needs Uzair approval. 0.5 rps default stands until evidence + publication approval |
| JazzHR split | Route-aware domain split (API host 4.0 vs feed daily-poll domain) | B encodes at Step 6 contract refresh; input = D3 feed declaration from D |
| Taleo flip | POST-path flip candidate | B reviews limiter surface when D's evidence pack arrives (Gem/JOIN pattern) |
| Recruitee token | 2027-02-10 token deadline | D-owned; recorded B7 |
| S1 guard | Collection guard 247 → cumulative | Operator-owned patch at integration (§2) |
| Storage thresholds | 400 MiB, T-S1 320, T-S2 360, tombstone 24/40, U-6 A | Unchanged; E-owned |

Cross-track notifications sent 2026-12-09: C/D/E/F + coordinator
(Phase D approval, PERF-04 registration, reserve approval,
DEP-C-32 locally supported, SEC-18 derivation requirement).

---

## 9. Continuation and reproduction instructions

### 9.1 Worktrees and branches

- Main Track B worktree: `~/workspace/jobindex-q22/worktrees/track-b-limiter-01`
  (branch `ji-2026-12-08-01-limiter`, HEAD `55ec6ac` B33 at
  reconciliation; B38 is this package). Workstream worktrees:
  `track-b-phase-d` (`ji-2026-12-08-01-phase-d`), wal-opt and
  dedup-opa branches merged into the main branch.
- Evidence: `docs/track-b-evidence-2026-12-08/` in the worktree;
  earlier gates under
  `~/workspace/jobindex-q22/integration/evidence/distributed-limiter-2026-12-08/`.
- Checkpoint: `IMPLEMENTATION_CHECKPOINT.md` §39 in the worktree
  (append-only; §39.30–§39.35 landed, §39.39 = this package;
  note §39.33–§39.35 appear out of numeric order in the file —
  append order from concurrent workstreams, content complete).
- Pre-existing working-tree modification to leave alone:
  `docs/track-b-evidence-2026-12-08/gate1b-quota-research/quota_research.csv`
  (CRLF).

### 9.2 Environment (disposable only — never hosted)

- Python: `~/workspace/jobindex-q22/venv/bin/python`,
  `PYTHONPATH=src`.
- PostgreSQL binaries: PG16 `~/workspace/pg16root/usr/lib/postgresql/16/bin`,
  PG17 `~/workspace/pg17root/usr/lib/postgresql/17/bin`
  (re-extracted from PGDG debs after a VM replacement removed
  system PG). Run clusters as the `postgres` user (shell is
  root); create roles via asyncpg (extracted psql lacks libpq
  symbols). Ports used: PG16 55470, PG17 55471 (Phase D era);
  earlier gates 55441/55442, Gate 1A 55450/55451.
- DSNs: `postgresql+asyncpg://jobindex@127.0.0.1:<port>/jobindex_test_disposable`
  (database name **must** contain `disposable`); search DSN uses
  `search_reader`. Local disposable credentials live only in
  `~/workspace/jobindex-q22/env.local` (mode 600) — never print
  values.
- **Unset proxy variables including `no_proxy`/`NO_PROXY`**
  before running tests (bracketed `[::1]` entries break httpx
  URL parsing — §5.2).
- Alembic: **explicit revisions only** (`alembic upgrade
  0030_staged_ingestion`); never bare `alembic upgrade head`.
  Chain: 0026 → 0027 → 0028 → 0029 → 0030.
- After use: stop clusters, drop disposable DBs, verify 0 test
  DBs remain. Record machine load beside every timing result;
  timing failures under contention are partial until re-run
  quiet.

### 9.3 Key commands

```bash
# DB test suites (disposable PG16 on 55470; unset proxies first)
cd ~/workspace/jobindex-q22/worktrees/track-b-limiter-01
PYTHONPATH=src ~/workspace/jobindex-q22/venv/bin/python -m pytest \
  tests/db/test_ratelimit_db.py tests/db/test_ratelimit_walopt_db.py \
  tests/db/test_enrichment_db.py tests/db/test_staged_db.py \
  tests/db/test_dedup_opa_db.py -q

# D Step 6 PERF harness (port-adapt in a /tmp copy only; logic untouched)
python3 /tmp/perf_repro.py   # from integration/evidence/step6-2026-12-09/coverage-perf-operator/

# Phase D benchmarks (independent subprocess per segment)
python3 docs/track-b-evidence-2026-12-08/gate3-phased/phased_bench2.py

# WAL optimization bench
python3 docs/track-b-evidence-2026-12-08/gate2b-wal-opt/wal_opt_bench.py

# Spacing harness
python3 docs/track-b-evidence-2026-12-08/gate2b-spacing/spacing_harness.py

# Gate 1A (self-contained; clusters 55450/55451)
bash ~/workspace/jobindex-q22/integration/evidence/distributed-limiter-2026-12-08/gate1a/run_gate1a.sh

# Blob verification (bulk; immutable SHAs only — never moving HEADs)
python3 ~/workspace/jobindex-q22/github-evidence-cache/verify_tree.py \
  --ref <sha> --manifest <manifest-file>
```

GitHub rules (JI-PROMPT-2026-12-09-01): reads only via
`call-read-tool`; writes one push-files call per consolidated
verified batch; check
`github-evidence-cache/PENDING_APPROVAL_REGISTER.md` +
`permissions.list_pending` before issuing; 100% blob
verification per push; never force-push or modify `main`.

### 9.4 Continuation order

1. B28–B34 preserved as one consolidated batch (B38 package;
   remote verification via `verify_tree.py` 100%).
2. Land B35 (C-3 conflict-freedom), B36 (oversized-pool
   blocking/reconciliation), B37 (partitioned-dedup design
   evidence) → preserve as the next consolidated batch;
   partitioned adoption only on evidence + approval.
3. Step 6 integrated verification (§6) via coordinator.
4. Hosted re-measurement (§7) under activation approvals.
5. PERF closures per §4 conditions. Do not restart completed
   investigations; reopen only on new evidence of a specific
   defect.

---

## 10. Decision-3 verification results (landed) and in-flight work

All three Decision-3 workstreams have landed; acceptance
criteria were not relaxed. Full evidence: checkpoint
§39.30–§39.32, §39.34; addenda in `gate3-phased/` and
`gate3-opa/`.

- **B28 — memory / timing / convergence (§39.30):** strict
  64 MB target initially **not met** at finalization @10,000
  (74.5 MB incremental, matched baseline 67 MB) → **B33 fix:
  33.2 MB, target met locally** (hosted re-measurement
  outstanding). Full invocation wall max 4.11 s local;
  subsequent operations 1.0–1.5 s vs 3.0 s allowance; SEC-18
  local basis 14.5 s (provisional; hosted rollback
  unmeasured). Convergence: duplicates-10,000 = 580
  invocations / 1,487 s / overhead 0.51.
- **B29 — adversarial dedup (§39.31):** bridge determinism
  **pass** (24/24 permutations identical partition +
  canonical); hard negatives **pass**; skew timing fixed
  (post-fix 0.27–0.90, thin margins on chain/variants); two
  concurrent-union defects reproduced and fixed (lock/re-expand;
  per-company advisory lock `dedup:<company>`). Unknown-attribute
  bridge characterization → C-3 conflict-freedom amendment.
- **B30 — staging physical storage (§39.32):** physical peak
  6.898 MiB @10,000 (2,951 jobs displaced); logical deletion
  ≠ physical reclamation (pre-vacuum 10.125 MiB; 27.21 MiB
  rapid-cycle visible; no universal 2× bound); abandoned-
  generation orphan defect **fixed**; liveness bound corrected
  to **N ≈ 18,298**.

**In flight (explicit classifications; not results):**

- **B35 — C-3 component conflict-freedom** (approved matching-
  policy amendment, Uzair 2026-12-09): deterministic
  conflict-free component formation; ambiguous bridges
  conservative; verification matrix in §3.3/§6 item 12.
  Classification: implementation in progress, locally
  unverified until its evidence lands.
- **B36 — oversized-pool liveness reconciliation:** real
  maximum feasible segment vs `choose_segment_size` across
  touched counts / multiplicities / memory / deadlines;
  explicit blocking records, bounded retries, staged-payload
  accounting, E coordination (pre-staging admission, dormant
  expiry, audit retention, index maintenance).
  Classification: in progress; fail-closed behaviour stands.
- **B37 — signature-partitioned dedup design:** bounded
  research, design and disposable prototypes; must preserve
  exactness across partition boundaries, conflict-freedom,
  canonical integrity, durable continuation, bounded
  memory/storage. Classification: design/prototype only;
  permanent adoption requires evidence + separate approval.

---

## 11. Authorization boundaries (unchanged)

No hosted mutation, hosted migration (0022–0024 or B-chain),
extraction activation, publication approval, integration merge,
Vercel change, deployment, frontend implementation, or
modification of `main` is authorized by this handoff. Production
defaults remain NullPool / pre-ping ON / read retries 0;
deny-by-default; 400 MiB budget binding; exact search semantics;
filtering/ordering/pagination in PostgreSQL; incomplete
extraction closes nothing; mass-closure guard and claim fencing
preserved. Mandatory skills @ponytail, @karpathy-guidelines,
@supabase, @supabase_postgres_best_practices were read and
followed throughout Track B.
