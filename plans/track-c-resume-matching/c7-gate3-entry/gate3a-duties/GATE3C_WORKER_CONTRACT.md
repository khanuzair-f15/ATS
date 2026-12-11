# Gate 3c worker contract (Track C)

**Date:** 2026-12-09 (alignment amendment 2026-12-09, checkpoint §22).
**Status:** document only — no code, no migration, no activation.
**Authority:** DEP-C-32 disposition (locally supported; integrated +
hosted verification retained), B20/B25 measured evidence, F-3B-1…F-3B-6
findings, Uzair directive 2026-12-09 §6, and Track B's published
normative sizing contract pinned in §2.0 below.

Every number below is labelled **measured**, **estimated**, or
**not-measured**. Disposable/local evidence only; hosted is
not-measured. Gate 5 realized-density + integrated verification is the
final authority for every claim in this contract.

## 1. Purpose and scope

This contract binds the Gate 3c skill-recompute worker. It does two
things and nothing else:

1. It inherits Track B's complete segment-sizing logic, clause by
   clause (§2), so the C worker can never run unsized, oversized, or
   outside its deadline and memory envelopes.
2. It fixes Track C's own worker clauses (§3): lock order, epoch
   fencing, recompute mechanism, duplicate-extraction fencing, and the
   stale-mark division of labour between Gate 3a schema and worker.

Out of scope: dictionary activation (DO NOT ACTIVATE; v2 candidate
unapproved), migration authoring (central reservation pending),
production/hosted behaviour, ranking changes.

## 2. Inherited B sizing clauses (DEP-C-32)

### 2.0 Normative contract pin (alignment amendment, §22)

The clauses below are aligned clause-by-clause to Track B's published
normative text; where this document and B's text ever disagree, **B's
text governs** and the disagreement is a finding, never a silent fork.

- **Document:** `GATE5_CONTRACTS_V3.md` §2 (adaptive segment-sizing
  contract), amendment **V3.2** published 2026-12-10 (B78).
  **V3.2 supersedes V3.1** (B74 `42da6a6`, SHA-256
  `9747214c309f498817e72c2d64baba13b0dff94f61f91b53cef85b711a6ddc03`),
  which superseded V3 (B70 `dd1ce47`, SHA-256
  `9688ee2920ef62353aed343fdaf33830279ab4b4cfb403501d18ea73b1a7f1ab`),
  which superseded V2 (`GATE5_CONTRACTS_V2.md`, SHA-256
  `30b7a8174b2de5573f8a988d4c517b29a83feef18ec61c8b193778cfea1bb922`,
  B59 `88c38d7`), which superseded V1 (`e2c78dae…`, B56);
  V1/V2/V3/V3.1 are retained for audit and must not be pinned
  (V3.2 §9: "Consumers pin **V3.2**; V3.1 is superseded"). The §22
  alignment register (Appendix A) was performed against V1 §2.
- **SHA-256:** `ad028552009c589d86cf2ab143808dd5e872b22fe5320f8310f8789e2121c882`
  (recomputed locally 2026-12-10 against the file in B's worktree
  at B78 `64b16a7`; and re-verified remotely 2026-12-10:
  `get_file_contents` at remote `d659d051` returns blob
  `c671da0251536abd37d60678f6ac0c94f0685568`, byte-identical to
  the B78 local blob, whose bytes hash to this SHA-256).
- **Commit:** B78 `64b16a7` (branch `ji-2026-12-08-01-gate5`;
  candidate B76 `aba40c6` + B77 `53acebf` merged `fc74cc6` + B78
  closeout; B final `933b234`), **remotely preserved and verified
  @ `d659d051093134e42c624444ecfe272b2618c722`** (B75–B78 batch
  landed on `track-b/gate2-limiter-2026-12-08`; C confirmed via
  `list_commits` read path 2026-12-10: remote HEAD `d659d051`,
  direct successor of `2fbe7437`). This pin is therefore the
  remotely verified SHA. The V3.1 pin @ `2fbe7437` above is
  superseded, retained for audit.
- **§2 drift check (2026-12-10, Gate 5 integration):** V3.1 §2 is
  **byte-identical** to V3 §2 (15,011 bytes including headings;
  §2A 8,365 bytes including its heading, 8,234 bytes body — the
  same body measure as the V2→V3 check; section diffs empty), as
  V3 §2A was to V2 §2A and V2 §2 to V1 §2 — adaptive-sizing
  clauses unchanged in substance across V1→V3.1; the §22 clause
  alignment (AL-1…AL-9) carries over without amendment. V3.1 is a
  surgical amendment confined to the amendment note, the
  base-state candidate line, §8 and §9 (B's own statement, verified
  by diff `dd1ce47..42da6a6`).
- **§2 drift check V3.1→V3.2 (2026-12-10, final-completion
  reconciliation):** §2A is **byte-identical** V3.1→V3.2 (8,365
  bytes including heading, SHA-256 prefix `a048e55099061c98` both
  versions; section diff empty — reserve formula, coefficients,
  `choose_segment_size` search order, 12 s/15 s/64 MB limits and
  oversized-pool classification unchanged). §2 total grew
  15,011 → 15,384 bytes solely from §2B status/prerequisite text
  (B53 disposition, below). The full V3.1→V3.2 diff
  (`42da6a6..64b16a7`, 268 lines) is confined to: amendment notes
  and base-state line; §1 Retry-After quarantine policy (B77);
  §2B/§4B B53 status + adoption prerequisites; §8 remote-tree
  state (deletions landed; provisional `0036_retry_after_quarantine`
  recorded); §9 version entry. **Verdict: §2 sizing unchanged;
  the §22 alignment (AL-1…AL-9) and C's `sizing.py` consumption
  carry over without logic change.**
- **V3.1 deltas recorded (PERF-2026-12-10-10…13, B69–B73
  Workstream F repairs):** -10 harness teardown (no C impact);
  -11 staged claim revalidation in `_lock_generation` (lock order
  generation → task-queue → dedup advisory → job — B staged-persist
  path; C's recompute/extraction workers hold no task-queue claims
  and their job → job_occurrence order is unchanged; the integrated
  cross-system deadlock re-proof remains a coordinator duty);
  -12 zero-page crash-outcome parity (B ingestion outcome mapping;
  C hook states unchanged); -13 SUSET `deadlock_timeout` removal +
  40P01 classification in the vendored E module (E mirrors in
  canonical `retention.py` at integration; C paths set no SUSET
  GUCs — verified by grep at Gate 5 integration). B full
  regression on B73: 1,854 collected, offline 1,434/1,434, DB
  418/420 PG16 + 418/420 PG17 (4 timing failures solo-passed).
- **B acceptance matrix (46 rows: 31 PASS local / 11 PARTIAL /
  1 BLOCKED / 3 NOT MEASURED at B75 — "Remote chain integrity"
  moved BLOCKED → PASS on the landed deletions; the sole
  remaining BLOCKED row is B35 timing; unchanged at V3.2) —
  C-owned row state at V3.1, carried to V3.2 (only the B53 row
  disposition changed, below):**
  DEP-C-32 PARTIAL → segment-level re-proof is this Gate 5
  integration run (X3/X4 + segment sizing evidence; hosted
  coefficient re-measurement retained at activation); DEP-C-33
  PARTIAL → C re-measures change-rate f post-beta (planning 0.20
  retained; Gate 5 churn measured sustainable c≈1.7%/cycle under
  shared-20 wiring, c=5% overload-labelled); Gate 3 reserve PASS
  (local) → hosted re-measurement at activation; Gate 4
  (enrichment 20/run) PASS (local) → integrated conformance is
  X3/X4 here; PERF-2026-12-07-07 PARTIAL → oversized-pool relief
  gated on B53 adoption (below); PERF-2026-12-07-08 PARTIAL →
  integrated Step 6 conformance (X3 fairness/convergence evidence
  feeds it); B53 `R_part` PARTIAL → decided 2026-12-10 (V3.2):
  approved as preserved experimental research only, permanent
  adoption NOT approved, flag OFF for beta — C does not adopt;
  B35 timing BLOCKED → controlled-load integrated run
  (coordinator; C Gate 5 corpora available as conflict-freedom
  inputs); Migration chain PASS (local) → central renumbering
  incl. C provisional 0035 after B `0035_reconcile_sweep`.
- **§2B/§4B experimental — NOT adopted by C:** B53's fitted
  partitioned reserve `R_part = 1.25 × (0.5 + 0.1651·S +
  0.002378·F + 0.1834·T + 0.03387·P_est)` with frontier-closure
  admission and `node_cap` revalidation is **flag OFF — decided
  2026-12-10 (V3.2 §2B/§4B): approved as preserved experimental
  research only; permanent adoption NOT approved; OFF for beta**.
  Future adoption requires wall-clock reserve validation,
  fail-closed unstable/truncated-frontier handling, deadline +
  memory enforcement during expansion, component-signature memory
  bounds, exactness + interruption-safety verification, Track E
  storage accounting, and integrated + hosted verification. C
  sizes with §2A only
  (`choose_segment_size`, pairs 0.001, 12 s/15 s, T=S fallback,
  64 MB, fail-closed deferral, oversized liveness retained) and
  does not consume `R_part`, the frontier-closure estimate, or
  partitioned dedup until adoption is approved and C re-aligns.
  V3 §2E records that a single touched posting can carry a
  5,001-node closure: C's §2A behaviour for oversized pools stays
  explicit fail-closed blocking; universal liveness is not claimed
  by B and not assumed by C.
- **New pinned facts from V2 §8 (binding on C's Gate 3c worker):**
  (i) merged lock order (Gate C) with per-path acquisition
  sequences (limiter admission, staging admission Phase A/B/C,
  persist path, finalization/supersession, deferral bookkeeping,
  E storage functions) — C's recompute/extraction workers acquire
  locks only inside this order (job id order → job_occurrence);
  (ii) role-privilege matrix identity: effective privileges are
  identical under roles-first and roles-after creation orders
  (B58/B59, PG16+PG17), with no privileges for
  `search_reader`/`search_limiter`/`anon`/`authenticated` on the
  B/E tables listed in V2 §8 — C's `skill_worker`/`search_reader`
  surface assertions (F-3B-3, R1) are re-proved against this
  matrix at integration; (iii) B chain head at V2 was
  `0033_lone_reservation_token` (down `0032_staging_bound`); no B
  migration creates E S-1 tables (E 0025 canonical).
- **New pinned facts from V3 §8 (binding on C's Gate 3c worker):**
  (i) B chain head advances to `0035_reconcile_sweep` (B61; down
  `0034_poll_anchor`, B60) — C's provisional
  `0035_c_epoch_suspect_atomicity` therefore renumbers after B's
  0035 at central allocation (assembled order E 0025 → B
  0026…0035 → F → C), with lineage re-verification at landing;
  (ii) B61 reconciliation-sweep lock order (sweep checkpoint row →
  `dedup:<company>` advisory → job rows → cluster rows) is added
  to the merged lock order — C's workers do not run the sweep and
  their job → job_occurrence order is unchanged; the integrated
  cross-system deadlock re-proof remains a coordinator duty;
  (iii) B63/B67 full-chain matrix PASS both engines (0024 → E-seed
  → 0035 up/down/re-up); the former remote-tree caveat is
  **resolved**: stale remote `0033_storage_footprint.py` /
  `0034_e_s1_contract.py` deletions landed (`c981a814`,
  `2fbe7437`), so the remote B tree is a runnable chain
  (B matrix "Remote chain integrity" PASS at B75).
- **Remote status (verified 2026-12-10):** B milestones B1–B78
  are remotely preserved and verified @
  `d659d051093134e42c624444ecfe272b2618c722` (B1–B50 @
  `3bb9c3a7dc182c969b608080d7200c1dfe8cac64`, B51–B62 @
  `734b22b9579f78e09cb8398e5598e19a2e968fb2`, B60–B74 batch +
  deletions @ `2fbe7437`, 53/53 blobs; B75–B78 batch @
  `d659d051`, remote HEAD on `track-b/gate2-limiter-2026-12-08`,
  C read-path verified via `list_commits`). The Gate 5 contracts
  V3.2 document at that remote commit is byte-identical to the
  pinned text (blob `c671da0…`, SHA-256 above; C read-path
  verified). B acceptance matrix at V3.2: 46 rows — 31 PASS
  local / 11 PARTIAL / 1 BLOCKED (B35 timing) / 3 NOT MEASURED /
  0 FAIL classifications (distinct from B's four retained
  regression timing failures). B77 adds provisional migration
  `0036_retry_after_quarantine` (§1 quarantine; C workers do not
  consume limiter cooldown state — no C impact; the provisional
  0036 number collides with E's candidate 0036 slot and is a
  coordinator allocation item at landing, checkpoint §34).
  Remotely preserved ≠ integrated ≠ hosted: C's Gate 5
  integration evidence remains local/disposable, and integration
  (Step 6 assembly, renumbering, S1) stays coordinator/Uzair-gated.
- **Versioning:** B's §9 versioning rule governs changes; C re-aligns
  on every B contract version bump and records the alignment in the
  checkpoint.

**Reserve (B §2A, locally supported — measured on disposable PG16/17,
synthetic boards):**

```
R = 1.25 × (1.0 + 0.0045·S + 0.00047·N + T·(0.005 + 0.0000006·N + 0.001·pairs))
pairs ≈ N / distinct_titles   over pool ∪ staged titles
implementation: duplicate_density = 1 − distinct_titles / pool_jobs;
                pairs_per_touched = N / max(1, N·(1 − density))
```

- Pairs coefficient **0.001** (estimated: fitted 0.00086/pair, rounded
  up; real title-skew distributions not-measured — skew verification
  retained at integration, B §2C.2). The coefficient is never lowered
  without separate evidence + approval. Normal pools (pairs ≈ 1) are
  unchanged by the term.
- Max reserve **12 s** ceiling (`RESERVE_CEILING_S`); task budget
  **15 s** (`TASK_BUDGET_S`); subsequent-operations reserve **3.0 s**
  (`SUBSEQUENT_RESERVE_S`) — **provisional** (B28 local
  subsequent-operations total measured 1.0–1.5 s; hosted fetch / cold
  start / multi-worker waits not measured).
- The index-construction term `0.00047·N` is charged **per
  invocation**, never amortized across independent invocations. It may
  be omitted only where the path demonstrably avoids index
  construction; **C claims no omission** — the C recompute path
  retains the term (its corpus-scan cost was inside the §18 measured
  segment times that fit R).
- The `1.25` factor is the approved safety multiplier on the whole
  estimate.
- `pairs` is an **estimated multiplicity, not a guaranteed bound**.
  Any claim that depends on it is provisional until integrated skew
  verification.
- Segment size `S ≤ 500` (`MAX_SEGMENT`), adaptive via B's
  `choose_segment_size` (B-7). **Operating points (measured, B20/B25,
  disposable PG16+PG17):** N = 10,000 normal pools S ≈ 230–250 (grid
  max 236 at T = S, density 0), every segment inside reserve;
  N = 10,000 duplicate-dense (density 0.995, pairs ≈ 200) S ≈ 18–26,
  max segment 8.12 s (B20) / 7.51 s (B25), **worst measured/reserve
  ratio 0.65**, median 0.18 on normal pools; N = 15,000 cross-source
  pool max segment 1.65 s. Fixed S = 500 at N ≥ 5,000 is **outside
  the approved operating point** (see §5).

The worker inherits the following clauses. Each is fail-closed: on any
failure the segment is deferred as `budget_deferred` (retryable). The
worker never proceeds unsized and never partial-writes.

### B-1. Actual pool cardinality N, measured at admission

N is the actual candidate-pool cardinality, measured at admission
time: **the same-company cross-source pool the segment's work runs
against — the pool size, not the board size** (B §2A: a
10,000-posting board in a 15,000-job pool is sized at N = 15,000;
verified B20). Sizing by board size is a contract violation.
Estimated, cached, or stale counts do not satisfy this clause.
*Fail-closed:* N unavailable or stale ⇒ defer.

### B-2. Touched count T (aligned to B §2A; supersedes the stricter §20 reading)

T is the touched count in the segment window: postings that are new,
content-changed, reopened, or stale-version (the full touched-filter
invalidation set). For the C recompute worker the touched set is the
stale-marked rows in the window, computed for the segment as
admitted. B's normative fallback binds exactly: **when the touched
count is unknown, `T = S` conservatively**; the touched term uses
`t = min(touched_estimate, S)`, so a zero-touched identical-refresh
window remains feasible slightly beyond the touched bound. The
§20-authored stricter clause ("not S by default; defer if T not
computable") is superseded by this alignment — it diverged from B's
normative algorithm, which admits via the conservative default
(finding AL-3, Appendix A). *Fail-closed:* neither a touched
estimate nor the conservative default can be formed (e.g. pool state
unreadable) ⇒ defer.

### B-3. Pairs term

`pairs ≈ N / distinct_titles` over pool ∪ staged titles, computed by
B's implementation form (`duplicate_density = 1 − distinct_titles /
pool_jobs`; `pairs_per_touched = N / max(1, N·(1 − density))`),
coefficient 0.001, exactly as in the reserve above. The worker does
not substitute its own multiplicity estimate and does not lower the
coefficient. *Fail-closed:* distinct-title count unavailable ⇒ defer.

### B-4. Remaining-deadline accounting

A segment is admitted only if all of (B §2A admission rule):

1. `R ≤ 12.0 s` ceiling, within the 15 s task budget;
2. `R` fits the **actual remaining invocation deadline** after
   reserving subsequent-operations time:
   `budget = min(12.0, remaining_s − subsequent_s)`, with
   `subsequent_s = 3.0` provisional (§2). Remaining time is measured
   at admission, not assumed.

*Fail-closed:* reserve exceeds the budget, or the holdback would be
consumed ⇒ defer (`None`, B-7).

### B-5. Memory admission (64 MB normative budget)

A segment is admitted only if estimated segment memory fits the
strict **64 MB** segment-attributable budget
(`SEGMENT_MEMORY_BUDGET_MB = 64.0`), computed by B's normative model
(B §2A, B15-measured):

- pool index ≈ 2.1 KB/job: `index_mb = N·2.1/1024`;
- per-posting payload: `avg_payload_kb/1024 + 0.004` MB
  (default `avg_payload_kb = 8.0`);
- `mem_cap = (64.0 − index_mb) / per_posting_mb`;
  `cap = min(500, mem_cap)`; `index_mb > 64` ⇒ `None`.

B's local evidence: the 64 MB target is **met locally** after the B33
fix (finalize incremental 33.2 MB initial-10k, 28.5 MB
duplicates-10k; pre-fix 74.5 MB exceedance preserved, bound not
relaxed). C applies B's memory model **unchanged** (finding AL-4):
the C recompute path builds no dedup pool index, so the index term
is a conservative proxy for C's segment working set until Gate 3c
profiling supplies a C-measured model through a B contract revision
— C does not silently substitute its own model. In addition, C's
own bound stands: VA Python-codec incremental recompute (§3, C-4),
decode working set bounded by the segment, never whole-corpus
materialization. *Fail-closed:* memory admission refused ⇒ defer.

### B-6. Fail-closed deferral (general)

Any sizing input unavailable or stale, reserve exceeding remaining
budget, or memory admission refused ⇒ defer as `budget_deferred`
(retryable). There is no unsized path and no partial-write path.
Deferral is the only failure mode; silent degradation is a contract
violation.

### B-7. `choose_segment_size` algorithm — normative search order (B §2A)

Inputs: `n_pool`, `touched_estimate` (or `None`), `remaining_s`,
`subsequent_s` (default 3.0), `memory_budget_mb` (default 64.0),
`avg_payload_kb` (default 8.0), `duplicate_density` (default 0.0).
Returns the **largest** feasible `S ≤ 500`, or `None` to defer:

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

The worker reproduces this search order (largest feasible first) and
the `None`-means-defer rule exactly. Sizing by board size, by fixed
500, or by amortizing the index term across invocations are contract
violations. (The §20 text named `choose_segment_size` as sole
authority but did not state the search order — gap AL-5, closed by
this clause.)

### B-8. Oversized-pool blocking behaviour (B §2A, B36)

Above the liveness bound (§4) no segment fits, and the contract
behaviour is explicit structural blocking, never silent starvation.
The C worker inherits the classification and exposure semantics:

- Structural classification: `oversized_pool_memory` if
  `N·2.1/1024 > 64 MB`; else `oversized_pool_reserve` if
  `reserve_s(N, 1, t, density) > 12` with `t = 0` only for a
  zero-touched window, else `t = 1`. Deadline-only infeasibility is
  transient (`deferred`), never blocked.
- A structurally blocked unit records reason, pool size, attempts
  and `next_retry_at`, with exponential backoff
  `min(3600, 300·2^(attempts−1))` s; retries inside the backoff
  window return `blocked` immediately without re-running admission;
  the first feasible segment clears the block.
- Retained work is accounted on every blocked/deferred result
  (`coverage_limited: true`, reason, pool size, retry time) — the
  limitation is exposed, not silent.
- C-specific safety note: a blocked recompute does **not** block
  serving exclusion — Gate 3a stale-marks already exclude revoked
  skills at the mutation's commit (R1); oversized-pool blocking
  limits recompute *progress* (freshness), never correctness. Blocked
  state must never be "resolved" by serving stale materializations.
- A blocked/deferred live worker counts as progress for
  dormant-expiry purposes (`last_progress_at` refresh, B37) — its
  reservation is held deliberately, not abandoned.

### B-9. Partitioned `N_eff` pricing is excluded (B §2B)

The B36 partitioned admission variant prices the reserve at `N_eff`
(fetched-set estimate) instead of `N`. It is **not** part of the
approved sizing contract and the C worker must not use it: measured
exceedances reach 1.47× the `N_eff`-priced reserve, with one
degenerate final segment at 22.8 s locally. Adoption requires the
partitioned reserve re-derivation (approved 2026-12-09, Decision 2)
to return a proposed formula + measured operating envelope for
approval; the initial admission estimate must not ignore work
introduced through later component expansion. Until then the worker
sizes with §2A (B-1…B-8) only. (Absent from the §20 text — gap AL-9,
closed by this clause.)

## 3. C worker clauses

### C-1. Frozen lock order

Every worker transaction takes locks in this order, without exception:

1. source / approval rows,
2. `job … ORDER BY id FOR UPDATE`,
3. occurrences `ORDER BY id`.

Where evidence must be fenced, occurrences are taken `FOR SHARE`.
No worker path may acquire these locks in another order or skip a
level to "save time"; the order is the deadlock-freedom mechanism.

### C-2. Epoch compare-and-swap on every write-back

Every recompute write-back is an epoch compare-and-swap on
`skill_provenance_epoch`. A result computed against a stale epoch is
discarded: **0 rows updated = fenced** (measured behaviour of the
CAS); the retry re-reads current state before recomputing. The worker
never writes back unconditionally.

### C-3. Adaptive sizing is binding; one sizing authority

`choose_segment_size` is the only segment-sizing authority. B has
published the normative contract (§2.0 pin: `GATE5_CONTRACTS_V3.md`
§2A at amendment V3.2, SHA-256 `ad028552…`, B78 `64b16a7`,
remotely verified @ `d659d051`; §2A verified byte-identical
V3.1→V3.2 at the final-completion reconciliation, as V3.1 §2 was
to V3 §2 (PIN-01) and V3 §2A was to V2 §2A, so the §22 alignment
carries unchanged; §2B `R_part` is flag-OFF experimental research
(permanent adoption NOT approved, V3.2) and C does not adopt it);
C consumes
the published contract (§2, B-1…B-9) and does not fork, copy, or
re-derive the logic. Any local sizing shortcut is a violation. On
every B contract version bump C re-aligns and records the alignment
(§2.0).

### C-4. Python-codec incremental recompute is the default

The Gate 3c worker default is VA Python-codec incremental recompute:
**measured 2.7× faster than SQL recompute** (local, disposable).
SQL full-view recompute is rejected as the worker mechanism. Decode
working set stays bounded by segment (B-5); whole-corpus
materialization is prohibited.

### C-5. Ordered-lock + CAS is mandatory (F-3B-4)

Lock-free or CAS-free recompute loses updates — **measured**
(F-3B-4). The ordered-lock (C-1) plus epoch-CAS (C-2) combination is
therefore not an optimization choice; it is the correctness
mechanism. Removing either half re-opens F-3B-4.

### C-6. Duplicate-extraction fencing predicate (F-3B-6)

Until/unless a generation column lands, duplicate extraction is fenced
by the full predicate: **retryable state AND attempts = expected AND
hash/dictionary pins match**. All three conjuncts are required; a
partial predicate does not fence. If a generation column lands, this
clause is superseded explicitly, not silently.

### C-7. Stale-mark discipline: the worker does not self-certify

The worker never relies on its own stale-marking for safety. Gate 3a
schema triggers stale-mark and epoch-bump inside the mutation
transaction (F-3B-1 / F-3B-5 duties, Gate 3a side). The worker treats
an epoch change as the authoritative fence (C-2) and its own
stale-marks, if any, as advisory only.

## 4. Oversized-pool liveness limitation (retained, separate)

Adaptive sizing bounds the per-segment reserve. It does **not**
eliminate the oversized-pool liveness limitation, and this contract
retains that limitation explicitly and separately:

- Oversized-pool liveness bounds (B36, B §2A; the index term alone
  reaches the ceiling at `1.25×(1 + 0.00047·N) = 12`):

  | Bound | N |
  |---|---|
  | Simplified 1.25×(1+0.00047N)=12 | 18,298 |
  | Implementation-exact, S=1, T=1, density 0 | 18,252 |
  | Implementation-exact, S=1, T=0 (identical refresh) | 18,288 |
  | Remaining deadline 14 s (budget 11 s), T=1 | 16,552 |
  | Memory structural (index estimate >64 MB) | 31,208 |

  (The §20 text carried only the simplified 18,298 with an incorrect
  provenance note — corrected here to the B36 bound set, finding
  AL-8.) Blocking behaviour above the applicable bound is B-8.
- Pools beyond the bound need the separately gated treatment
  (partitioned-dedup relief under the approved re-derivation, B
  §2E/§4B — excluded from sizing by B-9 until it returns an approved
  formula); no clause in §2 or §3 grants it. Fail-closed blocking is
  the contract, but permanent starvation is not accepted as the
  final architecture (B §2E; PERF-2026-12-07-07 OPEN).
- **Sizing compliance ≠ liveness guarantee.** A worker that satisfies
  every clause above can still fail to make progress on an oversized
  pool; that failure is expected behaviour under this limitation, not
  a sizing defect, and must be reported as such.

## 5. Re-open condition for the fixed-500 finding

The earlier formula-side exceedance — R = 13.5–36.2 s at fixed
S = 500 (computed from the reserve formula; estimated, formula-side)
— is **CLOSED**. It stays closed because fixed 500 at N ≥ 5,000 is
outside the approved operating point; the approved point is adaptive
sizing (S ≈ 230–250 at N = 10,000, measured, B20/B25, every segment
inside reserve).

**Re-open condition (explicit):** the finding re-opens if and only if
an **adaptively sized** segment — sized by `choose_segment_size`
under §2 — violates its reserve in execution (measured segment time
exceeds R(segment), or the segment breaches the 15 s task budget).
Admission itself cannot admit R > 12 s (B-7 returns `None`), so an
admission-side exceedance is a sizing-implementation defect, reported
as such. A fixed-500 exceedance alone does not re-open it. This
matches B's binding disposition (B §2A): the fixed-500 operating
point is outside the approved contract, not a reserve failure;
segment-level re-proof at Step 6/Gate 5 is retained (B §2C.1).

## 6. Freshness interface

- **S_skill = 20** (D-5 cap-bound; modelled from approved inputs,
  mechanics measured B-side) under the contract-v1 follow-up shape.
  Detail budget: **20 per run maximum**.
- Tiered H is finalized: T1 W = 6 at N ≤ 38 … T7 expiry-off above
  N > 280 (full table in `depc32-final/`; claims basis 0.7 operating
  margin; tier inputs partly assumed — see that document's labels).
- Worker deferrals (§2, B-6) feed `budget_deferred` re-eligibility;
  a deferred segment re-enters admission under the same clauses, with
  freshly measured inputs.
- Convergence claims hold only under the stated capacity/arrival
  assumptions (M25). Outside those assumptions the worker claims
  correctness (fencing, no lost updates, no partial writes), not
  convergence.

## 7. Verification duties (Gate 3c and Gate 5)

What must be re-proven on the integrated candidate before any claim
in this contract is promoted beyond "locally supported":

1. Reserve re-check with measured pairs coefficient and real
   title-skew distributions (B-3); `pairs` stops being estimated only
   here.
2. `choose_segment_size` conformance: every adaptively sized segment
   inside reserve at integrated scale; the §5 re-open condition
   evaluated on integrated evidence.
3. Deadline accounting under real staged transactions: B-4 with
   measured elapsed, 3.0 s holdback intact, deferral path exercised
   (not just the admit path).
4. Memory admission (B-5) at integrated corpus scale; no
   whole-corpus materialization observed under load.
5. Lock-order + epoch-CAS under concurrent mutation: 0-row fences
   observed and retried correctly; F-3B-4 lost-update scenario
   re-run against the integrated worker.
6. Duplicate-extraction fencing (C-6) under concurrent retry;
   generation-column decision recorded either way.
7. Stale-mark/epoch-bump triggers (Gate 3a, F-3B-1/F-3B-5) verified
   in the mutation transaction on the integrated schema.
8. Oversized-pool behaviour at and beyond N ≈ 18,298: liveness
   limitation confirmed as stated, separately gated treatment scoped
   (not silently absorbed).
9. Freshness: S_skill = 20 sustained under integrated capacity;
   tier-boundary behaviour (T1, T4/T5, T7 label) and M25 convergence
   under production-shaped arrivals; Gate 5 realized-density
   measurement is final for storage-adjacent claims.
10. Hosted re-measurement before any activation decision. Hosted is
    not-measured today; nothing in this contract may be quoted as a
    hosted result.

## 8. Open items

1. **B Gate 5 contract pin — remote verification DONE (2026-12-10).**
   B published V3.2 (§2.0: B78 `64b16a7`, SHA-256 `ad028552…`;
   V3.1 superseded, §2A byte-identical V3.1→V3.2 — final-completion
   reconciliation; §2B `R_part` decided experimental-research-only,
   permanent adoption NOT approved — C does not adopt). B's
   B75–B78 preservation batch landed and the §2.0 pin now records
   the remotely verified SHA
   `d659d051093134e42c624444ecfe272b2618c722` (contracts blob
   `c671da0…` hash-verified via the read path). Standing duty
   retained: on any B contract version bump, re-align §2 and
   record the alignment in the checkpoint. C does not fork the
   logic at any point.
2. **`job_occurrence(job_id)` index:** only via the E budget process,
   and only if profiling requires it. This contract neither requests
   nor pre-authorizes it.
3. Generation fencing (C-6/F-3B-6): **closed at Gate 3b** — claim
   CAS on `skill_attempts` (generation token) + write-back fenced on
   (generation, attemptable state, hash pin, dict pin), verified as
   `skill_worker` on PG16+PG17 (`m24-3b-full`, P11). No generation
   column required; the Gate 3c worker adopts this protocol.
4. Central migration reservation: granted 2026-12-10; R-a/R-b
   authored as provisional `0033`/`0034`. At landing, C renumbers
   against B's corrected head `0033_lone_reservation_token` (+ F
   renumbered chain position) — provisional C `0033` collides with
   B's `0033` and renumbers per reservation discipline; chain
   re-verification at landing uses B's corrected head.
5. Dictionary: DO NOT ACTIVATE. v2 candidate unapproved. Both are
   separate Uzair decisions, unaffected by this contract.

## 9. Boundaries restated

Document only. No code. No migration. No activation. Disposable/local
evidence only; hosted not measured. DEP-C-32 locally supported;
integrated + hosted verification retained. Gate 5 realized-density +
integrated verification is the final authority. Sizing compliance is
not a liveness guarantee (§4).

## Appendix A. Alignment register — C §20 text vs B `GATE5_CONTRACTS_V1.md` §2 (2026-12-09, §22)

Clause-by-clause check of the §20-frozen contract against B's
normative §2. Verdicts: **aligned** (no change), **aligned by
amendment** (C text corrected to B's normative text in this
amendment), **flagged** (divergence retained explicitly, not silently
forked). No divergence was silently forked.

| ID | Clause | Verdict | Disposition |
|---|---|---|---|
| AL-1 | Reserve formula + pairs 0.001 estimated-multiplicity semantics | aligned by amendment (wording) | Formula and coefficient identical. C stated `pairs = N/distinct_titles` directly; B's normative implementation computes via `duplicate_density` with the `max(1,·)` guard. §2/B-3 now carry B's implementation form verbatim. |
| AL-2 | B-1 N semantics | aligned by amendment (gap) | C required actual N at admission but did not state B's pool≠board rule (cross-source pool; 10k board in 15k pool sized at 15k). B-1 amended. |
| AL-3 | B-2 T semantics | **divergence found — aligned by amendment** | C §20 forbade defaulting T to S and required deferral when T is not computable; B's normative algorithm prescribes the conservative `T = S` fallback with `t = min(estimate, S)`. C's stricter reading would defer segments B admits. B-2 amended to B's semantics; the §20 reading is superseded and recorded here, not silently dropped. |
| AL-4 | B-5 memory admission | **divergence found — aligned by amendment, model flagged** | C §20 had a qualitative bounded-memory clause with no 64 MB budget or admission arithmetic; B's normative model (index 2.1 KB/job, per-posting payload, `mem_cap`, `index > 64 ⇒ None`) was absent. B-5 now adopts B's budget + arithmetic unchanged. **Flagged:** B's index term models B's dedup pool index; C's recompute path builds no such index, so the term is a conservative proxy for C until Gate 3c profiling supplies a C-measured model via a B contract revision. C does not substitute its own model unilaterally. |
| AL-5 | Search order + fail-closed `None` | aligned by amendment (gap) | C named `choose_segment_size` sole authority but never stated the largest-feasible-first search or cap computation. New B-7 carries B's normative algorithm steps 1–5. |
| AL-6 | Operating points | aligned by amendment (gap) | C carried only S ≈ 230–250 @N=10,000. Added: grid max 236, duplicate-dense S ≈ 18–26, worst measured/reserve 0.65, median 0.18, N=15,000 point (§2). |
| AL-7 | Index term per invocation | aligned by amendment (gap) | B charges `0.00047·N` per invocation, never amortized, omissible only where index construction is demonstrably avoided. Absent from C §20. §2 now carries the rule; C claims no omission. |
| AL-8 | Liveness bounds + blocking behaviour | aligned by amendment (gap + provenance fix) | C carried only simplified 18,298 with an incorrect provenance note, and no blocking semantics. §4 now carries the B36 bound set (18,252 / 18,288 / 16,552 / 31,208); new B-8 carries structural classification, backoff, retained-work accounting, and the C safety note (blocked recompute never unblocks serving). |
| AL-9 | Partitioned `N_eff` exclusion | aligned by amendment (gap) | Absent from C §20. New B-9 records the exclusion (1.47× exceedances, 22.8 s degenerate segment; re-derivation gated). |
| — | B-4 deadline accounting | aligned | C's `R + elapsed ≤ 15` with 3.0 s holdback is B's `budget = min(12, remaining − subsequent)` in another form; B-4 restated in B's normative form. The 3.0 s label corrected from "fixed parameter, not a measurement" to B's "provisional" (B28 local 1.0–1.5 s). |
| — | B-6 fail-closed deferral | aligned | Identical semantics; `None` = defer. |
| — | Fixed-500 not-an-approved-mode (§5) | aligned | Matches B's binding disposition; re-open condition tightened to execution exceedance (admission cannot admit R > 12 s by construction). |
| — | Integrated re-proof (§7 vs B §2C) | aligned | §7 items 1–4 cover B §2C.1–2C.2 (skew, cross-source, segment re-proof); B §2C.3 (B35 controlled-load dedup timing) is B-owned dedup-path evidence — C consumes its outcome at Step 6 and does not re-derive it. B §2C.5–2C.6 blocking/termination re-verification maps to §7 items 5–8. |

**Alignment verdict:** after this amendment, C's §2 is clause-aligned
to B §2A/§2B with one flagged model proxy (AL-4) and one superseded
stricter reading (AL-3) recorded above. DEP-C-32 remains **locally
supported** under adaptive sizing; integrated (Step 6/Gate 5) and
hosted verification retained. The pin (§2.0) is to B's local B56
text; remote verification of the contracts document is pending B's
preservation batch.
